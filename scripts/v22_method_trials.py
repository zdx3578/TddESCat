"""Five sealed populations for improvement of the finite gain generator."""
from collections import Counter
import gzip
import json
from statistics import median
from time import perf_counter_ns, time_ns

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_methods import ROOT_GRAPH, benchmark, issue, modify
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import population, tasks
from tests.bench.v22_method_audit import revision, verify
from tests.bench.v22_partition_audit import kernel
from tests.bench.v22_task_cut import ROUNDS

# No privilege to create control, skip an event or change an observation.
PURPOSE = "total_single_valued_history_gain"
PAIRS = 4


def supported(roots, clauses):
    """Each clause is an independently sufficient set of derivation parents."""
    active = set(roots)
    for name, choices in clauses:
        require(name not in active and choices and all(choices), "missing proof")
        if any(set(s) <= active for s in choices):
            active.add(name)
    return active


def withdrawal(lineage):
    """Invalidate an actual ancestor while keeping the independent fixed calculation."""
    roots, clauses = {"fixed"}, []
    names = ["fixed"]
    for i, step in enumerate(lineage):
        basis = step["closed"]
        review = step["review"]
        roots.update((basis, review))
        item = step["generator"]
        uses = step["consumed"]
        clauses += [(item, [[names[-1], basis, review]]), (uses, [[item]]),
                    ("answer-"+str(i), [[uses], ["fixed", review]])]
        names.append(item)
    all_proofs = supported(roots, clauses)
    require(all(name in all_proofs for name, _ in clauses), "unreachable publication")
    tests = []
    for i, step in enumerate(lineage):
        remaining = supported(roots - {step["closed"]}, clauses)
        require(all(x in remaining for x in names[:i+1]) and
                all(x not in remaining for x in names[i+1:]) and
                all(s["consumed"] not in remaining for s in lineage[i:]) and
                all("answer-"+str(j) in remaining for j in range(len(lineage))), "stale or overbroad retirement")
        tests.append(dict(root=step["closed"], retired=sorted(all_proofs-remaining), retained=sorted(remaining)))
    return tests


def compare(ask, metrics, graphs, problems, expected):
    runs = {name: [] for name in graphs}
    # Counterbalanced, fixed repeat count, all tasks on every pass. Include
    # serialization and response checks, exclude the independent pair oracle.
    for _ in range(PAIRS):
        for name in [*graphs, *reversed(graphs)]:
            row = benchmark(ask, metrics, graphs[name], problems, expected)
            runs[name].append(row)
    middle = {k: {field: median(r[field] for r in rows) for field in rows[0]} for k, rows in runs.items()}
    old, new = middle["parent"], middle["candidate"]
    lower = new["visits"] < old["visits"]

    def kernel_cost(r):
        return r["generation_ns"] + r["execution_ns"]

    return dict(medians=middle, samples=runs, fewer_visits=lower,
                faster_compute=kernel_cost(new) < kernel_cost(old),
                faster_service=new["elapsed_ns"] < old["elapsed_ns"])


