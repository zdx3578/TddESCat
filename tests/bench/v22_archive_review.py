"""Reinspect a sealed V22 archive. No collector, solver launch or replacement closing seal."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from multiprocessing import get_context
from pathlib import Path
import traceback

from scripts import v22_health_review, v22_reflection, v22_review_timing, v22_window_archive
from scripts.v14_public_prefix import open_public_file, read_public_file
from scripts.v21_capture_identity import file_digest, verifier_identity
from scripts.v21_public25 import aggregate as aggregate_native, inspect_case
from scripts.v22_case_review import source_bytes
from scripts.v22_evidence_effects import verified_build, verify_attempt
from scripts.v22_health import require
from scripts.v22_receipts import aggregate, inspect


def _write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        stream.write("\n")


def _read(root, name):
    return json.loads(read_public_file(root, name)[0])


def _embedded_status(stream, rows, closing):
    """The V22 collector copies a two-space JSON object into both arrays, with different indentation."""
    status = sha256()
    copies = ((rows, b"  "), (closing, b"    "))
    for digest, indent in copies:
        digest.update(indent)
    tail = b""
    while chunk := stream.read(1 << 20):
        status.update(chunk)
        body = tail + chunk
        tail, body = body[-2:], body[:-2]
        for digest, indent in copies:
            digest.update(body.replace(b"\n", b"\n" + indent))
    require(tail == b"}\n", "truncated original status")
    for digest, _ in copies:
        digest.update(b"}")
    return status.hexdigest()


def _publication(root, seal):
    """Check both original wire digests without holding the batch in memory."""
    opening = read_public_file(root, "captures/collection-start.json")[0]
    require(opening.endswith(b"\n") and json.loads(opening) == seal, "different archive launch")
    rows = sha256(b"[\n")
    closing = sha256(b'{\n  "ending": ' + opening[:-1].replace(b"\n", b"\n  ") + b',\n  "rows": [\n')
    statuses = {}
    for index, game in enumerate(seal["games"]):
        require(game not in statuses and game and Path(game).name == game, "invalid archived game")
        if index:
            rows.update(b",\n")
            closing.update(b",\n")
        with open_public_file(root, f"checks/{game}/status.json") as (stream, _):
            statuses[game] = _embedded_status(stream, rows, closing)
    rows.update(b"\n]\n")
    closing.update(b"\n  ]\n}\n")
    require(rows.hexdigest() == read_public_file(root, "checks/collection.json", digest=True)[0]
            and closing.hexdigest() == read_public_file(root, "captures/collection-end.json", digest=True)[0],
            "original archive rows, closing seal or order changed")
    return dict(collection=rows.hexdigest(), closing=closing.hexdigest(), statuses=statuses)


def _opening(root):
    manifest = _read(root, "manifest.json")
    seal, config = manifest["launch"], manifest["config"]
    issued = _read(root, "checks/manifest.json")
    workers = issued.pop("workers")
    require(manifest["stage"] in ("public50", "public300") and seal == issued
            and type(workers) is int and workers > 0 and len(set(seal["games"])) == len(seal["games"]) == 25
            and seal["budget"] == config["stages"][manifest["stage"]], "incomplete archive launch")
    verified_build(manifest, seal)
    return manifest, _publication(root, seal)


def _selection(games, selected):
    if not selected:
        return games
    chosen = set(selected)
    require(len(chosen) == len(selected) and chosen <= set(games), "unknown or repeated archive game")
    return [g for g in games if g in chosen]


def _source(root, game, digest, seal):
    from scripts.v22_collection_io import read_health, referenced

    raw = read_public_file(root, f"checks/{game}/status.json")[0]
    require(sha256(raw).hexdigest() == digest, "changed archived status")
    row = json.loads(raw)
    choice = row["original"]["selected"]
    case = root / "captures" / game
    public = case / game / ("" if choice == "initial" else "transport-retry") / "public"
    require(choice in ("initial", "transport-retry") and row["game"] == game and row["status"] == "audited"
            and row["commit"] == seal["commit"] and row["budget"] == seal["budget"]
            and Path(row["capture"]) == case and public == Path(row["public"]) == public.resolve(strict=True),
            "foreign, unrecorded or unsuccessful original collection")
    if "health_reference" in row or (referenced(seal) and "receipt_error" not in row):
        read_health(root, row, seal)
    recorded = {k: row[k] for k in ("game", "original", "capture", "public", "status", "commit", "budget",
                                     "stages", "category_measurements")}
    if "window_archive" in row:
        recorded["window_archive"] = row["window_archive"]
    return recorded, [k for k in ("receipt_error", "reflection_error") if k in row]


def _native(root, out, row, seal):
    """Re-open the separate native census, even if the original batch omitted this game."""
    game = row["game"]
    v22_window_archive.verify(root / "checks" / game, seal, row)
    census = inspect_case(Path(row["capture"]), game)
    require(census["commit"] == seal["commit"] and census["diagnostic"]["budget"] == seal["budget"],
            "foreign native census")
    _write(out / "native.json", census)
    return {k: census[k] for k in ("actions", "resets", "peak", "win")}


def _review(work):
    root, dest, seal, config, game, digest = work
    out = dest / game
    out.mkdir()
    try:
        row, previous = _source(root, game, digest, seal)
        public = Path(row["public"])
        native = _native(root, out, row, seal)
        timing = v22_review_timing.ReviewTimes()
        review = v22_health_review.Review(public, config["stages"]["diagnosis"])
        from scripts.v22_phase_contract import availability_for_launch, contract_for_launch, projection_for_launch
        detail = inspect(public, out / "receipts", require_projections=True, require_native=True,
                         strict_regions=contract_for_launch(seal), strict_projection=projection_for_launch(seal),
                         strict_availability=availability_for_launch(seal),
                         health_review=review, review_times=timing)
        measured = row["category_measurements"]
        require(detail["game"] == game and detail["protocol"] == config["solver_protocol"]
                and all(detail[k] == native[k] for k in ("actions", "resets", "peak"))
                and measured["actions"] == detail["actions"]
                and measured["events"] == detail["actions"] + detail["resets"], "different archived action count")
        health = review.finish(detail)
        _write(out / "health.json", health)
        attempts = verify_attempt(root, dict(row, receipts=detail), seal, report=health["evidence"])
        require(all(a["traced_actions"] == a["charged_actions"] and not a["unconfirmed"]
                    and a["selected"] == a["complete"] for a in attempts), "incomplete archived attempt")
        reflection = v22_reflection.review(public, root / "checks" / game, seal, detail, out / "reflection.json",
                                            health=health)
        feedback = _read(out, "reflection.json").get("feedback_effects")
        times = v22_review_timing.measure(public, health["evidence"], health["chain"], timing.markers,
                                          feedback=feedback)
        _write(out / "review-latency.json", times)
        result = dict(game=game, public=str(public), original_errors=previous, attempts=attempts, native=native,
                      native_sha256=file_digest(out / "native.json"),
                      review_latency=file_digest(out / "review-latency.json"), reflection=reflection)
    except Exception:
        result = dict(game=game, error=traceback.format_exc())
    _write(out / "archive-result.json", result)
    print(game, result.get("error", "").splitlines()[-1:] or result["reflection"]["status"], flush=True)
    return result


def _check_charges(census, attempts):
    selected, previous = attempts[-1], attempts[:-1]
    diagnostic = census["diagnostic"]
    require(selected["selected"] is True and not any(a["selected"] for a in previous)
            and selected["attempt"] == diagnostic["attempt"]
            and selected["charged_actions"] == census["actions"] and selected["resets"] == census["resets"]
            and sum(a["charged_actions"] for a in previous) == diagnostic["earlier_charges"],
            "native and selected archive charges disagree")


def _estimate(work):
    """Schedule long replays first using file sizes only. The published order remains unchanged."""
    root, _, _, _, game, _ = work
    return source_bytes(root / "captures", game)


def _summarize(dest, results):
    rows, services, reports = [], set(), {}
    for item in results:
        for attempt in item["attempts"]:
            key = tuple(attempt["service"])
            require(key not in services, "repeated original native service")
            services.add(key)
        directory = dest / item["game"]
        require(file_digest(directory / "native.json") == item["native_sha256"], "altered native census")
        census = _read(directory, "native.json")
        _check_charges(census, item["attempts"])
        reports[item["game"]] = census
        detail = _read(directory, "receipts/summary.json")
        detail["by_action"] = {int(k): v for k, v in detail["by_action"].items()}
        rows.append(dict(item, receipts=detail, health=_read(directory, "health.json")))
    receipts = aggregate([r["receipts"] for r in rows])
    windows = v22_reflection.aggregate([r["reflection"] for r in rows])
    census = aggregate_native([r["game"] for r in rows], reports, [], {})
    require(census["complete"] and census["verified"] == receipts["games"]
            and census["peak_levels"] == receipts["peak_levels"]
            and census["actions"] == windows["counts"]["actions"] == receipts["actions"]
            and census["windows"] == windows["counts"]["windows"]
            and not windows["statuses"].get("violated")
            and not windows["counts"]["missing_windows"] and not windows["counts"]["terminal_pending"],
            "unresolved archive review")
    _write(dest / "archive-latency.json", v22_review_timing.batch(dest, rows))
    _write(dest / "archive-health.json", v22_health_review.batch_health(rows, formal=True))
    totals = {k: census[k] for k in ("verified", "charged_actions", "actions", "earlier_charges", "retry_games",
                                     "resets", "windows", "peak_levels", "wins")}
    return dict(receipts=receipts, windows=windows, census=totals, native={r["game"]: r["native"] for r in rows})


def run(root, destination, *, games=(), jobs=1):
    root, destination = Path(root).resolve(strict=True), Path(destination).resolve()
    require(not destination.is_relative_to(root) and not root.is_relative_to(destination)
            and not destination.exists() and type(jobs) is int and jobs > 0, "use a fresh output outside the archive")
    manifest, source = _opening(root)
    seal = manifest["launch"]
    selected = _selection(seal["games"], games)
    reviewer = verifier_identity()
    destination.mkdir(parents=True)
    request = dict(scope="archive_reinspection_only", formal_acceptance=False, archive=str(root),
                   archived_commit=seal["commit"], original_publication=source, reviewer=reviewer, games=selected)
    _write(destination / "archive-inputs.json", request)
    tasks = [(root, destination, seal, manifest["config"], game, source["statuses"][game]) for game in selected]
    if jobs == 1:
        results = list(map(_review, tasks))
    else:
        with ProcessPoolExecutor(max_workers=min(jobs, len(tasks)), mp_context=get_context("spawn")) as pool:
            scheduled = sorted(tasks, key=_estimate, reverse=True)
            completed = {row["game"]: row for row in pool.map(_review, scheduled)}
            results = [completed[game] for game in selected]
    require(all("error" not in row for row in results), "archive diagnostic failed, see individual archive-result.json")
    summary = _summarize(destination, results)
    require(verifier_identity() == reviewer and _opening(root) == (manifest, source), "archive or reviewer changed")
    _write(destination / "archive-review.json", dict(request, **summary))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--game", action="append", help="exact archived game identifier, repeatable")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    run(args.archive, args.output, games=args.game, jobs=args.jobs)
