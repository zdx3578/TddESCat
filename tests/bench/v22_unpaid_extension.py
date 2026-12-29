"""Seal, dispatch and independently re-open the two preselected descendant questions."""
from collections import Counter
import gzip
from importlib.metadata import version
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_forks import capture_arm, official, read_arm
from scripts.v22_generated_methods import ink
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import withdrawn_copy
from tests.bench.v21_issued_http import SERVER, CONFIG
from tests.bench.v22_ordered_panel import Trial, data, encode, native
from tests.bench.v22_ordered_query import bind, origin
from tests.bench.v22_ordered_reaudit import inventory
from tests.bench.v22_unpaid_questions import ARCHIVE, PANEL, REGISTERED, compare, ranked


QUESTIONS = "21ac3f2449310aa2274cb7395798d3fca45eece6e0d98e55239384c7c7e28ef0"


def applications(selected, issue, eligible):
    plan = issue["plan"]
    selected_calls = {(r["reader"], r["member"]): r for r in selected["offers"] if r["status"] == "issued"}
    require(selected_calls and len(selected_calls) == sum(r["status"] == "issued" for r in selected["offers"])
            and issue["ticket"]["capability"]["seal"] == selected["capability"]
            and all(plan[k] == selected[k] for k in ("command", "before", "sequence")), "altered question")
    found = set()
    for c in plan["calls"]:
        if c["id"] not in eligible:
            continue
        for member in c["members"]:
            key = c["id"], member
            require(key in selected_calls and key not in found and c["generation"] > 1, "unregistered child")
            r = selected_calls[key]
            require((c["inputs"], c["purpose"], c["expected"]) == (r["key"], r["purpose"], r["expected"]),
                    "wrong inherited forecast")
            found.add(key)
    require(found == set(selected_calls), "partial or unregistered trial")
    return selected_calls


def records(calls, paid, check, after):
    result = []
    for (reader, n), case in calls.items():
        matched = [u for u in paid["uses"] if u["id"] == reader and n in u["members"]]
        require(len(matched) == 1, "lost or duplicated question")
        u, = matched
        user = case["purpose"]
        require(u["purpose"] == user and u["expected"] == case["expected"] and
                u["status"] in ("unknown", "supported", "refuted"), "different descendant payment")
        answer = None
        if u["status"] != "unknown":
            require(paid["group"] == paid["event"], "unconfirmed replacement command")
            if user == "terminal":
                answer = ink(after["frame"][-1], n)
            else:
                require(user == "aggregate" and check["capability"]["status"] == "settled", "open client")
                answer = check["capability"]["values"]["totals"][n-1]
            require(answer == u["actual"] and (answer == case["expected"]) == (u["status"] == "supported"),
                    "different measured result")
        removed = any(w["id"] == reader and n in w["members"] and w["cause"] == "refutation"
                      for w in paid["withdrawn"])
        require(removed == (u["status"] == "refuted"), "missing or excessive withdrawal")
        result.append(dict(case, observed=u["status"], actual=answer, withdrawn=removed))
    return result


def independent(machine, offers, issue):
    plan, ticket = issue["plan"], issue["ticket"]
    ledger = machine.state.live
    before, cmd, sequence = plan["before"], plan["command"], plan["sequence"]
    frame = machine.prior["frame"][-1]
    inputs = sequence, before, cmd, frame, *clients(ticket, before, cmd, frame, bounded=True)
    views = []
    erased = set()
    for key, offer in offers.items():
        reader = ledger.active[key[0]]
        if reader["method"] in erased:
            continue
        erased.add(reader["method"])
        other, roots = withdrawn_copy(ledger, reader["method"])
        require(roots and roots == offer["erased"], "different ancestor")
        result = machine.submit(dict(op="without", disabled=roots))
        branch = other.forecast(*inputs)
        if result["other"] != branch:
            diff = {k: (result["other"].get(k), branch.get(k)) for k in set(result["other"]) | set(branch)
                    if result["other"].get(k) != branch.get(k)}
            print(encode(dict(differing=sorted(diff), changes=diff, removed=result["retired"],
                              local=sorted(set(ledger.active)-set(other.active)))), flush=True)
            raise ValueError("different withdrawn branch")
        require(result["other"]["seal"] != plan["seal"], "unchanged withdrawn branch")
        for k, proposal in offers.items():
            if ledger.active[k[0]]["method"] != reader["method"]:
                continue
            require(k[0] in result["retired"] and compare(branch, proposal["purpose"], k[1]) == proposal["removed"],
                    "child survived disabled ancestor")
        views.append(dict(roots=roots, retired=result["retired"], seal=branch["seal"]))
    return views


