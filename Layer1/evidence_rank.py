"""Rerank Team search results without ticket labels, model calls or file-specific rules."""
import math
import re
from collections import defaultdict
import retrieve

WORD = re.compile(r"[A-Za-z0-9_]+(?:[.-][A-Za-z0-9_]+)*")
NOISE = set("worked work working problem problems issue used incorrect broken fault faults doesn't doesn happen happens".split())


def identifiers(q):
    return {w.casefold() for w in WORD.findall(q) if len(w)>2 and (
        re.search(r'[._0-9-]|[a-z][A-Z]|^[A-Z]{3,}$',w))}


def rerank(index, q, details=None):
    """Local evidence matters more than incidental matches in a long routine."""
    cards, freq, _, _ = index
    base = retrieve.retrieve(index, q)
    terms = set(retrieve.terms(q)) - NOISE
    literal = identifiers(q)
    weight = {t:math.log((len(cards)+1)/(1+freq[t]))+1 for t in terms}
    denom = sum(weight.values()) or 1
    ordered = [w for w in retrieve.terms(q) if w in terms and w.isascii()]
    pairs = {a+b for a,b in zip(ordered,ordered[1:]) if len(a+b)>=6}
    ranked = []
    families = defaultdict(list)
    for pos,h in enumerate(base[:100]):
        c = cards[h['id']]
        src = c['v']['snippet']
        name = c['name']
        reasons = list(h['reasons'][:2])
        score = h['score']
        if terms:
            lines = src.splitlines()
            # A three-line window includes the condition and its error site.
            blocks = [set(retrieve.terms(line)) & terms for line in lines]
            best = max((sum(weight[t] for t in set().union(*blocks[i:i+3])) for i in range(len(blocks))),default=0)/denom
            # Keep structural/flow matches competitive with local text hits.
            score += .21*best + .23*sum(weight[t] for t in terms & c['fn'])/denom + .2*h['rerank']
            fn = name.rsplit('.',1)[-1].casefold().replace('_','')
            if fn in pairs:
                score += .68
                reasons.append('方法名符合連續詞組')
            elif sum(1 for t in terms if len(t)>=3 and t in fn)>=3:
                score += .68
                reasons.append('方法名包含多個關鍵詞')
            elif any(pair in fn for pair in pairs):
                score += .28
                reasons.append('方法名含查詢詞組')
            if any(hop['kind']=='SQL 設定候選' for hop in h['trail']):
                score += .26
            if h['rerank']>.8:score+=.2
            if best>=.55 and len(terms)>1:
                reasons.append('查詢詞集中在相鄰程式行')
        if literal:
            path = c['v']['path'].rsplit('/',1)[-1].casefold()
            found = literal & {w.casefold() for w in re.findall(r'[\w-]+', src)}
            if path in literal:
                score += 1.25
                reasons.append('檔名相符')
            if found:
                score += .52*min(2,len(found))
                reasons.append('識別字 '+', '.join(sorted(found)[:3]))
        if h['terms']: reasons.append('符合 '+', '.join(h['terms'][:5]))
        if h['graph']: reasons.append('相鄰呼叫或狀態傳遞')
        if details is not None:details[h['id']] = reasons or ['方法名相似']
        ranked.append((round(score,6),pos,h))
        families[h['path'],name].append((pos,score))
    # Related overloads share evidence but remain separate, inspectable targets.
    for j,(score,pos,h) in enumerate(ranked):
        group = families[h['path'],h['name']]
        if 1 < len(group) <= 4:
            best = max(x for _,x in group)
            if score<best and pos<20:
                ranked[j]=(round(.55*score+.45*best,6),pos,h)
                if details is not None:details[h['id']].append('同檔案多載方法')
    ranked.sort(key=lambda v:(-v[0],v[1]))
    return [dict(h,score=score) for score,_,h in ranked]+base[100:]
