"""独立撤证对照。保留原始付款和全部反例，只从已结算的首个确认来源另学一遍。"""
from collections import Counter, defaultdict
from contextlib import ExitStack
import argparse
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_inverse_reads as inv
from tests.bench.v22_inverse_check import compare
from tests.bench.v22_inverse_public import record


def eligible(packet):
    return {a["site"]: a for a in packet["answers"] if a["reason"] == "restore" and a["rechecked"] is True}


def restrict(full, first):
    """Both independent fits must retain the same positive, nonempty offset set."""
    if full is None:
        require(first is None, "unexpected inferred order")
        return {}
    candidates = eligible(full)
    require(bool(candidates) == (first is not None), "missing or additional root trial")
    if not candidates:
        return {}
    require(first["frame"] == full["frame"] and first["command"] == full["command"] and
            first["targets"] == [[n, a["target"]] for n, a in candidates.items()], "different root targets")
    complete = {(r["prior"], r["target"]): r for r in full["proofs"]}
    reduced = {(r["prior"], r["target"]): r for r in first["proofs"]}
    selected = eligible(first)
    result = {}
    for site, a in candidates.items():
        key = a["prior"], a["target"]
        both, fewer = complete[key], reduced[key]
        if selected.get(site) != a:
            result[site] = "no_independent_support"
            continue
        require(both["count"] > 0 and fewer["count"] > 0 and both["shape"] == fewer["shape"] and
                int(both["offsets"], 16) & ~int(fewer["offsets"], 16) == 0, "removing evidence shrank domain")
        result[site] = "retained" if fewer["offsets"] == both["offsets"] else "additional_offsets"
    return result


def before(full, first, cmd, frame, targets):
    packet = full.freeze(cmd, frame, targets) if targets else None
    trial = [[n, a["target"]] for n, a in eligible(packet).items()] if packet else []
    subset = first.freeze(cmd, frame, trial) if trial else None
    if subset:
        first.verify(subset, cmd, frame, trial)
    return packet, subset, trial, restrict(packet, subset)


def payment(row, decisions):
    facts = row["facts"]
    measured = Counter(events=1, compared=len(facts), proposed=len(decisions))
    measured.update(decisions.values())
    seen = set()
    for f in facts:
        n = f["site"]
        prior, old, _, strict = f["values"]
        require(n not in seen and (old != strict) == (n in decisions) and
                (n not in decisions or strict == prior), "unbound original change")
        seen.add(n)
        revised = strict if decisions.get(n) == "retained" else old
        measured["old_correct"] += int(old == f["actual"])
        measured["strict_correct"] += int(strict == f["actual"])
        measured["restricted_correct"] += int(revised == f["actual"])
        if old != revised:
            measured["changed"] += 1
            measured["gain" if revised == f["actual"] else "loss" if old == f["actual"] else "both_wrong"] += 1
    measured["unknown"] += len(set(decisions)-seen)
    return measured


def evaluate(native, rows, output, checked=None):
    totals = Counter()
    games, cohorts, commands = (defaultdict(Counter) for _ in range(3))
    history = None
    events = set()
    for src in native:
        if src["op"] == "start":
            frame = inv.Picture(src["frame"])
            history, first = inv.Reads(), inv.Reads()
            continue
        require(src["op"] == "issue" and history is not None, "missing start or issue")
        cmd = src["command"]
        packet, alternative, trial, outcomes = before(history, first, cmd, frame, src["targets"])
        step = totals["events"]+1
        if checked is not None:
            records = [[r.event, r.before.seal, r.after.seal] for r in first.rows.get(tuple(cmd), ())]
            line = next(checked)
            require(line["teachers"] == [r[0] for r in records], "changed teaching sources")
            compare(step, dict(packet=alternative, command=cmd), line["answer"], frame, records, trial)
        # No current receipt, confirmation group or outcome has been read above.
        close, row = next(native), next(rows)
        event, group = close["event"], row["group"]
        require(close["op"] == "close" and event == row["event"] and event not in events and
                row["command"] == cmd and row["frame"] == frame.seal and close["continuous"] is
                (row["boundary"] == "continuous") and
                digest(packet) == digest(row["packet"]), "changed order, baseline or payment")
        events.add(event)
        current = group == event
        counts = payment(row, outcomes)
        for bucket in totals, games[row["game"]], commands[cmd[0]]:
            bucket.update(counts)
        for label, selected in (("first_root", current), ("original_distinct", row["separate"]),
                                ("new_input", row["first"]), ("new_and_first", current and row["first"])):
            if selected:
                cohorts[label].update(counts)
        record(output, step=step, event=event, payment=row["payment"], game=row["game"], group=group,
               full=packet and packet["seal"], trial=alternative, decisions=sorted(outcomes.items()), counts=counts)
        after = inv.Picture(close["frame"])
        if close["continuous"]:
            history.observe(cmd, event, frame, after)
            if current:
                first.observe(cmd, event, frame, after)
        else:
            history, first = inv.Reads(), inv.Reads()
        frame = after
    require(next(rows, None) is None and (checked is None or next(checked, None) is None), "unused evidence")
    largest = max(games, key=lambda g: games[g]["gain"]-games[g]["loss"])
    remaining = totals.copy()
    remaining.subtract(games[largest])
    return dict(totals=totals, games=dict(games), commands=dict(commands), cohorts=dict(cohorts),
                largest=largest, without_largest=remaining)


def review(parent, seal, output, answers):
    summary = parent/"summary.json"
    require(file_digest(summary) == seal and not output.resolve().is_relative_to(ROOT), "wrong summary or output")
    baseline = json.loads(summary.read_bytes())
    require(baseline["native_check"] is True and baseline["authority"] is False and
            set(baseline["outputs"]) == {"native.jsonl.gz", "rows.jsonl.gz", "frozen.json"}, "unchecked input")
    pinned = {parent/k: v for k, v in baseline["outputs"].items()}
    pinned[summary] = seal
    pinned[answers] = file_digest(answers)
    require(all(file_digest(f) == v for f, v in pinned.items()), "changed parent input")
    output.mkdir(parents=True, exist_ok=False)
    trace = output/"trials.jsonl.gz"
    with ExitStack() as stack:
        def read(p):
            return iter(map(json.loads, stack.enter_context(gzip.open(parent/p))))
        proofs = iter(map(json.loads, stack.enter_context(answers.open("rb"))))
        result = evaluate(read("native.jsonl.gz"), read("rows.jsonl.gz"),
                          stack.enter_context(gzip.open(trace, "xt")), proofs)
    require(all(file_digest(f) == v for f, v in pinned.items()), "changed review input")
    for source, observed in (("events", "events"), ("compared", "compared"), ("offered_correct", "old_correct"),
                             ("rechecked_correct", "strict_correct")):
        require(result["totals"][observed] == baseline["totals"][source], "different payable population")
    result.update(parent=seal, partial=baseline["partial"], exploratory=True, formal_acceptance=False,
                  authority=False, native_answers=pinned[answers], trace=file_digest(trace),
                  code={p.name: file_digest(p) for p in [Path(__file__), Path(__file__).with_suffix(".jl")]})
    save(output/"summary.json", result)
    print(result["totals"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("seal")
    parser.add_argument("output", type=Path)
    parser.add_argument("answers", type=Path)
    args = parser.parse_args()
    review(args.parent, args.seal, args.output, args.answers)