def panel(ctx, population, stage, graph, *, parent=None, ancestor=None):
    directory = ctx.output/stage
    directory.mkdir()
    graphs = {"candidate": graph}
    if parent is not None:
        graphs["parent"] = parent
    if parent is not None and parent != ROOT_GRAPH:
        graphs["fixed"] = ROOT_GRAPH
    games = population["rounds"][stage]
    frozen = dict(purpose=PURPOSE, stage=stage, source=ancestor, graphs=graphs,
                  games={g: population["captures"][g] for g in games}, pairs=PAIRS)
    save(directory/"frozen.json", frozen)
    seal = file_digest(directory/"frozen.json")
    problems, expected, closed, consumers = [], [], [], []
    oracle = 0
    book = directory/"trace.jsonl.gz"
    with kernel(ctx.settings) as (ask, metrics), gzip.open(book, "xt", encoding="utf-8") as stream:
        def resolve(q):
            nonlocal oracle
            # The graph under adoption produces the decision. The other
            # graphs are witnesses on exactly that input, never advisers.
            outputs = {}
            for name, code in graphs.items():
                row = issue(ask, code, q, proof=True)
                started = perf_counter_ns()
                verify(code, q, row)
                oracle += perf_counter_ns()-started
                outputs[name] = row
            result = outputs["candidate"]
            require(all(row["gains"] == result["gains"] for row in outputs.values()), "answers diverged")
            closed.append(result)
            expected.append(result["gains"])
            problems.append(q)
            return dict(gains=result["gains"], proofs=outputs)

        def record(window):
            consumers.extend([digest([entry["question"], entry["consumed"]]) for entry in window["trace"]])
            print(json.dumps(window, separators=(",", ":")), file=stream)

        games_checked = dict(tasks(games, population["captures"], resolve, record))
        require(closed and len(closed) == len(consumers), "no later consumption")
        cost = compare(ask, metrics, graphs, problems, expected) if parent is not None else None
    require(file_digest(directory/"frozen.json") == seal, "parent or domain changed")
    totals = sum(map(Counter, games_checked.values()), Counter())
    require(set(games_checked) == set(games) and totals["paid"] == 50*len(games), "truncated source")
    report = dict(seal=seal, trace=file_digest(book), consumers=digest(consumers), games=games_checked,
                  totals=dict(totals), oracle_ns=oracle, metrics=metrics, cost=cost)
    save(directory/"report.json", report)
    print(stage, dict(totals), cost and cost["medians"], flush=True)
    return report, closed


def execute(ctx):
    start = time_ns()
    pop = population()
    require(tuple(pop["rounds"]) == ROUNDS and len({v for v in pop["captures"].values()}) == 25,
            "overlapping generator evidence")
    save(ctx.output/"population.json", pop)
    graph = ROOT_GRAPH
    current, work = panel(ctx, pop, ROUNDS[0], graph)
    lineage = []
    for review, use in zip(ROUNDS[1::2], ROUNDS[2::2], strict=True):
        with kernel(ctx.settings) as (ask, metrics):
            edit = modify(ask, graph, work)
        revision(graph, work, edit)
        source = digest(current)
        freeze = dict(proposed_ns=time_ns(), closed=source, modifier=edit, metrics=metrics, purpose=PURPOSE)
        save(ctx.output/(review+".proposal.json"), freeze)
        require(edit["site"], "no distinct successor induced by this parent")
        candidate = edit["graph"]
        checked, _ = panel(ctx, pop, review, candidate, parent=graph, ancestor=digest(freeze))
        cost = checked["cost"]
        accepted = cost["fewer_visits"] and cost["faster_compute"] and cost["faster_service"]
        grant = dict(verified_ns=time_ns(), closed=source, review=digest(checked), generator=digest(candidate),
                     proposal=digest(freeze), accepted=accepted, authority="calculation_only")
        save(ctx.output/(review+".verdict.json"), grant)
        require(accepted, "held-out cost gate rejected "+review)
        # The review instances cannot train the next modifier. Adoption
        # begins only in the following service and on disjoint captures.
        current, work = panel(ctx, pop, use, candidate, parent=graph, ancestor=digest(grant))
        require(current["totals"]["programs"] and current["cost"]["fewer_visits"], "no new work consumed")
        lineage.append(dict(grant, consumed=current["consumers"], next_source=digest(current)))
        save(ctx.output/(use+".lineage.json"), lineage)
        graph = candidate
    require(pop == population(), "source changed")
    removed = withdrawal(lineage)
    save(ctx.output/"withdrawals.json", removed)
    from scripts.v22_revision_study import revision_trials
    revisions = revision_trials(ctx, pop, version=8)
    return dict(scope=PURPOSE, started=start, archive=pop["archive"], lineage=lineage, graph=graph,
                observed_revisions=revisions,
                committed_generations=len(lineage), withdrawal_checks=len(removed), control=False)
