"""Original co-change candidates and missing phase readers, before seeing a later result."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter

from scripts.v22_generated_reads import Prefix
from scripts.v22_guard_review import GuardReview
from scripts.v22_object_recurrence import Future, Unknown, evidence, observe
from scripts.v22_operational import digest, require
from tests.bench.v22_generated_reads import checksum
from tests.bench.v22_guard_occurrences import legacy, line
from tests.bench.v22_guard_ordinary import ordinary
from tests.bench.v22_phase_holdout import enrollment


class Review(GuardReview):
    def __init__(self, send):
        super().__init__()
        self.future = Future()
        self.unknown = Unknown()
        self.send = send
        self.trial = None

    def expire(self, cause):
        self.future.expire(cause)
        self.unknown.expire(cause)

    def reset(self):
        super().reset()
        self.expire("reset")

    def prepare(self, before, prior, command, issue, *, revoked=(), isolated=False):
        n = len(self.samples)
        super().prepare(before, prior, command, issue, revoked=revoked, isolated=isolated)
        if len(self.samples) < n:
            # The earlier context may include an invalidated ancestor.
            self.expire("cut")
        objects, phases = [], []
        if issue:
            _, _, frame, _, declared = self.pending
            prefix = Prefix(self.samples, frame, command)
            objects = self.future.prepare(prefix, issue, {r["id"]: r["cuts"] for r in declared})
            phases = self.unknown.prepare(prefix, issue)
        self.trial = dict(step=len(self.seen)+1, before=before, command=command, objects=objects, phases=phases,
                          seal=(issue or {}).get("seal"))
        self.send(dict(request=self.trial))

    def settle(self, event, data, result, boundary):
        issue = self.pending[1]
        record = super().settle(event, data, result, boundary)
        plan, self.trial = self.trial, None
        sample = self.samples[-1] if issue and boundary == "continuous" else None
        outcomes = [observe(q, sample) for q in plan["objects"]]
        returned = [self.unknown.close(q, sample) for q in plan["phases"]]
        candidates, missing = [], []
        if sample is not None:
            require(sample.event == event, "wrong observation")
            width = issue["extent"][1]
            candidates = evidence(record["step"], issue["seal"], sample, result["candidates"], width)
            self.future.remember(candidates)
            missing = self.unknown.remember(record["step"], issue, sample, width)
            require(sum(len(r["sites"]) for r in missing) ==
                    sum(u["status"] == "unknown" for u in result["uses"]), "unexplained missing answers")
        elif issue:
            self.expire("boundary")
        self.send(dict(payment=dict(event=event, boundary=boundary, request=digest(plan),
                                    candidates=candidates, missing=missing, objects=outcomes, phases=returned)))
        return record

    def finish(self):
        require(self.trial is None, "missing reply")
        source = super().finish()
        return dict(actions=source["counts"]["actions"], guards=digest(source),
                    objects=self.future.finish(), phases=self.unknown.finish())


class Counts:
    """Price only actually signed terminal answers and separately paid phase slots."""
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.examples = {}
        self.request = None

    def retain(self, name, plan, result, event):
        if name not in self.examples:
            self.examples[name] = dict(step=self.request["step"], event=event, plan=plan, result=result)

    def receive(self, message):
        if "request" in message:
            require(self.request is None, "open observation")
            self.request = message["request"]
            return
        r = message["payment"]
        require(self.request and r["request"] == digest(self.request), "different pre-commitment")
        event = r["event"]
        seen = {}
        for plan, answer in zip(self.request["objects"], r["objects"], strict=True):
            c = self.counts["role"]
            terminal = answer["terminal"]
            c[terminal] += 1
            self.counts["process"][answer["process"]] += 1
            if terminal == "boundary":
                continue
            actual, old = answer["actual"], plan["source"]
            c.update(members=len(actual), answered=answer["issued"], errors=answer["signed_errors"])
            for k, p, v in zip(old["sites"], plan["predicted"], actual, strict=True):
                require(seen.setdefault(k, (p, v)) == (p, v), "mixed actual readers")
            if answer["wrong"] is not None:
                c.update(complete_members=len(actual), complete_errors=answer["wrong"], old_errors=answer["old_wrong"],
                         beats_uniform=int(answer["beats_uniform"]))
            self.counts["slots"].update(answer["phases"])
            if answer["swap"]:
                c["different_roles"] += 1
                if answer["beats_uniform"] and not answer["wrong"]:
                    c["fully_separated"] += 1
                    self.retain("role_swap", plan, answer, event)
            if answer["omit"]:
                c["single_omission"] += 1
            if not answer["source_bound"]:
                continue
            all_bound = self.counts["bound"]
            all_bound[answer["process"]] += 1
            all_bound[terminal] += 1
            all_bound.update(members=len(actual), errors=answer["wrong"])
            self.retain("bound_"+answer["process"], plan, answer, event)
            if answer["omit"]:
                all_bound["single_omission"] += 1
                self.retain("bound_omission", plan, answer, event)
            if old["word"][-1][2] == old["word"][0][1]:
                all_bound["hold"] += 1
                continue
            all_bound["edit"] += 1
            cut = self.counts["external"]
            for test in plan["external"]:
                cut[test["status"]] += 1
            if plan["external"]:
                cut["tested"] += 1
                decisive = any(t["status"] == "required" and t["loss"] == "output" for t in plan["external"])
                if decisive:
                    cut[terminal] += 1
                    if terminal == "supported" and answer["process"] == "same":
                        cut["same"] += 1
                        self.retain("needed_context", plan, answer, event)
        self.counts["distinct"].update(members=len(seen), answered=sum(p is not None for p, v in seen.values()),
                                       errors=sum(p is not None and p != v for p, v in seen.values()))
        for plan, answer in zip(self.request["phases"], r["phases"], strict=True):
            state = answer["state"]
            key = plan["status"]+"."+state
            self.counts["later"][key] += 1
            if "actual" in answer:
                self.counts["later_members"].update(visible=len(answer["actual"]), answered=answer["issued"],
                                                   errors=answer["errors"], old_misses=answer["old_value_misses"])
            self.retain("phase_"+key, plan, answer, event)
        self.request = None


def write(path, record, inspect):
    data = line(record)
    if not inspect:
        with path.open("xb") as target:
            target.write(data)
    require(path.read_bytes() == data, "changed recurrence summary")


def process(row, directory, out, adapter, *, inspect):
    start = perf_counter()
    game = row["game"].split("-")[0]
    path = out/(game+".jsonl.gz")
    counts = Counts()
    with path.open("rb" if inspect else "xb") as file, gzip.GzipFile(
            fileobj=file, mode="rb" if inspect else "wb", filename="", mtime=0, compresslevel=3) as trace:
        def commit(record):
            if inspect:
                require(trace.readline() == line(record), "different order, binding or response")
            else:
                trace.write(line(record))
                if "request" in record:
                    trace.flush()
            counts.receive(record)
        observer = Review(commit)
        raw = adapter(row, directory, observer, lambda record: None)
        require(not inspect or not trace.read(1), "trailing observations")
    summary = observer.finish()
    require(sum(counts.counts["process"].values()) == summary["objects"]["eligible"] and
            sum(counts.counts["later"].values()) == summary["phases"]["returned"], "lost first return")
    result = dict(**raw, **summary, charges=dict(counts.counts), examples=counts.examples, trace=checksum(path))
    write(out/(game+".json"), result, inspect)
    print(line(dict(game=game, seconds=round(perf_counter()-start, 3),
                    peak=getrusage(RUSAGE_SELF).ru_maxrss, actions=summary["actions"])).decode().strip(), flush=True)
    return result


def run(kind, directory, out, *, inspect=False, manifest=None, select=()):
    if kind == "legacy":
        fixed = enrollment()
        require(checksum(directory/"counts.json") == fixed["old_schedule"], "different historical archive")
        rows = [r for r in fixed["cases"] if r["case"] == "legacy"]
        adapter = legacy
    else:
        require(kind == "ordinary" and manifest and manifest.is_file(), "missing sealed manifest")
        rows = json.loads(manifest.read_bytes())["cases"]
        adapter = ordinary
    if select:
        rows = [r for r in rows if r["game"].split("-")[0] in select]
        require(len(rows) == len(select), "missing test selection")
    require(rows and len({r["game"] for r in rows}) == len(rows), "empty or repeated schedule")
    if not inspect:
        out.mkdir()
    parts = [process(row, directory, out, adapter, inspect=inspect) for row in rows]
    counts = defaultdict(Counter)
    for r in parts:
        for key, values in r["charges"].items():
            counts[key].update(values)
        counts["objects"].update(r["objects"])
        counts["phases"].update(r["phases"])
    report = dict(case=kind, games=[p["game"] for p in parts], selected=bool(select), raw=digest(parts),
                  counts=dict(counts), actions=sum(p["actions"] for p in parts), source=digest(rows))
    write(out/"summary.json", report, inspect)
    return checksum(out/"summary.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("legacy", "ordinary"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--select", nargs="+")
    args = parser.parse_args()
    print(run(args.kind, args.directory, args.out, inspect=args.inspect, manifest=args.manifest, select=args.select))
