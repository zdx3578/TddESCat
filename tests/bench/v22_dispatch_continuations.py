"""Pair the actually served experiment with its no-vote arm, then hold later commands fixed.

The original receipt establishes the appointment, not the other arm's eligibility.
This measurement never appends data to the solver or awards historical credit.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from scripts.v21_collect import plan, save
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_dispatch_paths import comparison, destination, goal, license_for, prospect
from tests.bench.v22_dispatch_probes import receipts
from tests.bench.v22_dispatch_schedule import freeze
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_handoff_arms import continuous, sample


def sealed(path, data, write):
    if write:
        require(not path.exists(), "cannot replace a published claim")
        save(path, data)
    require(read(path) == data, "different committed appointments or measurement")
    return file_digest(path)


def validate_original(selected, visit, actual, data):
    require(visit["event"] == actual["event"] and visit["step"] == actual["step"]
            and visit["action"] == list(actual["action"]), "not the original caller")
    return data == actual["response"] if selected else None


class Session:
    def __init__(self, target, seal, wires, base):
        self.path, self.seal, self.wires, self.base = target, seal, wires, base
        self.seen, self.files = set(), set()
        self.counts = Counter()

    def receive(self, game, history, command, *, existing=None, stamp=None, key=None):
        require(self.seal == file_digest(self.path/"commit.json"), "changed command sequence")
        if existing is not None:
            path, stamp, prior = self.wires[existing["key"]]
            require(prior == existing["proof"] and stamp == existing["seal"], "different archived payment")
            self.counts["reused"] += 1
        else:
            path = self.path/(key+".jsonl.gz")
            require(path.name not in self.files, "repeated receipt")
            self.files.add(path.name)
            self.counts["probed"] += 1
            if self.base:
                capture_arm(self.base, game, history, command, path, stamp)
        proof, after = read_arm(game, history, command, path, stamp)
        require(existing is None or proof == existing["proof"], "different first action receipt")
        receipts(self.seen, proof, len(history))
        self.counts[proof["status"]] += 1
        self.counts["verified_prefix_steps"] += proof["verified"] if existing is None else 0
        return proof, after

    def branch(self, case, historical, name):
        n, live = case["index"], name == "selected"
        history = historical[:n]
        before = history[-1]["response"]
        active = history[-len(case["reads"]):]
        require(sorted(r["event"] for r in active) == case["reads"] and active[-1]["event"] == case["plan"]["before"],
                "different admitted prefix")
        basis, scope = case["question"], case["scope"]
        seed = case["arms"][name]
        command = seed["action"]
        require(license_for(command, before, case["remaining"]) == "eligible", "not an eligible original action")
        proof, after = self.receive(case["game"], history, command, existing=seed)
        same = after == historical[n]["response"] if live else None
        report = dict(status=proof["status"], opening=command, proof=proof, reproduced=same, trace=[],
                      progress=after["levels_completed"]-before["levels_completed"] if after else None)
        if not after or proof["status"] != "aligned" or not continuous(before, after) or same is False:
            return dict(report, status="divergent" if not after or same is False else "boundary")
        report["first"] = goal(basis, scope, before, after["frame"])
        if not case["continuation"]:
            return dict(report, status="no_opportunity")
        opening = sample(before, after, command, "isolated/"+proof["sha256"], active[-1]["event"])
        samples = [*raw_samples(active), opening]
        history.append(dict(action=tuple(command), response=after))
        frames = list(after["frame"])
        previous = proof["sha256"]
        for order, visit in enumerate(case["continuation"], 1):
            prior = after
            cmd = visit["action"]
            permission = license_for(cmd, prior, case["remaining"]-order)
            step = dict(visit=visit["event"], action=cmd, permission=permission)
            report["trace"].append(step)
            if permission != "eligible":
                return dict(report, status=permission)
            forecast = prospect(basis, samples, prior, cmd)
            issued = dict(source=self.seal, game=case["game"], prefix=basis["prefix"], arm=name, step=order,
                          previous=previous, event=visit["event"], forecast=forecast)
            key = digest([case["game"], basis["prefix"], name, order])
            path = self.path/(key+".json")
            stamp = sealed(path, issued, self.base is not None)
            proof, after = self.receive(case["game"], history, cmd, stamp=stamp, key=key)
            require(file_digest(path) == stamp, "changed first reading after the later event")
            reproduced = validate_original(live, visit, historical[n+order], after)
            step.update(forecast=stamp, certificate=proof, reproduced=reproduced)
            report.update(reproduced=reproduced, progress=after["levels_completed"]-before["levels_completed"]
                          if after else None)
            if not after or reproduced is False:
                return dict(report, status="divergent")
            if proof["status"] != "aligned" or not continuous(prior, after):
                return dict(report, status="boundary")
            frames.extend(after["frame"])
            step["whole"] = goal(basis, scope, before, frames)
            if order == len(case["continuation"]):
                final = destination(basis, samples, prior, forecast, after, opening, selected=live)
                require(not live or final["same_members"] == (case["category"] == "same_members"),
                        "did not reproduce the original member reading")
                result = dict(final=final, whole=step["whole"], progress=report["progress"])
                return dict(report, result=result, status="complete")
            history.append(dict(action=tuple(cmd), response=after))
            previous = proof["sha256"]
            samples.append(sample(prior, after, cmd, "isolated/"+previous, samples[-1].event))
        raise ValueError("unclosed branch")


def study(args):
    draft, streams, wires = freeze(args.root, args.build, args.dispatch, args.dispatch_hash, args.readers,
                                    args.readers_hash, args.earlier)
    target = args.destination
    if args.collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(set(streams) <= set(games), "unregistered comparison")
        target.mkdir()
    seal = sealed(target/"commit.json", draft, args.collect)
    print("sealed", seal, len(draft["jobs"]), flush=True)
    out = []
    with official(bundle, target) if args.collect else nullcontext(None) as base:
        record = Session(target, seal, wires, base)
        for case in draft["jobs"]:
            pair = [record.branch(case, streams[case["game"]], label) for label in ("selected", "alternative")]
            delta = comparison(*pair)
            out.append(dict(game=case["game"], step=case["step"], category=case["category"],
                            selected=pair[0], alternative=pair[1], delta=delta))
            if args.collect:
                save(target/"progress.json", out)
            print(case["game"], case["step"], case["category"], [r["status"] for r in pair], delta, flush=True)
    require(seal == file_digest(target/"commit.json") and read(target/"progress.json") == out
            and record.files == {p.name for p in target.glob("*.jsonl.gz")}
            and {name.removesuffix(".jsonl.gz")+".json" for name in record.files}
            == {p.name for p in target.glob("*.json") if p.name not in ("commit.json", "progress.json", "summary.json")},
            "changed schedule, missing or additional branch")
    report = dict(seal=seal, counts=dict(record.counts), pairs=out, controls=False, official_credit=False)
    print(record.counts, sealed(target/"summary.json", report, args.collect))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("root", "dispatch", "readers", "destination"):
        parser.add_argument(path, type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--dispatch-hash", required=True)
    parser.add_argument("--readers-hash", required=True)
    parser.add_argument("--earlier", type=Path, action="append", default=[])
    parser.add_argument("--collect", action="store_true")
    study(parser.parse_args())