def replay(submit, source, panel, cohort):
    game, picked = cohort["game"], cohort["selected"]
    menu = [c for step in cohort["chronology"] for c in step.get("candidates", ())]
    require(ranked(menu) == picked and picked and picked["command"] not in
            (picked["last_command"], picked["actual_command"]), "replaced initial opportunity")
    prefix, history = [], []
    with gzip.open(source/(game+".json.gz")) as f:
        rows = json.load(f)
    previous = None
    machine = Trial(submit, set())
    with gzip.open(panel/(game+".jsonl.gz")) as stream:
        for row in rows:
            seq, event, cmd = row["sequence"], row["event"], row["command"]
            if seq == picked["sequence"]:
                require(cmd == picked["actual_command"], "wrong prior command")
                break
            require(seq < picked["sequence"], "missing prefix")
            response = data(game, "original", row["response"])
            if cmd[0]:
                issue = machine.issue(seq, cmd)
                old = json.loads(next(stream))
                require(issue == old["issue"] and seq == old["sequence"], "different original issue")
                settled = machine.pay(event, row["group"], response)
                payment = json.loads(next(stream))
                require(settled == payment["closed"] and seq == payment["sequence"], "different original payment")
                history.append([issue["plan"]["seal"], digest(settled)])
            else:
                machine.start(seq, event, response)
            prefix.append(dict(action=tuple(cmd), response=row["response"]))
            previous = row
    require(previous and machine.sequence+1 == picked["sequence"] and machine.previous == picked["before"]
            and previous["command"] == picked["last_command"] and len(history)+1 == picked["step"]
            and machine.prior["state"] == "NOT_FINISHED", "insufficient or excessive source")
    issue = machine.issue(picked["sequence"], picked["command"])
    calls = applications(picked, issue, cohort["candidates"])
    variants = independent(machine, calls, issue)
    original = dict(game=game, registration=REGISTERED, choices=QUESTIONS, selected=picked, issue=issue,
                    archive=ARCHIVE, panel=PANEL, sequence=machine.sequence+1, seen=digest(history),
                    inputs=digest(prefix), alternatives=variants, adapter=file_digest(SERVER),
                    config=file_digest(CONFIG), versions={p: version(p) for p in ("arc-agi", "arcengine")})
    return machine, prefix, previous, calls, original


