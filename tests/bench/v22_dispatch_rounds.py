"""Rebuild one public decision round and its supplier deletions, before any attribution."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group, source_assessment, source_group
from scripts.v14_public_prefix import checked_payment_seal, ordered_event_paths, read_public_file, review_revision_headers
from scripts.v14_public_validation import diagnostic_report_path
from scripts.v21_capture_identity import file_digest
from scripts.v21_source_routes import supplier
from scripts.v22_authority import AuthorityAudit
from scripts.v22_operational import action, digest, require
from scripts.v22_phase_contract import public_contract, supervision
from scripts.v22_receipts import observation, opportunities
from tests.bench.v14_program_process import Evidence, Fairness
from tests.bench.v21_common_online import audit, classify
from tests.bench.v21_domain_choices import CompareMenus


def expose(arb, chosen):
    """Read only after Fairness has rebuilt both complete voting populations."""
    final = list(action(chosen))
    claim = arb["choice"]
    require(claim["action"] == chosen, "winner not issued")
    saved = arb.get("source_replay")
    suppliers = {}
    if saved:
        actual = saved["actual"]["choice"]
        require(actual == dict(question=claim["question"], action=chosen), "different initial vote")
        for change in saved["contrasts"]:
            name, replay = change["source"], change["replay"]["choice"]
            indices = [i for i, p in enumerate(arb["candidates"], 1) if supplier(p) == name]
            require(name not in suppliers and indices and indices == change["removed"], "different or repeated supplier")
            without = list(action(replay["action"])) if replay else None
            different = None if not replay else without != final
            changed = None if not replay else replay["question"] != claim["question"]
            require(different is change["changed_command"] and changed is change["changed_question"],
                    "unearned question or command change")
            late = list(action(change["late"]["action"]))
            suppliers[name] = dict(slots=indices, without=without, early=different, question=changed,
                                   eligible=change["changed_candidates"], last=late, late=late != final)
    agenda = arb.get("native_agenda")
    if "service_index" in arb:
        require(agenda and agenda["version"] == 1, "missing native ranking")
    return dict(action=final, winner=claim["question"], source=claim["source"], control=claim["control"],
                suppliers=suppliers, rank=digest(agenda) if agenda else None,
                votes=len(arb.get("ranking_ready", ())), issued=len(arb.get("served", ())))


def totals(rows):
    results = Counter()
    suppliers = defaultdict(Counter)
    for row in rows:
        results.update(actions=1, controls=int(row["control"]), native=int(bool(row["rank"])),
                       changed=int(any(d["early"] for d in row["suppliers"].values())),
                       paid_progress=row["progress"])
        for name, removed in row["suppliers"].items():
            suppliers[name].update(exposures=1, early=int(bool(removed["early"])),
                                   late=int(removed["late"]), question=int(bool(removed["question"])),
                                   unknown=int(removed["early"] is None), paid_progress=row["progress"])
    return dict(counts=results, suppliers=dict(suppliers))


def diagnostic_basis(public):
    """Locate the parent game's independent report; keep all raw reads on the selected attempt."""
    return public.parents[1]/"public" if public.parent.name == "transport-retry" else public


