"""Feed finite tables to the formal search, separately with and without a prefix condition."""
from pathlib import Path
import json,sys,subprocess
from collections import Counter
from quotient import bindings

def projected_paths(graph,julia,root):
    model=graph["model"]
    reduced=graph["rebound"]
    states=graph["states"]
    one=lambda values:[value+1 for value in values]
    lines=[[len(model["members"]),len(model["laws"]),len(reduced["distance"]),len(states),reduced["mapping"][0]+1]]
    lines.extend(group[0] for group in model["members"])
    lines.extend(one(law["move"]) for law in model["laws"])
    lines.append(one(model["targets"]))
    lines.extend(one(row) for row in reduced["action"])
    for index,state in enumerate(states):
        role_order,choices=bindings(model,state)
        assert [list(item) for item in role_order]==graph["roles"]
        category=reduced["mapping"][index+2]
        lines.extend(([category+1,reduced["distance"][category],*one(choices)],one(state)))
    request="".join(" ".join(map(str,row))+"\n" for row in lines)
    answer=subprocess.run([julia,"--startup-file=no",str(Path(__file__).with_name("compare.jl")),root],
                          input=request,text=True,capture_output=True)
    if answer.returncode:
        raise RuntimeError(answer.stderr)
    results=[{} for state in states]
    for line in answer.stdout.splitlines():
        index,purpose,status,*values=line.split()
        size,expanded,generated,blocked,*path=map(int,values)
        state=states[int(index)]
        held,=set(state)&set(model["targets"])
        missing=[]
        for offset,action in enumerate(path,1):
            state=sorted(model["laws"][action]["move"][site] for site in state)
            if held not in state:
                missing.append(offset)
        if status=="reached":
            assert state==sorted(model["targets"])
        if purpose=="maintained":
            assert not missing
        results[int(index)][purpose]=dict(status=status,states=size,expanded=expanded,generated=generated,
                                       blocked=blocked,path=path,missing=missing)
    assert all(len(row)==2 for row in results)
    return results

if __name__=="__main__":
    graph,julia,root,outfile=sys.argv[1:]
    records=projected_paths(json.loads(Path(graph).read_text()),julia,root)
    for purpose in ["terminal","maintained"]:
        print(purpose,Counter((row[purpose]["status"],bool(row[purpose]["missing"])) for row in records))
        print("expanded,generated,blocked",*[sum(row[purpose][key] for row in records) for key in
                                              ["expanded","generated","blocked"]])
    print("steps over all terminal queries",sum(len(row["terminal"]["path"]) for row in records))
    Path(outfile).write_text(json.dumps(records,separators=(",",":"))+"\n")
