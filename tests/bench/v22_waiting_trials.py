"""Prospective fixed-first challenge against the original paid native continuation.

The reverse ordered-pair trajectory is the sole history. The original winner
is paid before the original arbiter selects the next command. If legal, the
same waiting consumer and an identical subsequent action are separately
measured. The monitor cannot vote on the first command.
"""
import argparse
from contextlib import nullcontext
from pathlib import Path

import numpy as np

from scripts.v21_collect import plan
from scripts.v22_forks import file_digest, official, read, timeline
from scripts.v22_operational import digest, legal, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_conditional_live import Live, append, authorize, git
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_dispatch_sources import screen
from tests.bench.v22_generated_prefix import compact, command as echo, raw_samples
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_public_control_value import membership
from tests.bench.v22_waiting_check import opening, process, reverse_menu, verify


REFERENCE = "d1d96b3ea06385e9e3abe17308dfe852483e82f2e422b2888677ab366b455f9f"


def overlap(game, address, original, earlier):
    return [kind for kind, catalog in (("development", original), ("measurement", earlier))
            if address in catalog[game]]


def appointment(case, prior, first):
    if not first or not continuous(prior, first) or case["remaining"] < 2:
        return None, None
    menu, frame, budget = first["available_actions"], first["frame"][-1], case["budget"]
    next_choice = reverse_menu(case["menu"], frame, menu, budget)
    if not next_choice or case["remaining"] < 3:
        return next_choice, None
    # Fix the third command before observing any second action. Future menu
    # changes can veto its execution, never select a nicer replacement.
    later = reverse_menu(next_choice, frame, menu, budget)
    return next_choice, later["commands"][0]


def after_request(case, prior, first, use):
    menu, trailing = appointment(case, prior, first)
    return dict(menu=menu, commands=menu["commands"] if menu else [], caller=use["consumer"], trailing=trailing)


def continuation(order, first, second):
    if not second:
        return "unmatched"
    if not continuous(first, second):
        return "boundary"
    cmd = order["trailing"]
    if cmd is None:
        return "budget"
    return "issue" if legal(cmd, np.asarray(second["frame"][-1]), second["available_actions"]) else "illegal"


def price(order, before, first, second, *follow):
    require(len(follow) <= 1, "uncapped continuation")
    last = follow[0] if follow else second
    require(not follow or (second and (not last or list(echo(last)) == order["trailing"])), "changed third action")
    require(not second or list(echo(second)) in order["commands"].values(), "changed second action")
    exposed = dict(cost=(2+len(follow)) if last else None,
                   progress=last["levels_completed"]-before["levels_completed"] if last else None)
    if (not last or not continuous(before, first) or not continuous(first, second)
            or (follow and not continuous(second, last))):
        return dict(**exposed, whole=None, attained=None, earned=None, members=None)
    use = order["end"]
    command = list(echo(second))
    monitor, grant = order["reply"]["monitor"], order["permit"]
    check = grant["check"]
    frames = first["frame"]+second["frame"]+(last["frame"] if follow else [])
    members = membership(use["output"], before["frame"][-1], frames)
    earlier = check["throughout"]+check["endpoint"]
    later = sum(f[y][x] != v for f in second["frame"] for x, y, v in monitor["holds"])
    displaced = monitor["carried"] and command != order["commands"]["original"]
    whole = members["newly_complete"]
    safe = not (earlier or later or displaced)
    achieved = whole and safe
    at_second = achieved if not follow else safe and membership(
        use["output"], before["frame"][-1], first["frame"]+second["frame"])["newly_complete"]
    earned = achieved and at_second and command == use["consumer"] and grant["eligible"] and monitor["admitted"]
    return dict(**exposed, whole=whole, attained=achieved, earned=earned, members=members,
                retained=at_second and achieved, later_only=achieved and not at_second, lost_later=at_second and not achieved,
                first_damage=earlier, second_damage=later, displaced=displaced, damage=earlier+later,
                second_checked=len(second["frame"])*len(monitor["holds"]),
                **{k: members[k] for k in ("new", "lost", "outside", "visits", "transient")})


