"""Prequential tests for one-coordinate guards of the observed shift relation.
The unknown response is counted. No control actions are suggested or sent.
"""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import json
import gzip
import sys
import numpy as np
from viewport import CURRENT, actions, checked, measure, verify

class Reader:
    def __init__(self):
        self.labels = set()
        self.columns = None
        self.exact = defaultdict(set)
    def issue(self,screen):
        observed = self.exact.get(screen,())
        identical = next(iter(observed)) if len(observed)==1 else None
        if len(self.labels)<=1:
            return identical,next(iter(self.labels),None),0
        # Once two answers differ, each surviving column separates ALL past
        # discordant pairs. Unseen colors give that column no vote.
        answers = {mapping[screen[address]] for address,mapping in self.columns.items()
                   if screen[address] in mapping}
        return identical,next(iter(answers)) if len(answers)==1 else None,len(self.columns)
    def neighbors(self,screen):
        # A distinct screen is considered once, regardless of its frequency.
        differences = defaultdict(set)
        view = np.frombuffer(screen,dtype=np.uint8)
        for earlier,answers in self.exact.items():
            changed = np.packbits(view!=np.frombuffer(earlier,dtype=np.uint8))
            differences[int.from_bytes(changed,"little")].update(answers)
        if not differences:
            return None,None
        size = min(mask.bit_count() for mask in differences)
        subsets,shortest = set(),set()
        for mask,answers in differences.items():
            if mask.bit_count()==size:
                shortest.update(answers)
            if not any(other!=mask and other&mask==other for other in differences):
                subsets.update(answers)
        return tuple(next(iter(group)) if len(group)==1 else None for group in (subsets,shortest))
    def append(self,screen,label):
        self.labels.add(label)
        self.exact[screen].add(label)
        if self.columns is None:
            self.columns = {index:{} for index in range(len(screen))}
        for address,mapping in list(self.columns.items()):
            if mapping.setdefault(screen[address],label)!=label:
                del self.columns[address]
    def validate(self):
        if self.columns is None:
            return
        # Independent exhaustive reconstruction, including missing and conflicting keys.
        for address in range(len(next(iter(self.exact)))):
            responses = defaultdict(set)
            for screen,labels in self.exact.items():
                responses[screen[address]].update(labels)
            pure = all(len(labels)==1 for labels in responses.values())
            verify(pure==(address in self.columns),"column retention")

def evaluate(implementation,protocol):
    root = implementation/CURRENT
    manifest = json.loads((root/"surround-fresh/manifest.json").read_bytes())
    with gzip.open(root/"surround-generated/matrix.jsonl.gz","rb") as stream:
        games = {json.loads(line)["game"] for line in stream}
    verify(len(games)==1,"matrix game")
    path=root/"surround-fresh/public"/(next(iter(games))+".jsonl.gz")
    checked(manifest,path,protocol)
    none = (0,0)
    readers = defaultdict(Reader)
    counts = defaultdict(Counter)
    stream = []
    for step,command,shape,before,frames,aligned in actions(path,protocol):
        reader = readers[shape,command]
        identical,proposal,columns = reader.issue(before)
        frontier,minimum = reader.neighbors(before)
        if not aligned:
            continue
        detail = measure(before,frames,shape)
        actual = tuple(detail["translation"]) if detail and detail["consistent_runs"] else none
        for name,choice in [("exact_screen",identical),("minimum_single_read",proposal),
                            ("inclusion_minimal",frontier),("fewest_pixels",minimum)]:
            group = counts[name]
            group["comparable"] += 1
            group["event"] += int(actual!=none)
            group["identified"] += int(actual!=none and choice==actual)
            group["false_trigger"] += int(actual==none and choice not in (none,None))
            group["wrong_vector"] += int(actual!=none and choice not in (none,None,actual))
            group["predicted_absent_when_present"] += int(actual!=none and choice==none)
            group["correct_absence"] += int(actual==none and choice==none)
            group["unknown"] += int(choice is None)
            group["unknown_when_present"] += int(actual!=none and choice is None)
        if actual!=none or proposal not in (none,None) or identical not in (none,None) or any(
                choice not in (none,None) for choice in (frontier,minimum)):
            stream.append(dict(step=step,command=command,actual=actual,
                               exact_screen=identical,minimum_single_read=proposal,
                               separating_columns=columns,inclusion_minimal=frontier,fewest_pixels=minimum))
        reader.append(before,actual)
    for reader in readers.values():
        reader.validate()
    return dict(summary=counts,events_and_alarms=stream)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    print(json.dumps(evaluate(args.implementation,protocol),indent=2,sort_keys=True))
