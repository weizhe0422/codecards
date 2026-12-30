"""Structured Delphi branches. Replay only unexplored choices in a fresh frame."""
from dataclasses import dataclass
import re

MAX_PATHS=64
MAX_CHOICES=48
MAX_NESTING=24
MAX_ARMS=64

class Unsupported(ValueError):pass
class Budget(Exception):pass

@dataclass
class Decision:
    token:object
    name:str
    # (label token, literal values, positive membership, display, statements)
    arms:list

def literal(t):
    if t.text.startswith("'"):return t.text[1:-1].replace("''","'")
    if t.key.isdigit():return str(int(t.key)) if len(t.key)<19 else t.key
    if t.key in ('true','false'):return t.key
    raise Unsupported('條件值不是可辨識的常值')

def identifier(t):
    if not re.fullmatch(r'[^\W\d]\w*',t.text):raise Unsupported('無法辨識分支變數')
    return t.text

class Parser:
    def __init__(self,body):
        self.body=body
        self.i=0

    def peek(self):
        return self.body[self.i].key if self.i<len(self.body) else ''

    def take(self,key=None):
        if not self.peek() or key and key!=self.peek():raise Unsupported('分支或區塊結構不完整')
        self.i+=1
        return self.body[self.i-1]

    def sequence(self,depth=0):
        out=[]
        while self.peek() not in ('','end','else'):
            if self.peek()==';':self.take();continue
            out.extend(self.statement(depth))
            if self.peek() not in ('',';','end','else'):raise Unsupported('無法識別陳述式邊界')
        return out

    def statement(self,depth):
        if depth>=MAX_NESTING:raise Unsupported('巢狀分支過深')
        k=self.peek()
        if k=='begin':
            self.take()
            items=self.sequence(depth+1)
            self.take('end')
            return items
        if k=='if':
            anchor=self.take()
            cond=[]
            while self.peek()!='then':cond.append(self.take())
            self.take('then')
            negate=False
            while cond:
                if cond[0].key=='not':
                    negate=not negate
                    cond=cond[1:]
                    if len(cond)>1 and cond[0].key!='(':raise Unsupported('需核對 NOT 優先順序')
                elif cond[0].key=='(' and cond[-1].key==')':cond=cond[1:-1]
                else:break
            if not cond:raise Unsupported('空白條件')
            name=identifier(cond[0])
            if len(cond)==1:
                label=name
                values=('true',)
            elif len(cond) in (3,4) and ''.join(t.key for t in cond[1:-1]) in ('=','<>'):
                if cond[1].key=='<':negate=not negate
                label=name+' = '+cond[-1].text
                values=(literal(cond[-1]),)
            else:raise Unsupported('複合條件或含函式的條件')
            yes=self.statement(depth+1)
            no=[]
            if self.peek()=='else':
                self.take()
                no=self.statement(depth+1)
            arms=[]
            for positive,items in [(not negate,yes),(negate,no)]:
                arms.append((anchor,values,positive,label if positive else 'NOT ('+label+')',items))
            return [Decision(anchor,name,arms)]
        if k=='case':
            anchor=self.take()
            name=identifier(self.take())
            self.take('of')
            arms=[];seen=[];display=[]
            while self.peek() not in ('end','else'):
                if len(arms)>=MAX_ARMS:raise Unsupported('CASE 分支過多')
                mark=self.body[self.i] if self.peek() else anchor
                values=[];labels=[]
                while True:
                    t=self.take()
                    v=literal(t)
                    if len(seen)>=256:raise Unsupported('CASE 標籤過多')
                    if v in seen:raise Unsupported('CASE 標籤重複')
                    values.append(v);seen.append(v);labels.append(t.text);display.append(t.text)
                    if self.peek()!=',':break
                    self.take()
                self.take(':')
                label=name+(' = '+labels[0] if len(labels)==1 else ' IN ('+', '.join(labels)+')')
                arms.append((mark,tuple(values),True,label,self.statement(depth+1)))
                if self.peek()==';':self.take()
                elif self.peek() not in ('end','else'):raise Unsupported('CASE 標籤不完整')
            if not arms:raise Unsupported('空白 CASE')
            mark=anchor;other=[]
            if self.peek()=='else':
                mark=self.take()
                other=self.sequence(depth+1)
            self.take('end')
            arms.append((mark,tuple(seen),False,name+' NOT IN ('+', '.join(display)+')',other))
            return [Decision(anchor,name,arms)]
        if k in ('','else','end'):raise Unsupported('缺少分支內容')
        start=self.i
        while self.peek() not in ('',';','else','end'):
            if self.peek() in ('if','begin','case','then'):raise Unsupported('無法判定條件範圍')
            self.take()
        part=self.body[start:self.i]
        if k=='exit' and len(part)>1:raise Unsupported('帶回傳值的 Exit')
        return [part] if part else []       # 5: ;

    def parse(self):
        body=self.sequence()
        if self.peek():raise Unsupported('區塊結尾不符')
        return body

class Paths:
    """A path prefix owns its events. The next replay reuses that prefix."""
    def __init__(self):
        self.todo=[()]
        self.n=0
        self.reported=set()
        self.entered=set()

    def start(self):
        if self.n>=MAX_PATHS:raise Budget('入口方法展開超過 64 條路徑')
        self.n+=1
        self.plan=self.todo.pop()
        self.choices=()
        self.trail=[]
        self.facts={}
        self.calls=self.events=0

    def fresh(self,call=False):
        if call:
            self.calls+=1
            key=(self.calls,self.choices)
            seen=self.entered
        else:
            self.events+=1
            key=(self.events,self.choices)
            seen=self.reported
        if key in seen:return False
        seen.add(key)
        return True

    def decide(self,m,node,env,unbound):
        if len(self.trail)>=MAX_CHOICES:raise Budget('單一路徑超過 48 個分支判斷')
        name=node.name.casefold()
        if name not in env:env[name]=unbound(node)
        value=env[name]
        binding=value.binding
        allowed,denied=self.facts.get(binding,(None,set()))
        if value and not value.reason and '\x01' not in value.text:
            allowed={value.text}
        elif name in ('true','false'):allowed={name}
        elif m.types.get(name) in ('boolean','longbool','wordbool','bytebool') and allowed is None:
            allowed={'true','false'}-denied
        choices=[]
        for idx,(token,values,positive,label,body) in enumerate(node.arms):
            pool=set(values)
            if positive:
                keep=(pool if allowed is None else pool & allowed)-denied
                reject=denied
            else:
                keep=None if allowed is None else allowed-pool
                reject=denied|pool
            if keep is not None and not keep:continue
            choices.append((idx,token,label,body,keep,reject))
        if not choices:raise Budget('無可行分支，請核對條件')
        n=len(self.choices)
        if n<len(self.plan):
            chosen=next((x for x in choices if x[0]==self.plan[n]),None)
            if chosen is None:raise Budget('分支重跑結果不一致')
        else:
            chosen=choices[0]
            for alt in reversed(choices[1:]):self.todo.append(self.choices+(alt[0],))
        idx,token,label,body,keep,reject=chosen
        self.choices+=(idx,)
        self.facts[binding]=(keep,reject)
        self.trail.append(dict(path=m.path,symbol=m.symbol,line=token.line,kind='branch',detail=label,
                               test_line=node.token.line,branch_type=node.token.key,
                               basis='literal' if value and not value.reason and '\x01' not in value.text else 'path'))
        return body

    def walk(self,m,env,unbound):
        def visit(items):
            for item in items:
                if isinstance(item,Decision):
                    yield from visit(self.decide(m,item,env,unbound))
                else:yield item
        yield from visit(m.program)
