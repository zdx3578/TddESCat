"""Recheck published totals and witnesses using the pinned public inputs."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from candidates import CURRENT, actions, checked, edits, verify
from viewport import register

def slow(before,after,shape):
    previous = np.frombuffer(before,dtype=np.uint8).reshape(shape)
    current = np.frombuffer(after,dtype=np.uint8).reshape(shape)
    best = 0
    found = []
    for axis,limit in enumerate(shape):
        for offset in range(1-limit,limit):
            if offset==0:
                continue
            source = [slice(None),slice(None)]
            target = source.copy()
            source[axis] = slice(max(0,-offset),min(limit,limit-offset))
            target[axis] = slice(max(0,offset),min(limit,limit+offset))
            area = current[tuple(target)]
            same = int((area==previous[tuple(target)]).sum())
            transported = int((area==previous[tuple(source)]).sum())
            gain = transported-same
            if gain>best:
                best = gain
                found = []
            if gain==best and gain>0:
                vector = [0,0]
                vector[axis] = offset
                found.append((*vector,area.size,same,transported))
    return found[0] if len(found)==1 else None

def inspect(experiment,implementation,protocol):
    local = Path(__file__).resolve().parent.parent/"evidence"
    def read(name):
        return json.loads((local/(name+".json")).read_bytes())
    relation = read("relations")
    complete = read("candidates")
    verify(relation["eligible_events"]==complete["spans_both_axes"]["total"],"cohort")
    pairs = relation["keep_dimensions+binding+members+shift"]["witness"]
    verify(len(pairs)==2 and pairs[0]["event"][0]!=pairs[1]["event"][0],"origins")
    expanded = []
    for witness in pairs:
        name,batch,step = witness["event"]
        verify(batch=="joint","witness history")
        path = experiment/CURRENT/"joint/live"/(name+".jsonl.gz")
        manifest = json.loads((implementation/CURRENT/"surround-generated"/batch/"manifest.json").read_bytes())
        checked(manifest,path,protocol)
        hits = []
        for number,command,shape,before,frames,aligned in actions(path,protocol):
            if number!=step:
                continue
            verify(aligned and list(command)==witness["command"],"witness command")
            raw = set(edits(before,frames[-1]))
            row,column = witness["anchor"]
            old,new = witness["palette"]
            movements = set()
            # This concrete witness is checked independently from the search.
            for vertical in range(3):
                for horizontal in range(3):
                    point = (row+vertical)*shape[1]+column+horizontal
                    movements.update(((point,old,new),(point+3,new,old)))
            verify(len(movements)==18 and movements<=raw and len(raw)==witness["total"],"literal changes")
            hits.append(len(raw-movements))
        verify(len(hits)==1,"unique step")
        expanded.extend(hits)
    verify(expanded==[63,7],"local residuals")
    screen = read("development")
    path = implementation/CURRENT/"surround-fresh/public"/(screen["game"]+".jsonl.gz")
    checked(json.loads((path.parent.parent/"manifest.json").read_bytes()),path,protocol)
    checked_endpoints = checked_windows = 0
    detected = []
    for step,command,shape,before,frames,aligned in actions(path,protocol):
        if not aligned:
            continue
        measured = slow(before,frames[-1],shape)
        verify(measured==register(before,frames[-1],shape),"axis search")
        checked_endpoints+=1
        if measured:
            detected.append(step)
            for prior,after in zip((before,)+frames[:-1],frames,strict=True):
                verify(slow(prior,after,shape)==register(prior,after,shape),"adjacent shift")
                checked_windows+=1
    verify(detected==[entry["step"] for entry in screen["positive"]],"registration")
    for counts in read("triggers")["summary"].values():
        verify(counts["comparable"]==checked_endpoints and
               counts["event"]==sum(counts[key] for key in ("identified","wrong_vector",
                   "unknown_when_present","predicted_absent_when_present")) and
               checked_endpoints==sum(counts[key] for key in ("identified","wrong_vector","unknown",
                   "predicted_absent_when_present","false_trigger","correct_absence")),"denominators")
    transfer = json.loads((implementation/CURRENT/"information-state/transfer.json").read_bytes())
    rows = transfer["heldout"]
    verify(len({row["omitted"] for row in rows})==len(rows)==25,"targets")
    for row in rows:
        verify(all(name.split("-")[0]!=row["omitted"].split("-")[0] for name in row["training"]),"training")
    totals = {}
    for method in ("bound","on_conflict","state"):
        totals[method] = {field:sum(row["scores"][method][field] for row in rows)
                          for field in ("steps","answered","exact","wrong","improved","lost")}
        for field,value in totals[method].items():
            verify(value==transfer["scores"][method][field],"held-out total")
    gains = sorted((row["scores"]["on_conflict"]["improved"] for row in rows),reverse=True)
    return dict(recovered_residuals=expanded,checked_endpoints=checked_endpoints,checked_windows=checked_windows,
                methods=totals,positive_increments=[value for value in gains if value])

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment",type=Path)
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    print(json.dumps(inspect(args.experiment,args.implementation,protocol),indent=2,sort_keys=True))
