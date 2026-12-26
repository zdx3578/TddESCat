"""Exhaustive comparison of three relaxations on observed public endpoint edits.
The observed keys here cannot be used to predict their own evidence.
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict, Counter
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] /
    "2026-12-25-V21动作差分的通用计算堆栈与表达边界" / "audit"))
from observability import BATCHES, CURRENT, HISTORY, edits, public_events, verify

FIELDS = ("place", "palette", "button")
SUBSETS = [frozenset(group) for size in range(len(FIELDS)+1)
           for group in combinations(FIELDS, size)]

def key_name(fields):
    return "+".join(name for name in FIELDS if name in fields) or "concrete"

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def checked(manifest, path, protocol):
    verify(digest(Path(protocol.__file__)) == manifest["code"]["v21_cap_stream.py"], "validator")
    verify(digest(path) == manifest["captures"][path.name], str(path))

def actions(path, protocol):
    last = None
    for step, previous, menu, command, current, aligned, payload in public_events(path, protocol):
        height, width = current[2:]
        size = height * width
        before, last = last, payload[-size:]
        frames = tuple(payload[index:index+size] for index in range(0,len(payload),size))
        if command[0] == 0:
            continue
        verify(not aligned or (previous == current and len(before) == size), "continuity")
        yield step, command, (height, width), before, frames, bool(aligned)

def signatures(net, shape, command):
    height, width = shape
    coordinates = [divmod(index, width) for index, old, new in net]
    top = min(row for row, column in coordinates)
    left = min(column for row, column in coordinates)
    offsets = tuple((row-top, column-left) for row, column in coordinates)
    values = bytes(value for index, old, new in net for value in (old, new))
    roles = {}
    aliases = bytes(roles.setdefault(value, len(roles)) for value in values)
    code, column, row = command
    # A click stays a click. Parameter coordinates share the same translation.
    binding = (column-left,row-top) if code == 6 else None
    inverse = bytes(roles)
    verify(bytes(inverse[value] for value in aliases) == values, "palette expansion")
    verify(tuple(((vertical+top)*width+horizontal+left,values[2*number],values[2*number+1])
                 for number,(vertical,horizontal) in enumerate(offsets)) == net, "edit expansion")
    if binding is not None:
        verify((binding[0]+left,binding[1]+top)==command[1:], "click expansion")
    for fields in SUBSETS:
        yield (shape, offsets, binding, None if "place" in fields else (top,left),
               aliases if "palette" in fields else values,
               None if "button" in fields else code)

def summarize(bank, events, selection):
    available = defaultdict(list)
    counts = {}
    examples = {}
    for fields, groups in zip(SUBSETS,bank,strict=True):
        shared = 0
        support = set()
        families = set()
        for ids in groups.values():
            if not selection[ids[0]] or len(ids)<2:
                continue
            games = {events[index][0] for index in ids}
            if len(games)<2:
                continue
            shared += 1
            families.update(games)
            support.update(ids)
            for index in ids:
                available[index].append(fields)
        counts[key_name(fields)] = dict(classes=shared,events=len(support),games=len(families))
    frontier = Counter()
    for index,options in available.items():
        minimal = [fields for fields in options if not any(other < fields for other in options)]
        frontier[" | ".join(map(key_name,minimal))] += 1
    verify(sum(frontier.values())==counts[key_name(SUBSETS[-1])]["events"],"frontier")
    for fields,groups in zip(SUBSETS,bank,strict=True):
        for ids in groups.values():
            if len(ids)<2 or not selection[ids[0]]:
                continue
            for index in ids:
                if index not in available or any(other < fields for other in available[index]):
                    continue
                other = next((number for number in ids if events[number][0]!=events[index][0]),None)
                if other is not None:
                    examples[key_name(fields)] = [events[index],events[other]]
                    break
            if key_name(fields) in examples:
                break
    return dict(total=sum(selection),shared=counts,minimal_per_event=frontier,witness=examples)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment",type=Path)
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    bank = [defaultdict(list) for fields in SUBSETS]
    events, spread = [], []
    amounts = Counter()
    names = None
    for batch in BATCHES:
        evidence = args.implementation/CURRENT/"surround-generated"/batch
        manifest = json.loads((evidence/"manifest.json").read_bytes())
        root = args.experiment/(CURRENT/"joint/live" if batch=="joint" else HISTORY/batch)
        verify(len(manifest["captures"])==25, "games")
        verify(names is None or names == set(manifest["captures"]), "game grouping")
        names = set(manifest["captures"])
        for name in sorted(names):
            path = root/name
            checked(manifest,path,protocol)
            for step,command,shape,before,frames,aligned in actions(path,protocol):
                amounts["issued"] += 1
                if not aligned:
                    continue
                amounts["aligned"] += 1
                net = edits(before, frames[-1])
                if not net:
                    amounts["empty"] += 1
                    continue
                index = len(events)
                events.append((name.removesuffix(".jsonl.gz"),batch,step,command,len(net)))
                locations = [divmod(address,shape[1]) for address,old,new in net]
                spread.append(all(len(set(axis))>1 for axis in zip(*locations)))
                for groups,key in zip(bank,signatures(net,shape,command),strict=True):
                    groups[key].append(index)
    print(json.dumps(dict(actions=amounts,all_edits=summarize(bank,events,[True]*len(events)),
                         spans_both_axes=summarize(bank,events,spread)),indent=2,sort_keys=True))

if __name__ == "__main__":
    main()
