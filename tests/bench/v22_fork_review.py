"""Rebuild V22 interventions from frozen public attempts and original HTTP exchanges."""
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_forks import (fixtures, outcomes, read, read_arm, select, statistics, timeline)
from scripts.v22_object_history import history_report, pair_chains
from tests.bench.v21_unseen_protocol import require


def review_game(root, game, history, plans, identities):
    # Compute the grouping from source events before consulting either arm.
    items = list(fixtures(game, history, plans))
    scheduled = root/"scheduled.json"
    seal = file_digest(scheduled)
    require(items == read(scheduled), "changed action pairs or obligations")
    start = read(root/"start.json")
    require(start["seal"] == seal and start["game"] == game and not start["cases"] and not start["arms"]
            and start["excluded"] == [p for p in plans if p["excluded"]], "crossed intervention ledger")
    report = dict(start, cases=[], arms=[])
    expected = {str(i)+".jsonl.gz" for i in range(len(items))}
    for side in ("selected", "alternative"):
        require({p.name for p in (root/side).glob("*.jsonl.gz")} == expected, "missing or extra branch")
    for i, task in enumerate(items):
        prefix = history[:task["index"]]
        evidence, replies = {}, {}
        for side in ("selected", "alternative"):
            wire = root/side/(str(i)+".jsonl.gz")
            require(wire.resolve(strict=True).is_relative_to(root.resolve()), "external arm")
            evidence[side], replies[side] = read_arm(game, prefix, task[side], wire, seal)
            for field in ("guid", "card"):
                key = field, evidence[side][field]
                require(key[1] and key not in identities, "duplicate branch environment")
                identities.add(key)
        report["cases"].extend(outcomes(task, evidence, replies))
        reproduced = replies["selected"] == history[task["index"]]["response"]
        report["arms"].append(dict(index=i, selected_reproduced=reproduced, evidence=evidence))
    require(report == read(root/"summary.json") and (not items or report == read(root/"progress.json")),
            "branch summary differs from wire")
    return report, items


def review(root, status, source, launch, rows, options, *, on_game=None):
    schedule = root/"schedule.json"
    summary = status["summary"]
    seal = file_digest(schedule)
    jobs = read(schedule)
    require(seal == summary["schedule"] and jobs["source"] == summary["source"] == str(source)
            and jobs["commit"] == summary["public_commit"] == launch["commit"]
            and [job["game"] for job in jobs["attempts"]] == [row["game"] for row in rows] == launch["games"]
            and len(set(launch["games"])) == 25, "incomplete or crossed intervention schedule")
    from scripts import v22_generated_forks as generated, v22_search_arms as search
    paired = []
    reports, links, identities, extra = [], [], set(), []
    for job, row in zip(jobs["attempts"], rows, strict=True):
        game = job["game"]
        public, ledger = select(source, launch, row)
        expected = dict(game=game, public=str(public), plans=ledger.pairs)
        if ledger.route_review.issued:
            expected["generated"] = ledger.route_review.scheduled
        if launch.get("search_experiment_version") == 1:
            require(ledger.route_review.experiments is not None, "unsigned search trials")
            expected["search"] = search.schedule(ledger.rows)
            require(len(expected["search"]) == row["receipts"]["search_experiment"].get("all_changed", 0),
                    "missing pre-dispatch comparison")
        require(job == expected, "changed intervention inputs")
        observations = timeline(public, game) if (ledger.pairs or job.get("generated")
                                                   or job.get("search") or on_game is not None) else []
        report, items = review_game(root/game, game, observations, ledger.pairs, identities)
        reports.append(report)
        if "generated" in job:
            extra.append(generated.review(root/game, game, observations, job["generated"], items, identities))
        if "search" in job:
            paired.append(search.review(root/game, game, observations, job["search"], identities))
        links.append(pair_chains(history_report(ledger.uses), report, items))
        if on_game is not None:
            on_game(game, ledger, report, links[-1], observations)
    require(links == read(root/"object-chains.json"), "unverified assignment to object trials")
    result = statistics(reports, options)
    if extra:
        result["generated_route"] = generated.statistics(extra, options)
    if paired:
        result["search_experiment"] = search.statistics(paired)
    result.update(connected=sum(r["verified"] for r in links), reissued=sum(r["reissued"] for r in links),
                  connected_games=sum(r["verified"] > 0 for r in links), schedule=seal,
                  public_commit=launch["commit"], source=str(source),
                  exercised=result["all"]["comparable"] > 0, causal_credit=False)
    require(json.loads(json.dumps(result)) == read(root/"summary.json") == summary and
            file_digest(schedule) == seal, "unverified intervention statistics")
    return result
