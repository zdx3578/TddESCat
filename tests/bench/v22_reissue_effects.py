"""Check frozen effect seals and all replayed inputs against the paid query batch."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.bench.v22_issued_circuit import WORK, blob, recorded_work, require, verify_scope, wire_digest
from tddesc_compute import design_batch, posterior, worker
from tddesc_compute.service_work import measured_work


def verified_panel(public, payload, expected):
    require(hashlib.sha256(payload).hexdigest() == expected, "Changed menu evidence")
    panel = json.loads(payload)
    source = blob(public, panel["digest"])
    history = panel["history"]
    require(panel["format"] == "frozen-query-replay/v1" and source["event"] == panel["before"]
            and source["response_refs"]["circuit"] == history[0], "Changed predecessor")
    bound = blob(public, history[-1])
    pointer = json.loads((public/"learning/circuit-jobs"/(bound["id"]+".json")).read_bytes())
    require(bound["state"] == "settled" and pointer["ref"] == history[-1]
            and pointer["id"] == bound["id"] == wire_digest(bound["job"]), "Changed circuit completion")
    link = pointer["journal"]
    for i in range(len(history)-1, -1, -1):
        node = blob(public, link)
        require(node["ref"] == history[i] and node["id"] == bound["id"]
                and (not i or node["previous_report"] == history[i-1]), "Broken completion history")
        link = node["prior"]
    report = json.loads(panel["report_json"])
    job = report["job"]
    require(hashlib.sha256(panel["report_json"].encode()).hexdigest() == panel["model_ref"]
            and job["worker_pin"] == worker.backend_pin() == panel["current"]["worker"]
            and job["worker_pin"] != bound["job"]["worker_pin"] == panel["prior"]["worker"]
            and job["config_digest"] == hashlib.sha256((public/"agent.toml").read_bytes()).hexdigest()
            and wire_digest(job) == report["id"]
            and wire_digest(dict(job, worker_pin=panel["prior"]["worker"])) == bound["id"]
            and wire_digest(dict(report, job=bound["job"], id=bound["id"])) == wire_digest(bound),
            "Worker change altered the source model or parameters")
    rows = panel["current"]["rows"]
    require(rows and len(rows) == len(panel["prior"]["rows"])
            and len({wire_digest(r["action"]) for r in rows}) == len(rows), "Changed menu coverage")
    for old, new in zip(panel["prior"]["rows"], rows, strict=True):
        a, b, seal = old["design"], new["design"], new["seal"]
        require(old["seal"] is None and a["action"] == old["action"] == b["action"] == new["action"]
                and a["before_ref"] == b["before_ref"] == panel["before"] and seal["command"] == panel["command"]
                and seal["model_ref"] == panel["model_ref"] and b["scope"] == panel["current"]["scope"]
                and a["scope"] == panel["prior"]["scope"] and not b["outside"]
                and wire_digest({k: v for k, v in seal.items() if k != "digest"}) == seal["digest"],
                "Invalid before-action prediction")
        for key in ("action", "context", "conditions", "random", "targets", "reads", "before_ref"):
            require(wire_digest(a[key]) == wire_digest(b[key]) == wire_digest(seal[key]),
                    "Changed evidence between queries")
        verify_scope(bound, a)
        verify_scope(report, b)
        verify_scope(report, seal)
    return panel, report


def check(public, payload, expected):
    panel, report = verified_panel(public, payload, expected)
    job = report["job"]
    rows = panel["current"]["rows"]
    keys = [(tuple(r["design"]["conditions"]), tuple(r["design"]["random"])) for r in rows]
    distinct = list(dict.fromkeys(keys))
    logical, physical = Counter(), Counter()
    expected_work = recorded_work(public, panel["command"], panel["before"])
    totals = Counter()
    for j, member in enumerate(rows[0]["design"]["members"]):
        ref = report["members"][member["id"]]
        artifact = blob(public, ref["artifact"])["artifact"]
        draws = blob(public, ref["posterior"])
        require(draws["status"] == "qualified" and posterior.digest(artifact) == member["parameters"]
                and member["parameter_checkpoint"] == ref["posterior"], "Changed posterior member")
        base = dict(artifact=artifact, posterior=draws, contract=job["posterior_contract"],
                    target=[i-1 for i in job["targets"]], schema_sha256=job["schema_digest"])
        projections = [p.get("quotient", p.get("positions")) for p in member["forecast"]["projections"]]

        def query(indices, *, views=projections, limit=design_batch.MASS_CELLS, update=None):
            items = [distinct[i] for i in indices]
            inputs = [list(x) + [None]*(len(job["schema"])-len(x)) for x, _ in items]
            request = dict(base, evidence=inputs, random_evidence=[list(y) for _, y in items], projections=views)
            if update is not None:
                receipt = [None]*(len(base["target"])-1) + [0]
                request.update(predict_after_outcome=update, outcome_evidence=[receipt]*len(indices))
            frozen = wire_digest(request)
            counts = {}
            token = measured_work.set(counts)
            try:
                with patch.object(design_batch, "MASS_CELLS", limit):
                    result = posterior.query(request)
            finally:
                measured_work.reset(token)
            require(wire_digest(request) == frozen and result["status"] == "supported"
                    and len(result["rows"]) == len(indices), "Query changed the frozen input")
            physical.update({k: v for k, v in counts.items() if k.startswith("mass_")})
            totals.update(queries=1)
            # Keep the same numeric transport as the attested Julia worker.
            return json.loads(json.dumps(result["rows"], allow_nan=False)), counts

        ids = list(range(len(distinct)))
        issued, work = query(ids)
        logical.update(work)
        for order, limit in ((ids[::-1], 1), (ids + ids[::-1], design_batch.MASS_CELLS)):
            changed, _ = query(order, limit=limit)
            require(wire_digest(changed) == wire_digest([issued[i] for i in order]),
                    "Grouping, order or aliasing changed predictions")
        checks = set()
        for key, row in zip(keys, rows, strict=True):
            i = distinct.index(key)
            forecast = row["design"]["members"][j]["forecast"]
            signed = row["seal"]["members"][j]["forecast"]
            require(wire_digest(issued[i]) == wire_digest(forecast), "Changed original menu prediction")
            extra = [p["partition"] for p in signed["projections"][len(projections):]]
            require(extra, "No new effect partition")
            request_id = i, wire_digest(signed)
            if request_id not in checks:
                checks.add(request_id)
                together, _ = query([i], views=projections+extra)
                separate, _ = query([i], views=extra)
                separate[0]["projections"] = forecast["projections"] + separate[0]["projections"]
                require(wire_digest(together[0]) == wire_digest(signed) == wire_digest(separate[0]),
                        "An effect projection changed the issued posterior")
            totals.update(member_predictions=1, effect_partitions=len(extra))
        for update in (False, True):
            both, _ = query([ids[0], ids[-1]], views=[], update=update)
            alone, _ = query([ids[-1]], views=[], update=update)
            require(wire_digest(both[-1]) == wire_digest(alone[0])
                    and ("receipt_prediction" if update else "event_probability") in alone[0],
                    "Changed outcome evidence or posterior update")
    require(expected_work["calls"] == expected_work["design_reports"] == len(rows[0]["design"]["members"])
            and all(logical[k] == expected_work[k] for k in WORK)
            and panel["current"]["distinct"] == panel["prior"]["distinct"] == logical["distinct_designs"],
            "Replay did not cover the full original paid batch")
    return dict(menu=len(rows), distinct=len(distinct), batch=dict(logical), all_queries=dict(physical), **totals)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("public", type=Path)
    cli.add_argument("panel", type=Path)
    cli.add_argument("sha256")
    args = cli.parse_args()
    print(json.dumps(check(args.public, args.panel.read_bytes(), args.sha256), sort_keys=True))
