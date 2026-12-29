"""Prefix-only prospective check of a generated experiment and a two-stage handoff.

This is a bounded intervention on an archived trajectory. It does not run
the full online solver, add a public attempt, or learn from either alternative.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, digest, file_digest, official, read_arm  # noqa: E402
from scripts.v22_generated_forks import compare_case, review, run  # noqa: E402
from scripts.v22_generated_reads import original  # noqa: E402
from scripts.v22_generated_routes import RouteReview, paired_request, verify_service  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v21_common_online import classify  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v21_unseen_protocol import RESET  # noqa: E402


def command(row):
    echo = row["action_input"]
    return (echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1))


def compact(row):
    frames = row["frame"]
    require(all(np.shape(f) == (64, 64) for f in frames), "unknown screen basis")
    return dict(command=command(row), menu=row["available_actions"], levels=row["levels_completed"],
                reset=row["full_reset"], win=row["win_levels"], state=row["state"],
                frames=[bytes(x for line in frame for x in line).hex() for frame in frames])


def http_binding(row, game):
    """Restore only the game field omitted by the older SDK archive."""
    action = row["action_input"]
    require(action["id"] and "game_id" not in action["data"], "different archive protocol")
    return dict(row, action_input=dict(action, data=dict(action["data"], game_id=game)))


def prefix(game, history):
    if not history:
        return digest([game])
    previous = history[-1]
    return digest([previous["prefix"], previous["action"], previous["response"]])


def append(game, history, row, choice=None):
    i = len(history)
    history.append(dict(event="e"+str(i), command="c"+str(i), action=command(row), response=row,
                        decision=choice, step=i, prefix=prefix(game, history)))


def raw_samples(history):
    return [original(dict(event_id=after["event"], before_ref=before["event"]), list(after["action"]),
                     np.asarray(before["response"]["frame"][-1], dtype=np.uint8).ravel(),
                     [np.asarray(f, dtype=np.uint8).ravel() for f in after["response"]["frame"]])
            for before, after in zip(history, history[1:])]


@contextmanager
def planner(julia, target):
    program = Path(__file__).with_suffix(".jl").resolve()
    args = [julia, "--startup-file=no", "--project="+str(ROOT/"julia/TddESCat"), "-O0",
            "--compiled-modules=existing", "--compile=min", str(program)]
    with (target/"native.log").open("xb") as log, subprocess.Popen(
            args, cwd=ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as process:
        def exchange(history, branch):
            process.stdin.write(json.dumps(dict(prefix=history, branch=branch))+"\n")
            process.stdin.flush()
            answer = process.stdout.readline()
            require(answer, "native proposal unavailable, see native.log")
            return json.loads(answer)

        try:
            yield exchange
        finally:
            process.stdin.close()
            require(process.wait() == 0, "native experiment failed")


def capture(bundle, out, game, history, task, seal):
    arms, replies = {}, {}
    for name in ("selected", "alternative"):
        folder = out/name
        folder.mkdir()
        wire = folder/"arm.jsonl.gz"
        require(file_digest(out/"commit.json") == seal, "changed prospective task")
        with official(bundle, folder) as endpoint:
            capture_arm(endpoint, game, history, task[name], wire, seal)
        arms[name], replies[name] = read_arm(game, history, task[name], wire, seal)
    require(file_digest(out/"commit.json") == seal and replies["selected"], "divergent selected prefix")
    return arms, replies


def exercise(target, bundle, game, exchange, fixed, stages, frozen, history, audit, reference):
    issue = frozen["generated_route"]
    kind = issue["offer"]["kind"]
    out = target/kind
    out.mkdir()
    prior = history[-1]["response"]
    samples = raw_samples(history)
    n = len(history)
    event = dict(before_ref=history[-1]["event"], event_id="e"+str(n), command_ref="c"+str(n),
                 action=frozen["action"], dispatch=dict(decision_sha256=digest(frozen)))
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    audit.align(samples, frozen, event["before_ref"])
    tables = audit.validate(event, frozen, dict(read_events=issue["reads"]), frame, prior["available_actions"], samples)
    task = paired_request(event, issue, frame, tables, n, prefix(game, history))
    require(task and task["without"] == reference and task["served"], "no independent reference")
    save(out/"commit.json", dict(prefix=[x["action"] for x in history], task=task, decision=frozen))
    seal = file_digest(out/"commit.json")
    arms, replies = capture(bundle, out, game, history, task, seal)
    observed = compare_case(game, task, prior, arms, replies, None)
    selected = replies["selected"]
    # Only the actual experimental arm may enable a successor.
    stages.append(dict(reference=reference, issued=compact(selected)))
    replayed = exchange(fixed, stages)["results"][-1]
    require(replayed["decision"] == frozen, "proposal changed after seeing the answer")
    wire = dict(guid=arms["selected"]["guid"], game_id=game)
    boundary = classify(dict(prior, **wire), event, dict(selected, **wire))
    check = replayed["check"]
    settlement = audit.verify(event, frozen, check, prior, selected, boundary, samples, n, task["prefix"])
    for contract in frozen["task_arbitration"]["contracts"]:
        if "generated_probe" in contract:
            verify_service(frozen, contract, event, check)
    append(game, history, selected, digest(frozen))
    save(out/"settled.json", dict(event=event, check=check, commitment=seal, arms=arms,
                                  verdict=observed, settlement=settlement))
    # A second physical pair tests the production scheduler and rereader,
    # including the receipt binding and the full selected image.
    replicate = out/"replicate"
    replicate.mkdir()
    save(replicate/"scheduled.json", [])
    report = run(bundle, replicate, game, history, [task])
    ids = {(key, arm[key]) for arm in arms.values() for key in ("guid", "card")}
    require(report == review(replicate, game, history, [task], [], ids), "independent replay differs")
    same = {key: report["receipts"][0]["arms"][key].get("receipt") == value.get("receipt")
            and value["status"] == "aligned" for key, value in arms.items()}
    require(all(same.values()) and report["cases"] == [dict(observed, reproduced=True)],
            "replica does not recover both original outcomes")
    return dict(case=observed, replicated=same, seal=seal, handoff=settlement["handoff"])


def reference_command(history):
    """Choose the least attempted available simple or previously bound coordinate."""
    attempts = Counter(x["action"] for x in history)
    menu = history[-1]["response"]["available_actions"]
    options = {(a, -1, -1) for a in menu if 1 <= a <= 5}
    if 6 in menu:
        options.update(c for c in attempts if c[0] == 6)
    require(options, "no authorized reference at successor")
    return list(min(options, key=lambda c: (attempts[c], c)))


def calibrate(bundle, target, game, observed):
    folder = target/"initial"
    folder.mkdir()
    wire = folder/"reset.jsonl.gz"
    seal = file_digest(target/"start.json")
    with official(bundle, folder) as endpoint:
        capture_arm(endpoint, game, [], RESET, wire, seal)
    label, initial = read_arm(game, [], RESET, wire, seal)
    require(initial and dict(observed, full_reset=initial["full_reset"]) == initial,
            "the archived initial observation differs from the current environment")
    save(folder/"basis.json", dict(reset=label, source_reset=observed["full_reset"],
                                    http_reset=initial["full_reset"], nonreset_http_game_id=game))
    return initial


def trial(source, target, julia, steps):
    game = source.name.split(".")[0]
    games, bundle = plan()
    require(game in games and steps > 0, "unknown archive or empty horizon")
    verify_bundle(bundle, games)
    target.mkdir(parents=True)
    save(target/"start.json", dict(source=str(source.absolute()), sha256=file_digest(source), game=game, steps=steps,
                                   julia=file_digest(Path(__file__).with_suffix(".jl")), runner=file_digest(Path(__file__)),
                                   selection="first paid changed preparation and experiment, plus actual successor"))
    history, attempts, results = [], [], {}
    pending = None
    with planner(julia, target) as exchange, gzip.open(source) as stream:
        for line in stream:
            row = json.loads(line)
            value = row["value"]
            if row["kind"] == "receipt":
                if not history:
                    require(row["number"] == 0 and command(value) == RESET, "missing initial reset")
                    append(game, history, calibrate(bundle, target, game, value))
                    continue
                if command(value) == RESET:
                    break
                current = http_binding(value, game)
                require(row["number"] == len(history) and list(command(value)) == attempts[-1]["reference"],
                        "wrong archived action")
                if pending:
                    require(attempts[-1]["reference"] == results[pending]["case"]["alternative"],
                            "archived branch is not the removal")
                    results[pending]["historical_http_match"] = digest(current) == json.loads(
                        (target/pending/"settled.json").read_bytes())["arms"]["alternative"].get("receipt")
                    pending = None
                append(game, history, current)
                if len(results) == 3 or current["state"] != "NOT_FINISHED" or current["full_reset"] or \
                        current["levels_completed"] != history[-2]["response"]["levels_completed"]:
                    break
            if row["kind"] != "dispatch":
                continue
            reference = value["action"]
            if row["number"] > steps or reference[0] == 7:
                break
            fixed = [compact(h["response"]) for h in history]
            decision = exchange(fixed, [dict(reference=reference)])["pending"]
            issue = decision["generated_route"]
            offer = issue["offer"]
            name = offer and offer["kind"]
            attempts.append(dict(step=len(history), reference=reference, selected=issue["selected"], kind=name,
                                 served=issue["served"], changed=issue["changed"], seal=digest(decision)))
            save(target/"prefixes.json", attempts)
            if name in results or name not in ("prepare", "experiment") or not issue["served"] or \
                    not issue["changed"] or offer["effect"]["phase"]:
                continue
            stages, actual, audit = [], history.copy(), RouteReview()
            results[name] = exercise(target, bundle, game, exchange, fixed, stages, decision, actual, audit, reference)
            pending = name
            if name == "prepare" and results[name]["handoff"] == "ready":
                next_ref = reference_command(actual)
                next_call = exchange(fixed, stages+[dict(reference=next_ref)])["pending"]
                next_issue = next_call["generated_route"]
                if next_issue["served"] and next_issue["offer"]["kind"] == "continue":
                    results["continue"] = exercise(target, bundle, game, exchange, fixed, stages, next_call,
                                                   actual, audit, next_ref)
            save(target/"progress.json", results)
    summary = dict(game=game, results=results, steps=len(attempts), location="archived_prefix", causal_credit=False)
    save(target/"summary.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--julia", required=True)
    parser.add_argument("--steps", type=int, default=16)
    args = parser.parse_args()
    print(json.dumps(trial(args.source, args.output, args.julia, args.steps), sort_keys=True))