def question(submit, current, source, panel, cohort, root, mode, bundle):
    game = cohort["game"]
    folder = root/game
    if mode == "inspect":
        folder.mkdir()
    if not cohort["selected"]:
        bind(folder/"unavailable.json", cohort, mode == "inspect")
        return dict(status="unavailable")
    machine, prefix, prior, calls, packet = replay(submit, source, panel, cohort)
    path = folder/"issued.json"
    seal = bind(path, packet, mode == "inspect")
    if mode == "inspect":
        stopped = submit(dict(op="inspect"))
        require(stopped["unpaid"] == packet["issue"]["plan"]["seal"], "not safely cancelled")
        return dict(status="unpaid", issued=seal)
    wire = folder/"sdk.jsonl.gz"
    selected = packet["selected"]
    command = selected["command"]
    if mode == "collect":
        require(not wire.exists(), "never repeat a physical action")
        with official(bundle, folder) as endpoint:
            capture_arm(endpoint, game, prefix, command, wire, seal)
    receipt, raw = read_arm(game, prefix, command, wire, seal)
    require(file_digest(path) == seal and receipt["verified"] == len(prefix) and
            receipt["status"] in ("aligned", "boundary"), "divergent prefix or altered source")
    event = "pending-sdk/"+digest([seal, receipt["guid"], receipt["receipt"]])
    group = origin(machine.prior, raw, command, prior["command"], prior["group"], event)
    answer = data(game, "original", raw)
    closed = machine.pay(event, group, answer)
    uses = records(calls, closed["paid"], closed["check"], answer)
    for r in uses:
        if r["withdrawn"]:
            still = machine.state.live.active.get(r["reader"])
            require(not still or r["member"] not in still["members"], "unwithdrawn false prediction")
            corrected = [t for t in machine.state.live.active.values()
                         if t.get("failure") and t["events"][-1] == event and r["member"] in t["members"]
                         and t["purpose"] == r["purpose"] and t["parent"] == cohort["candidates"][r["reader"]]["method"]]
            r["repairs"] = [dict(reader=t["id"], ports=t["ports"], generation=t["generation"],
                                 method=t["method"], derived=t["events"]) for t in corrected]
    paid_path = current/(game+".json")
    paid_path.write_text(encode(closed)+"\n")
    machine.close()
    return dict(status=receipt["status"], issued=seal, confirmation=group, event=event, source=game,
                receipt=receipt, command=command, step=selected["step"], history=len(prefix)-1,
                digest=file_digest(paid_path), uses=uses, boundary=closed["boundary"],
                summary=Counter(c["observed"] for c in uses), progress=[prior["response"]["levels_completed"],
                raw["levels_completed"]], later_publications=closed["paid"]["publications"])


def run(source, panel, frozen, root, mode, bundle=None):
    creating = mode == "inspect"
    require(file_digest(frozen) == QUESTIONS and file_digest(source/"summary.json") == ARCHIVE and
            file_digest(panel/"report.json") == PANEL and (mode == "collect") == bool(bundle),
            "changed material or dispatch authority")
    coverage = inventory(source, panel)
    declared = json.loads(frozen.read_bytes())
    if creating:
        root.mkdir()
    if bundle:
        from tests.bench.v21_quotient_live import verify_bundle
        verify_bundle(bundle, roster()[0])
    current = root/mode
    current.mkdir()
    if not creating:
        require((root/"inspect.json").is_file(), "missing whole-menu authorization")
        prior = json.loads((root/"inspect.json").read_bytes())
        require(prior["questions"] == QUESTIONS and prior["authority"] is False and
                set(prior["games"]) == set(declared["candidates"]), "partial menu")
        for game, row in prior["games"].items():
            if row["status"] == "unpaid":
                require(file_digest(root/game/"issued.json") == row["issued"], "changed prior seal")
    result = {}
    with native(current) as submit:
        for game, cohort in sorted(declared["candidates"].items()):
            require(cohort["source"] == coverage["included"][game], "different source prefix")
            result[game] = question(submit, current, source, panel, cohort, root, mode, bundle)
    require(inventory(source, panel) == coverage and file_digest(frozen) == QUESTIONS, "changed panel")
    report = dict(games=result, unavailable=declared["absent"], questions=QUESTIONS,
                  archive=ARCHIVE, panel=PANEL, authority=False)
    bind(root/("inspect.json" if creating else "collect.json"), report, mode != "review")
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("inspect", "collect", "review"))
    for field in ("source", "panel", "frozen", "root"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    summary = run(args.source, args.panel, args.frozen, args.root, args.mode, args.bundle)
    print({k: (v["status"], v.get("summary"), v.get("issued")) for k, v in summary["games"].items()})
