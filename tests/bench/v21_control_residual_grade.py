"""Read only the already executed branches, preserving every original signed comparison."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

from tests.bench import v21_control_residual_check as check
from tests.bench import v21_target_control_grade as grade
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_metrics import forecast_stats, pair_stats
from tests.bench.v21_control_protocol import Forecast, digest, endpoint, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_residual_readings import ARMS
from tests.bench.v21_control_review import verified_game
from tests.bench.v21_target_control_dispatch import gate, group, plan_for


AUDIT = "915fb66c517252bd865aff3d6fb720b5d3997c37724d72af1d3e26f4eb3ba2f1"
VERIFIED = "b476979f174970d1985f2f09464f3e7cbfe3d2344c29e49aa3a97ec7d805627d"
SUMMARY = ("goals", "comparable", "reached", "strict", "joint", "exact", "active_written",
           "active_true_edits", "active_correct_edits", "active_wrong", "active_missed")


def authorized(result, checked, pin):
    require(digest(checked) == pin, "unverified amended forecasts")
    frozen = check.contract(result)
    proof = read(checked)
    require(proof["checker"] == digest(Path(check.__file__)) and proof["frozen"] == digest(result/"frozen.json")
            and proof["atoms"] == frozen["atoms"] and proof["counts"]["selected"] == frozen["counts"]["selected"],
            "different amendment certificate")
    return frozen


def anchor(stage):
    original = stage/"audit"
    require(digest(original/"summary.json") == AUDIT, "wrong historical control comparison")
    audited = read(original/"summary.json")
    require(audited["evidence"] == digest(original/"outcomes.jsonl.gz"), "altered measured evidence")
    return audited


def measure(context, role, name, base, replies, rival, prior):
    c = tuple(role["command"])
    additions = frozenset(tuple(role["cells"][i][:4]) for i in role["arms"][name]["extra"])
    used = {item[:2] for item in base.edits | base.held}
    require(not used.intersection(e[:2] for e in additions)
            and len({e[:2] for e in additions}) == len(additions), "overrode a commitment")
    updated = Forecast(base.status, base.edits | additions, base.held)
    details = {c: forecast_stats(context, c, updated, replies[c]),
               context.baseline: forecast_stats(context, context.baseline, rival, replies[context.baseline])}
    pair = pair_stats(context, c, details)
    reference = Counter(prior["answer"])
    require(all(pair[k] == reference[k] for k in set(pair) | set(reference)
                if k not in ("joint", "exact", "dual_exact", "both_exact_strict")), "changed the original task")
    answer = dict(answer=pair, active=details[c][1], comparator=details[context.baseline][1])
    counts = grade.pooled(answer)
    counts.update(amended=bool(additions), added=len(additions))
    if name == "old":
        require(answer["active"] == Counter(prior["active"]) and answer["comparator"] == Counter(prior["comparator"])
                and pair == reference, "different archived outcome")
    if pair["comparable"]:
        actual = endpoint(context.before, replies[c])
        counts.update(extra_correct=len(additions & actual), extra_wrong=len(additions-actual),
                      extra_comparable=len(additions))
        for k in ("joint", "exact"):
            if pair[k] != reference[k]:
                counts[k+("_gained" if pair[k] else "_lost")] += 1
        answer.update(first_extra_miss=min(additions-actual, default=None),
                      first_missing=min(actual-updated.edits, default=None),
                      first_wrong=min(updated.edits-actual, default=None))
    return counts, answer


class Report:
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.games = defaultdict(Counter)
        self.first = {}
        self.checks = Counter()
        self.receipts = Counter()

    def add(self, item, signed, original, fresh, agenda, compiled, observed, attested, amended):
        require(all(row["prefix"] == agenda["prefix"] for row in (compiled, attested, amended)) and
                attested["plan"] == stamp(agenda) and item.capture == amended["game"] and item.step == amended["step"],
                "moved experiment")
        replies, drift, costs = grade.assemble(item, agenda, original, fresh)
        require(not drift, "failed physical correspondence")
        self.receipts.update(costs)
        validations = []
        for role in amended["roles"]:
            i = role["index"]
            term = compiled["queries"][i]
            binding = observed["queries"][i]
            decision = agenda["answers"][i]
            reference = attested["observations"][i]
            c = tuple(role["command"])
            require(list(c) == decision["command"] == reference["observation"]["command"] and
                    role["target"] == stamp(term["target"]) == reference["purpose"] and
                    term["kind"] == role["kind"] == reference["kind"], "different choice")
            base = grade.forecast(term, binding, decision, signed.forecasts)
            require(base.edits == frozenset(map(tuple, role["original"]))
                    and base.held == frozenset(map(tuple, role["held"])), "wrong old claim")
            point = replace(item, target=tuple(map(tuple, term["target"])))
            rival = signed.forecasts.get(item.baseline, grade.SILENT)
            groups = ["all", "point" if c[0] == 6 else "simple", "new_session" if c in fresh else "reused"]
            if term["kind"] == "fixed":
                require(item.comparable, "new original opportunity")
                groups.append("fixed")
            else:
                groups.extend(["new", term["kind"], "had_target" if item.target else "no_target"])
            arms = {}
            for name in ARMS:
                counts, outcome = measure(point, role, name, base, replies, rival, reference["observation"])
                for label in groups:
                    self.counts[label+"."+name].update(counts)
                self.games[item.capture+"."+name].update(counts)
                for metric in ("joint_gained", "joint_lost", "exact_gained", "exact_lost", "extra_wrong"):
                    if counts[metric]:
                        self.first.setdefault(name+"."+metric, [item.capture, item.step, i, c])
                arms[name] = outcome
            validations.append(dict(index=i, command=c, topic=role["kind"], question=role["target"],
                                    receipt=replies[c].fingerprint().hex(), arms=arms))
        self.checks.update(openings=1, roles=len(amended["roles"]))
        return dict(game=item.capture, step=item.step, prefix=agenda["prefix"], frozen=stamp(amended),
                    results=validations)

    def expanded(self, historic):
        reports = {}
        for key, old_group in (("fixed", "fixed.expanded"), ("new", "new")):
            reference = historic["groups"][old_group]
            original = self.counts[key+".old"]
            for arm in ARMS:
                now = self.counts[key+"."+arm]
                reports[key+"."+arm] = {k: reference.get(k, 0)+now[k]-original[k] for k in SUMMARY}
        return reports


def audit(args):
    frozen = authorized(args.result, args.checked, args.pin)
    stage = args.stage
    gate(stage/"frozen", stage/"queries", stage/"verified.json", VERIFIED)
    old = anchor(stage)
    histories = verify(args.old, grade.OLD, args.joint)
    agendas = group(stage/"frozen")
    streams = [records(stage/"queries/questions.jsonl.gz"), records(stage/"frozen/predicates.jsonl.gz"),
               records(stage/"audit/outcomes.jsonl.gz"), records(args.result/"supplements.jsonl.gz")]
    args.output.mkdir(parents=True)
    path = args.output/"outcomes.jsonl.gz"
    report = Report()
    with writer(path) as send:
        for game in histories["games"]:
            frames, historical = open_game(args.old, histories, args.joint, game)
            rows = agendas[game]
            added = plan_for(rows, frames, [t[0] for t in historical])
            fresh = grade.collect(stage/"sdk", game, VERIFIED, frames, added)[0] if added else {}
            original = args.old/"games"/game
            pointer = read(original/"complete.json")
            attempt = pointer["attempt"]
            require(attempt.startswith("attempt-") and Path(attempt).name == attempt, "bad prior attempt")

            def visit(item, signed, replies, plan_id):
                terms, bindings, measured, changes = [next(s) for s in streams]
                require(plan_id == measured["original_plan"], "wrong registered comparison")
                send(report.add(item, signed, replies, fresh.pop(item.step, {}), rows[item.step-1],
                                terms, bindings, measured, changes))

            reference = verified_game(original/attempt, game, grade.OLD, frames, historical, visit)
            require(pointer == reference and not fresh, "unverified official sample")
            print(game, report.checks, flush=True)
    require(all(next(s, None) is None for s in streams) and report.receipts == Counter(old["events"])
            and report.checks["roles"] == frozen["counts"]["selected"]
            and report.checks["openings"] == frozen["counts"]["openings"], "different cohort")
    for key, expected in (("new.old", "new.history"), ("fixed.old", "fixed_switch")):
        require(all(report.counts[key][k] == old["groups"][expected].get(k, 0) for k in SUMMARY),
                "old scores changed")
    complete = report.expanded(old)
    save(args.output/"audit.json", dict(original=AUDIT, checked=args.pin, code=digest(Path(__file__)),
                                       details=digest(path), checks=report.checks, receipts=report.receipts,
                                       groups=report.counts, games=report.games, success=complete, first=report.first))
    print(digest(args.output/"audit.json"), [(k, v["exact"], v["joint"]) for k, v in complete.items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("joint", "old", "stage", "result", "checked", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--pin", required=True)
    audit(parser.parse_args())
