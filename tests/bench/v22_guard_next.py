"""First later payment of a program which was only registered at the initial return."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v22_generated_reads import Prefix
from scripts.v22_guard_blind import stamp
from scripts.v22_operational import require
from tests.bench.v22_guard_feedback import Delivery, answer, contrast, suppress
from tests.bench.v22_guard_occurrences import line, menu
from tests.bench.v22_guard_ordinary import ordinary
from tests.bench.v22_guard_results import FROZEN
from tests.bench.v22_reversible_delay import Restrict


SOURCE = dict(ordinary="9db1141a48dbadb6db0d07c7f9a7e1bb793bd2cec51f43e3a24dffc483f9c814",
              menu="e52fe9bceb393d843a5bb4cd91bca63d28b7d071d167302a653b3885ef9dcb9d")


def later_calls(prefix, rows, waiting, step):
    by_id = {k: r for r in rows if r["status"] == "known" for k in r["causes"]}
    activated = []
    for q in waiting:
        require(q["step"] < step, "first use counted as a later consumption")
        trial = q["activation"]
        matches = [r for r in trial["variants"] if r["program"] in by_id]
        if not matches:
            continue
        current = by_id[matches[0]["program"]]
        require(current["sites"] == trial["sites"] and all(by_id[r["program"]] is current for r in matches),
                "different role or callers")
        read = matches[0]
        case = contrast(prefix, trial["failure"], trial["sites"],
                        dict(id=read["program"], port=read["port"], conflict=read["conflict"]))
        require(case["with"]["value"] == current["value"], "wrong later obligation")
        registration = suppress(prefix, trial["sites"], q["event"])
        both = {q["event"], trial["failure"]}
        removed = answer(Restrict(prefix, both), trial["sites"])
        require(len(both) == 2 and both.isdisjoint(removed["support"]), "retained an excluded outcome")
        activated.append(dict(registration=q, same_command=q["command"] == prefix.command,
                              same_prior=q["prior"] == current["prior"],
                              programs=[r["program"] for r in matches], actual_reader=case,
                              without_registration=registration, without_both=removed))
    return activated


class Subsequent(Delivery):
    def __init__(self):
        super().__init__()
        self.awaiting = []
        self.next = []
        self.history = []
        self.effects_next = Counter()

    def expire(self):
        self.effects_next["expired"] += len(self.awaiting)
        self.awaiting.clear()

    def reset(self):
        super().reset()
        self.expire()

    def prepare(self, before, prior, command, issue, **context):
        n = len(self.samples)
        super().prepare(before, prior, command, issue, **context)
        if issue is None:
            return
        if len(self.samples) < n:
            self.expire()
        prefix = Prefix(self.samples, self.pending[2], command)
        self.next = later_calls(prefix, issue["rows"], self.awaiting, len(self.seen)+1)

    def settle(self, event, data, result, boundary):
        issue = self.pending[1]
        current = super().settle(event, data, result, boundary)
        if issue is None:
            return current
        paid = boundary == "continuous"
        where = {k: current[k] for k in ("event", "before", "command", "seal", "step")}
        done = {id(q["registration"]) for q in self.next}
        self.awaiting = [p for p in self.awaiting if id(p) not in done]
        counts = self.effects_next
        for q in self.next:
            case = dict(**where, **q)
            self.history.append(case)
            if not paid:
                case.update(status="boundary")
                counts["boundary"] += 1
                continue
            trial = q["registration"]["activation"]
            current_read = q["actual_reader"]
            value = current_read["with"]["value"]
            original = next(r for r in trial["variants"] if r["program"] in q["programs"])
            first_issued = original["at_issue"]
            prior_value = first_issued["with"]["value"]
            missing = not first_issued["kept_port"] and first_issued["without"]["value"] != prior_value
            same = q["same_command"] and q["same_prior"] and value == prior_value
            observed = [int(self.samples[-1].windows[-1][i-1]) for i in trial["sites"]]
            continued = [k for k, seen in zip(trial["sites"], observed, strict=True)
                         if k in trial["fixed"] and value == seen]
            fallback = current_read["without"]["value"]
            later = "absent" if fallback is None else "same" if value == fallback else "different"
            strict = bool(missing and same and continued)
            case.update(status=later, observed=observed, continued=continued, strict=strict)
            counts.update(used=1, same_context=int(same), paid=len(observed), right=observed.count(value),
                          missing_at_first=int(missing), strict=int(strict))
            if strict:
                counts["strict_"+later] += 1
                counts["strict_positions"] += len(continued)
                original_only = q["without_registration"]["value"] == value
                duplicate = q["without_both"]["value"]
                counts["strict_registration_recovered"] += int(original_only)
                counts["strict_either"] += int(original_only and fallback == value and duplicate != value)
                removed = "absent" if duplicate is None else "same" if duplicate == value else "different"
                counts["strict_joint_"+removed] += 1
        if not paid:
            self.expire()
        else:
            prior = {row["id"]: row["prior"] for row in issue["rows"]}
            for r in self.targets:
                fresh = [v for v in r["variants"] if not v["publication"]]
                if fresh:
                    self.awaiting.append(dict(**where, prior=prior[r["role"]], activation=dict(r, variants=fresh)))
                    counts["registered"] += 1
        return current

    def subsequent(self):
        c = self.effects_next.copy()
        c["pending"] = len(self.awaiting)
        require(c["registered"] == c["used"]+c["boundary"]+c["expired"]+c["pending"], "missing later call")
        return dict(counts=c, history=self.history)


def run(kind, manifest, root, source):
    from scripts.v22_operational import digest
    summary = source/"summary.json"
    require(stamp(summary) == SOURCE[kind], "different enrolled delivery")
    earlier = json.loads(summary.read_bytes())
    if kind == "ordinary":
        require(manifest and manifest.is_file(), "supply original enrollment")
        rows = json.loads(manifest.read_bytes())["cases"]
        method = ordinary
    else:
        from tests.bench.v22_phase_menu_withdrawal import STUDY_RESULT, RESULT_STAMP
        require(stamp(STUDY_RESULT) == RESULT_STAMP, "changed original cohort")
        rows = json.loads(STUDY_RESULT.read_bytes())["cases"]
        method = menu
    cases = [json.loads((source/(g+".json")).read_bytes()) for g in earlier["games"]]
    require(digest(cases) == earlier["commitments"] and earlier["cohort"] == FROZEN[kind], "foreign observation")
    totals, result = Counter(), {}
    for row, case in zip(rows, cases, strict=True):
        obs = Subsequent()
        code = row["game"].split("-")[0]
        trace = source/(code+".jsonl.gz")
        require(code == case["game"] and case["trace"] == stamp(trace), "unrelated payment")
        with gzip.open(trace, "rb") as stream:
            def save(_):
                require(line(obs.extra) == stream.readline(), "different earlier payments")
            method(row, root, obs, save)
            require(not stream.read(1), "partial later payment replay")
        require(case["trace"] == stamp(trace), "changed during re-read")
        obs.finish()
        result[code] = obs.subsequent()
        totals.update(result[code]["counts"])
    return dict(source=SOURCE[kind], counts=totals, games=result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=list(SOURCE))
    cli.add_argument("raw", type=Path)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--manifest", type=Path)
    options = cli.parse_args()
    records = run(options.kind, options.manifest, options.raw, options.source)
    with options.output.open("xb") as out:
        out.write(line(records))
    print(records["counts"])
