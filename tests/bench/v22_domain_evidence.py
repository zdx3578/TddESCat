"""Challenge two sealed V22 domain-reader captures without starting an SDK session."""
import argparse
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
import statistics

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v22_domain_reads import audit_domain, domain_row, RULE
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from tests.bench.v22_domain_trials import collect, ENROLLED

ISSUER = "21a2c65dd0aa7c29aa2e96b2f7c86ac16c5ad903"
CAPTURES = {
    "sdk": "c4b7ff220529a2a08b18290e2566f6c5f5ce2a3bf8620fb7208fd6d4b58de582",
    "archive": "ab99c4861e73feaae60f2e4ab80a0b4f75f130937b70df61ac2b2b761afce233",
}


def probe(prefix, issue, claim):
    counts = Counter()
    audit_domain(prefix, issue, claim)
    if claim is None:
        return counts

    def deny(kind, value, retired=()):
        if value is not None:
            value["id"] = "generated-read/domain/" + digest({k: v for k, v in value.items() if k != "id"})
        try:
            audit_domain(prefix, issue, value, retired)
        except ValueError:
            counts[kind] += 1
        else:
            raise ValueError("accepted domain corruption: "+kind)

    deny("omitted_claim", None)
    deny("unauthorized_control", dict(claim, control=True))
    for i, r in enumerate(claim["rows"]):
        before = [prefix.samples[k-1] for k in r["veto"]]
        # A counterfactual query of the same predicate at the old input.
        # No action, no changed history, no label from the current response.
        first, second = before
        view = Prefix(prefix.samples, first.prior.reshape(issue["extent"]), first.command)
        old = dict(prior=int(first.prior[r["sites"][0]-1]), id=r["caller"], conflict=r["veto"])
        returned = domain_row(view, r["sites"], old, ())
        require(returned["status"] == "veto" and returned["value"] is None and
                set(r["veto"]) <= set(returned["support"]), "original veto lost")
        counts["typed_veto"] += 1
        for sample in before:
            deny("withdrawn_veto", dict(claim), [sample.event])
        less = deepcopy(claim)
        less["rows"][i]["sites"].pop()
        deny("omitted_member", less)
        forced = deepcopy(claim)
        item = forced["rows"][i]
        item.update(status="known", value=r["prior"] if r["value"] is None else (r["value"]+1) % 256)
        item["program"] = digest([RULE, prefix.command, r["sites"], r["prior"], item["value"]])
        deny("forged_agreement", forced)
        if r["status"] != "known":
            continue
        # The empty key admits a real disagreement. The two typed inputs
        # remain mandatory even if the observed key had a substitute.
        require(all(first.windows[-1][s-1] != second.windows[-1][s-1] for s in r["sites"]),
                "inactive historical disagreement")
        counts["old_disagreement_restore"] += 1
        deny("retired_program", dict(claim), [r["program"]])
        deny("retired_caller", dict(claim), [r["caller"]])
        for k in r["support"]:
            deny("withdrawn_source", dict(claim), [prefix.samples[k-1].event])
            # Diagnostic count only. Do not form a new proof across a gap.
            counts["insufficient_after_mask" if len(r["support"]) == 2 else "count_still_sufficient"] += 1
    return counts


def analyze(path, trace_dir=None):
    mode = "sdk" if trace_dir is None else "archive"
    require(file_digest(path/"summary.json") == CAPTURES[mode], "changed enrolled outcome")
    result = collect(path, trace_dir)
    require(result["producer"] == ISSUER and result["mode"] == mode, "wrong issuing build")
    segments = {}
    for label, summary in result["by_segment"].items():
        rows = [r for r in result["steps"] if r["segment"] == label]
        used = [r for r in rows if r["withdrawals"] and r["withdrawals"]["paid"]]
        segments[label] = dict(
            summary=summary, costs=result["costs"][label],
            unique_supports=len({s for r in used for s in r["withdrawals"]["sources"]}),
            unique_programs=len({s for r in used for s in r["withdrawals"]["programs"]}),
            median_ns={key: statistics.median(r["cost"][key] for r in rows)
                       for key in result["costs"][label] if key.endswith("_ns")},
            paid_steps=[r["step"] for r in used], first_use=used[0] if used else None, probes=Counter())
    samples = []
    keyed = {row["step"]: row for row in result["steps"]}
    first = min(keyed)
    previous = None
    with gzip.open(path/"paid.jsonl.gz", "rb") as stream:
        for line in stream:
            item = json.loads(line)
            step, kind, value = item["step"], item["kind"], item["value"]
            if kind == "reply":
                if step < first:
                    previous = np.asarray(value["frame"][-1], dtype=np.uint8)
                    continue
                row = keyed[step]
                windows = [np.asarray(frame, dtype=np.uint8) for frame in value["frame"]]
                if row["boundary"] == "continuous":
                    event = dict(event_id=row["event"], before_ref=row["before"])
                    samples.append(original(event, row["command"], previous.ravel(), [f.ravel() for f in windows]))
                else:
                    samples.clear()
                previous = windows[-1]
            elif kind == "issued" and step >= first:
                row, ticket = keyed[step], value["decision"]
                prefix = Prefix(samples, previous, row["command"])
                counts = probe(prefix, ticket["generated_reads"], ticket["domain"])
                segments[row["segment"]]["probes"].update(counts)
    return dict(summary=CAPTURES[mode], intent=result["intent"], trace=result["trace"], segments=segments)


def evidence(sdk, archive, trace):
    return dict(issuer=ISSUER, enrollment=ENROLLED, ordinary_credit=False, control=False,
                sdk=analyze(sdk), archive=analyze(archive, trace))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sdk", "archive", "trace", "output"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    report = evidence(args.sdk, args.archive, args.trace)
    with args.output.open("x") as out:
        json.dump(report, out, sort_keys=True, indent=2)
        out.write("\n")
