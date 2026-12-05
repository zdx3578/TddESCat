"""Build the per-edge evidence register from the pinned V14 design and public receipts."""

import argparse
from collections import Counter
from functools import cache
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote


REPO = Path(__file__).resolve().parents[1]
GRAPH = "docs/changelog/2026-12-04-统一认知架构全景脑图/graph-data.json"
ORIGINAL = "59f6d1eeb2820c8a396f2c214b47140ebfd84d9e"
DESIGN = "c9f5aedaa3f4d5703222038bdbf920018c69ea4c"
REVIEW = "ae8e9e5af4014a6d7e47dd5975172bb8eb71233a"
REVIEWED_SOURCE = "393034b21c5cbfbdeeec9d1dce5b751a3508fc3b"
IMPLEMENTATION = "70be30282e6bf04ce65f2444326bf62d432c83fb"
REVIEW_DIR = "docs/changelog/2026-12-04-全景脑图语义与实现审查"
CONTROL = "scripts/v14_effect_control_evidence.py"
CHECK = "scripts/v14_public_validation.py"
RECEIPTS = "julia/TddESCat/src/Evidence.jl"
PUBLIC_API = "julia/TddESCat/src/PublicAPI.jl"
ARCHIVE_CHECK = "scripts/check_v13_process.py"
CURRENT = {
    967: (CHECK, "def checked_typed_control_validations("),
    968: (CONTROL, "    def register_construction("),
    969: (CHECK, "def checked_typed_control_source("),
    970: (CHECK, "def checked_typed_control_validations("),
    971: (CONTROL, "    def live_tokens("),
    972: (CONTROL, "    def observe("),
    973: (CONTROL, "    def retire("),
    1117: (RECEIPTS, "function reset!("),
    1120: (RECEIPTS, "function reset!("),
    1121: (RECEIPTS, "function decode_receipt("),
    1122: (PUBLIC_API, "function validate_response("),
    1123: (PUBLIC_API, "function validate_response("),
    1124: (PUBLIC_API, "function validate_response("),
    1125: (RECEIPTS, "function submit_action!("),
    1126: (RECEIPTS, "function finalize_receipt("),
    1127: (ARCHIVE_CHECK, "def check_command_binding("),
    1132: (RECEIPTS, "function reset!("),
    1133: (RECEIPTS, "function decode_receipt("),
    1153: (CHECK, "def checked_query_contracts("),
    1217: (CHECK, "    def check(self, event, decision, check, reads, verified, groups,"),
    1257: (CHECK, "def checked_open_query_recomputations("),
    1270: (CONTROL, "    def observe("),
    1281: (CHECK, "    def checked_choice_use("),
    1288: (CHECK, "    def recheck_choices("),
    1289: (CHECK, "def audit_game("),
}


@cache
def revision_text(commit, path):
    return subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=REPO).decode()


@cache
def revision_lines(commit, path):
    return revision_text(commit, path).splitlines()


def location(url, commit):
    prefix = f"https://github.com/zdx3578/TddESCat/blob/{commit}/"
    if not url.startswith(prefix):
        raise ValueError(f"Unexpected source revision in {url}")
    path, _, line = unquote(url[len(prefix):]).rpartition("#L")
    if not path or not line.isdecimal() or not 1 <= int(line) <= len(revision_lines(commit, path)):
        raise ValueError(f"Missing original line in {url}")
    return path, int(line)


def source_anchor(number):
    path, symbol = CURRENT[number]
    matches = [i for i, text in enumerate(revision_lines(IMPLEMENTATION, path), 1)
               if text.startswith(symbol)]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous implementation anchor for relation {number}: {symbol}")
    return dict(path=path, line=matches[0], symbol=symbol.strip())


