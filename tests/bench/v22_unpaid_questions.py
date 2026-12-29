"""Enumerate unpaid structural descendants before any new answer is requested."""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import encode as code, ink, observed_row, project
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_bounds import intervals
from scripts.v22_revision_study import withdrawn_copy
from tests.bench.v22_ordered_query import bind
from tests.bench.v22_ordered_reaudit import inventory, recover
from tests.bench.v22_revision_extension import surface_plan
from tests.bench.v22_visible_map_effects import old_contexts


REGISTERED = "a78a9cd85d8b769dac1dd51c40b18b744af3d5aa"
ARCHIVE = "39b57c8b2be11509a67a0de14a4123c3b0d44bdd2b25c679e2b85ea30cf196e6"
PANEL = "fc528b150bb58dafc10e33444d7c817d1f1c410acc2f7432c940841c8a12abe4"
ORDINARY = "d8cddc05a7eddd04c36bf20200cc8447237ec46cc3b58b6b81df70fcee3f2bb0"
PILOT = "f87bce173b205e36d1297ada7258e563929f4443a93290eb4549398d42146fca"


def matches(cmd, reader):
    if 1 not in reader["ports"]:
        return True
    position = reader["ports"].index(1)+1
    return any(key[position] == code(cmd) for key in reader["reference"])


def dispatch(menu, frame, readers):
    require(len(menu) == len(set(menu)) and all(type(i) is int and i in range(1, 8) for i in menu),
            "repeated or unknown menu action")
    cmds = []
    for n in sorted(menu):
        if n == 6:
            require(len(frame) == 64 and all(len(row) == 64 for row in frame), "unverified click coordinates")
            cmds.extend((6, x, y) for x in range(64) for y in range(64))
        elif n != 7:
            cmds.append((n, -1, -1))
    kept = [cmd for cmd in cmds if any(matches(cmd, r) for r in readers)]
    isolated = int(7 in menu)
    return kept, dict(menu=len(cmds)+isolated, isolated=isolated, incompatible=len(cmds)-len(kept))


def ranked(items):
    def order(c):
        issued = [r for r in c["offers"] if r["status"] == "issued"]
        return (c["sequence"], not any(r["expected"] != r["direct"] for r in issued),
                not any(r["expected"] != r["neutral"] for r in issued),
                not c["new_context"], not any(r["new_row"] for r in issued), tuple(c["command"]))
    return min((c for c in items if any(r["status"] == "issued" for r in c["offers"])),
               key=order, default=None)


def child(info, reader):
    """Require the actual teacher proof, not another proof of the same arity."""
    p = info.claims[reader["claim"]]
    causes = p.get("counterexamples", ())
    failures = []
    for c in causes:
        parent = info.readers[c["id"]]
        if not parent.get("third") or c.get("withheld"):
            continue
        require(c["status"] == "refuted" and p["parent"] == parent["method"]
                and parent["generation"]+1 == reader["generation"] and p["arity"] > len(parent["ports"]),
                "not a wider descendant of a paid failure")
        proof = info.claims[parent["claim"]]
        failures.append(dict(reader=parent["id"], member=c["member"], event=c["event"], group=c["group"],
                             purpose=parent["purpose"], declaration=proof["sequence"],
                             discovery=min(info.sequence.get(e, 0) for e in parent["roots"]),
                             first_role=info.first_role[parent["purpose"]], inputs=c["inputs"],
                             predicted=c["expected"], actual=c["actual"], parent=proof["id"],
                             teachers=[dict(event=t["event"], confirmed=t["sequence"], group=t["group"],
                                            purpose=info.readers[t["id"]]["purpose"]) for t in proof["teachers"]]))
    if failures:
        return dict(reader=reader["id"], derived=reader["sequence"], method=p["id"], declared=p["sequence"],
                    failures=failures, correction_support=p["support"], claim=reader["claim"],
                    members=reader["members"], purpose=reader["purpose"], ports=reader["ports"],
                    examples=reader["rows"], targets=reader["target"])


def compare(plan, purpose, member):
    values = [c["expected"] for c in plan["calls"] if c["purpose"] == purpose and member in c["members"]]
    require(len(values) <= 1, "more than one vote per member")
    if purpose == "aggregate":
        for c in plan["challenges"]:
            if member in c["members"]:
                values = [c["answer"]["expected"]]
        for c in [*plan["visible"]["choices"], *plan["ordered"]["choices"]]:
            if member == c["member"]:
                values = [c["expected"]]
    return values[0] if values else None


