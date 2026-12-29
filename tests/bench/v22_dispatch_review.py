"""Trace issued public demands, fixed-menu withdrawals and matched SDK branches.

A preview never qualifies as a complete official collection. An official
intervention is optional. Without a matched original arm the alternative is
unknown, even if the actual command gained a level.
"""
import argparse
from pathlib import Path

from scripts.v21_collect import save
from scripts.v22_capabilities import stage
from scripts.v22_forks import file_digest, read, read_arm
from scripts.v22_generated_forks import requests, review
from scripts.v22_operational import require
from scripts.v22_receipts import save_read_evidence
from tests.bench.v22_dispatch_audit import entries
from tests.bench.v22_dispatch_comparisons import bind
from tests.bench.v22_dispatch_probes import branch_key, run
from tests.bench.v22_dispatch_sources import paid_case, preview_cases, screen
from tests.bench.v22_fork_review import review_game


def aggregate(groups):
    """Sums of signed effects must preserve zero and negative observations."""
    def add(total, data):
        for key, value in data.items():
            if isinstance(value, dict):
                add(total.setdefault(key, {}), value)
            else:
                require(type(value) is int, "non-integer aggregate")
                total[key] = total.get(key, 0)+value
    result = {}
    for group in groups:
        add(result, group)
    return result


def branch_label(plan):
    if plan["selected"] == plan["without"]:
        return "no_change"
    return "removal" if plan["alternative"] == plan["without"] else "different_alternative"


def formal_source(folder, root, stamp):
    pin, status = stage(folder)
    jobs = read(folder/"schedule.json")
    summary = read(folder/"summary.json")
    require(pin["stage"] == "intervention" and status["summary"] == summary
            and summary["schedule"] == file_digest(folder/"schedule.json")
            and jobs["source"] == summary["source"] == str(root)
            and jobs["commit"] == summary["public_commit"] == stamp["build"] == pin["build"]
            and [job["game"] for job in jobs["attempts"]] == stamp["games"],
            "changed formal contrast source or stage")
    return dict(pin=pin, schedule=summary["schedule"]), {job["game"]: job for job in jobs["attempts"]}


def formal_probes(folder, published, public, original, job, scopes, seen):
    """Read all original wires. A rejected offer need not be the removal winner."""
    result, history, plans = job
    game = result["game"]
    require(published["public"] == str(public) and published["plans"] == read(original/"plans.json")
            and plans == published.get("generated", [])
            and ("generated" in published) == any("route_version" in row for row in result["rows"]),
            "different generated or original schedule")
    base = folder/game
    _, legacy = review_game(base, game, history, published["plans"], seen)
    if "generated" not in published:
        return
    controls = review(base, game, history, plans, legacy, seen)
    tasks = requests(history, plans, legacy)
    values = {}
    for i, (task, receipt) in enumerate(zip(tasks, controls["receipts"], strict=True)):
        plan, slot = task["plan"], task["reuse"]
        request = scopes[plan["id"]][1]
        request["comparison"] = dict(label=branch_label(plan), selected=plan["selected"],
                                     alternative=plan["alternative"], actual=receipt["arms"])
        if request["comparison"]["label"] != "removal":
            continue
        stem, n = (base/"generated", i) if slot is None else (base, slot)
        seal = file_digest(stem/"scheduled.json")
        for name in ("selected", "alternative"):
            wire = stem/name/f"{n}.jsonl.gz"
            key = branch_key(game, plan["prefix"], plan[name])
            result = read_arm(game, history[:task["index"]], plan[name], wire, seal)
            require(key not in values and result[0] == receipt["arms"][name], "changed physical contrast")
            values[key] = result
    require(bind(job, scopes, values) == values.keys(), "unpaired generated removal")


def publish(out, results, item):
    game = item["game"]
    require(game not in results and Path(game).name == game, "repeated or invalid game")
    target = out/(game+".json")
    result = entries(item["rows"])
    result.update(rounds=item["counts"], suppliers=item["suppliers"], authority=item["authority"])
    save_read_evidence(target, item)
    results[game] = dict(rows=file_digest(target), commitment=item["commitment"], prefix=item["prefix"],
                         resets=len(item["resets"]), peak=item["peak"], measurements=result)


def execute(opts):
    reject_modes(opts)
    root = opts.source.resolve(strict=True)
    out = opts.output
    out.mkdir()
    results, companion = {}, None
    if opts.probes:
        stamp, jobs, scopes = preview_cases(root, opts.build)
        outputs, companion = run(stamp, jobs, opts.probes, opts.reuse, collect=opts.collect)
        used = set()
        for game, job in jobs.items():
            used.update(bind(job, scopes[game], outputs))
            publish(out, results, job[0])
        require(used == outputs.keys(), "unused or missing scheduled arm")
    else:
        stamp, launch, members = screen(root, opts.build, preview=opts.preview)
        seen = set()
        if opts.intervention:
            companion, schedules = formal_source(opts.intervention, root, stamp)
        for game in stamp["games"]:
            public, job, scopes = paid_case(root, stamp, launch, members, game, load_history=bool(opts.intervention))
            if opts.intervention:
                formal_probes(opts.intervention, schedules[game], public, root/"checks"/game/"receipts", job, scopes, seen)
            publish(out, results, job[0])
            del job, scopes
        if opts.intervention:
            require(companion["schedule"] == file_digest(opts.intervention/"schedule.json"), "changed schedule")
    require(stamp["games"] == list(results) and stamp["manifest"] == file_digest(root/"manifest.json")
            and (opts.preview or stamp["approval"]["status"] == file_digest(root/"status.json")),
            "missing cases or changed original")
    totals = aggregate(item["measurements"] for item in results.values())
    require(totals["rounds"]["actions"] == totals["authority"]["actions"] == totals["counts"]["steps"],
            "wrong receipt denominator")
    summary = dict(source=stamp, comparison=companion, games=results, totals=totals,
                   new_control_grant=False, changed_public_score=False)
    save(out/"summary.json", summary)
    return summary


def parser_for():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--build", required=True)
    p.add_argument("--preview", action="store_true", help="closed prefix only, no formal status")
    p.add_argument("--intervention", type=Path, help="verified official same-stage intervention")
    p.add_argument("--probes", type=Path, help="diagnostic-only prefix comparisons")
    p.add_argument("--collect", action="store_true", help="collect missing probe arms once after freezing")
    p.add_argument("--reuse", type=Path, action="append", default=[], help="verified earlier same-command arms")
    return p


def reject_modes(opts):
    require((not opts.probes or opts.preview) and (not opts.intervention or not opts.preview)
            and (opts.probes or not (opts.collect or opts.reuse)), "mixing formal and diagnostic evidence")


if __name__ == "__main__":
    args = parser_for().parse_args()
    print(execute(args)["totals"]["counts"])
