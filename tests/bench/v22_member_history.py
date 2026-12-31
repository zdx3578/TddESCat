"""Reconstruct every endpoint and class from raw public frames, before comparing audits."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import numpy as np

from scripts import v22_motion_revisions as motion
from scripts.v22_operational import digest, require
from tests.bench.v22_motion_audit import check_equal

EXPECTED = {
    300: (6954, 19381, "1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"),
    50: (1235, 4576, "00683c094a403185d7379a40b0cc9f95cb03e1fd17d05d668e729ee8c7df653f"),
}


def check(root, issued, limit, reference=None):
    files = sorted(Path(root).glob("*.jsonl.gz"))
    require(len(files) == 25, "incomplete history")
    counts = Counter()
    by_game = Counter()
    raw = sha256()
    if reference:
        systems = [json.loads(line)[0] for line in (reference / "solved.jsonl").read_text().splitlines()]
        archive = iter(json.loads((reference / "events.json").read_bytes()))
    with gzip.open(issued, "rt") as evidence:
        cases = map(json.loads, evidence)
        for index, path in enumerate(files, 1):
            game = path.name[:4]
            previous, serial, segment = None, 0, 0
            unique = set()
            with gzip.open(path, "rt") as source:
                stream = map(json.loads, source)
                for dispatch in stream:
                    if dispatch["kind"] == "window":
                        continue
                    receipt, paid = next(stream), next(stream)
                    reset = dispatch["kind"] == "reset"
                    serial += int(not reset)
                    require(serial == dispatch["number"] == receipt["number"] == paid["number"] and
                            (receipt["kind"], paid["kind"]) == ("receipt", "settlement"), "crossed action")
                    prior, previous = previous, receipt["value"]
                    if not reset:
                        command = dispatch["value"]["action"]
                        counts["dispatch"] += 1
                        continuous = command[0] != 7 and not previous["full_reset"] and (
                            prior["state"] == previous["state"] == "NOT_FINISHED" and
                            prior["levels_completed"] == previous["levels_completed"])
                        if limit == 300:
                            require(continuous is paid["value"]["continuous"], "changed continuity")
                    if reset or not continuous:
                        segment += 1
                        unique.clear()
                        continue
                    frames = np.asarray([prior["frame"][-1], *previous["frame"]], dtype=np.uint8)
                    raw.update(struct.pack("<7i", index, serial, *command, prior["levels_completed"], len(frames)))
                    raw.update(frames.tobytes())
                    counts["continuous"] += 1
                    counts["windows"] += len(frames) - 1
                    before, after = frames[0], frames[-1]
                    records, origins = [], []
                    seeds = list(motion.discover(before, after, motion.sites(before), motion.sites(after),
                                                 event=f"{game}/{serial}", evidence=origins, audit=records))
                    bindings = [dict(kind=s["kind"], colors=s["colors"], evidence=e)
                                for s, e in zip(seeds, origins, strict=True)]
                    reply = next(cases)
                    check_equal(dict(game=game, serial=serial, command=command, records=records, origins=bindings),
                                {k: v for k, v in reply.items() if k != "stats"}, (game, serial))
                    n = len(unique)
                    unique.update(digest(r["request"]) for r in records)
                    submitted = len(unique) - n
                    counts["equations"] += len(records)
                    counts["submitted"] += submitted
                    require([reply["stats"][k] for k in ("examined", "submitted", "hits")] ==
                            [len(records), submitted, len(records) - submitted], "changed request accounting")
                    for r in records:
                        counts["classes"] += len(r["classes"])
                        counts["rows"] += len(r["occurrences"])
                        counts["positions"] += sum(n for i, j, n in r["occurrences"])
                        for labels in r["classes"]:
                            if len(labels) > 1:
                                by_game[game] += 1
                    for r in origins:
                        counts[r["method"]] += 1
                    if reference:
                        source_game, number, epoch, action, expected = next(archive)
                        require((source_game, number, epoch, action) == (game, serial, segment, command),
                                "reference action changed")
                        check_equal([[r["step"], r["classes"]] for r in records],
                                    [[d, systems[code]] for d, code in expected], (game, serial, "reference"))
            require(serial == limit, "missing action")
        require(next(cases, None) is None and (not reference or next(archive, None) is None), "trailing history")
    require((counts["continuous"], counts["windows"], raw.hexdigest()) == EXPECTED[limit],
            "changed public history")
    print(json.dumps(dict(limit=limit, counts=counts, multiple=by_game, original=raw.hexdigest(),
                          reference=bool(reference)), sort_keys=True), flush=True)


if __name__ == "__main__":
    long, short, first, second, *optional = sys.argv[1:]
    check(long, first, 300, Path(optional[0]) if optional else None)
    check(short, second, 50, Path(optional[0]) / "repeat" if optional else None)
