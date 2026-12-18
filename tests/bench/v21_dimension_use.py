"""Measure distinct receipt readings, verdicts and source work on audited ordinary sessions."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_public_prefix import read_public_check
from scripts.v20_target_audit import require
from scripts.v21_command_windows import SUITE, audit_session, batch, effect_counts


def port_groups(event, checks):
    # Identical channel names across receipts, windows or phases do not
    # identify a shared observation. Equal observations need not have equal
    # applicability, predictions, verdicts or permission to act.
    groups = defaultdict(Counter)
    families = Counter()
    known = set()
    raw = defaultdict(set)
    for p in checks:
        require(p["event"] == event, "Foreign effect receipt")
        key = p["channel"], p["window"], p["phase"]
        groups[key][p["status"]] += 1
        families[key[0].partition("-")[0]] += 1
        if p["observable"]:
            known.add(key)
        raw[key].add(json.dumps(p["actual"], sort_keys=True, separators=(",", ":"), allow_nan=False))
    return dict(families=families, channels=len(groups), observed_channels=len(known),
                unequal_values=sum(len(values) > 1 for values in raw.values()),
                same_value_distinct_verdicts=sum(len(raw[k]) == 1 and k in known and len(v) > 1
                                                 for k, v in groups.items()),
                largest_group=max((sum(c.values()) for c in groups.values()), default=0))


def source_work(check):
    """Only count the source-independence work verified by the native capture auditor."""
    proof = check.get("source_independence")
    if proof is None:
        return None
    require(proof["event"] == check["event_ref"] and proof["requests"] == len(check["effect_query_checks"]),
            "Source work disconnected from the declaration list")
    return dict(declarations=proof["requests"], eligibility=sum(proof["eligibility"]),
                constructions=proof["construction_count"], executions=proof["executions"],
                setup_ns=proof["setup_ns"], service_ns=proof["service_ns"], execution_ns=proof["execution_ns"])


def measure(session):
    public = Path(session["source"])
    totals, families, verdicts, work = Counter(), Counter(), Counter(), Counter()
    groups, steps = set(), []
    for row in session["trace"]:
        name = row["command"] + ".json"
        decision = (public / "decisions" / name).read_bytes()
        raw = (public / "checks" / name).read_bytes()
        require(sha256(decision).hexdigest() == row["dispatch"] and sha256(raw).hexdigest() == row["check_sha256"],
                "Original files changed after audit")
        check = read_public_check(public, name, raw=raw)
        event = row["event"]
        effects = effect_counts(check, event)
        require(check["event_ref"] == event and effects == row["effects"] and effects["counts"] is not None,
                "Cannot reconcile a complete list of effect ports")
        counts = port_groups(event, check["effect_query_checks"])
        families.update(counts.pop("families"))
        verdicts.update(effects["statuses"])
        if counts["channels"] and row["group"]:
            groups.add(row["group"])
        source = source_work(check)
        if source is not None:
            work.update(source)
        peak = counts.pop("largest_group")
        counts.update(effects["counts"], decision_bytes=len(decision), check_bytes=len(raw))
        totals.update(counts)
        steps.append(dict(step=row["step"], event=event, largest_group=peak, source=source, **counts))
    measured = sum(s["source"] is not None for s in steps)
    return dict(game=session["game"], chain=session["chain"], totals=totals, families=families,
                verdicts=verdicts, confirmation_groups_with_ports=len(groups), source_measured_steps=measured,
                source_totals=dict(work) if measured else None, steps=steps)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--games", nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    suite = tomllib.loads(SUITE.read_text())["game_ids"]
    games = args.games or suite
    require(set(games) <= set(suite) and len(games) == len(set(games)), "Invalid or repeated public game")
    require(not args.output.resolve().is_relative_to(args.root.resolve()), "Output inside original recording")
    ledger = batch([audit_session(args.root / g, lineage=True) for g in games], games)
    report = {k: ledger[k] for k in ("commit", "build", "ordinary", "budget", "scope")}
    report["sessions"] = [measure(s) for s in ledger["sessions"]]
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
