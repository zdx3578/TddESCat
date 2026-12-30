"""Issue ordinary predictions before a fresh SDK reply on a fixed prefix or an autonomously chosen extension."""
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
from scripts.v22_phase_availability import audit_availability
from scripts.v22_phase_contract import availability_at, contract_at, projection_at, verify_version
from scripts.v22_phase_menu import SelectionTotals, select
from scripts.v22_phase_projection import audit_projection
from scripts.v22_phase_questions import challenge_group, discover, unpaired, verify_cut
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
def native(out, *, program="v22_phase_stream.jl"):
    from tddesc_tools.run import julia_command, julia_environment, runtime_paths
    runtime = runtime_paths(ROOT)
    argv = julia_command(ROOT, runtime, "-O0", str(ROOT/"tests/bench"/program))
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


def challenge(prefix, plan, actual, proof, totals, *, strict_projection=True, strict_availability=True):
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
        outcome = verify_cut(prefix, plan, root, row["restored"], strict_projection=strict_projection,
                             strict_availability=strict_availability)
        totals[outcome] += 1


def opening(frame, menu, budget):
    """Choose widely separated visible positions without any historical schedule."""
    from scripts.v22_fresh_regions import seed
    require(type(budget) is int and budget > 0, "invalid opening budget")
    basis = seed(frame, menu)
    # Keep only the minimum distance to the selected set for each candidate.
    remaining = {tuple(c): float("inf") for c in basis["commands"]}
    selected = []
    while remaining and len(selected) < budget:
        c = min(remaining, key=lambda k: (-remaining[k], k))
        selected.append(list(c))
        del remaining[c]
        for x in remaining:
            remaining[x] = min(remaining[x], (x[1]-c[1])**2+(x[2]-c[2])**2)
    return dict(components=basis["components"], ports=len(basis["commands"]), commands=selected)


def refresh(frame, menu, paid, here, lacking=None):
    """A new observation may need different evidence. Never repeat an old command."""
    if 6 not in menu:
        return None
    from scripts.v22_fresh_regions import seed
    basis = seed(frame, menu)
    remaining = set(map(tuple, basis["commands"]))-paid
    if not remaining:
        return None

    def ranking(c):
        if lacking:
            _, x, y = lacking["command"]
            return (x-c[1])**2+(y-c[2])**2, c
        distance = min(((x-c[1])**2+(y-c[2])**2 for a, x, y in here if a == 6), default=0)
        return -distance, c

    chosen = min(remaining, key=ranking)
    return dict(components=basis["components"], ports=len(basis["commands"]), pool=len(remaining),
                same_input=len(here), command=list(chosen))


def paid_loss(plan, settlement, event):
    answer = settlement.get("region")
    if not answer or answer["status"] != "refuted":
        return None
    require(plan["region"]["status"] == "issued" and settlement["status"] == "settled" and
            answer["id"] == plan["region"]["id"] and settlement["source"] == plan["seal"] and
            event == settlement["event"] and len(answer["outcomes"]) == 1 and
            answer["outcomes"][0]["complete"] is False and answer["outcomes"][0]["mismatch"] is not None,
            "unpaid or ambiguous failure cannot wake a new experiment")
    return dict(id=answer["id"], event=event, before=plan["before"], command=plan["command"],
                mismatch=answer["outcomes"][0]["mismatch"])


