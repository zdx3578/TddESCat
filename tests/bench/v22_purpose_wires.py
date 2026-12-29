"""Native SDK probes for changed ballots and all selected diagnostic alternatives.

No generated vote has dispatch permission here. Reconstruct the original
admissions and both complete menus, fix all first commands and conditional
follow-ups globally, then read only the exact paid wires or obtain a new one.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

import numpy as np

from scripts.v21_collect import plan, save
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm, timeline
from scripts.v22_generated_routes import paired_request
from scripts.v22_operational import digest, legal, require
from scripts.v22_route_scope import bound
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_dispatch_probes import branch_key, prior_probes, receipts
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_handoff_arms import forecast
from tests.bench.v22_purpose_arms import commands, continuation, immediate, matched, obligation, revisit
from tests.bench.v22_purpose_replay import inspect
from tests.bench.v22_reversible_arms import prior_wires


def previously(arms, earlier, follow):
    old, frozen = prior_probes(arms)
    seconds, previous = prior_wires(earlier)
    papers = []
    for folder in follow:
        schedule, result = read(folder/"commit.json"), read(folder/"summary.json")
        seal = file_digest(folder/"commit.json")
        require(result["seal"] == seal and schedule["rule"] == "all_direct_preparations_same_caller_if_legal",
                "not a precommitted follow-up")
        papers.append(dict(seal=seal, report=file_digest(folder/"summary.json")))
        for task, paid in zip(schedule["series"], result["evidence"], strict=True):
            require(task["key"] == paid["key"], "different caller or branch")
            if task["prior"] or not paid["second"]:
                continue
            key = task["game"], task["prefix"], tuple(task["command"]), tuple(task["caller"])
            require(key not in seconds, "duplicate prior follow-up")
            seconds[key] = folder/(paid["key"]+".jsonl.gz"), seal, paid["second"]
    return (old, seconds), dict(arms=frozen, earlier=previous, follow=papers)


def pin(ref):
    return dict(seal=ref[1], sha256=ref[2]["sha256"]) if ref else None


def selected(r):
    v = r["vote"]
    return bool(v and (v["proposed"] or v["choice"] and v["choice"] != v["original"]))


def freeze(r, decision, game, n, prior, wires):
    issue = decision["generated_route"]
    old, new = issue["offer"], r["alternate"]["offer"]
    vote = r["vote"]
    require(old["kind"] == "prepare" and issue["selected"] == vote["original"]
            and issue["without"] == vote["without"] and issue["before"] == r["before"]
            and digest(issue) == r["original"], "crossed opening")
    frame = np.asarray(prior["frame"][-1])
    tables = {tuple(p["command"]): {e["id"]: e for e in p["effects"]} for p in issue["predictions"]}
    original = dict(command_ref=decision["command_id"], dispatch=dict(decision_sha256=r["decision"]))
    request = paired_request(original, issue, frame, tables, r["step"], r["prefix"])
    require(request, "cannot bind the original protection")
    scope = bound(decision, request, frame)
    uses = dict(old=obligation(old))
    if new:
        uses["new"] = obligation(new)
    callers = sorted({tuple(claim["consumer"]) for claim in uses.values()})
    labels, actions = commands(vote, r["changes"], old["command"])
    offers = []
    first, second = wires
    for cmd in actions:
        require(1 <= cmd[0] <= 6 and legal(cmd, frame, prior["available_actions"]), "unavailable contrast")
        key = branch_key(game, r["prefix"], cmd)
        successors = []
        for caller in callers:
            follow = game, r["prefix"], tuple(cmd), caller
            successors.append(dict(key=digest(follow), action=list(caller), prior=pin(second.get(follow))))
        offers.append(dict(key=key, action=cmd, prior=pin(first.get(key)), callers=successors))
    return dict(game=game, step=r["step"], prefix=r["prefix"], event=r["event"], index=n, before=r["before"],
                decision=r["decision"], claim=digest(r), category=r["alternate"]["purpose"]["selection"],
                original_served=issue["served"], status=vote["status"], remaining=decision["task_arbitration"]["remaining_actions"],
                scope=scope, uses=uses, labels=labels, offers=offers, reads=issue["reads"])


def schedule(root, reviewed, wires, sources):
    jobs, populations, cases = {}, {}, []
    for game, report in reviewed["games"].items():
        public = root/"captures"/game/game/"public"
        history = timeline(public, game)
        jobs[game] = history
        by_event = {h["event"]: i for i, h in enumerate(history)}
        populations[game] = dict(report["counts"], eligible=sum(map(selected, report["rows"])))
        for row in report["rows"]:
            if not selected(row):
                continue
            n = by_event[row["event"]]
            h = history[n]
            path = public/"decisions"/(h["command"]+".json")
            require(h["step"] == row["step"] and h["decision"] == row["decision"] == file_digest(path)
                    and list(h["action"]) == row["selected"] and h["prefix"] == row["prefix"]
                    and history[n-1]["event"] == row["before"], "detached command, ballot, or public prefix")
            cases.append(freeze(row, read(path), game, n, history[n-1]["response"], wires))
    require(len(set((c["game"], c["prefix"]) for c in cases)) == len(cases), "repeated opening")
    return dict(schema=1, authority="isolated_measurement", credit=False, command_control=False,
                rule="all_changed_or_repurposed_common_callers_if_legal", source=reviewed["source"],
                proposals=digest(reviewed), sources=sources, populations=populations, cases=cases), jobs


class Measurements:
    def __init__(self, target, stamp, base, wires):
        self.target, self.stamp, self.base = target, stamp, base
        self.collecting = base is not None
        self.first, self.second = wires
        self.names, self.seen = set(), set()
        self.counts = Counter()

    def receive(self, task, game, history, old, seal):
        require(pin(old) == task["prior"] and file_digest(self.target/"commit.json") == self.stamp,
                "different priority, source wire or precommitment")
        if not old:
            name = task["key"]+".jsonl.gz"
            require(name not in self.names, "repeated probe")
            self.names.add(name)
            path = self.target/name
            if self.collecting:
                capture_arm(self.base, game, history, task["action"], path, seal)
        else:
            path, seal, _ = old
        proof, received = read_arm(game, history, task["action"], path, seal)
        require(not old or proof == old[2], "prior wire changed")
        receipts(self.seen, proof, len(history))
        self.counts.update(["reused" if old else "new", proof["status"]])
        return proof, received

    def evaluate(self, case, history):
        game = case["game"]
        n = case["index"]
        start = history[n-1]["response"]
        active = history[n-len(case["reads"]):n]
        require(active and sorted(s["event"] for s in active) == case["reads"]
                and active[-1]["event"] == case["before"], "discontinuous evidence")
        samples = raw_samples(active)
        series = []
        for arm in case["offers"]:
            cmd, index = arm["action"], arm["key"]
            _, first_forecast = forecast(samples, start, cmd)
            proof, first = self.receive(arm, game, history[:n], self.first.get(index), self.stamp)
            uses = {name: immediate(start, first, case["scope"], use) for name, use in case["uses"].items()}
            pending = [continuation(case, samples, start, cmd, first, t["action"], proof) for t in arm["callers"]]
            path = self.target/(index+".json")
            receipt = dict(seal=self.stamp, proposal=case["claim"], before=case["before"], evidence=proof,
                           predicted=digest(first_forecast.tolist()), next=[entry for entry, _ in pending])
            if self.collecting:
                save(path, receipt)
            require(read(path) == receipt, "changed precommitted prediction or caller")
            seal = file_digest(path)
            follow = []
            for task, (claim, estimates) in zip(arm["callers"], pending, strict=True):
                old = self.second.get((game, case["prefix"], tuple(cmd), tuple(task["action"])))
                reply = evidence = None
                if claim["reason"] == "eligible":
                    suffix = [*history[:n], dict(action=tuple(cmd), response=first)]
                    evidence, reply = self.receive(task, game, suffix, old, seal)
                require(file_digest(path) == seal, "revised after branch result")
                later = revisit(case, start, first, reply, claim, estimates)
                follow.append(dict(caller=task["action"], reason=claim["reason"], evidence=evidence, uses=later,
                                   progress=reply["levels_completed"]-start["levels_completed"] if reply else None))
            series.append(dict(action=cmd, issued=cmd == list(history[n]["action"]), forecast=seal, evidence=proof,
                               recovered=first == history[n]["response"] if cmd == list(history[n]["action"]) else None,
                               progress=first["levels_completed"]-start["levels_completed"] if first else None,
                               immediate=uses, follow=follow))
        original = series[case["labels"]["original"]]
        delta = {name: matched(case, original, series[i]) if i is not None and series[i] is not original else None
                 for name, i in case["labels"].items()}
        return dict(game=game, step=case["step"], prefix=case["prefix"], status=case["status"], arms=series,
                    reproduced=original["recovered"], difference=delta)


def run(root, build, replay, folder, arms, earlier, follow, collect=False):
    report = inspect(root, build, replay)
    require(report["verified"] and report == read(replay/"summary.json"), "not the reviewed opportunity set")
    wires, sources = previously(arms, earlier, follow)
    draft, streams = schedule(root, report, wires, sources)
    path = folder/"commit.json"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(set(streams) <= set(games), "unregistered game")
        folder.mkdir()
        save(path, draft)
    require(read(path) == draft, "changed case, scope or offer")
    stamp = file_digest(path)
    server = official(bundle, folder) if collect and draft["cases"] else nullcontext(None)
    results = []
    with server as base:
        monitor = Measurements(folder, stamp, base, wires)
        for case in draft["cases"]:
            row = monitor.evaluate(case, streams[case["game"]])
            results.append(row)
            if collect:
                save(folder/"progress.json", results)
            print(case["game"], case["step"], row["status"], row["reproduced"], flush=True)
    require(stamp == file_digest(path) and monitor.names == {f.name for f in folder.glob("*.jsonl.gz")}
            and (not results or results == read(folder/"progress.json")), "missing or extraneous payment")
    output = dict(seal=stamp, counts=dict(monitor.counts), results=results)
    if collect:
        save(folder/"summary.json", output)
    require(read(folder/"summary.json") == output, "changed measured effects")
    print(stamp, output["counts"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--arms", type=Path, action="append", default=[])
    parser.add_argument("--earlier", type=Path, action="append", default=[])
    parser.add_argument("--follow", type=Path, action="append", default=[])
    parser.add_argument("--collect", action="store_true")
    args = parser.parse_args()
    run(args.root, args.build, args.replay, args.target, args.arms, args.earlier, args.follow, args.collect)
