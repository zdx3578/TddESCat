"""Verify the original issue basis independently for a single compared stage."""
import re

from scripts.v21_capture_identity import original_case, require_original
from scripts.v22_capabilities import stage
from scripts.v22_collection_io import CollectionPublication, streamed, verify_health_references
from scripts.v22_forks import file_digest, read, timeline
from scripts.v22_operational import require
from scripts.v22_paid_chain import selected_capture
from scripts.v22_phase_contract import availability_for_launch, contract_for_launch, projection_for_launch, public_reader_contracts
from scripts.v22_receipts import receipt_evidence
from tests.bench.v22_dispatch_audit import Deliveries
from tests.bench.v22_dispatch_rounds import rounds


def coverage(manifest, build, games, *, preview):
    launch = manifest["launch"]
    roster, budget = manifest["games"], launch["budget"]
    require(re.fullmatch("[0-9a-f]{40}", build) and build == manifest["verifier"]["commit"] == launch["commit"]
            and manifest["verifier"]["dirty"] is False and budget in (50, 300)
            and manifest["stage"] == "public"+str(budget)
            and manifest["source_sha256"] == launch["launch_build"]["source_sha256"]
            and launch["games"] == roster and len(roster) == len(set(roster)) == 25 and games
            and len(games) == len(set(games)) and set(games) <= set(roster)
            and (preview or roster == games), "missing or different source, budget or population")
    return budget


def complete_rows(rows, saved):
    """Bind the executed command and progress to every independently reviewed payment."""
    fields = ("step", "command", "action", "event", "prefix", "before", "source", "decision")
    for row, original in zip(rows, saved, strict=True):
        require(all(row[k] == original[k] for k in fields)
                and original["progress"] == [row["level"], row["level"]+row["progress"]]
                and row.get("request", {}).get("pair_id") == original.get("generated_route", {}).get("pair"),
                "changed public command, progress, or pre-action contrast")


def screen(root, build, *, preview):
    manifest = read(root/"manifest.json")
    launch = manifest["launch"]
    members, seal = {}, None
    if preview:
        games = sorted(p.name for p in (root/"captures").iterdir() if p.is_dir() and (p/p.name).is_dir())
    else:
        seal, status = stage(root)
        if streamed(launch):
            rows = [read(root/"checks"/game/"status.json") for game in launch["games"]]
            published = CollectionPublication(root, launch, rows)
            finished = published.closing(root/"captures", launch)
            batch = published.read_batch()
        else:
            finished = read(root/"captures/collection-end.json")
            rows = finished["rows"]
            batch = read(root/"checks/batch/summary.json")
            require(read(root/"checks/collection.json") == rows, "changed collection publication")
        verify_health_references(root, rows, launch)
        games = [r["game"] for r in rows]
        require(seal["build"] == build and finished["ending"] == read(root/"captures/collection-start.json")
                == batch["launch_identity"] == launch and batch["complete"] is True
                and status["summary"]["games"] == len(games)
                and status["summary"]["planned_actions"] == len(games)*launch["budget"],
                "unfinished official stage or different launch")
        members = {r["game"]: r for r in rows}
    budget = coverage(manifest, build, games, preview=preview)
    stamp = dict(build=build, manifest=file_digest(root/"manifest.json"), stage=manifest["stage"],
                 formal=not preview, games=games, budget=budget, approval=seal,
                 regions=contract_for_launch(launch), projection=projection_for_launch(launch))
    if availability_for_launch(launch):
        stamp["availability"] = True
    return stamp, launch, members


def paid_case(root, source, launch, members, game, *, load_history):
    directory = root/"checks"/game/"receipts"
    formal, build = source["formal"], source["build"]
    public = selected_capture(root/"captures", directory, game, preview=not formal)
    switches = public_reader_contracts(public, build)
    require(switches == (source["regions"], source["projection"], source.get("availability", False)), "inconsistent solver issue")
    if formal:
        member = members[game]
        current = original_case(root/"captures"/game, game, launch)
        require_original(current, game, source["budget"], member)
        receipts = member["receipts"]
        require(current == member["original"] and read(directory.parent/"status.json") == member
                and member["public"] == str(public)
                and read(directory/"summary.json") == receipts and receipts["partial"] is False
                and receipts["receipt_evidence"] == receipt_evidence(directory), "changed original receipt identity")
    observer = Deliveries(*switches)
    result = rounds(public, build, official=formal, observer=observer)
    plans = observer.routes.scheduled
    require(result["game"] == game and 0 < len(result["rows"]) <= source["budget"], "missing original action")
    if formal:
        require(receipts["game"] == game and receipts["commitments"] == result["commitment"]
                and receipts["actions"] == len(result["rows"]) == receipts["authority"]["actions"]
                and receipts["authority"] == result["authority"] and receipts["last_prefix"] == result["prefix"]
                and read(directory/"generated-plans.json") == plans, "incomplete dispatch history")
        complete_rows(result["rows"], read(directory/"steps.json"))
    history = timeline(public, game) if load_history else None
    return public, (result, history, plans), observer.schedule


def preview_cases(root, build):
    source, launch, members = screen(root, build, preview=True)
    jobs, scopes = {}, {}
    for game in source["games"]:
        _, jobs[game], scopes[game] = paid_case(root, source, launch, members, game, load_history=True)
    return source, jobs, scopes
