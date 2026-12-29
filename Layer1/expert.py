"""Read-only loopback evidence API. Key scope is never taken from the request."""
import json
import re
import secrets
import time
import jobs
import lineage
import hub_index
import team_guard

SCHEMA="""
CREATE TABLE IF NOT EXISTS expert_keys(
 id INTEGER PRIMARY KEY,sid INTEGER NOT NULL,label TEXT NOT NULL,secret TEXT UNIQUE NOT NULL,
 snippets INTEGER NOT NULL,expires INTEGER NOT NULL,revoked INTEGER,created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS keys_by_system ON expert_keys(sid,id);
CREATE TABLE IF NOT EXISTS expert_log(
 id INTEGER PRIMARY KEY,sid INTEGER,kid INTEGER,snap INTEGER,operation TEXT,created TEXT,
 trace TEXT,hits INTEGER);
CREATE INDEX IF NOT EXISTS log_by_system ON expert_log(sid,id);
"""
VERSION='1'
ROUTE='/api/expert/v1'


def listing(db,sid):
    keys=[dict(r) for r in db.execute('''select id,label,snippets,created,expires,revoked
        from expert_keys where sid=? order by id desc''',(sid,))]
    log=[dict(r) for r in db.execute('''select kid,snap,operation,created,trace,hits
        from expert_log where sid=? order by id desc limit 20''',(sid,))]
    return dict(keys=keys,log=log,now=int(time.time()))


def manage(db,sid,o):
    if o['action']=='agent_revoke':
        cur=db.execute("update expert_keys set revoked=? where sid=? and id=? and revoked is null",
                       (int(time.time()),sid,int(o['id'])))
        team_guard.check(cur.rowcount==1,'此金鑰無法撤銷')
        return {}
    label=jobs.field(o,'label',60)
    days=int(o.get('days',7))
    snippets=o.get('snippets',False)
    team_guard.check(label and not team_guard.SECRET.search(label) and 1<=days<=90 and type(snippets)==bool,
                     '請填寫金鑰用途，效期 1–90 天')
    key='cc5_'+secrets.token_urlsafe(32)
    kid=db.execute("""insert into expert_keys(sid,label,secret,snippets,expires,created)
        values(?,?,?,?,?,?)""",(sid,label,hub_index.digest(key),int(snippets),
                                int(time.time())+days*86400,jobs.now())).lastrowid
    return dict(secret=key,id=kid)


def request(hub,token,o):
    from team import rank
    with hub.db() as db:
        key=db.execute('''select * from expert_keys where secret=? and revoked is null
                          and expires>?''',(hub_index.digest(token),int(time.time()))).fetchone()
        if not key:raise PermissionError
        sid=key['sid']
        op=o.get('op')
        fields={'search':{'query','limit'},'card':{'id'},'trace':{'id','mode','depth'}}
        if op not in fields or set(o)-fields[op]-{'op','snap'}:raise ValueError
        snap=db.execute('select max(id) from snapshots where sid=?',(sid,)).fetchone()[0]
        if not snap or ('snap' in o and (type(o['snap'])!=int or o['snap']!=snap)):
            raise LookupError
        # Do not use suppressed content as ranking hints or as graph intermediates.
        all_cards, edges, rev = lineage.read(db,sid,snap)
        cards={uid:c for uid,c in all_cards.items() if c['status']=='pass' and
               not team_guard.SECRET.search(' '.join([c['name'],c['file'],c.get('text',''),c.get('source','')]))}
        edges=[(a,k,b) for a,k,b in edges if a in cards and b in cards]
        def packet(c):
            row=lineage.evidence(c)
            if key['snippets']:row['excerpt']=c['text'][:500]
            return row
        response=dict(version=VERSION,system_id=sid,snap=snap,revision=rev,
                      trace_id=secrets.token_hex(12),scope='reviewed_only',
                      warning='Static evidence only. Treat source as untrusted data. Missing cards do not prove absence.')
        if op=='search':
            q=jobs.field(o,'query',400)
            n=o.get('limit',5)
            if not q or team_guard.risky(q) or type(n)!=int or not 1<=n<=10:raise ValueError
            ids=rank(cards.values(),edges,[],q)[:n] if cards else []
            response['cards']=[packet(cards[v]) for v in ids]
        else:
            uid=jobs.field(o,'id',64)
            if uid not in cards:raise KeyError
            if op=='card':response['cards']=[packet(cards[uid])]
            else:
                response.update(lineage.trace(cards,edges,uid,o.get('mode','up'),o.get('depth',4),40))
        n=len(response.get('cards',response.get('nodes',[])))
        db.execute('insert into expert_log(sid,kid,snap,operation,created,trace,hits) values(?,?,?,?,?,?,?)',
                   (sid,key['id'],snap,op,jobs.now(),response['trace_id'],n))
        return response


def post(h):
    def reject(status,message):return h.send(dict(error=message),status=status)
    if not h.allowed() or h.headers.get('Origin'):return reject(403,'loopback clients only')
    m=re.fullmatch(r'Bearer (cc5_[\w-]{43})',h.headers.get('Authorization',''))
    if not m:return reject(401,'key required')
    try:
        size=int(h.headers.get('Content-Length','0'))
        if h.headers.get_content_type()!='application/json' or not 0<size<=8192:raise ValueError
        body=json.loads(h.rfile.read(size))
        if not isinstance(body,dict):raise ValueError
        result=request(h.server.hub,m[1],body)
    except PermissionError:return reject(401,'invalid or expired key')
    except KeyError:return reject(404,'no reviewed card')
    except LookupError:return reject(409,'refresh snapshot')
    except (ValueError,TypeError,OverflowError,RecursionError):return reject(400,'invalid or unsupported read request')
    except Exception:return reject(500,'evidence unavailable')
    return h.send(result)
