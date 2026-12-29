"""Reopen the four kinds of paid use, keeping failures and partial windows.

An event is counted once in a timeline. A program, its member invocations,
and the number of times its input was read have different denominators.
No solver imports this post-run review.
"""
import argparse
from collections import Counter, defaultdict
from itertools import islice
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts import v22_blind_reads as blind, v22_paid_chain as chain
from scripts.v22_capabilities import require, stage, evidence_file
from scripts.v22_construction_review import reference
from scripts.v22_finite_capabilities import finite_window
from scripts.v22_generated_methods import checked_counts, method_totals
from scripts.v22_generated_routes import summary as route_summary, by_action
from scripts.v22_timing import measure
from scripts.v22_paid_revisions import Revisions, summarize
from scripts.v22_ordered_payments import OrderedPayments


def counts(rows):
    # Counter addition discards negative comparisons and zero-valued costs.
    result = Counter()
    for row in rows:
        result.update(row)
    return result


def strictly_prior(used, known, step):
    return all(f in known and known[f] < step for f in used)


def check_clocks(rows, trace, *, preview):
    """Do not treat unmeasured work, RESET or a later command as a zero."""
    commands = {r["command"] for r in rows}
    require(len(commands) == len(rows) and set(trace["per_command"]) == commands,
            "repeated or misdirected clock")
    spent, roundtrips, outside = defaultdict(Counter), Counter(), 0
    seen = set()
    for line in trace["ledger"]:
        key = line["generation"], line["sequence"]
        cmd, phase, ns = line["command"], line["stage"], line["elapsed_ns"]
        require(key not in seen and type(ns) is int and ns >= 0, "duplicate or negative measured interval")
        seen.add(key)
        if cmd not in commands:
            outside += ns
            continue
        spent[cmd][phase] += ns
        roundtrips[cmd] += int(phase == "public_roundtrip")
    unknown = sorted(c for c in commands if roundtrips[c] != 1 or "persist_check" not in spent[c])
    require(unknown == sorted(trace["missing_or_repeated"]) and (preview or not unknown),
            "incomplete action accounting")
    actual = counts(spent.values())
    actual["outside_completed_commands"] += outside
    require(actual == Counter(trace["total_ns"]) and all(
            cost == Counter(trace["per_command"].get(cmd, {})) for cmd, cost in spent.items()),
            "altered stage or charge")
    return dict(measured_ns=actual.total()-outside, outside_ns=outside, incomplete=unknown,
                open_intervals=trace["unmeasured_tail"], dispatches=sum(roundtrips.values()))


def original_timing(public, trace, *, preview):
    # Each generation contributes one unclosed boundary in addition to its
    # measured intervals. A live prefix can acquire more records later.
    end = len(trace["ledger"]) + len(trace["unmeasured_tail"])
    with (public/"learning/execution.jsonl").open("rb") as raw:
        lines, gaps = measure(map(json.loads, islice(raw, end) if preview else raw))
    require(lines == trace["ledger"] and [list(row) for row in gaps] == trace["unmeasured_tail"],
            "different measured execution prefix")


def verify_windows(rows, summary, trace):
    require(len(rows) == summary["actions"] and len(summary["windows"]) == (len(rows)+4)//5,
            "lost payment or audit window")
    windows = []
    for i, window in enumerate(summary["windows"]):
        start = 5*i
        part = rows[start:start+5]
        end = start + len(part)
        require((window["first"], window["last"], window["checked"], window["tail"]) ==
                (start+1, end, len(part), len(part) < 5), "overlap or lost tail")
        clock = counts(trace["per_command"].get(r["command"], {}) for r in part)
        require(Counter(window["phases_ns"]) == clock and
                window["progress"] == [part[0]["progress"][0], part[-1]["progress"][1]],
                "shifted timing or progress")
        check_totals(part, window)
        windows.append(dict(first=start+1, last=end, tail=len(part)<5, measured_ns=clock.total(),
                            progress=window["progress"], changes=[r["step"] for r in part
                            if (r.get("generated_route") or {}).get("changed")],
                            failures=sum(len(r["failures"]) for r in part)))
    check_totals(rows, summary)
    return windows