class Strong(Live):
    def reserve(self, case, issued, history, samples, actor):
        game, selected = case["game"], case["first"]
        before = history[-1]["response"]
        paid, first = self.submit(game, history, selected, issued)
        require(first, "unmatched paid first command")
        event = digest([case["prefix"], selected, paid["sha256"], paid["receipt"]])
        use = case["chosen"]["use"]
        request = after_request(case, before, first, use)
        response = actor(dict(response=compact(first), event=event, ticket=case["watch"]["ticket"],
                              commands=request["commands"]))
        grant = authorize(case, before, samples, selected, first, paid)
        # Only the live binding is inherited. The reverse traversal and the
        # newly paid ballot define this study's second commands.
        del grant["commands"]
        orders = verify(case, before, first, paid, response, samples, grant, request["menu"])
        contract = dict(origin=issued, reply=response, permit=grant, end=use, commands=orders,
                        trailing=request["trailing"], event=event, authority=False)
        key = branch_key(game, case["prefix"], selected)
        stamp = self.attest(key+"-later", contract)
        return dict(reservation=contract, stamp=stamp)

    def trajectory(self, game, budget, actor):
        history, rows = [], []
        reset = [0, -1, -1]
        initial, before = self.submit(game, history, reset, self.seal)
        opening_event = append(game, history, reset, before, initial)
        actor(dict(event=opening_event, initial=compact(before)), False)
        menu, anchor, stop = None, 0, "budget"
        for n in range(1, budget+1):
            if before["state"] != "NOT_FINISHED":
                stop = before["state"]
                break
            menu = reverse_menu(menu, before["frame"][-1], before["available_actions"], budget)
            if not menu:
                stop = "empty"
                break
            samples = raw_samples(history[anchor:])
            answer = actor(dict(commands=menu["commands"], remaining=budget+1-n))
            case = opening(game, history, samples, menu, answer, budget)
            issued = self.attest(case["prefix"]+"-first", dict(scope=self.seal, case=case))
            row = dict(case=case, seal=issued)
            if case["watch"]:
                row.update(self.reserve(case, issued, history, samples, actor))
            normal = menu["commands"][0]
            receipt, after = self.submit(game, history, normal, issued)
            require(after, "unmatched traversal")
            event = append(game, history, normal, after, receipt)
            settled = actor(dict(event=event, response=compact(after)))
            if settled["boundary"] != "continuous":
                anchor, menu = n, None
            require(settled["before"] == event and settled["anchor"] == history[anchor]["event"]
                    and continuous(before, after) == (settled["boundary"] == "continuous"),
                    "different paid history")
            row.update(receipt=receipt, event=event, status=settled["boundary"])
            rows.append(row)
            print(game, n, normal, case["first"], (case["watch"] or {}).get("mode"), flush=True)
            before = after
        actor(dict(end=True), False)
        return dict(reset=initial, visits=rows, stop=stop), history

    def measure(self, row, history):
        case = row["case"]
        game, step, first_cmd = case["game"], case["step"], case["first"]
        before = history[step-1]["response"]
        order = row["reservation"]
        key = branch_key(game, case["prefix"], first_cmd)
        first_path = self.path/(case["prefix"]+"-first.json")
        require(sealed(first_path, dict(scope=self.seal, case=case), False) == row["seal"]
                and order["origin"] == row["seal"] and not order["authority"]
                and sealed(self.path/(key+"-later.json"), order, False) == row["stamp"],
                "different initial branch or continuation")
        original = history[:step]
        proof, first = self.submit(game, original, first_cmd, row["seal"])
        require(proof == order["permit"]["proof"] and first, "first measurement changed")
        suffix = original+[dict(action=tuple(first_cmd), response=first)]
        observed = []
        for c in sorted({tuple(cmd) for cmd in order["commands"].values() if cmd}):
            cmd = list(c)
            receipt, second = self.submit(game, suffix, cmd, row["stamp"])
            physical = price(order, before, first, second)
            outcome = dict(command=cmd, proof=receipt, second=physical, third=None)
            stage = continuation(order, first, second)
            outcome["subsequent"] = stage
            if first_cmd == case["labels"]["coverage"] and cmd == order["commands"]["scheduled"]:
                require(step+1 < len(history) and c == history[step+1]["action"]
                        and second == history[step+1]["response"], "crossed neutral payment")
            if stage == "issue":
                later = order["trailing"]
                arm = suffix+[dict(action=c, response=second)]
                final, result = self.submit(game, arm, later, row["stamp"])
                outcome["third"] = dict(proof=final, command=later, end=price(order, before, first, second, result))
            observed.append(outcome)
        return observed



