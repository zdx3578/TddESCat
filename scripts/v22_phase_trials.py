"""Issue ordinary predictions before a fresh SDK reply on a fixed command schedule."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
import subprocess
from time import time_ns

import numpy as np

from scripts.v21_capture_identity import ROOT, action_category_identity, file_digest
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_reads import GeneratedReadAudit, Prefix
from scripts.v22_operational import action, digest, require
from scripts.v22_phase_contract import contract_at
from scripts.v22_phase_regions import audit_region
from scripts.v22_sdk_branches import versions
from scripts.v22_whole_trials import seal
from tests.bench.v21_common_online import classify
from tests.bench.v21_quotient_live import grid_to_screen
from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK
from tests.bench.v22_generated_reads import SOURCE


def commands(origin, through):
    """Only command packets are decoded. Drop all predictions and labels."""
    require(type(through) is int and through > 0, "missing action budget")
    rows = []
    with gzip.open(origin, "rb") as stream:
        for line in stream:
            if not line.startswith(b'{"kind":"dispatch",'):
                continue
            dispatch = json.loads(line)
            require(dispatch["number"] == len(rows)+1, "unanchored schedule")
            c = dispatch["value"]["action"]
            require(len(c) == 3 and all(type(x) is int for x in c) and 1 <= c[0] <= 6, "isolated or unknown action")
            rows.append(c)
            if len(rows) == through:
                break
    require(len(rows) == through, "insufficient historical commands")
    return rows


def event_key(link, number, reply):
    return digest([link, number, reply])


class Log:
    def __init__(self, stream, stamp, fresh):
        self.stream, self.link, self.fresh, self.tick = stream, stamp, fresh, 0

    def record(self, step, kind, value=None):
        if self.fresh:
            row = dict(previous=self.link, step=step, kind=kind, value=value, ns=time_ns())
            row["digest"] = digest(row)
            self.stream.write(canonical(row)+b"\n")
            self.stream.flush()
        else:
            line = self.stream.readline()
            require(line.endswith(b"\n"), "missing payment")
            row = json.loads(line)
        require(row["kind"] == kind and row["step"] == step and row["previous"] == self.link and
                row["digest"] == digest({k: v for k, v in row.items() if k != "digest"}) and
                type(row["ns"]) is int and row["ns"] > self.tick, "unbound, late or reordered record")
        self.link, self.tick = row["digest"], row["ns"]
        return row["value"]

    def issue(self, step, command, decision=None):
        packet = self.record(step, "issued", dict(command=command, decision=decision))
        if self.fresh:
            os.fsync(self.stream.fileno())
        require(packet["command"] == list(command), "different paid command")
        return packet["decision"]

    def finish(self):
        if not self.fresh:
            require(self.stream.read(1) == b"", "trailing payment")
        return self.link


@contextmanager
def native(out):
    from tddesc_tools.run import julia_command, julia_environment, runtime_paths
    runtime = runtime_paths(ROOT)
    argv = julia_command(ROOT, runtime, "-O0", str(ROOT/"tests/bench/v22_phase_stream.jl"))
    with (out/"native.log").open("x") as err, subprocess.Popen(
            argv, cwd=ROOT, env=julia_environment(runtime), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=err, text=True) as worker:
        def exchange(**message):
            worker.stdin.write(json.dumps(message, separators=(",", ":"))+"\n")
            worker.stdin.flush()
            line = worker.stdout.readline()
            while line and not line.startswith("PHASE "):
                err.write(line)
                line = worker.stdout.readline()
            require(line.startswith("PHASE "), "no native ordered response")
            return json.loads(line.removeprefix("PHASE "))
        try:
            yield exchange
        finally:
            worker.stdin.close()
            code = worker.wait()
            for line in worker.stdout:
                err.write(line)
            require(code == 0, "phase process failed")


def challenge(prefix, plan, actual, proof, totals):
    claim = plan.get("region")
    if claim is None:
        require(proof is None, "unexpected withdrawal")
        return
    result = actual["region"]
    require(result["id"] == proof["id"] == claim["id"] and
            proof["qualified"] is (result["status"] == "supported"), "wrong regional authority")
    sources = sorted({r for o in claim["options"] for r in o["proof"]}) if actual["status"] == "settled" else []
    require([c["ref"] for c in proof["changes"]] == sources, "missing physical withdrawal")
    for row in proof["changes"]:
        totals["withdrawals"] += 1
        root = row["ref"]
        require(row["retired"] == claim["id"], "lost dependency")
        index = next(i for i, r in enumerate(prefix.samples) if r.event == root)
        next_plan = row["restored"]
        if index == len(prefix.samples)-1:
            require(next_plan is None, "issued against a removed current frame")
            totals["closed"] += 1
            continue
        # The immediate follower refers to the withdrawn predecessor too.
        suffix = prefix.samples[index+2:]
        ids = [s.before for s in suffix]+[plan["before"]]
        require(next_plan and next_plan["reads"] == ids and next_plan["anchor"] == ids[0] and root not in ids and
                all(plan[k] == next_plan[k] for k in ("image", "extent", "before", "command", "version")) and
                next_plan["seal"] == digest({k: v for k, v in next_plan.items() if k != "seal"}),
                "rebound an earlier or unauthorized phase source")
        remaining = Prefix(suffix, prefix.current.reshape(plan["extent"]), plan["command"])
        remaining.verify_rows(next_plan, Counter())
        other = audit_region(remaining, next_plan, [claim["id"]], strict=True)
        if not other:
            totals["closed"] += 1
        elif other["status"] == "disputed":
            totals["disputed"] += 1
        else:
            same = any(o["phases"] == q["phases"] and o["words"] == q["words"] and o["kind"] == q["kind"]
                       for o in claim["options"] for q in other["options"])
            totals["rebound" if same else "different"] += 1


def paid(log, game, program, initial, worker, sdk):
    fresh = log.fresh
    reads = GeneratedReadAudit(strict_regions=True)
    finite, totals, examples = FiniteAudit(), Counter(), []
    prior = state = anchor = None
    for n, cmd in enumerate([[*RESET], *program]):
        question = Issue(n, tuple(cmd), {})
        expected = None
        if n:
            require(state.current[0] == "NOT_FINISHED" and cmd[0] in state.menu and
                    grid_to_screen(tuple(cmd), state) == tuple(cmd), "unavailable fixed command")
            if fresh:
                expected = worker(op="ask", step=n, command=cmd)
        ticket = log.issue(n, cmd, expected)
        if n:
            require(ticket["before_ref"] == anchor and list(action(ticket["action"])) == cmd and
                    ticket["scoped_use_version"] == 6, "misbound caller")
            plan = ticket["generated_reads"]
            prefix = Prefix(reads.samples, np.asarray(prior["frame"][-1], dtype=np.uint8), cmd)
            require(plan["seal"] == digest({k: v for k, v in plan.items() if k != "seal"}), "broken native seal")
            audit_region(prefix, plan, (), strict=True)
        else:
            require(ticket is None, "unearned reset prediction")
        # This is the sole dispatch path. The issue was flushed above,
        # including the actual position, plan and complete frozen sources.
        link = log.link
        reply = log.record(n, "reply", sdk.call(game, question) if fresh else None)
        state = validate_reply(reply, question, state)
        ref = event_key(link, n, reply)
        received = None
        if fresh:
            if n:
                received = worker(op="close", step=n, event=ref, visible=reply)
            else:
                received = worker(op="open", event=ref, visible=reply)
        row = log.record(n, "settled", received)
        visible = dict(game_id="anonymous", guid="episode", **reply)
        if not n:
            require(row == dict(anchor=ref, native=initial), "changed native contract")
        else:
            event = dict(event_id=ref, before_ref=anchor, sequence=n, action=ticket["action"])
            boundary = classify(prior, event, visible)
            require(boundary == row["boundary"], "inconsistent receipt domain")
            check = row["check"]
            result = reads.verify(event, ticket, check, prior, visible, boundary)
            capability = finite.verify(event, ticket, check, prior, visible, boundary, reads.predictions)
            totals.update(attempted=1, continuous=int(boundary == "continuous"),
                          finite_uses=len(capability["uses"]), legacy_uses=result["counts"]["uses"])
            totals.update({k: v for k, v in result["counts"].items() if k.startswith("region_")})
            challenge(prefix, plan, check["generated_reads"], row["withdrawal"], totals)
            if "region" in plan:
                r = plan["region"]
                examples.append(dict(step=n, command=cmd, event=ref, before=anchor, paid=r["id"],
                                     outcome=result["region"]["settlement"],
                                     options=[dict(kind=o["kind"], proof=o["proof"], added=o["added"],
                                                   phases=o["phases"], sites=len(o["words"]),
                                                   conflicts=len(o["conflicts"])) for o in r["options"]]))
        prior, anchor = visible, ref
    if fresh:
        require(worker(op="done", steps=len(program)) == dict(steps=len(program), last=anchor), "incomplete closure")
    return dict(totals=dict(totals), examples=examples, last=anchor, chain=log.finish())


def collect(game, through, out, worker=None, sdk=None):
    fresh = worker is not None
    source = SOURCE/(game+".jsonl.gz")
    require(source.parent == SOURCE and not source.is_symlink(), "invalid source")
    program = commands(source, through)
    manifest = out/"intent.json"
    producer = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                if fresh else json.loads(manifest.read_bytes())["producer"])
    require(contract_at(producer), "issuer predates ordered readers")
    expected = action_category_identity()
    intent = dict(producer=producer, sdk=versions(), game=game, source=file_digest(source), commands=program,
                  ordinary_credit=False, authority=False, phase_region_version=1, native=expected)
    stamp = seal(manifest, intent, fresh)
    path = out/"paid.jsonl.gz"
    with gzip.open(path, "xb" if fresh else "rb", compresslevel=3) as raw:
        summary = paid(Log(raw, stamp, fresh), game, program, expected, worker, sdk)
    require(file_digest(manifest) == stamp and file_digest(source) == intent["source"], "changed fixed stimulus")
    result = dict(producer=producer, game=game, authority=False, ordinary_credit=False, intent=stamp,
                  trace=file_digest(path), **summary)
    seal(out/"summary.json", result, fresh)
    return result


def run(game, through, out):
    from scripts.v22_acceptance import plan, verify_bundle
    games, bundle = plan()
    verify_bundle(bundle, games)
    require(game in games and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT),
            "unofficial game or dirty build")
    out.mkdir(parents=True)
    with native(out) as worker:
        return collect(game, through, out, worker, PublicSDK(bundle, out/"sdk"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True)
    parser.add_argument("--through", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    result = (collect if args.inspect else run)(args.game, args.through, args.output)
    print(json.dumps(result["totals"], ensure_ascii=False, sort_keys=True))
