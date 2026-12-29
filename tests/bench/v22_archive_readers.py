"""Reopen original or restored Public25 files and compare Julia's ordered receipt projection."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

from scripts import v14_public_prefix as prefix
from scripts.check_v13_process import check_command_binding


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def projected(public):
    """Read each action in sequence. Recompute checks and compare all query and revision identities."""
    session = json.loads(prefix.read_public_file(public, "learning/session.json")[0])
    paid = []
    previous = None
    for path in prefix.ordered_event_paths(public):
        event = json.loads(prefix.read_public_file(public, path.relative_to(public))[0])
        prefix.check_event_names(event)
        require(path.stem == event["event_id"] and event["before_ref"] == previous, "Broken receipt chain")
        previous = event["event_id"]
        command = event["command_ref"]
        name = command + ".json"
        sent = json.loads(prefix.read_public_file(public, "commands/"+name)[0])
        prefix.confirmed_public_response(public, event, sent)
        reopen = check_command_binding(public, event, event["version_refs"]["game"], reopen=True)
        if not event["action"]["id"]:
            continue
        decision, _, key = reopen(public, event, prediction=True)
        raw, _ = prefix.read_public_file(public, "checks/"+name)
        digest = sha256(raw).hexdigest()
        prefix.checked_payment_seal(public, session, decision, event, key, digest)
        check = prefix.read_public_check(public, name, raw=raw, revision_headers=True)
        require(check["event_ref"] == previous, "Changed check identity")
        queries = [row["query_ref"] for row in decision.get("effect_declarations", ())]
        require(queries == [row["query_ref"] for row in check.get("effect_query_checks", ())],
                "Changed query order")
        revisions = check.get("revisions", ())
        lineage = "".join(row[field] for row in revisions for field in ("parent_semantics", "replacement_semantics"))
        paid.append(dict(command=command, decision=key, prediction=event["dispatch"]["prediction_sha256"],
                         check=digest, declarations=len(queries), queries=sha256("".join(queries).encode()).hexdigest(),
                         revisions=len(revisions), lineage=sha256(lineage.encode()).hexdigest()))
    require(paid, "Missing paid actions")
    prefix.checked_payment_index(public, session, [r["command"] for r in paid])
    return dict(paid=paid, formal_acceptance=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("julia_report", type=Path)
    args = parser.parse_args()
    report = projected(args.public)
    expected = json.loads(args.julia_report.read_bytes())
    require(json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True), "Julia projection differs")
    print(json.dumps(report, sort_keys=True))
