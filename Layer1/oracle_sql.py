"""Oracle SQL reference grammar. Parse query blocks, not expression values.
Unresolved constructs remain explicit in the AST. Nothing is executed.
"""
import re
from dataclasses import dataclass, field, asdict
from plsql import FIRST, LATER, ODD, _tokens

ID = re.compile(FIRST+LATER+rf'*\Z|"(?:[^"{ODD}]|"")+"\Z')
DML = {'SELECT','WITH','INSERT','UPDATE','DELETE','MERGE'}
STOP = set('SELECT FROM JOIN LEFT RIGHT FULL OUTER INNER CROSS NATURAL APPLY USING ON WHERE AND OR GROUP ORDER HAVING START CONNECT MODEL FETCH OFFSET UNION INTERSECT MINUS FOR AS SET WHEN THEN VALUES INTO RETURNING PARTITION SUBPARTITION SAMPLE PIVOT UNPIVOT MATCH_RECOGNIZE WINDOW QUALIFY BY'.split())
END_FROM = set('WHERE GROUP ORDER HAVING START CONNECT MODEL FETCH OFFSET UNION INTERSECT MINUS FOR WINDOW QUALIFY RETURNING'.split())
UNKNOWN='__CC_HOLE__'

@dataclass
class Node:
    kind: str
    name: str=''
    alias: str=''
    line: int=1
    children: list=field(default_factory=list)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def export(self):
        return asdict(self)