def rounds(public, build, *, official=False, observer=None):
    """Reopen immutable choices. Ordinary receipts, RESET and boundaries remain separate."""
    public_contract(public, build)
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    basis = diagnostic_basis(public)
    version, game = session["common_action_version"], basis.parent.name
    require(version in (56, 57) and (observer is not None) == (version == 57), "wrong signed dispatch contract")
    authority = AuthorityAudit(public) if version == 57 else None
    diagnostic = diagnostic_report_path(basis.parents[1])
    independent = CompareMenus(basis) if diagnostic.is_file() else None
    require(not official or independent, "missing independent round verification")
    service, evidence = Fairness(), Evidence()
    groups, events, resets, rows = confirmation_groups(session), {}, [], []
    prefix = digest([game])
    previous = None

    def visit(event, decision, check, prior, data):
        nonlocal prefix, previous
        ref = event["event_id"]
        cmd = list(action(event["action"]))
        require(ref not in events and event["before_ref"] == previous and data["game_id"] == game,
                "crossed receipt ancestry")
        if authority:
            authority.check(event, decision, prior)
        here = prefix
        prefix = digest([prefix, cmd, observation(data)])
        previous = ref
        events[ref] = event
        if not cmd[0]:
            resets.append(ref)
            if observer:
                observer.reset()
            return
        name = event["command_ref"]+".json"
        check_hash = read_public_file(public, "checks/"+name, digest=True)[0]
        checked_payment_seal(public, session, decision, event, event["dispatch"]["decision_sha256"], check_hash)
        require(check["event_ref"] == ref and decision["before_ref"] == event["before_ref"]
                and decision["command_id"] == event["command_ref"]
                and event["action"] == decision["action"] == check["action"], "different paid command")
        record_confirmation_group(groups, event, decision, check, lambda key: (events[key], None))
        arb = decision["task_arbitration"]
        if independent:
            independent.consume(event, decision, check)
        else:
            require(not arb.get("visual_continuations") and not arb.get("branch_continuations"),
                    "additional continuation evidence needed")
            service.consume(event, decision, check, evidence)
        exposed = expose(arb, event["action"])
        row = dict(**exposed, step=len(rows)+1, segment=len(resets), event=ref, prefix=here,
                   before=event["before_ref"], command=event["command_ref"], confirmation=source_group(groups, ref),
                   decision=event["dispatch"]["decision_sha256"], receipt=check_hash, response=event["response_blob"],
                   boundary=classify(prior, event, data), level=prior["levels_completed"],
                   progress=data["levels_completed"]-prior["levels_completed"])
        if observer:
            contract = decision.get("generated_route") or {}
            ticket = authority.read("learning/authority/issued", row["command"])
            scope = [w["version"] for w in ticket["witnesses"] if w["kind"] == 5]
            require(scope == ([contract["scope"]] if contract.get("reads") else []), "unbound permission")
            counts = defaultdict(Counter)
            opportunities(decision, prior["available_actions"], cmd, counts)
            row["menu"] = dict(counts)
            row["native"] = dict(session=ticket["session"], freeze=ticket["freeze"], review=ticket["review"],
                                 issue=ticket["issue"], decision=ticket["decision_sha256"],
                                 prediction=ticket["prediction_sha256"], scope=scope,
                                 request=event["request_sha256"], issued=digest(ticket), closure=authority.sequence)
            if contract.get("reads"):
                status = source_assessment(groups, ref, contract["reads"])
                row["native"]["training"] = status["source_status"]
            observer.consume(row, event, decision, check, prior, data)
        else:
            require("generated_route" not in decision and "generated_route" not in check
                    and "generated_route" not in exposed["suppliers"], "retrospective generated route")
        rows.append(row)

    paths = ordered_event_paths(public)
    with review_revision_headers(public):
        review = audit(public, partial=not official, on_receipt=visit,
                       event_limit=None if official else len(paths), revision_headers=True)
    require(review["game"] == game and review["version"] == version and review["through"] == len(paths)
            and len(events) == len(paths) == len(rows)+len(resets) and len(rows) == review["totals"]["actions"]
            and (not independent or independent.confirmed == events.keys()), "missing paid round")
    require(supervision(public)["implementation_commit"] == build, "changed producer")
    receipt = {}
    if authority:
        require(authority.ordinary == len(rows), "unowned dispatch")
        receipt = {"authority": authority.summary()}
    return dict(**receipt, game=game, version=version, build=build, diagnostic=file_digest(diagnostic) if independent else None,
                commitment=review["commitment_sha256"], peak=review["peak"], resets=resets, prefix=prefix,
                rows=rows, **totals(rows))


def history(root):
    """Older closed logs cannot establish a newer mechanism. Keep their run status."""
    manifest = json.loads((root/"manifest.json").read_bytes())
    status = json.loads((root/"status.json").read_bytes())
    games, seal = manifest["games"], manifest["launch"]
    require(len(set(games)) == len(games) == 25 and seal["games"] == games
            and seal["commit"] == manifest["verifier"]["commit"] and seal["budget"] == 50,
            "incomplete old comparison")
    print(json.dumps(dict(historical=True, formal=False, build=seal["commit"], complete=status["complete"],
                          manifest=sha256((root/"manifest.json").read_bytes()).hexdigest(), games=games)), flush=True)
    for game in games:
        parent = root/"captures"/game/game
        require(not (parent/"transport-retry").exists(), "ambiguous old comparison")
        result = rounds(parent/"public", seal["commit"])
        require(result["game"] == game and len(result["rows"]) == seal["budget"], "incomplete historical game")
        print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("historical", type=Path)
    history(parser.parse_args().historical)
