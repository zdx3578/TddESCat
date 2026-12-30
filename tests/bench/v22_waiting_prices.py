"""Check the precommitted outcomes and compare the original ballot, observer and fixed commands."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_conditional_prices import wires
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest

LABELS = ("scheduled", "original", "monitor", "physical")
BASES = ("original", "scheduled", "physical")
MORE = ("attained", "progress", "new")
LESS = ("lost", "damage", "outside", "visits", "transient")
COUNTS = MORE + LESS + ("whole", "earned", "retained", "later_only", "lost_later", "first_damage",
                        "second_damage", "second_checked", "displaced")
CELLS = ("initial", "hits", "total", "maintained", "restored", "still_missing", "net")


def horizon(order, terminal, value, n):
    cmd = terminal["command"]
    permit, monitor = order["permit"], order["reply"]["monitor"]
    if value["attained"] is None:
        require(value["members"] is value["whole"] is value["earned"] is None and value["cost"] in (None, n),
                "credited an unknown result")
        return
    m = value["members"]
    early = permit["check"]["throughout"]+permit["check"]["endpoint"]
    lost = monitor["carried"] and cmd != order["commands"]["original"]
    require(m["total"] == len(order["end"]["output"]) == m["hits"]+m["lost"]+m["still_missing"]
            and m["hits"] == m["new"]+m["maintained"]+m["restored"]
            and m["initial"] == m["lost"]+m["maintained"]+m["restored"]
            and m["net"] == m["new"]-m["lost"] == m["hits"]-m["initial"]
            and m["complete"] == (m["hits"] == m["total"])
            and value["whole"] == m["newly_complete"] == (m["initial"] < m["hits"] == m["total"])
            and all(value[k] == m[k] for k in ("new", "lost", "outside", "visits", "transient")), "partial membership")
    require(value["cost"] == n and early == value["first_damage"] and lost == value["displaced"]
            and 0 <= value["second_damage"] <= value["second_checked"]
            and value["damage"] == early+value["second_damage"], "different cost or guard")
    ok = value["whole"] and not lost and not value["damage"]
    was = terminal["second"]["attained"]
    earned = bool(ok and was and permit["eligible"] and monitor["admitted"] and cmd == order["end"]["consumer"])
    require(was is not None and value["attained"] == ok and value["earned"] == earned
            and value["later_only"] == (ok and not was) and value["lost_later"] == (was and not ok)
            and value["retained"] == (ok and was), "misattributed benefit")


def arms(row):
    """Do not reassign a permission to another label after observing the outcome."""
    case, order = row["case"], row["reservation"]
    monitor = order["reply"]["monitor"]
    use = case["chosen"]["use"]
    grant = order["permit"]
    commands = order["commands"]
    require(order["origin"] == row["seal"] and order["end"] == use and case["first"] == grant["arm"]
            and not order["authority"] and not grant["authority"], "rebound caller or action")
    if not monitor:
        require(not row["terminals"] and not commands and not grant["eligible"], "unavailable continuation paid")
        return {k: None for k in LABELS}
    live = order["reply"]["later"]
    require(commands.keys() == set(LABELS) and commands["original"] == live["ballot"]["selected"]
            and monitor["selected"] == commands["monitor"] and monitor["single"] == monitor["complete"] == "withdrawn"
            and not monitor["outcome"]["authority"] and monitor["outcome"]["ready"] == grant["eligible"]
            and commands["physical"] in (None, use["consumer"])
            and (not monitor["admitted"] or grant["eligible"])
            and commands["monitor"] == (use["consumer"] if monitor["admitted"] else commands["original"]),
            "transferred privilege or changed original ballot")
    registered = {tuple(c) for c in commands.values() if c}
    charged = {}
    for terminal in row["terminals"]:
        key = tuple(terminal["command"])
        require(key in registered and key not in charged, "duplicate branch or incorrect label")
        horizon(order, terminal, terminal["second"], 2)
        follow, state = terminal["third"], terminal["subsequent"]
        require(state in ("issue", "boundary", "budget", "illegal", "unmatched")
                and (state == "issue") == (follow is not None), "missing scheduled third command")
        if follow is not None:
            require(follow["command"] == order["trailing"], "changed trailing command")
            horizon(order, terminal, follow["end"], 3)
        charged[key] = dict(command=terminal["command"], second=terminal["second"], subsequent=state,
                            third=follow and follow["end"])
    require(charged.keys() == registered, "omitted a scheduled branch")
    return {k: charged[tuple(c)] if c else None for k, c in commands.items()}


def assess(row):
    case = row["case"]
    result = dict(game=case["game"], step=case["step"], prefix=case["prefix"], overlap=row["overlap"])
    live = case["watch"]
    require(bool(live) == bool(case["chosen"]) == ("reservation" in row) == ("terminals" in row),
            "different opportunity count")
    if not live:
        return result
    order = row["reservation"]
    offer = order["reply"]["later"]
    reason = offer["offer"]["kind"] if offer and offer["served"] else "none"
    monitor = order["reply"]["monitor"]
    permits = order["permit"]
    payments = permits["check"] or {}
    original = case["original"]
    entries = arms(row)
    switched = entries["monitor"] != entries["original"]
    admitted = bool(monitor and monitor["admitted"])
    require(not switched or admitted, "changed an unqualified command")
    return dict(result, mode=live["mode"], first=case["first"], changed_first=case["first"] != case["labels"]["coverage"],
                consumer=order["end"]["consumer"], members=len(order["end"]["output"]), trailing=order["trailing"],
                plan=digest([case["game"], case["anchor"], order["end"]]),
                endpoint=digest([case["game"], order["end"]["consumer"], order["end"]["output"]]),
                eligible=permits["eligible"], prior=reason, admitted=admitted, switch=switched,
                status=monitor["outcome"]["status"] if monitor else "unavailable",
                first_progress=permits["progress"], branches=len(row["terminals"]),
                initial_kind=original["offer"]["kind"] if original["served"] else "none",
                first_checked=payments.get("protected", 0), first_broken=payments.get("throughout", 0),
                first_accomplished=permits["direct"] is True,
                withdrawn=bool(monitor), entries=entries)


def pair(before, after, horizon_name):
    out = Counter(requests=1)
    if not before or not after or before[horizon_name] is None or after[horizon_name] is None:
        out["unavailable"] += 1
        return out
    a, b = before[horizon_name], after[horizon_name]
    if a["attained"] is None or b["attained"] is None:
        out["unknown"] += 1
        return out
    require(a["cost"] == b["cost"] == (2 if horizon_name == "second" else 3), "changed horizon")
    out["known"] += 1
    if before["command"] == after["command"]:
        require(a == b, "divergent result for a shared physical arm")
        out["same"] += 1
        return out
    out["changed"] += 1
    out["gained"] += int(b["attained"] and not a["attained"])
    out["lost"] += int(a["attained"] and not b["attained"])
    for k in COUNTS:
        out[k+"_delta"] += b[k]-a[k]
    for k in CELLS:
        out[k+"_delta"] += b["members"][k]-a["members"][k]
    values = [b[k]-a[k] for k in MORE]+[a[k]-b[k] for k in LESS]
    out["dominates"] += int(min(values) >= 0 and max(values) > 0)
    out["dominated"] += int(max(values) <= 0 and min(values) < 0)
    out["tradeoff"] += int(min(values) < 0 < max(values))
    out["equal"] += int(min(values) == max(values) == 0)
    return out


def summarize(entry, horizon_name, baseline):
    out = Counter(requests=1)
    if not entry or entry[horizon_name] is None:
        out["unavailable"] += 1
        if entry:
            out["cause_"+entry["subsequent"]] += 1
        return out
    value = entry[horizon_name]
    if value["cost"] is not None:
        out["issued"] += 1
        out["cost"] += value["cost"]
    if value["progress"] is not None:
        out["progress"] += value["progress"]
        out["step_progress"] += value["progress"]-baseline
    if value["attained"] is None:
        out["unknown"] += 1
        return out
    out["known"] += 1
    for key in COUNTS:
        if key != "progress":
            out[key] += value[key]
    for key in CELLS:
        out[key] += value["members"][key]
    return out


def repetitions(items, horizon_name):
    """Repeated prefixes on one uninterrupted trajectory are dependent observations."""
    by_offer = defaultdict(dict)
    for row in items:
        entries = row.get("entries")
        if not entries or not row["switch"]:
            continue
        original, candidate = entries["original"], entries["monitor"]
        plan = [row["plan"], row["first"], original["command"], candidate["command"]]
        if horizon_name == "third":
            plan.append(row["trailing"])
        a, b = original[horizon_name], candidate[horizon_name]
        known = a and b and a["attained"] is not None and b["attained"] is not None
        comparison = b["attained"]-a["attained"] if known else None
        by_offer[digest(plan)][row["prefix"]] = comparison
    n = Counter()
    for group in by_offer.values():
        outcomes = list(group.values())
        n["plans"] += 1
        n["prefixes"] += len(outcomes)
        if len(outcomes) < 2 or None in outcomes:
            n["insufficient"] += 1
            continue
        n["repeated"] += 1
        n["uniform_gain"] += min(outcomes) > 0
        n["uniform_loss"] += max(outcomes) < 0
        n["uniform_equal"] += max(outcomes) == min(outcomes) == 0
        n["mixed"] += len(set(outcomes)) > 1
    return n


def total(items):
    """Counters by label are not independent physical requests."""
    out = dict(counts=Counter(), second=defaultdict(Counter), third=defaultdict(Counter))
    counters, seen = out["counts"], set()
    for item in items:
        key = item["game"], item["prefix"]
        require(key not in seen, "repeated pre-action history")
        seen.add(key)
        counters["steps"] += 1
        counters["previous"] += bool(item["overlap"])
        for source in item["overlap"]:
            counters["previous_"+source] += 1
        if "entries" not in item:
            counters["no_case"] += 1
            continue
        counters["selected"] += 1
        for field in ("changed_first", "eligible", "admitted", "switch", "members", "branches", "withdrawn",
                      "first_progress", "first_checked", "first_broken", "first_accomplished"):
            if item[field] is not None:
                counters[field] += item[field]
            else:
                counters[field+"_unknown"] += 1
        for field in ("mode", "status", "prior", "initial_kind"):
            counters[field+"_"+item[field]] += 1
        entries = item["entries"]
        for horizon_name in ("second", "third"):
            book = out[horizon_name]
            for label, data in entries.items():
                earlier = item["first_progress"] if horizon_name == "second" or not data else data["second"]["progress"]
                book[label].update(summarize(data, horizon_name, earlier))
            for label in BASES:
                book[label+"_monitor"].update(pair(entries[label], entries["monitor"], horizon_name))
    for field in ("plan", "endpoint"):
        counters["distinct_"+field] = len({z[field] for z in items if "entries" in z})
    for horizon_name in ("second", "third"):
        out[horizon_name]["repetitions"] = repetitions(items, horizon_name)
    return out


def records(folder, summary, registered):
    previous = read(folder/"issues.json")
    require(previous["native"] == summary["native"] and previous["stamp"] == summary["stamp"]
            and previous["cases"].keys() == summary["outcomes"].keys(), "unmatched issue set")
    payments = wires(folder, summary)
    indexed = {s["proof"]["sha256"]: s for s in summary["receipts"].values()}
    inspected = set()

    def check(proof, command, game, where=None):
        require(proof["sha256"] in payments, "unregistered payment")
        record = indexed[proof["sha256"]]
        require(proof == record["proof"] and record["game"] == game and record["command"] == command
                and (where is None or where == record["prefix"]), "different physical command or address")
        inspected.add(proof["sha256"])

    for game, group in summary["outcomes"].items():
        earlier = previous["cases"][game]
        require(group["reset"] == earlier["reset"] and group["stop"] == earlier["stop"]
                and len(group["visits"]) <= registered["source"]["budget"], "wrong trajectory")
        check(group["reset"], [0, -1, -1], game, digest([game]))
        for n, (row, issue) in enumerate(zip(group["visits"], earlier["visits"], strict=True), 1):
            case = row["case"]
            require(case["game"] == game and case["step"] == n and not case["authority"]
                    and issue.keys() == row.keys()-{"terminals", "overlap"} and issue == {k: row[k] for k in issue}
                    and sealed(folder/(case["prefix"]+"-first.json"), dict(scope=summary["stamp"], case=case), False)
                    == row["seal"], "modified initial command, claim or history")
            check(row["receipt"], case["labels"]["coverage"], game, case["prefix"])
            if "reservation" in row:
                key = branch_key(game, case["prefix"], case["first"])
                order = row["reservation"]
                require(sealed(folder/(key+"-later.json"), order, False) == row["stamp"],
                        "changed continuation")
                check(order["permit"]["proof"], case["first"], game, case["prefix"])
                for r in row["terminals"]:
                    check(r["proof"], r["command"], game)
                    if r["third"]:
                        check(r["third"]["proof"], r["third"]["command"], game)
            yield assess(row)
    require(inspected == payments, "unassigned physical measurement")


def report(folder, expected, commitment):
    summary = attest(folder, expected)
    registered = read(folder/"commit.json")
    require(file_digest(folder/"commit.json") == commitment == summary["stamp"]
            and file_digest(folder/"native.jsonl") == summary["native"]
            and file_digest(folder/"issues.json") == summary["issues"]
            and registered["source"]["games"] == list(summary["outcomes"])
            and registered["directional"] == "reverse" and registered["second"] == list(LABELS)
            and not registered["authority"] and not summary["formal_credit"] and not registered["formal_credit"],
            "unverified trial")
    rows = list(records(folder, summary, registered))
    groups = defaultdict(list)
    groups["all"] = rows
    for item in rows:
        origin = "overlap" if item["overlap"] else "fresh"
        groups[origin].append(item)
        groups[origin+"/"+item["game"]].append(item)
        if "mode" in item:
            groups[origin+"/"+item["mode"]].append(item)
            groups[origin+"/prior/"+item["prior"]].append(item)
            groups[origin+("/switch" if item["switch"] else "/same")].append(item)
            groups[origin+("/admitted" if item["admitted"] else "/not_admitted")].append(item)
    return dict(registered=commitment, summary=expected, issues=summary["issues"], native=summary["native"],
                physical=summary["counts"], population=registered["source"]["games"],
                budget=registered["source"]["budget"], results={k: total(v) for k, v in groups.items()},
                rows=rows, formal_credit=False, authority=False)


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
