"""Send both entire adjacent receipts from each verified public archive to v22_binding_replay.jl."""
from collections import Counter
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v22_role_prefix import EXPERIMENT, records, frame_text, require


def emit(row):
    frames = row["frame"]
    print(json.dumps(dict({k: v for k, v in row.items() if k != "frame"}, frames=len(frames)), separators=(",", ":")))
    for frame in frames:
        print(frame_text(frame))


def replay():
    src = EXPERIMENT / "final"
    games = json.loads((src/"summary.json").read_bytes())["captures"]
    eligible = steps = 0
    for game, checksum in sorted(games.items()):
        events = records(src/"public"/(game+".jsonl.gz"), checksum)
        before = last = None
        for issue in events:
            receipt, settlement = next(events), next(events)
            require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement", "unpaired action")
            result = receipt["value"]
            if issue["kind"] != "reset":
                require(issue["kind"] == "dispatch" and before is not None, "missing prior public observation")
                steps += 1
                expected = result["action_input"]
                received = [expected["id"], expected["data"].get("x", -1), expected["data"].get("y", -1)]
                require(received == issue["value"]["action"], "action changed between issue and receipt")
                if settlement["value"]["aligned"]:
                    eligible += 1
                    print(game, steps, last, checksum)
                    emit(before)
                    emit(result)
            before = result
            last = steps
    require(steps == 1250 and eligible == 1235 and len(games) == 25, "incomplete source")


def compare_sequences(reference, replayed, session_digits=None):
    """Check the full source stream and isolate widths caused by extra validation requests."""
    totals, games = Counter(), set()
    original = current = previous = 0

    def widths(row, step, digits):
        require(len(row) == 4 and all(type(v) is int and v >= 0 for v in row) and row[0] == 1, "invalid exchange")
        envelope = digits + len(str(step))
        return row[1]-envelope, row[2]-envelope

    for base, actual in zip(reference, replayed, strict=True):
        base, actual = dict(base), dict(actual)
        number = actual["number"]
        require(type(number) is int and number > previous, "repeated or reordered source")
        previous = number
        games.add(actual["game"])
        totals["events"] += 1
        if actual["status"] == "empty":
            require(base == actual, "changed empty source")
            continue
        mark = actual.pop("handoff")
        before, after = base.pop("traffic"), actual.pop("traffic")
        left, right = base.pop("pushout"), actual.pop("pushout")
        require(json.dumps(base, sort_keys=True) == json.dumps(actual, sort_keys=True)
                and base["status"] == "bound", f"source changed at {number}")
        digits = mark["session_digits"]
        old = session_digits if session_digits is not None else digits
        require(all(type(d) is int and 1 <= d <= 19 for d in (old, digits)), "bad session width")
        require(widths(before, original+1, old) == widths(after, current+1, digits),
                f"join payload width changed at {number}")
        require(left[0] in (0, 1) and 0 <= right[0] <= left[0], "unexpected pushout")
        for exchange in (left, right):
            require(exchange[0] or not any(exchange), "unbilled pushout")
        if right[0]:
            require(widths(left, original+2, old) == widths(right, current+2, digits),
                    f"pushout payload width changed at {number}")
        original += 1+left[0]
        current += 1+right[0]
        require(current == mark["after_join"], f"missing request at {number}")
        work = mark["counters"]
        require(set(work) == {"role_port_fetches", "role_port_reuses", "role_program_verified",
                              "role_wire_occurrences", "role_wire_reordered"}
                and all(type(n) is int and n >= 0 for n in work.values())
                and work["role_wire_reordered"] <= work["role_wire_occurrences"]
                and type(mark["withdrawn"]) is bool, "invalid program counters")
        withdrawn = int(mark["withdrawn"])
        require(mark["outputs"] == base["interfaces"] and withdrawn == int(base["interfaces"] > 1)
                and work["role_port_fetches"]+work["role_port_reuses"] == 2*base["interfaces"]
                and work["role_program_verified"] == 1, "inconsistent occurrence count")
        # One optional schedule miss, then one new join for a shortened
        # prefix and at most one pushout plus one schedule for its result.
        misses = mark["traffic"][0]
        extra = mark["after_replay"]-current-misses
        require(misses in (0, 1) and withdrawn <= extra <= 3*withdrawn, "unexplained replay traffic")
        current = mark["after_replay"]
        totals.update(bound=1, outputs=mark["outputs"], withdrawn=withdrawn,
                      warmed_pushouts=left[0]-right[0], envelope_changes=int(before[1:3] != after[1:3]))
        totals.update(work)
    return dict(totals, games=len(games), baseline_requests=original, replay_requests=current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BASELINE", "PROBED"))
    parser.add_argument("--baseline-session-digits", type=int)
    args = parser.parse_args()
    if args.compare:
        with args.compare[0].open() as source, args.compare[1].open() as replayed:
            result = compare_sequences(map(json.loads, source), map(json.loads, replayed), args.baseline_session_digits)
            require(result["games"] == 25 and result["events"] == 1235, "incomplete comparison")
            print(json.dumps(result, sort_keys=True))
    else:
        replay()
