import json,time,sys,argparse
from pathlib import Path
import retrieve,semantic_cards as s,validate_neural as v
import issue_bench as b
def evaluate(c,d):
    if c['revision']!=d['scope']['revision']:raise ValueError('版本不符')
    side=s.compile_semantics(d)
    ix=retrieve.index(d)
    baseline=retrieve.retrieve(ix,c['title'])
    result=s.rank(ix,side['cards'],c['title'],baseline)
    target=None
    for i,r in ix[0].items():
        e=r['v'];j=c['line']-e['start_line']
        if c['path']==e['path'] and r['name'].casefold()==c['method'].casefold() and 0<=j<=e['end_line']-e['start_line']:
            lines=e['snippet'].split('\n')
            if j<len(lines) and '-'+lines[j] in c['patch'].splitlines():target=i;break
    def rank(ls):return next((j for j,x in enumerate(ls,1) if x['id']==target),None)
    return dict(id=c['id'],title=c['title'],method=c['method'],project=c.get('project','HeidiSQL/HeidiSQL'),number=c.get('number',c['id']),
        target=target,base=rank(baseline),enriched=rank(result),total=len(ix[0]),all_cards=len(side['cards']),
        with_facts=sum(bool(x['facts']) for x in side['cards'] if x['type']=='CODE'),path=c['path'],line=c['line'],revision=c['revision'],
        top=[dict(name=x['name'],path=x['path'],line=x['start'],context=x['context']) for x in result[:5]])
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=Path('semantic-run.json'));p.add_argument('--snapshots',type=Path)
    a=p.parse_args()
    before={x['id']:x for x in b.read(b.HOME/'validation/results.json')}
    rows=[]
    for c in v.suites():
        doc=b.read(a.snapshots/(c['id']+'.json')) if a.snapshots else v.rebuild(c)
        r=evaluate(c,doc);old=before[c['id']]
        if old['ranks']['offline']!=r['base'] or r['target']!=old['target']:raise ValueError('基準或目標卡不符 '+c['id'])
        rows.append(r);print(r['id'],r['base'],r['enriched'],r['total'],r['with_facts'],flush=True)
    b.write(a.out,rows)
    base=b.HOME/'sem/metrics.json'
    if base.is_file() and base.resolve()!=a.out.resolve() and [(x['id'],x['enriched']) for x in rows]!=[(x['id'],x['enriched']) for x in b.read(base)]:raise SystemExit('本輪結果不同，請核對')
if __name__=='__main__':main()
