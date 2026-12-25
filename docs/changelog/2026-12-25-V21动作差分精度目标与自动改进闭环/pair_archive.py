"""Pair frozen public dispatches with the continuous-action census, without a new rollout."""
import csv,gzip,json,sys
from collections import Counter
from pathlib import Path

def compare(live,formal):
    counts=Counter()
    with gzip.open(formal,"rt") as stream:
        census={(row["game"],int(row["step"])):row for row in csv.DictReader(stream)}
    assert len(census)==7263
    for path in sorted(live.glob("*.jsonl.gz")):
        game=path.name.split(".")[0]
        forecast=None
        before=None
        for event in map(json.loads,gzip.open(path)):
            kind,step,values=event["kind"],event["number"],event["value"]
            if kind=="dispatch":
                assert forecast is None
                command=values["action"]
                forecast=values["forecast"]
                route=values["route"]
                assert forecast["command"]==command
                additions=[route["transfer"]["inserted"],route["context"]["spatial"]["added"],route["context"]["local_edits"]]
                edits={tuple(edit[1:]) for edit in forecast["edits"] if edit[0]==0}
                assert len(edits)==forecast["predicted"]
            elif kind=="receipt":
                after=values["frame"][-1]
                if (game,step) in census:
                    row=census.pop((game,step))
                    echo=values["action_input"]
                    assert forecast is not None and [echo["id"],echo["data"].get("x",-1),echo["data"].get("y",-1)]==command
                    assert int(row["command"])==command[0]
                    assert all(before[vertical][horizontal]==old and old!=new for horizontal,vertical,old,new in edits)
                    hits={edit for edit in edits if after[edit[1]][edit[0]]==edit[3]}
                    changed=sum(left!=right for old,new in zip(before,after,strict=True) for left,right in zip(old,new,strict=True))
                    assert int(row["changes"])==changed
                    counts["actual"]+=changed
                    counts["continuous"]+=1
                    counts["nonempty"]+=int(changed>0)
                    right=bool(changed and len(hits)==len(edits)==changed)
                    formal_right=bool(changed and int(row["exact"]))
                    counts["diagnostic_only"]+=int(right and not formal_right)
                    counts["common_only"]+=int(formal_right and not right)
                    counts["together"]+=int(right and formal_right)
                    counts["neither_nonempty"]+=int(changed and not right and not formal_right)
                    counts["diagnostic_hits"]+=len(hits)
                    counts["diagnostic_wrong"]+=len(edits)-len(hits)
                    counts["common_hits"]+=int(row["hits"])
                    counts["common_wrong"]+=int(row["wrong"])
                    pending=edits.copy()
                    for source,group in zip(("transfer","spatial","local"),additions,strict=True):
                        included=set(map(tuple,group))
                        assert included<=pending
                        pending-=included
                        counts[source+"_hit"]+=len(included&hits)
                        counts[source+"_wrong"]+=len(included-hits)
                    counts["residual_scores_equal_base"]+=int(
                        len(pending&hits)==int(row["base_hits"]) and len(pending-hits)==int(row["base_wrong"]))
                forecast=None
                before=after
    assert not census
    return counts
if __name__=="__main__":
    print(json.dumps(compare(*map(Path,sys.argv[1:])),sort_keys=True,indent=2))
