"""Exercise a generated signed-count restriction on disjoint frozen requests."""
import argparse
from collections import Counter
from contextlib import ExitStack
from itertools import combinations
import gzip
import json
from pathlib import Path
import shutil
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import sys

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/"python/src")]

from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_partition_audit import ROOT, kernel

PARENT = "b43d544013a731d1d788654315db6c0a6f1c4752"
PHASES = ("derive", "review", "consume", "next_review", "next_consume")
PACKAGE = Path("gap/ActionCognition")


def question_text(path):
    if path.suffix == ".gz":
        return gzip.decompress(path.read_bytes()).decode()
    return path.read_text()


def panels(path):
    # Freeze game partitions before observing service costs. Keep repeats
    # and original definition order, including all aliases at a tie.
    rows = []
    for line in question_text(path).splitlines():
        game, step, n, count, group, answers, m, columns, origin, report = line.split("\t")
        body = [list(map(int, v.split())) for v in (count, group, answers, m, columns, origin)]
        rows.append((game, int(step), int(n), body, list(map(int, report.split()))))
    pop = population()
    games = sorted({r[0] for r in rows}, key=lambda x: digest([pop["archive"], x]))
    require(set(games) <= set(pop["captures"]) and len(games) == 11 and len(rows) == 570, "missing original work")
    cuts = [0, 3, 5, 7, 9, 11]
    return [[row for row in rows if row[0] in games[a:b]] for a, b in zip(cuts, cuts[1:])]


def expected(n, body):
    (count,), group, answers, (width,), cols, aliases = body
    require(len(group) == len(answers) == n and len(cols) == n*width and count == len(aliases)
            and set(aliases) == set(range(1, width+1)), "changed pair domain")
    readings = [cols[i:i+n] for i in range(0, len(cols), n)]
    # Independent pair definition, including zero scores and every tie.
    pairs = [(i, j) for i, j in combinations(range(n), 2) if group[i] == group[j] and answers[i] != answers[j]]
    scores = [sum(row[i] != row[j] for i, j in pairs) for row in readings]
    classes = {tuple(c.index(x) for x in c) for c in readings}
    k = len(classes)
    answer = [k, 2*k+2, max(scores), *[i for i, a in enumerate(aliases, 1) if scores[a-1] == max(scores)]]
    return answer, len(pairs)


def check_work(n, body, result, mode):
    reply, active = expected(n, body)
    require(result[:3]+result[7:] == reply, "lost a score, origin, or tie")
    policy, rows, compared, kept = result[3:7]
    width, nodes, _ = reply[:3]
    work = Counter(parent=n*nodes, histograms=n*nodes)
    if mode == "withdrawn":
        require([policy, rows, compared, kept] == [0]*4, "retired method leaked")
    else:
        groups, answers = body[1:3]
        capacity = n*(nodes-1)//(1+width)
        contacts = 0
        for i in range(n):
            extra = groups[:i].count(groups[i])
            if contacts+extra > capacity:
                require([policy, rows, compared, kept] == [
                    2, i+1, contacts, sum(groups[j] == groups[k] and answers[j] != answers[k]
                                          for j, k in combinations(range(i), 2))], "lost partial work")
                work["fallbacks"] += 1
                break
            contacts += extra
        else:
            require([policy, rows, compared, kept] == [1, n, contacts, active], "wrong pair fibre")
            work["histograms"] = 0
            work["uses"] += 1
            work["comparisons"] += kept*width
        work.update(rows=rows, common=compared)
    work["actual"] = work["histograms"] + work["comparisons"] + work["rows"] + work["common"]
    return work


def ask_gain(ask, n, body, detail=False):
    request = [[-body[0][0]], *body[1:]] if detail else body
    return ask(44, n, "gain_select", request)


