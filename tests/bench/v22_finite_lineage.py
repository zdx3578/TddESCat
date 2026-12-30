"""在签发原件上重建第三位读者、逐项撤证和空库再生。

提取阶段独立复算生成读数和两名实际消费者。供原生进程读取的文件
仅含按动作冻结的输入三元组和重数。比较答案和撤证预期留在另一侧。
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v14_public_prefix import review_revision_headers
from scripts.v21_collect import save
from scripts.v22_finite_capabilities import DOMAIN, FiniteAudit, pattern, surface
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_operational import action, digest, require
from scripts.v22_phase_contract import public_reader_contracts, supervision
from tests.bench.v21_common_online import audit, classify


def shape(inputs):
    return DOMAIN.index(pattern(inputs)) + 1


def support_cases(paths, before):
    """One shared endpoint may disable several roles. Recompute the entire graph."""
    for role, alternatives in sorted(paths.items()):
        # The caller still owns the pre-state of the selected action. If the
        # previous event supplied it, withdraw that predecessor's own input.
        endpoints = [e if e != before else b for b, e in sorted(alternatives)]
        for test, removed in (("one", endpoints[:1]), ("all", endpoints)):
            roots = set(removed)
            remaining = {k: sorted(path for path in group if roots.isdisjoint(path))
                         for k, group in paths.items()}
            live = all(remaining.values())
            sources = sorted({ref for group in remaining.values() for ref in group[0]}) if live else []
            yield dict(shape=role, test=test, removed=sorted(roots), live=live, sources=sources,
                       alternatives=[len(remaining[k]) for k in sorted(remaining)] if live else [],
                       lost=sorted(k for k, group in remaining.items() if not group))


def counters(rows, known):
    agreed = missed = open_count = swapped_open = swapped_first = swapped_second = 0
    for a, b, c, n in rows:
        if a == b:
            agreed += n
            if shape((a, b, c)) not in known:
                open_count += n
            elif a != c:
                missed += n
        if shape((b, a, c)) not in known:
            swapped_open += n
        elif a != b:
            if b == c:
                swapped_first += n
            if a == c:
                swapped_second += n
    return dict(agreed=agreed, missed=missed, unknown=open_count,
                swap=[swapped_first, swapped_second, swapped_open])


def extract(public, traces=None):
    producer = supervision(public)["implementation_commit"]
    strict, projected, available = public_reader_contracts(public, producer)
    reads = GeneratedReadAudit(strict_regions=strict, strict_projection=projected, strict_availability=available)
    ledger = FiniteAudit()
    stages = Counter()
    requests, results = [], []
    challenge = history = programs = None

    def collect(event, decision, check, prior, data):
        nonlocal challenge, history, programs
        if traces is not None:
            from scripts.v22_receipts import observation
            history = digest([history, data["game_id"], action(event["action"]), observation(data)])
        if not event["action"]["id"]:
            reads.reset()
            stages["reset"] += 1
            return
        boundary = classify(prior, event, data)
        if not decision.get("adjacent_effect") and boundary == "continuous":
            boundary = "isolated_probe"
        reads.verify(event, decision, check, prior, data, boundary)
        proof = ledger.proof()
        paid = ledger.verify(event, decision, check, prior, data, boundary, reads.predictions)
        state = paid["status"] if paid else "unavailable"
        stages[state] += 1
        if state not in ("settled", "partial", "learning"):
            return
        frequencies = Counter(zip(*reads.predictions, surface(data), strict=True))
        rows = [[int(a), int(b), int(c), n] for (a, b, c), n in sorted(frequencies.items())]
        key = dict(at=event["sequence"], event=event["event_id"], before=event["before_ref"],
                   command=list(action(event["action"])), decision=event["dispatch"]["decision_sha256"])
        requests.append(dict(**key, rows=rows))
        if traces is not None:
            plan = decision["capability"]
            programs = digest([programs, event["sequence"], plan["edits"], proof["definition"], plan["selected"]])
            traces.append(dict(history=history, programs=programs))
        report = None
        if proof["definition"]:
            known = proof["program"]["observed"]
            report = counters(rows, known)
            require(sum(n for a, b, c, n in rows if a != b) == len(surface(data)) - report["agreed"],
                    "changed exposure")
            opportunity = report["agreed"] and state == "settled"
            if opportunity and (challenge is None or len(known) >= challenge[0]):
                challenge = (len(known), len(requests))
        results.append(dict(at=key["at"], before=digest(proof), after=digest(ledger.proof()),
                            definition=paid["revision"]["definition"], release=paid["revision"]["status"],
                            paid=report))

    with review_revision_headers(public):
        signed = audit(public, on_receipt=collect, revision_headers=True)
    require(signed["version"] >= 56 and sum(stages.values()) == signed["through"], "partial receipt stream")
    binding = dict(producer=producer, game=signed["game"], commitment=signed["commitment_sha256"],
                   count=signed["through"], phases=dict(stages), inputs=digest(requests))
    slot = challenge[1] if challenge else None
    request = dict(schema=1, binding=binding, rows=requests, target=slot)
    return request, dict(binding=binding, results=results, challenge=deletion_expectation(requests, slot))


def deletion_expectation(requests, slot):
    if slot is None:
        return None
    target = requests[slot-1]
    paths = defaultdict(set)
    for row in requests[:slot-1]:
        require(row["at"] < target["at"] and row["event"] != target["event"], "non-causal prefix")
        for a, b, c, n in row["rows"]:
            paths[shape((a, b, c))].add((row["before"], row["event"]))
    return dict(at=target["at"], cases=list(support_cases(paths, target["before"])),
                restored=True, detached=True, current_withdrawn=True)


def verify(request, expected, actual):
    require(actual.keys() == expected.keys() and digest(actual["binding"]) == digest(expected["binding"]),
            "changed capture binding")
    require(digest(request["rows"]) == expected["binding"]["inputs"], "changed replay stream")
    require(len(actual["results"]) == len(expected["results"]), "incomplete calls")
    for want, got in zip(expected["results"], actual["results"], strict=True):
        require(digest(want) == digest(got), f"wrong call or prefix at {want['at']}")
    require(digest(actual["challenge"]) == digest(expected["challenge"]), "changed withdrawal or reconstruction")
    coverage = measures(challenge=expected["challenge"])
    for row in expected["results"]:
        coverage.update(measures(row["paid"]))
    return dict(**expected["binding"], compared=dict(coverage), target=request["target"],
                result=digest(actual))


def measures(report=None, challenge=None):
    result = Counter()
    if report is not None:
        result.update(calls=1, agreed=report["agreed"], missed=report["missed"], unknown=report["unknown"],
                      swapped_open=report["swap"][2], swapped_changed=sum(report["swap"][:2]))
    for case in (challenge or {}).get("cases", ()):
        result[case["test"] + ("_live" if case["live"] else "_withdrawn")] += 1
    return result


def checked(public, base, traces=None):
    request, expected = extract(public, traces)
    require(digest(request) == digest(json.loads((base/"inputs.json").read_bytes())), "substituted arguments")
    result = verify(request, expected, json.loads((base/"native.json").read_bytes()))
    if traces is not None:
        for i, (key, row) in enumerate(zip(traces, expected["results"], strict=True), 1):
            cut = expected["challenge"] if i == request["target"] else None
            key["counts"] = dict(measures(row["paid"], cut))
    return result


def cohort(records):
    """Keep histories, predictions and declarations separate. Never add a repeat as new evidence."""
    total, distinct, physical = Counter(), {}, set()
    inputs = []
    for summary, traces in records:
        counts = Counter()
        for row in traces:
            key = (row["history"], row["programs"])
            physical.add(row["history"])
            counts.update(row["counts"])
            # Sharing a prefix need not imply that it was selected for the
            # deletion experiment in both runs. Deduplicate that trial separately.
            for field, value in row["counts"].items():
                entry = (*key, field)
                require(distinct.setdefault(entry, value) == value, "inconsistent repeated outcome")
        require(dict(counts) == summary["compared"], "unbound cohort counts")
        total.update(counts)
        inputs.append(dict(**summary, prefixes=digest(traces)))
    require(inputs, "missing cohort")
    unique = Counter()
    for (_, _, field), value in distinct.items():
        unique[field] += value
    return dict(games=len(set(row["game"] for row in inputs)), streams=len(inputs),
                histories=len(physical), raw=dict(total), distinct=dict(unique), records=inputs)


def reviewed(paths):
    for public, base in paths:
        traces = []
        summary = checked(Path(public), Path(base), traces)
        require(digest(summary) == digest(json.loads((Path(base)/"summary.json").read_bytes())), "changed review")
        yield summary, traces


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("prepare", "review", "cohort"))
    parser.add_argument("public", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--with-stream", action="append", nargs=2, metavar=("PUBLIC", "DIRECTORY"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    public, base = args.public, args.directory
    if args.task == "cohort":
        if args.output is None or args.output.exists():
            parser.error("cohort needs a new --output")
        result = cohort(reviewed([(public, base), *(args.with_stream or [])]))
        save(args.output, result)
        print(json.dumps({k: v for k, v in result.items() if k != "records"}, sort_keys=True))
        return
    if args.output or args.with_stream:
        parser.error("only cohort accepts --with-stream or --output")
    if args.task == "prepare":
        request, _ = extract(public)
        base.mkdir(parents=True, exist_ok=False)
        save(base/"inputs.json", request)
        print(json.dumps(request["binding"], sort_keys=True))
    else:
        result = checked(public, base)
        save(base/"summary.json", result)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