def original_rows():
    original = json.loads(revision_text(ORIGINAL, GRAPH))["edges"]
    design = json.loads(revision_text(DESIGN, GRAPH))["edges"]
    if len(original) != 1322 or len(design) < len(original):
        raise ValueError("The original evidence denominator changed")
    for number, edge in enumerate(original, 1):
        revised = design[number - 1]
        if any(edge[k] != revised[k] for k in ("from", "to", "kind")):
            raise ValueError(f"Relation {number} changed identity between the two revisions")
        path, line = location(revised["auditReference"]["url"], REVIEW)
        if not path.startswith(REVIEW_DIR + "/"):
            raise ValueError(f"Relation {number} references a different review")
        row = revision_lines(REVIEW, path)[line - 1]
        if not row.startswith(f"| [{number}]("):
            raise ValueError(f"The pinned review row does not match relation {number}")
        sources = [dict(path=source[0], line=source[1]) for source in
                   (location(url, REVIEWED_SOURCE) for url in re.findall(
                       rf"https://github\.com/zdx3578/TddESCat/blob/{REVIEWED_SOURCE}/[^)\s]+", row))]
        record = dict(number=number, source=edge["from"], target=edge["to"], kind=edge["kind"],
                      review=dict(path=path, line=line))
        if sources:
            record["historical_source"] = sources
        if number in CURRENT:
            record["current_source"] = source_anchor(number)
        yield record


def archived_boundary(public):
    from scripts.check_v13_process import public_response
    from scripts.v14_public_prefix import read_public_file
    from scripts.v14_public_validation import audit_game

    def read_event(ref):
        return json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])

    archive = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[-1]))
    if not archive:
        raise ValueError("Missing original public archive")
    first = read_event(archive[0].stem)
    game = first["version_refs"]["game"]
    report = audit_game(public, game)
    hashes = report["receipt_hashes"]
    response = public_response(public, first)
    if first["before_ref"] is not None or first["action"]["id"] != 0 or response["levels_completed"] != 0:
        raise ValueError("Archive does not start at its original initial public observation")
    initial = dict(hashes[0], action=first["action"], before=None, state=response["state"],
                   levels_completed=response["levels_completed"], available_actions=response["available_actions"],
                   frame_shapes=first["frame_shapes"])
    witnesses = {
        1117: ["initial", "response_sha256"], 1120: ["initial", "command", "request_sha256"],
        1121: ["initial", "response_sha256", "frame_shapes", "state", "levels_completed", "available_actions"],
        1122: ["initial", "response_sha256", "frame_shapes"], 1123: ["initial", "state", "levels_completed"],
        1124: ["initial", "available_actions"], 1126: ["initial", "event", "descriptor_sha256", "response_sha256"],
        1127: ["initial", "event", "before", "action", "command"],
        1132: ["initial", "command", "request_sha256"], 1133: ["initial", "response_sha256", "available_actions"],
    }
    archive_evidence = dict(game=game, initial=initial, ordinary_actions=report["ordinary_actions"],
                            closure=(report["cognitive_closure"] or {}).get("counts"))
    for a, b in zip(hashes, hashes[1:]):
        prior, later = read_event(a["event"]), read_event(b["event"])
        if prior["action"]["id"] and later["action"]["id"]:
            previous = public_response(public, prior)
            archive_evidence["continuation"] = dict(receipt=a, later=b, before=later["before_ref"],
                                                     available_actions=previous["available_actions"], action=later["action"])
            witnesses[1125] = ["continuation", "receipt", "before", "available_actions", "action"]
            break
    return archive_evidence, witnesses


def main():
    from tddesc_tools.public_run import atomic_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--public", type=Path, help="Read an existing original session archive")
    args = parser.parse_args()
    rows = list(original_rows())
    archive, witnesses = (None, {}) if args.public is None else archived_boundary(args.public)
    for row in rows:
        if row["number"] in witnesses:
            row["archive_readback"] = witnesses[row["number"]]
    counts = dict(original=len(rows), design_additions=len(json.loads(revision_text(DESIGN, GRAPH))["edges"]) - len(rows),
                  by_kind=dict(Counter(r["kind"] for r in rows)),
                  historical_source=sum("historical_source" in r for r in rows),
                  current_source=sum("current_source" in r for r in rows),
                  without_source=sum("historical_source" not in r and "current_source" not in r for r in rows),
                  archive_readback=len(witnesses))
    if counts["historical_source"] != 205:
        raise ValueError("The pinned static source count changed")
    report = dict(original=ORIGINAL, design=DESIGN, review=REVIEW, reviewed_source=REVIEWED_SOURCE,
                  implementation=IMPLEMENTATION, counts=counts, archive=archive, relations=rows)
    atomic_json(args.output, report)
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
