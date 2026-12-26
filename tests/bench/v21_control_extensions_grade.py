"""Independently score the signed point-contact arms after matching each actual official branch."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_extensions_dispatch as dispatch
from tests.bench import v21_control_residual_grade as prior
from tests.bench import v21_target_control_grade as grade
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_extensions_freeze import ARMS
from tests.bench.v21_control_protocol import Forecast, digest, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import verified_game

SUPPLEMENT = "cc9159709c039be1dabfbe061feb3db9519be12c147d13d8a3fddc2af34d9370"


def forecast(item, chosen):
    """Project fixed coordinates back to concrete writes and witnessed holds."""
    frame = item.before
    writes, holds = set(), set()
    for i, b in chosen["changes"]:
        a = frame.image[i]
        (holds if a == b else writes).add((i % frame.width, i//frame.width, a, b))
    result = Forecast("write", frozenset(writes), frozenset(holds))
    require(len(holds)+len(writes) == len(chosen["changes"]) and all(result.answer(item.target)),
            "changed active readings")
    return result


def retained(item, entry, archive, supplement, replies):
    results = [r for r in archive["observations"] if r["kind"] == "fixed"]
    amendments = [r for r in supplement["results"] if r["topic"] == "fixed"]
    require(len(results) == int(bool(item.target)), "different original purpose")
    if not results:
        require(not amendments and not entry["branches"], "new question in the fixed opportunity set")
        return None
    old = results[0]
    base = old["observation"]
    require(old["purpose"] == entry["target"] == stamp(item.target) and item.comparable == old["old_comparable"]
            and entry["previous"] == base["command"], "moved fixed baseline")
    if not amendments:
        return base
    change, = amendments
    require(base["command"] == change["command"] and change["question"] == entry["target"]
            and replies[tuple(change["command"])].fingerprint().hex() == change["receipt"],
            "unmatched old command")
    for name in ("active", "comparator", "answer"):
        require(change["arms"]["old"][name] == base[name], "different prior observation")
    return dict(change["arms"]["direct"], command=base["command"])


def compare(previous, result):
    counts = Counter(pairs=1)
    for key in ("strict", "joint", "exact", "reached"):
        a = previous["answer"].get(key, 0)
        b = result["answer"].get(key, 0)
        suffix = "retained" if a and b else "lost" if a else "gained" if b else "both_unsolved"
        counts[key+"_"+suffix] += 1
    return counts


class Audit:
    def __init__(self):
        self.post = grade.RealPreimages()
        self.prior = Counter()
        self.cohort = Counter()
        self.groups = defaultdict(Counter)
        self.delta = defaultdict(Counter)
        self.first = {}
        self.families = defaultdict(Counter)

    def score(self, item, signed, original, old, added, agenda, archive, previous, row, plan):
        require(item.capture == plan["game"] and item.step == plan["step"]
                and all(r["prefix"] == plan["prefix"] for r in (agenda, archive, previous, row))
                and plan["prior"] == archive["plan"] == stamp(agenda)
                and plan["readings"] == stamp(row), "moved intervention")
        replies, conflict, normal = grade.assemble(item, agenda, original, old)
        self.prior.update(normal)
        require(not conflict and {tuple(j["command"]) for j in plan["branches"] if not j["reused"]} == set(added)
                and not (replies.keys() & added.keys()), "wrong historical linkage")
        current = {}
        for branch in plan["branches"]:
            c = tuple(branch["command"])
            if not branch["reused"]:
                replies[c] = added[c]["receipt"] if added[c]["status"] == "ok" else None
            require(c in replies and c not in current, "missing physical response")
            current[c] = replies[c].fingerprint().hex() if replies[c] else None
            self.cohort.update(branches=1, reused=branch["reused"], sessions=not branch["reused"],
                               missing=not current[c])
        historical = retained(item, plan, archive, previous, replies)
        self.cohort.update(openings=1, isolated=item.action[0] == 7, goals=bool(item.target),
                           original_comparable=item.comparable, no_target=not bool(item.target),
                           original_boundary=bool(item.target) and not item.comparable,
                           changed=bool(current), changed_fixed=item.comparable and bool(current))
        output = dict(game=item.capture, step=item.step, prefix=plan["prefix"], plan=stamp(plan),
                      responses=sorted(current.items()), previous=stamp(historical), fixed=item.comparable,
                      trials=[], arms={})
        if not historical:
            return output
        opponent = signed.forecasts[item.baseline]
        references = {}
        for name in ARMS:
            k = plan["arms"][name]
            if k is None:
                observation = historical
            elif k in references:
                observation = references[k]
            else:
                chosen = row["candidates"][k]
                cmd = tuple(row["menu"][chosen["index"]]["command"])
                require(cmd in current and name in next(b["roles"] for b in plan["branches"]
                                                       if tuple(b["command"]) == cmd), "wrong physical intervention")
                observation = grade.pair(item, replies, cmd, forecast(item, chosen), opponent, self.post)
                if observation["answer"]["comparable"]:
                    require(bool(observation["answer"]["predicted_unique"]) == (chosen["code"] == "5"),
                            "different prior uniqueness")
                references[k] = observation
                output["trials"].append(dict(index=k, outcome=observation))
            output["arms"][name] = k
            counts = grade.pooled(observation)
            self.groups["all."+name].update(counts)
            if not item.comparable:
                continue
            self.groups["fixed."+name].update(counts)
            self.families[item.capture+"."+name].update(counts)
            if k is None:
                continue
            change = compare(historical, observation)
            self.delta[name].update(change)
            self.groups["changed."+name].update(counts)
            kind = row["candidates"][k]["kind"]
            self.groups[kind+"."+name].update(counts)
            for field in change:
                if field.endswith(("_lost", "_gained")):
                    self.first.setdefault(name+"."+field, [item.capture, item.step, k, observation["command"]])
        return output



def review(args):
    certificate = dispatch.gate(args.frozen, args.verified, args.pin)
    tables = prior.group(args.frozen)
    old = args.stored
    prior.gate(old/"frozen", old/"queries", old/"verified.json", prior.VERIFIED)
    controls = prior.anchor(old)
    schedules = prior.group(old/"frozen")
    reference = args.reference/"audit"
    anchor = read(reference/"audit.json")
    require(digest(reference/"audit.json") == SUPPLEMENT
            and digest(reference/"outcomes.jsonl.gz") == anchor["details"], "wrong supplementation")
    histories = verify(args.old, grade.OLD, args.joint)
    streams = [records(old/"audit/outcomes.jsonl.gz"), records(reference/"outcomes.jsonl.gz"),
               records(args.frozen/"readings.jsonl.gz")]
    args.output.mkdir(parents=True)
    path = args.output/"outcomes.jsonl.gz"
    report = Audit()
    costs = Counter()
    with writer(path) as emit:
        for game in histories["games"]:
            frames, historical = open_game(args.old, histories, args.joint, game)
            items = [t[0] for t in historical]
            before = prior.plan_for(schedules[game], frames, items)
            now = dispatch.plan_for(tables[game], frames, items)
            extra = grade.collect(old/"sdk", game, prior.VERIFIED, frames, before)[0] if before else {}
            fresh = {}
            if now:
                fresh, batch = grade.collect(args.physical, game, args.pin, frames, now)
                costs.update(batch["costs"])
            archived = args.old/"games"/game
            pointer = read(archived/"complete.json")
            attempt = pointer["attempt"]
            require(attempt.startswith("attempt-") and Path(attempt).name == attempt, "bad prior attempt")

            def visit(item, signed, replies, token):
                known, previous, table = [next(s) for s in streams]
                require(token == known["original_plan"], "different official registration")
                emit(report.score(item, signed, replies, extra.pop(item.step, {}), fresh.pop(item.step, {}),
                                  schedules[game][item.step-1], known, previous, table, tables[game][item.step-1]))

            checked = verified_game(archived/attempt, game, grade.OLD, frames, historical, visit)
            require(pointer == checked and not extra and not fresh, "unverified physical traces")
            print(game, report.cohort, flush=True)
    require(all(next(s, None) is None for s in streams) and report.prior == Counter(controls["events"]),
            "excess or missing physical trace")
    for key in ("openings", "branches", "sessions", "reused"):
        require(report.cohort[key] == certificate["counts"][key], "different cohort")
    require(costs["sessions"] == report.cohort["sessions"], "unaccounted physical calls")
    for k, n in anchor["success"]["fixed.direct"].items():
        require(report.groups["fixed.retained"][k] == n, "different retained result "+k)
    for name in ARMS:
        for metric in ("strict", "joint", "exact", "reached"):
            changed = report.delta[name]
            require(report.groups["fixed."+name][metric] == report.groups["fixed.retained"][metric]
                    + changed[metric+"_gained"] - changed[metric+"_lost"], "unexplained change")
    post = report.post.seal(args.output/"observed.json", args.gap, args.roots)
    header = dict(code=digest(Path(__file__)), physical=digest(path), verified=args.pin,
                  original=grade.OLD, stored=prior.AUDIT, supplemented=SUPPLEMENT, profile=report.cohort,
                  post=post, games=report.families, groups=report.groups, pairs=report.delta,
                  first=report.first, previous=report.prior, costs=costs)
    save(args.output/"audit.json", header)
    for name in ARMS:
        print(name, [report.groups["fixed."+name][k] for k in ("goals", "strict", "joint", "exact")])
    print(digest(args.output/"audit.json"), report.cohort)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("joint", "old", "stored", "reference", "frozen", "verified", "physical", "output", "gap"):
        parser.add_argument(field, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--pin", required=True)
    review(parser.parse_args())
