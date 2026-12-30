"""Read a fully reconstructed local trial. Preserve every price and every failure."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest


def contract(arm, mode, caller):
    grant = arm["grant"]
    action = grant["commands"][mode]
    if action is None:
        return None
    paid, = [payment for payment in arm["outcomes"] if payment["command"] == action]
    known = paid["members"]
    evidence = grant["check"]
    failures = evidence["throughout"]+evidence["endpoint"]
    safe = failures == 0
    require(not grant["eligible"] or safe, "incorrect permission after guard damage")
    whole = known["newly_complete"] if known else None
    earned = paid["earned"]
    if known:
        require(earned == (grant["eligible"] and caller == action and whole), "changed handoff status")
    else:
        require(earned is None, "result on a boundary")
    values = {k: known.get(k) if known else None for k in ("new", "lost", "outside", "visits", "transient")}
    return dict(first=grant["arm"], second=action, safe=safe, whole=whole, attained=(safe and whole) if known else None,
                earned=earned, progress=paid["progress"], price=paid["cost"], protected=evidence["protected"],
                damage=failures, **values)


def comparison(table, before, after):
    table["requests"] += 1
    if before is None or after is None:
        table["unavailable"] += 1
        return
    if before["attained"] is None or after["attained"] is None:
        table["unknown"] += 1
        return
    require(before["price"] == after["price"] == 2, "different physical horizon")
    table["known"] += 1
    if before["first"] == after["first"] and before["second"] == after["second"]:
        require(before == after, "same commands paid differently")
        table["retained"] += 1
        return
    table["changed"] += 1
    table["gained"] += int(after["attained"] and not before["attained"])
    table["lost"] += int(before["attained"] and not after["attained"])
    prefer_more = ("attained", "progress", "new")
    prefer_less = ("damage", "lost", "outside", "transient", "visits")
    for k in (*prefer_more, *prefer_less, "earned", "whole"):
        table[k+"_delta"] += after[k]-before[k]
    # Do not turn a caller's use or the number of elapsed frames into a vote.
    differences = [after[k]-before[k] for k in prefer_more] + [before[k]-after[k] for k in prefer_less]
    table["dominates"] += int(min(differences) >= 0 and max(differences) > 0)
    table["dominated"] += int(max(differences) <= 0 and min(differences) < 0)
    table["tradeoff"] += int(min(differences) < 0 < max(differences))
    table["equal"] += int(min(differences) == max(differences) == 0)


def account(table, entry):
    table["demand"] += 1
    if entry is None:
        table["unavailable"] += 1
        return
    if entry["price"] is not None:
        table["actual"] += 1
        table["cost"] += entry["price"]
    if entry["progress"] is not None:
        table["progress"] += entry["progress"]
    if entry["attained"] is None:
        table["unknown"] += 1
        return
    table["known"] += 1
    for key in ("damage", "protected", "whole", "attained", "earned", "new", "lost", "outside",
                "transient", "visits"):
        table[key] += entry[key]
    table["unsafe"] += not entry["safe"]


def classify(row):
    case = row["case"]
    chosen = case["chosen"]
    if not chosen:
        return {}
    retained = {tuple(c) for c in case["labels"].values() if c}
    physical = {tuple(r["grant"]["arm"]): r for r in row["arms"]}
    require(len(physical) == len(row["arms"]) and set(physical) == retained, "missing first command")
    use = chosen["use"]
    records = {}
    for key, cmd in case["labels"].items():
        if not cmd:
            continue
        arm = physical[tuple(cmd)]
        second, stage = arm["grant"], arm["grant"]["stage"]
        caller = use["consumer"]
        require(stage["caller"] == caller and len(arm["outcomes"]) ==
                len(set(tuple(c) for c in second["commands"].values() if c)), "missing or different caller")
        supply = (stage["applicability"]["new"]["status"] if stage["reason"] == "eligible" else stage["reason"])
        check = second["check"]
        roles = {mode: contract(arm, mode, caller) for mode in ("control", "rebind", "physical")}
        require((not second["eligible"] or supply == "natural") and
                second["commands"]["rebind"] == (caller if second["eligible"] else second["commands"]["control"]),
                "changed live decision")
        records[key] = dict(first=cmd, paid=second["proof"]["sha256"], landed=check["goal"] if check else None,
                            guarded=not bool(check["throughout"]+check["endpoint"]) if check else None,
                            gate=second["eligible"], direct=second["direct"], progress=second["progress"],
                            state=supply, initial=second["members"], roles=roles)
    return records


def detail(row):
    case = row["case"]
    claim = case["chosen"]
    output = dict(step=case["step"], game=case["game"], prefix=case["prefix"], anchor=case["anchor"], earlier=row["overlap"],
                  first=case["labels"], voted=case["original"]["ballot"]["changed"],
                  initial=case["counts"], proof=row["seal"], arms=classify(row))
    if claim:
        opportunity = claim.get("adjacency") or {}
        matched = opportunity.get("same", [])
        adverse = opportunity.get("adverse", [])
        grade = ("none" if not claim["suggested"] else "adverse" if adverse else
                 "matched" if matched else "unverified")
        output.update(mode=claim["mode"], adjacency=grade, scope=claim["scope"], use=claim["use"],
                      reached_before=len(matched), counterexample=len(adverse))
    return output



def repeated(items):
    """A repeated target is local to one game, uninterrupted prefix and full plan.

    These are temporal checks on one trajectory, not independent replications.
    """
    observations = defaultdict(lambda: defaultdict(dict))
    for row in items:
        for side, arm in row["arms"].items():
            for mode, paid in arm["roles"].items():
                if paid is None:
                    continue
                use = row["use"]
                if mode == "physical":
                    require(paid["second"] == use["consumer"], "different physical caller")
                key = digest([row["game"], row["anchor"], use, paid["first"], paid["second"]])
                sequence = observations[side+"_"+mode][key]
                require(row["prefix"] not in sequence, "same prefix counted twice")
                sequence[row["prefix"]] = paid["attained"]
    result = defaultdict(Counter)
    for name, groups in observations.items():
        counts = result[name]
        for sequence in groups.values():
            values = [v for v in sequence.values() if v is not None]
            counts["targets"] += 1
            counts["same_target_calls"] += len(sequence)
            counts["unknown"] += len(sequence)-len(values)
            if len(values) > 1:
                counts["replicated"] += 1
                counts["stable"] += int(all(values) and len(values) == len(sequence))
                counts["mixed"] += len(set(values)) > 1
                counts["all_failed"] += int(not any(values) and len(values) == len(sequence))
            else:
                counts["insufficient"] += 1
    return result


def reduce_rows(items):
    totals = Counter(steps=len(items))
    exposures = Counter()
    attempts = defaultdict(Counter)
    costs = defaultdict(Counter)
    paired = defaultdict(Counter)
    for row in items:
        totals["vote_changed"] += row["voted"]
        exposures.update(row["initial"])
        if not row["arms"]:
            totals["none"] += 1
            continue
        totals["demands"] += 1
        totals[row["mode"]] += 1
        totals[row["adjacency"]+"_evidence"] += 1
        slots = {}
        for key, value in row["arms"].items():
            events = attempts[key]
            events["requests"] += 1
            events["compared"] += value["landed"] is not None
            events["prepared"] += value["landed"] is True
            events["indirect"] += value["first"] != row["first"]["coverage"]
            events["broken"] += value["guarded"] is False
            events["direct"] += value["direct"] is True
            events["ready"] += value["gate"]
            events["binding_"+value["state"]] += 1
            events["unknown_first_level"] += value["progress"] is None
            events["first_progress"] += value["progress"] or 0
            for role, result in value["roles"].items():
                name = key+"_"+role
                slots[name] = result
                account(costs[name], result)
            comparison(paired[key], *[value["roles"][r] for r in ("control", "rebind")])
        for a, b in (("ballot_rebind", "active_rebind"), ("ballot_control", "active_rebind"),
                     ("coverage_rebind", "active_rebind"), ("coverage_control", "ballot_control"),
                     ("coverage_rebind", "ballot_rebind"), ("ballot_physical", "active_physical"),
                     ("coverage_physical", "active_physical")):
            comparison(paired[a+"_to_"+b], slots.get(a), slots.get(b))
    return dict(counts=totals, exposure=exposures, opening=attempts, roles=costs, paired=paired, repeats=repeated(items))



def wires(folder, summary):
    """Commitments can share a prior physical address, not a borrowed answer."""
    catalog = summary["receipts"]
    seen, identifiers, hashes = set(), set(), set()
    counts = Counter()
    for ticket in summary["physical"]:
        key = ticket["physical"]
        require(key in catalog and ticket["slot"] == key, "unknown physical request")
        row = catalog[key]
        if key in seen:
            require(ticket["mode"] == "shared", "duplicate physical recording")
            counts["shared"] += 1
            continue
        seen.add(key)
        require(ticket["mode"] == row["mode"] == "new" and ticket["claim"] == row["stamp"]
                and key == row["id"] == branch_key(row["game"], row["prefix"], row["command"])
                and row["file"] == key+".jsonl.gz", "crossed or absent registration")
        proof = row["proof"]
        tags = {(k, proof[k]) for k in ("card", "guid")}
        require(not tags & identifiers and all(value for _, value in tags) and proof["sha256"] not in hashes
                and file_digest(folder/row["file"]) == proof["sha256"], "duplicate card or changed wire")
        identifiers.update(tags)
        hashes.add(proof["sha256"])
        counts.update(["new", proof["status"]])
        counts["prefix_commands"] += proof["verified"]
    require(seen == catalog.keys() and counts == Counter(summary["counts"])
            and {p.name for p in folder.glob("*.jsonl.gz")} == {k+".jsonl.gz" for k in seen},
            "incomplete physical population")
    return hashes


def report(folder, expected, commitment):
    summary = attest(folder, expected)
    registered = read(folder/"commit.json")
    require(file_digest(folder/"commit.json") == commitment == summary["stamp"]
            and file_digest(folder/"observations.jsonl") == summary["wire"]
            and file_digest(folder/"traversal.json") == summary["traversal"]
            and registered["source"]["games"] == list(summary["results"])
            and not summary["formal_credit"] and not registered["formal_credit"], "unverified trial")
    before = read(folder/"traversal.json")
    require(before["wire"] == summary["wire"] and before["stamp"] == summary["stamp"], "different traversal")
    slots, details = {}, []
    receipts = wires(folder, summary)
    for game, item in summary["results"].items():
        former = before["results"][game]
        require(item["reset"] == former["reset"] and item["stop"] == former["stop"]
                and len(item["visits"]) <= registered["source"]["budget"], "wrong trajectory")
        slots[game] = dict(planned=registered["source"]["budget"], received=len(item["visits"]), stop=item["stop"])
        for n, (row, original) in enumerate(zip(item["visits"], former["visits"], strict=True), 1):
            case = row["case"]
            require(case["game"] == game and case["step"] == n and original.keys() == row.keys()-{"arms", "overlap"}
                    and original == {k: row[k] for k in original} and not case["authority"]
                    and file_digest(folder/(case["prefix"]+"-first.json")) == row["seal"]
                    and row["proof"]["sha256"] in receipts,
                    "different traversal or initial obligation")
            for arm in row.get("arms", []):
                grant = arm["grant"]
                key = branch_key(game, case["prefix"], grant["arm"])
                path = folder/(key+"-second.json")
                require(file_digest(path) == arm["stamp"] and read(path) == dict(origin=row["seal"], permit=grant)
                        and grant["proof"] == summary["receipts"][key]["proof"]
                        and all(x["receipt"]["sha256"] in receipts for x in arm["outcomes"]),
                        "different original permission or successor wire")
            details.append(detail(row))
    groups = defaultdict(list)
    for row in details:
        origin = "overlap" if row["earlier"] else "fresh"
        groups[origin].append(row)
        groups[origin+"/"+row["game"]].append(row)
        if row["arms"]:
            groups[origin+"/"+row["mode"]].append(row)
            groups[origin+"/adjacency/"+row["adjacency"]].append(row)
    return dict(registered=commitment, summary=expected, original=summary["traversal"], counts=summary["counts"],
                population=slots, results={k: reduce_rows(g) for k, g in groups.items()},
                rows=details, formal_credit=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--commitment", required=True)
    args = parser.parse_args()
    review = report(args.folder, args.expected, args.commitment)
    print(sealed(args.output, review, not args.output.exists()))
    for name, group in review["results"].items():
        print(name, group["counts"])
