"""Rebuild state programs on public captures. Pooled fitting and withheld trajectories are separate."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import argparse
import resource
import time

from scripts import v21_information_state as info
from tests.bench.v21_history_cap import Native, options, require, write_json
from tests.bench.v21_history_inputs import check_sources, corpus
from tests.bench.v21_history_review import archive
from tests.bench.v21_state_cuts import StateCuts, refine
from tests.bench.v21_state_transfer import transfer
from tests.bench.v21_unseen_protocol import BATCHES, RESET, Issue, events, development


def observations(rows):
    queries = [r.query("bound", "joint") for r in rows]
    stream = [(not row.prior, info.signals(row.command, row.inputs["bound"], row.track)) for row in rows]
    return queries, stream


def projected(answer):
    if answer is None:
        return None
    return sha256(answer[0]).hexdigest()


def compare(scores, name, guess, truth, before, reference):
    new = scores[name]
    exact = guess is not None and guess[0] == truth[0]
    last = truth[1][2]
    hit = guess is not None and guess[1][2] == last
    baseline = reference is not None and reference[0] == truth[0]
    new.update(steps=1, answered=int(guess is not None), exact=int(exact),
               successor=int(guess == truth), endpoint=int(hit), nonempty_correct=int(hit and last != before[2]),
               wrong=int(guess is not None and not exact), improved=int(exact and not baseline),
               lost=int(not exact and baseline), wrong_added=int(guess is not None and not exact and reference is None),
               wrong_removed=int(reference is not None and not baseline and guess is None))


def replay(path, history, previous, emit):
    """Frozen transfer to one complete omitted trajectory. No held-out outcome enters either evidence table."""
    previous.reset()
    history.reset()
    scores = defaultdict(Counter)
    before = pending = None
    for item in events(path):
        if isinstance(item, Issue):
            require(pending is None, "second issue before a receipt")
            command = item.command
            if command == RESET:
                pending = ()
                continue
            direct, fine, raw_count, fine_count = history.offer(before, command)
            _, last, _, _ = previous.offer(before, command)
            answers = dict(bound=direct, state=fine, previous=last, on_conflict=fine if raw_count > 1 else direct)
            pending = (command, answers)
            emit(dict(step=item.step, command=command, readings=history.state,
                      answers={k: projected(v) for k, v in answers.items()}, raw=raw_count, refined=fine_count))
            continue
        require(pending is not None, "unpaired receipt")
        current = item.current, item.menu, item.image
        if item.aligned:
            command, answers = pending
            truth = item.pixels, current
            for name, forecast in answers.items():
                compare(scores, name, forecast, truth, before, answers["bound"])
            sample = info.signals(command, before, item.pixels)
            history.state = info.advance(history.program, history.state, sample)
            previous.state = (before, command, item.pixels),
        else:
            history.reset()
            previous.reset()
        before = current
        pending = None
    require(pending is None, "capture ends before settlement")
    return scores


def previous_index(rows):
    # Reference memory keeps the immediately preceding complete public action, for coverage comparison only.
    history = info.EvidenceIndex()
    for i, row in enumerate(rows):
        s, c, answer = row.query("bound", "joint")
        history.state = row.inputs["previous_1"][1]
        history.fine[(s, c), history.state].setdefault(answer, i)
    return history


def summary(experiment, identity, dest, native, solver, limits):
    totals = defaultdict(Counter)
    work = Counter()
    cases = {}
    started = time.perf_counter_ns()
    with archive(dest/"programs.jsonl.gz") as save, archive(dest/"forecasts.jsonl.gz") as freeze:
        for capture, rows, _, _, _ in corpus(experiment, identity):
            records, stream = observations(rows)
            for omitted in (None, *BATCHES):
                keep = [i for i, row in enumerate(rows) if row.location[0] != omitted]
                train = [records[i] for i in keep]
                samples = [stream[i] for i in keep]
                program, note, base, refined, pairs, remaining = refine(native, solver, train, samples, **limits)
                require(note["status"] not in ("pair_budget", "budget"), "partial cover cannot certify a corpus")
                work.update(base.work)
                if base is not refined:
                    work.update(refined.work)
                case = dict(capture=capture, omitted=omitted, proposal=note, before=base.counts, after=refined.counts,
                            examples=[[rows[keep[i]].location, rows[keep[j]].location] for i, j in pairs],
                            residual=[[keep[i], keep[j]] for i, j in remaining])
                if omitted is None:
                    cases[capture] = records, stream, pairs
                    totals["base"].update(base.counts)
                    totals["pooled"].update(refined.counts)
                    totals["witnesses"].update(total=len(pairs), left=len(remaining), selected=len(program),
                                               affected=int(bool(pairs)))
                else:
                    bank = info.EvidenceIndex.rebuild(program, train, samples)
                    old = previous_index([rows[i] for i in keep])
                    report = replay(development(experiment, omitted)/capture, bank, old,
                                    lambda value, file=capture, batch=omitted: freeze(dict(capture=file, batch=batch, **value)))
                    case["scores"] = report
                    for k, v in report.items():
                        totals[k].update(v)
                save(case)
            print(capture, len(rows), note["status"], flush=True)
    require(totals["base"]["actions"] == totals["bound"]["steps"], "incomplete held-out streams")
    with archive(dest/"transfer.jsonl.gz") as emit:
        cross, more = transfer(experiment, native, solver, limits, cases, compare, emit, projected)
    work.update(more)
    write_json(dest/"transfer.json", cross)
    result = dict(identity=identity, totals=totals, limits=limits, batches=BATCHES)
    write_json(dest/"summary.json", result)
    write_json(dest/"cost.json", dict(elapsed_ns=time.perf_counter_ns()-started, quotient=native.metadata,
                                      cuts=solver.metadata, quotient_calls=native.measure, search=solver.measure,
                                      work=work, self_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("implementation", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--depth", type=int, default=4)
    parser.add_argument("--period", type=int, default=8)
    parser.add_argument("--limit", type=int, default=100000)
    options(parser)
    args = parser.parse_args()
    limits = dict(depth=args.depth, period=args.period, limit=args.limit)
    identity = check_sources(args.experiment, args.implementation, args.reference)
    dest = args.output
    dest.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        engine = stack.enter_context(Native(args.gap, args.gap_root, args.width, args.cache, dest/"quotient.log"))
        solver = stack.enter_context(StateCuts(args.gap, args.gap_root, dest/"cuts.log"))
        result = summary(args.experiment, identity, dest, engine, solver, limits)
    require(identity == check_sources(args.experiment, args.implementation, args.reference), "source changed")
    print(result["totals"])


if __name__ == "__main__":
    main()
