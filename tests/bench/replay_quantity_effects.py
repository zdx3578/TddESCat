"""Replay the six typed-quantity fixtures. These are synthetic regressions, never real game credits."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v14_public_validation import (
    checked_query_contracts, checked_receipt_successor, joint_composition_path, output_observation_proofs,
    typed_joint_certificate_reader,
)
from tests.bench.replay_typed_construction import write_receipts
from tests.bench.v14_numeric_process import verified_typed_source

FIXTURES = {
    "TYPED_QUANTITIES": ("count", "display"),
    "TYPED_JOINT": (),
    "BOUND_JOINT": (),
    "MIXED_JOINT": ("motion", "pigment"),
    "MANY_JOINT": ("three", "four"),
    "RECEIPT_SUCCESSOR": (),
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def refused(stats, check, *args):
    try:
        check(*args)
    except ValueError:
        stats["corruptions_rejected"] += 1
    else:
        raise ValueError("Changed quantity evidence survived reconstruction")


def index_packets(packets):
    receipts = {}
    for r in packets:
        event, response = r["event"], r["response"]
        ref = event["event_id"]
        require(ref.isidentifier() or ref.replace("-", "_").isidentifier(), "Unexpected test receipt name")
        require(event["completion"] == "confirmed" and event["action"] == response["action_input"]
                and ref not in receipts, "Duplicate or unconfirmed quantity observation")
        receipts[ref] = event, response
    return receipts


def training_prefix(receipts):
    ordered = sorted(receipts.values(), key=lambda p: p[0]["sequence"])
    root, _ = ordered[0]
    require(root["before_ref"] is None and root["action"]["id"] == 0 and root["sequence"] in (0, 1),
            "Training history lost its original reset")
    # Four example pairs, with or without a preceding calibration action.
    first = 1 - root["sequence"]
    for n in range(first + 8):
        prev, before = ordered[n]
        event, result = ordered[n+1]
        require(event["sequence"] == n + 1 + root["sequence"] and event["before_ref"] == prev["event_id"]
                and before["game_id"] == result["game_id"] and before["guid"] == result["guid"]
                and event["action"]["id"] in before["available_actions"], "Unlinked previous public action")


def check_successor(packet, records, stats):
    dispatch, witness = packet["dispatch"], packet["proof"]["receipt_successor"]
    visits = sorted((k for k, (e, _) in records.items() if e["before_ref"]),
                    key=lambda k: records[k][0]["sequence"])

    def check(value):
        checked_receipt_successor(value, dispatch["action"], dispatch, records.__getitem__,
                                  {witness["context"]: visits}, live=True)

    check(witness)
    stats["successors"] += 1
    for change in (dict(next_actions=[]), dict(after="another"), dict(cutoff=dispatch["sequence"]+1)):
        refused(stats, check, dict(witness, **change))


def check_sources(public, packet, records, stats):
    write_receipts(public, packet["packets"])
    certificates = packet.get("certificates", {})
    if "certificate" in packet:
        selected = packet["composition"]["certificate"]
        published = {r["joint_evidence"]["certificate"] for r in packet["publication"]["evidence"]
                     if "joint_evidence" in r}
        require(set(certificates) == published, "Missing or unbound joint publication")
        require(certificates.get(selected) == packet["certificate"], "Selected publication changed")
    for ref, proof in certificates.items():
        path = public / joint_composition_path(ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(proof))
    for attempt in packet.get("refinement", {}).get("attempts", []):
        cmd = records[attempt["check"]["event_ref"]][0]["command_ref"]
        require(cmd.replace("-", "_").isidentifier(), "Unexpected test command name")
        for stage in ("decision", "check", "prediction"):
            path = public / (stage+"s") / (cmd+".json")
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(attempt[stage]))
    evidence = [packet["entry"]] if "entry" in packet else packet["publication"]["evidence"]
    reader = output_observation_proofs(public, evidence=evidence)
    joint = typed_joint_certificate_reader(public, records.__getitem__, output_proofs=reader)
    for ref in certificates:
        joint(ref)
        stats["joint_certificates"] += 1
    for row in evidence:
        if "typed_evidence" in row:
            verified_typed_source(public, row["typed_evidence"], row["events"], row["stable_id"],
                                  output_proofs=reader, joint_certificate=joint)
            stats["typed_sources"] += 1
    return reader, joint


def check_series(traces, records, reader, joint, stats, *, control=None, frozen=None):
    history = {}
    previous = -1
    for trace in traces:
        event, response = records[trace["event"]]
        _, prior = records[event["before_ref"]]
        require(previous < event["sequence"] and trace.get("before", event["before_ref"]) == event["before_ref"],
                "Unordered or detached quantity query")
        previous = event["sequence"]
        earlier = {k for k, (e, _) in records.items() if e["sequence"] < previous}
        if control is None:
            require(not trace["decision"]["adopted_proofs"] and not trace["check"].get("typed_control_gains"),
                    "A prediction fixture attempted to grant control")
        else:
            require(trace["proofs"] == trace["decision"]["adopted_proofs"]
                    and trace["gains"] == trace["check"]["typed_control_gains"], "Control proof substitution")

        def replay(t, ledger, learn=True):
            return checked_query_contracts(
                t["decision"], t["check"], t["prediction"], event, prior, response, earlier,
                require_image=True, revalidate_output_head=True, typed_output_feedback=ledger,
                learn_typed_outputs=learn, require_typed_output_reads=True, read_training=reader,
                read_joint_certificate=joint, joint_output_gains=[], control_groups=control,
                joint_control_receipt=control is not None, typed_control_gains=[],
                typed_control_validations={} if control is not None else None,
            )

        if frozen and frozen["event"] == trace["event"]:
            replay(frozen, deepcopy(history), False)
            require(not frozen["check"].get("joint_output_gains"), "A frozen prediction learned a successor")
            stats["frozen_comparisons"] += 1
        if trace["check"].get("joint_output_gains") or trace["check"].get("typed_control_gains"):
            modified = deepcopy(trace)
            modified["check"].pop("joint_output_gains", None)
            modified["check"].pop("typed_control_gains", None)
            refused(stats, replay, modified, deepcopy(history))
        facts, adopted = replay(trace, history)
        stats["readings"] += len(facts)
        stats["traces"] += 1
        stats["control_adoptions"] += len(adopted)
        stats["joint_changes"] += len(trace["check"].get("joint_output_gains", []))


def replay_packet(packet):
    records = index_packets(packet["packets"])
    stats = Counter()
    if "proof" in packet:
        check_successor(packet, records, stats)
        return stats
    training_prefix(records)
    ordered = sorted(records, key=lambda k: records[k][0]["sequence"])
    refused(stats, training_prefix, {k: v for k, v in records.items() if k != ordered[2]})
    with TemporaryDirectory() as tmp:
        reader, joint = check_sources(Path(tmp), packet, records, stats)
        traces = [*packet["traces"], *packet.get("alternatives", ())]
        if "refinement" in packet:
            traces.append(packet["refinement"]["trace"])
        check_series(traces, records, reader, joint, stats, frozen=packet.get("frozen_joint"))
        if "joint_control" in packet:
            arm = packet["joint_control"]
            extra = index_packets(arm["packets"])
            require(records.keys().isdisjoint(extra), "Overwritten control validation")
            check_series(arm["traces"], records | extra, reader, joint, stats, control=arm["groups"])
    require(stats["traces"] and stats["typed_sources"] and stats["readings"], "Missing typed quantity evidence")
    return stats


def replay(directory):
    reports = {}
    for name, parts in FIXTURES.items():
        data = json.loads((directory / (name+".json")).read_bytes())
        if parts:
            require(set(data) == set(parts), "A typed family disappeared")
            for key in parts:
                reports[name+"/"+key] = replay_packet(data[key])
        else:
            reports[name] = replay_packet(data)
    total = sum(reports.values(), Counter())
    require(all(total[k] for k in ("joint_certificates", "joint_changes", "control_adoptions",
                                   "frozen_comparisons", "successors")), "Missing joint use")
    return dict(scope="synthetic_quantity_regression", fixtures=reports, total=total)


def quantity_semantics(packet):
    """Compare the same frozen choices. Independently audited proof ids may differ."""
    def project(trace):
        rows = trace["decision"]["effect_declarations"]
        forecasts = [{k: q.get(k) for k in ("action", "before_ref", "channel", "operand", "binding",
                                             "port", "phase", "value", "holds")} |
                     dict(joint_row=(q.get("joint_prediction") or {}).get("row")) for q in rows]
        actual = [{k: q.get(k) for k in ("channel", "phase", "observable", "actual", "raw_value",
                                          "agreement", "status", "joint_status", "joint_row")}
                  for q in trace["check"]["effect_query_checks"]]
        return dict(event=trace["event"], action=trace["check"]["action"], forecasts=forecasts,
                    actual=actual, adoptions=len(trace["decision"]["adopted_proofs"]))

    control = packet.get("joint_control", {})
    result = dict(receipts=index_packets(packet["packets"]), controls=index_packets(control.get("packets", [])))
    if "proof" in packet:
        goal = packet["goal_use"]
        result["successors"] = [(packet["dispatch"], goal["decision"]["action"], goal["actual"])]
        return result
    for key in ("traces", "alternatives"):
        result[key] = [project(trace) for trace in packet.get(key, [])]
    result["validation"] = [project(trace) for trace in control.get("traces", [])]
    if "refinement" in packet:
        result["repair"] = [project(packet["refinement"]["trace"])]
    if "frozen_joint" in packet:
        result["frozen"] = [project(packet["frozen_joint"])]
    return result


def compare_quantities(directory, reference):
    # Revalidate the original and the new artifacts before dropping any
    # bookkeeping fields. Never compare just the totals across cases.
    left, right = replay(reference), replay(directory)
    checks = Counter()
    for name, parts in FIXTURES.items():
        old, new = (json.loads((root/(name+".json")).read_bytes()) for root in (reference, directory))
        for part in parts or (None,):
            def values(data):
                return quantity_semantics(data[part] if part is not None else data)

            a, b = values(old), values(new)
            require(a.keys() == b.keys(), f"Changed test arms in {name}/{part}")
            for key in a:
                require(json.dumps(a[key], sort_keys=True) == json.dumps(b[key], sort_keys=True),
                        f"Changed quantity semantics in {name}/{part}/{key}")
                checks[key] += len(a[key])
    return dict(reference=left, current=right, matched=checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--against", type=Path, help="Revalidate both releases and compare by event and port")
    args = parser.parse_args()
    report = compare_quantities(args.directory, args.against) if args.against else replay(args.directory)
    print(json.dumps(report, sort_keys=True))
