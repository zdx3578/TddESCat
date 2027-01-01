"""One sequential official session per arm and build. No cross-arm teaching."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import random
import subprocess
import sys
from time import perf_counter_ns
import tomllib

from tests.bench.v21_quotient_live import verify_bundle, grid_to_screen
from tests.bench.v21_unseen_protocol import RESET, Issue, canonical, digest, require, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK, append
from scripts.v22_directed_receipts import configuration, verify, verify_service

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT/"config/v22_reverse.toml"


def sha(value):
    return sha256(canonical(value)).hexdigest()


def declaration(config):
    block = tomllib.loads(config.read_text())
    config_dir = config.parent
    study = block["study"]
    require(study["version"] == 1 and sorted(study["arms"]) == list(range(8)), "incomplete comparison")
    configuration(block["direction"])
    public_path = config_dir/study["public"]
    public = tomllib.loads(public_path.read_text())
    suite_path = config_dir/public["suite"]
    suite = tomllib.loads(suite_path.read_text())
    games = suite["game_ids"]
    require(len(set(games)) == len(games) == 25 and public["stages"]["diagnosis"] == 5, "wrong panel")
    return block, public, games


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def register(config, julia, stage, bundle):
    block, public, games = declaration(config)
    verify_bundle(bundle, games)
    require(not git("status", "--porcelain"), "freeze in a clean implementation tree")
    path = (config.parent/block["study"]["worker"]).resolve(strict=True)
    return dict(commit=git("rev-parse", "HEAD"), tree=git("rev-parse", "HEAD^{tree}"),
                config=digest(config), settings=block,
                driver=digest(path), runner=digest(Path(__file__)),
                sdk=version("arc-agi"), engine=version("arcengine"),
                julia=subprocess.check_output([julia, "--version"], text=True).strip(),
                stage=stage, slots=games, steps=public["stages"][stage],
                interval=public["stages"]["diagnosis"], versions=public["versions"],
                progress_source="FrameDataRaw.levels_completed", solver="coverage and reverse experiment",
                purpose="directed local forecast and question arbitration", control=False)


@contextmanager
def client(output, julia, config, worker, build):
    command = [str(julia), "--threads=1", "--startup-file=no", "--compiled-modules=existing",
               "--project=julia/TddESCat", "-O0", str(worker), str(config), build]
    with (output/"worker.log").open("xb") as log:
        learner = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        def read():
            line = learner.stdout.readline()
            require(line, "worker stopped, see worker.log")
            return json.loads(line)
        def request(**x):
            learner.stdin.write(canonical(x)+b"\n")
            learner.stdin.flush()
            return read()
        try:
            require(read() == {"status": "ready", "build": build}, "wrong learner")
            yield request
        finally:
            learner.stdin.close()
            learner.stdout.close()
            status = learner.wait(timeout=60)
            if status != 0:
                detail = (output/"worker.log").read_text(errors="replace")[-2800:]
                if sys.exc_info()[0] is None:
                    raise RuntimeError("worker failed\n"+detail)
                print(detail, file=sys.stderr)


class Schedule:
    """Only menu, public dimensions, preregistered seed and ordinal.
    Include isolated commands, and bind each proposed click to a concrete pixel."""
    def __init__(self, spec, slot):
        self.spec = spec
        self.rng = random.Random(sha([spec["seed"], slot]))
        self.todo = []
        self.last = ()

    def offer(self, prior):
        menu = tuple(sorted(prior.menu))
        if self.last != menu or not self.todo:
            self.last = menu
            self.todo = list(menu)
            self.rng.shuffle(self.todo)
            self.todo = [i for i in self.todo for _ in range(self.rng.choice(self.spec["repeat"]) if i < 6 else 1)]
        code = self.todo.pop()
        commands = [(i,-1,-1) for i in menu if i != 6]
        if 6 in menu:
            points = self.rng.sample(range(prior.width * prior.height), self.spec["click_samples"])
            commands.extend((6, q % prior.width, q // prior.width) for q in points)
        commands = [grid_to_screen(c, prior) for c in commands]
        base = next(c for c in commands if c[0] == code)
        if code == 7:
            commands = [base]
        return commands, base


def effects(prior, answer, cmd):
    if answer.aligned:
        return "continuous"
    if cmd[0] == 7:
        return "isolated"
    if prior.current[1] != answer.current[1]:
        return "level_boundary"
    if answer.current[0] != "NOT_FINISHED":
        return "terminal"
    return "reset"


def public(value):
    # This client opens one official game per arm. Session identity is
    # checked here. Only an anonymous continuity flag travels to Julia.
    return dict(value, game_id="same", guid="same")


def verify_one(settings, value, reply, offer, settle, event):
    issued = offer["issue"]
    header, order = issued["header"], issued["order"]
    arb = offer["arbitration"]
    decision = dict(reverse_experiment=issued, step_review={"directed": issued["seal"]},
                    task_arbitration=arb)
    check = dict(reverse_experiment=settle)
    verify(settings, event, decision, check, public(value), public(reply), read=True)
    contracts = [c for c in arb["contracts"] if "reverse_probe" in c]
    require(len(contracts) == int(order["served"]), "contract mismatch")
    for c in contracts:
        verify_service(decision, c, event, check)
    if "target" in header:
        raw = offer["conditions"]
        require(header["directions"] == sha(raw) and raw["before"] == header["before"]
                and header["menu"] == raw["menu"] and
                [r["id"] for r in offer["definitions"]] == header["programs"],
                "different condition or predicate list")
        for definition in offer["definitions"]:
            if definition["mode"] == "revision":
                continue
            p = header["target"]
            predicate = sha(definition["formula"])
            key = sha([p["scope"], "endpoint", "1", predicate, p["effect"], definition["mode"]])
            require(definition["id"] == "implication/"+key, "changed program identity")
        if offer["calibration"]:
            index = header["menu"].index(order["selected"])
            score = offer["calibration"]
            require(sha([score["data"], score["sources"]]) == header["scores"][index],
                    "score sources changed")


def play(request, out, sdk, identity, arm, game, slot):
    schedule = Schedule(identity["settings"]["study"], slot)
    expected = dict(identity["settings"]["direction"], numerical=bool(arm&1),
                    goal=bool(arm&2), structural=bool(arm&4))
    require(request(kind="begin", arm=arm) == dict(status="started", options=expected), "wrong controls")
    before = prior = visible = None
    counts = Counter()
    actions = {i:Counter() for i in range(1, 8)}
    number = 0
    path = out/f"{game}-{arm}.jsonl.gz"
    with gzip.open(path, "xb", compresslevel=2) as stream:
        while number < identity["steps"]:
            if prior and prior.current[0] == "WIN":
                break
            if prior is None or prior.current[0] == "GAME_OVER":
                issue = Issue(number, RESET, {})
                append(stream, "reset", number, {}, durable=True)
                visible = sdk.call(game, issue)
                prior = validate_reply(visible, issue, prior)
                append(stream, "anchor", number, visible)
                before = sha([before, RESET, visible["frame"], prior.menu])
                require(request(kind="reset", event=before, image=visible["frame"][-1])["status"] == "observed",
                        "lost anchor")
            commands, base = schedule.offer(prior)
            started = perf_counter_ns()
            offer = request(kind="offer", commands=commands, base=base, before=before, remaining=identity["steps"]-number)
            elapsed = perf_counter_ns() - started
            command = grid_to_screen(offer["command"], prior)
            require(command in commands and offer["issue"]["order"]["without"] == list(base), "foreign vote")
            number += 1
            append(stream, "dispatch", number, dict(offer=offer, commands=commands, base=base,
                   prepare_ns=elapsed), durable=True)
            issue = Issue(number, command, {})
            reply = sdk.call(game, issue)
            answer = validate_reply(reply, issue, prior)
            append(stream, "receipt", number, reply)
            event_id = sha([before, command, reply["frame"], answer.menu])
            boundary = effects(prior, answer, command)
            started = perf_counter_ns()
            result = request(kind="pay", event=event_id, echo=command, frames=reply["frame"], boundary=boundary)
            elapsed = perf_counter_ns() - started
            actual = dict(id=command[0], **reply["action_input"]["data"])
            event = dict(event_id=event_id, before_ref=before, action=actual)
            packet = result["result"]
            append(stream, "settlement", number, dict(payment=result, event=event, boundary=boundary, pay_ns=elapsed))
            verify_one(expected, visible, reply, offer, packet, event)
            for i, a in actions.items():
                if i not in prior.menu:
                    a["unavailable"] += 1
                elif i != command[0]:
                    a["available_not_sent"] += 1
                else:
                    a["sent"] += 1
                    y, pred = packet["measured"], packet["prediction"]
                    a["forecast"] += pred is not None
                    a["measurable"] += y is not None
                    a["uncovered" if packet["problem"] is None else "incomparable" if y is None else
                      "abstained" if pred is None else "matched" if y == pred else "wrong"] += 1
            before, prior, visible = event_id, answer, reply
            counts.update(steps=1, issued=packet["served"], changed=packet["changed"],
                          measurable=packet["measured"] is not None, denied=len(packet["denied"]),
                          updated=packet["score"]["status"]=="updated", revisions=len(packet["traces"]),
                          retried=len(packet["retry"]))
            if number % identity["interval"] == 0:
                print(arm, game, number, json.dumps(dict(counts=counts, actions=actions)), flush=True)
                for a in actions.values():
                    a.clear()
    require(request(kind="end") == dict(status="closed", receipts=number), "unbalanced episode")
    return dict(game=game, arm=arm, counts=counts, raw=digest(path), progress=prior.current[1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--julia", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--stage", choices=("diagnosis", "public50"), default="diagnosis")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    bundle = args.bundle.resolve()
    julia = args.julia.resolve()
    spec = register(CONFIG, julia, args.stage, bundle)
    seal = sha(spec)
    output.mkdir(parents=True, exist_ok=False)
    out = output/"public"
    out.mkdir()
    worker = (CONFIG.parent/spec["settings"]["study"]["worker"]).resolve(strict=True)
    (output/"registration.json").write_bytes(canonical(dict(seal=seal, declaration=spec)))
    print("registered", seal, flush=True)
    rows = []
    with client(output, julia, CONFIG, worker, spec["commit"]) as request, (output/"progress.jsonl").open("xb") as log:
        for arm in spec["settings"]["study"]["arms"]:
            opened = request(open=arm)
            versions = spec["versions"]
            require(opened == dict(status="open", arm=arm, versions=[versions[k] for k in
                    ("gap", "cap", "finsets_for_cap")]), "unexpected native backend")
            for slot, game in enumerate(spec["slots"]):
                sdk = PublicSDK(bundle, output/"sdk"/game/str(arm))
                row = play(request, out, sdk, spec, arm, game, slot)
                rows.append(row)
                log.write(canonical(row)+b"\n")
                log.flush()
            require(request(kind="close") == {"status": "released"}, "worker not released")
    require(spec == register(CONFIG, julia, args.stage, bundle), "registration changed")
    result = dict(seal=seal, count=len(rows), steps=sum(x["counts"]["steps"] for x in rows),
                  receipts=sha(rows), complete=True)
    (output/"completed.json").write_bytes(canonical(result))
    print(result, flush=True)


if __name__ == "__main__":
    main()
