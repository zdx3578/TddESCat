"""Read-only transfer between two independently verified, frozen diagnostic captures.

Reconstruct the trials from the frozen projection protocol. The target
binding is a type parameter. Its answers never choose a source, field or split.
This audit cannot authorize a command, certify a live program or modify a capture.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_effect_alternatives import ConfirmationGroups, record_confirmation_group
from scripts.v14_public_prefix import read_public_decision
from scripts.v14_public_validation import public_response
from scripts.v19_binding_methods import BindingReplay, TYPES
from scripts.v19_recursive_review import recursive_report, recursive_service_step
from tests.bench.v14_computation_process import canonical
from tests.bench.v14_program_process import CoverageHistory


def require(ok, problem):
    if not ok:
        raise ValueError(problem)


def read_study(capture, report, commit, *, frozen_prefix=None):
    """Check against a completed verify-diagnostic result. Regenerate each split."""
    origin = report["origin"]
    require(origin["status"] == report["scope"] == "verified_bounded_launch" and
            origin["commit"] == report["provenance"]["implementation_commit"] == commit and
            origin["replay_verified"] is True and origin["attempt_completed_or_won"] is True,
            "Expected a verified completed attempt of the registered build")
    game = report["game"]
    public = capture / game / "public"
    version = json.loads((public / "learning/session.json").read_bytes())["binding_method_version"]
    require(version in (1, 2), "Unknown typed binding protocol")
    replay, history, groups = BindingReplay(version), CoverageHistory(), ConfirmationGroups()
    observations, tasks, steps, ledger = {}, {}, [], []
    previous = None
    for path in sorted((public / "events").glob("*.json")):
        raw = path.read_bytes()
        event = json.loads(raw)
        ref, command = event["event_id"], event["command_ref"]
        require(ref not in observations and event["before_ref"] == previous and
                event["completion"] == "confirmed" and event["version_refs"]["game"] == game,
                "Broken or duplicate public intervention")
        previous = ref
        response = public_response(public, event)
        observations[ref] = event, response
        ledger.append(dict(event=ref, descriptor_sha256=sha256(raw).hexdigest(), command=command,
                           request_sha256=event["request_sha256"], response_sha256=event["response_blob"],
                           frames=event["frame_count"]))
        if not event["action"]["id"]:
            history.previous = None
            continue
        filename = command + ".json"
        decision_bytes = (public / "decisions" / filename).read_bytes()
        require(sha256(decision_bytes).hexdigest() == event["dispatch"]["decision_sha256"],
                "Frozen decision differs from its command")
        decision = read_public_decision(public, filename)
        check = json.loads((public / "checks" / filename).read_bytes())
        prior = observations[event["before_ref"]][1]
        record_confirmation_group(groups, event, decision, check, observations.__getitem__)
        replay.verify(history, groups, decision["context_coverage"]["history"]["scope"], decision, prior, event, response)
        tasks[ref] = replay.pending
        history.consume(event, decision, check, prior, response)
        service = recursive_service_step(decision, check, event, replay.audit[-1])
        steps.append(dict(event=ref, action=event["action"], recursive_service=service))
    audited = recursive_report(steps)
    if frozen_prefix is not None:
        n = frozen_prefix["actions"]
        require(type(n) is int and 0 < n <= len(steps) and recursive_report(steps[:n]) == frozen_prefix,
                "The registered prefix cannot be reconstructed from the final receipt chain")
    require(audited and previous == report["through"]["event"] and
            canonical(ledger) == origin["receipt_chain_sha256"] and
            len(steps) == report["recorded_categories"] and
            all(audited[k] == report["recursive_service"][k] for k in
                ("trials", "comparisons", "methods", "withdrawals", "coverage_reads")),
            "The study omitted a receipt or changed a frozen binding result")
    return dict(game=game, chain=canonical(ledger), tasks=tasks, audit=audited)


def check_replication(plan, design, prefix, reports):
    """Check the first registration as well as the later, event-bound freeze."""
    blueprint = json.loads(design)
    require(blueprint.get("version") == 2 and plan["replication_plan_sha256"] == sha256(design).hexdigest()
            and all(plan.get(k) == v for k, v in blueprint.items() if k != "version")
            and plan["source_commit"] == plan["target_commit"]
            and datetime.fromisoformat(plan["registered"]) <= datetime.fromisoformat(plan["frozen_at"]),
            "The replication changed its design or paired builds")
    require(prefix.get("actions") == 11 and len(plan["source_events"]) == 2,
            "Unexpected induction cutoff or number of induction sources")
    registered, frozen = (datetime.fromisoformat(plan[k]) for k in ("registered", "frozen_at"))
    require(all(t.tzinfo is not None for t in (registered, frozen)), "Ambiguous replication clock")
    signatures = []
    launches = {}
    for side in ("source", "target"):
        report = reports[side]
        require(report["game"] == plan[side + "_game"] and
                report["ordinary_action_budget"] == report["recorded_categories"] == plan[side + "_budget"],
                "The replication used another game or an incomplete budget")
        origin = report["origin"]
        signatures.append([origin[k] for k in ("source_sha256", "agent_template", "diagnostic_overrides")])
        start = report["cost"]["cold_supervisor_start"]
        # Use the original verified filesystem clock, never the analysis time.
        reset = start["first_dispatch"]["markers"]["reset"]["mtime_ns"]
        delay = start["supervisor_lock_to_confirmed_reset_seconds"]
        require(type(reset) is int and delay >= 0 and origin["attempt"] == "initial",
                "No initial supervisor clock for this replication")
        launches[side] = datetime.fromtimestamp(reset / 1e9 - delay, timezone.utc)
    require(signatures[0] == signatures[1], "Different deployed solver, template or overrides")
    require(registered < launches["source"] < frozen < launches["target"],
            "Registration and event freeze must precede their respective launches")
    return {k: t.isoformat() for k, t in launches.items()}


def abstract_constructor(source, column, sources):
    """Extract the same typed restriction on two separate induction repairs."""
    trials = [t for t in source["audit"]["comparisons"] if t["column"] == column and t["phase"] == "induction"]
    require(len(sources) == 2 and [t["source"] for t in trials[:2]] == sources,
            "The two preselected induction witnesses are missing")
    ancestors = set()
    for t in trials[:2]:
        task = source["tasks"][t["source"]]
        refs = set(task["refs"]) | set(t["groups"])
        require(t["groups"] and task["usable"] and t["new_solution"] and not t["lost"] and
                ancestors.isdisjoint(refs), "A source is shared, unusable or failed to repair the projection")
        ancestors.update(refs)
        fact = task["fact"]
        differences = [{k for k in TYPES if p[k] != fact[k]} for p in task["probes"] if p["id"] == fact["id"]]
        require({column} in differences, "The claimed column has no private deletion witness")
    epochs = [e for e in source["audit"]["methods"] if e["column"] == column and e["sources"][:2] == sources]
    require(len(epochs) == 1, "No unique source constructor")
    e = epochs[0]
    require(e["program"] == [dict(op="join_equal", input=TYPES[column], left=column, right=column,
                                  restore="witness")], "Not a recoverable, repeated typed variable")
    certified = (e["status"] == "certified" and len(e["sources"]) == 4 and
                 not any(w["definition"] == e["definition"] for w in source["audit"]["withdrawals"]))
    return dict(op=e["program"][0]["op"], restore=e["program"][0]["restore"],
                left="$field", right="$field", definition=e["definition"], certified=certified,
                dependencies=e["reads"], groups=e["groups"])


def specialize(template, column, invalid=()):
    if not template["certified"] or not set(invalid).isdisjoint(template["dependencies"]):
        return None
    require(column in TYPES and template["left"] == template["right"] == "$field" and
            template["op"] == "join_equal" and template["restore"] == "witness", "Ill-typed instantiation")
    return dict(op=template["op"], input=TYPES[column], left=column, right=column, restore=template["restore"])


def score(task, program, original):
    """Freeze five predictions, then compare with full binding equality."""
    require(task["usable"] and program is not None, "Cannot score an unauthorized projection")
    fact = task["fact"]
    contrast = task["probes"][1 + list(TYPES).index(program["left"])]
    rows = (fact, contrast)

    def execute(rule):
        return [fact["id"] == row["id"] and fact[rule["left"]] == row[rule["right"]] for row in rows]

    cold = [fact["id"] == p["id"] for p in rows]
    order = [fact["id"] == p["id"] for p in reversed(rows)][::-1]
    expressions = {k: fact["id"] == k for k in {p["id"] for p in rows}}
    predictions = dict(cold=cold, order=order, reuse=[expressions[p["id"]] for p in rows],
                       unadapted_source=execute(original), transferred=execute(program))
    expected = [fact == p for p in rows]
    success = {k: v == expected for k, v in predictions.items()}
    return dict(predictions=predictions, expected=expected, success=success,
                work=dict(cold=2, order=2, reuse=len(expressions), unadapted_source=2+sum(cold),
                          transferred=2+sum(cold)),
                new=success["transferred"] and sum(success.values()) == 1,
                lost=any(a == b != c for a, b, c in zip(cold, expected, predictions["transferred"])))


def transfer(source, target, plan):
    a, b = plan["source_column"], plan["target_column"]
    require(source["game"] != target["game"] and source["chain"] != target["chain"] and
            set(source["tasks"]).isdisjoint(target["tasks"]) and a != b and a in TYPES and b in TYPES,
            "The registered evaluation requires distinct games, scopes, columns and receipts")
    template = abstract_constructor(source, a, plan["source_events"])
    original, program = specialize(template, a), specialize(template, b)
    result = dict(scope="offline_only", source=source["chain"], target=target["chain"],
                  template=template, program=program, evaluations=[], live_transfer=False)
    if not program:
        return dict(result, status="uncertified_source")
    dead = template["dependencies"][0]
    require(specialize(template, b, [dead]) is None, "Withdrawing a necessary source retained output")
    result["derived_withdrawal"] = dict(removed=dead, output=None)
    ancestors = set(template["dependencies"]) | set(template["groups"])
    for t in target["audit"]["comparisons"]:
        if t["column"] != b or t["phase"] != "holdout":
            continue
        task = target["tasks"][t["source"]]
        refs = set(task["refs"]) | set(t["groups"])
        require(t["groups"] and refs.isdisjoint(ancestors), "Holdout leaked a source or previous test")
        ancestors.update(refs)
        result["evaluations"].append(dict(step=t["step"], source=t["source"], groups=t["groups"],
                                          **score(task, program, original)))
    rows = result["evaluations"]
    return dict(result, status="scored" if rows else "no_target_holdout", new=sum(t["new"] for t in rows),
                lost=sum(t["lost"] for t in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "registration", "source_prefix", "source_report", "target_report", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--replication-plan", type=Path)
    args = parser.parse_args()
    raw = args.registration.read_bytes()
    plan = json.loads(raw)
    require(plan["version"] == 1 and plan["scope"] == "independent_offline_projection_transfer" and
            plan["baselines"] == ["cold", "order", "reuse", "unadapted_source"], "Unsupported transfer design")
    prefix = args.source_prefix.read_bytes()
    require(sha256(prefix).hexdigest() == plan["source_prefix_sha256"] and
            [r["source"] for r in json.loads(prefix)["comparisons"]
             if r["phase"] == "induction" and r["column"] == plan["source_column"]] == plan["source_events"],
            "The registered source prefix changed")
    reports = dict(source=json.loads(args.source_report.read_bytes()), target=json.loads(args.target_report.read_bytes()))
    require(("replication_plan_sha256" in plan) == (args.replication_plan is not None),
            "A replication requires both registered commitments")
    launches = (check_replication(plan, args.replication_plan.read_bytes(), json.loads(prefix), reports)
                if args.replication_plan else None)
    studies = [read_study(args.root / plan[name], reports[name], plan[name+"_commit"],
                          frozen_prefix=json.loads(prefix) if name == "source" else None)
               for name in ("source", "target")]
    output = dict(transfer(*studies, plan), registration_sha256=sha256(raw).hexdigest())
    if launches:
        output.update(supervisor_launches_utc=launches, replication_plan_sha256=plan["replication_plan_sha256"],
                      prefix_sha256=plan["source_prefix_sha256"])
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