def schedule(root, earlier, revision):
    previous = attest(earlier, REFERENCE)
    origin = read(earlier/"commit.json")
    sample = origin["source"]
    source = screen(root, sample["build"], preview=True)[0]
    require(file_digest(earlier/"commit.json") == previous["stamp"] and not previous["formal_credit"]
            and source == sample and source["budget"] == 50 and len(source["games"]) == 3,
            "different measurement, roster or budget")
    require(git("rev-parse", revision+"^{commit}").decode().strip() == revision, "full implementation hash required")
    root_path = Path(__file__).resolve().parents[2]
    files = [Path("tests/bench")/f for f in ("v22_waiting_arbitration.jl", "v22_waiting_check.py",
             "v22_waiting_trials.py", "v22_conditional_opening.py", "v22_conditional_live.py")]
    files.append(Path("julia/TddESCat/src/GeneratedWaiting.jl"))
    for relative in files:
        require((root_path/relative).read_bytes() == git("show", revision+":"+str(relative)), "changed reader")
    return dict(schema=1, source=source, previous=REFERENCE, build=revision, directional="reverse",
                first="paid_original_only", second=["scheduled", "original", "monitor", "physical"],
                follow="same_next_neutral_when_legal", authority=False, formal_credit=False)


def predecessors(root, earlier, games):
    original = {game: {r["prefix"] for r in timeline(root/"captures"/game/game/"public", game)}
                for game in games}
    measured = {game: set() for game in games}
    for row in attest(earlier, REFERENCE)["receipts"].values():
        measured[row["game"]].add(row["prefix"])
    return original, measured


def run(args):
    frozen = schedule(args.root, args.earlier, args.revision)
    require(args.schedule == digest(frozen), "unregistered schedule")
    source, target, active = frozen["source"], args.output, args.collect
    games, bundle = plan()
    require(set(source["games"]) <= set(games) and (active or not args.julia or args.rerun)
            and (not active or (args.julia and not args.rerun)), "invalid mode or menu")
    if active:
        require(git("rev-parse", "HEAD").decode().strip() == args.revision
                and not git("status", "--porcelain"), "changed before collection")
        target.mkdir()
        verify_bundle(bundle, games)
    if args.rerun:
        require(args.julia and not active, "only an independent native replay is allowed")
        args.rerun.mkdir()
    stamp = sealed(target/"commit.json", frozen, active)
    print(stamp, source["games"], flush=True)
    outcomes, histories = {}, {}
    with official(bundle, target) if active else nullcontext(None) as service:
        trials = Strong(target, stamp, service)
        with process(args.rerun or target, args.julia) as actor:
            for game in source["games"]:
                outcomes[game], histories[game] = trials.trajectory(game, source["budget"], actor)
        claims = file_digest(target/"native.jsonl")
        if args.rerun:
            require(claims == file_digest(args.rerun/"native.jsonl"), "different native result")
        seal = trials.attest("issues", dict(stamp=stamp, native=claims, cases=outcomes))
        print("issues", seal, flush=True)
        for game, series in outcomes.items():
            for row in series["visits"]:
                if "reservation" in row:
                    row["terminals"] = trials.measure(row, histories[game])
                    print(game, row["case"]["step"], len(row["terminals"]), dict(trials.counts), flush=True)
    # No information from an earlier physical branch is used in constructing
    # the new histories. Identify overlaps only once all new wires are closed.
    earlier, measured = predecessors(args.root, args.earlier, source["games"])
    for game, series in outcomes.items():
        for row in series["visits"]:
            row["overlap"] = overlap(game, row["case"]["prefix"], earlier, measured)
    require(file_digest(target/"commit.json") == stamp and file_digest(target/"issues.json") == seal
            and file_digest(target/"native.jsonl") == claims and len(trials.seen) == 2*len(trials.recorded)
            and trials.files == {p.name for p in target.glob("*.jsonl.gz")}
            and trials.published == {p.name for p in target.glob("*.json") if p.name != "summary.json"},
            "missing payment or changed seal")
    result = dict(stamp=stamp, issues=seal, native=claims, outcomes=outcomes, receipts=trials.recorded,
                  counts=dict(trials.counts), physical=trials.attachments, formal_credit=False)
    print("summary", sealed(target/"summary.json", result, active), trials.counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "earlier", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--schedule", required=True)
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--rerun", type=Path)
    parser.add_argument("--collect", action="store_true")
    run(parser.parse_args())
