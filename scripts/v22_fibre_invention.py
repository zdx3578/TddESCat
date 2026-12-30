"""Independent finite relational learner. Raw public colours are pure equality atoms."""
from collections import Counter
from itertools import combinations

from scripts.v22_operational import require


def pattern(xs):
    groups={}
    return "".join(str(groups.setdefault(x,len(groups))) for x in xs)


class Graph:
    """A marked conflict endpoint, its other context, the rival endpoint and the inquiry."""
    def __init__(self,frames):
        require(len(frames)==4 and len({len(x) for x in frames})==1 and frames[0]
                and all(type(x) is bytes for x in frames),"misaligned public frames")
        self.frames=tuple(frames)
        self.words={}
        self.values={}
        for site,v in enumerate(zip(*frames,strict=True),1):
            self.words.setdefault(v,site)

    def scope(self):
        return tuple(sorted({pattern(v[:3]) for v in self.words}))

    def shapes(self,rank):
        require(rank in (1,2),"outside finite syntactic frontier")
        if rank not in self.values:
            codes={}
            if rank==1:
                for v,j in self.words.items():
                    codes.setdefault(pattern(v),[j])
            else:
                # The verifier explicitly enumerates the quotient. The independent
                # native reader searches only terms compatible with the first site.
                moving=[v for v in self.words if len(set(v))>1]
                for v,w in combinations(moving,2):
                    code=min(pattern(v+w),pattern(w+v))
                    codes.setdefault(code,[self.words[v],self.words[w]])
            self.values[rank]=codes
        return set(self.values[rank])


def interpret(node,graph):
    visits=[]
    while isinstance(node,list):
        require(len(node)==4,"unbound predicate")
        rank,code,left,right=node
        require(rank in (1,2) and len(code)==4*rank and pattern(code)==code,"malformed equality type")
        result=code in graph.shapes(rank)
        sites=graph.values[rank].get(code,[])
        visits.append([rank,code,sites])
        node=right if result else left
    require(node is None or type(node) is bool,"untyped output")
    return node,visits


def solve(observations,model=None,*,limit=2,certificates=None):
    """Refine just the old leaves that conflict. The source query has two anonymous markings."""
    unique={}
    for g,sign in observations:
        require(type(sign) is bool,"unpaid role")
        unique.setdefault((g.frames,sign),(g,sign))
    sample=list(unique.values())
    require(sample and limit in (1,2),"empty or unbounded learning problem")
    def infer(keys,prior,path):
        signs={sample[i][1] for i in keys}
        if len(signs)==1:
            return next(iter(signs))
        if isinstance(prior,list):
            rank,choice,left,right=prior
            require(rank<=limit,"incompatible ancestor")
        else:
            left=right=None
            for rank in range(1,limit+1):
                totals=Counter(sample[i][1] for i in keys)
                tally={}
                for i in keys:
                    g,sign=sample[i]
                    for code in g.shapes(rank):
                        tally.setdefault(code,Counter())[sign]+=1
                def gain(code):
                    u,v=tally[code][True],tally[code][False]
                    return u*(totals[False]-v)+v*(totals[True]-u)
                choice=min(tally,key=lambda c:(-gain(c),c),default=None)
                if choice and gain(choice)>0:
                    if certificates is not None and rank>1:
                        cells={}
                        for i in keys:
                            graph,sign=sample[i]
                            cells.setdefault((sign,choice in graph.shapes(rank)),i)
                        a,b=next((cells[True,z],cells[False,not z]) for z in (False,True)
                                 if (True,z) in cells and (False,not z) in cells)
                        first,second=sample[a][0],sample[b][0]
                        require(first.shapes(1)==second.shapes(1),"premature binary construction")
                        certificates.append(dict(path=path,choice=choice,positive=a,negative=b,
                                                 fixed=sorted(first.shapes(1))))
                    break
            else:
                return None
        active=[i for i in keys if choice in sample[i][0].shapes(rank)]
        omitted=[i for i in keys if choice not in sample[i][0].shapes(rank)]
        require(active and omitted,"missing archived support")
        return [rank,choice,infer(omitted,left,path+"0"),infer(active,right,path+"1")]
    return infer(list(range(len(sample))),model,"")


def target(b,raw,visible):
    rows,labels,events=b["rows"],b["labels"],b["events"]
    require(len(rows)==len(labels)==len(raw)==len(events)==len(set(events))==3 and
            len(b["old"])==1 and len({len(r) for r in rows})==1 and
            len({r[0] for r in rows})==1,"not a three-observation conflict")
    p,=b["old"]
    require(0<p<len(rows[0]) and all(r[p]!=-1 for r in rows) and
            rows[0][p]!=rows[1][p],"unbound or already conflicting retention")
    hits=[i for i in (0,1) if rows[i][p]==rows[2][p] and labels[i]!=labels[2]]
    require(len(hits)==1,"no uniquely failed earlier claim")
    a=hits[0]
    return [(Graph((raw[i],raw[1-a],raw[j],visible)),labels[i]) for i,j in ((a,2),(2,a))]


def invoke(program,problem):
    signs=[]
    checks=[]
    for graph,y in problem:
        answer,ps=interpret(program,graph)
        signs.append(answer)
        checks.append(ps)
    answer=problem[0][1] if signs==[True,False] else problem[1][1] if signs==[False,True] else None
    return answer,checks


def facts(problem,actual):
    require(actual is not None and actual in {v for g,v in problem},"not a real endpoint")
    return [(g,v==actual) for g,v in problem]


def induce(teachers):
    require(len(teachers)==2 and teachers[0]["role"]!=teachers[1]["role"] and
            all(t["roots"] for t in teachers) and
            not set(teachers[0]["roots"]).intersection(teachers[1]["roots"]),"dependent sources")
    sample=[fact for t in teachers for fact in facts(t["probe"],t["actual"])]
    root=solve(sample)
    require(all(invoke(root,t["probe"])[0]==t["actual"] for t in teachers),"unsupported original")
    return root


def lower(tree,history):
    if not isinstance(tree,list):
        return tree
    rank,code,left,right=tree
    a=lower(left,history)
    if not all(pattern(code[j:j+3]) in history for j in range(0,4*rank,4)):
        return a
    b=lower(right,history)
    return a if a==b else [rank,code,a,b]