def paid(log, game, program, initial, worker, sdk, questions=0, *, reset_budget=0, adaptive=False, recover=False,
         balanced=False, menu_budget=0, strict_projection=True, strict_availability=True):
    fresh = log.fresh
    reads = GeneratedReadAudit(strict_regions=True, strict_projection=strict_projection,
                               strict_availability=strict_availability)
    finite, totals, examples = FiniteAudit(), Counter(), []
    phases = SelectionTotals() if strict_projection else None
    prior = state = anchor = None
    history, seeds, completed = set(), None, 0
    trigger = None
    for n in range(1+(menu_budget or reset_budget or len(program))+questions):
        if not menu_budget and ((adaptive and totals["autonomous"] == questions) or
                                (not adaptive and n > len(program)+questions)):
            break
        if reset_budget and 0 < n <= len(program) and (state.current[0] != "NOT_FINISHED" or 6 not in state.menu):
            totals["opening_blocked"] += 1
            break
        proposal = None
        if n and menu_budget:
            packet = log.record(n, "menu", worker(op="menu", step=n) if fresh else None)
            active = state.current[0] == "NOT_FINISHED"
            requested = select(anchor, reads.samples, state.menu) if active else None
            require(digest(packet) == digest(dict(proposal=requested)), "changed menu trial or source")
            if requested is None:
                totals["no_command" if active else "stopped_terminal"] += 1
                break
            cmd = requested["command"]
        elif n > len(program):
            if recover and not adaptive:
                totals["no_refutation"] += 1
                break
            if seeds is None:
                seeds = {s.event for s in reads.samples}
            proposed = worker(op="consider" if adaptive else "discover", step=n) if fresh else None
            packet = log.record(n, "proposal", proposed)
            proposal = packet["proposal"]
            expected_choice = lacking = None
            if 6 in state.menu and state.current[0] == "NOT_FINISHED":
                image = np.asarray(prior["frame"][-1], dtype=np.uint8)
                expected_choice = discover(reads.samples, image, history, seeds, balanced=balanced)
                if balanced and expected_choice and len(seeds) < reset_budget:
                    lacking = unpaired(reads.samples, image)
            due = dict(proposal=expected_choice)
            if lacking:
                due = dict(proposal=None, deferred=expected_choice, lacking=lacking)
                totals["deferred"] += 1
            require(digest(packet) == digest(due), "invented question, cause or ranking")
            if proposal is not None:
                cmd = proposal["command"]
                require(tuple(cmd) not in history and proposal["before"] == anchor, "reused or late command")
            elif adaptive and len(seeds) < reset_budget and state.current[0] == "NOT_FINISHED":
                frame = prior["frame"][-1]
                current = np.asarray(frame, dtype=np.uint8).ravel()
                here = {tuple(s.command) for s in reads.samples if np.array_equal(s.prior, current)}
                sample = refresh(frame, state.menu, history, here, lacking)
                require(digest(log.record(n, "sample", sample)) == digest(sample), "changed sampling opportunity")
                if not sample:
                    totals["no_port"] += 1
                    break
                cmd = sample["command"]
                totals["resampled" if totals["autonomous"] else "initial"] += 1
            else:
                totals["exhausted"] += 1
                break
        else:
            cmd = program[n-1] if n else list(RESET)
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
            claim = audit_region(prefix, plan, (), strict=True)
            audit_projection(prefix, plan, (), strict=strict_projection)
            audit_availability(prefix, plan, reads.availability, (), strict=strict_availability)
            if proposal:
                require(claim and any(o["kind"] == proposal["kind"] and o["added"] > 0 for o in claim["options"]),
                        "new command has no previously missed observation")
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
            if reset_budget and not adaptive:
                sample = opening(reply["frame"][-1], state.menu, reset_budget)
                require(digest(log.record(n, "sample", sample)) == digest(sample), "unbound opening schedule")
                program = sample["commands"]
                totals.update(components=sample["components"], ports=sample["ports"], chosen=len(program))
        else:
            event = dict(event_id=ref, before_ref=anchor, sequence=n, action=ticket["action"])
            boundary = classify(prior, event, visible)
            require(boundary == row["boundary"], "inconsistent receipt domain")
            check = row["check"]
            result = reads.verify(event, ticket, check, prior, visible, boundary)
            capability = finite.verify(event, ticket, check, prior, visible, boundary, reads.predictions)
            totals.update(attempted=1, continuous=int(boundary == "continuous"),
                          finite_uses=len(capability["uses"]), legacy_uses=result["counts"]["uses"])
            totals.update({k: v for k, v in result["counts"].items()
                           if k.startswith(("region_", "phase_projection_", "observation_"))})
            if phases is not None:
                require(bool(plan["phases"]) == ("phase_projection" in result), "incomplete phase coverage")
                phases.record(n, result.get("phase_projection"))
            challenge(prefix, plan, check["generated_reads"], row["withdrawal"], totals,
                      strict_projection=strict_projection, strict_availability=strict_availability)
            if adaptive and proposal is None:
                seeds.add(ref)
            history.add(tuple(cmd))
            completed += 1
            require(("group" in row) == bool(proposal), "missing or extra class withdrawal")
            if "region" in plan:
                r = plan["region"]
                examples.append(dict(step=n, command=cmd, event=ref, before=anchor, paid=r["id"],
                                     outcome=result["region"]["settlement"],
                                     options=[dict(kind=o["kind"], proof=o["proof"], added=o["added"],
                                                   phases=o["phases"], sites=len(o["words"]),
                                                   conflicts=len(o["conflicts"])) for o in r["options"]]))
                if proposal:
                    outcome = result["region"]["settlement"]["status"]
                    totals["autonomous"] += 1
                    totals["autonomous_"+outcome] += 1
                    totals["autonomous_"+proposal["kind"]] += 1
                    totals["new_parents"] += sum(p not in seeds for p in proposal["parents"])
                    if outcome == "supported":
                        totals["autonomous_extra"] += r["options"][0]["added"]
                    if check["generated_reads"]["status"] == "settled":
                        cuts = challenge_group(prefix, plan, seeds, row["group"], totals,
                                               strict_projection=strict_projection, strict_availability=strict_availability)
                    else:
                        require(row["group"] is None, "an unresolved trial acquired an answer")
                        cuts = None
                    examples[-1].update(proposal=proposal, cuts=cuts)
            if recover and not adaptive:
                cause = paid_loss(plan, check["generated_reads"], ref)
                if cause is not None:
                    terms = dict(supplement=reset_budget) if balanced else {}
                    received = worker(op="recover", step=n+1, **terms) if fresh else None
                    require(log.record(n, "recovery", received) == dict(cause=cause), "unbound recovery switch")
                    totals["recovered_after_step"] = n
                    totals["cancelled"] = len(program)-n
                    trigger = dict(cause=cause, next_fixed=program[n] if n < len(program) else None)
                    adaptive = True
                    program = program[:n]
        prior, anchor = visible, ref
    if fresh:
        require(worker(op="done", steps=completed) == dict(steps=completed, last=anchor), "incomplete closure")
    output = dict(totals=dict(totals), examples=examples, last=anchor, chain=log.finish())
    if phases is not None:
        output["phase_projection"] = phases.finish()
    if menu_budget:
        output["menu"] = dict(attempted=completed, budget=menu_budget, state=state.current[0],
                              levels_completed=state.current[1], distinct=len(history))
    if recover:
        output["trigger"] = trigger
    return output


