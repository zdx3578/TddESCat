"""Pair deletion traces by the exact pre-action diagram, never by aggregate counts."""
from collections import Counter
from contextlib import ExitStack
import gzip
import json
from pathlib import Path

from scripts.v22_answer_balance import Balance
from tests.bench.v21_unseen_protocol import digest,require,save
from tests.bench.v22_directed_live import sha


def identity(folder):
    out=json.loads((folder/"result.json").read_bytes())
    pins=json.loads((folder/"pins.json").read_bytes())
    require(out["registration"]==digest(folder/"pins.json") and out["arm"]==pins["arm"]
            and set(pins["files"])==set(out["proofs"]),"wrong registration")
    return out,{k:v for k,v in pins.items() if k!="arm"}


def compare(a,b):
    require(a["before"]==b["before"] and a["cmd"]==b["cmd"] and a["event"]==b["event"] and
            a["plans"].keys()==b["plans"].keys(), "different issue")
    for k,(x,f) in a["plans"].items():
        y,g=b["plans"][k]
        require(x==y and f["unguarded"]==g["unguarded"],"mismatched path diagram")
        require(all(v["paths"]==["local"] for r in g["ballots"] for v in r["votes"]),
                "transferred proof in cut arm")


def paid(a,b,offer,cut,game,balance,samples,details,counts):
    require(a["event"]==b["event"]==offer["event"] and a["measured"]==b["measured"], "different receipt")
    if not a["learning"]:
        require(b["learning"] is None,"different continuity")
        return
    require(a["learning"]["fresh"]==b["learning"]["fresh"] and
            not any(t["kind"]=="generated" for t in b["learning"]["changes"]), "different origin")
    for key,item in a["measured"].items():
        x,d=offer["plans"][key]
        _,c=cut["plans"][key]
        actual=item["actual"] if item["actual"] is not None else "unrepresentable"
        main,other=d["guarded"]["answer"],c["guarded"]["answer"]
        balance.record(game,other,main,actual)
        if a["learning"]["fresh"]:
            samples.record(game,other,main,actual)
        paths={z for test in d["ballots"] for v in test["votes"] for z in v["paths"] if z!="local"}
        counts["direct_transfer"]+=bool(paths)
        counts["different_removal"]+=d["dropped"]!=c["dropped"]
        if main!=other:
            details.append(dict(game=game,role=key,event=a["event"],command=offer["cmd"],input=offer["before"],
                diagram=sha(x),fresh=a["learning"]["fresh"],actual=actual,old=other,new=main,
                methods=sorted(paths),removed=d["dropped"],original=c["dropped"]))


def match(learn,cut):
    head,q=identity(learn)
    alt,w=identity(cut)
    require(head["arm"]=="learn" and alt["arm"]=="cut" and q==w
            and head["versions"]==alt["versions"],"wrong deletion comparison")
    balance,samples,counts=Balance(),Balance(),Counter()
    details=[]
    n=0
    for game in q["files"]:
        with ExitStack() as stack:
            streams=[]
            for folder,record in ((learn,head),(cut,alt)):
                path=folder/game
                require(digest(path)==record["proofs"][game],"changed file")
                streams.append(stack.enter_context(gzip.open(path,"rb")))
            pending=None
            for ra,rb in zip(*streams,strict=True):
                a,b=json.loads(ra),json.loads(rb)
                tag=a["kind"]
                require(tag==b["kind"] and a["event"]==b["event"],"crossed arms")
                if tag=="begin":
                    require(pending is None and a==b,"changed anchor")
                elif tag=="frozen":
                    n+=1
                    require(pending is None and a["event"]==n,"prior issue not settled")
                    pending=a["data"],b["data"]
                    compare(*pending)
                else:
                    require(tag=="paid" and pending is not None,"missing issue")
                    paid(a["data"],b["data"],*pending,game,balance,samples,details,counts)
                    pending=None
            require(pending is None,"unpaid decision")
    require(n==head["count"]==alt["count"],"wrong prefix length")
    return dict(steps=n,all=balance.summarize(),fresh=samples.summarize(),exposure=counts,changes=details,
                history=True,authority=False,control=False,formal_acceptance=False)


if __name__=="__main__":
    import sys
    a,b,out=map(Path,sys.argv[1:])
    result=match(a,b)
    save(out,result)
    print(result["exposure"],result["all"]["all"],len(result["changes"]))
