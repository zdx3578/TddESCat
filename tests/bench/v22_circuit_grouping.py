"""Compare public prepayment predictions under changes of query grouping.

Only the dispatched condition is an observed command. Other rows perturb
the action column to test evaluation order, with every other input fixed.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from unittest.mock import patch

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file
from tests.bench.v22_issued_circuit import require, verify_scope, wire_digest


def sealed(public, command):
    require(re.fullmatch(r"c[0-9]{9}", command), "Invalid command")
    paths = ordered_event_paths(public)
    matches = [p for p in paths if p.stem.endswith("-" + command)]
    require(len(matches) == 1, "Missing or ambiguous dispatch")
    event = json.loads(read_public_file(public, matches[0].relative_to(public))[0])
    ordinal = paths.index(matches[0])
    require(ordinal > 0, "Missing predecessor")
    before = paths[ordinal-1]
    prior = json.loads(read_public_file(public, before.relative_to(public))[0])
    require(before.stem == prior["event_id"] == event["before_ref"]
            and prior["completion"] == "confirmed" and event["sequence"] == prior["sequence"] + 1
            and event["dispatch"]["before_response"] == prior["response_blob"], "Changed source response")
    raw = read_public_file(public, Path("decisions")/(command + ".json"))[0]
    decision = json.loads(raw)
    d = decision["circuit_prediction"]
    require(event["completion"] == "confirmed" and event["command_ref"] == d["command"] == command and
            event["event_id"] == matches[0].stem and event["action"] == d["action"] == decision["action"] and
            sha256(raw).hexdigest() == event["dispatch"]["decision_sha256"] and
            d["before_ref"] == decision["before_ref"] == event["before_ref"], "Unbound paid prediction")
    require(d["format"] == "circuit-prediction/v3" and d["provenance"] == "live_decision" and
            wire_digest({k: v for k, v in d.items() if k != "digest"}) == d["digest"], "Changed prediction seal")
    response = json.loads(public_blob(public, event["dispatch"]["before_response"]))
    bound = json.loads(public_blob(public, d["model_ref"]))
    job = bound["job"]
    verify_scope(bound, d)
    axis = job["schema"][0]
    columns = job["posterior_contract"]["before"]
    receipt = job["posterior_contract"]["receipt"]
    prefix = d["conditions"]
    random = d["random"]
    require(columns == list(range(len(prefix))) and columns + receipt == list(range(len(job["schema"])))
            and [job["schema"][i-1] for i in job["targets"]] == d["targets"] and not d["outside"]
            and random == sorted(set(random))
            and all(type(j) is int and j in columns and prefix[j] is not None for j in random)
            and all(v is None or type(v) is int and 0 <= v < len(job["schema"][j]["domain"])
                    for j, v in enumerate(prefix)), "Changed conditioning columns")
    require(job["schema_digest"] == d["schema_digest"] and job["posterior_contract"] == d["posterior_contract"] and
            axis["kind"] == "action" and axis["phase"] == "before" and
            type(prefix[0]) is int and type(event["action"]["id"]) is int and
            axis["domain"][prefix[0]] == event["action"]["id"], "Unbound action axis")
    menu = response["available_actions"]
    evidence = perturb_actions(axis["domain"], menu, prefix, len(receipt))
    return d, bound, evidence, menu.index(d["action"]["id"]), event["dispatch"]["decision_sha256"]


def perturb_actions(domain, menu, prefix, missing):
    require(all(type(v) is int for v in domain) and len(set(domain)) == len(domain)
            and all(type(a) is int and a in domain for a in menu)
            and len(set(menu)) == len(menu) > 1 and domain[prefix[0]] in menu, "Invalid action menu")
    return [[domain.index(a), *prefix[1:], *([None]*missing)] for a in menu]


def compare(left, right):
    require(left.keys() == right.keys(), "Changed posterior response schema")
    return sorted(k for k in left if wire_digest(left[k]) != wire_digest(right[k]))


def collect(request, selected, original):
    from tddesc_compute import design_batch, posterior
    from tddesc_compute.service_work import measured_work

    rows = request["evidence"]
    order = list(range(len(rows)))
    totals = Counter()
    results = {}

    def run(name, ids, project=True, limit=None):
        q = dict(request, evidence=[rows[i] for i in ids],
                 random_evidence=[request["random_evidence"][i] for i in ids])
        if not project:
            q["projections"] = []
        actual = {}
        token = measured_work.set(actual)
        try:
            with patch.object(design_batch, "MASS_CELLS", limit or design_batch.MASS_CELLS):
                raw = posterior.query(q)
        finally:
            measured_work.reset(token)
        result = json.loads(json.dumps(raw, allow_nan=False))
        require(result["status"] == "supported" and len(ids) == len(result["rows"])
                and all(r["status"] == "supported" for r in result["rows"]), "Unanswered query group")
        totals.update(actual)
        results[name] = dict(ids=ids, wire=wire_digest(result["rows"]), work=actual)
        return result["rows"]

    reference = run("batch", order)
    require(reference[selected]["status"] == "supported", "Lost paid prediction")
    issued = compare(reference[selected], original)
    changes = []
    largest = 0.

    def check(name, ids, project=True, limit=None):
        nonlocal largest
        for index, row in zip(ids, run(name, ids, project, limit), strict=True):
            baseline = reference[index]
            if not project:
                baseline = {k: v for k, v in baseline.items() if k != "projections"}
            fields = compare(baseline, row)
            if fields:
                changes.append(dict(trial=name, position=index, fields=fields))
                if "probabilities" in fields:
                    delta = max(abs(x-y) for x, y in zip(baseline["probabilities"], row["probabilities"], strict=True))
                    largest = max(largest, delta)

    for i in order:
        check("single-" + str(i), [i])
        check("unprojected-" + str(i), [i], False)
    check("repeated", [selected]*3)
    check("reversed", order[::-1])
    check("split", order, limit=1)
    check("without", order, False)
    for width in range(2, len(order)):
        check("prefix-" + str(width), order[:width])
    require(math.isfinite(largest), "Nonfinite probability drift")
    return dict(issued=issued, changed=changes, max_probability_delta=largest,
                verified_rows=sum(len(r["ids"]) for r in results.values()) - len(order),
                variants=results, work=totals)


def assess(public, command):
    from tddesc_compute import posterior

    d, bound, evidence, selected, digest = sealed(public, command)
    job = bound["job"]
    reports, unqualified = {}, []
    for member in d["members"]:
        identity = member["id"]
        model = bound["members"][identity]
        require(model["posterior"] == member["parameter_checkpoint"] and
                model["parameters"] == member["parameters"] and
                model["parameter_status"] == member["parameter_status"], "Changed parameter source")
        chains = json.loads(public_blob(public, model["posterior"]))
        trained = json.loads(public_blob(public, model["artifact"]))
        artifact = trained["artifact"]
        require(chains["status"] == member["parameter_status"] and artifact["dimensions"] == job["dimensions"]
                and posterior.digest(artifact) == model["parameters"] == trained["parameter_sha256"]
                == chains["artifact_sha256"], "Changed fitted parameters")
        if chains["status"] != "qualified":
            require(member["posterior_ref"] is None and member["forecast"]["status"] == "unknown",
                    "Unqualified member issued a forecast")
            unqualified.append(identity)
            continue
        require(member["posterior_ref"] == model["posterior"] and member["forecast"]["status"] == "supported",
                "Unsupported qualified reference")
        projections = [r["quotient"] if "quotient" in r else r["positions"]
                       for r in member["forecast"]["projections"]]
        q = dict(artifact=artifact, posterior=chains, evidence=evidence,
                 target=[s-1 for s in job["targets"]], random_evidence=[d["random"] for _ in evidence],
                 contract=job["posterior_contract"], schema_sha256=job["schema_digest"], projections=projections)
        reports[identity] = collect(q, selected, member["forecast"])
    require(reports, "No qualified forecasts")
    return dict(command=command, decision=digest, model=d["model_ref"], scope=d["scope"],
                selected_index=selected, conditions=len(evidence), members=reports, unsupported=unqualified,
                stable=all(not v["changed"] and not v["issued"] for v in reports.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("command")
    args = parser.parse_args()
    report = assess(args.public, args.command)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    require(report["stable"], "Posterior depends on execution grouping or differs from the paid forecast")


if __name__ == "__main__":
    main()
