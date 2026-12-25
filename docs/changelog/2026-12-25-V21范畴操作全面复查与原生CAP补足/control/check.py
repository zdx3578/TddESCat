"""Pure Python receipt audit. The plaintext gzip stream is an ordered event log."""
import sys,json,gzip,hashlib
from collections import Counter
from pathlib import Path
from quotient import load_graph,bindings

def verify(prior,graph_file,log):
    model,states,_,old=load_graph(prior)
    graph=json.loads(graph_file.read_bytes())
    assert graph["model"]==model and graph["states"]==list(map(list,states))
    reduced=graph["rebound"]
    with gzip.open(log) as stream:
        commit=json.loads(next(stream))
        assert commit["kind"]=="commit"
        assert commit["graph_sha256"]==hashlib.sha256(graph_file.read_bytes()).hexdigest()
        paths=[[] for plan in commit["plans"]]
        samples={}
        end=None
        for event in map(json.loads,stream):
            assert end is None
            if event["kind"]=="sample":
                assert event["sample"]==len(samples)
                samples[event["sample"]]=event
            elif event["kind"]=="occurrence":
                path=paths[event["trial"]]
                assert event["step"]==len(path)+1
                path.append(samples[event["sample"]])
            else:
                assert event["kind"]=="done"
                end=event
    def read(sample):
        colors=[]
        for group in model["members"]:
            color,={sample["images"][0][row][column] for column,row in group}
            colors.append(color)
        return tuple(colors)
    def extract(colors):
        return tuple(idx for idx,value in enumerate(colors) if value==model["color"])
    counts=Counter()
    census=Counter()
    seen=set()
    prefixes={}
    layouts=[]
    for plan,trial in zip(commit["plans"],paths,strict=True):
        cut=plan["cut"]
        state=states[plan["state"]]
        start=read(trial[cut-1])
        assert extract(start)==state and tuple(old[state])!=start
        if state not in prefixes:
            layouts.append(sum(now!=prior for now,prior in zip(start,old[state],strict=True)))
        assert prefixes.setdefault(state,trial[:cut])==trial[:cut]
        held,=set(state)&set(model["targets"])
        assert held==plan["held"]
        _,binder=bindings(model,state)
        role=plan["role"]
        assert plan["forecasts"][cut][0]==binder[role]
        assert (state,role) not in seen
        seen.add((state,role))
        category=reduced["mapping"][2+states.index(state)]
        remaining=reduced["distance"][category]
        chosen=remaining>0 and role in reduced["common"][str(remaining)]
        assert chosen==plan["chosen"] and remaining==plan["distance"]
        assert len(trial)==len(plan["forecasts"])==cut+(remaining if chosen else 1)
        counts["steps"]+=len(trial)
        for position,(sample,(action,values)) in enumerate(zip(trial,plan["forecasts"],strict=True)):
            header=sample["header"]
            echo=header["action_input"]
            assert [echo["id"],echo["data"]["x"],echo["data"]["y"]]==model["laws"][action]["command"]
            assert list(read(sample))==values
            assert header["levels_completed"]==commit["base"]+int(chosen and position+1==len(trial))
            if position<cut:
                continue
            occupied=extract(values)
            target=0 if held not in occupied else 1 if set(occupied)==set(model["targets"]) else 2+states.index(occupied)
            if position==cut:
                census[held in occupied,occupied!=state,chosen,role]+=1
                assert plan["first_class"]==reduced["mapping"][target]
            if chosen:
                role,=reduced["common"][str(remaining)]
                assert binder[role]==action and held in occupied
                remaining-=1
                counts["retained_steps"]+=1
            assert reduced["action"][role][category]==reduced["mapping"][target]
            category=reduced["mapping"][target]
            if chosen:
                assert reduced["distance"][category]==remaining
        counts["chosen"]+=int(chosen)
    assert len(seen)==len(states)*len(graph["roles"])==len(paths)
    assert end["totals"]["test_actions"]==counts["steps"]
    print("states, trials, changed slots min..max",len(prefixes),len(paths),min(layouts),max(layouts))
    print("held,changed,chosen,role",sorted(census.items()))
    print(dict(counts))
if __name__=="__main__":
    verify(*map(Path,sys.argv[1:]))
