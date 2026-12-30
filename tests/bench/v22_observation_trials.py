"""Signed, chronological comparison of secondary readers on a fixed old action stream.

The old issue, the current native replay and independently recomputed trials
are aligned before opening the actual answer. No credit for a new command.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
import subprocess
from time import perf_counter

import numpy as np

from scripts.v21_capture_identity import ROOT, action_category_identity
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from scripts.v22_phase_availability import audit_availability, prepare_availability, settle_availability
from scripts.v22_phase_contract import availability_at, verify_version
from scripts.v22_phase_projection import member_row
from scripts.v22_whole_trials import seal
from tests.bench.v21_unseen_protocol import canonical
from tests.bench.v22_generated_reads import SOURCE, check_binding, checksum, classify, receipt_of
from tests.bench.v22_phase_holdout import ENROLLMENT, INTENT, enrollment

PLAN = ENROLLMENT.with_name("29-observation-intent.json")
STAMP = "03298dccd58140c4fbbcbc6e60b8102000a1057217ef2666c2651fc921d0818f"


def compare(prefix, request, learned):
    """Keep all earlier negatives. Even an old answer of 'no frame' may be wrong."""
    t = request["phase"]
    latest = next((len(s.windows) >= t for s in reversed(prefix.samples) if s.command == prefix.command), None)
    members = [[(i-1) % prefix.width, (i-1)//prefix.width] for i in request["sites"]]
    old = dict(request, id=request["issuer"], members=members)
    projection = member_row(prefix, old, ())
    projected = {"known": True, "no_frame": False}.get(projection["status"])
    return dict(latest=latest, attempt=True, projected=projected, learned=learned)


def costs(choice, present, n):
    counts = dict(slots=n)
    if present is None:
        return dict(counts, boundary=n)
    if choice is None:
        counts["unanswered"] = n
        counts["unclaimed" if present else "absent"] = n
    elif choice:
        counts["attempted"] = n
        counts["received" if present else "unnecessary"] = n
    else:
        counts["deferred"] = n
        counts["missed" if present else "avoided"] = n
    return counts


def observation_slots(issue, waiting):
    """A binary service owns a complete time-by-site set or none of it."""
    rows = {r["id"]: r for r in waiting}
    result = {}
    for trial in (issue.get("phase_availability") or {}).get("trials", []):
        if trial["mode"] not in ("read", "defer"):
            continue
        request = rows[trial["notice"]]
        for site in request["sites"]:
            key = request["phase"], site
            require(key not in result, "double-charged observation")
            result[key] = trial["mode"] == "read"
    return result


class Branches:
    """Delete just one historical notice. Keep a fork only while its queue differs.

    Until the first matching command and pre-colour, deleting that notice
    cannot affect any trial. A fork starts at that first opportunity and
    inherits all other pending work. Later failed authorities may have
    offspring, so each divergent branch is paid until it rejoins or resets.
    """
    def __init__(self):
        self.open, self.totals = {}, Counter()
        self.frozen = None
        self.examples = {}

    def offer(self, prefix, issue, waiting):
        require(self.frozen is None, "double observation opening")
        trials = (issue.get("phase_availability") or {}).get("trials", [])
        first = {r["id"] for r in waiting if r["generation"] == 1}
        copies = {}
        for trial in trials:
            key = trial["notice"]
            if key in first:
                require(key not in self.open and key not in copies, "duplicate first opportunity")
                copies[key] = [r for r in waiting if r["id"] != key]
        self.totals["opened"] += len(copies)
        self.open.update(copies)
        results = {}
        # A single historical prefix fixes all frame-existence programs. A
        # changed waiting list affects assignment and re-use, never labels.
        for root, pending in self.open.items():
            other = {k: v for k, v in issue.items() if k != "phase_availability"}
            candidate = prepare_availability(prefix, other, pending)
            if candidate is not None:
                other["phase_availability"] = candidate
            require(all(t["notice"] != root for t in (candidate or {}).get("trials", ())),
                    "withheld observation was still used")
            results[root] = dict(issue=other, offers=observation_slots(other, pending), first=root in copies)
        self.frozen = results
        return results

    def close(self, issue, waiting, event, sample, following):
        require(self.frozen is not None, "unissued observation branch")
        primary = observation_slots(issue, waiting)
        effects = []
        for root, row in self.frozen.items():
            branch = row["offers"]
            counts = Counter()
            for point in primary.keys() | branch.keys():
                before, after = primary.get(point), branch.get(point)
                if before is after:
                    continue
                active = sample is not None
                present = active and point[0] <= len(sample.windows)
                for kind, choice in (("withheld_", before), ("replaced_", after)):
                    if choice is not None:
                        counts[kind+("read" if choice else "defer")] += 1
                        state = "received" if choice else "missed"
                        if not present:
                            state = "unnecessary" if choice else "avoided"
                        counts[kind+(state if active else "boundary")] += 1
            if counts:
                label = "first_change" if row["first"] else "descendant_change"
                counts[label] += 1
                self.examples.setdefault(label, dict(notice=root, event=event, changes=dict(counts)))
            _, future = settle_availability(row["issue"], self.open[root], event, sample)
            if future == following:
                del self.open[root]
                counts["closed"] += 1
            else:
                self.open[root] = future
            self.totals.update(counts)
            effects.append([root, (row["issue"].get("phase_availability") or {}).get("id"), counts])
        self.frozen = None
        return effects

    def cut(self, reason):
        require(self.frozen is None, "interrupted observation fork")
        self.totals[reason] += len(self.open)
        self.open.clear()


class Study:
    def __init__(self):
        self.waiting, self.examples = [], {}
        self.counts = Counter()
        self.forks = Branches()
        self.arms = defaultdict(lambda: defaultdict(Counter))
        self.written = {}
        self.timeline = []

    def cut(self, reason):
        self.forks.cut(reason)
        for r in self.waiting:
            self.counts[("first_" if r["generation"] == 1 else "retry_")+reason] += 1
        self.waiting.clear()

    def probes(self, plan, native, phase, *, prefix=None, receipt=None):
        """Recompute every changed issuer and the dependency challenged after payment."""
        offer = (plan or {}).get("phase_availability")
        if offer is None:
            require(native is None, "unexpected observation intervention")
            return
        requests = {r["id"]: r for r in self.waiting}
        require(set(native) == {"proof", "cost"} and set(native["cost"]) == {"ns", "calls", "bytes"} and
                all(type(v) is int and v >= 0 for v in native["cost"].values()), "unbound probe charges")
        self.counts.update({"probe_"+phase+"_"+k: v for k, v in native["cost"].items()})
        if prefix is not None:
            removals = []
            for trial in offer["trials"]:
                if trial["mode"] == "withdrawn":
                    continue
                notice = trial["notice"]
                other = prepare_availability(prefix, plan, self.waiting, [notice])
                removals.append(dict(notice=notice, changed=other["id"], restored=offer["id"]))
            expected = dict(removals=removals)
            self.counts["probe_removed"] += len(removals)
        else:
            paid = receipt["phase_availability"]
            offspring = {r["parent"]: r["id"] for r in paid["received"] if r["parent"]}
            edges = []
            for trial, use in zip(offer["trials"], paid["uses"], strict=True):
                if use["status"] not in ("supported", "refuted"):
                    continue
                r = requests[trial["notice"]]
                refs = sorted({r["id"], r["issuer"], r["source"], r["origin"], offer["id"], receipt["event"]})
                lost = use["status"] == "refuted"
                require(lost == (r["id"] in offspring), "wrong replacement scope")
                edges.append(dict(notice=r["id"], id=use["id"], lost=lost, refs=refs, renewed=offspring.get(r["id"])))
                self.counts["probe_edges"] += len(refs)
            expected = dict(rows=edges)
            self.counts["probe_paid"] += len(edges)
        require(digest(expected) == digest(native["proof"]), "withdrawal or restoration mismatch")

    def issue(self, step, prefix, plan):
        self.counts["steps"] += 1
        ticket = audit_availability(prefix, plan, self.waiting, (), strict=True)
        self.forks.offer(prefix, plan, self.waiting)
        table, programs, entries = {}, [], []
        if ticket:
            programs, entries = ticket["programs"], ticket["trials"]
            self.counts.update(offers=1, issued_bytes=len(canonical(ticket)), programs=len(programs),
                               guards=sum(len(p["key"]) for p in programs),
                               paths=sum(len(p["path"]) for p in programs),
                               considered=sum(len(p["active"]) for p in programs))
            # True conditions and false conditions must each have a real
            # incompatible historical reading if the guard is deleted.
            for p in programs:
                if p["status"] != "known":
                    self.counts["unanswered_"+p["status"]] += 1
                    continue
                require(len(p["key"]) == len(p["witnesses"]) > 0, "constant or unproved condition")
                for k, other in p["witnesses"]:
                    require((len(prefix.samples[other-1].windows) >= p["phase"]) != p["value"],
                            "same-output obstacle")
                    for j in p["key"]:
                        lag, site, expected = p["path"][j-1]
                        value = prefix.column((lag, site))[other-1]
                        require((value >= 0 and value != expected) == (j == k), "false deletion witness")
            for row in plan["phases"]:
                for x, y in row["members"]:
                    table[row["phase"], y*prefix.width+x+1] = row["id"]
        requests = {r["id"]: r for r in self.waiting}
        cases = []
        for trial in entries:
            req = requests[trial["notice"]]
            section = "first" if req["generation"] == 1 else "retry"
            mode = trial["mode"]
            prior = self.written[req["source"]]
            loss = self.written[req["loss"]]
            require(prior <= loss < step, "future or repeated missing phase")
            coverage = [table.get((req["phase"], i)) for i in req["sites"]]
            registered = ("same" if all(k == req["issuer"] for k in coverage) else
                          "rebound" if all(coverage) else "partial" if any(coverage) else "absent")
            self.counts.update({section+"_returned": 1, section+"_prior_"+registered: 1,
                                section+"_mode_"+mode: 1, section+"_slots_"+mode: len(req["sites"])})
            dispatch = trial["program"]
            program = programs[dispatch-1] if dispatch else None
            alternatives = compare(prefix, req, program["value"]) if program else {}
            cases.append(dict(notice=req["id"], origin=prior, last=loss, opportunity=step,
                              command=req["command"], sites=req["sites"], phase=req["phase"], value=req["value"],
                              generation=req["generation"], section=section, old=registered, mode=mode,
                              program=program, alternatives=alternatives))
        return cases

    def settle(self, step, event, sample, policy, receipt, cases):
        self.written[event] = step
        result, following = settle_availability(policy, self.waiting, event, sample)
        require((result is not None) == ("phase_availability" in receipt)
                and digest(result) == digest(receipt.get("phase_availability")), "different availability outcome")
        effects = self.forks.close(policy, self.waiting, event, sample, following)
        if result:
            self.counts.update(results=1, received_bytes=len(canonical(result)), retired=len(result["retired"]))
            for notification in result["received"]:
                first = notification["generation"] == 1
                label = "first" if first else "retry"
                self.counts.update({label+"_notices": 1, label+"_requested": len(notification["sites"])})
            for notice in self.waiting:
                if notice["id"] in result["dropped"]:
                    self.counts["first_cut" if notice["generation"] == 1 else "retry_cut"] += 1
            endpoints = {i for r in policy["rows"] if r["status"] == "known" for i in r["sites"]}
            for case, use in zip(cases, result["uses"], strict=True):
                require(use["notice"] == case["notice"], "unmatched payment")
                step_type, phase = case["section"], case["phase"]
                present = phase <= len(sample.windows) if sample else None
                verdict = use["status"]
                self.counts[step_type+"_status_"+verdict] += 1
                self.counts[step_type+"_"+case["old"]+"_"+str(present)] += 1
                if use["colours"] is not None:
                    self.counts.update({step_type+"_agreed": use["agreed"],
                                        step_type+"_disagreed": use["disagreed"]})
                    repeated = len(endpoints.intersection(case["sites"])) if phase == len(sample.windows) else 0
                    self.counts[step_type+"_also_endpoint"] += repeated
                for arm, option in case["alternatives"].items():
                    self.arms[step_type][arm].update(costs(option, present, len(case["sites"])))
                    self.arms[step_type+"_groups"][arm].update(costs(option, present, 1))
                witness = step_type+"_"+case["mode"]+"_"+verdict
                self.examples.setdefault(witness, dict(case, use=use))
                if step_type == "retry" and verdict == "supported" and case["mode"] == "read":
                    self.examples.setdefault("recovered", dict(case, use=use))
        else:
            require(not cases, "unpaid opportunity")
        if result or effects:
            self.timeline.append([step, event, policy["seal"], digest(result), digest(cases), digest(effects)])
        self.waiting = following

    def report(self):
        self.cut("end")
        for name in ("first", "retry"):
            c = self.counts
            require(c[name+"_notices"] == sum(c[name+"_"+k] for k in ("returned", "reset", "end", "cut")),
                    "lost notice between original issue and payment")
        require(self.counts["first_returned"] == self.forks.totals["opened"] and
                self.forks.totals["opened"] == sum(self.forks.totals[k] for k in ("reset", "closed", "end")),
                "unaccounted notification branch")
        return dict(counts=self.counts, alternatives=dict(self.arms), notifications=self.forks.totals,
                    witness=self.forks.examples, examples=self.examples, timeline=digest(self.timeline))


def agreed(old, new, kind):
    """The first read, answers, revisions and original caller remain fixed."""
    ignored = ({"seal"} if kind == "issue" else {"source"}) | {"phase_availability", "phase_projection", "region"}
    require(old is not None and new is not None and
            {k: v for k, v in old.items() if k not in ignored} == {k: v for k, v in new.items() if k not in ignored},
            "changed original "+kind)
    if kind == "issue":
        for x in (new, old):
            require(x["seal"] == digest({k: v for k, v in x.items() if k != "seal"}), "misbound old issue")


def case(row, archive, current, verified):
    game = row["game"]
    source, = SOURCE.glob(game+"-*.jsonl.gz")
    ledger = archive/("events-"+source.name)
    trace = current/ledger.name
    origin = archive/"review-02"/game/"summary.json"
    summary = verified/game/"summary.json"
    legacy, review = (json.loads(p.read_bytes()) for p in (origin, summary))
    keys = {source: row["source"], ledger: row["trace"], origin: row["report"], trace: review["trace"]}
    require(all(checksum(p) == key for p, key in keys.items()) and legacy["trace"] == row["trace"] and
            legacy["archive"] == review["archive"] == row["source"] and
            legacy["actions"] == review["actions"] == row["events"] and
            legacy["counts"] == review["counts"], "altered evidence or baseline")
    prefix_steps = json.loads(origin.with_name("steps.json").read_bytes())
    steps = json.loads(summary.with_name("steps.json").read_bytes())
    require(digest(prefix_steps) == legacy["commitments"] and digest(steps) == review["commitments"]
            and len(prefix_steps) == len(steps) == row["events"], "missing observation commitments")
    study = Study()
    samples, n = [], 0
    with gzip.open(source) as raw, gzip.open(ledger) as earlier, gzip.open(trace) as latest:
        for line in raw:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                before, prior = receipt_of(packet, next(raw))
                study.cut("reset")
                samples.clear()
                continue
            if packet["kind"] != "dispatch":
                continue
            n += 1
            old, paid = json.loads(next(earlier)), json.loads(next(latest))
            command = packet["value"]["action"]
            issue = paid["issue"]
            check, comparator = steps[n-1], prefix_steps[n-1]
            require(n == old["number"] == paid["number"] == packet["number"] == comparator["step"] == check["step"]
                    and check["before"] == comparator["before"] == before
                    and check["action"] == comparator["action"] == paid["command"] == old["command"] == command,
                    "changed original order")
            frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
            if issue is None:
                require(command[0] == 7 and old["issue"] is None, "missing authorized question")
                study.counts["excluded"] += 1
                study.cut("reset")
            else:
                agreed(old["issue"], issue, "issue")
                require(issue["seal"] == check["generated_reads"]["seal"] and
                        old["issue"]["seal"] == comparator["generated_reads"]["seal"], "substituted caller")
                prefix = Prefix(samples, frame, command)
                opportunities = study.issue(n, prefix, issue)
            study.probes(issue, paid["probe"], "issue", prefix=prefix if issue is not None else None)
            # Neither the observed length nor any actual colour arrives
            # before the four comparison arms and every withdrawal are fixed.
            old_payment, result = json.loads(next(earlier)), json.loads(next(latest))
            event, reply = check_binding(packet, paid, result, before, next(raw))
            boundary = classify(prior, result["event"], reply)
            require(event == comparator["event"] == check["event"] and result["event"] == old_payment["event"]
                    and boundary == comparator["boundary"] == check["boundary"], "different outcome")
            sample = None
            if boundary == "continuous":
                windows = [np.asarray(f, dtype=np.uint8).ravel() for f in reply["frame"]]
                sample = original(result["event"], command, frame.ravel(), windows)
                samples.append(sample)
            else:
                samples.clear()
            study.probes(issue, result["probe"], "payment", receipt=result["result"])
            if issue is not None:
                agreed(old_payment["result"], result["result"], "result")
                study.settle(n, event, sample, issue, result["result"], opportunities)
            else:
                require(sample is None and old_payment["result"] is None and result["result"] is None,
                        "unclaimed original payment")
            before, prior = event, reply
        require(not earlier.read(1) and not latest.read(1) and n == row["events"], "lost or extra historical action")
    require(all(checksum(p) == key for p, key in keys.items()), "changed during observation trial")
    return dict(game=game, source=row["source"], trace=review["trace"], commitments=review["commitments"],
                first=row["trace"], actions=n, **study.report())


def combine(games):
    totals, notifications = Counter(), Counter()
    arms = defaultdict(lambda: defaultdict(Counter))
    for r in games:
        totals.update(r["counts"])
        notifications.update(r["notifications"])
        for period, options in r["alternatives"].items():
            for name, charges in options.items():
                arms[period][name].update(charges)
    for group in arms.values():
        require(set(group) == {"latest", "attempt", "projected", "learned"}
                and len({v["slots"] for v in group.values()}) == 1, "different comparison scopes")
        for v in group.values():
            require(v["slots"] == v["attempted"]+v["deferred"]+v["unanswered"]+v["boundary"]
                    and v["attempted"] == v["received"]+v["unnecessary"]
                    and v["deferred"] == v["missed"]+v["avoided"]
                    and v["unanswered"] == v["unclaimed"]+v["absent"], "unaccounted attempt or missed read")
    require(totals["programs"] >= totals["retired"] and totals["paths"] >= totals["guards"],
            "inferred guard without a selected historical path")
    return dict(counts=totals, notifications=notifications, alternatives=dict(arms))


def specification():
    require(checksum(PLAN) == STAMP, "changed missing-use registration")
    spec = json.loads(PLAN.read_bytes())
    require(spec["raw_sha256"] == INTENT and checksum(PLAN.with_name(spec["source"])) == spec["source_sha256"],
            "changed outcome-blind scope")
    cases = [r for r in enrollment()["cases"] if r["case"] == spec["cohort"]]
    require(len(cases) == 25 and sum(r["events"] for r in cases) == spec["known"]["actions"],
            "incomplete original schedule")
    return spec, cases


def run(archive, current, verified, output, *, inspect=False):
    spec, cases = specification()
    path = output/"intent.json"
    if inspect:
        producer = json.loads(path.read_bytes())["producer"]
    else:
        require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "dirty observer")
        producer = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        output.mkdir()
    require(availability_at(producer), "missing authorization for follow-up")
    cfg = json.loads((current/"counts.json").read_bytes())
    native = action_category_identity()
    require(cfg["native"] == native and len(cfg["results"]) == len(cases), "missing native replay")
    for row, paid in zip(cases, cfg["results"], strict=True):
        verify_version(paid, True, field="phase_availability_version")
        require(row["source"] == paid["digest"] and row["events"] == paid["counts"]["dispatches"],
                "selected or unrelated observations")
    stamp = seal(path, dict(producer=producer, registration=STAMP, native=native,
                            measured=checksum(current/"counts.json"), control=False, formal=False), not inspect)
    games = []
    for r in cases:
        start = perf_counter()
        data = case(r, archive, current, verified)
        seal(output/(r["game"]+".json"), data, not inspect)
        games.append(data)
        print(json.dumps(dict(game=r["game"], seconds=round(perf_counter()-start, 2),
                              peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                              actions=data["actions"], first=data["counts"]["first_returned"])), flush=True)
    joined = combine(games)
    known = spec["known"]
    for earlier, field in (("unobserved_groups", "first_notices"), ("unobserved_slots", "first_requested"),
                           ("first_return", "first_returned"), ("old_reader_return", "first_prior_same"),
                           ("no_reader_return", "first_prior_absent"), ("same_reader_unknown", "first_same_False"),
                           ("no_reader_unknown", "first_absent_False")):
        require(known[earlier] == joined["counts"][field], "changed original loss or first opportunity")
    require(checksum(path) == stamp and checksum(current/"counts.json") == json.loads(path.read_bytes())["measured"],
            "changed protocol during review")
    result = dict(intent=stamp, producer=producer, reports=digest(games), actions=sum(r["actions"] for r in games),
                  **joined)
    print(seal(output/"summary.json", result, not inspect))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("current", type=Path)
    cli.add_argument("verified", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--inspect", action="store_true")
    args = cli.parse_args()
    run(args.archive, args.current, args.verified, args.output, inspect=args.inspect)
