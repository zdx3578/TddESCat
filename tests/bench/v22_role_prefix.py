"""Fixed-prefix opportunity audit. Never substitute a proposal for a real receipt."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import argparse
import gzip
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v22_response_audit import EXPERIMENT, records, require

COUNTERS = ("definitions", "origins", "anchors", "members", "examples", "fits", "preimages",
            "ambiguous", "no_contrast", "incompatible", "projection_queries", "projection_executed",
            "projection_coordinates", "projection_needed", "predicted", "avoided", "confirmed",
            "transport_digits", "translation_calls", "translation_sent", "translation_received")


def frame_text(image):
    return bytes(x for row in image for x in row).hex()


@contextmanager
def reader(julia, settings, mode):
    argv = [str(julia), "--startup-file=no", "-O0", str(Path(__file__).with_suffix(".jl")), str(settings), mode]
    with subprocess.Popen(argv, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            yield proc
            print("end", file=proc.stdin, flush=True)
            proc.stdin.close()
            require(proc.stdout.read() == "" and proc.wait(timeout=60) == 0, "unsuccessful prefix pass")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=30)


def freeze(process, before, fresh, number):
    image = before["frame"][-1]
    menu = before["available_actions"]
    print(int(fresh), *menu, file=process.stdin)
    print(frame_text(image), file=process.stdin, flush=True)
    seq, n, elapsed, calls, sent, received, *counts = map(int, process.stdout.readline().split())
    require(seq == number, "future or duplicate decision")
    require(len(counts) == len(COUNTERS) and min(n, elapsed, calls, sent, received, *counts) >= 0,
            "invalid work counters")
    frozen = []
    for _ in range(n):
        a, x, y, b, u, v, repeated, translated, refined, pos, neg, width, *raw = map(int, process.stdout.readline().split())
        require(a in menu and b in menu and (a, x, y) != (b, u, v) and pos > 0 and neg > 0
                and 1 <= a <= 6 and 1 <= b <= 6 and {repeated, translated, refined} <= {0, 1}, "invalid paired proposal")
        for kind, col, row in [(a, x, y), (b, u, v)]:
            require(0 <= col < 64 and 0 <= row < 64 if kind == 6 else col == row == -1, "off-grid action")
        targets = [raw[i:i+4] for i in range(0, len(raw), 4)]
        require(len(raw) == 4*width and width == len({tuple(e[:2]) for e in targets}) >= 2
                and all(0 <= j < len(image) and 0 <= i < len(image[j]) and 0 <= p <= 255 and 0 <= q <= 255
                        and image[j][i] == p for i, j, p, q in targets)
                and any(p != q for _, _, p, q in targets), "unbound target")
        frozen.append(dict(command=[a, x, y], opponent=[b, u, v], repeated=repeated,
                           translated=translated, refined=refined, pos=pos, neg=neg, targets=targets))
    return dict(offers=frozen, elapsed_ns=elapsed, calls=calls, sent=sent, received=received,
                work=dict(zip(COUNTERS, counts, strict=True)))


def score(offers, action, frames):
    hits = []
    counts = dict(mixed_offered=0, mixed_matched=0, mixed_hits=0, mixed_change_misses=0, mixed_hold_misses=0)
    for item in offers:
        targets = item["targets"]
        mixed = any(p == q for _, _, p, q in targets)
        counts["mixed_offered"] += mixed
        if not frames or item["command"] != action:
            continue
        misses = {p == q for i, j, p, q in targets if frames[-1][j][i] != q}
        hits.append(not misses)
        if mixed:
            counts["mixed_matched"] += 1
            counts["mixed_hits"] += int(not misses)
            counts["mixed_change_misses"] += int(False in misses)
            counts["mixed_hold_misses"] += int(True in misses)
    return hits, counts


def review(julia, settings, dest, mode):
    source = EXPERIMENT/"final"
    manifest = json.loads((source/"summary.json").read_bytes())
    results = {}
    number = 0
    with reader(julia, settings, mode) as process, gzip.open(dest, "xt") as output:
        for game, checksum in sorted(manifest["captures"].items()):
            events = records(source/"public"/(game+".jsonl.gz"), checksum)
            fresh = True
            counts = Counter()
            for issue in events:
                if issue["kind"] == "reset":
                    before = next(events)["value"]
                    next(events)
                    fresh = True
                    continue
                # Neither the action nor the outcome is given to the
                # learner before its proposal and alternatives are frozen.
                number += 1
                plan = freeze(process, before, fresh, number)
                action = issue["value"]["action"]
                result = next(events)["value"]
                continuous = next(events)["value"]["aligned"]
                frames = result["frame"] if continuous else []
                print(*action, len(frames), file=process.stdin)
                for image in frames:
                    print(frame_text(image), file=process.stdin)
                process.stdin.flush()
                offers = plan["offers"]
                require(bool(frames) == bool(continuous), "missing endpoint")
                hits, mixed = score(offers, action, frames)
                counts.update(mixed)
                counts.update(steps=1, eligible=int(continuous), opportunities=int(bool(offers)),
                              offered=len(offers), opposed=int(any(o["command"] != action for o in offers)),
                              matched_steps=int(bool(hits)), matched=len(hits), matched_hits=sum(hits),
                              translated=sum(o["translated"] for o in offers),
                              refined=sum(o["refined"] for o in offers), **plan["work"])
                for key in ("calls", "elapsed_ns", "sent", "received"):
                    counts[key] += plan[key]
                print(json.dumps(dict(game=game, step=counts["steps"], action=action, comparable=continuous,
                                      matched_hits=hits, **plan), separators=(",", ":")), file=output)
                before = result
                fresh = False
            results[game] = counts
            print(game, counts["opportunities"], counts["matched_hits"], counts["matched"],
                  counts["elapsed_ns"]//1000000, file=sys.stderr, flush=True)
    total = sum(results.values(), Counter())
    require(total["steps"] == 1250 and total["eligible"] == 1235, "incomplete prefix range")
    return dict(games=results, totals=total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("julia", "settings", "ledger"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--mode", choices=("dense", "restricted", "fresh"), default="restricted")
    args = parser.parse_args()
    print(json.dumps(review(args.julia, args.settings, args.ledger, args.mode), indent=2))
