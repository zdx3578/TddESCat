"""Read-only reconstruction of the consumer already announced before the first command."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess

import numpy as np

from scripts.v22_operational import digest, legal, require
from tests.bench.v22_conditional_live import issue
from tests.bench.v22_conditional_opening import cycle, next_menu
from tests.bench.v22_handoff_arms import forecast, sample
from tests.bench.v22_purpose_review import protected


def reverse_menu(previous, frame, menu, budget):
    """Reverse the precommitted cyclic order. Do not inspect previously paid effects."""
    out = next_menu(previous, frame, menu, budget)
    if out is None:
        return None
    ring = cycle(out["basis"])
    first = ring[-(out["index"] % len(ring))-1]
    return dict(out, commands=[first]+[c for c in out["basis"] if c != first])


def guarded(original, caller, natural, continuing, preserves):
    issued = bool(natural and (original == caller or (not continuing and preserves)))
    return (caller if issued else original), issued


def opening(game, history, samples, menu, data, budget):
    claim, observed = data["summary"], data["watch"]
    case = issue(game, history, samples, menu, claim, budget)
    target = case["chosen"]
    command = case["labels"]["ballot"]
    require(bool(target) == bool(observed), "missing or invented consumer")
    if observed:
        require(observed["before"] == case["before"] and observed["selected"] == command
                and observed["authority"] is False and observed["mode"] == target["mode"]
                and observed["use"] == target["use"] and observed["refs"] == target["qualification"]["witnesses"]
                and observed["groups"] == target["qualification"]["groups"]
                and len(set(observed["groups"])) == len(observed["groups"]) and observed["ticket"]
                and set(case["reads"]) <= set(observed["reads"]), "different selected command, context or support")
    return dict(case, first=command, watch=observed)


def verify(case, prior, first, proof, response, samples, grant, menu):
    first_summary, choice = case["original"], case["first"]
    guard = response["guard"]
    require(grant["proof"] == proof and grant["arm"] == choice and guard["progress"] == grant["progress"],
            "different first response")
    old = first_summary["offer"] if first_summary["served"] else None
    if old and old["kind"] == "prepare" and guard["boundary"] == "continuous":
        goal = old["plan"]
        lost = sum(f[y][x] != v for f in first["frame"] for x, y, v in goal["holds"])
        ready = all(first["frame"][-1][y][x] == v for x, y, v in goal["wanted"])
        require(lost == guard["damage"] and guard["handoff"]["status"] ==
                ("violated" if lost else "ready" if ready else "refuted"), "different original preparation")
    later, monitor = response["later"], response["monitor"]
    if not menu:
        require(not later and not monitor and not grant["eligible"], "activated after a boundary")
        return {}
    use = case["chosen"]["use"]
    outcome = monitor["outcome"]
    caller = use["consumer"]
    event = digest([case["prefix"], choice, proof["sha256"], proof["receipt"]])
    stage = grant["stage"]
    reason = stage["applicability"]["new"]["status"] if stage["reason"] == "eligible" else stage["reason"]
    require(later["before"] == event == outcome["event"] and outcome["authority"] is False
            and outcome["consumer"] == caller and monitor["single"] == monitor["complete"] == "withdrawn"
            and outcome["ready"] == grant["eligible"] and reason == outcome["status"],
            "different point of use or crossed continuation")
    scheduled, live = menu["commands"][0], later["ballot"]["selected"]
    require(live in menu["commands"] and later["ballot"]["without"] == scheduled
            and (live == scheduled or (later["offer"] and live == later["offer"]["command"]))
            and later["ballot"]["changed"] == (live != scheduled), "unregistered second command")
    previous = later["offer"] if later["served"] else None
    carried = bool(previous and previous["kind"] == "continue")
    held = previous["plan"]["holds"] if previous and previous["kind"] == "prepare" else []
    maintains = grant["eligible"]
    if maintains and held:
        trial = sample(prior, first, choice, event, case["before"])
        table, _ = forecast([*samples, trial], first, caller)
        maintains = protected(table, held)
    controlled, allowed = guarded(live, caller, grant["eligible"], carried, maintains)
    require(monitor["holds"] == held and monitor["carried"] == carried and monitor["preserves"] == maintains
            and monitor["selected"] == controlled and monitor["admitted"] == allowed,
            "changed competing commitments or permission")
    exact = caller if legal(caller, np.asarray(first["frame"][-1]), first["available_actions"]) else None
    return dict(scheduled=scheduled, original=live, monitor=controlled, physical=exact)


@contextmanager
def process(folder, julia):
    path = folder/"native.jsonl"
    if not julia:
        with path.open() as handle:
            def ask(request, expect=True):
                record = json.loads(next(handle))
                require(record["request"] == digest(request) and expect == ("result" in record), "crossed native claim")
                return record.get("result")
            yield ask
            require(not handle.readline(), "extra native claim")
        return
    root = Path(__file__).resolve().parents[2]
    args = [str(julia), "--startup-file=no", "--project="+str(root/"julia/TddESCat"), "-O0",
            "--compiled-modules=existing", str(Path(__file__).with_name("v22_waiting_arbitration.jl"))]
    with path.open("x") as stream, (folder/"native.log").open("xb") as log, subprocess.Popen(
            args, cwd=root, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
        def send(request, expect=True):
            proc.stdin.write(json.dumps(request)+"\n")
            proc.stdin.flush()
            record = dict(request=digest(request))
            if expect:
                answer = proc.stdout.readline()
                require(answer, "no original ballot, inspect native.log")
                record["result"] = json.loads(answer)
            stream.write(json.dumps(record, separators=(",", ":"))+"\n")
            stream.flush()
            return record.get("result")

        try:
            yield send
        finally:
            proc.stdin.close()
            require(proc.wait() == 0, "original arbiter failed")