def adaptations(n, body):
    _, groups, answers, (width,), columns, aliases = body
    def project(order):
        return [[len(aliases)], [groups[i] for i in order], [answers[i] for i in order], [width],
                [columns[j*n+i] for j in range(width) for i in order], aliases]
    yield n, project(range(n-1, -1, -1))
    yield n, [*body[:-1], aliases[::-1]]
    for omitted in range(n):
        order = [i for i in range(n) if i != omitted]
        if not order:
            continue
        q = project(order)
        # Relabel after withdrawal to keep every identifier bounded.
        def labels(seq):
            seen = {}
            return [seen.setdefault(x, len(seen)+1) for x in seq]
        q[1], q[2] = labels(q[1]), labels(q[2])
        q[4] = [x for j in range(width) for x in labels(q[4][j*len(order):(j+1)*len(order)])]
        yield len(order), q


def experiment(directory):
    # No experiment flag, arbitrary code or timing records enter production.
    shutil.copytree(ROOT/PACKAGE, directory/PACKAGE)
    path = directory/PACKAGE/"gap/MethodGeneration.gi"
    lines = path.read_text().splitlines()
    active = [i for i, row in enumerate(lines) if row.startswith('BindGlobal("ACPublishedPairs",')]
    require(len(active) == 1, "ambiguous activation")
    lines[active[0]] = 'BindGlobal("ACPublishedPairs",ACGainPairPlan(ACPublishedGain));'
    path.write_text("\n".join(lines)+"\n")


def measure(solvers, batch, mode, rounds):
    counters = Counter()
    cases = []
    trial = solvers[-1]
    for game, step, n, body, reply in batch:
        require(reply == expected(n, body)[0], "unexpected closed parent")
        require(ask_gain(solvers[0], n, body) == reply, "changed parent answer")
        new = ask_gain(trial, n, body, True)
        counters.update(check_work(n, body, new, mode))
        cases.append([game, step, digest(body), digest(reply), new[3:7]])
    samples = [[], []]
    for r in range(rounds):
        for index in ((1, 0) if r % 2 else (0, 1)):
            ask = solvers[index]
            start = perf_counter_ns()
            results = [ask_gain(ask, n, body, index == 1) for _, _, n, body, _ in batch]
            samples[index].append(perf_counter_ns()-start)
            for i, result in enumerate(results):
                if index:
                    require(result[3:7] == cases[i][-1], "unstable work")
                    result = result[:3]+result[7:]
                require(result == batch[i][-1], "unstable answer")
    # These changes are deliberately outside all measured intervals.
    for _, _, n, body, _ in batch:
        for size, modified in adaptations(n, body):
            check_work(size, modified, ask_gain(trial, size, modified, True), mode)
            counters["mutations"] += 1
    return dict(cases=cases, work=counters, samples=samples, median_ns=list(map(median, samples)))


def run(args):
    import subprocess
    require(subprocess.check_output(["git", "-C", args.parent, "rev-parse", "HEAD"], text=True).strip() == PARENT
            and not subprocess.check_output(["git", "-C", args.parent, "status", "--porcelain"]),
            "unfrozen parent")
    sets = panels(args.questions)
    output = dict(parent=PARENT, questions=digest(question_text(args.questions)), mode=args.mode, phases={})
    with TemporaryDirectory() as directory, ExitStack() as stack:
        root = Path(directory)
        if args.mode == "trial":
            experiment(root)
        elif args.mode == "withdrawn":
            shutil.copytree(ROOT/PACKAGE, root/PACKAGE)
            (root/PACKAGE/"gap/pairs.proof").write_text("0\n")
        else:
            root = ROOT
        solvers = [stack.enter_context(kernel(args.settings, root=base))[0] for base in (args.parent, root)]
        for phase, batch in zip(PHASES[:3], sets[:3], strict=True):
            result = measure(solvers, batch, args.mode, args.rounds)
            print(phase, len(batch), result["work"], result["median_ns"], flush=True)
            output["phases"][phase] = result
    with args.output.open("x") as f:
        json.dump(output, f, separators=(",", ":"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for arg in ("settings", "questions", "parent", "output"):
        ap.add_argument(arg, type=Path)
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--mode", choices=("trial", "withdrawn", "installed"), default="trial")
    run(ap.parse_args())
