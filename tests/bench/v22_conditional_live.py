"""Independent native local SDK measurement of conditional continuation.

The traversal is always the only writer of history. All first commands, the
goal and the price are sealed before the traversal obtains its next response.
On each side, also seal the resulting permission before revealing the caller.
"""
import argparse
from contextlib import nullcontext
from pathlib import Path
import subprocess

from scripts.v21_collect import plan
from scripts.v22_forks import file_digest, official, timeline
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_conditional_opening import choose, gate, next_menu, payments
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_dispatch_sources import screen
from tests.bench.v22_generated_prefix import command as echo, compact, raw_samples
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_public_control_forks import Forks, sequence
from tests.bench.v22_public_control_value import membership
from tests.bench.v22_purpose_arms import continuation, immediate
from tests.bench.v22_purpose_replay import transcript


ORIGIN = "1b944cae50c3a4df01524faab346bb2487481d8a46cf6e296e7f7a0514c4583e"
ROOT = Path(__file__).resolve().parents[2]


def append(game, history, command, reply, proof):
    require(tuple(command) == echo(reply), "reply to another command")
    address = sequence(game, history)
    event = digest([address, command, proof["sha256"], proof["receipt"]])
    history.append(dict(step=len(history), event=event, action=tuple(command), prefix=address, response=reply))
    return event


def issue(game, history, samples, menu, claim, budget):
    n = len(history)
    earlier = history[n-len(samples)-1:]
    require(earlier and len(earlier) == len(samples)+1 and earlier[0]["event"] == claim["anchor"]
            and [s.event for s in samples] == [e["event"] for e in earlier[1:]]
            and [s.before for s in samples] == [e["event"] for e in earlier[:-1]]
            and history[-1]["event"] == claim["before"], "wrong proposal history")
    ballot, old, neutral = claim["ballot"], claim["offer"], menu["commands"][0]
    selected = ballot["selected"]
    require(ballot["without"] == neutral and (selected != neutral) is ballot["changed"]
            and (not old or old["command"] in menu["commands"])
            and (selected == neutral or old and selected == old["command"]), "different original arbitration")
    remaining = budget-n+1
    chosen, counts = choose(samples, history[-1]["response"], menu["commands"], old, remaining)
    labels = dict(coverage=neutral, ballot=selected, active=chosen["suggested"] if chosen else None)
    require(all(c in menu["commands"] for c in labels.values() if c), "non-menu command")
    return dict(game=game, step=n, before=claim["before"], prefix=sequence(game, history),
                anchor=claim["anchor"], reads=[s.event for s in samples], menu=menu, remaining=remaining,
                budget=budget, original=claim, chosen=chosen, counts=counts, labels=labels, authority=False)


def authorize(case, prior, samples, arm, first, proof):
    require((not first or echo(first) == tuple(arm)) and ("labels" not in case or arm in case["labels"].values()),
            "unregistered or crossed first command")
    use = case["chosen"]["use"]
    locked = dict(case, uses={"new": use})
    scope = dict(throughout=use["holds"], endpoint=[])
    stage, _ = continuation(locked, samples, prior, arm, first, use["consumer"], proof)
    check = immediate(prior, first, scope, use)
    stable = first and continuous(prior, first)
    members = membership(use["output"], prior["frame"][-1], first["frame"]) if stable else None
    direct = members["newly_complete"] if members is not None else None
    permitted = gate(use, stage, check, direct)
    caller = use["consumer"] if stage["reason"] == "eligible" else None
    fallback = None
    if stable and case["remaining"] > 1:
        menu = next_menu(case["menu"], first["frame"][-1], first["available_actions"], case["budget"])
        fallback = menu["commands"][0] if menu else None
    return dict(arm=arm, proof=proof, check=check, stage=stage, eligible=permitted, direct=direct, members=members,
                progress=first["levels_completed"]-prior["levels_completed"] if first else None,
                commands=payments(permitted, caller, fallback), authority=False)


def measure(case, grant, prior, first, command, response):
    require(first and echo(first) == tuple(grant["arm"]) and command in grant["commands"].values() and command is not None
            and (not response or echo(response) == tuple(command)), "unregistered or incorrect response")
    use = case["chosen"]["use"]
    valid = response and continuous(first, response)
    observed = None
    earned = None
    if valid:
        observed = membership(use["output"], prior["frame"][-1], [*first["frame"], *response["frame"]])
        earned = (grant["eligible"] and command == use["consumer"] and observed["newly_complete"])
    return dict(command=command, cost=2 if response else None, members=observed, earned=earned,
                progress=response["levels_completed"]-prior["levels_completed"] if response else None)


