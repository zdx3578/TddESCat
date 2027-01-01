"""Official 25 × 50 closed loop. Persist each decision before touching the public SDK.

Use --replay LIVE_DIRECTORY with a fresh output directory to feed the same
public prefix to a fresh learner. No archived future frame is sent at issue time.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time
import tomllib

from scripts.v22_meta_session import Session
from scripts.v22_meta_native import native, CHECK
from tests.bench.v21_unseen_protocol import (
    Issue, RESET, canonical, digest, require, save, validate_command, validate_reply, visible_truth,
)
from tests.bench.v21_unseen_stream import PublicSDK, append

ROOT = Path(__file__).resolve().parents[2]
DRIVER = Path("tests/bench/v21_quotient_driver.jl")
PINS = ROOT / "config/official-public25-sources.json"


def verify_bundle(bundle, games):
    """Check artifact byte identities only. Never interpret game code or hidden metadata."""
    pins = json.loads(PINS.read_bytes())
    require(set(games) == set(pins["games"]) and
            digest(bundle / "offline_public_games_manifest.json") == pins["catalog_sha256"],
            "unexpected official game catalog")
    for game in games:
        name, revision = game.split("-")
        base = bundle / "environment_files" / name / revision
        require(digest(base / (name + ".py")) == pins["games"][game]["source_sha256"]
                and digest(base / "metadata.json") == pins["games"][game]["metadata_sha256"],
                f"modified official build: {game}")


def grid_to_screen(command, prior):
    """The public 64×64 observation itself is our unit-one, zero-origin grid."""
    action, column, row = validate_command(command, prior)
    if action == 6:
        require((prior.width, prior.height) == (64, 64), "click lacks a public screen basis")
        offset = row * prior.width + column
        screen_row, screen_column = divmod(offset, prior.width)
        require((screen_column, screen_row) == (column, row), "click grid inverse failed")
        return action, screen_column, screen_row
    return action, column, row


def rows(values, prior, target=False):
    require(type(values) is list, "missing edits")
    image, result, occupied = prior.image, set(), set()
    for edit in values:
        require(type(edit) is list and len(edit) == 4 and all(type(v) is int for v in edit), "bad edit")
        column, row, old, new = edit
        require(0 <= row < prior.height and 0 <= column < prior.width and (column, row) not in occupied,
                "duplicate or invalid address")
        require(image[row * prior.width + column] == old and 0 <= new <= 255 and (target or old != new),
                "stale or invalid edit")
        occupied.add((column, row))
        result.add(tuple(edit))
    return result


def freeze(prediction, prior):
    """Check all addresses, including proposed control targets, on the preceding frame."""
    require(type(prediction) is dict and type(prediction["route"]) is str, "missing decision")
    require(type(prediction["held"]) is bool and type(prediction["lift_decision"]) is bool, "bad verdict")
    command = grid_to_screen(prediction["command"], prior)
    base = grid_to_screen(prediction["base"], prior)
    edits = rows(prediction["edits"], prior)
    lifted = rows(prediction["lifted"], prior)
    invented = rows(prediction.get("invented", []), prior)
    eligible = rows(prediction.get("eligible", []), prior)
    require(invented <= edits and eligible <= edits, "alternative is not a committed effect")
    targets = rows(prediction["targets"], prior, target=True)
    lift_targets = rows(prediction["lift_targets"], prior, target=True)
    if "composed" in prediction:
        composed = rows(prediction["composed"], prior)
        require(lift_targets <= composed and (command[0] != 7 or not composed),
                "generated program withdrew an issued goal")
    require(lifted <= edits and not (prediction["held"] and edits), "inconsistent prediction")
    require(not prediction["lift_decision"] or
            (command != base and lift_targets and lift_targets <= eligible and lift_targets <= targets),
            "lifted choice missing precommitted targets")
    if command[0] == 7:
        require(not (edits or targets or lift_targets or prediction["held"]), "nonisolated ACTION7")
    return dict(action=list(command), decision=prediction, input=sha256(prior.image).hexdigest(),
                changed=command != base)


def score(stamp, prior, reply):
    """Only the actually issued command receives credit. Unknown is never a hold."""
    prediction = stamp["decision"]
    changed, selected = stamp["changed"], prediction["lift_decision"]
    counts = Counter(commands=1, changed=int(changed), lift_decisions=int(selected),
                     isolated=int(stamp["action"][0] == 7), continuous=int(reply.aligned))
    if not reply.aligned:
        return counts
    truth = visible_truth(prior, reply)
    edits = set(map(tuple, prediction["edits"]))
    lifted = set(map(tuple, prediction["lifted"]))
    invented = set(map(tuple, prediction.get("invented", [])))
    attributable = set(map(tuple, prediction["lift_targets"])) & invented
    counts.update(invented_control=int(bool(attributable)), invented_control_targets=len(attributable),
                  invented_control_hits=len(attributable & truth),
                  invented_issued=int(bool(invented)), invented_writes=len(invented),
                  invented_hits=len(invented & truth), invented_new=len(invented & lifted),
                  invented_new_hits=len(invented & lifted & truth))
    previous = edits - lifted
    counts.update(nonempty=int(bool(truth)), actual=len(truth), writes=len(edits),
                  hits=len(edits & truth), wrong=len(edits - truth), missed=len(truth - edits),
                  exact_nonempty=int(bool(truth) and edits == truth),
                  false_empty=int(not truth and bool(edits)),
                  held=int(prediction["held"]), correct_holds=int(prediction["held"] and not truth),
                  unknown=int(not edits and not prediction["held"]),
                  lifted_steps=int(bool(lifted)), lifted_writes=len(lifted),
                  lifted_hits=len(lifted & truth), lifted_wrong=len(lifted - truth),
                  lifted_clean=int(bool(lifted) and lifted <= truth),
                  gained=int(bool(truth) and edits == truth and previous != truth),
                  lost=int(bool(truth) and previous == truth and edits != truth))
    for name, active, key in [("control", changed, "targets"), ("lift_control", selected, "lift_targets")]:
        targets = prediction[key]
        if active and targets:
            final = reply.image
            matched = sum(final[row * prior.width + column] == observed for column, row, _, observed in targets)
            counts[name + "_steps"] += 1
            counts[name + "_targets"] += len(targets)
            counts[name + "_hits"] += matched
            counts[name + "_complete"] += int(matched == len(targets))
    return counts


@contextmanager
def worker(command, output):
    with (output / "worker.log").open("xb") as log:
        proc = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=log, text=True, encoding="utf-8")

        def send(line, *, answer=True):
            print(line, file=proc.stdin, flush=True)
            if answer:
                response = proc.stdout.readline()
                require(response.endswith("\n"), f"worker lost after {line.split()[0]}, see {log.name}")
                result = json.loads(response)
                require(type(result) is dict, "bad worker record")
                return result

        try:
            require(proc.stdout.readline().strip() == "ready", f"worker startup failed, see {log.name}")
            yield send
            send("quit", answer=False)
            proc.stdin.close()
            require(not proc.stdout.read() and proc.wait() == 0, f"worker did not finish, see {log.name}")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stdin.close()
            proc.stdout.close()


def take(stream, kind, step):
    line = stream.readline()
    require(line.endswith(b"\n"), f"unclosed {kind} at step {step}")
    event = json.loads(line)
    require(event["kind"] == kind and type(event["number"]) is int and event["number"] == step
            and type(event["value"]) is dict, f"crossed {kind} at step {step}")
    return event["value"]


def play(game, steps, sdk, send, stream, meta):
    prior, step = None, 0
    totals, counters, routes = Counter(), Counter(), Counter()
    actions = {f"ACTION{number}": Counter() for number in range(1, 8)}
    while step < steps:
        opening = prior is None or prior.current[0] in ("GAME_OVER", "WIN")
        if opening:
            send("reset", answer=False)
            kind, command = "reset", RESET
            stamp = dict(initial=prior is None)
            totals["resets"] += 1
        else:
            step += 1
            kind = "dispatch"
            decision = send("issue " + " ".join(map(str, prior.menu)))
            stamp = freeze(decision, prior)
            command = tuple(stamp["action"])
            routes[decision["route"]] += 1
            meta.issue(command, (prior.height, prior.width), prior.image)
        issue = Issue(step, command, stamp)
        if sdk is not None:
            append(stream, kind, step, stamp, durable=True)
            # Start a new official instance after a win, retaining the cumulative step count.
            fresh = opening and prior is not None and prior.current[0] == "WIN"
            value = sdk.call(game, Issue(0, RESET, stamp) if fresh else issue)
            append(stream, "receipt", step, value)
        else:
            require(canonical(stamp) == canonical(take(stream, kind, step)), f"decision drift {game} {step}")
            value = take(stream, "receipt", step)
        reply = validate_reply(value, issue, prior)
        require(not opening or reply.current[0] == "NOT_FINISHED", "bad initial observation")
        shape = (reply.height, reply.width)
        if opening:
            meta.start(shape, reply.image)
        else:
            size = reply.width * reply.height
            frames = tuple(reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size))
            meta.settle(command, reply.aligned, shape, frames)
        measurement = Counter() if opening else score(stamp, prior, reply)
        result = send(reply.wire())
        delta = result["counters"]
        require(type(delta) is dict and all(type(amount) in (int, float) for amount in delta.values()),
                "invalid learner counters")
        settled = dict(aligned=reply.aligned, counts=measurement, counters=delta)
        if sdk is not None:
            append(stream, "settlement", step, settled)
        else:
            require(canonical(settled) == canonical(take(stream, "settlement", step)),
                    f"score or counter drift {game} {step}")
        totals.update(measurement)
        counters.update(delta)
        if not opening:
            actions[f"ACTION{command[0]}"].update(measurement)
        prior = reply
    require(totals["commands"] == steps, "short run")
    if sdk is None:
        require(not stream.read(1), "trailing records")
    return dict(counts=totals, counters=counters, routes=routes, actions=actions)


def report(counts):
    def ratio(top, bottom):
        return None if not counts[bottom] else counts[top] / counts[bottom]

    return {
        "实际非重置动作": counts["commands"], "连续可比动作": counts["continuous"],
        "隔离第七动作": counts["isolated"], "无预测步": counts["unknown"],
        "写入精确率": ratio("hits", "writes"), "变化捕获率": ratio("hits", "actual"),
        "非空整步全对率": ratio("exact_nonempty", "nonempty"), "空步误写次数": counts["false_empty"],
        "商算子写入精确率": ratio("lifted_hits", "lifted_writes"),
        "同命令删除提升写入后可归因的非空整步新增": counts["gained"],
        "同命令删除提升写入后可归因的非空整步损失": counts["lost"],
        "实际命令异于基线次数": counts["changed"], "改选目标全部命中率": ratio("control_complete", "control_steps"),
        "商算子改选次数": counts["lift_decisions"], "商算子改选目标全部命中率":
            ratio("lift_control_complete", "lift_control_steps"),
        "控制解释": "目标命中只计有明确目标且连续的实发。未执行的对手命令没有真实结果，无法据此判定独有因果。",
    }


def run(config, output, replay=None):
    config = config.resolve(strict=True)
    settings = tomllib.loads(config.read_text(encoding="utf-8"))
    live = settings["live"]
    reference = ROOT / "config/acceptance/arc_public25.toml"
    expected = tomllib.loads(reference.read_text(encoding="utf-8"))["game_ids"]
    games, steps = live["games"], live["steps"]
    require(len(games) == len(set(games)) == 25 and set(games) == set(expected)
            and type(steps) is int and steps == 50, "requires all 25 official builds, 50 actions each")
    command = [str((config.parent / settings["runtime"]["julia"]).resolve(strict=True)),
               "--startup-file=no", str(DRIVER), str(config)]
    output.mkdir(parents=True, exist_ok=False)
    if replay is None:
        sys.path.insert(0, str((config.parent / live["python_site"]).resolve(strict=True)))
        bundle = (config.parent / live["bundle"]).resolve(strict=True)
        verify_bundle(bundle, games)
        sdk = PublicSDK(bundle, output / "sdk")
        public = output / "public"
        public.mkdir()
    else:
        sdk = None
        original = json.loads((replay / "summary.json").read_bytes())
        require(original["mode"] == "live" and original["complete"] is True, "incomplete original")
        public = replay / "public"
    mode = "live" if replay is None else "replay"
    identity = dict(config=digest(config), driver=digest(ROOT / DRIVER), runner=digest(Path(__file__)),
                    official_builds=digest(PINS))
    sources = [ROOT / "scripts" / ("v22_" + name + ".py") for name in
               ("meta_session", "meta_factor", "meta_native", "meta_kernel",
                "view_construction", "failure_algebra", "relational_learner")]
    identity["method_sources"] = {path.name: digest(path) for path in (*sources, CHECK)}
    if replay is not None:
        require(identity["method_sources"] == original["identity"].get("method_sources"),
                "replay requires the sealed method sources")
    identity["implementation"] = {path.name: digest(path)
                                  for path in sorted((ROOT / "julia/TddESCat/src").glob("*"))
                                  if path.is_file() and path.suffix in (".jl", ".g")}
    save(output / "attempt.json", dict(mode=mode, identity=identity, started_ns=time.time_ns(), games=games))
    totals, diagnostics, by_game, captures = Counter(), Counter(), {}, {}
    actions = {f"ACTION{number}": Counter() for number in range(1, 8)}
    runtime = settings["runtime"]
    roots = [(config.parent / path).resolve(strict=True) for path in runtime["gap_roots"]]
    gap = (config.parent / runtime["gap"]).resolve(strict=True)
    meta_reports = {}
    with native(gap, roots) as gate, worker(command, output) as send:
        require(gate.versions == runtime["versions"], "unexpected native factor packages")
        for game in games:
            path = public / (game + ".jsonl.gz")
            with (gzip.open(path, "xb" if sdk else "rb", compresslevel=3) as stream,
                  (output / (game + ".methods.jsonl")).open("xb") as journal):
                session = Session(gate, journal, live=sdk is not None)
                records = play(game, steps, sdk, send, stream, session)
                meta_reports[game] = session.report()
                require(meta_reports[game]["counts"]["commands"] == steps, "unpaid method")
                if replay is not None:
                    require(meta_reports[game]["transcript"] == original["methods"][game]["transcript"],
                            "method execution drift")
            captures[game] = digest(path)
            if replay is not None:
                require(captures[game] == original["captures"][game] and
                        canonical(records) == canonical(original["by_game"][game]), f"archive drift {game}")
            by_game[game] = records
            totals.update(records["counts"])
            diagnostics.update(records["counters"])
            for action, values in records["actions"].items():
                actions[action].update(values)
            print(mode, game, records["counts"]["commands"], "actions", flush=True)
    require(totals["commands"] == 1250 and identity["config"] == digest(config), "incomplete or changed run")
    require(identity["method_sources"] == {path.name: digest(path) for path in (*sources, CHECK)},
            "method sources changed during use")
    summary = dict(mode=mode, complete=True, identity=identity, captures=captures, by_game=by_game,
                   methods=meta_reports, native_methods=gate.report(),
                   counts=totals, counters=diagnostics, actions=actions, metrics=report(totals))
    if replay is not None:
        for name in ("counts", "counters", "actions", "metrics"):
            require(canonical(original[name]) == canonical(summary[name]), f"summary drift {name}")
    with (output / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(summary["metrics"], ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay", type=Path, help="核对此前实跑目录中的每份冻结预测和回执")
    arguments = parser.parse_args()
    run(arguments.config, arguments.output, arguments.replay)
