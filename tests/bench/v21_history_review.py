"""Validate finite public histories against a pinned audit and independent native CAP quotients."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
import argparse
import gzip
import json
import resource
import time

import numpy as np

from tests.bench.v21_history_cap import Native, assess, canonical, digest, options, require, write_json
from tests.bench.v21_history_inputs import EXTRA, LEVELS, PURPOSES, check_sources, corpus


@contextmanager
def archive(path):
    with path.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=3) as out:
        yield lambda value: out.write(canonical(value) + b"\n")


def compare(left, right):
    """Report exact locations and differences, including missing windows. Coordinates are zero based."""
    before = left.inputs["bound"]
    require(before == right.inputs["bound"], "witness current inputs differ")
    width, size = before[0][3], len(before[2])
    a = np.frombuffer(left.track, dtype=np.uint8).reshape(-1, size)
    b = np.frombuffer(right.track, dtype=np.uint8).reshape(-1, size)
    agreed_size = min(len(a), len(b))
    changed = a[:agreed_size] != b[:agreed_size]
    first = None
    if changed.any():
        offset = int(changed.argmax())
        window, pixel = divmod(offset, size)
        row, column = divmod(pixel, width)
        first = dict(window=window, row=row, column=column, values=[int(a[window, pixel]), int(b[window, pixel])])
    elif len(a) != len(b):
        first = dict(window=agreed_size, missing="left" if len(a) < len(b) else "right")
    return dict(locations=[left.location, right.location], commands=[left.command, right.command],
                prior=[left.prior, right.prior], windows=[len(a), len(b)], first=first,
                first_frame_difference=int(changed[0].sum()), endpoint_difference=int((a[-1] != b[-1]).sum()),
                distinguish=[level for level in LEVELS + EXTRA
                             if left.query(level, "length")[:2] != right.query(level, "length")[:2]])


def equivalent_collision(indices, coarse, fine):
    """One witness of equal coarse outcome and unequal fine outcomes. Never enumerate pairs."""
    previous = {}
    for index in indices:
        key = coarse[index]
        other = previous.get(key)
        if other is not None and fine[other] != fine[index]:
            return other, index
        previous[key] = index
    return None


def alternatives(indices, labels):
    # Canonical class numbers follow first appearance rather than native representative order.
    names = {}
    return [names.setdefault(labels[i], len(names)) for i in indices]


def partitions(rows, level, results, examples, emit, aliases):
    labels = {k: r.refined_classes for k, r in results.items()}
    repeated = []
    alias = Counter(same_end_different_path=0, same_path_distinct_successor=0)
    groups = defaultdict(list)
    for i, key in enumerate(results["path"].input_classes):
        require(key is not None, "missing public key")
        groups[key].append(i)
    require(all(r.counts["keys"] == len(groups) for r in results.values()), "input class count mismatch")
    for members in groups.values():
        if len(members) < 2:
            continue
        splits, pairs = {}, {}
        for purpose, result in results.items():
            require(len({result.input_classes[i] for i in members}) == 1, "input partition depends on answer")
            column = alternatives(members, labels[purpose])
            if any(column):
                splits[purpose] = column
                pairs[purpose] = (members[0], members[next(j for j, code in enumerate(column) if code)])
        repeated.append([members, splits])
        if not splits:
            continue
        for name, coarse, fine in (("same_end_different_path", "endpoint", "path"),
                                   ("same_path_distinct_successor", "path", "joint")):
            pair = equivalent_collision(members, labels[coarse], labels[fine])
            if pair is not None:
                pairs[name] = pair
                alias[name] += 1
        details = {}
        for kind, pair in pairs.items():
            details.setdefault(pair, []).append(kind)
        evidence = []
        for (i, j), reasons in details.items():
            difference = compare(rows[i], rows[j])
            for kind in reasons:
                if kind in ("endpoint", "same_end_different_path"):
                    goal = "endpoint" if kind == "endpoint" else "path"
                    examples.setdefault(f"{level}_{goal}_conflict", difference)
            evidence.append(dict(indices=[i, j], conflicts=reasons, **difference))
        emit(dict(level=level, capture=rows[0].location[1], members=members,
                  frequencies={k: sorted(Counter(v).values(), reverse=True) for k, v in splits.items()},
                  witnesses=evidence))
    aliases[level].update(alias)
    return repeated


def historical(summary, aliases):
    result = {}
    for level, by_purpose in summary.items():
        path, end = by_purpose["path"], by_purpose["endpoint"]
        result[level] = {name: path[name] for name in ("keys", "actions", "repeated", "repeated_actions")}
        result[level].update(incompatible_endpoints=end["conflicts"], incompatible_paths=path["conflicts"],
                             incompatible_lengths=by_purpose["length"]["conflicts"],
                             same_end_different_path=aliases[level]["same_end_different_path"],
                             endpoint_errors_at_least=end["minimum_errors"], path_errors_at_least=path["minimum_errors"])
    return result


def match(reference, report):
    for name in ("counts", "totals"):
        require(report[name] == reference[name], "different " + name)
    for name, levels in (("projections", LEVELS), ("within_capture", LEVELS + ("refine_after_conflict",))):
        require({k: report[name][k] for k in levels} == reference[name], "different " + name)
    require(report["source"]["validator"] == reference["protocol_sha256"], "public validator")
    for label, sample in reference["samples"].items():
        if label.endswith("_conflict"):
            require(canonical(report["examples"][label]["locations"]) == canonical(sample), "different " + label)


def add_work(total, counters):
    widest = max(total["widest"], counters["widest"])
    total.update(counters)
    total["widest"] = widest


def review(experiment, identity, dest, engine):
    summary = defaultdict(lambda: defaultdict(Counter))
    examples, aliases, work = {}, defaultdict(Counter), defaultdict(Counter)
    started = time.perf_counter()
    with archive(dest / "partition.jsonl.gz") as save, archive(dest / "counterexamples.jsonl.gz") as trace:
        for file, rows, counts, scores, coverage in corpus(experiment, identity):
            levels = {}
            for level in LEVELS + EXTRA:
                answers = {}
                for purpose in PURPOSES:
                    answers[purpose] = result = assess(engine, [r.query(level, purpose) for r in rows])
                    summary[level][purpose].update(result.counts)
                    add_work(work[level], result.work)
                levels[level] = partitions(rows, level, answers, examples, trace, aliases)
            save(dict(capture=file, locations=[[r.location[0], r.location[2]] for r in rows], levels=levels))
            print(file, len(rows), round(time.perf_counter() - started, 3), flush=True)
    totals = sum(counts.values(), Counter())
    require(coverage["dispatch"] == totals["continuous"] + coverage["boundaries"], "lost command")
    require(totals["fully_restored"] + totals["unchanged"] + totals["nonempty"] == totals["continuous"],
            "incomplete temporal classification")
    findings = dict(source=identity, coverage=coverage, counts=counts, totals=totals,
                    native_checked=summary, aliases=aliases, projections=historical(summary, aliases),
                    within_capture=scores, examples=examples)
    return findings, work


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("experiment", "implementation", "reference", "output"):
        parser.add_argument(field, type=Path)
    options(parser)
    args = parser.parse_args()
    started = time.perf_counter_ns()
    identity = check_sources(args.experiment, args.implementation, args.reference)
    reference = json.loads(args.reference.read_bytes())
    args.output.mkdir(parents=True, exist_ok=False)
    with Native(args.gap, args.gap_root, args.width, args.cache, args.output / "gap.log") as engine:
        findings, work = review(args.experiment, identity, args.output, engine)
    require(check_sources(args.experiment, args.implementation, args.reference) == identity, "changed inputs")
    match(reference, findings)
    write_json(args.output / "findings.json", findings)
    totals = Counter()
    for counters in work.values():
        add_work(totals, counters)
    files = {path.name: dict(bytes=path.stat().st_size, sha256=digest(path)) for path in sorted(args.output.iterdir())}
    own = resource.getrusage(resource.RUSAGE_SELF)
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    code = {name: digest(Path(__file__).with_name(name)) for name in ("v21_history_review.py", "v21_history_inputs.py")}
    write_json(args.output / "resources.json", dict(files=files, code=code, native=engine.metadata, work=work,
               total=totals, transport=engine.measure, elapsed_ns=time.perf_counter_ns() - started,
               python_cpu_seconds=own.ru_utime + own.ru_stime, gap_cpu_seconds=child.ru_utime + child.ru_stime,
               python_maxrss_kib=own.ru_maxrss, gap_maxrss_kib=child.ru_maxrss))
    print("matched", files["findings.json"]["sha256"], flush=True)


if __name__ == "__main__":
    main()