class Live(Forks):
    def __init__(self, target, seal, base):
        super().__init__(target, seal, {}, base)
        self.published = {"commit.json"}

    def attest(self, key, entry, *, repeat=False):
        filename = key+".json"
        require((filename in self.published) == repeat, "duplicate or absent publication")
        self.published.add(filename)
        return sealed(self.path/filename, entry, self.base is not None and not repeat)

    def submit(self, game, history, command, stamp):
        physical = branch_key(game, sequence(game, history), command)
        return self.receive(game, history, command, stamp=stamp, key=physical)

    def grant(self, row, first, proof, samples, prior, arm, *, repeat=False):
        case = row["case"]
        key = branch_key(case["game"], case["prefix"], arm)
        permit = authorize(case, prior, samples, arm, first, proof)
        issued = self.attest(key+"-second", dict(origin=row["seal"], permit=permit), repeat=repeat)
        return permit, issued

    def traversal(self, game, budget, actor):
        history, visits = [], []
        reset = [0, -1, -1]
        first_proof, seed = self.submit(game, [], reset, self.seal)
        begin = append(game, history, reset, seed, first_proof)
        actor(dict(initial=compact(seed), event=begin), reply=False)
        menu, anchor = None, 0
        stop = "budget"
        for n in range(1, budget+1):
            prior = history[-1]["response"]
            if prior["state"] != "NOT_FINISHED":
                stop = prior["state"]
                break
            menu = next_menu(menu, prior["frame"][-1], prior["available_actions"], budget)
            if not menu:
                stop = "no_commands"
                break
            request = dict(commands=menu["commands"], version=3, conditional=True, protected=[],
                           remaining=budget-n+1, coverage=True)
            claim = actor(request)
            samples = raw_samples(history[anchor:])
            case = issue(game, history, samples, menu, claim, budget)
            issued = self.attest(case["prefix"]+"-first", dict(scope=self.seal, case=case))
            arm = case["labels"]["coverage"]
            proof, after = self.submit(game, history, arm, issued)
            item = dict(case=case, seal=issued, proof=proof)
            visits.append(item)
            if case["chosen"]:
                _, item["advance"] = self.grant(item, after, proof, samples, prior, arm)
            if after is None:
                stop = "divergent"
                actor(dict(end=True), reply=False)
                raise ValueError("Unaligned neutral wire. Preserve the partial trial for review.")
            event = append(game, history, arm, after, proof)
            result = actor(dict(response=compact(after), event=event, served=False,
                                question=None, confirmation=event))
            item.update(event=event, review=digest(result), boundary=result["boundary"])
            if result["boundary"] != "continuous":
                menu, anchor = None, n
            print(game, n, arm, (case["chosen"] or {}).get("mode"), case["labels"]["ballot"], flush=True)
        actor(dict(end=True), reply=False)
        return dict(reset=first_proof, stop=stop, visits=visits), history

    def comparison(self, row, history):
        case = row["case"]
        n, game = case["step"], case["game"]
        original = history[:n]
        start = original[-1]["response"]
        active = original[-len(case["reads"])-1:]
        require(case["before"] == original[-1]["event"] and case["prefix"] == sequence(game, original)
                and [r["event"] for r in active[1:]] == case["reads"] and active[0]["event"] == case["anchor"],
                "different recorded opportunities")
        samples = raw_samples(active)
        commands = list(map(list, sorted(set(tuple(c) for c in case["labels"].values() if c))))
        path = self.path/(case["prefix"]+"-first.json")
        require(sealed(path, dict(scope=self.seal, case=case), False) == row["seal"], "different first seal")
        result = []
        for cmd in commands:
            neutral = cmd == case["labels"]["coverage"]
            proof, first = self.submit(game, original, cmd, row["seal"])
            require(not neutral or (proof == row["proof"] and history[n]["response"] == first),
                    "baseline wire changed")
            allowed, stamp = self.grant(row, first, proof, samples, start, cmd, repeat=neutral)
            require(not neutral or row["advance"] == stamp, "different original continuation")
            suffix = [*original, dict(action=tuple(cmd), response=first)]
            follow = []
            for c in sorted({tuple(c) for c in allowed["commands"].values() if c}):
                caller = list(c)
                receipt, reply = self.submit(game, suffix, caller, stamp)
                if neutral and caller == allowed["commands"]["control"]:
                    require(n+1 < len(history) and c == history[n+1]["action"] and reply == history[n+1]["response"],
                            "baseline fell outside its own future")
                metrics = measure(case, allowed, start, first, caller, reply)
                follow.append(dict(receipt=receipt, **metrics))
            result.append(dict(grant=allowed, stamp=stamp, outcomes=follow))
        return result


