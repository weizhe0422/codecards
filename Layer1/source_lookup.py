"""Snapshot-scoped, literal, read-only source search. Separate from cards and agent APIs."""
import hashlib
import json
import sqlite3
import zlib
from csharp_sql import report

SCHEMA="""
CREATE TABLE IF NOT EXISTS source_blob(
 id INTEGER PRIMARY KEY,digest TEXT UNIQUE,body BLOB NOT NULL,fast INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS source_path(
 snap INTEGER,path TEXT,blob INTEGER,PRIMARY KEY(snap,path));
CREATE TABLE IF NOT EXISTS knowledge_report(snap INTEGER PRIMARY KEY,body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sql_report(snap INTEGER PRIMARY KEY,body BLOB NOT NULL);
"""


def pieces(obj,depth=2):
    """The text that json.dumps would make, in parts. In one part a large graph would need its memory twice more."""
    encode=lambda x:json.dumps(x,ensure_ascii=False,separators=(',',':'))
    if depth and obj and isinstance(obj,dict):
        for n,(k,v) in enumerate(obj.items()):
            yield (',' if n else '{')+encode(str(k))+':'
            yield from pieces(v,depth-1)
        yield '}'
    elif depth and obj and isinstance(obj,list):
        for n in range(0,len(obj),500):yield (',' if n else '[')+encode(obj[n:n+500])[1:-1]
        yield ']'
    else:yield encode(obj)


def pack(obj):
    out=zlib.compressobj(3)
    return b''.join([*(out.compress(text.encode()) for text in pieces(obj)),out.flush()])


def knowledge(db,snap,packed=False):
    """The graph of a version. PACKED: as it is stored, zlib over JSON. Reading a large one would take gigabytes here."""
    value=db.execute('SELECT body FROM knowledge_report WHERE snap=?',(snap,)).fetchone()
    if not value:return {}
    return value[0] if packed else json.loads(zlib.decompress(value[0]))


def trigrams(db):
    """Some host SQLite builds omit the trigram tokenizer. Always support literal search there."""
    try:db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS source_tri USING fts5(body,content='',tokenize='trigram')")
    except sqlite3.OperationalError:return False
    return True


def store(db,digest,body,src,have):
    """Each distinct file is stored only once in this index."""
    old=db.execute('SELECT id FROM source_blob WHERE digest=?',(digest,)).fetchone()
    if old:return old[0]
    fast=have and '\0' not in src
    uid=db.execute('INSERT INTO source_blob(digest,body,fast) VALUES(?,?,?)',(digest,body,int(fast))).lastrowid
    if fast:db.execute('INSERT INTO source_tri(rowid,body) VALUES(?,?)',(uid,src.casefold()))
    return uid


def index(db,snap,files,rows,graph=None):
    if graph:db.execute('INSERT INTO knowledge_report VALUES(?,?)',(snap,pack(graph)))
    have=trigrams(db)
    for path,src in files.items():
        raw=src.encode()
        uid=store(db,hashlib.sha256(raw).hexdigest(),zlib.compress(raw,3),src,have)
        db.execute('INSERT INTO source_path VALUES(?,?,?)',(snap,path,uid))
    db.execute('INSERT INTO sql_report VALUES(?,?)',(snap,pack(report(rows))))


# The team index does the same in three steps, see hub_worker.py. Only the last one needs the workspace for itself.

def wrap(out,base,files,rows,graph):
    """In the worker: the reports of a version, and the texts that no earlier version has."""
    for path,src in files.items():
        raw=src.encode()
        digest=hashlib.sha256(raw).hexdigest()
        out.execute('INSERT INTO paths VALUES(?,?)',(path,digest))
        if not base.execute('SELECT 1 FROM source_blob WHERE digest=?',(digest,)).fetchall():
            out.execute('INSERT OR IGNORE INTO blobs VALUES(?,?)',(digest,zlib.compress(raw,3)))
    out.executemany('INSERT INTO parts VALUES(?,?)',[('sql',pack(report(rows))),('knowledge',pack(graph))])


def take(db,after,step=400_000):
    """In the service: copy the next texts of the attached parcel. Return where to go on, or None at the end."""
    have,size=trigrams(db),0
    for at,digest,body in db.execute('SELECT rowid,digest,body FROM parcel.blobs WHERE rowid>? ORDER BY rowid',(after,)):
        store(db,digest,body,zlib.decompress(body).decode(),have)
        size+=len(body)
        if size>step:return at


def settle(db,snap):
    """In the service, together with the new version: where its texts are, and its reports."""
    db.execute('INSERT INTO source_path SELECT ?,p.path,b.id FROM parcel.paths p JOIN source_blob b ON b.digest=p.digest',(snap,))
    for table,name in (('sql_report','sql'),('knowledge_report','knowledge')):
        db.execute(f'INSERT INTO {table} SELECT ?,body FROM parcel.parts WHERE name=?',(snap,name))


def text(db,snap,path):
    """One file of a version, as it was indexed."""
    row=db.execute('SELECT b.body FROM source_path p JOIN source_blob b ON p.blob=b.id WHERE p.snap=? AND p.path=?',(snap,path)).fetchone()
    return zlib.decompress(row[0]).decode() if row else ''


def search(db,snap,query,offset=0,page=30):
    word=query.casefold()
    if not word or '\0' in word:return dict(items=[],more=False,offset=0)
    sql='SELECT p.path,b.body FROM source_path p JOIN source_blob b ON p.blob=b.id WHERE p.snap=?'
    order=' ORDER BY p.path'
    result=None
    if len(word)>=3:
        try:
            result=db.execute(sql+""" AND (NOT b.fast OR b.id IN
                (SELECT rowid FROM source_tri WHERE source_tri MATCH ?))"""+order,
                (snap,'"'+word.replace('"','""')+'"'))
        except sqlite3.OperationalError:pass
    if result is None:result=db.execute(sql+order,(snap,))
    items=[]
    skip=max(0,offset)
    for path,body in result:
        for i,line in enumerate(zlib.decompress(body).decode().splitlines(),1):
            at=line.casefold().find(word)
            if at<0:continue
            if skip:
                skip-=1
                continue
            if len(items)==page:return dict(items=items,more=True,offset=offset)
            left=max(0,at-100)
            items.append(dict(file=path,line=i,text=('…' if left else '')+line[left:at+len(word)+180]))
    return dict(items=items,more=False,offset=offset)


def coverage(db,snap,group='',offset=0):
    item=db.execute('SELECT body FROM sql_report WHERE snap=?',(snap,)).fetchone()
    if not item:return None
    d=json.loads(zlib.decompress(item[0]))
    rows=[r for r in d['sites'] if not group or r['status']==group]
    return dict(summary=d['summary'],total=len(rows),offset=offset,group=group,
                sites=[{k:v for k,v in r.items() if k!='ast'} for r in rows[offset:offset+30]])
