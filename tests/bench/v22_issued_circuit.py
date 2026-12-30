"""Replay an uncached public circuit menu with every command's own predicates."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python/compute/src"))
from tddesc_compute.worker import digest as wire_digest

WORK = ("designs", "distinct_designs", "draws", "requested_draws", "requested_outcomes",
        "batch_groups", "design_bindings", "evaluated_masses", "circuit_calls", "draw_updates")
MASS_WORK = ("mass_calls", "mass_blocks", "mass_values", "mass_padding")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def blob(public, ref):
    require(isinstance(ref, str) and re.fullmatch("[a-f0-9]{64}", ref), "Invalid source reference")
    payload = (public / "blobs" / ref).read_bytes()
    require(hashlib.sha256(payload).hexdigest() == ref, "Changed source blob")
    return json.loads(payload)


def verify_menu(panel, decision, job):
    q = decision["circuit_prediction"]
    require(wire_digest({k: v for k, v in panel.items() if k != "digest"}) == panel["digest"],
            "Changed reconstructed menu")
    require(q["format"] == "circuit-prediction/v3" and q["provenance"] == "live_decision"
            and wire_digest({k: v for k, v in q.items() if k != "digest"}) == q["digest"] == panel["seal"],
            "Invalid prediction seal")
    require(panel["schema_digest"] == job["schema_digest"] == q["schema_digest"]
            and job["posterior_contract"] == q["posterior_contract"]
            and panel["command"] == q["command"] and panel["before_ref"] == q["before_ref"] == decision["before_ref"]
            and panel["model_ref"] == q["model_ref"], "Wrong model or command")
    rows = panel["rows"]
    selected = panel["selected"]
    require(type(selected) is int and 1 <= selected <= len(rows)
            and [row["action"] for row in rows] == [item["action"] for item in decision["candidates"]]
            and len({wire_digest(row["action"]) for row in rows}) == len(rows), "Changed action order")
    anchor = rows[selected - 1]
    require(anchor["action"] == q["action"] == decision["action"] and anchor["conditions"] == q["conditions"]
            and anchor["random"] == q["random"] and not q["outside"] and anchor["reads"] == wire_digest(q["reads"])
            and all(wire_digest(anchor[key]) == wire_digest(q[key])
                    for key in ("role", "history_definition", "history_value")), "Changed paid evidence")
    before = job["posterior_contract"]["before"]
    receipt = job["posterior_contract"]["receipt"]
    require(before == list(range(len(before))) and before + receipt == list(range(len(job["schema"])))
            and [job["schema"][i-1] for i in job["targets"]] == q["targets"], "Changed schema order")
    rows_seen = set()
    for row in rows:
        values = row["conditions"]
        columns = row["random"]
        require(len(values) == len(before) and all(type(j) is int and j in before and values[j] is not None
                                                  for j in columns)
                and columns == sorted(set(columns)), "Invalid conditioning columns")
        for i, value in enumerate(values):
            var = job["schema"][i]
            domain = var["domain"]
            require(value is None or type(value) is int and 0 <= value < len(domain), "Invalid column value")
            if var["kind"] in ("action", "x", "y"):
                key = "id" if var["kind"] == "action" else var["kind"]
                require((None if value is None else domain[value]) == row["action"].get(key),
                        "Action disagrees with its conditions")
        rows_seen.add((tuple(values), tuple(columns)))
    require(len(rows_seen) == len(rows), "Menu contains duplicate circuit requests")
    return [r["conditions"] + [None]*len(receipt) for r in rows], [r["random"] for r in rows]


def verify_scope(bound, q):
    members = q["members"]
    job = bound["job"]
    require([s["identity"] for s in job["structures"]
             if bound["members"].get(s["identity"], {}).get("status") != "conflict"] == [m["id"] for m in members],
            "Changed member order")
    identity = [[m["id"], m["parameters"], m["posterior_ref"]] for m in members]
    scope = wire_digest(dict(job=bound["id"], members=identity))
    stratum = wire_digest(dict(scope=scope, context=q["context"], role=q["role"],
                               conditions=[q["conditions"], q["random"]], targets=job["targets"]))
    weights = [[m["id"], m["log_weight"], m["weight_status"]] for m in members]
    revision = wire_digest(dict(generation=scope, weights=weights, prior_events=q["weight_events"]))
    require(scope == q["scope"] and stratum == q["stratum"] and revision == q["weight_version"],
            "Changed model generation, stratum or weight history")


def recorded_work(public, command, before):
    found = []
    previous = None
    with (public / "learning/execution.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if previous and previous["command"] == command and previous["stage"] == "arbitration":
                require(row["command"] == command and previous["before"] == row["before"] == before
                        and previous["generation"] == row["generation"]
                        and row["sequence"] == previous["sequence"] + 1, "Changed arbitration boundary")
                found.extend(c for c in row["calls"] if c["operation"] == "query_circuit")
            previous = row
    require(len(found) == 1 and found[0]["status"] == "completed", "No unique completed circuit exchange")
    return found[0]["counts"]


def verify_work(expected, actual, queries):
    if "mass_reports" in expected or any(k in actual or k in expected for k in MASS_WORK):
        require(type(expected.get("mass_reports")) is int and expected["mass_reports"] == queries
                and all(type(expected.get(k)) is int and type(actual.get(k)) is int and actual[k] == expected[k]
                        for k in MASS_WORK), "Recomputed physical circuit work differs from the issued batch")
    require(expected["calls"] == expected["design_reports"] == queries
            and all(type(expected.get(k)) is int and type(actual.get(k)) is int and actual[k] == expected[k]
                    for k in WORK), "Recomputed work differs from the issued circuit batch")


def replay(public, panel_path):
    from tddesc_compute import posterior
    from tddesc_compute.service_work import measured_work
    import torch

    panel = json.loads(panel_path.read_bytes())
    command = panel["command"]
    require(re.fullmatch(r"c[0-9]{9}", command), "Invalid command identity")
    source = (public / "decisions" / (command + ".json")).read_bytes()
    require(hashlib.sha256(source).hexdigest() == panel["decision"], "Changed decision")
    raw = json.loads(source)
    q = raw["circuit_prediction"]
    manifest = blob(public, panel["source_manifest"])
    require(manifest["changes"]["phase"] == "settled" and manifest["event"] == q["before_ref"],
            "Wrong settled predecessor")
    bound = blob(public, q["model_ref"])
    job = bound["job"]
    evidence, random = verify_menu(panel, raw, job)
    expected = recorded_work(public, command, q["before_ref"])
    verify_scope(bound, q)
    members = q["members"]
    returned, work, reports = {}, Counter(), []
    for member in members:
        identity = member["id"]
        model = bound["members"][identity]
        require(model["posterior"] == member["parameter_checkpoint"]
                and model["parameters"] == member["parameters"]
                and model["parameter_status"] == member["parameter_status"], "Changed fitted member")
        chains = blob(public, model["posterior"])
        fitted = blob(public, model["artifact"])
        artifact = fitted["artifact"]
        require(chains["status"] == member["parameter_status"] and artifact["dimensions"] == job["dimensions"]
                and posterior.digest(artifact) == model["parameters"] == fitted["parameter_sha256"]
                == chains["artifact_sha256"], "Changed fitted parameters")
        if chains["status"] != "qualified":
            require(member["posterior_ref"] is None and member["forecast"]["status"] == "unknown",
                    "Unqualified member issued a prediction")
            continue
        require(member["posterior_ref"] == model["posterior"], "Changed posterior reference")
        projections = [r["quotient"] if "quotient" in r else r["positions"]
                       for r in member["forecast"]["projections"]]
        request = dict(artifact=artifact, evidence=evidence, random_evidence=random,
                       target=[i-1 for i in job["targets"]], posterior=chains, projections=projections,
                       contract=job["posterior_contract"], schema_sha256=job["schema_digest"])
        counts = {}
        token = measured_work.set(counts)
        try:
            start = perf_counter()
            result = posterior.query(request)
            elapsed = perf_counter()-start
        finally:
            measured_work.reset(token)
        require(torch.get_num_threads() == chains["threads"], "Posterior thread policy was ignored")
        # The worker sends JSON over the bridge. Recreate those concrete
        # numbers, lists and maps before applying the Julia wire digest.
        result = json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False))
        require(result["status"] == "supported" and len(result["rows"]) == len(evidence)
                and wire_digest(result["rows"][panel["selected"]-1]) == wire_digest(member["forecast"]),
                "Paid prediction or menu coverage changed")
        returned[identity] = result
        work.update(counts)
        reports.append(dict(member=identity, request=wire_digest(request), seconds=elapsed, work=counts,
                            output=wire_digest(result)))
    verify_work(expected, work, len(returned))
    # Bind the full signed context, including unresolved members and weights.
    body = dict(menu=panel["digest"], seal=q["digest"], before=q["before_ref"], command=command,
                selected=panel["selected"], results=returned)
    return posterior.stable_bytes(body), dict(reports=reports, work=work, seal=q["digest"],
                                              output=wire_digest(body), rows=len(evidence))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for arg in ("public", "panel", "output"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--reference", type=Path)
    args = cli.parse_args()
    data, report = replay(args.public, args.panel)
    if args.reference:
        require(args.reference.read_bytes() == data, "Complete circuit replies changed")
    with args.output.open("xb") as stream:
        stream.write(data)
    print(json.dumps(report, sort_keys=True))
