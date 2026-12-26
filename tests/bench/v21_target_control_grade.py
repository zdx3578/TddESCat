"""Rebind observed interventions after execution. New questions never replace a fixed answer."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
import resource
import time

from tests.bench import v21_target_control_dispatch as dispatch
from tests.bench import v21_target_control_freeze as freeze
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_metrics import forecast_stats, pair_stats
from tests.bench.v21_control_protocol import Forecast, digest, eligible, endpoint, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import verified_game
from tests.bench.v21_cross_control_grade import OLD
from tests.bench.v21_cross_control_dispatch import verified


SILENT = Forecast("unknown", frozenset(), frozenset())


def assemble(item, plan, archived, added):
    """Deduplicate identical measured branches within a single opening only."""
    combined, drift = {}, {}
    costs = Counter(openings=1, old_sessions=len(archived))
    expected = {tuple(t["command"]) for t in plan["branches"] if not t["original"]}
    require(expected == set(added), "missing or excess new outcome")
    if item.target:
        require(archived[item.action]["receipt"] == item.receipt and archived[item.baseline]["receipt"] == item.rival,
                "archived control did not match its original exposure")
    for trial in plan["branches"]:
        c = tuple(trial["command"])
        source = archived if trial["original"] else added
        require(c in source and c not in combined and trial["original"] == (c in archived), "wrong prior outcome")
        reply = source[c]["receipt"] if source[c]["status"] == "ok" else None
        if trial["original"]:
            costs["reused"] += 1
        else:
            costs["fresh"] += 1
            costs["click"] += int(c[0] == 6)
            if reply is None:
                costs["missing"] += 1
                drift[c] = source[c]["status"]
            else:
                costs.update(continuous=int(eligible(item.before, c, reply)),
                             progressed=int(reply.state[1] > item.before.state[1]),
                             terminal=int(reply.state[0] == "GAME_OVER"), win=int(reply.state[0] == "WIN"))
                if c == item.action:
                    costs["reissued_comparator"] += 1
                    if reply != item.receipt:
                        drift[c] = "different_public_receipt"
                        costs["different_comparator"] += 1
                    else:
                        costs["matched_comparator"] += 1
        combined[c] = None if c in drift else reply
    return combined, drift, costs


def forecast(q, binding, decision, known):
    if not decision["command"]:
        return None
    cmd = tuple(decision["command"])
    record = binding["candidates"][decision["selected"]]
    require(record["command"] == decision["command"], "different selected forecast")
    if record["origin"] == "local":
        return known[cmd]
    proposal = q["extra"][record["extra"]]
    require(proposal["command"] == decision["command"] and "rejected" not in proposal,
            "unregistered supplementary answer")
    previous = known.get(cmd, SILENT)
    extra = frozenset(map(tuple, proposal["writes"]))
    require(previous.edits <= extra and previous.status != "hold", "discarded original commitment")
    return Forecast("write", extra, previous.held)


class RealPreimages:
    """Retain a map back to every physically attested member and index each reading once."""
    def __init__(self):
        self.ids = {}
        self.preimages = {}
        self.classes = Counter()
        self.proofs = 0
        self.sites = 0

    def observe(self, target, active, rival, stats):
        require(stats["comparable"], "unknown outcome in physical preimage")
        n = len(target)
        witnesses = []
        own = other = 0
        chosen, comparison = active.image, rival.image
        for x, y, _, b in target:
            i = x+y*active.width
            triple = b, chosen[i], comparison[i]
            own += triple[1] == b
            other += triple[2] == b
            witnesses.append(self.ids.setdefault(triple, len(self.ids)))
        token = n, own, int(not other)
        require((bool(stats["strict"]), bool(stats["reached"]), bool(stats["blocked"])) ==
                (own == n and not other, own == n, bool(other)), "incorrect physical possession")
        index = self.preimages.setdefault(token, len(self.preimages))
        self.classes[index] += 1
        self.proofs += 1
        self.sites += n
        return dict(atoms=witnesses, relation=index)

    def seal(self, destination, gap, root):
        members = freeze.native_members(list(self.ids), gap, root)
        final = freeze.native(list(self.preimages), gap, root)
        require(final["versions"] == members["versions"], "inconsistent native environment")
        save(destination, dict(members=members, goals=final, multiplicity=self.classes))
        return dict(artifact=digest(destination), claims=self.proofs, members=self.sites, atoms=len(self.ids),
                    relations=len(self.preimages), versions=final["versions"])


def pair(item, answers, command, prediction, opponent, post):
    if command is None:
        return dict(status="unresolved", answer=Counter(no_proposal=1))
    require(command != item.baseline, "reference is not an intervention")
    selected = answers[command]
    comparator = answers[item.baseline]
    scores = {command: forecast_stats(item, command, prediction, selected),
              item.baseline: forecast_stats(item, item.baseline, opponent, comparator)}
    stats = pair_stats(item, command, scores)
    record = dict(command=command, status="comparable" if stats["comparable"] else "boundary_or_missing",
                  answer=stats, active=scores[command][1], comparator=scores[item.baseline][1])
    if stats["comparable"]:
        record["proof"] = post.observe(item.target, selected, comparator, stats)
        missed = next((k for k in range(len(item.target)) if k not in scores[command][0]), None)
        shared = min(scores[item.baseline][0], default=None)
        record.update(first_missed=missed, first_rival=shared)
        actual = endpoint(item.before, selected)
        record.update(first_missed_edit=min(actual-prediction.edits, default=None),
                      first_wrong_edit=min(prediction.edits-actual, default=None))
    return record


def actual_bound(item, known, reference, original, candidate, predicted):
    """In the original denominator only, ask whether any actually measured action can succeed."""
    if not item.comparable:
        return {}
    baseline = target_support(item.target, original[item.baseline]["receipt"])
    prior, joint = [], []
    for cmd, response in original.items():
        image = response["receipt"]
        if cmd == item.baseline or response["status"] != "ok" or not eligible(item.before, cmd, image):
            continue
        if not baseline and target_support(item.target, image) == len(item.target):
            prior.append(cmd)
            pred = known[cmd]
            if pred.status != "unknown" and pred.edits == endpoint(item.before, image):
                joint.append(cmd)
    issued = candidate["answer"]
    added = bool(issued["strict"] and tuple(candidate["command"]) not in original)
    added_joint = bool(added and issued["joint"])
    require(reference["answer"]["strict"] == int(tuple(reference["command"]) in prior)
            and reference["answer"]["joint"] == int(tuple(reference["command"]) in joint)
            and (not added_joint or predicted.status == "write"), "wrong archived choice or new witness")
    return dict(original_possible=int(bool(prior)), original_joint=int(bool(joint)),
                expanded_possible=int(bool(prior or added)), expanded_joint=int(bool(joint or added_joint)),
                unique_extension=int(added and not prior), unique_joint=int(added_joint and not joint),
                measured_new_strict=int(added), blocked=int(bool(baseline)))


def target_support(target, image):
    screen = image.image
    return sum(screen[y*image.width+x] == b for x, y, a, b in target)


def pooled(result):
    counts = Counter(goals=1)
    counts.update(result["answer"])
    for k in ("active", "comparator"):
        subset = result.get(k, {})
        for name in ("progressed", "terminal", "win", "boundary", "written", "correct_edits",
                     "wrong", "missed", "true_edits", "known", "correct_values", "member_holds", "false_holds"):
            counts[k+"_"+name] += subset.get(name, 0)
    return counts


class Summary:
    def __init__(self):
        self.groups = defaultdict(Counter)
        self.games = defaultdict(Counter)
        self.fixed = defaultdict(Counter)
        self.bounds = Counter()
        self.events = Counter()
        self.first = {}
        self.post = RealPreimages()

    def add(self, item, name, result):
        counts = pooled(result)
        self.groups[name].update(counts)
        self.games[item.capture+"."+name].update(counts)
        if result["answer"]["comparable"]:
            verdict = "strict" if result["answer"]["strict"] else "not_strict"
            self.first.setdefault(name+"."+verdict, [item.capture, item.step, result["command"]])
            if result["answer"]["joint"]:
                self.first.setdefault(name+".joint", [item.capture, item.step, result["command"]])

    def settle(self, item, signed, responses, fresh, plan, compiled, bindings):
        require((item.capture, item.step, plan["predicates"], bindings["proof"]) ==
                (plan["game"], plan["step"], stamp(bindings), stamp(compiled)), "unbound result")
        replies, divergence, counts = assemble(item, plan, responses, fresh)
        self.events.update(counts)
        old = signed.forecasts
        comparison = old.get(item.baseline, SILENT)
        output = []
        for q, form, choice in zip(compiled["queries"], bindings["queries"], plan["answers"], strict=True):
            kind = choice["kind"]
            frozen_target = tuple(map(tuple, q["target"]))
            require(choice["target"] == stamp(q["target"]) and
                    ((kind == "fixed" and item.target == frozen_target) or
                     (kind != "fixed" and set(item.target) != set(frozen_target))), "replaced original purpose")
            alternative = replace(item, target=frozen_target)
            action = tuple(choice["command"]) if choice["command"] else None
            pred = forecast(q, form, choice, old)
            outcome = pair(alternative, replies, action, pred, comparison, self.post)
            record = dict(kind=kind, purpose=choice["target"], signature=choice["strict"],
                          rank=choice["reason"], observation=outcome)
            if outcome["answer"]["comparable"]:
                require((choice["strict"] == "supported") == bool(outcome["answer"]["predicted_unique"]),
                        "wrong signed exclusion claim")
            if kind == "fixed":
                base = pair(item, replies, signed.selected, old[signed.selected], comparison, self.post)
                cautious = outcome if tuple(choice["cautious"]) == action else base
                rows = dict(local=base, expanded=outcome, cautious=cautious)
                record.update(local=base, cautious=cautious["command"], old_comparable=item.comparable)
                for name, result in rows.items():
                    self.add(item, "original_all."+name, result)
                    if item.comparable:
                        self.add(item, "fixed."+name, result)
                        self.compare(name, base, result)
                if action != signed.selected:
                    self.add(item, "original_switch", outcome)
                    self.add(item, "original_switch."+choice["reason"], outcome)
                    if item.comparable:
                        self.add(item, "fixed_switch", outcome)
                bound = actual_bound(item, old, base, responses, outcome, pred)
                self.bounds.update(bound)
                record["bound"] = bound
            else:
                self.add(item, "new", outcome)
                self.add(item, "new."+kind, outcome)
                self.add(item, "new.reason."+choice["reason"], outcome)
                self.add(item, "new.claim."+choice["strict"], outcome)
                self.add(item, "new.no_prior_goal" if not item.target else "new.prior_goal", outcome)
                if action:
                    source = "two_new" if not item.target else "new_with_old" if action in fresh else "old_pair"
                    self.add(item, "new.physical."+source, outcome)
                    record["physical"] = source
                    self.add(item, "new.mode."+("point" if action[0] == 6 else "button"), outcome)
                    if action not in item.commands:
                        self.add(item, "new.outside_original", outcome)
                    if choice["reason"] != "local":
                        self.add(item, "new.history", outcome)
                unresolved = dict(status="unresolved", answer=Counter(no_proposal=1))
                self.add(item, "new.local_only", outcome if choice["reason"] == "local" else unresolved)
                self.add(item, "new.unblocked", outcome if choice["strict"] != "opposed" else unresolved)
                self.add(item, "new.proven", outcome if choice["strict"] == "supported" else unresolved)
            output.append(record)
        return dict(game=item.capture, step=item.step, prefix=plan["prefix"], plan=stamp(plan),
                    repeated=compiled["inside"], divergences=sorted(divergence.items()), observations=output)

    def compare(self, name, old, chosen):
        stats = self.fixed[name]
        stats.update(groups=1, switched=int(chosen["command"] != old["command"]))
        if not old["answer"]["comparable"] or not chosen["answer"]["comparable"]:
            stats["unresolved"] += 1
        for key in ("strict", "joint", "exact", "reached"):
            a, b = old["answer"][key], chosen["answer"][key]
            code = "both" if a and b else "lost" if a else "gained" if b else "neither"
            stats[key+"_"+code] += 1

def collect(root, game, proof, frames, plan):
    outcomes = {}

    def observe(item, _, replies, signed):
        require(item.step not in outcomes, "repeated contact")
        outcomes[item.step] = replies

    report = verified(root/"games"/game, game, proof, frames, plan, observe)
    return outcomes, report


def audit(args):
    start = time.perf_counter_ns()
    expected = digest(args.verified)
    registration = dispatch.gate(args.frozen, args.queries, args.verified, expected)
    agendas = dispatch.group(args.frozen)
    old = verify(args.old, OLD, args.joint)
    require(list(agendas) == old["games"] and old["mode"] == "replay-all", "incompatible historical cohort")
    schedules = records(args.queries/"questions.jsonl.gz")
    contracts = records(args.frozen/"predicates.jsonl.gz")
    args.output.mkdir(parents=True)
    findings = args.output/"outcomes.jsonl.gz"
    stats = Summary()
    actual, physical = Counter(), {}
    with writer(findings) as emit:
        for game in old["games"]:
            rows = agendas[game]
            frames, historical = open_game(args.old, old, args.joint, game)
            plan = dispatch.plan_for(rows, frames, [t[0] for t in historical])
            additional = {}
            if plan:
                additional, report = collect(args.sdk, game, expected, frames, plan)
                physical[game] = report
                actual.update(report["costs"])
            original = args.old/"games"/game
            header = read(original/"complete.json")
            require(header["attempt"].startswith("attempt-") and Path(header["attempt"]).name == header["attempt"],
                    "incorrect historical source")

            def process(item, signed, replies, plan_id):
                entry = rows[item.step-1]
                observed = stats.settle(item, signed, replies, additional.pop(item.step, {}), entry,
                                        next(schedules), next(contracts))
                emit(dict(observed, original_plan=plan_id))

            report = verified_game(original/header["attempt"], game, OLD, frames, historical, process)
            require(header == report and not additional, "unconsumed official response")
            print(game, dict(stats.events), flush=True)
    require(next(schedules, None) is next(contracts, None) is None, "unrecorded final question")
    counts = registration["totals"]
    observed = stats.events
    require(observed["openings"] == counts["issues"] and observed["reused"] == counts["reused"]
            and observed["fresh"] == counts["sessions"] == actual["sessions"]
            and observed["old_sessions"] == 23100 and observed["click"] == counts["extra_click"]
            and stats.groups["new"]["goals"]+stats.groups["original_all.local"]["goals"] == counts["queries"],
            "issued and measured multiplicity differs")
    local = stats.groups["fixed.local"]
    require([local[k] for k in ("goals", "comparable", "strict", "joint", "exact")] ==
            [4220, 4220, 3420, 3371, 4061] and stats.bounds["original_possible"] == 3422
            and stats.bounds["original_joint"] == 3374, "different original control problem")
    native = stats.post.seal(args.output/"observed.json", args.gap, args.gap_root)
    require(native["versions"] == registration["native"], "different after-action environment")
    data = dict(schema=registration["schema"], source=digest(Path(__file__)), verified=expected, old=OLD,
                evidence=digest(findings), events=observed, physical=actual, games=physical, native=native,
                groups=stats.groups, by_game=stats.games, comparisons=stats.fixed, limits=stats.bounds,
                first_in_issue_order=stats.first)
    save(args.output/"summary.json", data)
    save(args.output/"cost.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                       rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(digest(args.output/"summary.json"), stats.bounds, actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "old", "queries", "frozen", "verified", "sdk", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--gap", required=True)
    parser.add_argument("--gap-root", required=True)
    audit(parser.parse_args())
