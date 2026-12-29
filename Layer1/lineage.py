"""Bounded impact and data paths for one Team snapshot. Never join systems or releases."""
from collections import defaultdict, deque
from pathlib import Path
import json
import polyglot

READ = {'READS'}
WRITE = {'INSERTS', 'UPDATES', 'DELETES', 'MERGES', 'WRITES'}


def label(card):
    return polyglot.LABEL.get(polyglot.language(card['file']), Path(card['file']).suffix)


def evidence(card):
    return dict(id=card['id'], kind=card['kind'], name=card['name'], file=card['file'],
                line=card['line'], end=card['end'], language=label(card), fp=card['fp'],
                status=card.get('status') or 'open')


def graph(cards, edges, mode):
    """Impact follows dependencies in reverse, flow reverses table reads only."""
    adjacent = defaultdict(list)
    readers = defaultdict(set)
    writers = defaultdict(set)
    for a,rel,b in edges:
        if a not in cards or b not in cards or a==b:
            continue
        kind = rel.split(' ')[0]
        if mode=='up' or (mode=='flow' and kind in READ):
            adjacent[b].append((a, rel, 'reverse'))
        else:
            adjacent[a].append((b, rel, 'forward'))
        if cards[b]['kind']=='DATA' and kind in READ|WRITE:
            key = cards[b]['name'].casefold()
            (readers if kind in READ else writers)[key].add(b)
    # Live Git indexes record each table occurrence, unlike imported cards.
    # Avoid constructing a quadratic cross-product at popular tables.
    shared = {}
    if mode=='flow':
        for name in readers.keys() & writers.keys():
            targets = sorted(readers[name])
            for uid in writers[name]:
                shared[uid] = targets
    return adjacent, shared


def trace(cards, edges, uid, mode='up', depth=4, limit=80):
    if mode not in ('up','down','flow') or type(depth)!=int or not 1<=depth<=8:
        raise ValueError('請選擇上游、下游或資料流，深度為 1–8')
    if uid not in cards:
        raise ValueError('此版本無該卡片')
    adjacent, shared = graph(cards, edges, mode)
    seen = {uid:0}
    todo = deque([uid])
    nodes = [dict(evidence(cards[uid]), hop=0)]
    paths = []
    truncated = False
    while todo:
        src = todo.popleft()
        if seen[src]>=depth:
            if any(dst not in seen for dst,_,_ in adjacent[src]) or any(dst not in seen for dst in shared.get(src,())):
                truncated = True
            continue
        links = sorted(adjacent[src], key=lambda x:(x[1],cards[x[0]]['file'],cards[x[0]]['line'],x[0]))
        aliases = shared.get(src,())
        if len(aliases)>limit:truncated=True
        links.extend((v,'SAME_TABLE · CANDIDATE','forward') for v in aliases[:limit] if v!=src)
        for dst,rel,direction in links:
            if len(paths)>=limit*3 or (dst not in seen and len(nodes)>=limit):
                truncated = True
                break
            paths.append(dict(src=src, dst=dst, relation=rel, direction=direction,
                              candidate='CANDIDATE' in rel or rel in ('CALL','DATA','ERROR')))
            if dst not in seen:
                seen[dst]=seen[src]+1
                nodes.append(dict(evidence(cards[dst]),hop=seen[dst]))
                todo.append(dst)
    return dict(mode=mode,depth=depth,nodes=nodes,edges=paths,truncated=truncated)


def read(db,sid,snap):
    record=db.execute('select rev,edges from snapshots where sid=? and id=?',(sid,snap)).fetchone()
    if not record:raise ValueError('找不到此系統的指定版本')
    cards={}
    for body,status in db.execute('''select c.body,r.status from cards c left join reviews r
             on r.sid=? and r.uid=c.uid and r.fp=c.fp where c.snap=?''',(sid,snap)):
        c=json.loads(body)
        c['status']=status
        cards[c['id']]=c
    return cards,json.loads(record['edges']),record['rev']


def explore(db,sid,snap,o):
    uid=o['uid']
    cards, edges, rev = read(db,sid,snap)
    mode,depth = o.get('mode','up'),o.get('depth',4)
    result=dict(trace(cards,edges,uid,mode,depth),sid=sid,snap=snap,rev=rev)
    previous=db.execute('select max(id) from snapshots where sid=? and id<?',(sid,snap)).fetchone()[0]
    if previous:
        old, links, prior = read(db,sid,previous)
        before = trace(old,links,uid,mode,depth) if uid in old else {'nodes':[],'edges':[],'truncated':False}
        original = {c['id']:c for c in before['nodes']}
        current = {c['id'] for c in result['nodes']}
        for c in result['nodes']:
            last=original.get(c['id'])
            c['change']='+' if not last else '~' if c['fp']!=last['fp'] else '='
        def key(e):return e['src'],e['relation'],e['dst']
        a,b=map(lambda v:{key(e) for e in v['edges']},(before,result))
        result['comparison']=dict(snap=previous,rev=prior,removed=[c for k,c in original.items() if k not in current],
                                  added_links=len(b-a),removed_links=len(a-b),truncated=before['truncated'] or result['truncated'])
    return result