def stimulus(game, through, questions, prefix_ticket):
    require(type(questions) is int and questions >= 0 and type(through) is int and through > 0 and
            bool(questions) == (prefix_ticket is not None), "invalid question assignment")
    if not questions:
        source = SOURCE/(game+".jsonl.gz")
        require(source.parent == SOURCE and not source.is_symlink(), "invalid source")
        return source, commands(source, through), {}
    # The only source is the previously sealed fixed intent. There are no
    # answers, addresses beyond 'through', or targets in this input.
    seed = json.loads(prefix_ticket.read_bytes())
    fields = {"producer", "sdk", "game", "source", "commands", "ordinary_credit", "authority",
              "phase_region_version", "native"}
    require(verify_version(seed, contract_at(seed.get("producer"))), "unverified historical reader")
    if verify_version(seed, projection_at(seed["producer"]), field="phase_projection_version"):
        fields.add("phase_projection_version")
    if verify_version(seed, availability_at(seed["producer"]), field="phase_availability_version"):
        fields.add("phase_availability_version")
    require(set(seed) == fields and seed["game"] == game and
            seed["ordinary_credit"] is False and seed["authority"] is False
            and seed["sdk"] == versions() and seed["native"] == action_category_identity() and
            len(seed["commands"]) == through, "changed or contaminated seed")
    return prefix_ticket, seed["commands"], dict(questions=questions, proposal_version=1)


