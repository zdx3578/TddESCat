"""Post-run review of article 44's ordered stages. Does not grant solver or dispatch authority."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tomllib

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

from scripts import v22_capabilities as capabilities, v22_construction_review as constructions
from scripts.v22_capabilities import require
from scripts.v22_revision_schedules import SCHEMES

ORDER = ("regression", "replay", "readers", "derived", "constructions", "refine", "methods",
         "public50", "intervention", "public300", "transfer")
PUBLIC = ("public50", "public300")
SETTINGS = dict(profile="config/v22_public25.toml", agent="config/v21_common_public25.toml",
                suite="config/acceptance/arc_public25.toml")
VERSIONS = ("4.16.1", "2026.12-24", "2026.12-05")


def fields(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "duplicate field in stage identity")
    return data


def read(root, name, seal=None):
    path = root/name
    require(path.resolve(strict=True) == path, "linked stage record")
    stamp, raw = capabilities.evidence_file(root, name, seal)
    return stamp, json.loads(raw, object_pairs_hook=fields)


def write(root, name, data):
    path = root/name
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        stream.write("\n")
    with path.open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream, "sha256").hexdigest()


def settings(build):
    files = capabilities.snapshot(build, SETTINGS.values())
    table = {k: sha256(files[p]).hexdigest() for k, p in SETTINGS.items()}
    profile = tomllib.loads(files[SETTINGS["profile"]].decode())
    games = tomllib.loads(files[SETTINGS["suite"]].decode())["game_ids"]
    versions = profile["versions"]
    require(profile["schema_version"] == 22 and len(set(games)) == len(games) == 25 and
            tuple(profile["stages"][k] for k in (*PUBLIC, "diagnosis", "transfer")) == (50, 300, 5, 50) and
            tuple(versions[k] for k in ("gap", "cap", "finsets_for_cap")) == VERSIONS, "wrong production profile")
    return dict(**table, games=games, config=profile)


def verify_manifest(manifest, build, kind, required, pinned):
    require(manifest["stage"] == kind and manifest["verifier"]["commit"] == build and
            manifest["verifier"]["dirty"] is False and tuple(manifest["backend"]["versions"]) == VERSIONS
            and all(capabilities.digest(manifest[k]) == capabilities.digest(v) for k, v in required.items()),
            "changed build, stage, suite or locked profile")
    require("research" not in manifest, "research manifest in standard chain")
    collecting = kind in (*PUBLIC, "transfer")
    require(("launch" in manifest) == collecting, "wrong collection protocol")
    if collecting:
        launch = manifest["launch"]
        from scripts.v22_unified_search import declaration
        from scripts.v22_step_contract import experiment_declaration
        require(declaration(build, launch, manifest["source_sha256"]) in (None, "full")
                and experiment_declaration(build, launch) in (None, "full"),
                "research comparison in a standard stage")
        require(launch["commit"] == build and launch["launch_build"]["source_sha256"] == manifest["source_sha256"]
                and all(launch[k] == manifest[k] for k in
                        ("games", "suite", "profile", "verifier", "agent", "build_root")) and
                launch["native_action_category"] == manifest["backend"] and
                launch["budget"] == required["config"]["stages"][kind] and
                launch["budget_source"] == SETTINGS["profile"]+"#stages."+kind, "detached launch or horizon")
    if collecting or kind in ("readers", "derived", "refine"):
        official = (manifest["launch"] if collecting else manifest)["official"]
        require(all(official[k] == pinned[k] for k in ("games", "catalog_sha256")), "changed game sources")
        return capabilities.digest(official)


def sequence(build, roots):
    """Allow a sealed prefix during collection. Reject a missing middle stage even for a prefix."""
    require(re.fullmatch("[0-9a-f]{40}", build) and 0 < len(roots) <= len(ORDER), "missing build or stages")
    required = settings(build)
    pinned = json.loads(capabilities.git("show", build+":config/official-public25-sources.json"))
    shared = {}
    stages = {}
    for root in roots:
        status_hash, status = read(root, "status.json")
        kind = status["stage"]
        require(status["schema"] == 22 and status.get("complete") is True and kind in ORDER and kind not in stages
                and type(status["started_ns"]) is type(status["ended_ns"]) is int and
                0 < status["started_ns"] < status["ended_ns"], "unsealed or duplicate stage")
        seal, manifest = read(root, "manifest.json", status["manifest"])
        sig = verify_manifest(manifest, build, kind, required, pinned)
        for key in ("verifier", "source_sha256", "source_tree", "runtime", "backend", "tools", "machine",
                    "uid", "build_root"):
            value = capabilities.digest(manifest[key])
            require(shared.setdefault(key, value) == value, "stage identity changed: " + key)
        if sig:
            require(shared.setdefault("official", sig) == sig, "different official sources")
        stages[kind] = dict(stage=kind, root=str(root), status=status_hash, manifest=seal,
                            start=status["started_ns"], end=status["ended_ns"])
    order = ORDER[:len(stages)]
    require(set(stages) == set(order), "missing required predecessor")
    results = [stages[k] for k in order]
    require(all(a["end"] < b["start"] for a, b in zip(results, results[1:])), "out-of-order stage")
    return results


def confirm_links(seals, report):
    rows = report["stages"]
    require(len(rows) == len(seals) and all(all(row[k] == v for k, v in bound.items()) and
            row["build"] == report["build"] for row, bound in zip(rows, seals, strict=True)), "replaced stage")
    known = {}
    for row in rows:
        key = row["stage"]
        if key in ("refine", "constructions"):
            require(row.get("derivation") and row["derivation"] == known["derived"]["derivation"],
                    "unrelated derived sample")
        if key in ("intervention", "transfer"):
            src = known["public50" if key == "intervention" else "public300"]
            require(row.get("parent") == {n: src[n] for n in ("manifest", "status")}, "unrelated public sample")
        known[key] = row


def task_facets(report):
    """Keep each evidence row attached to all its tasks without making multiple physical calls of it."""
    rows = report["items"]
    require([r["id"] for r in rows] == [f"{i:02d}" for i in range(1, 79)], "lost or repeated capability")
    by_task, by_group = {}, {}
    for row in rows:
        ids = row["evidence"]
        require(len(set(ids)) == len(ids) and all(type(i) is int and 0 <= i < len(report["evidence"])
                                                for i in ids), "foreign or repeated evidence index")
        observed = Counter()
        previous = []
        for i in ids:
            entry = report["evidence"][i]
            require(type(entry["source"]) is int and 0 <= entry["source"] < len(report["stages"])
                    and len(entry["facets"]) == len(set(entry["facets"])) and
                    set(entry["facets"]) <= capabilities.FACETS.keys(), "unregistered evidence source")
            stage = report["stages"][entry["source"]]
            if entry.get("public", {}).get("build", stage["build"]) == report["build"]:
                observed.update(entry["facets"])
            else:
                previous.append(i)
        require(set(row["observed"]) == capabilities.FACETS.keys() and
                all(type(n) is int and n >= 0 for n in row["observed"].values()) and
                Counter(row["observed"]) == observed and
                row["previous"] == previous and len(row["unknown"]) == len(set(row["unknown"])) and
                set(row["unknown"]) == capabilities.FACETS.keys() - observed.keys(), "wrong capability evidence")
        by_task[row["id"]] = dict(name=row["name"], observed=dict(observed), unknown=row["unknown"])
    groups = report["workplan"]["categories"]
    require([g["id"] for g in groups] == [f"{i:02d}" for i in range(1, 21)], "missing category")
    for group in groups:
        members = [f"{i:02d}" for i in group["tasks"]]
        require(members and len(set(members)) == len(members) and set(members) ==
                {r["id"] for r in rows if group["id"] in r["work"]["categories"]}, "changed task grouping")
        by_group[group["id"]] = dict(members=members, unknown={
            facet: [i for i in members if facet in by_task[i]["unknown"]] for facet in capabilities.FACETS})
    totals = {k: sum(k in data["observed"] for data in by_task.values()) for k in capabilities.FACETS}
    require(totals == report["summary"]["observed"], "changed evidence denominator")
    return dict(tasks=by_task, categories=by_group, observed=totals)


def schedules(costs, checked):
    """The generation reviewer has already replayed every first use, refusal, source and restoration."""
    require(len(costs) == 25 and tuple(constructions.SCHEMES) == SCHEMES and len(set(SCHEMES)) == 9,
            "wrong recursive cohort")
    totals = Counter()
    for game, row in costs.items():
        programs = row.get("schedule_programs", 0)
        require(type(programs) is int and programs >= 0 and row.get("schedules", 0) == 9 * programs and
                all(type(n) is int and n >= 0 for n in row.values()), "changed recursive population: " + game)
        for scheme in SCHEMES:
            calls = row.get(scheme + "_visits", 0)
            require((calls >= programs if programs else not calls) and
                    (scheme != "apo" or row.get("apo_hits", 0) >= programs), "missing first-use schedule")
        totals.update(row)
    require(totals["schedules"] == checked["schedules"] > 0 and
            checked["totals"]["payments"] == 1250 and checked["control"] is False, "wrong recursion authority")
    modes = {mode: dict(programs=totals["schedule_programs"],
                        **{k: totals[mode+"_"+k] for k in ("visits", "hits", "reused", "ns", "bytes")})
             for mode in SCHEMES}
    return dict(scope="first_issue_per_shape_per_capture", modes=modes, schedules=totals["schedules"],
                wrapper_ns=totals["schedule_ns"], wrapper_bytes=totals["schedule_bytes"],
                online_dispatch=None, net_savings_ns=None)


def service_cost(trial):
    """Signed deltas for the matched service calls only. Retain regressions as negative values."""
    cost = trial["cost"]
    old, new = (cost["medians"][key] for key in ("parent", "candidate"))
    pairs = list(zip(cost["samples"]["parent"], cost["samples"]["candidate"], strict=True))
    require(len(pairs) == 8 and all(type(row["elapsed_ns"]) is int and row["elapsed_ns"] >= 0
                                  for pair in pairs for row in pair), "unpaired service cost")
    differences = [a["elapsed_ns"]-b["elapsed_ns"] for a, b in pairs]
    return dict(parent=old, candidate=new, fixed=cost["medians"].get("fixed"), paired_samples=len(pairs),
                service_reduction_ns=old["elapsed_ns"]-new["elapsed_ns"], sample_differences_ns=differences,
                total_sample_reduction_ns=sum(differences), slower_samples=sum(n < 0 for n in differences),
                oracle_ns=trial["oracle_ns"], confirmed=trial["totals"]["paid"])


def stage_cost(seals):
    """Wall time on a single collector. This includes startup, reviews and paid collection where applicable."""
    spans = {s["stage"]: s["end"]-s["start"] for s in seals}
    gaps = [b["start"]-a["end"] for a, b in zip(seals, seals[1:])]
    elapsed = seals[-1]["end"]-seals[0]["start"]
    require(all(x > 0 for x in [*spans.values(), *gaps]) and sum(spans.values())+sum(gaps) == elapsed,
            "double-counted or missing stage interval")
    return dict(wall_ns=spans, stage_wall_ns=sum(spans.values()), gap_ns=sum(gaps), total_span_ns=elapsed,
                total_net_gain_ns=None)


def method_evidence(root, build):
    from scripts.v22_window_chain import archived_methods
    from tests.bench.v22_method_review import check
    from tests.bench.v22_revision_review import ISSUE, SETTLE, REPORTED

    reviewed = check(root)
    require(reviewed["commit"] == build and reviewed["observed_revisions"], "missing revision review")
    checked = reviewed["observed_revisions"]
    _, data = read(root, "revisions/report.json", checked["report"])
    measurements = schedules(data["costs"], checked)
    expenses = data["total_cost"]
    # Inner schedule/settlement counters can overlap their outer service. Never add these to elapsed time.
    clocks = dict(issue={k: expenses.get(k, 0) for k in ISSUE},
                  settlement={k: expenses.get(k, 0) for k in SETTLE},
                  report_only={k: expenses[k] for k in sorted(REPORTED)}, additive=False)
    panels = {}
    for name in ("child_review", "child_use", "grandchild_review", "grandchild_use"):
        _, trial = read(root, name+"/report.json")
        panels[name] = service_cost(trial)
    return dict(verified=reviewed, recursion=measurements, services=panels, costs=clocks, total_net_gain_ns=None,
                historical=archived_methods(data["metrics"]))


def review(build, stages, papers, output):
    roots = [p.resolve(strict=True) for p in stages]
    seals = sequence(build, roots)
    directory = {r["stage"]: Path(r["root"]) for r in seals}
    output = output.resolve()
    require(not any(output.is_relative_to(p) for p in [*roots, papers.resolve(), capabilities.ROOT]),
            "cannot write into a source tree")
    output.mkdir(parents=True, exist_ok=False)
    report = capabilities.verify(build, list(directory.values()), None, output)
    confirm_links(seals, report)
    entries = task_facets(report)
    tests = constructions.review(directory["regression"], papers, build)
    require(tests["commands"] == report["stages"][0]["commands"] and
            tests["stage"]["status"] == seals[0]["status"], "different structural test invocation")
    artifacts = {"capabilities.json": write(output, "capabilities.json", report),
                 "structures.json": write(output, "structures.json", tests)}
    methods = method_evidence(directory["methods"], build) if "methods" in directory else None
    public = {}
    for name in PUBLIC:
        if name in directory:
            from scripts.v22_window_chain import public_windows
            public[name] = public_windows(directory[name], build, papers, output)
    require(seals == sequence(build, roots), "changed evidence during review")
    pending = ORDER[len(directory):]
    issues = {r["stage"]: r["issues"] for r in report["stages"] if r["issues"]}
    complete = not pending and not issues and report["release"]["m2"]["eligible"]
    result = dict(build=build, plan=constructions.PLAN, stage_order=ORDER, stages=seals, pending=pending,
                  issues=issues, release_checks=report["release"], sealed_chain_complete=complete,
                  obligations=entries, structural_counts={k: len(v) for k, v in tests["groups"].items()},
                  reference=tests["finite"], artifacts=artifacts, methods=methods, public=public, cost=stage_cost(seals),
                  formal_acceptance=False, causal_gain=None, control_gain=None, total_net_gain_ns=None)
    key = write(output, "review.json", result)
    return dict(stages=len(seals), pending=pending, issues=issues, sealed_chain_complete=complete,
                path=str(output/"review.json"), sha256=key, formal_acceptance=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, action="append", type=Path)
    parser.add_argument("--papers", required=True, type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    result = review(args.build, args.stage, args.papers, args.output)
    print(json.dumps(result, sort_keys=True))
    if args.require_complete and not result["sealed_chain_complete"]:
        raise SystemExit("Missing or incomplete published stages")


if __name__ == "__main__":
    main()
