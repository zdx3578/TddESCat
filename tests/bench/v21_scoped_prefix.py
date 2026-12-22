"""Read sealed native records without dispatch. Legacy projections are labelled as such."""

import argparse
from collections import Counter
import json
from hashlib import sha256
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import (
    effect_declaration_rows, expand_effect_question_lists, ordered_event_paths, read_public_file,
)
from scripts.v14_public_validation import construction_proofs_by_dispatch
from scripts.v21_scoped_claims import checked_dispatch_uses, dispatch_uses, receipt_root, service_results


def inspect(public):
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    publication = construction_proofs_by_dispatch(public)
    previous = None
    seen = set()
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        response = public_response(public, event)
        check_command_binding(public, event, response["game_id"], previous=previous)
        if (event["sequence"] in seen or event["completion"] != "confirmed" or
                previous and previous[0]["event_id"] != event["before_ref"]):
            raise ValueError("Non-contiguous receipt chain")
        seen.add(event["sequence"])
        previous = event, response
        if event["action"]["id"] == 0:
            continue
        filename = event["command_ref"] + ".json"
        command = json.loads(read_public_file(public, Path("commands") / filename)[0])
        if not command.get("dispatch"):
            raise ValueError("A confirmed ordinary command has no sealed decision")
        decision = expand_effect_question_lists(
            public, json.loads(read_public_file(public, Path("decisions") / filename)[0]))
        typed = [q for q in effect_declaration_rows(public, decision)
                 if q.get("qualification_origin") and q.get("output_reads")]
        decision["effect_declarations"] = typed
        uses = checked_dispatch_uses(session, decision, event, publication)
        legacy = uses is None
        if legacy:
            uses = dispatch_uses(decision, publication=publication(event) if typed else None)
        raw = read_public_file(public, Path("checks") / filename)[0]
        check = json.loads(raw)
        if check["event_ref"] != event["event_id"]:
            raise ValueError("The verified action and its settlement differ")
        controls = {c["question"]: c for c in check.get("control_qualifications", ())}
        services = service_results(uses["services"], check["question_settlement"]["questions"],
                                   controls, check.get("control_components", ()), event["event_id"])
        yield dict(event=event["event_id"], root=receipt_root(event), check=sha256(raw).hexdigest(), results=services,
                   sequence=event["sequence"], before=event["before_ref"],
                   action=event["action"], response=event["response_blob"], seal=command["dispatch"],
                   legacy_projection=legacy, typed=len(typed), **uses)


def audit(public):
    rows = list(inspect(public))
    return dict(public=str(public), ordinary=len(rows),
                services=sum(len(r["services"]) for r in rows),
                queries=sum(c["queries"] for r in rows for c in r["services"]),
                constructed=sum(len(r["constructed"]) for r in rows),
                purposes=Counter(role for r in rows for row in r["services"] for role in row["roles"]),
                rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.public.resolve()):
        parser.error("Cannot modify a public capture")
    evidence = audit(args.public)
    with args.output.open("x") as stream:
        json.dump(evidence, stream, indent=2)
    print({k: v for k, v in evidence.items() if k != "rows"})
