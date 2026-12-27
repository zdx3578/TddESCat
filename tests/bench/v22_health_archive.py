"""Paired local and fully composed outcomes on the three archived public streams."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import tomllib

import numpy as np

from scripts.v22_health import Monitor, checked_changes, forecast_metrics, identity, observe, rates, require
from tests.bench.v21_quotient_audit import audit, events

ROOT = Path(__file__).resolve().parents[2]


def replay(game, path, width):
    monitor = Monitor(game, width)
    chain = identity([game])
    prior = None
    rows = []
    stream = events(path)
    for issue in stream:
        receipt, settlement = next(stream), next(stream)
        require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement"
                and issue["number"] == receipt["number"] == settlement["number"], "broken triple")
        data, plan = receipt["value"], issue["value"]
        command = plan.get("action")
        chain = identity([chain, command, data])
        if issue["kind"] == "reset":
            monitor.boundary()
            prior = data
            continue
        decision = plan["decision"]
        progress = data["levels_completed"] > prior["levels_completed"]
        reason = ("isolated" if command[0] == 7 else "reset" if data["full_reset"]
                  else "terminal" if data["state"] != "NOT_FINISHED" else "level_boundary"
                  if data["levels_completed"] != prior["levels_completed"] else "continuous")
        observations, detail, counts = {}, {}, Counter()
        if reason == "continuous":
            before = np.asarray(prior["frame"][-1], dtype=np.uint8)
            forecasts = {"local": checked_changes(decision["edits"], before)}
            if "composed" in decision:
                forecasts["final"] = checked_changes(decision["composed"], before)
            truth, phases, restored = observe(before, [np.asarray(raw, dtype=np.uint8) for raw in data["frame"]])
            composed = "final" in forecasts
            counts, observations, detail = forecast_metrics(
                forecasts, truth, final="final" if composed else None, pairs=[("local", "final")] if composed else [])
            counts.update(restored=restored, phase_edits=sum(map(len, phases)))
            if plan["changed"] and decision["targets"]:
                hit = set(map(tuple, decision["targets"])) <= truth
                counts.update(control_compared=1, control_hits=int(hit))
                if composed:
                    counts["control_frame_compared"] = 1
                    counts["control_full"] = int(hit and forecasts["final"] == truth)
                observations["control"] = hit
            detail["local_signature"] = identity(sorted(forecasts["local"]))
            detail["public_query"] = identity([prior["levels_completed"], sorted(prior["available_actions"]),
                                               prior["frame"][-1], command])
        if plan["changed"] and decision["targets"]:
            counts.update(control_issued=1, control_progress=int(progress))
        counts["progress"] = int(progress)
        detail.update(route=decision["route"], input=plan["input"])
        row = monitor.record(chain, command, prior["available_actions"], reason, counts, observations, detail)
        require(row["step"] == issue["number"], "step mismatch")
        rows.append(row)
        prior = data
    return rows


def profile(rows):
    counts = Counter()
    by_action, by_game, periods = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    losses, alarms, spread = [], [], Counter()
    exposures = defaultdict(Counter)
    for row in rows:
        step, game, detail = row["step"], row["game"], row["details"]
        action = "ACTION"+str(row["action"][0])
        counts.update(row["counts"])
        by_action[action].update(row["counts"])
        by_game[game].update(row["counts"])
        if row["boundary"] == "continuous":
            exposures[detail["experience"]].update(row["counts"])
        periods[(step-1)//10].update(row["counts"])
        if row["counts"].get("local_to_final_multi_loss"):
            losses.append(dict(game=game, step=step, action=row["action"], **detail))
        if row["counts"].get("final_multi") and not row["counts"]["final_multi_exact"]:
            spread[game] += 1
        status = row["signals"].get("final_multi")
        if status and (status["trend"] == "worsening_twice" or status["streak"] == 5):
            alarms.append(dict(game=game, step=step, **status))

    def summary(counter):
        scores = rates(counter)
        output = dict(actions=counter["issued"], local=scores.get("local_multi"), final=scores.get("final_multi"))
        if output["final"] and output["final"]["trials"]:
            output["failures"] = {kind: counter["final_multi_error_"+kind]
                                  for kind in ("silent", "partial", "mixed", "overwritten")}
        return output

    result = dict(counts=dict(counts), rates=rates(counts), losses=losses, alarms=alarms,
                  actions={key: summary(counter) for key, counter in sorted(by_action.items())},
                  games={key: summary(counter) for key, counter in sorted(by_game.items())},
                  experience={key: summary(counter) for key, counter in sorted(exposures.items())},
                  errors_by_game=spread.most_common(),
                  ten_step_bins=[dict(first=index*10+1, **summary(counter)) for index, counter in sorted(periods.items())])
    return result


def compare(earlier, later):
    """Never resume pairing after the first differing command, receipt or reset."""
    groups = defaultdict(list)
    for rows in (earlier, later):
        for row in rows:
            groups[row["game"], row["step"]].append(row)
    diverged, shared, changes = {}, Counter(), []
    suffix = [Counter(), Counter()]
    for (game, step), pair in sorted(groups.items()):
        left, right = pair
        if game not in diverged and left["event"] != right["event"]:
            diverged[game] = dict(step=step, earlier=left["action"], later=right["action"])
        if game in diverged:
            for counter, row in zip(suffix, pair, strict=True):
                counter.update(row["counts"])
            continue
        shared["steps"] += 1
        if left["details"].get("local_signature") != right["details"].get("local_signature"):
            changes.append(dict(game=game, step=step, action=left["action"],
                                earlier=left["details"]["layers"]["local"], later=right["details"]["layers"]["local"]))
        if left["counts"].get("multi"):
            shared["multi"] += 1
            prior = left["counts"]["local_multi_exact"]
            current = right["counts"]["local_multi_exact"]
            shared.update(prior_hits=prior, current_hits=current, gains=int(current > prior), losses=int(prior > current))
    return dict(first_divergence=diverged, paired_local_changes=changes, shared=shared, unmatched=[
        dict(steps=counter["issued"], local_multi=rates(counter).get("local_multi")) for counter in suffix])


def run(root, width, emit=None):
    output = {"source": "public_archives_only", "window": width, "runs": {}, "comparisons": {}}
    previous = None
    for name in ("relative", "binding", "final"):
        folder = root/name
        original = audit(folder)
        rows = []
        for path in sorted((folder/"public").glob("*.jsonl.gz")):
            stream = replay(path.name.split(".")[0], path, width)
            rows.extend(stream)
            if emit:
                emit.mkdir(parents=True, exist_ok=True)
                with (emit/(name+"-"+stream[0]["game"]+".jsonl")).open("x", encoding="utf8") as target:
                    for row in stream:
                        print(json.dumps(row, ensure_ascii=False), file=target)
        result = profile(rows)
        result["source_sha256"] = original["summary_sha256"]
        counts = result["counts"]
        require(len(rows) == 1250 and all(counts["local_"+field] == original["counts"][reference]
                for field, reference in (("hits", "hits"), ("predicted", "writes"), ("actual", "actual")))
                and result["rates"]["local_nonempty"]["hits"] == original["counts"]["exact_nonempty"],
                "local measurements differ from independent audit")
        if name == "final":
            require(all(counts["final_"+field] == original["evidence"][reference]
                        for field, reference in (("hits", "composed_hits"), ("predicted", "composed_writes")))
                    and result["rates"]["final_nonempty"]["hits"] == original["evidence"]["composed_nonempty_correct"],
                    "final measurements differ from independent audit")
        output["runs"][name] = result
        if previous:
            output["comparisons"][previous[0]+"_to_"+name] = compare(previous[1], rows)
        previous = (name, rows)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path)
    args = parser.parse_args()
    config = ROOT/"config/v22_public25.toml"
    profile_config = tomllib.loads(config.read_text())
    source = (config.parent/profile_config["tests"]["archive"]).resolve().parent
    print(json.dumps(run(source, profile_config["stages"]["diagnosis"], args.events),
                     indent=2, sort_keys=True, ensure_ascii=False))

