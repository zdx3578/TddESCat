"""External reconstruction of the three manual filters in 6159f754.

Never import these checks into a candidate process. They are applied to the
entire pre-registered universe after the anonymous actors have committed.
"""
from itertools import combinations,product

from tests.bench.v21_unseen_protocol import require


def point(x):
    return x if x in (None,"outside") or isinstance(x,int) else tuple(x)


def arrow(rows):
    pairs={point(a):point(b) for (a,b),_ in rows}
    require(len(pairs)==len(rows) and len(pairs)>=2,"non-map")
    return pairs


def path(tables,word,x):
    for op in word:
        x=tables[op].get(x)
    return x


def laws(a,b):
    maps=a,b
    d=sorted(a.keys()|b.keys())
    words=[p for n in range(3) for p in product(range(2),repeat=n)]
    for p,q in combinations(words,2):
        if len(set(p+q))!=2 or (p and q and (p[0]==q[0] or p[-1]==q[-1])):
            continue
        table=[(x,path(maps,p,x),path(maps,q,x)) for x in d]
        filled=[(x,u,v) for x,u,v in table if None not in (u,v)]
        if len(filled)>=2 and all(u==v for x,u,v in filled):
            yield (p,q),[x for x,u,v in filled]


def exercised(a,b,words,starts):
    moved=set()
    for word in words:
        for x in starts:
            for k in word:
                end=(a,b)[k][x]
                if end!=x:
                    moved.add(k)
                x=end
    return moved==set(words[0]+words[1])


def choices(start, first, peers, requirements):
    carrier={start,*first,*first.values()}
    for q in peers.values():
        carrier.update(q)
        carrier.update(q.values())
    options=[*sorted(carrier),"outside"]
    feasible=set(range(len(options)))
    details=[]
    for index,p,q in requirements:
        valid=[]
        for j,answer in enumerate(options):
            table={**first,start:answer},peers[index]
            for x in carrier:
                u,v=path(table,p,x),path(table,q,x)
                if u is not None and v is not None and u!=v:
                    break
            else:
                valid.append(j)
        feasible.intersection_update(valid)
        details.append(valid)
    reply=options[min(feasible)] if len(feasible)==1 else None
    return (None if reply=="outside" else reply),options,details


def compare(plan,decision):
    first=arrow(plan["edges"])
    start=point(plan["source"])
    peers={i:arrow(v["edges"]) for i,v in enumerate(plan["peers"])}
    items=[]
    for k,b in peers.items():
        for pair,starts in laws(first,b):
            items.append((k,*pair,exercised(first,b,pair,starts)))
    require([(i,p,q) for i,p,q,_ in items] ==
            [(x["peer"],*map(tuple,x["paths"])) for x in plan["laws"]],"missing law")
    results={}
    # mask bits identify active hand checks, only in this scanner.
    own=any(x!=y for x,y in first.items())
    dynamic={i for i,t in peers.items() if any(x!=y for x,y in t.items())}
    for mask in range(8):
        if mask&1 and not own:
            results[mask]=dict(status="prefiltered",answer=None)
            continue
        selected=[(k,p,q) for k,p,q,used in items
                  if (not mask&2 or k in dynamic) and (not mask&4 or used)]
        relevant={k:peers[k] for k,_,_ in selected}
        ans,options,details=choices(start,first,relevant,selected)
        if not mask:
            require(options==list(map(point,plan["choices"])) and
                    details==[list(q["feasible"]) for q in plan["laws"]] and
                    ans==point(decision["unguarded"]["answer"]),"different initial solution")
        results[mask]=dict(status="evaluated",answer=ans,laws=len(selected))
    return dict(arms=results,static_self=not own,static_others=len(peers)-len(dynamic),
                unexercised=sum(not row[3] for row in items))
