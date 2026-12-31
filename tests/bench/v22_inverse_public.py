"""Independent forward-only comparison of registered terminal alternatives.

A score depends only on a position already issued by a generated method.
Changing a signed command, consuming a shadow answer, or certifying control
are outside this replay. Only verified payments can enter the denominator.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import require
from tests.bench import v22_inverse_reads as inv, v22_inverse_calls as calls
from tests.bench.v22_inverse_check import compare


def prior_inputs(long_root):
    from tests.bench.v22_gain_tasks import population
    from tests.bench.v22_task_cut import archive
    from tests.bench import v22_terminal_archive as extended
    captures = (population()["captures"], extended.population(long_root))
    require(len(captures[0]) == 25 and captures[0].keys() == captures[1].keys(), "wrong earlier populations")
    seen = set()
    counts = []
    for index, games in enumerate(captures):
        horizon = extended.HORIZON if index else 50
        for g, source in sorted(games.items()):
            stream = extended.inputs(long_root, g, source) if index else archive(g, source)
            n = 0
            before = None
            for row in stream:
                cmd = row["action"]
                if cmd[0]:
                    require(before is not None, "missing earlier start")
                    seen.add((before, *cmd))
                    n += 1
                before = inv.Picture(row["response"]["frame"][-1]).seal
            require(n == horizon, "truncated earlier capture")
        counts.append(len(seen))
    return dict(identities=sorted(seen), distinct=counts, captures=captures)


def earlier(long_root, output):
    require(not output.exists() and not output.resolve().is_relative_to(ROOT), "use a fresh external file")
    block = prior_inputs(long_root)
    save(output, block)
    print(block["distinct"], file_digest(output))


def check_prior_inputs(blocked, reference):
    # A different set of the same size changes the first-appearance denominator.
    require(json.dumps(blocked, sort_keys=True) == json.dumps(reference, sort_keys=True),
            "changed historical inputs, order or captures")


def require_registration(path, expected, inputs):
    require(file_digest(path) == expected, "changed registration before score")
    frozen = json.loads(path.read_bytes())
    d = path.parent
    require(set(frozen["source"]) == {"before.json", "v22_inverse_reads.py", "v22_inverse_calls.py",
                                      "v22_inverse_reads.jl"} and
            all(file_digest(d/k) == v for k, v in frozen["source"].items()) and
            frozen["observed"] == json.loads((d/"before.json").read_bytes()) and
            frozen["observed"]["public50_exists"] is False and frozen["control"] is False
            and frozen["formal_acceptance"] is False and frozen["arms"] == list(calls.ARMS),
            "incomplete or altered registration")
    for file in (Path(calls.__file__), Path(inv.__file__), Path(inv.__file__).with_suffix(".jl")):
        require(file_digest(file) == frozen["source"][file.name], "changed solver or payable cohort")
    claim = frozen["observed"]
    require(inputs["build"] == claim["build"] and inputs["budget"] == frozen["horizon"] and
            inputs["games"] == sorted(claim["new_source_order"]) and inputs["parent"] == claim["registration"] and
            inputs["root"] == str(Path(claim["root"])/("public"+str(frozen["horizon"]))) and
            claim["time_ns"] < inputs["started_ns"], "wrong registered population or timing")
    return frozen


def score(output, capture, excluded, *, registration=None, seal=None, answers=None, archive=None):
    require((registration is None) == (seal is None) and not output.resolve().is_relative_to(ROOT),
            "require a registration and original seal for registered comparisons")
    require(registration is None or archive is not None, "registered comparison requires earlier public captures")
    pinned = {str(f): file_digest(f) for f in (capture, excluded, registration, answers) if f}
    blocked = json.loads(excluded.read_bytes())
    if archive is not None:
        check_prior_inputs(blocked, prior_inputs(archive))
    seen = set(map(tuple, blocked["identities"]))
    require(len(seen) == len(blocked["identities"]) == blocked["distinct"][-1], "invalid exclusion set")
    with ExitStack() as stack:
        lines = iter(map(json.loads, stack.enter_context(gzip.open(capture))))
        header = next(lines)
        games = header["games"]
        require(header["op"] == "header" and len(games) == len(set(games)) == 25 and games == sorted(games),
                "incorrect capture order")
        if registration is not None:
            require_registration(registration, seal, header)
        output.mkdir(parents=True, exist_ok=False)
        save(output/"frozen.json", dict(inputs=pinned, launch=header, registration=seal, code=file_digest(Path(__file__)),
                                        operational=False, formal_acceptance=False))
        source = stack.enter_context(gzip.open(output/"native.jsonl.gz", "xt"))
        audit = stack.enter_context(gzip.open(output/"rows.jsonl.gz", "xt"))
        checked = iter(map(json.loads, stack.enter_context(answers.open("rb")))) if answers else None
        result = evaluate(lines, header, seen, source, audit, checked)
    require(all(file_digest(Path(f)) == v for f, v in pinned.items()), "changed scoring inputs")
    files = ("native.jsonl.gz", "rows.jsonl.gz", "frozen.json")
    result.update(registration=seal, official=False, authority=False, formal_acceptance=False,
                  partial=header["partial"], native_check=bool(answers),
                  outputs={k: file_digest(output/k) for k in files})
    save(output/"summary.json", result)
    print(result["events"], result["totals"])


def record(dest, **row):
    print(json.dumps(row, separators=(",", ":"), sort_keys=True), file=dest)


def paired(totals, facts, issued):
    require(issued >= len(facts), "more paid sites than issued")
    calls.measure(totals, facts)
    totals.update(issued=issued, unresolved=issued-len(facts), with_calls=int(issued > 0),
                  with_comparison=int(bool(facts)))


def evaluate(lines, header, seen, source, audit, checked):
    games = {g: Counter() for g in header["games"]}
    current, previous, frame = None, None, None
    totals, cohort, starts, events = Counter(), defaultdict(Counter), [], set()
    step = 0
    commands = {i: Counter() for i in range(1, 8)}
    lines = iter(lines)
    for row in lines:
        op = row["op"]
        if op == "footer":
            coverage = row["coverage"]
            require(set(coverage) == set(games) and starts == [g for g in games if coverage[g] is not None]
                    and row["control"] is False and row["formal_acceptance"] is False and
                    all(games[g]["events"] == result["paid"] <= header["budget"]
                        for g, result in coverage.items() if result is not None) and
                    (header["partial"] or all(c and not c["pending"] and c["paid"] for c in coverage.values())),
                    "changed selections or coverage")
            require(next(lines, None) is None and (checked is None or next(checked, None) is None),
                    "unconsumed source or native rows")
            break
        if op == "game":
            current = row["game"]
            require(current in games and current not in starts and (not starts or current > starts[-1]),
                    "invalid game transition")
            starts.append(current)
            previous = frame = None
            continue
        require(current is not None, "missing game boundary")
        if op == "start":
            require(row["event"] not in events and (row["sequence"] in (1, 2) if previous is None
                    else row["sequence"] == previous[0]+1), "unexpected reset")
            events.add(row["event"])
            previous = row["sequence"], row["event"]
            frame = row["frame"]
            history, groups = inv.Reads(), {}
            record(source, op="start", frame=frame)
            continue
        require(op == "issue" and frame is not None and (row["sequence"]-1, row["before"]) == previous,
                "misbound order")
        cmd = row["command"]
        require(inv.legal(cmd) or (cmd == [7, -1, -1] and not row["calls"]), "incomplete command")
        targets, origins = calls.before_calls(row, row["readers"], frame, cmd, row["previous"])
        picture = inv.Picture(frame)
        key = (picture.seal, *cmd)
        fresh = key not in seen
        seen.add(key)
        step += 1
        packet = history.freeze(cmd, picture, targets) if targets else None
        if packet:
            history.verify(packet, cmd, picture, targets)
        record(source, op="issue", command=cmd, targets=targets)
        if checked is not None:
            proof = dict(command=cmd, packet=packet)
            records = [[r.event, r.before.seal, r.after.seal] for r in history.rows.get(tuple(cmd), ())]
            compare(step, proof, next(checked), picture, records, targets)
        # Do not access any field of the current reply before the commitment.
        receipt = next(lines)
        event = receipt["event"]
        after = receipt["frame"]
        continuous = receipt["continuous"]
        require(receipt["op"] == "close" and event not in events and receipt["seal"] == row["seal"] and
                continuous is (receipt["boundary"] == "continuous") and
                (not continuous or cmd[0] != 7) and
                (receipt["click"]["point"] == cmd[1:] if cmd[0] == 6 else receipt["click"] is None),
                "changed receipt, click or sequence")
        events.add(event)
        facts = calls.settle(receipt, origins, packet or dict(answers=[]), frame, after, continuous)
        measured = Counter()
        paired(measured, facts, len(targets))
        baseline = receipt["counts"]
        require(measured["compared"] == baseline["role_terminal"] and
                all(measured[k] == baseline[k] for k in ("improved", "regressed")), "changed original payment")
        group = receipt["group"]
        identity = "missing" if group is None else "first_root" if group == event else "repeat"
        for bucket in (totals, games[current], commands[cmd[0]], cohort[identity]):
            bucket.update(measured)
        if fresh:
            cohort["new_input"].update(measured)
        previous_groups = [groups[t[0]] for t in packet["records"]] if packet else []
        separate = identity == "first_root" and None not in previous_groups and group not in previous_groups and \
            len(previous_groups) == len(set(previous_groups))
        if separate:
            cohort["distinct_roots"].update(measured)
        record(audit, game=current, index=games[current]["events"], event=event, sequence=row["sequence"],
               dispatch=row["dispatch"], payment=receipt["payment"], frame=picture.seal, command=cmd, group=group,
               separate=separate, first=fresh, boundary=receipt["boundary"], packet=packet, facts=facts, totals=measured)
        record(source, op="close", frame=after, event=event, continuous=continuous)
        if continuous:
            history.observe(cmd, event, picture, inv.Picture(after))
            groups[event] = group
        else:
            history, groups = inv.Reads(), {}
        frame, previous = after, (row["sequence"], event)
    else:
        raise ValueError("unsealed capture")
    best = max(games, key=lambda g: games[g]["rechecked_gain"]-games[g]["rechecked_loss"])
    reduced = totals.copy()
    reduced.subtract(games[best])
    return dict(events=step, totals=totals, games=games, commands=commands, cohorts=dict(cohort), coverage=coverage,
                largest=best, without_largest=reduced)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("earlier")
    build.add_argument("long_root", type=Path)
    build.add_argument("output", type=Path)
    run = commands.add_parser("score")
    for name in ("output", "capture", "excluded"):
        run.add_argument(name, type=Path)
    run.add_argument("--registration", type=Path)
    run.add_argument("--seal")
    run.add_argument("--archive", type=Path)
    run.add_argument("--answers", type=Path)
    args = parser.parse_args()
    if args.command == "earlier":
        earlier(args.long_root, args.output)
    else:
        score(args.output, args.capture, args.excluded, registration=args.registration, seal=args.seal,
              answers=args.answers, archive=args.archive)
