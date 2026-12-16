"""Seal a V19 bounded capture after independent replay, window and query audits."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from scripts.v19_query_cost import profile
from tests.bench.v14_computation_process import action_key


def reconcile_direct_reads(actions, evidence):
    statuses = {"current_ungrouped": "ungrouped", "same_group": "overlap", "separate_actions": "disjoint_recorded_reads",
                **dict.fromkeys(("unregistered_read", "ungrouped_action", "empty_reads",
                                 "reset_only", "reset_and_separate_actions"), "unresolved")}
    totals = Counter(evidence["direct_read_reasons"])
    aggregate = Counter()
    for reason, n in totals.items():
        if reason not in statuses or type(n) is not int or n <= 0:
            raise ValueError("Unknown direct evidence reason")
        aggregate[statuses[reason]] += n
    if dict(aggregate) != evidence["query_read_overlap"]:
        raise ValueError("Direct evidence reason altered the original overlap qualification")
    for field, counts in (("reasons_by_event", {a["event"]: a["queries"] for a in actions}),
                          ("reasons_by_family", sum((Counter(a["families"]) for a in actions), Counter()))):
        observed = Counter()
        for key, group in evidence[field].items():
            if (any(type(n) is not int or n <= 0 for n in group.values())
                    or counts.get(key) != sum(group.values())):
                raise ValueError("Changed direct evidence count for a reader")
            observed.update(group)
        if observed != totals:
            raise ValueError("Missing direct evidence readers")


def reconcile(report, costs, manifest):
    """Require one final snapshot and one intervention order across all three reads."""
    origin = report["origin"]
    proof = report["provenance"]
    diagnosis = report["terminal_diagnosis"]
    n = report["recorded_categories"]
    actions = costs["actions"]
    if (report["scope"] != "verified_bounded_launch" or origin["status"] != report["scope"]
            or origin["launch_identity"] != "verified" or origin["replay_verified"] is not True
            or origin["attempt_completed_or_won"] is not True or proof["launch_identity"] != "verified"
            or proof["implementation_commit"] != origin["commit"]
            or proof["solver_source_sha256"] != origin["source_sha256"]
            or proof["config_sha256"] != origin["config_sha256"]
            or report["game"] != origin["official"]["game_id"]
            or not manifest or manifest != report["through"]["manifest"] or costs["manifest"] != manifest
            or not n or n != len(actions) or n != diagnosis["final_verdicts"]
            or n != costs["confirmed_at_snapshot"] or n != costs["profiled_actions"]):
        raise ValueError("Incomplete or mismatched terminal snapshot")
    events = [a["event"] for a in actions]
    groups = {a["confirmation_group"] for a in actions if a["confirmation_group"] is not None}
    if (len(set(events)) != n or events[-1] != report["through"]["event"]
            or costs["queries"] != sum(a["queries"] for a in actions)
            or costs["distinct_confirmation_groups"] != len(groups)
            or costs["ungrouped_actions"] != sum(a["confirmation_group"] is None for a in actions)
            or sum(costs["group_evidence"]["query_read_overlap"].values()) != costs["queries"]):
        raise ValueError("Duplicate or mismatched terminal intervention")
    if costs.get("version", 0) >= 4:
        reconcile_direct_reads(actions, costs["group_evidence"])
    observations = report["read_only_categories"]["observations"]
    for row, a in zip(observations, actions, strict=True):
        if (row["source"] != a["before"] or row["target"] != a["event"]
                or row["command"] != action_key(a["action"]) or a["queries"] != sum(a["statuses"].values())):
            raise ValueError("Recorded category and query receipt differ")
    offset = 0
    for w, settled in zip(report["windows"], diagnosis["settled_windows"], strict=True):
        end = w["end"]
        block = actions[offset:end]
        statuses = Counter()
        for a in block:
            statuses.update(a["statuses"])
        counts = dict(per_action=[a["queries"] for a in block], total=sum(statuses.values()), status=dict(statuses))
        if (w["start"] != offset+1 or not offset < end <= n or w["adjudicated"] != len(block)
                or w["publication"] != "committed" or settled["phase"] != "settled"
                or settled["events"] != events[offset:end] or w["discovery"]["effect_queries"] != counts):
            raise ValueError("Window and terminal costs differ")
        offset = end
    if offset != n:
        raise ValueError("Missing final window")


def fingerprint(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(bytes=path.stat().st_size, sha256=digest)


def inventory(public, target):
    files = 0
    size = 0
    with target.open("x", encoding="utf-8") as out:
        for path in sorted(public.rglob("*")):
            if path.is_symlink():
                raise ValueError("Unexpected symlink in public capture")
            if path.is_dir():
                continue
            if not path.is_file():
                raise ValueError("Nonregular public evidence")
            row = fingerprint(path)
            files += 1
            size += row["bytes"]
            out.write(json.dumps(dict(path=path.relative_to(public).as_posix(), **row), ensure_ascii=False) + "\n")
    return dict(files=files, public_bytes=size, **fingerprint(target))


def archive(root, output):
    from scripts.v14_public_validation import checked_capture, diagnostic_report_path, publish_v19_report
    from tddesc_tools.run import write_json

    root, output = root.resolve(), output.resolve()
    if output.is_relative_to(root):
        raise ValueError("The index must be outside the immutable capture")
    output.mkdir(parents=True, exist_ok=False)
    capture = checked_capture(root)
    public = capture["public"]
    verified, costs = output / "verified.json", output / "cost.json"
    publish_v19_report(capture, verified)
    report = json.loads(verified.read_bytes())
    rows = profile(public)
    write_json(costs, rows)
    ledger = output / "public-files.jsonl"
    public_files = inventory(public, ledger)
    if public_files["public_bytes"] != report["cost"]["stored_public_bytes"]:
        raise ValueError("Public storage changed during verification")
    marker = json.loads((public / "learning/cognitive-current.json").read_bytes())
    reconcile(report, rows, marker["manifest"])
    diagnostic = diagnostic_report_path(root)
    index = dict(version=1, game=report["game"], public=public.relative_to(root).as_posix(),
                 origin=report["origin"], through=report["through"], actions=report["recorded_categories"],
                 queries=rows["queries"], confirmation_groups=rows["distinct_confirmation_groups"],
                 ungrouped_actions=rows["ungrouped_actions"],
                 launch={f.name: fingerprint(f) for f in (root / "identity.json", diagnostic)},
                 evidence={verified.name: fingerprint(verified), costs.name: fingerprint(costs),
                           ledger.name: public_files})
    # Only a fully reconciled run gets a final index. Partial outputs remain available for diagnosis.
    write_json(output / "index.json", index)
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = archive(args.capture, args.output)
    print(result["game"], result["actions"], result["queries"], result["through"]["manifest"])
