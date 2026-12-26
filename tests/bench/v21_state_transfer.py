"""Transfer the separating program alone. Never move an instance, readout, or output between games."""
from collections import Counter, defaultdict

from scripts import v21_information_state as info
from tests.bench.v21_history_cap import assess, require
from tests.bench.v21_state_cuts import propose
from tests.bench.v21_unseen_protocol import BATCHES, Issue, RESET, development, events


def examples(problems):
    # Only streams contributing conflicts take part in the cut solver.
    samples, pairs = [], []
    for _, stream, local in problems:
        if not local:
            continue
        offset = len(samples)
        require(stream[0][0], "carried another game's state")
        pairs.extend((i+offset, j+offset) for i, j in local)
        samples.extend(stream)
    return samples, pairs


def compatibility(native, cases, program):
    totals, work = Counter(), Counter()
    for queries, stream, _ in cases:
        records = [((s, current), command, (answer, successor))
                   for (s, command, answer), (current, successor)
                   in zip(queries, info.evaluate(program, stream), strict=True)]
        results = assess(native, records)
        totals.update(results.counts)
        work.update(results.work)
    return totals, work


def replay(experiment, name, program, compare, emit, projected):
    scores = defaultdict(Counter)
    for batch in BATCHES:
        bank = info.EvidenceIndex(program)
        before = issued = None
        for item in events(development(experiment, batch)/name):
            if isinstance(item, Issue):
                require(issued is None, "duplicated cross-game issue")
                if item.command == RESET:
                    issued = ()
                    continue
                direct, fine, multiplicity, supported = bank.offer(before, item.command)
                issued = dict(bound=direct, state=fine, on_conflict=fine if multiplicity > 1 else direct)
                emit(dict(capture=name, batch=batch, step=item.step, command=item.command,
                          offers={k: projected(v) for k, v in issued.items()}, state=bank.state,
                          direct=multiplicity, bound=supported))
                command = item.command
                continue
            require(issued is not None, "orphan cross-game reply")
            current = item.current, item.menu, item.image
            if not item.aligned:
                bank.reset()
            else:
                outcome = item.pixels, current
                for label, reading in issued.items():
                    compare(scores, label, reading, outcome, before, issued["bound"])
                bank.settle(before, command, outcome, info.signals(command, before, item.pixels), item.step)
            before = current
            issued = None
        require(issued is None, "unsettled state prediction")
    return scores


def transfer(experiment, native, solver, limits, pool, compare, emit, projected):
    trials, heldout, diagnostics = [], [], defaultdict(Counter)
    resources = Counter()
    streams, pairs = examples(pool.values())
    for level in range(1, limits["depth"]+1):
        program, proof = propose(solver, streams, pairs, **(limits | dict(depth=level)))
        require(proof["status"] not in ("pair_budget", "budget"), "pooled cut budget")
        tally, work = compatibility(native, pool.values(), program)
        if proof["status"] in ("separated", "unseparated"):
            # The input quotient counts both orders and all diagonal pairs.
            require(tally["ordered_pairs"]-tally["equal_pairs"] == 2*proof.get("unresolved", len(pairs)),
                    "joint program hid a successor conflict")
        trials.append(dict(depth=level, proposal=proof, closure=tally))
        resources.update(work)
    fits = {}
    for name, case in pool.items():
        # Exclude every trajectory of the same build. Identical training
        # sets occur for builds with no conflicts and share a solver call.
        names = tuple(k for k, v in pool.items() if k != name and v[2])
        if names not in fits:
            stream, witness = examples(pool[k] for k in names)
            fits[names] = propose(solver, stream, witness, **limits)
        program, proof = fits[names]
        require(proof["status"] not in ("pair_budget", "budget"), "held-out cut budget")
        tally, work = compatibility(native, [case], program)
        resources.update(work)
        scores = replay(experiment, name, program, compare, emit, projected)
        for label, counts in scores.items():
            diagnostics[label].update(counts)
        heldout.append(dict(omitted=name, training=names, proposal=proof, closure=tally, scores=scores))
        diagnostics["closure"].update(tally)
    require(diagnostics["closure"]["actions"] == diagnostics["bound"]["steps"], "missing held-out cases")
    return dict(pooled=trials, heldout=heldout, fits=len(fits), scores=diagnostics), resources
