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


def pack(obj):
    return zlib.compress(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode(),3)


def knowledge(db,snap):
    value=db.execute('SELECT body FROM knowledge_report WHERE snap=?',(snap,)).fetchone()
    return json.loads(zlib.decompress(value[0])) if value else {}


def index(db,snap,files,rows,graph=None):
    if graph:db.execute('INSERT INTO knowledge_report VALUES(?,?)',(snap,pack(graph)))
    # Each distinct file is stored only once in this index. Some host SQLite
    # builds omit the trigram tokenizer. Always support literal search there.
    try:
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS source_tri USING fts5(body,content='',tokenize='trigram')")
        have=True
    except sqlite3.OperationalError:have=False
    for path,src in files.items():
        raw=src.encode()
        digest=hashlib.sha256(raw).hexdigest()
        old=db.execute('SELECT id FROM source_blob WHERE digest=?',(digest,)).fetchone()
        if old:uid=old[0]
        else:
            fast=have and '\0' not in src
            uid=db.execute('INSERT INTO source_blob(digest,body,fast) VALUES(?,?,?)',
                (digest,zlib.compress(raw,3),int(fast))).lastrowid
            if fast:
                db.execute('INSERT INTO source_tri(rowid,body) VALUES(?,?)',(uid,src.casefold()))
        db.execute('INSERT INTO source_path VALUES(?,?,?)',(snap,path,uid))
    db.execute('INSERT INTO sql_report VALUES(?,?)',(snap,pack(report(rows))))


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
