"""Independent preflight by finite grouping and one-command enumeration. No SDK."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_quotient_freeze as freeze
from tests.bench.v21_competing_check import options
from tests.bench.v21_shared_grade import operation_model
from tests.bench.v21_control_cap_inputs import SERIES, read, records, stamp
from tests.bench.v21_unseen_protocol import digest, require, save


def validate(diagram):
    x, y = diagram["readings"], diagram["controls"]
    p = diagram["result"]
    require(x and len(x) == len(y) and stamp(dict(readings=x, controls=y)) == diagram["id"], "invalid wire id")
    blocks = defaultdict(list)
    for j, value in enumerate(x, 1):
        blocks[value].append(j)
    pairs = set((i, j) for block in blocks.values() for i in block for j in block)
    legs = list(zip(p["left"], p["right"], strict=True))
    require(len(legs) == len(pairs) and set(legs) == pairs, "incorrect CAP pullback")
    eq = [k for k, (i, j) in enumerate(legs, 1) if y[i-1] == y[j-1]]
    require(sorted(p["equal"]) == eq, "incorrect CAP equalizer")
    q = p["projection"]
    require(len(q) == len(x) and set(q) == set(range(1, len(blocks)+1))
            and all(len({q[j-1] for j in group}) == 1 for group in blocks.values()), "incorrect CAP quotient")
    if len(eq) < len(legs):
        require(not p["factor"], "spurious universal factor")
    else:
        require(len(p["factor"]) == len(blocks) and [p["factor"][j-1] for j in q] == y,
                "universal morphism does not reconstruct control")
    return p


def number(seq):
    order = []
    output = []
    for item in seq:
        if item not in order:
            order.append(item)
        output.append(order.index(item)+1)
    return output


def obligation(child):
    if child["kind"] == "read":
        return child
    if child["kind"] == "tail":
        return child["keys"], child["occupied"], child["stable"]
    require(child["kind"] == "unresolved", "unknown successor")
    return None


def separators(rows, varied, control, limit=65536):
    """Independent recursive test, stopping above a known sufficient subset."""
    family = []
    steps = 0
    seen = set()

    def visit(key):
        nonlocal steps
        if key in seen or any(s.issubset(key) for s in family):
            return
        seen.add(key)
        steps += 1
        require(steps <= limit, "independent separator limit")
        index = {}
        for i, row in enumerate(rows):
            label = tuple(row["occupied"]), tuple(row["values"][k-1] for k in key)
            j = index.setdefault(label, i)
            if control[i] != control[j]:
                # Every sufficient superset has to distinguish this particular pair.
                for k in varied:
                    if rows[j]["values"][k-1] != row["values"][k-1]:
                        visit(key | {k})
                return
        family[:] = [s for s in family if not key < s]
        family.append(key)

    visit(frozenset())
    return sorted(map(sorted, family), key=lambda x: (len(x), x))


def verify_nodes(contract, proof, plan, limit, lookup, counter):
    domain = operation_model(plan)
    variants = options(domain, limit)
    goal = contract["question"]
    initial = [plan["reference"][x*plan["extent"][0]+y] for x, y in plan["sites"]]
    visited = set()

    def active(seq):
        return [i for i, x in enumerate(seq, 1) if x == goal["color"]]

    def visit(node, choices, values):
        if node["kind"] != "read":
            return
        address = stamp(node)
        visited.add(address)
        here = proof[address]
        branches = node["children"]
        rows = [b["reading"] for b in branches]
        labels = number(obligation(c["next"]) for c in branches)
        varied = [i+1 for i, x in enumerate(rows[0]["values"]) if any(r["values"][i] != x for r in rows)]
        family = separators(rows, varied, labels)
        require(here["labels"] == labels and here["varied"] == varied and family == here["minimal"] and family,
                "lost a minimal distinguishing read")
        retained = family[0]
        require(len(here["removals"]) == len(retained), "missing withdrawal test")

        def diagram(tag, positions):
            codes = number((r["occupied"], [r["values"][i-1] for i in positions]) for r in rows)
            expected = stamp(dict(readings=codes, controls=labels))
            require(tag == expected, "rebinding to another quotient")
            return lookup(tag)

        raw = diagram(here["base"], [])
        selected = diagram(here["chosen"], retained)
        require(selected["factor"] and selected["projection"] == here["classes"]
                and selected["factor"] == here["factor"] and bool(raw["factor"]) == (not retained),
                "wrong selected quotient")
        for i, tag in enumerate(here["removals"]):
            require(not diagram(tag, retained[:i]+retained[i+1:])["factor"], "withdrawal retained control")
        k = node["key"]-1
        futures = defaultdict(list)
        for perm in choices[k]:
            result = tuple(values[perm.index(i)] for i in range(1, len(values)+1))
            futures[result].append(perm)
        require(len(futures) == len(rows), "incomplete prediction family")
        for branch, recorded in zip(branches, here["required"], strict=True):
            after = branch["reading"]["values"]
            current = active(after)
            require(current == branch["reading"]["occupied"], "incorrect projected reading")
            refined = choices.copy()
            refined[k] = futures.pop(tuple(after))
            tail = branch["next"]
            if tail["kind"] != "tail":
                require(recorded is None, "permission to extrapolate another read")
                visit(tail, refined, after)
                continue
            live = set(active(values))
            expected = set(current) | live
            trace = [current]
            for action, pose, step in zip(tail["keys"], tail["occupied"], tail["steps"], strict=True):
                if action-1 == k:
                    live.update(current)
                for move in refined[action-1]:
                    require(sorted(move[j-1] for j in current) == pose, "non-common tail")
                    counter["future_moves"] += 1
                require(step["common"] and step["occupied"] == pose, "wrong certified forecast")
                expected.update(pose)
                trace.append(pose)
                current = pose
            require(current == goal["targets"], "incomplete goal")
            if tail["stable"]:
                stable = tail["stable"]
                require(stable["site"] in goal["targets"] and stable["at"] ==
                        max((t+1 for t, s in enumerate(trace) if stable["site"] not in s), default=0), "bad hold")
                counter["hold_obligations"] += 1
            expected.update(move[i-1] for move in choices[k] for i in live)
            require(sorted(expected) == recorded, "incorrect protected transfer")
            counter.update(eligible=1, protected=len(expected))
        require(not futures, "missing public response")
        counter.update(nodes=1, outcomes=len(rows), minimal=len(family), sufficient=int(not retained),
                       retained=len(retained), removal=len(retained), control_classes=len(set(labels)),
                       reads=len(set(here["classes"])))

    visit(contract["selected"], variants, initial)
    require(visited == proof.keys(), "orphan decision proof")


def load(previous, folder):
    frozen = read(folder/"frozen.json")
    require(frozen["schema"] == freeze.SCHEMA and frozen["source"] == freeze.sources()
            and frozen["protocol"] == freeze.PROTOCOL
            and frozen["files"] == {name: digest(folder/name) for name in freeze.TABLES}, "changed frozen data")
    base, description, jobs, policies = freeze.baseline(previous, frozen["previous"])
    require(base["origin"] == frozen["origin"] and description["native"]["versions"] == frozen["versions"],
            "changed source")
    summaries = list(records(folder/freeze.TABLES[1]))
    tables = {r["contract"]: r["nodes"] for r in summaries}
    require(len(summaries) == len(tables) == len(policies) and tables.keys() == policies.keys(),
            "missing contract proof")
    return frozen, policies, tables, jobs


def runtime():
    folder = Path(__file__).parent
    return {p.name: digest(p) for p in [Path(__file__), folder/"v21_quotient_guard.py",
                                       folder/"v21_quotient_dispatch.py", folder/"v21_control_cap_sdk.py"]}


def check(previous, frozen_dir):
    frozen, policies, tables, jobs = load(previous, frozen_dir)
    report = {}
    measured = Counter()
    for wire in records(frozen_dir/freeze.TABLES[0]):
        require(wire["id"] not in report, "duplicate wire")
        report[wire["id"]] = validate(wire)
        r = wire["result"]
        measured.update(native=1, pairs=len(r["left"]), agreement=len(r["equal"]), descended=int(bool(r["factor"])),
                        projected=len(set(r["projection"])))
    used = set()

    def lookup(key):
        measured["requested"] += 1
        used.add(key)
        return report[key]

    totals = Counter()
    positions = {}
    limit = read(previous/"verified/check.json")["limit"]
    openings = records(previous/"frozen/opportunities.jsonl.gz")
    distinct = {}
    for j, series in enumerate(SERIES, 1):
        for i, offer in enumerate(records(previous/f"signed/offers-{j}.jsonl.gz")):
            original = next(openings)
            require((original["series"], original["index"], original["history"]) ==
                    (series, i, offer["observations"]) and offer["index"] == i, "switched official prefix")
            totals["opportunities"] += 1
            plan = offer["arms"][0].get("plan") if offer["arms"] else None
            if not plan:
                require("contract" not in original, "unproved offer")
                totals["unplanned"] += 1
                continue
            h = original["contract"]
            require(original["plan"] == stamp(plan) and original["history"] and offer["key"][0] in range(1, 7)
                    and offer["image"] == policies[h]["reference"] and
                    all(1 <= cmd[0] <= 6 and cmd[0] in plan["menu"] for cmd in policies[h]["bindings"]),
                    "unproved intervention")
            positions[series, i] = h, original["prefix"]
            totals["plans"] += 1
            ops = operation_model(plan)["operations"]
            if h in distinct:
                require(distinct[h] == ops, "contract conflates different read models")
            else:
                distinct[h] = ops
                verify_nodes(policies[h], tables[h], plan, limit, lookup, totals)
    require(next(openings, None) is None and distinct.keys() == policies.keys() and used == report.keys(),
            "incomplete opening set")
    measured["reused"] = measured["requested"]-len(used)
    require(measured == frozen["diagrams"], "changed native cost")
    verified = set()
    live = iter(jobs)
    active = None
    for row in records(frozen_dir/freeze.TABLES[2]):
        totals.update(sessions=1, budget=row["budget"], prefix=row["index"]+1)
        if row["labels"] == ["quotient"]:
            pair = row["series"], row["index"]
            require(active is not None and "feedback" in active["labels"] and pair not in verified
                    and row == dict(active, id=active["id"]+".quotient", commands=None, labels=["quotient"])
                    and positions[pair] == (row["contract"], row["prefix"]), "changed control pairing")
            verified.add(pair)
            active = None
        else:
            active = next(live)
            require(row == active, "altered old arm")
    require(next(live, None) is None and verified == positions.keys(), "lost an intervention")
    totals.update(added=len(verified), contracts=len(tables))
    require(all(totals[k] == v for k, v in frozen["counts"].items()), "different intervention counts")
    return dict(schema=freeze.SCHEMA, frozen=digest(frozen_dir/"frozen.json"), source=runtime(),
                totals=totals, diagrams=measured, prior=frozen["previous"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "frozen", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = check(args.previous, args.frozen)
    save(args.output, result)
    print(digest(args.output), result["totals"], result["diagrams"])
