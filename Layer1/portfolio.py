"""Fleet and review operations; all mutations participate in the Hub transaction."""
import csv
import io
from collections import Counter
import jobs
import hub_index
from team_guard import check, SECRET

SCHEMA="""
CREATE INDEX IF NOT EXISTS latest_queue ON queue(sid,id);
CREATE INDEX IF NOT EXISTS waiting_queue ON queue(status,id);
CREATE TABLE IF NOT EXISTS feedback(
 id INTEGER PRIMARY KEY, sid INTEGER, snap INTEGER, uid TEXT, fp TEXT, actor TEXT,
 status TEXT, category TEXT, note TEXT, created TEXT);
CREATE INDEX IF NOT EXISTS feedback_by_card ON feedback(sid,uid,id);
"""
CATEGORIES={'verified','wrong_target','missing','stale','other'}
LIMIT=1000


def record(db,sid,snap,uid,fp,actor,o):
    note=jobs.field(o,'note',300)
    tag=o.get('category','verified' if o['status']=='pass' else 'other')
    check(tag in CATEGORIES and (tag=='verified')==(o['status']=='pass'),'請選擇相符的評卡原因')
    check(o.get('snap',snap)==snap,'版本有異動，請重閱')
    check(not SECRET.search(note),'備註請勿放入帳密或金鑰')
    db.execute('''insert into feedback(sid,snap,uid,fp,actor,status,category,note,created)
                  values(?,?,?,?,?,?,?,?,?)''',(sid,snap,uid,fp,actor,o['status'],tag,note,jobs.now()))


def history(db,sid,snap,uid):
    row=db.execute('''select fp from cards c join snapshots s on s.id=c.snap
                      where s.sid=? and c.snap=? and uid=?''',(sid,snap,uid)).fetchone()
    check(row,'卡片不屬於此版本')
    return dict(items=[dict(r) for r in db.execute('''select snap,actor,status,category,note,created,fp=? as same
        from feedback where sid=? and uid=? order by id desc limit 50''',(row[0],sid,uid))])


def quality(db,sid,cards,snap):
    kinds={}
    old={uid for uid, in db.execute('select distinct uid from reviews where sid=?',(sid,))}
    flagged=[]
    for c in cards.values():
        status=c['status'] or 'open'
        bucket=kinds.setdefault(c['kind'],Counter())
        bucket[status]+=1
        if status=='open' and c['id'] in old:bucket['changed']+=1
        if status=='fail' and len(flagged)<30:
            flagged.append(dict(id=c['id'],name=c['name'],file=c['file'],line=c['line']))
    recent=[dict(r) for r in db.execute('''select f.uid,f.actor,f.category,f.note,f.created,f.snap,f.status
       from feedback f join cards c on f.uid=c.uid and c.fp=f.fp
       where f.sid=? and c.snap=? order by f.id desc limit 20''',(sid,snap))]
    return dict(by_kind=kinds,flagged=flagged,recent=recent)


def listing(db,o):
    word=jobs.field(o,'filter',120).casefold()
    site=jobs.field(o,'site',120).casefold()
    status=jobs.field(o,'status',16)
    start=max(0,int(o.get('offset',0)))
    counts=Counter()
    items=[]
    # One row and one latest snapshot per system; no card bodies. The row tells of the job that runs, else of the one
    # that waits, else of the last one. A request withdrawn before it started says nothing about the system.
    for r in db.execute("""select s.id,s.name,s.site,s.branch,length(s.repo)>0 live,
            q.id job,q.status,q.detail,t.id snap,t.rev,t.created,
            (select min(id) from queue where sid=s.id and status='queued' and id<>q.id) waiting,
            json_extract(t.stats,'$.cards') cards,json_extract(t.stats,'$.gaps') gaps,
            json_extract(t.stats,'$.changes') changes
        from systems s
        left join queue q on q.id=(select id from queue where sid=s.id
            order by status='running' desc,status='queued' desc,status='cancelled' and attempts=0,id desc limit 1)
        left join snapshots t on t.id=(select max(id) from snapshots where sid=s.id)
        order by s.name,s.site,s.branch,s.id"""):
        if site and site!=r['site'].casefold():continue
        if word and not any(word in str(r[k]).casefold() for k in ('id','site','name','branch')):continue
        item=dict(r)
        state=item['status'] or ('import' if not item['live'] else 'new')
        counts['all']+=1
        counts[state]+=1
        if item['snap']:counts['indexed']+=1
        if item['gaps']:counts['gaps']+=1
        if status and not (state==status or status=='queued' and item['waiting'] or status=='gaps' and item['gaps'] or status=='indexed' and item['snap']):continue
        item['status']=state
        items.append(item)
    return dict(counts=counts,total=len(items),offset=start,items=items[start:start+25])


