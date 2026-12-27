"""Discover finite fibre filters in a private copy of the ordinary GAP/CAP package."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import tomllib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.v22_operational import digest, require
from scripts.v22_publish_sections import PHASES, adaptations, answer, channel, inputs
from tests.bench.v22_partition_audit import ROOT, kernel
from tests.bench.v22_section_audit import request

HERE = Path(__file__).resolve()
GAP = HERE.with_suffix(".g")
PACKAGE = Path("gap/ActionCognition")
HISTORY = ROOT / "tests/fixtures/v22_joint_fold/pure.jsonl.gz"
LIVE = ROOT / "tests/fixtures/v22_sections/live.jsonl.gz"
KIND = ("goal", "join")
ROUNDS = 20
SOURCES = (
    "gap/FiniteActions.gi",
    "gap/MethodGeneration.gi",
    "gap/goal.proof",
    "gap/sections.proof",
    "bin/serve.g",
    "protocol.tsv",
)


def numbers(path):
    return [list(map(int, line.split())) for line in path.read_text().splitlines()]


def probe(folder, rows):
    require(
        rows and all(r and all(type(x) is int and x >= 0 for x in r) for r in rows), "expected unsigned integer probe"
    )
    package = folder / PACKAGE
    shutil.copytree(ROOT / PACKAGE, package)
    source = package / "gap"
    shutil.copyfile(GAP, source / GAP.name)
    (source / "probe.in").write_text("".join(" ".join(map(str, row)) + "\n" for row in rows))
    with (package / "read.g").open("a") as f:
        f.write('\nReadPackage("ActionCognition","gap/v22_fibre_synthesis.g");\n')
        if rows == [[0]]:
            f.write("FibreChecks();\n")
        f.write("FibreAttach();\n")
    return source


def count(kind, data, expected):
    first, cols = data
    if kind == "join":
        return [2, first, len(expected) // 2, first + len(cols)]
    active = [i for i, value in enumerate(first) if value == 2]
    visits = sum(next((k for k, col in enumerate(cols, 1) if col[i] == 1), len(cols)) for i in active)
    return [1, len(active), sum(expected[:2]), visits]


def trace(settings, folder, cases):
    source = probe(folder, [[0]])
    evidence = []
    with kernel(settings, root=folder) as (ask, _):
        for kind, data, *_ in cases:
            expected = answer(kind, data)
            require(request(ask, kind, data) == expected, "changed parent")
            evidence.append(count(kind, data, expected))
    require(numbers(source / "observed.rows") == evidence, "wrong parent dependencies")
    return evidence


def profiles(evidence):
    groups = []
    for task in (1, 2):
        pairs = [(n, k) for key, n, k, _ in evidence if key == task]
        groups.append([len(pairs), sum(n for n, k in pairs), sum(k for n, k in pairs), sum(n > k for n, k in pairs)])
    return groups


def check_wires(wires, *, historical=False):
    # Interpret the generated words independently of the search. A
    # single input fixes the action of each port; continuation must
    # implement intersection on every state, including unseen ones.
    for wire, (width, ports) in zip(wires, [(3, [3, 2]), (2, [2])], strict=True):
        require(all(type(x) is int and x >= 0 for x in wire) and wire[:2] == [len(ports), width], "bad output family")
        ranks = wire[2 : 2 + width]
        paths, cuts = [], []
        i = 2 + width
        for block in (paths, cuts):
            for _ in ports:
                require(i < len(wire), "truncated port")
                n = wire[i]
                block.append(wire[i + 1 : i + n + 1])
                i += 1 + n
        section = channel((width, ports))
        require(wire[i : i + len(section)] == section, "changed finite reader")
        parent = wire[i + len(section) :]
        require((width == 3 and len(parent) >= 3) or (width == 2 and not parent), "wrong finite family")
        require(
            sorted(paths) == [[i] for i in range(1, len(ports) + 1)]
            and cuts == [[j for j, r in enumerate(ranks, 1) if r <= k] for k in range(1, len(ports) + 1)],
            "changed support",
        )
        routes = paths + [[]]
        require(
            all(
                1 <= rank <= len(routes) and routes[rank - 1] == [j for j, p in enumerate(ports, 1) if p == label]
                for label, rank in enumerate(ranks, 1)
            ),
            "changed port or omission",
        )
        if width == 3:
            size, start, classes = parent[:3]
            end = 6 + size + classes * size
            require(1 <= start <= size and 1 <= classes <= 3 and len(parent) == end + size, "wrong parent width")
            if not historical:
                require(parent == numbers(ROOT / PACKAGE / "gap/goal.proof")[0][: end + size], "stale finite parent")
            read, symbols = parent[3 : 3 + size], parent[3 + size : 6 + size]
            require(
                set(read) == {1, 2, 3} and read[start - 1] == 3 and set(symbols) == set(range(1, classes + 1)),
                "not a conjunction",
            )
            require(ranks[read[start - 1] - 1] == 1, "missing initial support")
            for state, value in enumerate(read):
                successors = [parent[6 + size + (symbol - 1) * size + state] for symbol in symbols]
                require(
                    all(1 <= j <= size for j in successors)
                    and [read[j - 1] for j in successors] == [min(value, a) for a in range(1, 4)]
                    and [ranks[read[j - 1] - 1] for j in successors] == [max(ranks[value - 1], r) for r in ranks]
                    and parent[end + state] == int(all(j == state + 1 for j in successors)),
                    "ordered dependence",
                )


def origins(cases):
    return [digest([(key, source) for k, _, source, key in cases if k == kind]) for kind in KIND]


def freeze(training, observations, *, archived_graph=None):
    keys = set()
    expected = []
    for k, data, src, key in training:
        require(
            key == digest([k, data]) and key not in keys and len(src[3]) == 64, "missing or repeated training problem"
        )
        keys.add(key)
        expected.append(count(k, data, answer(k, data)))
    stats = profiles(expected)
    require(
        digest(observations) == digest(expected) and all(r[0] >= 2 and r[3] >= 2 for r in stats),
        "insufficient parent demand",
    )
    files = [ROOT / PACKAGE / f for f in SOURCES] + [GAP, HERE]
    if archived_graph is None:
        graph = {str(f.relative_to(ROOT)): sha256(f.read_bytes()).hexdigest() for f in files}
    else:
        # The archived parent is bound by the original digest at all
        # three phases. Historical replay never passes it to the service.
        graph = archived_graph
        require(
            isinstance(graph, dict)
            and graph.keys() == {str(f.relative_to(ROOT)) for f in files}
            and all(
                isinstance(v, str) and len(v) == 64 and all(ch in "0123456789abcdef" for ch in v)
                for v in graph.values()
            ),
            "invalid historical graph",
        )
    return dict(
        graph=graph,
        origins=origins(training),
        profiles=stats,
        control=False,
        production=False,
    )


def permissions(seal, available):
    return [int(x == y) for x, y in zip(seal["origins"], origins(available), strict=True)]


def revised(kind, data):
    yield from adaptations(kind, data)
    if kind == "goal":
        access, cols = data
        # Preserve the occurrence index even for an equal trailing column.
        yield access, [*cols, cols[0]]


def estimate(samples, costs):
    require(
        len(samples) == 2
        and all(len(arm) == ROUNDS for arm in samples)
        and all(
            len(v) == 4 and all(type(x) is int and x > 0 for x in v) and v[0] <= v[1] for arm in samples for v in arm
        ),
        "incomplete service timings",
    )
    require(all(a[2:] == b[2:] for a, b in zip(*samples)), "different traffic")
    times = [[median(column) for column in zip(*arm)][:2] for arm in samples]
    wins = [sum(b[i] < a[i] for a, b in zip(*samples)) for i in range(2)]
    require(
        costs
        and all(
            len(v) == 4 and all(type(x) is int and x > 0 for x in v) and v[0] <= v[1] and v[2] <= v[3] for v in costs
        ),
        "incomplete per-question measurements",
    )
    improved = sum(c < a and d < b for a, b, c, d in costs)
    faster = all(a > b for a, b in zip(*times)) and min(wins) > ROUNDS // 2 and 2 * improved > len(costs)
    return dict(
        median_ns=times,
        wins=wins,
        improved=improved,
        slower=[sum(v[i + 2] > v[i] for v in costs) for i in range(2)],
        faster=faster,
    )


def check(output, case, use, actual, expected):
    if actual != expected:
        path = output / "first-error.json"
        path.write_text(json.dumps(dict(case=case, use=use, actual=actual, reference=expected)))
        raise ValueError(f"first mismatch saved to {path}")
    return actual


def measured(detail, samples, repeats, size):
    costs = [[] for _ in range(size)]
    for arm, batches in zip(detail, samples, strict=True):
        require(len(arm) == size and all(len(row) == ROUNDS for row in arm), "wrong request count")
        for i, row in enumerate(arm):
            require(all(len(pair) == 2 and 0 < pair[0] <= pair[1] for pair in row), "missing request cost")
            costs[i].extend(round(median(v) / repeats) for v in zip(*row))
        for r, batch in enumerate(batches):
            require(
                sum(row[r][0] for row in arm) == batch[0] and sum(row[r][1] for row in arm) <= batch[1],
                "unpaid requests",
            )
    return costs


def execute(output, arms, phase, family, cases, jobs):
    repeats = (128 + len(cases) - 1) // len(cases)
    references = [answer(k, data) for k, data, *_ in cases]
    # Keep the input order in both arms. Alternate the first process.
    samples = [[], []]
    detail = [[[] for _ in cases] for _ in arms]
    for r in range(ROUNDS):
        for j in (r % 2, 1 - r % 2):
            ask, meters = arms[j]
            start = meters.copy()
            per = [[0, 0] for _ in cases]
            begin = perf_counter_ns()
            for _ in range(repeats):
                for i, case in enumerate(cases):
                    t0 = perf_counter_ns()
                    wire0 = meters["runtime_ns"]
                    actual = request(ask, family, case[1])
                    check(output, case, ("timed", j, r), actual, references[i])
                    per[i][0] += meters["runtime_ns"] - wire0
                    per[i][1] += perf_counter_ns() - t0
            samples[j].append(
                [
                    meters["runtime_ns"] - start["runtime_ns"],
                    perf_counter_ns() - begin,
                    meters["sent"] - start["sent"],
                    meters["received"] - start["received"],
                ]
            )
            for i, pair in enumerate(per):
                detail[j][i].append(pair)
    raw = gzip.compress(json.dumps(detail, separators=(",", ":")).encode(), mtime=0)
    (output / f"{phase}-{family}.json.gz").write_bytes(raw)
    costs = measured(detail, samples, repeats, len(jobs))
    for job, cost in zip(jobs, costs, strict=True):
        job["cost"] = cost
    changed = [[], []]
    for case, job in zip(cases, jobs, strict=True):
        for j, (ask, _) in enumerate(arms):
            checks = []
            for i, data in enumerate(revised(family, case[1])):
                checks.append(check(output, case, ("revision", j, i), request(ask, family, data), answer(family, data)))
            changed[j].append(checks)
        job["changes"] = len(checks)
    return dict(
        family=family,
        identity=digest(cases),
        repeats=repeats,
        samples=samples,
        jobs=jobs,
        revised=list(map(digest, changed)),
        raw=sha256(raw).hexdigest(),
        medians=digest(costs),
        result=estimate(samples, costs),
    )


def plan(folder, seal, n, flags, *, learn=False, retire=False):
    params = [[1 if learn else 2, *flags, n], *seal["profiles"]]
    if not learn:
        params.extend(seal["wires"])
    source = probe(folder, params)
    if retire:
        (source / "sections.proof").write_text("0\n")
    return source


def compare(settings, output, folder, seal, phase, cases):
    source = plan(folder, seal, len(cases), [1, 1], learn=phase == "discovery")
    with kernel(settings) as parent, kernel(settings, root=folder) as child:
        wires = numbers(source / "inferred.rows")
        check_wires(wires)
        if phase == "discovery":
            seal["wires"] = wires
        require(wires == seal["wires"], "unsound generated plan")
        groups = []
        for family in KIND:
            tasks = [case for case in cases if case[0] == family]
            jobs = []
            # Untimed warm-up includes a native use witness for every input.
            for case in tasks:
                expected = answer(family, case[1])
                a, b = [
                    check(output, case, ("warm", j), request(ask, family, case[1]), expected)
                    for j, (ask, _) in enumerate((parent, child))
                ]
                jobs.append(
                    dict(
                        source=case[2],
                        key=case[3],
                        opportunity=count(family, case[1], expected),
                        parent=a,
                        child=b,
                        first_error=None,
                    )
                )
            groups.append((tasks, jobs))
        audits = iter(numbers(source / "actual.rows"))
        for _, jobs in groups:
            for job in jobs:
                job["used"] = next(audits)
        require(next(audits, None) is None, "extra native request")
        reports = [execute(output, [parent, child], phase, k, *pair) for k, pair in zip(KIND, groups, strict=True)]
        return dict(
            phase=phase,
            frozen=digest(seal),
            plans=wires,
            groups=reports,
            startup=[arm[1]["startup_ns"] for arm in (parent, child)],
        )


def replay(settings, output, folder, seal, tasks, flags, use, *, retire=False, stale=False):
    if stale:
        seal = dict(seal, wires=list(reversed(seal["wires"])))
    source = plan(folder, seal, len(tasks), flags, retire=retire)
    with kernel(settings, root=folder) as (ask, _):
        wires = numbers(source / "inferred.rows")
        require(
            wires == [w if flag and not (retire or stale) else [0] for flag, w in zip(flags, seal["wires"])],
            "stale or missing plan",
        )
        answers = [check(output, c, use, request(ask, c[0], c[1]), answer(*c[:2])) for c in tasks]
    return [[used, result] for used, result in zip(numbers(source / "actual.rows"), answers, strict=True)]


CONTRAST = [
    ("goal", [[2, 2], [[1, 3], [3, 1], [1, 1]]]),
    ("goal", [[2, 2], [[1, 1], [3, 1], [1, 3]]]),
    ("goal", [[2, 2, 1], [[2, 3, 3]]]),
    ("join", [4, [4, 6, 2, 1]]),
    ("join", [4, [1, 2, 6, 4]]),
    ("join", [1, [2]]),
]


def ordered(cases):
    return [c for k in KIND for c in cases if c[0] == k]


def retirement(seal, training):
    # Remove an entire original call (including any aliases), separately
    # for both dependencies. Refresh only from the initial training set.
    missing = sorted({next(c[2][3] for c in training if c[0] == k) for k in KIND})
    flags = permissions(seal, [c for c in training if c[2][3] not in missing])
    require(flags == [0, 0], "orphan child still enabled")
    return dict(missing=missing, flags=flags)


def gate(records):
    return [int(all(r["groups"][i]["result"]["faster"] for r in records)) for i in range(2)]


def witness(case, flags):
    kind, data = case[:2]
    result = answer(kind, data)
    op, _, _, steps = count(kind, data, result)
    used = flags[op - 1]
    return [[op, used, len(data[1]) if used and kind == "join" else steps], result]


def verify(audit, corpus=None, directory=None, *, historical=False):
    stages, population = inputs(HISTORY, LIVE) if corpus is None else corpus
    seal = freeze(stages[0], audit["observations"], archived_graph=audit["seal"]["graph"] if historical else None)
    seal["wires"] = audit["records"][0]["plans"]
    check_wires(seal["wires"], historical=historical)
    versions = audit["versions"]
    require(
        digest(audit["seal"]) == digest(seal)
        and audit["population"] == population
        and set(versions) == {"gap", "cap", "finsets_for_cap"}
        and all(isinstance(v, str) and v for v in versions.values())
        and (
            historical
            or versions == tomllib.loads((ROOT / "config/action-category.toml.example").read_text())["versions"]
        ),
        "foreign question or parent",
    )
    records = audit["records"]
    for phase, cases, record in zip(PHASES, stages, records, strict=True):
        require(
            record["phase"] == phase
            and record["frozen"] == digest(seal)
            and record["plans"] == seal["wires"]
            and len(record["startup"]) == 2
            and all(type(t) is int and t > 0 for t in record["startup"]),
            "unfrozen program",
        )
        for k, group in zip(KIND, record["groups"], strict=True):
            tasks = [c for c in cases if c[0] == k]
            require(
                group["family"] == k
                and group["identity"] == digest(tasks)
                and group["repeats"] == (128 + len(tasks) - 1) // len(tasks),
                "wrong family",
            )
            revisions, costs = [], []
            for c, job in zip(tasks, group["jobs"], strict=True):
                used, result = witness(c, [1, 1])
                edits = [answer(k, d) for d in revised(k, c[1])]
                revisions.append(edits)
                costs.append(job["cost"])
                expected = dict(
                    source=c[2],
                    key=c[3],
                    opportunity=count(k, c[1], result),
                    used=used,
                    parent=result,
                    child=result,
                    first_error=None,
                    changes=len(edits),
                    cost=job["cost"],
                )
                require(digest(job) == digest(expected), "source, consumption or reply changed")
            if directory is not None:
                raw = (directory / f"{phase}-{k}.json.gz").read_bytes()
                require(
                    sha256(raw).hexdigest() == group["raw"]
                    and measured(json.loads(gzip.decompress(raw)), group["samples"], group["repeats"], len(tasks))
                    == costs,
                    "wrong detailed measurements",
                )
            require(
                group["medians"] == digest(costs)
                and group["revised"] == [digest(revisions)] * 2
                and digest(group["result"]) == digest(estimate(group["samples"], costs)),
                "wrong cost or source edit",
            )
    admit = gate(records[:2])
    require(
        digest(audit["withdrawal"]) == digest(retirement(seal, stages[0]))
        and digest(audit["trial"]) == digest(admit)
        and digest(audit["retained"]) == digest(gate(records)),
        "incorrect trial scope or eligibility",
    )
    full = [c for group in stages for c in ordered(group)] + CONTRAST
    for key, calls, flags in (
        ("withdrawn", full, [0, 0]),
        ("restored", full, [1, 1]),
        ("later", ordered(stages[2]), admit),
        ("parent_removed", CONTRAST, [0, 0]),
        ("stale", CONTRAST, [0, 0]),
    ):
        require(digest(audit[key]) == digest([witness(c, flags) for c in calls]), f"incorrect {key}")
    return [g["result"] for r in records for g in r["groups"]]


def run(settings, output):
    output.mkdir(parents=True, exist_ok=False)
    stages, population = inputs(HISTORY, LIVE)
    active = [1, 1]
    with TemporaryDirectory(dir=output) as temp:
        work = Path(temp)
        observations = trace(settings, work / "observe", stages[0])
        seal = freeze(stages[0], observations)
        records = []
        audit = dict(
            seal=seal,
            observations=observations,
            population=population,
            versions=tomllib.loads(settings.read_text())["versions"],
            records=records,
        )
        for phase, cases in zip(PHASES, stages, strict=True):
            if phase == "reuse":
                audit["trial"] = gate(records)
                (output / "trial.json").write_text(json.dumps(audit))
                audit["later"] = replay(settings, output, work / "later", seal, ordered(cases), audit["trial"], "later")
            record = compare(settings, output, work / phase, seal, phase, cases)
            records.append(record)
            if phase == "discovery":
                (output / "frozen.json").write_text(json.dumps(audit))
            print(phase, [g["result"] for g in record["groups"]], flush=True)
        audit["retained"] = gate(records)
        audit["withdrawal"] = retirement(seal, stages[0])
        full = [c for group in stages for c in ordered(group)] + CONTRAST
        audit["withdrawn"] = replay(
            settings, output, work / "removed", seal, full, audit["withdrawal"]["flags"], "removed"
        )
        audit["restored"] = replay(settings, output, work / "restored", seal, full, active, "restored")
        for key, options in (("parent_removed", dict(retire=True)), ("stale", dict(stale=True))):
            audit[key] = replay(settings, output, work / key, seal, CONTRAST, active, key, **options)
    packed = gzip.compress(json.dumps(audit, separators=(",", ":")).encode(), mtime=0)
    (output / "audit.json.gz").write_bytes(packed)
    verify(json.loads(gzip.decompress(packed)), directory=output)
    print("verified", audit["trial"], audit["retained"], len(packed), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument(
        "--current", action="store_true", help="also require current sources to match the archived build"
    )
    args = parser.parse_args()
    if args.settings:
        run(args.settings, args.path)
    else:
        summary = verify(
            json.loads(gzip.decompress(args.path.read_bytes())), directory=args.raw, historical=not args.current
        )
        print("current" if args.current else "historical", summary)
