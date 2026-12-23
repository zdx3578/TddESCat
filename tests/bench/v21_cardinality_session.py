"""Verify classification, reachability and paid scalar queries on old public receipts."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from scripts.v21_membership import MembershipAudit
from tests.bench.v14_construction_process import components
from tests.bench.v21_join_replay import digest


def guard_pattern(counts, plus, minus):
    common = [j for j in range(16) if all(counts[i][j] == counts[plus[0]][j] for i in plus)]
    if len(common) < 2:
        return False
    exclusions = {tuple(j for j in common if counts[k][j] != counts[plus[0]][j]) for k in minus}
    if () in exclusions:
        return False
    selected = set()
    for row in sorted(exclusions, key=lambda x: (len(x), x)):
        if selected.isdisjoint(row):
            selected.add(row[0])
    for j in sorted(selected, reverse=True):
        if all(not (selected - {j}).isdisjoint(row) for row in exclusions):
            selected.remove(j)
    return len(selected) > 1


def reclassify(frame, after, d, tally):
    if (len(frame), len(frame[0])) != (len(after), len(after[0])):
        return dict(status="shape", d=d), []
    _, parts, steps = components(frame, d == 8)
    parts.sort(key=lambda p: min((y, x) for x, y in p[1]))
    owner = {point: i for i, (_, cells) in enumerate(parts) for point in cells}
    changed = [any(color != after[y][x] for x, y in cells) for color, cells in parts]
    plus = [i for i, flag in enumerate(changed) if flag]
    minus = [i for i, flag in enumerate(changed) if not flag]
    out = dict(d=d, n=len(parts), positive=[i + 1 for i in plus])
    if not plus or len(minus) < 2:
        return dict(out, status="insufficient"), []
    counts = []
    for i, (_, cells) in enumerate(parts):
        adjacent = {owner.get((x + dx, y + dy)) for dx, dy in steps for x, y in cells}
        freq = Counter(parts[k][0] for k in adjacent if k is not None and k != i)
        counts.append([freq[j] for j in range(16)])
    uses = []
    tally["profile_batches"] += 1
    for i, row in enumerate(counts):
        for j, count in enumerate(row):
            n = counts[plus[0]][j]
            if n != 1:
                tally["profile_different_lower"] += 1
            else:
                tally["profile_split" if count > 1 else "profile_same"] += 1
                uses.append((d, i, plus[0], j, count))
    positive = int(any(all(counts[i][j] > 0 for i in plus) for j in range(16)))
    return dict(out, status="read", concepts=positive, profile=digest(counts),
                pattern=guard_pattern(counts, plus, minus)), uses


def verify_session(public, report):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(report["game"] == game, "Changed public source")
    certificate = dict(member_observer_version=1, confirmation_source_version=2, member_pair_version=1,
                       member_review_version=1, member_checkpoint_version=1, member_revision_version=1,
                       cardinality_request_version=1,
                       cardinality_gate_version=report.get("cardinality_gate_version", 0))
    ledger = MembershipAudit(certificate)
    ledger.profile.frames.public = public
    records = iter(report["records"])
    prior = current = group = None
    recovered = []
    total = Counter()
    for file in sorted((public / "events").glob("*.json")):
        event = json.loads(file.read_bytes())
        check_command_binding(public, event, game, previous=current)
        if event["action"]["id"]:
            r = next(records)
            seq = event["sequence"]
            require(r["order"] == seq, "Changed command order")
            settlement, = r["activity"]
            require(settlement["kind"] == "settlement", "Unreported extra paid query")
            review = settlement["review"]
            require((review["cardinality"] == r["decision"]["cardinality"] if seq % 2 == 0 else
                     r["decision"]["cardinality"]["sample"] is None), "Profile moved across action")
            audit = Counter()
            tasks = []
            calls = []
            if prior and current[0]["action"]["id"] in range(1, 7) and (seq % 2 == 0 or event["action"]["id"] in range(1, 7)):
                for d in (4, 8):
                    task, observed = reclassify(prior[1]["frame"][-1], current[1]["frame"][-1], d, audit)
                    calls.extend(observed)
                    tasks.append(task)
            actual = [{k: v for k, v in t.items() if k != "bound"} for t in r["tasks"]]
            require(digest(actual) == digest(tasks), "Changed role partition, comparison or guard result")
            paid = Counter(review["counters"])
            for key in ("profile_split", "profile_same", "profile_different_lower", "profile_batches"):
                require(audit[key] == paid[key], "Missing or repeated count comparison")
            if paid["profile_batches"]:
                require(paid["profile_screen_ns"] > 0, "Missing scalar timing")
            expected = None
            history = ledger.profile.history
            if calls and prior and group:
                old = prior[0]["event_id"]
                meta = ledger.sources.get(old)
                if meta and meta[0] and all(min(meta[1], current[0]["sequence"]) > r0["sample"]["order"]
                        and {meta[0], group}.isdisjoint(root["group"] for root in r0["sample"]["roots"])
                        for r0 in history):
                    expected = next((c for c in calls if c[4] > 1), None)
            if ledger.profile.gates:
                refused = review["cardinality"]["refusals"]
                blocked = [r for r in calls if r[4] > 1 and expected is None]
                require(len(refused) == int(bool(blocked))
                        and len({r[0] for r in blocked}) == paid["profile_rejected_gates"]
                        and len(blocked) == paid["profile_blocked"], "Lost count refusals")
                if refused:
                    issue, = refused
                    d, i, anchor, color, k = blocked[0]
                    source = [prior[0]["event_id"], current[0]["event_id"]]
                    require(issue["operands"] == [source, source] and issue["gate"] == [source]
                            and issue["reader"] == "count_guard_pattern" and issue["indices"] == [i + 1, anchor + 1]
                            and issue["bindings"] is None
                            and (issue["d"], issue["pigment"], issue["k"], issue["n"]) == (d, color, k, 1),
                            "Replaced earliest blocked comparison")
                    recovered.append(dict(order=seq, role=i + 1, anchor=anchor + 1, d=d, color=color, k=k))
            sample = review["cardinality"]["sample"]
            require((expected is None) == (sample is None), "Missed or invented count use")
            if expected is not None:
                d, i, anchor, color, k = expected
                pair = sample["pair"]
                require(pair["reader"] == "count_guard_pattern" and len(pair["source"]["rows"]["proofs"]) == k
                        and sample["gate"] == [[prior[0]["event_id"], current[0]["event_id"]]]
                        and all((pair[field]["operand"]["d"], pair[field]["operand"]["who"],
                                 pair[field]["operand"]["pigment"]) == (d, f"role-{role+1}", color)
                                for role, field in ((i, "source"), (anchor, "anchor"))),
                        "The first eligible comparison was replaced")
            ledger.verify(event, r["decision"], group, current[0], activity=r["activity"])
            total.update(settlement["counters"])
            check = json.loads((public / "checks" / (event["command_ref"] + ".json")).read_bytes())
            require(event["event_id"] == check["event_ref"], "Foreign confirmation")
            group = (check.get("repeat_confirmation") or {}).get("group")
        else:
            group = None
        prior, current = current, (event, public_response(public, event))
    require(next(records, None) is None and dict(total) == report["totals"], "Changed paid totals")
    return dict(game=game, counts=total, events=ledger.profile.events, refusals=ledger.profile.refusals,
                rebuilt_refusals=recovered, commands=len(ledger.records))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    report = json.loads(args.report.read_bytes())
    require(report["version"] == 1, "Wrong payment version")
    for p, item in zip(args.sources, report["results"], strict=True):
        print(json.dumps(verify_session(p, item)))


if __name__ == "__main__":
    main()
