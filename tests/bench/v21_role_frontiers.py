"""Rebuild historical frontier forecasts from ordered public pixels and grouped receipts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths
from scripts.v21_order_knowledge import _confirmation
from scripts.v21_order_transfer import family, next_record, require
from scripts.v21_role_frontiers import FrontierAudit, reads
from scripts.v21_scoped_claims import digest


def verify(spec, stream):
    inputs = Path(spec).read_bytes()
    plan = json.loads(inputs)
    require(next_record(stream, "inputs") == dict(kind="inputs", spec=sha256(inputs).hexdigest()), "wrong split")
    pins = json.loads((Path(__file__).parents[2] / "config/official-public25-sources.json").read_bytes())
    families = set()
    records = {}
    for public in map(Path, plan["targets"]):
        src = json.loads((public / "arc-source.json").read_bytes())
        game = src["game_id"]
        pin = pins["games"][game]
        require(src["catalog_sha256"] == pins["catalog_sha256"] and src["metadata_sha256"] == pin["metadata_sha256"]
                and src["game_source_sha256"] == pin["source_sha256"] and src["environment"] == "official_offline_http"
                and family(game) not in families, "repeated or changed game")
        families.add(family(game))

        def compare(kind, payload, sequence):
            wanted = dict(kind=kind, game=game, payload=payload)
            incoming = next_record(stream, kind)
            require(digest(incoming) == digest(wanted), f"changed frontier {kind} in {game} at {sequence}")

        compare("game", dict(limit=plan["limit"]), 0)
        previous = None
        reader = FrontierAudit()
        paid, by_mode = [], Counter()
        for f in ordered_event_paths(public):
            event = json.loads(f.read_bytes())
            n = event["sequence"]
            if n > plan["limit"]:
                break
            action, before = event["action"], event["before_ref"]
            if action["id"]:
                require(previous and before == previous[0]["event_id"], "frontier predecessor changed")
                prior = previous[1]
                contract = reader.predict(prior, before, action)
                compare("before", dict(before=before, action=action, fronts=contract, reads=reads(contract)), n)
            check_command_binding(public, event, game, previous=previous)
            response = public_response(public, event)
            if action["id"]:
                group = _confirmation(public, event)
                result = reader.settle(contract, prior, response, event, group)
                compare("after", dict(event=event["event_id"], paid=result), n)
                for prediction, outcome in zip((contract or {}).get("readings", []), result["answers"], strict=True):
                    mode = outcome["mode"]
                    by_mode[mode+"_"+outcome["result"]] += 1
                    proof = prediction["proof"]
                    paid.append(dict(sequence=n, action=action, mode=mode, reader=prediction["reader"],
                                     source=proof["sequence"] if proof else None, definition=prediction["definition"],
                                     previous=contract["previous"], group=group, event=event["event_id"],
                                     result=outcome["result"], independence=outcome["independence"],
                                     profile=prediction["profile"], check=outcome["check"]))
            previous = event, response
        records[game] = dict(stats=reader.stats, by_mode=by_mode, rows=paid)
    require(next(stream, None) is None, "unrequested frontier")
    return records


if __name__ == "__main__":
    with Path(sys.argv[1]).open() as stream:
        print(json.dumps(verify(sys.argv[2], stream), sort_keys=True))
