"""Run the actual method observer on sealed streams. Action advice is audited separately."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel, scopes
from scripts.v22_meta_native import native
from scripts.v22_meta_session import Session
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import games, records
from tests.bench.v22_method_transfer import Bank, TRAIN, token


def outcomes(answers, before, actual, unavailable):
    base = answers["active"]
    changed = actual != before
    for name, answer in answers.items():
        hit = answer == actual
        missing = unavailable.get(name, False)
        yield name, Counter(inputs=1, correct=int(hit), changed=int(changed),
                            changed_correct=int(changed and hit),
                            false_edits=int(not changed and not hit),
                            gained=int(hit and base != actual),
                            lost=int(not hit and base == actual),
                            wrong_replaced=int(not hit and base != actual and base != answer),
                            fallback=int(missing), fallback_correct=int(missing and hit),
                            lost_to_fallback=int(missing and not hit and base == actual),
                            proposals=int(answer != base))


def fallback(plan, reader, control):
    no_base = plan.ticket.selected is None
    result = dict(active=no_base, no_lift=control.selected is None)
    for arm, method in plan.picks.items():
        result[arm] = not method and no_base
    for arm in ("unchanged", "withdrawn", "generated"):
        value = plan.answers[arm]
        # A retained explicit output equal to hold is still a prediction.
        explicit = reader.pending.use or any(
            t.candidate == value and ((arm == "generated" and t.permission) or
                                      (arm == "unchanged" and t.validation))
            for t in reader.revisions.pending.tests)
        result[arm] = no_base and not explicit and value == plan.ticket.before
    result.update({k: result[v] for k, v in plan.routes.items()})
    return result


def guards(claim):
    return (claim.confirmed, claim.refuted, claim.unresolved, claim.hits,
            [(g.fields, tuple(sorted(map(repr, g.positive))), g.trained, g.deletion,
              g.validation, g.insufficient, g.unnecessary) for g in claim.conditions])


def learn_delta(book, plan, digest):
    # Every predicate/credit update is confined to valid proofs. New versions
    # are confined to the projections of the single paid command.
    affected = []
    for e in plan.valid:
        instance = e.experience
        affected.append((e.number, instance.credit.seal(), guards(instance.claim)))
    roots = []
    if book.kernel.edits:
        role = tuple(k for k, _ in book.kernel.edits)
        code = book.carriers[role]
        for scope in scopes(plan.ticket.command):
            roots.extend(e.seal() for e in book.levels[scope][code])
    state = (plan.ticket.event, affected, roots, tuple((k, v.seal()) for k, v in book.credit.items()),
             tuple(book.awake.items()), tuple(book.meter.items()))
    digest.update(repr(state).encode())


def duration(times):
    if not times:
        return {}
    ordered = sorted(times)
    return dict(calls=len(times), total_ns=sum(times), p50_ns=ordered[len(times)//2],
                p95_ns=ordered[(len(times)-1)*95//100], max_ns=ordered[-1])


class Audit:
    def __init__(self, bank=None):
        self.bank = bank
        self.buckets = defaultdict(Counter)
        self.work = defaultdict(Counter)
        self.traffic = Counter()
        self.reach = Counter()
        self.events = sha256()
        self.learning = sha256()
        self.examples = {}
        self.seen = set()
        self.times = defaultdict(list)
        self.files = []

    def finish(self, history, reader, control, competition=None):
        if history is None:
            return
        history.index.verify()
        if self.bank is not None:
            self.bank.collect(*self.source, history, reader)
        for name, meter in (("reader", reader.meter), ("revisions", reader.revisions.meter),
                            ("history", history.meter), ("index", history.index.meter),
                            ("extraction", history.index.generated.meter),
                            ("active", history.kernel.meter), ("no_lift", control.meter)):
            self.work[name].update(meter)
        if reader.planner:
            self.work["projection"].update(reader.planner.meter)
        if competition:
            self.work["competition"].update(competition.meter)
            self.learning.update(repr([(k, v.seal()) for k, v in competition.credit.items()]).encode())
        self.learning.update(repr((history.index.generated.examples, history.index.generated.templates,
                                   tuple(history.proofs), tuple(history.carriers))).encode())
        self.traffic["segments"] += 1

    def score(self, batch, game, issue, answers, unassigned, result, plan, reply):
        self.traffic["fresh"] += 1
        truth, before = reply.image, plan.ticket.before
        if before != truth:
            self.reach[result["reach"]["kind"]] += 1
            self.reach["changed"] += 1
            if any(o.endpoint == truth for o in plan.ticket.offers):
                self.reach["candidate"] += 1
        for arm, row in outcomes(answers, before, truth, unassigned):
            for group in ("all", "action/" + str(issue.command[0]), "game/" + game, "batch/" + batch):
                self.buckets[group + "/" + arm].update(row)
            key = arm + ("/gained" if row["gained"] else "/lost")
            if (row["gained"] or row["lost"]) and key not in self.examples:
                self.examples[key] = dict(batch=batch, game=game, step=issue.step,
                                          command=issue.command, event=plan.ticket.event,
                                          route=plan.routes.get(arm), target=sha256(truth).hexdigest())
        if answers["generated"] != answers["withdrawn"]:
            self.reach["revised_changes"] += 1
            self.reach["revised_gains"] += int(answers["generated"] == truth)
            self.reach["revised_losses"] += int(answers["withdrawn"] == truth)

    def archive(self, batch, game, name, stream, gate, output, incremental, compile_reads=False,
                choice="off"):
        start, control = perf_counter_ns(), None
        model = Session(gate, output, live=False, incremental=incremental, compile_reads=compile_reads,
                        choice=choice)
        local = Counter()
        for issue in stream:
            cmd = issue.command
            if cmd != RESET:
                key = model.kernel.before, cmd
                fresh = key not in self.seen
                self.seen.add(key)
                local["issued"] += 1
                local["isolated"] += int(cmd[0] == 7)
                no_lift = control.ask(cmd)
                mark = perf_counter_ns()
                model.issue(cmd, model.kernel.grid.shape, model.kernel.before)
                self.times["issue"].append(perf_counter_ns() - mark)
                if cmd[0] != 7:
                    plan = model.history.pending
                    answers = dict(plan.answers, no_lift=no_lift.answer)
                    unassigned = fallback(plan, model.reader, no_lift)
                    if model.competition:
                        trial = model.competition.pending
                        answers["competition"] = trial.answer if trial else plan.ticket.answer
                        unassigned["competition"] = (unassigned["active"] and
                                                     (trial is None or trial.selected is None))
                    if model.consensus:
                        answers["consensus"] = model.consensus.answer
                        unassigned["consensus"] = not model.consensus.explicit
                    self.events.update(canonical([batch, name, issue.step, cmd,
                                                  [sha256(a).hexdigest() for a in answers.values()],
                                                  unassigned]))
            # No command being measured is selected from this receipt.
            reply = next(stream)
            shape = reply.height, reply.width
            reader, book, contest = model.reader, model.history, model.competition
            if cmd != RESET:
                size = reply.height * reply.width
                frames = tuple(reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size))
                control.pay(no_lift, reply.image if reply.aligned else None,
                            windows=frames if reply.aligned else ())
                mark = perf_counter_ns()
                result = model.settle(cmd, reply.aligned, shape, frames)
                self.times["settle"].append(perf_counter_ns() - mark)
                if reply.aligned:
                    local["aligned"] += 1
                    learn_delta(book, plan, self.learning)
                    if fresh:
                        self.score(batch, game, issue, answers, unassigned, result, plan, reply)
            else:
                model.start(shape, reply.image)
            if not reply.aligned:
                self.finish(book, reader, control, contest)
                if self.bank is not None:
                    self.source = batch, game, name, token(RESET, reply.image)
                control = Kernel(shape, reply.image, gate.factor, paired=True, lift=False)
        self.finish(model.history, model.reader, control, model.competition)
        final = model.report()
        require(final["counts"]["commands"] == local["issued"], "lost or duplicated dispatch")
        mark = perf_counter_ns()
        output.flush()
        os.fsync(output.fileno())
        self.times["checkpoint"].append(perf_counter_ns() - mark)
        self.traffic.update(local)
        self.files.append(dict(batch=batch, game=game, name=name, counts=local,
                               signed=final["transcript"], state=self.learning.hexdigest(),
                               end=output.tell()))
        self.times["archive"].append(perf_counter_ns() - start)

    def report(self):
        for name, data in self.buckets.items():
            active = self.buckets[name.rsplit("/", 1)[0] + "/active"]
            require(data["correct"] - active["correct"] == data["gained"] - data["lost"],
                    "unbalanced comparison")
            require(data["correct"] == data["changed_correct"] + data["inputs"]
                    - data["changed"] - data["false_edits"], "unbalanced hold")
        return dict(events=self.events.hexdigest(), learning=self.learning.hexdigest(),
                    coverage=self.traffic, reach=self.reach, totals=self.buckets,
                    work=self.work, examples=self.examples, archives=self.files,
                    timing={k: duration(v) for k, v in self.times.items()})


def equivalent(left, right):
    require(left["index"] == right["index"] and
            left["native"]["versions"] == right["native"]["versions"] and
            left["native"]["verifier"] == right["native"]["verifier"], "different inputs or verifier")
    compiled = bool(left.get("compiled")) != bool(right.get("compiled"))
    for field in ("events", "learning", "coverage", "reach", "totals", "examples"):
        require(left[field] == right[field], "not equivalent: " + field)
    for a, b in zip(left["archives"], right["archives"], strict=True):
        for key in a.keys() | b.keys():
            if not compiled or key not in ("signed", "end"):
                require(a[key] == b[key], "checkpoint differs: " + key)
    for k in left["work"].keys() | right["work"].keys():
        if compiled and k == "projection":
            continue
        if compiled and k == "reader":
            for name in left["work"][k].keys() | right["work"][k].keys():
                if name not in ("checked_rows", "factor_blocks", "factor_shapes", "quotient_queries"):
                    require(left["work"][k].get(name) == right["work"][k].get(name), "changed rule: " + name)
        elif k != "index":
            require(left["work"][k] == right["work"][k], "changed training: " + k)
    for k in ("requests", "aliases", "retired", "checked_rows", "factor_blocks", "factor_shapes"):
        require(left["work"]["index"].get(k) == right["work"]["index"].get(k), "different maps: " + k)


def compare_journals(first, second, compiled):
    counts, agreed = Counter(), sha256()
    with first.open("rb") as left, second.open("rb") as right:
        for pos, (a, b) in enumerate(zip(left, right, strict=True), 1):
            counts["lines"] += 1
            if a != b:
                require(compiled, f"journal mismatch at line {pos}")
                # Only physical certificates used while reducing a repair
                # can differ. Check all retained rule definitions verbatim.
                x, y = json.loads(a), json.loads(b)
                require(x["kind"] == y["kind"] == "receipt", "changed prepayment seal")
                for item in (x, y):
                    item["record"]["sources"].pop("projection", None)
                    item["record"]["sources"].pop("proofs", None)
                require(x == y, f"different learning at line {pos}")
                counts["physical_proof_differences"] += 1
            agreed.update(a)
    return dict(counts=counts, reference_sha256=agreed.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("output", type=Path)
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--direct", action="store_true")
    policy.add_argument("--witness", action="store_true", help="reuse aliases and counterexamples without subscriptions")
    parser.add_argument("--compiled", action="store_true")
    parser.add_argument("--choice", default="off", choices=("off", "compare", "schedule", "consensus"))
    parser.add_argument("--freeze", type=Path, help="write the fixed initial half before opening the rest")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    start = perf_counter_ns()
    catalog = json.loads(args.index.read_bytes())
    audit = Audit(Bank() if args.freeze else None)
    journal = args.output.with_suffix(".ledger")
    with native(args.gap) as gate, journal.open("xb") as stream:
        for n, record in enumerate(records(catalog, args.root, games(catalog)), 1):
            audit.archive(*record, gate, stream, "witness" if args.witness else not args.direct,
                          args.compiled, args.choice)
            if audit.bank is not None and n == len(TRAIN)*25:
                checkpoint = perf_counter_ns()
                with args.freeze.open("xb") as destination:
                    audit.bank.seal(destination, sha256(args.index.read_bytes()).hexdigest(),
                                    audit.seen, audit.files)
                audit.bank = None
                audit.times["freeze"].append(perf_counter_ns()-checkpoint)
            print(n, *record[:2], round((perf_counter_ns()-start)/1e9, 2),
                  dict(audit.traffic), audit.buckets["all/active"]["correct"],
                  audit.buckets["all/generated"]["correct"], flush=True)
            if args.limit and n >= args.limit:
                break
        result = audit.report()
        result.update(native=gate.report(), direct=args.direct, witness=args.witness,
                      compiled=args.compiled, choice=args.choice,
                      index=sha256(args.index.read_bytes()).hexdigest())
    result["elapsed_ns"] = perf_counter_ns() - start
    args.output.write_text(json.dumps(result, sort_keys=True, ensure_ascii=False) + "\n")
    if args.reference:
        reference = json.loads(args.reference.read_bytes())
        equivalent(reference, json.loads(args.output.read_bytes()))
        result["comparison"] = compare_journals(args.reference.with_suffix(".ledger"), journal,
                                                bool(reference.get("compiled")) != args.compiled)
        args.output.write_text(json.dumps(result, sort_keys=True, ensure_ascii=False) + "\n")
        print("same forecasts, learning and outcomes", result["comparison"]["counts"])
    print("archives", len(audit.files), "journal bytes", journal.stat().st_size)


if __name__ == "__main__":
    main()
