"""Forward authenticated Public50 terminal requests to the frozen independent reader.

The capture observer never starts Julia or an SDK, and closes each original
request before reading its answer. The second pass receives only this sealed
projection. Both passes rebuild the old members and charge the same guards.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import tomllib

import numpy as np

from scripts.v21_capture_identity import ROOT, action_category_identity
from scripts.v22_generated_reads import Prefix
from scripts.v22_guard_review import GuardReview
from scripts.v22_operational import digest, require
from scripts.v22_phase_contract import public_contracts
from scripts.v22_rebind_trials import candidates, settlement, validate_binding
from scripts.v22_whole_trials import seal
from tests.bench.v22_guard_ordinary import ordinary
from tests.bench.v22_rebind_archive import (
    STAMP, SOURCE_PLAN, Effects, aggregate, canonical, challenge, charge, checksum,
    material, probe, stream, surface,
)

LOCK = SOURCE_PLAN.with_name("29-rebind-public-intent.json")
INTENT = "59260057158e5fd9138f1330e4ede702cb29213bc973417e720eb94e79da8b9c"


def enrollment():
    require(checksum(LOCK) == INTENT and checksum(SOURCE_PLAN) == STAMP, "changed admission rules")
    rule = json.loads(LOCK.read_bytes())
    suite = ROOT/rule["suite"]
    require(rule["legacy_intent_sha256"] == STAMP and checksum(suite) == rule["suite_sha256"] and
            tomllib.loads(suite.read_text())["game_ids"] == rule["games"] and
            rule["ordinary_actions"] == rule["budget_per_game"]*len(set(rule["games"])) and
            all(checksum(ROOT/name) == ref for name, ref in rule["rule_sha256"].items()),
            "changed cohort or frozen trial")
    return rule


def check_schedule(spec, entries):
    require([r["game"] for r in entries] == spec["games"], "wrong order or missing game")
    total = 0
    for row in entries:
        n = row["actions"]
        limit = spec["budget_per_game"]
        require(type(n) is int and 0 <= n <= limit and row["source"] == spec["source"] and
                row["missing"] == limit-n and row["status"] == (
                    "complete" if n == limit else "short" if n else "unavailable"),
                "wrong source, budget or missing count")
        total += n
    return dict(expected=spec["ordinary_actions"], attempted=total, missing=spec["ordinary_actions"]-total)


def restore(prefix, before):
    """Restore the current suffix exactly once after a cut or isolated input."""
    samples = prefix.samples
    event = samples[0].before if samples else before
    frame = samples[0].prior if samples else prefix.current
    prior = frame
    cursor = event
    events = []
    for row in samples:
        require(row.before == cursor and np.array_equal(prior, row.prior), "restored across a lost source")
        frames = [f.reshape(-1, prefix.width) for f in row.windows]
        events.append(dict(event=row.event, command=row.command, surface=surface(frames)))
        cursor, prior = row.event, row.windows[-1]
    require(before == cursor and np.array_equal(prior, prefix.current), "restored a different current input")
    return dict(event=event, surface=surface([frame.reshape(-1, prefix.width)]), samples=events)


def decode(item):
    return np.frombuffer(bytes.fromhex(item["pixels"]), dtype=np.uint8).reshape(-1, *item["extent"])


class Passage:
    """Forward only signed original questions. A reset discards all previous eligibility."""

    def __init__(self, write=None, *, native=None, worker=None, inspect=False):
        self.watch = GuardReview()
        self.effects = Effects()
        self.worker, self.native, self.inspect = worker, native, inspect
        self.write = write
        self.decisions, self.costs, self.reasons = Counter(), Counter(), Counter()
        self.last = self.pending = self.frame = self.expected = None
        self.start = False
        self.needs_restore = True
        self.bindings = []
        self.examples = {}

    @property
    def samples(self):
        return self.watch.samples

    @property
    def seen(self):
        return self.watch.seen

    def reset(self):
        require(self.pending is None, "unpaid request at reset")
        self.watch.reset()
        self.start = self.needs_restore = True

    def publish(self, record):
        if self.write:
            self.write(record)
        if self.expected is not None:
            require(digest(record) == digest(self.expected), "different sealed request or payment")
            self.expected = None

    def prepare(self, before, prior, command, issue, *, revoked=(), isolated=False):
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        require(self.pending is None and (self.start and before not in self.seen or
                not self.start and self.last == before and np.array_equal(frame, self.frame)) and
                set(revoked) <= {r.event for r in self.samples}, "different original prefix")
        count = len(self.samples)
        self.watch.prepare(before, prior, command, issue, revoked=revoked, isolated=isolated)
        if count > len(self.samples):
            self.needs_restore = True
            self.reasons["lost_samples"] += count-len(self.samples)
        prefix = Prefix(self.samples, frame, command)
        claim = None
        if issue is not None:
            if self.worker:
                if self.needs_restore:
                    reply = self.worker(op="restore", **restore(prefix, before))
                    require(reply["native"] == self.native and reply["reads"] == issue["reads"],
                            "changed native context")
                    charge(self.costs, "restore", reply["cost"])
                    self.costs["restores"] += 1
                    self.needs_restore = False
                request = material(issue)
                signed = self.worker(op="ask", command=command, source=request)
                claim = signed["claim"]
                validate_binding(prefix, issue, claim)
                charge(self.costs, "issue", signed["cost"])
                self.costs.update(source_bytes=len(canonical(request)), claim_bytes=len(canonical(claim)))
                if self.inspect:
                    require(challenge(prefix, issue, claim) == 4*len(claim["rows"]), "missing challenges")
            else:
                claim = candidates(prefix, issue)
            self.decisions.update(claim["counts"])
            self.reasons["signed"] += 1
            if not claim["rows"]:
                self.reasons["no_applicable" if any("." in k for k in claim["counts"]) else "no_caller"] += 1
        else:
            self.needs_restore = True
            self.reasons["isolated" if isolated else "not_eligible"] += 1
        self.publish(dict(op="ask", step=len(self.seen)+1, start=self.start, before=before, command=command,
                          menu=prior["available_actions"], isolated=isolated, revoked=sorted(revoked),
                          surface=surface([frame]) if self.start else None,
                          issue=issue, claim=claim and claim["id"]))
        self.pending = before, prefix, issue, claim
        self.start = False

    def settle(self, event, data, paid, boundary):
        require(self.pending is not None, "unissued response")
        before, prefix, issue, claim = self.pending
        report = self.watch.settle(event, data, paid, boundary)
        frames = np.asarray(data["frame"], dtype=np.uint8)
        active = boundary == "continuous"
        actual = frames[-1].ravel() if active else None
        payment, brief = None, None
        if claim is not None:
            brief = {k: paid[k] for k in ("event", "source", "status", "uses")}
            payment = settlement(claim, actual, event)
            if self.worker:
                answer = self.worker(op="close", event=event, surface=surface(frames), continuous=active)
                require(digest(answer["result"]) == digest(payment) and
                        answer["revoked"] == probe(claim, payment), "unbound settlement or withdrawal")
                charge(self.costs, "settle", answer["cost"])
                charge(self.costs, "probe", answer["probe"])
                self.costs.update(result_bytes=len(canonical(payment)), revoked=len(answer["revoked"]))
            if not active:
                self.needs_restore = True
        self.reasons["boundary."+boundary] += 1
        comparison = self.effects.add(prefix, issue, claim, payment, actual)
        row = dict(step=len(self.seen), before=before, event=event, command=prefix.command, boundary=boundary,
                   source=(issue or {}).get("seal"), claim=claim and claim["id"], result=digest(payment),
                   comparison=comparison)
        if claim is not None:
            for r, use in zip(claim["rows"], payment["uses"], strict=True):
                key = r["mode"]+"."+use["status"]
                if key not in self.examples:
                    self.examples[key] = dict(row, row=r, use=use, support=[claim["reads"][k] for k in r["support"]])
        self.bindings.append(row)
        self.publish(dict(op="close", step=len(self.seen), event=event, boundary=boundary,
                          surface=surface(frames), paid=brief, binding=digest(row)))
        self.frame, self.last, self.pending = frames[-1], event, None
        return report

    def finish(self):
        require(self.pending is None and self.expected is None and len(self.seen) == len(self.bindings),
                "incomplete paid transfer")
        return dict(effects=self.effects.report(), reasons=self.reasons, guards=self.watch.finish(),
                    decisions=self.decisions, answers=digest(self.bindings), examples=self.examples)


def replay_record(observer, item):
    observer.expected = item
    if item["op"] == "ask":
        if item["start"]:
            observer.reset()
            frame, = decode(item["surface"])
        else:
            require(observer.frame is not None, "missing initial frame")
            frame = observer.frame
        prior = dict(frame=[frame], available_actions=item["menu"])
        observer.prepare(item["before"], prior, item["command"], item["issue"],
                         revoked=item["revoked"], isolated=item["isolated"])
    else:
        require(item["op"] == "close", "unrecognized payment")
        observer.settle(item["event"], dict(frame=decode(item["surface"])), item["paid"], item["boundary"])


def extract_case(root, row, output, *, inspect=False):
    """Read one sealed source in order. Stream on the first pass and compare on the second."""
    path = output/(row["game"]+".jsonl.gz")
    with path.open("rb" if inspect else "xb") as raw, gzip.GzipFile(
            fileobj=raw, filename="", mode="rb" if inspect else "wb", mtime=0, compresslevel=3) as packets:
        def emit(item):
            encoded = canonical(item)+b"\n"
            if inspect:
                require(packets.readline() == encoded, "compact record differs from original")
            else:
                packets.write(encoded)
                packets.flush()
        watcher = Passage(emit)
        bound = ordinary(row, root, watcher, lambda report: None)
        if inspect:
            require(not packets.read(1), "trailing compact data")
    report = watcher.finish()
    return dict(game=row["game"], source=row["batch"], review=row["summary"], issued=bound["issued"],
                commitments=bound["commitments"], actions=len(watcher.seen),
                report=digest(report), history=checksum(path))


def extract(root, output, *, inspect=False):
    spec = enrollment()
    if not inspect:
        output.mkdir()
    entries = []
    source = spec["source"]
    for game in spec["games"]:
        review = Path(source)/"checks"/game
        path = root/review/"receipts"/"summary.json"
        if not path.exists() or json.loads(path.read_bytes()).get("partial"):
            result = dict(source=source, game=game, status="unavailable", actions=0,
                          missing=spec["budget_per_game"], reason="partial" if path.exists() else "missing")
        else:
            public = root/source/"captures"/game/game/"public"
            require(public_contracts(public, spec["issued_by"]) == (True, True), "changed public build")
            row = dict(game=game, batch=source, review=str(review), summary=checksum(path))
            result = extract_case(root, row, output, inspect=inspect)
            missing = spec["budget_per_game"]-result["actions"]
            require(result["actions"] > 0 and missing >= 0, "over budget or empty original")
            result.update(missing=missing, status="short" if missing else "complete")
        entries.append(result)
        print(game, result["status"], result["actions"], flush=True)
    schedule = check_schedule(spec, entries)
    manifest = dict(enrollment=INTENT, build=spec["issued_by"], entries=entries, **schedule)
    return seal(output/"manifest.json", manifest, not inspect)


def replay_case(folder, entry, native, worker, *, inspect=False):
    path = folder/(entry["game"]+".jsonl.gz")
    require(checksum(path) == entry["history"], "changed compact source")
    observer = Passage(native=native, worker=worker, inspect=inspect)
    with gzip.open(path, "rb") as stream:
        for line in stream:
            replay_record(observer, json.loads(line))
    report = observer.finish()
    require(len(observer.seen) == entry["actions"] and digest(report) == entry["report"] and
            checksum(path) == entry["history"], "unbalanced payments")
    return dict(game=entry["game"], source=entry["history"], costs=observer.costs,
                **report.pop("effects"), **report)


def replay(folder, output, expected, *, inspect=False):
    spec = enrollment()
    path = folder/"manifest.json"
    require(checksum(path) == expected, "different transfer seal")
    manifest = json.loads(path.read_bytes())
    entries = manifest["entries"]
    schedule = check_schedule(spec, entries)
    require(manifest == dict(enrollment=INTENT, build=spec["issued_by"], entries=entries, **schedule),
            "changed enrollment or accounting")
    native = action_category_identity()
    rows = []
    with stream(output, inspect, program=Path(__file__).with_suffix(".jl")) as worker:
        intent = seal(output/"intent.json", dict(enrollment=INTENT, native=native, manifest=expected,
                                               control=False, ordinary_credit=False, sdk=False), not inspect)
        for entry in entries:
            if not entry["actions"]:
                continue
            row = replay_case(folder, entry, native, worker, inspect=inspect)
            seal(output/(row["game"]+".json"), row, not inspect)
            rows.append(row)
            print(row["game"], row["frames"]["attempted"], flush=True)
        require(worker(op="done") == dict(steps=sum(r["reasons"]["signed"] for r in rows)),
                "missing paid trials")
    require(rows and checksum(path) == expected, "no verifiable review or changed source")
    summary = dict(intent=intent, trace=checksum(output/"responses.jsonl.gz"), schedule=schedule,
                   incomplete=[e["game"] for e in entries if e["missing"]], games=digest(rows), **aggregate(rows))
    require(summary["frames"]["attempted"] == schedule["attempted"], "changed action count")
    return seal(output/"summary.json", summary, not inspect)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="command", required=True)
    for name in ("extract", "replay"):
        mode = cli.add_parser(name)
        mode.add_argument("source", type=Path)
        mode.add_argument("output", type=Path)
        mode.add_argument("--inspect", action="store_true")
        if name == "replay":
            mode.add_argument("--sealed", required=True)
    args = parser.parse_args()
    if args.command == "extract":
        print(extract(args.source, args.output, inspect=args.inspect))
    else:
        print(replay(args.source, args.output, args.sealed, inspect=args.inspect))