def options(state, row, active, cmd, history_command, known):
    history = state.revisions.history
    live = history.ledger
    frame = state.previous["frame"][-1]
    before, seq = state.before, state.sequence+1
    cap = surface_plan(state.reads, state.finite, frame, before, cmd, seq)
    requests, profile = clients(dict(capability=cap), before, cmd, frame, bounded=True)
    require(profile and live.previous and live.previous["event"] == before, "no available portfolio")
    inputs = seq, before, cmd, frame, requests, profile
    arms = dict(direct=history.direct, concrete=history.controls.concrete, neutral=history.controls.neutral,
                live=live)
    plans = {label: model.forecast(*inputs) for label, model in arms.items()}
    issue = plans["live"]
    offers = []
    variants = {}
    context = digest([frame, cmd])
    for r in active:
        rid, purpose = r["id"], r["purpose"]
        require(purpose in ("terminal", "aggregate") and not r.get("sensors"), "unbound cause")
        if not matches(cmd, r):
            continue
        for n in r["members"]:
            inputs_row = observed_row(frame, n, cmd, live.previous["command"], r, profile)
            key = project(inputs_row, r["ports"])
            expected = r["reference"].get(key)
            call = next((c for c in issue["calls"] if c["id"] == rid and n in c["members"]), None)
            possible = list(intervals(profile["basis"])([n])) if purpose == "aggregate" else None
            screened = next((c for c in issue["challenges"] if c["id"] == rid and n in c["members"]), None)
            if call:
                require(expected is not None and expected == call["expected"] and list(key) == call["inputs"],
                        "different lookup or command projection")
            if expected is None:
                status = "different-key"
            elif screened:
                status = "screened"
            elif not call:
                status = "occupied"
            elif possible and possible[0] == possible[1]:
                status = "forced"
            elif any(x["member"] == n for x in [*issue["visible"]["choices"], *issue["ordered"]["choices"]]
                     if purpose == "aggregate"):
                status = "replaced"
            elif cmd == history_command:
                status = "historical"
            elif cmd == row["command"]:
                status = "repeated"
            else:
                status = "issued"
            old = r["method"]
            if call and old not in variants:
                branch, disabled = withdrawn_copy(live, old)
                other = branch.forecast(*inputs)
                require(not any(c["id"] == rid for c in other["calls"]), "lost ancestor remained callable")
                variants[old] = other, disabled
            comparison = {k: compare(p, purpose, n) for k, p in plans.items()}
            if call:
                other, disabled = variants[old]
                comparison.update(removed=compare(other, purpose, n), erased=disabled)
            examples = [list(x) for x in r["rows"]]
            offers.append(dict(reader=rid, member=n, purpose=purpose, row=list(inputs_row), key=list(key),
                               new_row=list(inputs_row) not in examples, known_key=key in r["reference"],
                               previous=ink(frame, n) if purpose == "terminal" else None, status=status,
                               limits=possible, expected=expected, **comparison))
    return dict(sequence=seq, before=before, step=state.step+1, command=cmd, actual_command=history_command,
                last_command=row["command"], capability=cap["seal"], context=context, new_context=context not in known,
                offers=offers)


def inspect_game(game, ref, source, panel, known):
    with gzip.open(source/(game+".json.gz")) as f:
        rows = json.load(f)
    for earlier, later in zip(rows, rows[1:]):
        if later["command"][0]:
            known.add(digest((earlier["response"]["frame"][-1], later["command"])))
    all_children, omissions, timeline, collected = {}, {}, [], []
    for i, (state, row) in enumerate(recover(source, panel, ref)):
        history = state.revisions.history
        bank = history.proofs
        for rid, r in bank.readers.items():
            if r["generation"] <= 1 or r["sequence"] != state.sequence:
                continue
            candidate = child(bank, r)
            if candidate:
                all_children[rid] = candidate
            else:
                omissions[rid] = "different-claim"
        if not all_children:
            continue
        active = [history.ledger.active[k] for k in all_children if k in history.ledger.active]
        frame = row["response"]["frame"][-1]
        menu = row["response"]["available_actions"]
        original = rows[i+1]["command"] if i+1 < len(rows) else None
        entry = dict(after=row["sequence"], step=state.step, active=[r["id"] for r in active], menu=menu)
        if not active or row["response"]["state"] != "NOT_FINISHED" or row["response"]["full_reset"]:
            entry["excluded"] = "retired-or-boundary"
        else:
            allowed, cost = dispatch(menu, frame, active)
            entry["exclusions"] = cost
            batch = [options(state, row, active, list(cmd), original, known) for cmd in allowed]
            entry["candidates"] = batch
            collected.extend(batch)
        timeline.append(entry)
    selected = ranked(collected)
    return dict(game=game, source=ref, candidates=all_children, unrelated=omissions,
                chronology=timeline, selected=selected, counts=Counter(
                    r["status"] for c in collected for r in c["offers"]))


def inspect(source, panel, ordinary, pilot):
    ledger = inventory(source, panel)
    require(file_digest(source/"summary.json") == ARCHIVE and file_digest(panel/"report.json") == PANEL
            and file_digest(ordinary) == ORDINARY and file_digest(pilot) == PILOT, "different selection population")
    prior = json.loads(ordinary.read_bytes())
    familiarity = json.loads(pilot.read_bytes())
    eligible, absent = {}, {}
    for game, ref in sorted(ledger["included"].items()):
        count = prior["games"][game]["counts"].get("third_readers_revising_method", 0)
        if not count:
            absent[game] = "no-third-failure-revision"
            continue
        earlier = old_contexts(game) | set(familiarity["games"].get(game, {}).get("contexts", []))
        eligible[game] = inspect_game(game, ref, source, panel, earlier)
    require(len(eligible)+len(absent) == 25 and inventory(source, panel) == ledger,
            "missing game or changed inventory")
    return dict(registered=REGISTERED, archive=ARCHIVE, panel=PANEL, ordinary=ORDINARY, pilot=PILOT,
                authority=False, candidates=eligible, absent=absent)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "panel", "ordinary", "pilot", "output"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    result = inspect(args.source, args.panel, args.ordinary, args.pilot)
    print(bind(args.output, result, not args.output.exists()))