def schedule(hub,db,ids):
    check(isinstance(ids,list) and 0<len(ids)<=LIMIT and all(type(v)==int for v in ids),'請選取 1–1000 個系統')
    available={r[0] for r in db.execute("select id from systems where repo<>''")}
    check(set(ids)<=available,'包含不存在的系統或固定快照')
    busy={r[0] for r in db.execute("select sid from queue where status in ('running','queued')")}
    pending=[v for v in dict.fromkeys(ids) if v not in busy]
    n=db.execute("select count(*) from queue where status='queued'").fetchone()[0]
    check(len(pending)+n<=LIMIT,'等候佇列超過 1000 筆，請稍後重試')
    db.executemany("insert into queue(sid,status,created) values(?,'queued',?)",[(i,jobs.now()) for i in pending])
    if pending:hub.wake()
    return dict(queued=len(pending),skipped=len(ids)-len(pending))


def manage(hub,db,o):
    if o['action']=='schedule':
        return schedule(hub,db,o.get('ids'))
    data=o.get('csv')
    check(isinstance(data,str) and 0<len(data)<=900000,'請貼上 CSV')
    reader=csv.DictReader(io.StringIO(data.lstrip('\ufeff')),strict=True)
    check(reader.fieldnames==['name','site','repo','branch'],'首列須為 name,site,repo,branch')
    known={(n,s,b):r for n,s,r,b in db.execute('select name,site,repo,branch from systems')}
    proposed=[]
    branches=set()
    total=0
    for row in reader:
        total+=1
        check(total<=LIMIT and None not in row,'最多 1000 筆，請檢查每列欄數')
        try:
            name,site,branch=[jobs.field(row,k,120) for k in ('name','site','branch')]
            check(name and site and branch and branch!='HEAD' and not branch.startswith(('-','refs/')),'名稱、站點或短分支無效')
            repo=jobs.source_info(jobs.field(row,'repo',1600))[0]
            if branch not in branches:
                jobs.git(hub.manager.root,'check-ref-format','refs/heads/'+branch)
                branches.add(branch)
            k=(name,site,branch)
            if k in known:
                check(known[k]==repo,'同名系統、站點及分支已有其他來源')
                continue
            known[k]=repo
            proposed.append((name,site,repo,branch))
        except ValueError as e:raise ValueError('CSV 第 %s 行 · %s'%(reader.line_num,e)) from e
    check(total,'沒有系統資料')
    summary=dict(total=total,added=len(proposed),skipped=total-len(proposed),
                 sample=[dict(name=n,site=s,branch=b) for n,s,r,b in proposed[:8]],
                 digest=hub_index.digest([data,proposed]))
    if o['action']=='bulk_preview':return summary
    check(o.get('digest')==summary['digest'],'匯入範圍已變更，請重新預覽')
    ids=[db.execute('insert into systems(name,site,repo,branch) values(?,?,?,?)',r).lastrowid for r in proposed]
    if ids:schedule(hub,db,ids)
    return summary
