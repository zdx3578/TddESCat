"""Independent cost and answer checks for scheduling a published pair method."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/"python/src"),
                    str(Path(__file__).resolve().parents[2])]

from scripts.v22_operational import digest, require
from tests.bench.v22_pair_audit import (
    PACKAGE, PHASES, ROOT, adaptations, ask_gain, check_work, expected, kernel, panels, question_text,
)

PARENT = "88743fd93acc7c5a5637003275495e811787e184"
ROUNDS = 32


TRANSFER = "28e7d60be1e254f0535bfb9d710359aa64de37159a434a704c9008547851111d"
TRIALS = "a20f1bf7f90a1f8bbc7f3304d5a9e6ff20d551d5"
STAGES = (*PHASES[2:], "transfer_review", "transfer_consume")


def batches(questions, capture):
    history = panels(questions)
    import gzip
    independent = json.loads(gzip.decompress(capture.read_bytes()))
    require(digest(independent) == TRANSFER and independent["source"] == TRIALS, "different control receipts")
    games = sorted(independent["data"], key=digest)
    original = {row[0] for panel in history for row in panel}
    prior = {digest(row[3]) for panel in history for row in panel}
    require(len(games) == 4 and not original.intersection(games), "exposed validation games")
    groups = history[2:]
    for half in (games[:2], games[2:]):
        rows = []
        for game in half:
            entry = independent["data"][game]
            for case in entry["cases"]:
                body = case["question"]
                n = len(body[1])
                require(digest(body) not in prior, "previously used observation")
                require(n == len(case["support"]) and case["support"] == sorted(set(case["support"]))
                        and case["support"][-1] == case["step"], "wrong support")
                prior.add(digest(body))
                rows.append((game, case["step"], n, body, case["result"]))
        require(rows, "empty panel")
        groups.append(rows)
    return groups


def canonical(col):
    ids = {}
    return [ids.setdefault(x, len(ids)+1) for x in col]


def schedule(n, body, result, mode):
    answer, _ = expected(n, body)
    require(result[:3]+result[12:] == answer and len(result[3:12]) == 9
            and all(type(x) is int for x in result), "damaged answer or schedule")
    width, nodes = answer[:2]
    policy, rows, pairs, left, active, ready, checked, terms, residual = result[3:12]
    enabled = mode in ("trial", "installed")
    require(active == int(enabled), "unpublished demand policy")
    columns, cells, anchor = body[3][0], body[4], body[1]
    readings = [cells[i:i+n] for i in range(0, len(cells), n)]
    require(ready == enabled*sum(canonical(col) == col for col in readings), "false idempotence")
    limit = n*(nodes-1)//(width+1)
    check = enabled and n*(n-1)//2 > limit
    require(checked == (2 + n*(anchor[0] == anchor[-1]) if check else 0), "omitted constant test")
    constant = check and len(set(anchor)) == 1
    if constant:
        require([policy, rows, pairs, left, terms, residual] == [3, n, 0, 0, 0, nodes-1],
                "unjustified diagonal")
        # Recompute the abandoned parent search from first principles.
        end = next(i for i in range(1, n+1) if i*(i-1)//2 > limit)
        common = (end-1)*(end-2)//2
        baseline = end + common + n*nodes
        observed = n*residual
    else:
        require(policy != 3 and not residual and terms == (0 if enabled and policy == 1 else nodes),
                "unmaterialized fallback")
        original = "withdrawn" if mode == "ancestor" else "installed"
        work = check_work(n, body, result[:7]+result[12:], original)
        observed = baseline = work["actual"]
    # Count the full validation separately. The comparison uses row
    # visits after validation and plan nodes as distinct quantities.
    return Counter(parent=baseline+n*columns, actual=observed+n*(columns-ready)+checked,
                   validation=n*(columns+2), labels=n*columns, reused=n*ready, probes=checked,
                   before_nodes=nodes, materialized=terms, restricted=residual, uses=active,
                   dense=int(policy == 3), sparse=int(policy == 1), fallback=int(policy == 2))


def measured(engines, data, mode):
    first, second = engines
    questions, cases, stats = [], [], Counter()
    for game, step, n, body, answer in data:
        original = ask_gain(first, n, body, True)
        check_work(n, body, original, "installed")
        result = second(44, n, "gain_select", [[0], *body])
        stats.update(schedule(n, body, result, mode))
        require(original[:3]+original[7:] == answer == result[:3]+result[12:], "wrong parent reply")
        questions.append((n, body, original, result))
        cases.append([game, step, digest(body), digest(answer), result[3:12]])
    times = [[], []]
    for i in range(ROUNDS):
        for who in (i % 2, 1-i % 2):
            start = perf_counter_ns()
            if who:
                replies = [second(44, n, "gain_select", [[0], *body]) for n, body, _, _ in questions]
            else:
                replies = [ask_gain(first, n, body, True) for n, body, _, _ in questions]
            times[who].append(perf_counter_ns()-start)
            require(replies == [q[2+who] for q in questions], "unstable service")
    for n, body, _, _ in questions:
        for size, changed in adaptations(n, body):
            schedule(size, changed, second(44, size, "gain_select", [[0], *changed]), mode)
            stats["mutations"] += 1
    return dict(cases=cases, work=stats, samples=times, median_ns=list(map(median, times)))


def staged(directory, mode):
    if mode == "installed":
        return ROOT
    base = Path(directory)
    shutil.copytree(ROOT/PACKAGE, base/PACKAGE)
    source = base/PACKAGE/"gap"
    if mode == "trial":
        path = source/"MethodGeneration.gi"
        lines = path.read_text().splitlines()
        index, = [i for i, line in enumerate(lines) if line.startswith('BindGlobal("ACPublishedDemand",')]
        lines[index] = 'BindGlobal("ACPublishedDemand",ACGainDemand(ACPublishedGain,ACPublishedPairs));'
        path.write_text("\n".join(lines)+"\n")
    else:
        (source/("pairs.proof" if mode == "ancestor" else "demand.proof")).write_text("0\n")
    return base


def check_revisions(ask, mode):
    """Recompute every prefix by unordered pairs, never by the native counters."""
    # (kept source prefix, old column positions, complete grouped table).
    # The final two rows test relabelling, disappearance and restoration
    # of a middle receipt. Reusing an identity projection is explicit.
    trial = [
        (0, [0, 0], [1, 1, 1], [1, 2, 1], [[1, 2, 1], [1, 2, 3]], [1, 2, 1]),
        (3, [1, 2, 0], [1, 1, 1, 2], [1, 2, 1, 1],
         [[1, 2, 1, 2], [1, 2, 3, 1], [1, 2, 1, 3]], [1, 2, 3]),
        (4, [1, 2, 3], [1, 1, 1, 2], [1, 2, 1, 1],
         [[1, 2, 1, 2], [1, 2, 3, 1], [1, 2, 1, 3]], [1, 2, 3]),
        (3, [3, 1], [1, 1, 1, 2], [1, 2, 1, 3], [[1, 2, 1, 3], [1, 2, 1, 2]], [2, 1, 2]),
        (1, [1, 0], [1, 1, 2], [1, 1, 2], [[1, 1, 2], [1, 2, 3]], [1, 1, 2]),
        (1, [1, 2], [1, 1, 1, 2], [1, 2, 1, 3], [[1, 2, 1, 3], [1, 2, 1, 2]], [2, 1, 2]),
    ]
    old_n = 0
    previous = None
    totals = Counter()
    for rev, (keep, links, group, target, cols, aliases) in enumerate(trial, 1):
        n, width, count = len(group), len(cols), len(aliases)
        body = [[count], group, target, [width], sum(cols, []), aliases]
        answer, _ = expected(n, body)
        flags = int(links == list(range(1, width + 1))) + 2 * int(aliases == previous and keep > 0)
        packet = [[0], [-count], [1, rev, keep, width, flags]]
        if not flags & 1:
            packet.append(links)
        suffix = group[keep:] + target[keep:]
        for col, link in zip(cols, links, strict=True):
            suffix.extend(col[keep:] if link else col)
        if not flags & 2:
            suffix.extend(aliases)
        result = ask(44, n, "gain_select", [*packet, suffix])
        # Only the pair graph is a dependency of a difference. Removing
        # its independent demand scheduler must not withdraw that graph.
        if mode == "ancestor":
            require(result == [0], "used a child of an absent pair graph")
            full = ask(44, n, "gain_select", [[0], *body])
            require(full[:3]+full[12:] == answer, "failed parent restoration")
            totals["parent"] += 1
            break
        reused = sum(bool(index) for index in links)
        added = n*(1+width) - keep*(1+reused)
        removed = (old_n-keep)*(1+reused) if keep else 0
        require(result == [rev, keep, width, reused, added, removed, *answer[2:]],
                "wrong gain, lost tie or stale revision")
        totals.update(queries=1, added=added, removed=removed, folded=keep*(1+reused))
        previous, old_n = aliases, n
    return dict(totals)


def check_column_replies(ask, mode, groups):
    """Audit the new wire by independently expanding every original name.

    Each frozen table starts a new slot, then changes only the alias map
    and finally adds a separate answer to a previously uniform class.
    There is no transfer of a previous command, result or grant.
    """
    totals = Counter()
    samples = []
    for panel in groups:
        for game, event, n, body, _ in panel:
            (count,), group, target, (width,), raw, names = body
            cols = [raw[i:i+n] for i in range(0, len(raw), n)]
            require(len(cols) == width, "incomplete raw columns")
            # Start with all rows of the verified source. Preserve their
            # order. Extra tail observations are test perturbations only.
            answer_sets = {}
            for g, a in zip(group, target, strict=True):
                answer_sets.setdefault(g, set()).add(a)
            silent = {g for g, values in answer_sets.items() if len(values) == 1}
            asleep = sum(g in silent for g in group)
            order = list(reversed(names))
            stream = [
                (0, group, target, cols, names, [asleep*width, 0, 0]),
                (n, group, target, cols, order, [0, 0, 0]),
            ]
            if silent:
                g = min(silent)
                i = group.index(g)
                newcols = [c+[c[i]] for c in cols]
                stream.append((n, group+[g], target+[1+(target[i] == 1)], newcols,
                               order, [0, group.count(g)*width, 0]))
                stream.append((n, group, target, cols, order, [0, 0, 0]))
            for rev, (keep, keys, answers, readings, aliases, charges) in enumerate(stream, 1):
                now = len(keys)
                fresh = [[count], keys, answers, [width], sum(readings, []), aliases]
                reference, _ = expected(now, fresh)
                if rev == 1:
                    packet = [[0], [-count], [2, 1, 0, width, 4], [0]*width, keys+answers+raw+aliases]
                else:
                    tail = keys[keep:]+answers[keep:]+sum((c[keep:] for c in readings), [])
                    if rev == 2:
                        tail += aliases
                    packet = [[0], [-count], [2, rev, keep, width, 5 if rev == 2 else 7], tail]
                response = ask(44, now, "gain_select", packet)
                if mode == "ancestor":
                    require(response == [0], "deferred producer survived withdrawal of its parent")
                    totals["unavailable"] += 1
                    break
                require(len(response) > 10 and all(type(x) is int for x in response), "incomplete gain table")
                reply = response[10:]
                best = set(aliases[i-1] for i in reference[3:])
                require(reply == sorted(best) and response[9] == reference[2],
                        "wrong representative or gain")
                require([i for i, a in enumerate(aliases, 1) if a in best] == reference[3:],
                        "lost an original tie")
                require(response[:9] == [rev, keep, width, width if keep else 0, (now-keep)*(1+width),
                                        (1+width) if rev == 4 else 0, *charges], "changed row or activation cost")
                totals.update(queries=1, names=len(reference)-3, positions=len(reply),
                              deferred=charges[0], restored=charges[1])
                samples.append([game, event, rev, digest(fresh), digest(response)])
    return dict(totals=totals, receipts=digest(samples))


def run(args):
    require(subprocess.check_output(["git", "-C", args.parent, "rev-parse", "HEAD"], text=True).strip() == PARENT
            and not subprocess.check_output(["git", "-C", args.parent, "status", "--porcelain"]),
            "unfrozen parent")
    groups = batches(args.questions, ROOT/"tests/fixtures/v22_demand/transfer.json.gz")
    output = dict(parent=PARENT, questions=digest(question_text(args.questions)), transfer=TRANSFER,
                  mode=args.mode, phases={})
    with TemporaryDirectory() as directory, ExitStack() as stack:
        roots = (args.parent, staged(directory, args.mode))
        engines = [stack.enter_context(kernel(args.settings, root=root))[0] for root in roots]
        output["revisions"] = check_revisions(engines[1], args.mode)
        output["columns"] = check_column_replies(engines[1], args.mode, groups)
        for phase, batch in zip(STAGES, groups, strict=True):
            report = measured(engines, batch, args.mode)
            output["phases"][phase] = report
            print(phase, len(batch), dict(report["work"]), report["median_ns"], flush=True)
    with args.output.open("x") as f:
        json.dump(output, f, separators=(",", ":"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for name in ("settings", "questions", "parent", "output"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--mode", choices=("trial", "installed", "withdrawn", "ancestor"), default="trial")
    run(ap.parse_args())