def check_totals(rows, saved):
    fields = dict(capability=finite_window(rows),
                  generated_reads=counts((r.get("generated_reads") or {}).get("counts", {}) for r in rows),
                  generated_methods=counts(r.get("generated_methods") or {} for r in rows),
                  generated_route=route_summary(rows))
    for name, value in fields.items():
        require(Counter(saved[name]) == Counter(value), "different measured "+name)
    checked_counts(fields["generated_methods"])
    observed = {str(k): Counter(v) for k, v in by_action(rows).items()}
    require(observed == {str(k): Counter(v) for k, v in saved["generated_by_action"].items()},
            "lost offered command or credited the selected one")


def member_outcomes(program, issued, payments, frames):
    """A changed object can split into several values. Check every bucket."""
    phase, key = program["phase"], program["id"]
    height, width = issued["extent"]
    require(type(phase) is int and phase >= 0 and width > 0 and height > 0 and (phase or frames),
            "invalid frame phase or extent")
    if phase == 0:
        demands = [([[(n-1) % width, (n-1)//width] for n in r["sites"]], r["value"])
                   for r in issued["rows"] if r["status"] == "known" and key in (r["causes"] or [r["id"]])]
    else:
        demands = [(r["members"], r["value"]) for r in issued["phases"]
                   if r["id"] == key and r["phase"] == phase]
    members = [member for group, _ in demands for member in group]
    require(members and members == program["members"] and len(set(map(tuple, members))) == len(members) and
            all(type(x) is type(y) is int and 0 <= x < width and 0 <= y < height for x, y in members),
            "wrong or partial ordered members")
    actual = [use for use in payments if use["id"] == key and use["phase"] == phase]
    expected = []
    for group, value in demands:
        buckets = defaultdict(list)
        for pos, (x, y) in enumerate(group):
            result = frames[phase-1][y][x] if phase <= len(frames) else None
            # Intermediate readings pay separately for each ordered member.
            buckets[(pos if phase else 0, result)].append([x, y])
        for (_, result), points in sorted(buckets.items()):
            status = "unknown" if result is None else "supported" if result == value else "refuted"
            expected.append(dict(id=key, phase=phase, members=points, expected=value, actual=result, status=status))
    require(actual == expected, "changed, repeated or lost member payment")
    return expected


def member_review(row, decision, check, data):
    examples = (row.get("generated_reads") or {}).get("examples", ())
    if not examples:
        return Counter()
    issued, paid = decision["generated_reads"], check["generated_reads"]
    require(issued["seal"] == row["generated_reads"]["seal"] == paid["source"] and
            paid["event"] == row["event"], "changed issuance or observation")
    results = Counter()
    verified = {}
    for item in examples:
        program = item["program"]
        key = program["id"], program["phase"]
        require(program in issued["repairs"], "unissued correction")
        if key not in verified:
            buckets = member_outcomes(program, issued, paid["uses"], data["frame"])
            verified[key] = buckets
            results.update(programs=1, groups=len(buckets), members=len(program["members"]),
                           split=int(len({b["actual"] for b in buckets}) > 1))
            verdicts = {r["status"] for r in buckets}
            results["whole_" + (next(iter(verdicts)) if len(verdicts) == 1 else "mixed")] += 1
            for b in buckets:
                results["member_" + b["status"]] += len(b["members"])
        require(item["use"] in verified[key], "detached representative")
        results["representatives"] += 1
    return results


def program_uses(rows, known):
    """Distinguish use of a new input, first payment and reuse after an error."""
    paid, examples, revisions = Counter(), {}, {}
    for row in rows:
        read = row.get("generated_reads")
        if not read:
            paid["unavailable"] += 1
            continue
        step = row["step"]
        for new in read.get("changes", ()):
            require(len(set(new["conflict"])) == 2 and strictly_prior(new["conflict"], known, step),
                    "self-certified new distinction")
            revisions.setdefault(new["id"], step)
        for example in read.get("examples", ()):
            item, use = example["program"], example["use"]
            events = item["conflict"]
            issue = known.get(example["issued"])
            require(issue is not None and issue <= step and strictly_prior(events, known, issue) and
                    len(set(events)) == 2 and len(example["old"]) == 2 and
                    example["old"][0] == example["old"][1] and -1 not in example["old"][0] and
                    item["values"][0] != item["values"][1] and item["answers"][0] != item["answers"][1],
                    "unpaid failure or future read")
            require(item["id"] == use["id"] and use["members"] and
                    set(map(tuple, use["members"])) <= set(map(tuple, item["members"])) and
                    item["phase"] == use["phase"], "transplanted program use")
            result = use["status"]
            expected = ("unknown" if use["actual"] is None else
                        "supported" if use["expected"] == use["actual"] else "refuted")
            require(result == expected, "wrong result for the generated distinction")
            paid[result] += 1
            key = ("later_" if step > issue else "immediate_")+result
            examples.setdefault(key, dict(id=item["id"], failed_at=[known[f] for f in events], issue=issue,
                                          step=step, event=row["event"], port=item["added"],
                                          phase=item["phase"], program_members=len(item["members"]),
                                          group_members=len(use["members"])))
    return dict(distinct_repairs=len(revisions), witness_counts=paid, examples=examples,
                unit="retained_representative_not_all_invocations")


def consumers(rows, known):
    publications, uses, examples = {}, set(), {}
    totals = Counter()
    for row in rows:
        item = row.get("capability")
        if not item:
            totals["unavailable"] += 1
            continue
        step = row["step"]
        require(strictly_prior(item["sources"], known, step), "finite caller read a future occurrence")
        if item["status"] == "settled":
            key = item["definition"]
            require(key in publications and publications[key] < step and
                    len(item["uses"]) == 2 and {c["reader"] for c in item["uses"]} == {"relative", "joint"},
                    "unpublished or incompletely paid capability")
            for caller in item["uses"]:
                require(caller["definition"] == key and caller["id"] not in uses and caller["status"] == "supported",
                        "duplicate, wrong or unpaid scoped consumer")
                uses.add(caller["id"])
            relative, joint = item["needed"]
            require(0 <= relative <= joint and item["missing"] == [0, 0] and
                    item["errors"][1]-item["errors"][0] == item["outcomes"][0]-item["outcomes"][1],
                    "reading scope or paid comparison changed")
            totals.update(payments=1, read_difference=joint-relative, joint_errors=item["outcomes"][2])
            role = "distinct_scopes" if relative < joint else "same_scope"
            examples.setdefault(role, dict(step=step, issue=publications[key], event=row["event"],
                                           readers=[u["id"] for u in item["uses"]], reads=item["needed"]))
        revision = item["revision"]
        if revision:
            publications.setdefault(revision["definition"], step)
    return dict(counts=totals, definitions=len(publications), calls=len(uses), examples=examples)


def changes(rows, known):
    decisions, handoffs = [], Counter()
    for row in rows:
        route = row.get("generated_route")
        if not route:
            continue
        step = row["step"]
        require(route["selected"] == row["action"] and route["event"] == row["event"]
                and route["before"] == row["before"], "displaced route")
        handoff = route["handoff"]
        if handoff:
            handoffs[handoff] += 1
        events = route["opened"]
        if handoff == "executed":
            require(events in known and known[events] < step and route["kind"] == "continue"
                    and route["served"], "execution without earlier preparation")
        if not route["changed"]:
            continue
        require(route["without"] and route["without"] != route["selected"] and
                not route.get("companion"), "no ablation or passive route took credit")
        decisions.append(dict(step=step, event=row["event"], segment=row["segment"], before=row["before"],
                              prefix=row["prefix"], selected=row["action"], ablated=route["without"],
                              issue=row["decision"], served=route["served"], offered=route["offered"],
                              kind=route["kind"], checked=route["checks"], matched=route["matched"],
                              unknown=route["unread"], withdrawn=route["withdrawn"], outside=route["outside"],
                              handoff=handoff, preparation=known.get(events), hold_violations=route["damage"],
                              progress=row["progress"], independent_counterfactual=None))
    return dict(decisions=decisions, handoffs=handoffs)


def timeline(root, *, preview, public):
    def read(name):
        return json.loads(evidence_file(root, name+".json")[1])

    summary, trace, rows = (read(n) for n in ("summary", "timing", "steps"))
    require(preview or not summary["partial"], "open capture")
    known = {r["event"]: r["step"] for r in rows}
    require(rows and len(known) == len(rows), "empty timeline or repeated receipt")
    for step, row in enumerate(rows, 1):
        # The first pre-action frame follows RESET and is a legitimate source.
        require(step == row["step"] and known.setdefault(row["before"], step-1) < step,
                "out-of-order use or future precondition")
    windows = verify_windows(rows, summary, trace)
    original_timing(public, trace, preview=preview)
    clocks = check_clocks(rows, trace, preview=preview)
    require(sum(w["measured_ns"] for w in windows) == clocks["measured_ns"], "unbalanced measured cost")
    methods = checked_counts(summary["generated_methods"])
    credited = [r for r in rows if r.get("generated_route") and r["generated_route"]["served"]]
    return dict(game=summary["game"], partial=summary["partial"], actions=len(rows),
                resets=summary["resets"], peak=summary["peak"], commitments=summary["commitments"],
                receipts=summary.get("receipt_evidence"), clocks=clocks, timing=chain.file_digest(root/"timing.json"),
                windows=windows, m1=dict(**consumers(rows, known), totals=summary["capability"]),
                m2=dict(**program_uses(rows, known), totals=summary["generated_reads"]),
                m3=dict(**changes(rows, known), totals=summary["generated_route"], by_action=summary["generated_by_action"],
                        served_progress=counts({"increased": int(r["progress"][1] > r["progress"][0]),
                                                "decreased": int(r["progress"][1] < r["progress"][0]),
                                                "unchanged": int(r["progress"][1] == r["progress"][0])}
                                               for r in credited)),
                m4=methods)


def attach_ordered(game, detail):
    cases = iter(detail["cases"])
    current = next(cases, None)
    for window in game["windows"]:
        total = Counter()
        while current is not None and current["step"] <= window["last"]:
            require(current["step"] >= window["first"], "reordered phase measurement")
            total.update(current["counts"])
            current = next(cases, None)
        window["ordered"] = dict(total)
    require(current is None and counts(w["ordered"] for w in game["windows"]) == Counter(detail["counts"]),
            "lost phase measurement or tail")
    game["m2"]["ordered"] = detail


def population(games):
    require(bool(games), "empty four-stage review")
    result = counts(dict(commands=g["actions"], resets=g["resets"], windows=len(g["windows"]),
                         elapsed_ns=g["clocks"]["measured_ns"], tails=sum(w["tail"] for w in g["windows"]))
                    for g in games.values())
    result["games"] = len(games)
    amounts = {k: counts(g[k]["totals"] for g in games.values()) for k in ("m1", "m2", "m3")}
    methods = method_totals({name: [game["m4"]] for name, game in games.items()})
    ordered = counts(g["m2"]["ordered"]["counts"] for g in games.values())
    return dict(observed=result, **amounts, m4=methods, ordered=ordered)


def review(checks, captures, papers, *, build=None, preview=False, challenge=False):
    checks = checks.resolve(strict=True)
    captures = captures.resolve(strict=True)
    status, expected = None, None
    if preview:
        require(build is None, "a preview cannot certify a build")
    else:
        root = checks.parent
        require(checks == root/"checks" and captures == root/"captures", "split public trees")
        status, manifest = stage(root)
        require(status["build"] == build and status["stage"] in ("public50", "public300") and status["scope"],
                "wrong or missing build")
        details = json.loads(evidence_file(root, "manifest.json", status["manifest"])[1])
        expected = details["games"]
        require(len(set(expected)) == len(expected) == 25, "missing public cases")
    # Capture the complete paid population before opening the blind inventory.
    ledger, inputs = blind.trajectories(checks, preview=preview)
    if not preview:
        require(set(expected) == {item["game"] for item in inputs} and
                all(item["receipt_evidence"] for item in inputs) and
                sum(f["actions"] for f in inputs) == manifest["summary"]["selected"],
                "unsealed or incomplete receipt population")
    measurements = defaultdict(Counter)
    ordered = defaultdict(OrderedPayments)

    snapshots = {}
    active = None

    def retire():
        nonlocal active
        if active is not None:
            snapshots[active.game] = active.report()
            active = None

    def collect(game, row, event, decision, check, previous, data):
        nonlocal active
        if active is None or active.game != game:
            retire()
            require(game not in snapshots, "non-contiguous method population")
            active = Revisions(game, decision["generated_methods"]["version"])
        active.consume(row, event, decision, check, previous, data)
        measurements[game].update(member_review(row, decision, check, data))
        if ledger.evidence.ordered.get(game) or "region" in (decision.get("generated_reads") or {}):
            ordered[game].observe(row, decision, check, previous, data)

    paid = chain.review(checks, captures=captures, preview=preview, on_verified=collect, challenge=challenge)
    retire()
    games = {}
    for entry in inputs:
        directory = (checks/entry["path"]).parent
        name = entry["game"]
        public = chain.selected_capture(captures, directory, name, preview=preview)
        game = timeline(directory, preview=preview, public=public)
        require(game["game"] == name, "different game")
        link = paid["games"][name]
        require((game["commitments"], game["receipts"], game["actions"]) ==
                (entry["commitments"], entry["receipt_evidence"], link["actions"]) and
                (game["receipts"] is None or link["files"] == game["receipts"]) and
                link["reread"]["checked"] == link["counts"]["checked"] and not link["missing"],
                "lost raw settlement or transplanted timeline")
        if not preview:
            require(directory == checks/name/"receipts" and
                    json.loads(evidence_file(checks, name+"/status.json")[1])["receipts"] ==
                    json.loads((directory/"summary.json").read_bytes()), "unbound per-game result")
        require(entry["steps"] == chain.file_digest(directory/"steps.json") and
                entry["summary"] == chain.file_digest(directory/"summary.json"), "changing timeline")
        if name in snapshots:
            method_counts = Counter(snapshots[name]["counts"])
            require(method_counts["events"] == link["reread"]["checked"] and all(
                    game["m4"][k] == method_counts[k] for k in ("used", "supported", "refuted")),
                    "lost reader or substituted method result")
        observed = measurements[name]
        require(observed["representatives"] == sum(n for k, n in game["m2"]["witness_counts"].items()
                                                  if k != "unavailable"), "unverified member payment")
        game["m2"]["representative_coverage"] = observed
        detail = ordered.pop(name, OrderedPayments()).report()
        ledger.evidence.paid_windows(name, detail)
        attach_ordered(game, detail)
        games[name] = game
    require(not ordered, "unassigned ordered response")
    require(games.keys() == paid["games"].keys(), "unmatched program evidence")
    revised = summarize(snapshots, ledger)
    dimensions, layers = reference(papers, 11), reference(papers, 13)
    table = blind.parse_table(dimensions.read_text(encoding="utf-8"))
    levels, schemes = blind.parse_layers(layers.read_text(encoding="utf-8"))
    coverage = blind.report(ledger, table, levels, schemes)
    return dict(stage=status, preview=preview, games=games, evidence=inputs, counts=population(games),
                linked=paid, revised=revised, blind=coverage, reference={p.name: chain.file_digest(p) for p in (dimensions, layers)},
                independent_control_gain=None, independent_method_gain=None,
                cost_scope="observed solver intervals on issued ordinary commands, excludes independent review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checks", type=Path)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--papers", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--build")
    parser.add_argument("--challenge", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    data = review(args.checks, args.captures, args.papers, build=args.build, preview=args.preview,
                  challenge=args.challenge)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    print(json.dumps(data["counts"]["observed"]))
    print(json.dumps(data["linked"]["counts"]))