PROTOCOL = "d72f9fb5c5b01bc2c1890914e27113e5c305dc4e"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def schedule(root, origin, *, revision):
    source = attest(origin, ORIGIN)["source"]
    locked = screen(root, source["build"], preview=True)[0]
    require(locked == source and not source["formal"] and source["budget"] == 50
            and len(source["games"]) == 3, "changed source, stage or roster")
    require(git("rev-parse", revision+"^{commit}").decode().strip() == revision, "full implementation hash required")
    for unit in ("v22_conditional_ballot.jl", "v22_conditional_opening.py", "v22_purpose_replay.jl"):
        rel = "tests/bench/"+unit
        require((ROOT/rel).read_bytes() == git("show", PROTOCOL+":"+rel), "changed precommitted rule")
    executable = str(Path(__file__).resolve().relative_to(ROOT))
    require((ROOT/executable).read_bytes() == git("show", revision+":"+executable), "changed measurement")
    return dict(schema=1, build=revision, source=source, protocol=PROTOCOL, origin=ORIGIN, authority=False,
                sdk_only=True, formal_credit=False, cost=2, menu="ordered_pairs",
                comparison=["coverage", "ballot", "active"], next=["control", "rebind", "physical"])


def collect(args):
    run = schedule(args.root, args.origin, revision=args.revision)
    require(digest(run) == args.expected, "changed precommit")
    output, active, source = args.output, args.collect, run["source"]
    roster, bundle = plan()
    require(set(source["games"]) <= set(roster) and (active or not args.julia or args.rerun)
            and (not active or (args.julia and not args.rerun)), "wrong launch mode")
    if active:
        require(git("rev-parse", "HEAD").decode().strip() == args.revision
                and not git("status", "--porcelain"), "dirty or different live implementation")
        output.mkdir()
        verify_bundle(bundle, roster)
    if args.rerun:
        require(args.julia and not active, "expected native read-only replay")
        args.rerun.mkdir()
    stamp = sealed(output/"commit.json", run, active)
    print(stamp, source["games"], flush=True)
    results, histories = {}, {}
    with official(bundle, output) if active else nullcontext(None) as service:
        trial = Live(output, stamp, service)
        with transcript(args.rerun or output, args.julia) as actor:
            for game in source["games"]:
                results[game], histories[game] = trial.traversal(game, source["budget"], actor)
        wire = file_digest(output/"observations.jsonl")
        if args.rerun:
            require(file_digest(args.rerun/"observations.jsonl") == wire, "native replay changed")
        road = trial.attest("traversal", dict(stamp=stamp, wire=wire, results=results))
        print("traversal", road, flush=True)
        for game, series in results.items():
            for row in series["visits"]:
                if row["case"]["chosen"]:
                    row["arms"] = trial.comparison(row, histories[game])
                    print(game, row["case"]["step"], len(row["arms"]), dict(trial.counts), flush=True)
    # The earlier trajectory becomes visible only after every choice is closed.
    for game, series in results.items():
        earlier = timeline(args.root/"captures"/game/game/"public", game)
        old = {r["prefix"] for r in earlier}
        for row in series["visits"]:
            row["overlap"] = row["case"]["prefix"] in old
    require(file_digest(output/"commit.json") == stamp and file_digest(output/"traversal.json") == road
            and file_digest(output/"observations.jsonl") == wire
            and trial.files == {p.name for p in output.glob("*.jsonl.gz")}
            and trial.published == {p.name for p in output.glob("*.json") if p.name != "summary.json"}
            and len(trial.seen) == 2*len(trial.recorded), "different seal, publication or card")
    report = dict(stamp=stamp, traversal=road, wire=wire, results=results, receipts=trial.recorded,
                  counts=dict(trial.counts), physical=trial.attachments, formal_credit=False)
    print("summary", sealed(output/"summary.json", report, active), trial.counts, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "origin", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--rerun", type=Path)
    collect(parser.parse_args())