class Parser:
    def __init__(self, text):
        self.t=list(_tokens(text))
        self.k=[t.key for t in self.t]
        self.mates={}
        self.notes=[]
        stack=[]
        for i,key in enumerate(self.k):
            if key=='(':
                stack.append(i)
                if len(stack)>96:raise ValueError('查詢巢狀超過 96 層')
            elif key==')':
                if not stack:raise ValueError('右括號沒有對應的左括號')
                self.mates[stack.pop()]=i
        if stack:raise ValueError('SQL 括號未閉合')

    def key(self,i):
        return self.k[i] if i<len(self.k) else ''

    def ident(self,i):
        word=self.key(i)
        if not ID.fullmatch(word) or word in STOP or UNKNOWN in word:return ''
        if word.startswith('"'):
            raw=self.t[i].raw[1:-1].replace('""','"')
            # Preserve case and ambiguity in quoted identifiers.
            return raw if re.fullmatch(r'[A-Z][A-Z0-9_$#]*',raw) else self.t[i].raw
        return word

    def dotted(self,i):
        name=self.ident(i)
        if not name:return '',i
        i+=1
        while self.key(i)=='.':
            part=self.ident(i+1)
            if not part:return '',i+1
            name+='.'+part
            i+=2
        return name,i

    def alias(self,i):
        if self.key(i)=='AS' and self.key(i+1)!='OF':i+=1
        label=self.ident(i)
        return label,i+int(bool(label))

    def subgroup(self,i,scope,depth):
        j=self.mates[i]
        body=self.block(i+1,j,scope,depth+1)
        return body,j+1

    def relation(self,i,role,parent,scope,depth):
        line=self.t[i].line if i<len(self.t) else 1
        if self.key(i)=='LATERAL':i+=1
        if self.key(i)=='(':
            body,i=self.subgroup(i,scope,depth)
            body.alias,i=self.alias(i)
            parent.children.append(body)
            if not body.children:self.notes.append('行內檢視缺少可解析的來源')
            return i
        start=i
        # SQL*Plus consumes the first dot. The second one qualifies the table.
        # Accept a substitution only in relation position, never inside a literal.
        symbolic = self.key(i)=='&'
        if symbolic:
            j=i+1+int(self.key(i+1)=='&')
            variable=self.key(j)
            if (re.fullmatch(r'[A-Z][A-Z0-9_$#]*',variable) and
                    self.k[j+1:j+3]==['.','.'] and self.ident(j+3)):
                name='&'*(j-i)+self.t[j].raw+'..'+self.ident(j+3)
                i=j+4
            else:
                name=''
        else:
            name,i=self.dotted(i)
        if self.key(i)=='@':
            link,i=self.dotted(i+1)
            name=name+'@'+link if name and link else ''
        if not name or self.key(i) in ('.','@') or UNKNOWN in self.key(i):
            self.notes.append('未能解析資料表、Schema 或 DB Link')
            return max(start+1,i)
        if self.key(i)=='(' and role=='READS':
            self.notes.append('表函式需要人工確認來源')
            return i
        # PARTITION decorations contain partition names, not table names.
        if self.key(i) in ('PARTITION','SUBPARTITION') and self.key(i+1)=='(':
            i=self.mates[i+1]+1
        label,i=self.alias(i)
        if symbolic:
            self.notes.append('SQL*Plus 擁有者變數尚未代入，僅列為候選')
        if name in scope and role=='READS':role='CTE_REF'
        if name=='DUAL' and role=='READS':role='BUILTIN'
        parent.children.append(Node(role,name,label,line))
        return i

    def block(self,a,b,inherited,depth=0):
        if depth>96:raise ValueError('查詢巢狀過深')
        scope=set(inherited)
        node=Node('QUERY',line=self.t[a].line if a<b else 1)
        i=a
        if i<b and self.key(i)=='WITH':
            i+=1
            while i<b:
                label=self.ident(i)
                if not label:
                    self.notes.append('WITH 名稱無法確認')
                    break
                i+=1
                if self.key(i)=='(':i=self.mates[i]+1
                if self.k[i:i+2]!=['AS','(']:
                    self.notes.append('WITH 子句不完整')
                    break
                scope.add(label)
                body,i=self.subgroup(i+1,scope,depth)
                node.children.append(Node('CTE',label,line=body.line,children=[body]))
                if self.key(i)!=',':break
                i+=1
        select=None
        in_from=False
        multi=False
        op=self.key(i)
        if op in DML:
            node.kind=op
            i+=1
            if op=='SELECT':select=node
            if op=='INSERT' and self.key(i) in ('ALL','FIRST'):multi=True
            elif op in ('MERGE','DELETE','INSERT','UPDATE'):
                if self.key(i) in ('INTO','FROM'):i+=1
                role=dict(MERGE='TARGET',INSERT='INSERTS',DELETE='DELETES',UPDATE='UPDATES')[op]
                i=self.relation(i,role,node,scope,depth)
        while i<b:
            w=self.key(i)
            if w=='(':
                body,i=self.subgroup(i,scope,depth)
                if body.children:(select or node).children.append(body)
                continue
            if w=='SELECT':
                select=Node('SELECT',line=self.t[i].line)
                node.children.append(select)
                in_from=False
            elif w in END_FROM:in_from=False
            elif multi and w=='INTO':
                i=self.relation(i+1,'INSERTS',node,scope,depth)
                continue
            elif op=='MERGE' and w=='USING':
                i=self.relation(i+1,'READS',node,scope,depth)
                continue
            elif op=='MERGE' and w in ('UPDATE','INSERT','DELETE'):
                for target in node.children[:1]:
                    if target.kind=='TARGET':
                        target.children.append(Node(w+'S',target.name,target.alias,target.line))
            elif select and (w in ('FROM','JOIN','APPLY') or w==',' and in_from):
                in_from=True
                i=self.relation(i+1,'READS',select,scope,depth)
                continue
            i+=1
        if op=='MERGE' and not any(x.kind in ('UPDATES','INSERTS','DELETES') for x in node.walk()):
            self.notes.append('MERGE 缺少可解析的寫入分支')
        return node

    def parse(self):
        script=Node('SCRIPT')
        start=0
        for i,k in enumerate(self.k+[';']):
            if k==';':
                if i>start:script.children.append(self.block(start,i,set()))
                start=i+1
        return script


def analyze(text):
    parser=Parser(text)
    tree=parser.parse()
    refs=[]
    for n in tree.walk():
        if n.kind in ('READS','INSERTS','UPDATES','DELETES'):
            refs.append(dict(kind=n.kind,name=n.name,alias=n.alias,line=n.line))
    return tree,refs,list(dict.fromkeys(parser.notes))
