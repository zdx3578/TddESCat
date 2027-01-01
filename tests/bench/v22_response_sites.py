"""Bind all frozen response alternatives to one order, role and pixel denominator.

A net loss is never a list of sites. Recovery, collateral loss and new answers
are separate projections of a three-dimensional outcome table.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_answer_balance import Balance, verdict
from scripts.v22_operational import digest, require
from tests.bench.v22_response_balance import evaluate, trial


def value(pred):
    require(type(pred) is int and -1 <= pred <= 255, "invalid response")
    return None if pred == -1 else pred


def case(i, j, e, proof, role, pixels):
    binding = dict(order=i, role=j, command=e["command"], parent=e["parent"], game=e["game"],
                   prefix=e["prefix"], frame=e["frame"], before=e["receipt"],
                   prior=role["prior"], target=role["target"], lesson=role["lesson"])
    return dict(binding=binding, id=digest(binding), after=proof["proof"]["receipt"],
                method=role["mode"], rows=[[*row, pixels[row[0]-1]] for row in role["predictions"]])


class Ledger:
    def __init__(self, methods):
        self.methods = tuple(methods)
        require(len(set(self.methods)) == len(self.methods) and {"relative","composed"} <= set(self.methods),
                "missing or duplicated responses")
        self.baseline = self.methods.index("relative")
        self.revision = self.methods.index("composed")
        self.transitions = defaultdict(Counter)
        self.block = defaultdict(Counter)
        self.keys = set()
        self.order = (-1,-1)
        self.count = 0
        self.check = Balance()

    def add(self, z):
        b = z["binding"]
        key = b["order"],b["role"]
        game = b["game"]
        require(z["id"] == digest(b) and key > self.order and z["id"] not in self.keys
                and z["after"] and z["rows"], "invalid role binding")
        self.keys.add(z["id"])
        self.order = key
        seen = set()
        for site,*answers,observed in z["rows"]:
            require(type(site) is int and site>0 and site not in seen
                    and value(observed) is not None and len(answers)==len(self.methods),
                    "duplicate or unmeasured input")
            seen.add(site)
            self.count += 1
            r = tuple(value(x) for x in answers)
            scores = tuple(verdict(v, observed) for v in r)
            self.check.record(game, r[self.baseline], r[self.revision], observed)
            self.transitions[game][scores] += 1
            self.block[game,key][scores[self.baseline],scores[self.revision]] += 1

    def report(self):
        prior = self.check.summarize()
        require(self.count == prior["all"]["opportunities"], "wrong unit total")
        groups = {}
        for game, patterns in self.transitions.items():
            comparison = {}
            for i, method in enumerate(self.methods):
                joint = Counter()
                for outcome, n in patterns.items():
                    old, candidate = outcome[self.baseline],outcome[self.revision]
                    joint[old+"_to_"+candidate+"_then_"+outcome[i]] += n
                require(sum(joint.values()) == prior["groups"][game]["opportunities"], "truncated comparison")
                comparison[method] = joint
            groups[game] = dict(alternatives=comparison,
                orders=[dict(order=key[0],role=key[1],wrong=c["right","wrong"],
                             abandoned=c["right","unknown"],earned=c["wrong","right"]+c["unknown","right"])
                        for (g,key),c in self.block.items() if game==g])
        return dict(roles=len(self.keys), methods=self.methods, groups=groups, balance=prior)


def extract(root, seal, output):
    require(not output.resolve().is_relative_to(ROOT) and not output.resolve().is_relative_to(root.resolve()),
            "new external ledger required")
    output.mkdir(parents=True, exist_ok=False)
    path = output/"roles.jsonl.gz"
    with path.open("xb") as raw, gzip.GzipFile(mode="wb",fileobj=raw,mtime=0) as stream:
        def emit(i,j,e,proof,role,pixels):
            record = case(i,j,e,proof,role,pixels)
            stream.write(json.dumps(record,separators=(",",":")).encode()+b"\n")
        metrics = evaluate(root,seal,write_role=emit)
    ledger = Ledger(trial.METHODS)
    with gzip.open(path,"rb") as stream:
        def replay(i,j,e,proof,role,pixels):
            z = json.loads(stream.readline())
            require(z==case(i,j,e,proof,role,pixels), "ledger not bound to frozen order")
            ledger.add(z)
        second = evaluate(root,seal,write_role=replay)
        require(metrics == second and not stream.read(1), "changed records")
    report = ledger.report()
    require(all(metrics[k]==v for k,v in report["balance"].items()), "wrong source denominator")
    summary = dict(seal=seal, raw=file_digest(path), orders=metrics["orders"],
                   unit=metrics["unit"], authority=False, new_test=False, **report)
    save(output/"report.json",summary)
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("root",type=Path)
    cli.add_argument("seal")
    cli.add_argument("output",type=Path)
    args = cli.parse_args()
    report = extract(args.root,args.seal,args.output)
    for game,row in report["balance"]["groups"].items():
        print(game,row["net_correct"],row["changes"])