def collect(game, through, out, worker=None, sdk=None, *, questions=0, prefix_ticket=None, from_reset=False,
            adaptive=False, recover=False, balanced=False, from_menu=False):
    require(not balanced or recover, "coverage requires a paid refutation")
    require(not (adaptive or recover) or from_reset and not (adaptive and recover),
            "choose only one adaptive sampling mode on a fresh reset")
    fresh = worker is not None
    if from_menu:
        require(type(through) is int and through > 0 and not from_reset and type(questions) is int and
                questions == 0 and prefix_ticket is None, "mixed menu or historical stimulus")
        source, program = None, []
        extension = dict(menu_version=1, menu_budget=through)
    elif from_reset:
        require(type(through) is int and through > 0 and type(questions) is int and questions > 0 and
                prefix_ticket is None, "historical stimulus or missing reset budget")
        source, program = None, []
        extension = dict(questions=questions, proposal_version=2 if balanced else 1,
                         opening_version=3 if recover else 2 if adaptive else 1,
                         opening_budget=through)
    else:
        source, program, extension = stimulus(game, through, questions, prefix_ticket)
    manifest = out/"intent.json"
    producer = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                if fresh else json.loads(manifest.read_bytes())["producer"])
    require(contract_at(producer), "issuer predates ordered readers")
    strict_projection = projection_at(producer)
    strict_availability = availability_at(producer)
    require(strict_projection or not from_menu, "menu predates phase projection")
    if strict_projection:
        extension["phase_projection_version"] = 1
    if strict_availability:
        extension["phase_availability_version"] = 1
    expected = action_category_identity()
    intent = dict(producer=producer, sdk=versions(), game=game, source=file_digest(source) if source else None,
                  commands=program, ordinary_credit=False, authority=False, phase_region_version=1,
                  native=expected, **extension)
    if not fresh:
        recorded = json.loads(manifest.read_bytes())
        verify_version(recorded, True)
        verify_version(recorded, strict_projection, field="phase_projection_version")
        verify_version(recorded, strict_availability, field="phase_availability_version")
        require(digest(recorded) == digest(intent), "altered issuer or trial option")
    stamp = seal(manifest, intent, fresh)
    path = out/"paid.jsonl.gz"
    with gzip.open(path, "xb" if fresh else "rb", compresslevel=3) as raw:
        summary = paid(Log(raw, stamp, fresh), game, program, expected, worker, sdk, questions,
                       reset_budget=through if from_reset else 0, adaptive=adaptive, recover=recover, balanced=balanced,
                       menu_budget=through if from_menu else 0, strict_projection=strict_projection,
                       strict_availability=strict_availability)
    require(file_digest(manifest) == stamp and (not source or file_digest(source) == intent["source"]),
            "changed fixed stimulus")
    result = dict(producer=producer, game=game, authority=False, ordinary_credit=False, intent=stamp,
                  trace=file_digest(path), **summary)
    seal(out/"summary.json", result, fresh)
    return result


def run(game, through, out, *, questions=0, prefix_ticket=None, from_reset=False, adaptive=False, recover=False,
        balanced=False, from_menu=False):
    from scripts.v22_acceptance import plan, verify_bundle
    games, bundle = plan()
    verify_bundle(bundle, games)
    require(game in games and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT),
            "unofficial game or dirty build")
    out.mkdir(parents=True)
    with native(out) as worker:
        return collect(game, through, out, worker, PublicSDK(bundle, out/"sdk"),
                       questions=questions, prefix_ticket=prefix_ticket, from_reset=from_reset,
                       adaptive=adaptive, recover=recover, balanced=balanced, from_menu=from_menu)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True)
    parser.add_argument("--through", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--questions", type=int, default=0)
    parser.add_argument("--prefix-ticket", type=Path)
    parser.add_argument("--from-reset", action="store_true", help="derive initial commands from the public opening")
    parser.add_argument("--from-menu", action="store_true", help="sample adjacent commands from the current menu")
    parser.add_argument("--adaptive", action="store_true", help="take a new sample only when no question is open")
    parser.add_argument("--recover", action="store_true", help="start active resampling on first paid refutation")
    parser.add_argument("--balanced", action="store_true", help="seek unsupported classes before repeating one axis")
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    operation = collect if args.inspect else run
    result = operation(args.game, args.through, args.output, questions=args.questions,
                       prefix_ticket=args.prefix_ticket, from_reset=args.from_reset, adaptive=args.adaptive,
                       recover=args.recover, balanced=args.balanced, from_menu=args.from_menu)
    print(json.dumps(result["totals"], ensure_ascii=False, sort_keys=True))
