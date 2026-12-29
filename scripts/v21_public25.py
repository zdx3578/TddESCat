"""Audit a batch of V21 native bounded diagnostics. Never count it as an unlimited campaign."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tomllib
import zlib

from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v18_public_pair import remaining_budget, selected_public
from scripts.v20_target_audit import load, require
from scripts.v21_native_report import summarize, totals
from scripts.v21_capture_identity import SUITE, original_case, require_original, verifier_identity
from scripts import v22_window_archive as windows
from scripts.v22_case_review import review_cases
from scripts.v22_collection_io import CollectionPublication, save_large


REVIEW_ERRORS = (AssertionError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError,
                 EOFError, zlib.error)


def check_census(row):
    """The discarded attempt consumes budget but contributes no paired observations."""
    diag = row["diagnostic"]
    earlier, actions = diag["earlier_charges"], row["actions"]
    remaining = remaining_budget(diag["budget"], earlier, actions)
    require(diag["attempt"] in ("initial", "transport-retry")
            and (diag["attempt"] == "transport-retry" or earlier == 0)
            and type(diag["remaining_budget"]) is int and diag["remaining_budget"] == remaining,
            "Inconsistent retry budget")
    require(row["win"] is (row["state"] == "WIN")
            and (not row["win"] or row["scorecard_sha256"] and row["levels"] == row["target_levels"]),
            "Inconsistent victory evidence")
    require(actions == sum(row["patterns"].values()) == sum(row["action_counts"].values()) == sum(row["contrasts"].values())
            and (actions == remaining or row["win"]), "Incomplete action census")


def inspect_case(directory, game):
    identity = load(directory / "identity.json")
    require(identity["game"] == game, "Diagnostic belongs to another game")
    environment = read_diagnostic_report(directory)["environment_run"]
    require(isinstance(environment, dict), "Missing completed native environment run")
    public = selected_public(directory, identity, environment)
    report = summarize(public, diagnostic=directory)
    require(report["game"] == game and not report["frozen"] and report["replay"] is True
            and report["diagnostic"]["unverified_questions"] == 0, "Incomplete ordinary learning evidence")
    require(environment["state"] == report["state"] and environment["scorecard_win"] is report["win"]
            and environment["scorecard_sha256"] == report["scorecard_sha256"]
            and environment["levels"] == report["levels"] and environment["target"] == report["target_levels"]
            and environment["peak_levels"] == report["peak"] and environment["resets"] == report["resets"],
            "Environment result differs from the original public receipts")
    check_census(report)
    report["template"] = identity["agent_template"]
    report["launch_build"] = sha256(json.dumps(identity["launch_build"], sort_keys=True).encode()).hexdigest()
    report["overrides"] = identity.get("diagnostic_overrides", {})
    return report


def aggregate(games, reports, missing, errors, unsealed=()):
    require(len(set(games)) == len(games) == len(reports) + len(missing) + len(errors) + len(unsealed)
            and set(games) == set(reports) | set(missing) | set(errors) | set(unsealed),
            "Duplicate or missing game identity")
    builds = set()
    for game, row in reports.items():
        require(game == row["game"], "Wrong game identity")
        check_census(row)
        builds.add((row["commit"], row["build"], row["launch_build"], row["template"], json.dumps(row["overrides"], sort_keys=True),
                    row["diagnostic"]["budget"]))
    require(len(builds) <= 1, "Cannot pool builds, templates, overrides or budgets")
    summary = dict(scope="bounded_diagnostics", required=len(games), verified=len(reports),
                   missing=missing, unsealed=unsealed, errors=errors, complete=len(reports) == len(games))
    if not reports:
        return summary
    rows = list(reports.values())
    commit, build, launch_build, template, overrides, budget = builds.pop()
    actions = sum(r["actions"] for r in rows)
    earlier = sum(r["diagnostic"]["earlier_charges"] for r in rows)
    summary.update(commit=commit, build=build, launch_build=launch_build, template=template, overrides=json.loads(overrides),
                   budget=budget, actions=actions, windows=sum(len(r["windows"]) for r in rows),
                   retry_games=sum(r["diagnostic"]["attempt"] == "transport-retry" for r in rows),
                   earlier_charges=earlier, charged_actions=actions + earlier, resets=sum(r["resets"] for r in rows),
                   peak_levels=sum(r["peak"] for r in rows), wins=sum(r["win"] for r in rows),
                   producers=sum(r["producers"] for r in rows),
                   **{key: totals(rows, key) for key in ("patterns", "visual", "contrasts", "residuals", "effects",
                                                       "bindings", "blockers", "changes",
                                                       "requests", "action_counts", "menu_opportunities")})
    summary["control"] = {key: sum(r["control"].get(key, 0) for r in rows)
                          for key in ("admitted", "reencounter", "active_reencounters", "ready_reencounters",
                                      "eligible_reencounters", "independently_refuted", "unread_adoptions",
                                      "confirmed_reencounters", "grants_without_reencounter", "selected_adoptions",
                                      "independently_supported", "total_withdrawals")}
    summary["queries"] = {key: sum(r["queried"][key] for r in rows)
                          for key in ("actions", "proposals", "selected", "changed")}
    summary["parameter_coverage"] = {
        key: {name: sum(r["domains"][key][name] for r in rows)
              for name in ("menus", "parameter_opportunities", "offered_menus", "ready_menus", "paid",
                           "distinct_commands", "isolation_violations")}
        for key in map(str, range(1, 8))}
    summary["games"] = {
        game: {k: r[k] for k in ("actions", "resets", "state", "levels", "target_levels", "peak", "win",
                                "scorecard_sha256", "diagnostic", "config", "patterns", "classes",
                                "visual", "contrasts", "residuals", "effects", "producers",
                                "bindings", "action_counts", "unique_clicks", "blockers", "requests",
                                "changes", "queried", "control", "control_offers", "windows")}
        for game, r in reports.items()}
    return summary


def _review_native(work):
    game, case, output, archive = work
    try:
        if archive is not None:
            seal, original = archive
            windows.verify(case.parent.parent/"checks"/game, seal, original)
        report = inspect_case(case, game)
    except REVIEW_ERRORS as exc:
        return dict(game=game, error=f"{type(exc).__name__}: {exc}")
    (output / f"{game}.json").write_text(json.dumps(report, indent=2) + "\n")
    return dict(game=game, report=report)


def batch(directory, output, *, jobs=1, publication=None):
    games = tomllib.loads(SUITE.read_text())["game_ids"]
    require(len(games) == len(set(games)) == 25, "Invalid official Public25 suite")
    require(not output.resolve().is_relative_to(directory.resolve()), "Keep reports outside the captures")
    output.mkdir(parents=True, exist_ok=False)
    reviewer = verifier_identity()
    start, finish = directory / "collection-start.json", directory / "collection-end.json"
    sealed = start.exists() or finish.exists()
    require(publication is None or sealed and isinstance(publication, CollectionPublication),
            "Unbound live publication")
    if sealed:
        require(start.is_file() and finish.is_file(), "Incomplete collection seal")
        seal = load(start)
        closing = publication.closing(directory, seal) if publication is not None else load(finish)
        require(seal == closing["ending"] and seal["scope"] == "bounded_diagnostics" and seal["games"] == games
                and [r["game"] for r in closing["rows"]] == games, "Different collection identities")
        status = {r["game"]: r for r in closing["rows"]}
    reports, errors, missing, unsealed = {}, {}, [], []
    originals, work = {}, []
    for game in games:
        case = directory / game
        if not case.exists():
            missing.append(game)
            continue
        if not diagnostic_report_path(case).is_file():
            unsealed.append(game)
            continue
        try:
            archive = None
            if sealed:
                original = original_case(case, game, seal)
                originals[game] = dict(original=original, stages=status[game]["stages"])
                require_original(original, game, seal["budget"], status[game])
                if windows.report_name(seal) == windows.ARCHIVE:
                    archive = (seal, {k: status[game][k] for k in ("game", "capture", "original", "window_archive")})
            work.append((game, case, output, archive))
        except REVIEW_ERRORS as exc:
            errors[game] = f"{type(exc).__name__}: {exc}"
            print(game, errors[game], flush=True)
    for result in review_cases(directory, work, _review_native, jobs, output / "native-review.json"):
        game = result["game"]
        if "error" in result:
            errors[game] = result["error"]
            print(game, errors[game], flush=True)
            continue
        report = result["report"]
        reports[game] = report
        print(game, report["actions"], report["patterns"], flush=True)
    errors = {game: errors[game] for game in games if game in errors}
    result = aggregate(games, reports, missing, errors, unsealed)
    result.update(verification=reviewer, collection_sealed=sealed, original_publications=originals)
    if sealed:
        result["launch_identity"] = seal
        result["collection_rows"] = status
        if result["complete"] and windows.report_name(seal) == windows.ARCHIVE:
            result["window_archives"] = windows.summary(closing["rows"])
    require(verifier_identity() == reviewer, "Verifier changed during audit")
    save_large(output/"summary.json", result, ascii_only=True)
    return result["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="One diagnostic directory per official game ID")
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    raise SystemExit(0 if batch(args.directory, args.output, jobs=args.jobs) else 1)
