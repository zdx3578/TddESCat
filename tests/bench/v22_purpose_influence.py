"""Bounded, read-only replay of downstream observation influence.

Experimental alternative offers have no payment authority. Only the separately
sealed SDK wires can supply outcomes for them. The old and new renderings are
checked against the original precommitment before measuring another cut.
"""
import argparse
from collections import Counter
from pathlib import Path

from scripts.v21_collect import save
from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_handoff_arms import continuous, forecast, sample
from tests.bench.v22_purpose_followers import series
from tests.bench.v22_purpose_readers import reading
from tests.bench.v22_purpose_replay import inspect
from tests.bench.v22_purpose_wires import Measurements, previously, schedule


class Recorded(Measurements):
    """Only admit replies already present on the frozen receipts, never run another arm."""

    def __init__(self, target, stamp, wires):
        super().__init__(target, stamp, None, wires)
        self.paid = {}

    def receive(self, task, game, history, old, seal):
        actual = super().receive(task, game, history, old, seal)
        require(task["key"] not in self.paid, "duplicate sdk role")
        self.paid[task["key"]] = actual
        return actual


def probe(source, arm, task, claim, paid, samples, before, anchor):
    command = task["action"]
    require(source["candidate"] and source["command"] == claim["caller"] == command
            and (task["key"] in paid) == (claim["reason"] == "eligible"), "not a permitted SDK follow-up")
    certificate, first = paid[arm["key"]]
    item = dict(opening=arm["action"], caller=command, same_opening=command == arm["action"],
                reason=claim["reason"], first=certificate["sha256"], reading=None, second=None)
    if task["key"] not in paid:
        return item
    proof, follow = paid[task["key"]]
    require(item["first"] != proof["sha256"] and first and continuous(before, first), "not a separate payment")
    item["second"] = proof["sha256"]
    if not follow or not continuous(first, follow):
        item["reason"] = "boundary" if follow else "divergent"
        return item
    new = "diagnostic/"+item["first"]
    opened = sample(before, first, arm["action"], new, anchor)
    _, previous = forecast(samples, first, command)
    note = reading(dict(source, event=new, group=None), [*samples, opened], first, command, follow, {})
    require(digest(previous.tolist()) == claim["initial"] and note["output"] == claim["updated"],
            "different opening or updated forecast")
    item.update(reading=note, previous=claim["initial"],
                same_censor=note["single"]["output"] == claim["initial"],
                progress=follow["levels_completed"]-before["levels_completed"])
    return item


def check_case(case, source, stream, recorder):
    require(case["category"] == "experiment" and case["prefix"] == source["prefix"]
            and case["event"] == source["event"] and case["decision"] == source["issue"]
            and case["uses"]["new"]["program"] == source["effect"]["id"], "different proposed test")
    n = case["index"]
    before = stream[n-1]["response"]
    samples = raw_samples(stream[n-len(case["reads"]):n])
    arms = []
    for arm in case["offers"]:
        plan = read(recorder.target/(arm["key"]+".json"))
        matching = [pair for pair in zip(arm["callers"], plan["next"], strict=True)
                    if pair[0]["action"] == source["command"]]
        require(len(matching) == 1, "missing or doubled diagnostic command")
        task, claim = matching[0]
        record = probe(source, arm, task, claim, recorder.paid, samples, before, case["before"])
        arms.append(dict(record, original=arm["action"] == list(stream[n]["action"])))
    require(sum(a["same_opening"] for a in arms) == sum(a["original"] for a in arms) == 1,
            "lost original or candidate")
    return dict(game=case["game"], step=case["step"], source=source["key"], prefix=case["prefix"], arms=arms)


def reconcile(root, reports, paired, arms, earlier, follow):
    wires, papers = previously(arms, earlier, follow)
    draft, streams = schedule(root, reports, wires, papers)
    stamp = file_digest(paired/"commit.json")
    require(draft == read(paired/"commit.json"), "different SDK schedule")
    games, required = {}, {}
    for name, game in reports["games"].items():
        public = root/"captures"/name/name/"public"
        results = series(public, game["rows"], streams[name])
        games[name] = results
        for source in results["candidates"]:
            key = name, source["prefix"]
            require(key not in required, "multiple replacement offers")
            required[key] = source
        print(name, results["services"], results["closures"], flush=True)
    history = Recorded(paired, stamp, wires)
    cases, verified = [], []
    for case in draft["cases"]:
        history.paid.clear()
        stream = streams[case["game"]]
        verified.append(history.evaluate(case, stream))
        if case["category"] == "experiment":
            source = required.pop((case["game"], case["prefix"]))
            cases.append(check_case(case, source, stream, history))
    require(not required and history.names == {f.name for f in paired.glob("*.jsonl.gz")}
            and file_digest(paired/"commit.json") == stamp and verified == read(paired/"progress.json")
            and read(paired/"summary.json") == dict(seal=stamp, counts=dict(history.counts), results=verified),
            "unverified opportunity, SDK output or caller")
    print("SDK", len(cases), dict(history.counts), flush=True)
    openings = [a for c in cases for a in c["arms"] if a["same_opening"]]
    counts = Counter(a["reading"]["status"] if a["reading"] else a["reason"] for a in openings)
    return dict(schema=1, policy_credit=False, control=False, new_runs=0, report=digest(reports),
                source=reports["source"], seal=stamp, sdk=dict(history.counts), originals=games,
                diagnostic=dict(cases=cases, candidates=dict(counts)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("paired", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--build", required=True)
    for name in ("arms", "earlier", "follow"):
        parser.add_argument("--"+name, type=Path, action="append", default=[])
    a = parser.parse_args()
    reports = inspect(a.root, a.build, a.replay)
    require(reports["verified"] and reports == read(a.replay/"summary.json"), "not the reviewed study")
    result = reconcile(a.root, reports, a.paired, a.arms, a.earlier, a.follow)
    if a.destination.exists():
        require(read(a.destination) == result, "different downstream audit")
    else:
        save(a.destination, result)
    print(file_digest(a.destination))
