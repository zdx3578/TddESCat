"""Independently audit the terminal-only game log. Only standard-library dependencies."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import gzip,json,sys

def restore(path):
    with gzip.open(path) as stream:
        record=json.loads(next(stream))
        assert record["kind"]=="commit"
        samples=[]
        runs=[[] for plan in record["plans"]]
        outcomes=[]
        end=None
        for row in map(json.loads,stream):
            assert end is None
            if row["kind"]=="sample":
                assert row["sample"]==len(samples)
                samples.append((row["header"],row["images"]))
            elif row["kind"]=="occurrence":
                run=runs[row["trial"]]
                assert row["step"]==len(run)+1
                run.append(samples[row["sample"]])
            elif row["kind"]=="outcome":
                assert row["trial"]==len(outcomes)
                outcomes.append(row)
            else:
                assert row["kind"]=="done"
                end=row
    assert end is not None
    return record,runs,outcomes,end

def verify(root):
    graph=(root/"quotient.json").read_bytes()
    choices=(root/"purposes.json").read_bytes()
    earlier,paths,_,_=restore(root/"probes.jsonl.gz")
    prefix={}
    for plan,path in zip(earlier["plans"],paths,strict=True):
        shared=path[:plan["cut"]]
        assert prefix.setdefault(plan["state"],shared)==shared
    record,runs,outcomes,end=restore(root/"endpoints.jsonl.gz")
    assert earlier["game"]==record["game"] and earlier["source"]==record["source"]
    assert sha256(graph).hexdigest()==record["graph"]==earlier["graph_sha256"]
    assert sha256(choices).hexdigest()==record["paths"]
    model=json.loads(graph)["model"]
    states=json.loads(graph)["states"]
    stats=Counter()
    for index,(plan,run,outcome,options) in enumerate(zip(record["plans"],runs,outcomes,json.loads(choices),strict=True)):
        cut=plan["cut"]
        assert plan["state"]==index and run[:cut]==prefix[index]
        assert len(run)==outcome["issued"] and outcome["advance"]
        held,=set(states[index])&set(model["targets"])
        assert plan["held"]==held
        missing=[]
        previous=None
        for step,((header,frames),(action,forecast)) in enumerate(zip(run,plan["forecasts"],strict=True),1):
            echo=header["action_input"]
            assert [echo["id"],echo["data"]["x"],echo["data"]["y"]]==model["laws"][action]["command"]
            assert header["levels_completed"]==record["base"]+int(step==len(run))
            for group,color in zip(model["members"],forecast,strict=True):
                assert all(frames[0][row][col]==color for col,row in group)
            if previous is not None:
                move=model["laws"][action]["move"]
                assert all(forecast[dest]==previous[source] for source,dest in enumerate(move))
            previous=forecast
            positions=[slot for slot,value in enumerate(forecast) if value==model["color"]]
            if step==cut:
                assert positions==states[index]
            if step>cut:
                assert action==options["terminal"]["path"][step-cut-1]
                if held not in positions:
                    missing.append(step-cut)
                assert (set(positions)==set(model["targets"]))==(step==len(run))
        assert len(run)==cut+len(options["terminal"]["path"])
        assert missing==plan["missing"]==outcome["missing"]==options["terminal"]["missing"]
        assert (options["maintained"]["status"]=="reached")==bool(not missing)
        stats["runs"]+=1
        stats["loss"]+=int(bool(missing))
        stats["steps"]+=len(run)
        stats["terminal_steps"]+=len(run)-cut
        stats["post_loss_paths"]+=(len(run)-cut)*bool(missing)
    assert stats["loss"]==end["results"]["lost_then_advanced"] and stats["runs"]==end["results"]["advanced"]
    print(dict(stats))
if __name__=="__main__":
    verify(Path(sys.argv[1]))
