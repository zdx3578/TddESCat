"""Audit a batch of V21 native bounded diagnostics. Never count it as an unlimited campaign."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v18_public_pair import selected_public
from scripts.v20_target_audit import load, require
from scripts.v21_native_report import summarize, totals

SUITE = Path(__file__).resolve().parents[1] / "config/acceptance/arc_public25.toml"


def inspect_case(directory, game):
    identity = load(directory / "identity.json")
    require(identity["game"] == game, "Diagnostic belongs to another game")
    environment = read_diagnostic_report(directory)["environment_run"]
    require(isinstance(environment, dict), "Missing completed native environment run")
    public = selected_public(directory, identity, environment)
    report = summarize(public, diagnostic=directory)
    require(report["game"] == game and not report["frozen"] and report["replay"] is True
            and report["diagnostic"]["unverified_questions"] == 0, "Incomplete ordinary learning evidence")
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
    require(all(r["actions"] == sum(r["patterns"].values()) == sum(r["action_counts"].values())
                and (r["actions"] == budget or r["actions"] < budget and r["state"] == "WIN")
                for r in rows), "Incomplete action census")
    summary.update(commit=commit, build=build, launch_build=launch_build, template=template, overrides=json.loads(overrides),
                   budget=budget, actions=actions, windows=sum(len(r["windows"]) for r in rows),
                   peak_levels=sum(r["peak"] for r in rows), wins=sum(r["state"] == "WIN" for r in rows),
                   producers=sum(r["producers"] for r in rows),
                   **{key: totals(rows, key) for key in ("patterns", "visual", "residuals", "effects",
                                                       "bindings", "blockers", "changes",
                                                       "requests", "action_counts", "menu_opportunities")})
    summary["control"] = {key: sum(r["control"].get(key, 0) for r in rows)
                          for key in ("admitted", "reencounter", "selected_adoptions",
                                      "independently_supported", "total_withdrawals")}
    summary["queries"] = {key: sum(r["queried"][key] for r in rows)
                          for key in ("actions", "proposals", "selected", "changed")}
    summary["parameter_coverage"] = {
        key: {name: sum(r["domains"][key][name] for r in rows)
              for name in ("menus", "parameter_opportunities", "offered_menus", "ready_menus", "paid",
                           "distinct_commands", "isolation_violations")}
        for key in map(str, range(1, 8))}
    summary["games"] = {
        game: {k: r[k] for k in ("actions", "state", "peak", "diagnostic", "config", "patterns", "classes",
                                "visual", "residuals", "effects", "producers",
                                "bindings", "action_counts", "unique_clicks", "blockers", "requests",
                                "changes", "queried", "control", "control_offers", "windows")}
        for game, r in reports.items()}
    return summary


def batch(directory, output):
    games = tomllib.loads(SUITE.read_text())["game_ids"]
    require(len(games) == len(set(games)) == 25, "Invalid official Public25 suite")
    require(not output.resolve().is_relative_to(directory.resolve()), "Keep reports outside the captures")
    output.mkdir(parents=True, exist_ok=False)
    reports, errors, missing, unsealed = {}, {}, [], []
    for game in games:
        case = directory / game
        if not case.exists():
            missing.append(game)
            continue
        if not diagnostic_report_path(case).is_file():
            unsealed.append(game)
            continue
        try:
            report = inspect_case(case, game)
        except (AssertionError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as exc:
            errors[game] = f"{type(exc).__name__}: {exc}"
            print(game, errors[game], flush=True)
            continue
        (output / f"{game}.json").write_text(json.dumps(report, indent=2) + "\n")
        reports[game] = report
        print(game, report["actions"], report["patterns"], flush=True)
    result = aggregate(games, reports, missing, errors, unsealed)
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    return result["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="One diagnostic directory per official game ID")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(0 if batch(args.directory, args.output) else 1)
