"""Measure the first new full-vector question after a paid secondary observation.

This post-hoc study sees a fixed historical stream. It does not publish an
authority, dispatch an action, or retroactively settle a prior unknown.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_guard_blind import stamp
from scripts.v22_observation_blind import SealedObservations
from scripts.v22_operational import digest, require
from scripts.v22_phase_availability import (
    audit_availability, decision, identified, reduce_key, settle_availability,
)
from scripts.v22_phase_projection import member_row
from scripts.v22_whole_trials import seal
from tests.bench.v22_generated_reads import SOURCE, check_binding, classify, receipt_of
from tests.bench.v22_observation_trials import PLAN

REGISTRATION = PLAN.with_name("29-colour-intent.json")
FROZEN = "725e0a0f1f7c09585074b6d4b3fd36b1361fcdd98fc46f6b6b43c1ac28a8fe7f"


class Measured(Prefix):
    """Only paid answers are eligible. A gap remains part of the ordered history."""
    def __init__(self, prefix, ids):
        self.visible = prefix
        self.ids = [*ids, len(prefix.samples)]
        super().__init__([prefix.samples[i] for i in ids], prefix.current.reshape(-1, prefix.width), prefix.command)

    def value(self, i, port):
        return self.visible.value(self.ids[i], port)

    def ports(self, i, j):
        return self.visible.ports(self.ids[i], self.ids[j])


def vector(sample, request):
    t = request["phase"]
    if sample is None or len(sample.windows) < t:
        return None
    return [int(sample.windows[t-1][i-1]) for i in request["sites"]]


def alert(request, use, sample, step):
    require(sample is not None and use["event"] == sample.event and use["notice"] == request["id"] and
            use["mode"] == "read" and use["status"] == "supported" and use["present"] is True and
            request["command"] == sample.command and request["sites"] == sorted(set(request["sites"])) and
            all(1 <= i <= len(sample.prior) and sample.prior[i-1] == request["prior"] for i in request["sites"]) and
            identified("notice", **{k: v for k, v in request.items() if k != "id"}) == request and
            identified("use", **{k: v for k, v in use.items() if k != "id"}) == use, "foreign read or alert")
    actual = vector(sample, request)
    require(actual and use["colours"] == actual and len(actual) == use["disagreed"] + use["agreed"] and
            actual.count(request["value"]) == use["agreed"], "not a paid complete vector")
    if not use["disagreed"]:
        return None
    return identified("conditional", step=step, notice=request["id"], use=use["id"],
                      event=use["event"], phase=request["phase"], command=sample.command,
                      sites=request["sites"], prior=request["prior"], issuer=request["issuer"],
                      original=request["value"], observed=actual, difference=use["disagreed"])


def candidate(prefix, request, *, omitted=None):
    ids, outputs = [], []
    removed = 0
    for i, sample in enumerate(prefix.samples):
        value = vector(sample, request)
        if value is None:
            continue
        if sample.event == omitted:
            removed += 1
        else:
            ids.append(i)
            outputs.append(tuple(value))
    require(removed == int(omitted is not None), "missing or unpaid erased vector")
    if not ids:
        return dict(status="empty", active=[], value=None, key=[], rows=0)
    subset = Measured(prefix, ids)
    status, path, active, _, _ = subset.query(outputs)
    selected, answer = [], None
    if status == "known":
        output = outputs[active[0]]
        key, _, gap = reduce_key(subset, outputs, output, path)
        if gap is not None:
            status = "missing_read"
        else:
            selected = [path[k-1] for k in key]
            answer = list(output)
    return dict(status=status, active=[subset.samples[i].event for i in active], value=answer,
                key=selected, rows=len(ids))


def prepare(prefix, request):
    q = request
    require(identified("conditional", **{k: v for k, v in q.items() if k != "id"}) == q and
            q["command"] == prefix.command and all(prefix.current[i-1] == q["prior"] for i in q["sites"]),
            "incomplete later opportunity")
    supports = [s for s in prefix.samples if s.event == q["event"]]
    require(len(supports) == 1 and supports[0].command == q["command"]
            and vector(supports[0], q) == q["observed"], "future or missing colour signal")
    reads = [s.before for s in prefix.samples]+[prefix.samples[-1].event]
    frame = decision(prefix, dict(reads=reads, before=reads[-1], command=prefix.command), q["phase"])
    original = dict(id=q["issuer"], phase=q["phase"], prior=q["prior"],
                    members=[[(i-1) % prefix.width, (i-1)//prefix.width] for i in q["sites"]])
    complete = member_row(prefix, original, ())
    if frame["value"] is True:
        separate = candidate(prefix, q)
        without = candidate(prefix, q, omitted=q["event"])
    else:
        reason = "deferred" if frame["value"] is False else "unknown"
        separate = without = dict(status=reason, key=[], active=[], value=None, rows=0)
    values = dict(old=[q["original"]]*len(q["sites"]), latest=q["observed"], complete=complete["value"],
                  separate=separate["value"], without=without["value"])
    return dict(request=q, before=reads[-1], basis=digest(reads), permission=frame, values=values,
                complete=complete, separate=separate, without=without)


def quality(value, actual):
    return "none" if value is None else "right" if value == actual else "wrong"


class Later:
    def __init__(self):
        self.pending, self.timeline, self.examples = {}, [], {}
        self.counts = Counter()
        self.effects = []
        self.methods = defaultdict(Counter)
        self.pairs = defaultdict(Counter)

    def cut(self, reason):
        self.counts[reason] += len(self.pending)
        self.pending.clear()

    def receive(self, request, use, sample, step):
        q = alert(request, use, sample, step)
        self.counts["obtained"] += len(use["colours"])
        if q:
            require(q["id"] not in self.pending, "repeated alert")
            self.pending[q["id"]] = q
            self.counts.update(questions=1, slots=len(q["sites"]), different=q["difference"])

    def issue(self, prefix, plan, waiting, step):
        if not self.pending:
            return []
        active = {(row["phase"], y*prefix.width+x+1) for row in plan["phases"] for x, y in row["members"]}
        offers = plan.get("phase_availability") or {}
        registered = {r["id"]: r for r in waiting}
        for trial in offers.get("trials", []):
            if trial["mode"] == "read":
                active.update((trial["phase"], site) for site in registered[trial["notice"]]["sites"])
        asked, keys = [], set()
        for key, q in self.pending.items():
            if q["command"] != prefix.command or any(prefix.current[i-1] != q["prior"] for i in q["sites"]):
                continue
            require(step > q["step"], "same-event answer")
            positions = {(q["phase"], site) for site in q["sites"]}
            coverage = ("region" if "region" in plan else "covered" if positions <= active else
                        "partial" if positions & active else "repeated" if positions & keys else "new")
            keys.update(positions)
            reply = prepare(prefix, q)
            reply.update(coverage=coverage, step=step)
            asked.append(reply)
            self.counts["returned"] += 1
            self.counts["scope_"+coverage] += 1
        for row in asked:
            self.pending.pop(row["request"]["id"])
        return asked

    def settle(self, asked, sample, endpoints):
        for item in asked:
            q, values = item["request"], item["values"]
            n = len(q["sites"])
            ph = q["phase"]
            fresh = item["coverage"] == "new"
            actual = vector(sample, q)
            result = "boundary" if sample is None else "unavailable" if actual is None else "appeared"
            self.counts[result] += 1
            if sample is not None:
                require(sample.before == item["before"] and sample.command == q["command"]
                        and sample.event != q["event"], "unrelated later colour")
            overlap = len(endpoints.intersection(q["sites"])) if sample and ph == len(sample.windows) else 0
            outcome = dict(event=sample.event if sample else None, status=result, actual=actual, endpoint=overlap)
            self.timeline.append(digest([item, outcome]))
            if not fresh:
                continue
            self.counts["fresh_"+result] += 1
            same = values["separate"] == values["complete"]
            self.counts["offer_same" if same else "offer_different"] += 1
            self.counts["offer_slots_same" if same else "offer_slots_different"] += n
            self.counts["conditional_"+item["separate"]["status"]] += 1
            self.counts["call_"+str(item["permission"]["value"])] += 1
            for name, prediction in values.items():
                counts = self.methods[name]
                counts["requests"] += n
                if actual is None:
                    counts[result] += n
                    if prediction is not None:
                        counts["offered_"+result] += n
                elif prediction is None:
                    counts["unanswered"] += n
                else:
                    counts["read"] += n
                    counts["overlap"] += overlap
                    counts["wrong"] += sum(a != b for a, b in zip(prediction, actual, strict=True))
                    counts["full_correct"] += int(prediction == actual)
            if actual is None:
                continue
            forecast = values["separate"]
            for name, baseline in values.items():
                if name == "separate":
                    continue
                self.pairs[name+"_groups"][quality(forecast, actual)+"_"+quality(baseline, actual)] += 1
                for k, real in enumerate(actual):
                    x = None if forecast is None else forecast[k]
                    y = None if baseline is None else baseline[k]
                    self.pairs[name+"_slots"][quality(x, real)+"_"+quality(y, real)] += 1
            if forecast is None or q["event"] not in item["separate"]["active"]:
                continue
            self.counts["used"] += 1
            if forecast == values["without"]:
                continue
            self.counts["causal_groups"] += 1
            self.counts["causal_slots"] += n
            self.counts["causal_overlap"] += overlap
            kind = quality(forecast, actual)+"_"+quality(values["without"], actual)
            self.counts["causal_"+kind] += 1
            self.examples.setdefault(kind, dict(offer=item, outcome=outcome))
            self.effects.append(dict(use=q["use"], origin=q["event"], issued=q["step"], command=q["command"],
                                     sites=q["sites"], phase=ph, payment=sample.event, step=item["step"],
                                     actual=actual, values=values, key=item["separate"]["key"],
                                     outer=item["permission"]["id"], comparison=kind, proof=digest([item, outcome])))

    def report(self):
        self.cut("end")
        counts = self.counts
        require(counts["questions"] == sum(counts[k] for k in ("end", "returned", "cut", "reset"))
                and counts["returned"] == counts["appeared"]+counts["unavailable"]+counts["boundary"],
                "missing later colour opportunity")
        counts["causal_sources"] = len({r["origin"] for r in self.effects})
        counts["causal_events"] = len({r["payment"] for r in self.effects})
        counts["causal_distinct_sites"] = len({(r["payment"], r["phase"], site)
                                                for r in self.effects for site in r["sites"]})
        require(counts["causal_distinct_sites"] == counts["causal_slots"] and
                counts["offer_same"]+counts["offer_different"] == counts["scope_new"],
                "different payment scope or overlapping effect")
        return dict(counts=counts, methods=self.methods, pairs=self.pairs, examples=self.examples, effects=self.effects,
                    timeline=digest(self.timeline))


def review(entry, trace, steps):
    game = entry["game"]
    source, = SOURCE.glob(game+"-*.jsonl.gz")
    require(stamp(source) == entry["source"] and stamp(trace) == entry["trace"] and
            len(steps) == entry["actions"] and digest(steps) == entry["commitments"], "foreign historical stream")
    report = Later()
    waiting, prefix_samples = [], []
    n = 0
    with gzip.open(trace) as signed, gzip.open(source) as raw:
        for line in raw:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                before, prior = receipt_of(packet, next(raw))
                report.cut("reset")
                waiting, prefix_samples = [], []
                continue
            if packet["kind"] != "dispatch":
                continue
            step = steps[n]
            n += 1
            bound = json.loads(next(signed))
            plan = bound["issue"]
            current = np.asarray(prior["frame"][-1], dtype=np.uint8)
            command = packet["value"]["action"]
            require(step["step"] == n == packet["number"] and step["before"] == before and
                    step["action"] == command == bound["command"], "different observation position")
            if plan is not None:
                require(plan["before"] == before and plan["command"] == command and
                        plan["seal"] == step["generated_reads"]["seal"], "changed original reader")
                prefix = Prefix(prefix_samples, current, command)
                audit_availability(prefix, plan, waiting, (), strict=True)
                frozen = report.issue(prefix, plan, waiting, n)
                signed_offers = digest(frozen)
            else:
                require(command[0] == 7, "no permission at an ordinary opportunity")
                report.cut("cut")
            paid = json.loads(next(signed))
            event, reply = check_binding(packet, bound, paid, before, next(raw))
            status = classify(prior, paid["event"], reply)
            require(step["event"] == event and step["boundary"] == status, "different payment")
            sample = None
            if status == "continuous":
                windows = [np.asarray(f, dtype=np.uint8).ravel() for f in reply["frame"]]
                sample = original(paid["event"], command, current.ravel(), windows)
                prefix_samples.append(sample)
            else:
                prefix_samples.clear()
            if plan is not None:
                endpoints = {i for row in plan["rows"] if row["status"] == "known" for i in row["sites"]}
                report.settle(frozen, sample, endpoints)
                require(digest(frozen) == signed_offers, "future colour in a prepayment offer")
                checked, later = settle_availability(plan, waiting, event, sample)
                require(digest(checked) == digest(paid["result"].get("phase_availability")),
                        "changed secondary reading")
                live = {r["id"]: r for r in waiting}
                for use in (checked or {}).get("uses", []):
                    if use["colours"] is not None:
                        report.receive(live[use["notice"]], use, sample, n)
                waiting = later
            else:
                require(sample is None and paid["result"] is None, "unearned colour")
                waiting = []
            if sample is None:
                report.cut("cut")
            before, prior = event, reply
        require(not signed.read(1) and n == len(steps), "extra or missing attempt")
    require(stamp(source) == entry["source"] and stamp(trace) == entry["trace"],
            "changed stream in colour trial")
    return report.report()


def run(payments, output, *, inspect=False):
    require(stamp(REGISTRATION) == FROZEN, "changed colour scope")
    spec = json.loads(REGISTRATION.read_bytes())
    corpus = SealedObservations(payments, spec["receipt_sha256"])
    cfg = json.loads((payments/"intent.json").read_bytes())
    require(cfg["producer"] == spec["issuer"] and not cfg["control"] and not cfg["formal"],
            "changed observation contract")
    if not inspect:
        output.mkdir()
    sources = [Path(__file__), Path(__file__).parents[2]/"scripts/v22_generated_reads.py",
               Path(__file__).parents[2]/"scripts/v22_phase_availability.py",
               Path(__file__).parents[2]/"scripts/v22_phase_projection.py"]
    codes = {p.name: stamp(p) for p in sources}
    records, sums = [], Counter()
    methods, pairs = defaultdict(Counter), defaultdict(Counter)
    potential = Counter()
    for game, entry in corpus.cases.items():
        c = Counter(entry["counts"])
        obtained = sum(c[stage+"_agreed"]+c[stage+"_disagreed"] for stage in ("first", "retry"))
        different = c["first_disagreed"]+c["retry_disagreed"]
        potential.update(actions=entry["actions"], received=obtained, different=different,
                         overlapping_terminal=c["first_also_endpoint"]+c["retry_also_endpoint"])
        if different:
            trace, = payments.parent.glob("events-"+game+"-*.jsonl.gz")
            rows = json.loads((payments.parent/"review-01"/game/"steps.json").read_bytes())
            report = review(entry, trace, rows)
            require(report["counts"]["obtained"] == obtained and report["counts"]["different"] == different,
                    "lost alert or repeated receipt")
        else:
            report = dict(counts=Counter(obtained=obtained), methods={}, pairs={}, examples={}, timeline=digest([]))
        row = dict(game=game, source=entry["source"], trace=entry["trace"], reviewed=bool(different), **report)
        seal(output/(game+".json"), row, not inspect)
        records.append(row)
        sums.update(row["counts"])
        for identity, values in row["methods"].items():
            methods[identity].update(values)
        for identity, values in row["pairs"].items():
            pairs[identity].update(values)
    require(potential == Counter(spec["prior"]) and stamp(REGISTRATION) == FROZEN and
            stamp(payments/"summary.json") == spec["receipt_sha256"] and
            codes == {p.name: stamp(p) for p in sources}, "changed scope or scan")
    combined = dict(registration=FROZEN, study=spec["receipt_sha256"], code=codes, reports=digest(records),
                    historical=True, control=False, available=potential, counts=sums, methods=methods, pairs=pairs)
    print(seal(output/"summary.json", combined, not inspect))
    return combined


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payments", type=Path, help="复读资格逐步核验的 payment-01")
    parser.add_argument("output", type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    run(args.payments, args.output, inspect=args.inspect)
