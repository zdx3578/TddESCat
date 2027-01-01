"""One public interface, strictly sequential proposal, issue and payment.

All generators remain separate interpreters with blank initial libraries.
They receive numbers and relation rows. Only the judge knows the schedule,
game identity, progress, controls and scoring files. No alternative command
ever reads a receipt. The known solver never supplies a candidate program.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns
import tomllib

from tests.bench.v21_unseen_protocol import (
    RESET,
    Issue,
    canonical,
    digest,
    events,
    require,
    save,
    validate_reply,
)
from tests.bench.v21_unseen_stream import PublicSDK, append
from tests.bench.v22_directed_live import Schedule, grid_to_screen, sha, verify_bundle, git
from tests.bench.v22_relational_process import ROOT, LEARNER, NATIVE, CONTROL, Panel, controls
from tests.bench.v22_path_study import ACTOR, archived

CONFIG = ROOT / "config/v22_blind.toml"


def specification(stage):
    spec = tomllib.loads(CONFIG.read_text())
    public = tomllib.loads((CONFIG.parent / spec["public"]).read_text())
    games = tomllib.loads((CONFIG.parent / public["suite"]).read_text())["game_ids"]
    require(
        len(set(games)) == len(games) == 25 and spec["groups"] == ["learn", "cut"] and spec["version"] == 1,
        "invalid cohort",
    )
    v = public["versions"]
    return dict(
        config=spec,
        slots=games,
        stage=stage,
        steps=public["stages"][stage],
        versions=[v[k] for k in ("gap", "cap", "finsets_for_cap")],
        interval=public["stages"]["diagnosis"],
        authority=False,
        control=False,
        active="learn",
        questions="separate finite fibre outputs",
        shared=True,
        scope="known bounded solver, typed synthesis, deletion, direct memory and revision consensus",
        progress_source="FrameDataRaw.levels_completed",
    )


def bind(files):
    return {str(f.relative_to(ROOT)): digest(f) for f in files}


def sources():
    return sorted(
        [
            CONFIG,
            Path(__file__),
            ACTOR,
            LEARNER,
            NATIVE,
            CONTROL,
            Path(__file__).with_name("v22_blind_review.py"),
            Path(__file__).with_name("v22_blind_terms.py"),
        ]
    )


def registration(stage, bundle, julia, gap, rehearsal):
    identity = specification(stage)
    files = sources()
    if not rehearsal:
        require(not git("status", "--porcelain"), "uncommitted discovery code")
        verify_bundle(bundle, identity["slots"])
    return dict(
        identity,
        history=rehearsal,
        sdk=version("arc-agi"),
        engine=version("arcengine"),
        gap=digest(gap),
        julia=subprocess.check_output([julia, "--version"], text=True).strip(),
        sources=bind(files),
        build=git("rev-parse", "HEAD"),
        tree=git("rev-parse", "HEAD^{tree}"),
    )


def separation(offers):
    # Here all competitors predict the same typed endpoint. Distinct
    # defined sets are mutually exclusive. Every unlisted feedback leaves
    # at most the undefined competitors. A repeated syntax adds no votes.
    probes = []
    for order, item in enumerate(offers):
        cmd = item["command"]
        if cmd[0] == 7:
            continue
        for k, u in item["fibres"].items():
            alternatives = sorted(set(u["alternatives"]))
            n = len(alternatives)
            if n >= 2 and not u["undefined"]:
                rank = (n - 1, -order, -int(k))
                probes.append(
                    (
                        rank,
                        dict(
                            command=cmd,
                            fibre=int(k),
                            answers=alternatives,
                            plan=u["plan"],
                            worst_remaining=1,
                            pairs=n * (n - 1) // 2,
                        ),
                    )
                )
    return max(probes, key=lambda x: x[0])[1] if probes else None


def compress(predictions):
    """The official score is for an entire fibre. Keep its exact set digest."""
    frozen = {}
    for key, rows in predictions.items():
        if rows is not None:
            require(
                all(len(p) == 2 and all(type(x) is int and 0 <= x < 64 for x in p) for p in rows)
                and all(a < b for a, b in zip(rows, rows[1:])),
                "invalid set forecast",
            )
        frozen[key] = None if rows is None else sha(rows)
    return frozen


def mask(menu):
    return sum(1 << code for code in menu)


class Bench:
    def __init__(self, stack, config, output, julia, gap):
        self.groups = config["config"]["groups"]
        self.event = 0
        self.control, info = controls(stack, julia, ROOT, output)
        require(info["versions"] == config["versions"], "wrong native control")
        self.hands = {}
        self.times = Counter()
        for lane, actor in (("induce", LEARNER), ("diagram", ACTOR)):
            for arm in self.groups:
                dest = output / (lane + "-" + arm)
                dest.mkdir()
                panel = Panel(stack, gap, dest, (arm,), generator=actor)
                require(panel.versions[1:] == config["versions"], "different factor backend")
                self.hands[lane, arm] = panel

    def query(self, lane, arm, **message):
        t = perf_counter_ns()
        result = self.hands[lane, arm].ask(arm, **message)
        self.times[lane + "/" + arm + "/" + message["op"]] += perf_counter_ns() - t
        return result

    def control_step(self, op, **data):
        t = perf_counter_ns()
        row = self.control.exchange(dict(data, op=op))
        self.times["control/" + op] += perf_counter_ns() - t
        return row

    def start(self, before, new, slot):
        image = before.image
        shape = [before.height, before.width]
        require(shape == [64, 64], "wrong public shape")
        for lane, arm in self.hands:
            info = self.query(lane, arm, op="start", shape=shape, data=list(image), new=new)
            require(info.get("site", info.get("origin")) == slot + 1, "crossed source")
        require(
            self.control_step("start", height=shape[0], width=shape[1], data=image.hex())
            == {"started": True},
            "failed to align",
        )

    def prepare(self, prior, base, commands, remaining):
        self.times.clear()
        self.event += 1
        n = self.event
        pre = {arm: self.query("induce", arm, op="ask", commands=commands) for arm in self.groups}
        require(
            all(
                x["event"] == n and [tuple(z["command"]) for z in x["offers"]] == commands
                for x in pre.values()
            ),
            "foreign offer",
        )
        panel = sha(pre["learn"])
        probe = separation(pre["learn"]["offers"])
        ballot = self.control_step(
            "propose", base=base, panel=panel, probe=probe, mask=mask(prior.menu), event=n
        )
        cmd = grid_to_screen(ballot["data"]["selected"], prior)
        require(
            cmd in commands and (cmd == base or probe and list(cmd) == probe["command"]), "changed binding"
        )
        rated = {}
        for arm in self.groups:
            ticket = self.query("induce", arm, op="select", command=cmd)
            require(ticket["event"] == n and tuple(ticket["command"]) == cmd, "unselected prediction")
            rated[arm] = compress(ticket["answers"])
        diagrams = {arm: self.query("diagram", arm, op="issue", command=cmd) for arm in self.groups}
        control = self.control_step(
            "select", event=n, command=cmd, mask=mask(prior.menu), remaining=remaining, seal=ballot["seal"]
        )
        require(control["event"] == n and all(z["event"] == n for z in diagrams.values()), "late control")
        return dict(
            event=n,
            commands=commands,
            base=base,
            probe=probe,
            panel=panel,
            command=cmd,
            ballot=ballot,
            offers=pre,
            answers=rated,
            diagrams=diagrams,
            control=control,
            ns=dict(self.times),
        )

    def pay(self, command, answer):
        self.times.clear()
        n = self.event
        area = answer.height * answer.width
        blocks = [answer.pixels[j : j + area] for j in range(0, len(answer.pixels), area)]
        advance = answer.aligned
        frames = [list(x) for x in blocks]
        control = self.control_step("pay", event=n, frames=[x.hex() for x in blocks], continuous=advance)
        transitions = {
            arm: self.query("induce", arm, op="pay", event=n, frames=frames, continuous=advance)
            for arm in self.groups
        }
        diagrams = {
            arm: self.query(
                "diagram", arm, op="pay", event=n, command=command, data=frames[-1], continuous=advance
            )
            for arm in self.groups
        }
        require(
            all(v["event"] == n for v in [control, *transitions.values(), *diagrams.values()]),
            "unpaid learner",
        )
        return dict(
            event=n,
            aligned=advance,
            transitions=transitions,
            diagrams=diagrams,
            control=control,
            ns=dict(self.times),
        )

    def finish(self):
        for lane, arm in self.hands:
            require(self.query(lane, arm, op="finish") == dict(closed=self.event), "incomplete learner")
        require(self.control_step("finish") == dict(closed=self.event), "incomplete control")

    def close(self):
        for panel in self.hands.values():
            panel.close(self.event)
        require(self.control_step("end") == dict(closed=self.event), "broken protocol")


def display(game, number, counters):
    print(game, number, json.dumps(dict(counters), separators=(",", ":")), flush=True)


def play(bench, identity, slot, sdk, out):
    game = identity["slots"][slot]
    path = out / (game + ".jsonl.gz")
    schedule = sdk if identity["history"] else Schedule(identity["config"]["study"], slot)
    remaining = identity["steps"]
    prior = None
    number = 0
    begin = True
    first = True
    samples = Counter()
    usage = Counter()
    with gzip.open(path, "xb", compresslevel=2) as stream:
        while remaining > 0 and not (prior and prior.current[0] == "WIN"):
            if not prior or prior.current[0] == "GAME_OVER":
                req = Issue(number, RESET, {})
                append(stream, "reset", number, {}, durable=True)
                anchor = sdk.call(game, req)
                prior = validate_reply(anchor, req, prior)
                append(stream, "anchor", number, anchor)
                begin = True
            if begin:
                bench.start(prior, first, slot)
                begin = first = False
            commands, base = schedule.offer(prior)
            t = perf_counter_ns()
            decision = bench.prepare(prior, base, commands, remaining)
            cost = perf_counter_ns() - t
            number += 1
            remaining -= 1
            packet = dict(dispatch=decision, prepare_ns=cost, seal=sha(decision))
            append(stream, "dispatch", number, packet, durable=True)
            action = decision["command"]
            issue = Issue(number, action, {})
            raw = sdk.call(game, issue)
            answer = validate_reply(raw, issue, prior)
            append(stream, "receipt", number, raw)
            t = perf_counter_ns()
            settled = bench.pay(action, answer)
            paid = dict(payment=settled, seal=packet["seal"], pay_ns=perf_counter_ns() - t)
            append(stream, "paid", number, paid)
            begin = not answer.aligned
            for k in range(1, 8):
                name = (
                    "unavailable"
                    if k not in prior.menu
                    else "sent"
                    if k == action[0]
                    else "available_not_sent"
                )
                usage[f"{k}/{name}"] += 1
            for arm, trial in settled["transitions"].items():
                for row in trial["settlements"].values():
                    usage[f"{action[0]}/{arm}/" + row["verdict"]] += 1
            samples.update(
                actions=1,
                continuous=int(answer.aligned),
                opportunities=int(decision["probe"] is not None),
                changed=int(action != base),
                settled=int(settled["control"]["outcome"]["valid"]),
            )
            prior = answer
            if number % identity["interval"] == 0 or not remaining or prior.current[0] == "WIN":
                display(game, number, usage)
                usage.clear()
        if not begin:
            bench.finish()
    return dict(game=game, steps=number, progress=prior.current[1], counts=samples, raw=digest(path))


class Archive:
    """Rehearsal uses exclusively the command actually present in the file."""

    def __init__(self, file):
        self.stream = events(file)
        self.raw = iter_records(file)
        self.issue = None

    def offer(self, prior):
        self.issue = next(self.stream)
        require(isinstance(self.issue, Issue), "missing dispatch")
        cmd = grid_to_screen(self.issue.command, prior)
        return [cmd], cmd

    def call(self, game, request):
        if request.command == RESET:
            self.issue = next(self.stream)
        require(request.command == self.issue.command and request.step == self.issue.step, "counterfactual")
        actual = next(self.stream)
        raw = next(self.raw)
        require(
            bytes([p for image in raw["frame"] for row in image for p in row]) == actual.pixels,
            "reordered history",
        )
        return raw


def iter_records(path):
    with gzip.open(path, "rb") as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "receipt":
                yield row["value"]


def collect(args):
    destination = args.output.resolve()
    require(not destination.is_relative_to(ROOT), "external evidence directory required")
    julia, gap, bundle = (a.resolve() for a in (args.julia, args.gap, args.bundle))

    def pins():
        return registration(args.stage, bundle, julia, gap, args.rehearsal)

    identity = pins()
    files = {}
    if args.rehearsal:
        archives = archived("final")
        files = {p.name.removesuffix(".jsonl.gz"): p for p in archives}
        require(set(identity["slots"]) == set(files), "incomplete replay")
    destination.mkdir(parents=True, exist_ok=False)
    out = destination / "public"
    out.mkdir()
    seal = sha(identity)
    save(destination / "registration.json", dict(seal=seal, declaration=identity))
    print("registered", seal, flush=True)
    entries = []
    with ExitStack() as stack:
        bench = Bench(stack, identity, destination, julia, gap)
        with (destination / "progress.jsonl").open("xb") as progress:
            for i, game in enumerate(identity["slots"]):
                sdk = (
                    Archive(files[game]) if args.rehearsal else PublicSDK(bundle, destination / "sdk" / game)
                )
                result = play(bench, identity, i, sdk, out)
                entries.append(result)
                progress.write(canonical(result) + b"\n")
                progress.flush()
        bench.close()
        require(sum(z["steps"] for z in entries) == bench.event, "event mismatch")
    require(identity == pins(), "build changed")
    result = dict(seal=seal, receipts=sha(entries), games=len(entries), steps=bench.event, complete=True)
    save(destination / "completed.json", result)
    print(result, flush=True)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--julia", type=Path, required=True)
    cli.add_argument("--gap", type=Path, required=True)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--rehearsal", action="store_true")
    cli.add_argument("--stage", choices=("diagnosis", "public50"), required=True)
    cli.add_argument("output", type=Path)
    collect(cli.parse_args())


if __name__ == "__main__":
    main()
