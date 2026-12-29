"""Reproduce an already sealed terminal study, including its pre-count discrepancy."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from scripts.v22_whole_trials import seal
from tests.bench.v22_rebind_archive import (
    STAMP, SOURCE_PLAN, aggregate, case, checksum, enrollment, stream,
)

REFERENCE = "3f6221063ef1d96aba1b7b0c59cac107e9b522cf2f58f445427b92ca4474c679"


def delta(role):
    c = Counter(role)
    require(c["cells"] == c["wrong_right"]+c["right_wrong"]+c["wrong_wrong"] and
            c["supported"]+c["refuted"] == c["unseen"]+c["inapplicable"], "missing comparisons")
    return dict(role, net=c["wrong_right"]-c["right_wrong"],
                issued=c["unseen"]+c["inapplicable"]+c["unknown"])


def decode(item):
    return np.frombuffer(bytes.fromhex(item["pixels"]), dtype=np.uint8).reshape(-1, *item["extent"])


class Masks:
    """Check which unanimous proposals the preliminary profile count did not include."""
    def __init__(self, reader):
        self.reader = reader
        self.counts = Counter()
        self.samples = []

    @staticmethod
    def missed(prefix, row):
        masks = Counter()
        for k in row["matches"]:
            same = set()
            for j, (lag, site, v) in enumerate(row["path"]):
                observed = prefix.value(k-1, (lag, site))
                if observed == -1:
                    return True
                if observed == v:
                    same.add(j)
            masks[frozenset(same)] += 1
        return any(n < 2 and not any(mask < key for key in masks) for mask, n in masks.items())

    def __call__(self, **request):
        reply = self.reader(**request)
        if request["op"] == "open":
            self.samples.clear()
            self.frame = decode(request["surface"])[-1]
            self.event = request["event"]
        if request["op"] == "ask":
            self.command = request["command"]
            self.added = []
            for row in (reply["claim"] or {}).get("rows", []):
                self.counts["proposed"] += 1
                self.counts["positions"] += len(row["sites"])
                if row["mode"] == "strict" and self.missed(Prefix(self.samples, self.frame, self.command), row):
                    self.added.append(row)
                    self.counts["extra"] += 1
                    self.counts["extra_positions"] += len(row["sites"])
        if request["op"] == "close":
            windows = decode(request["surface"])
            if request["continuous"]:
                self.samples.append(original(dict(event_id=request["event"], before_ref=self.event),
                                             self.command, self.frame.ravel(), [w.ravel() for w in windows]))
                for row in self.added:
                    for site in row["sites"]:
                        actual = windows[-1].flat[site-1]
                        status = ("gained" if actual == row["value"] else
                                  "lost" if actual == row["prior"] else "both_wrong")
                        self.counts[status] += 1
            else:
                self.samples.clear()
                if self.added:
                    self.counts["unsettled_extra"] += len(self.added)
            self.frame, self.event = windows[-1], request["event"]
        return reply


def analyze(root, capture):
    path = capture/"summary.json"
    require(checksum(SOURCE_PLAN) == STAMP and checksum(path) == REFERENCE, "unrecognized trial")
    spec = json.loads(SOURCE_PLAN.read_bytes())
    summary = json.loads(path.read_bytes())
    intent = capture/"intent.json"
    require(checksum(intent) == summary["intent"] and checksum(capture/"responses.jsonl.gz") == summary["trace"],
            "different native answers")
    plan = json.loads(intent.read_bytes())
    require(plan["plan"] == STAMP and plan["producer"] == summary["producer"] and
            not plan["control"] and not plan["ordinary_credit"], "wrong answering role")
    rows, evidence = [], {}
    totals = Counter()
    with stream(capture, True) as reader:
        for config in enrollment()["cases"]:
            if config["case"] != spec["cohort"]:
                continue
            observe = Masks(reader)
            result = case(config, root, plan["native"], observe, inspecting=True)
            game = config["game"]
            seal(capture/(game+".json"), result, False)
            roles = {m: delta(r) for m, r in result["roles"].items()}
            require(sum(v["issued"] for v in roles.values()) == observe.counts["proposed"],
                    "missing groups, including boundaries")
            rows.append(result)
            totals.update(observe.counts)
            evidence[game] = dict(frames=result["frames"], roles=roles, screening=observe.counts,
                                  answers=result["answers"], counts=result["decisions"])
        require(reader(op="done") == dict(steps=spec["original_steps"]), "incomplete study")
    require(len(rows) == len(evidence) == spec["all_archived_games"] and digest(rows) == summary["games"] and
            all(summary[k] == v for k, v in aggregate(rows).items()), "different game effects")
    counted = spec["known_before"]["eligible_upper_estimate"]
    require(totals["positions"]-totals["extra_positions"] == counted["member_uses"] and
            totals["proposed"]-totals["extra"] == counted["unseen"]+counted["inapplicable"],
            "unexplained difference from screening")
    return dict(enrollment=STAMP, original=REFERENCE, summary=summary, games=evidence, screening=totals,
                control=False, ordinary_credit=False, new_sdk=False,
                rejected={k: totals["proposed"] for k in ("membership", "value", "source", "support")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = analyze(args.root, args.capture)
    with args.output.open("x") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(checksum(args.output))
