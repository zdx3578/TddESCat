"""Export only continuous public windows in the exact order of studies 21/24.

Use with tests/bench/v22_whole_history.jl. The byte digest pins every frame
and every dispatch label consumed below, independent of JSON compression.
"""
from hashlib import sha256
import gzip
import json
from pathlib import Path
from struct import pack
import sys

import numpy as np

from scripts.v21_capture_identity import ROOT

HISTORY = ROOT / "docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third"
SUMMARY = "1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"
MENU = "b5af15277160984473f5356774a58c9e7669d8332d647eb7deb396679512db88"


def require(ok):
    if not ok:
        raise ValueError("History violated event ordering, continuity, shape or identity")


def rows(source, index, prefixes=None, *, length=300, inputs=None):
    with gzip.open(source, "rt") as archive:
        stream = map(json.loads, archive)
        serial, prior, clock, segment = 0, None, -1, 0
        for issue in stream:
            if issue["kind"] == "window":
                require(issue["number"] == serial)
                continue
            response, paid = next(stream), next(stream)
            require((response["kind"], paid["kind"]) == ("receipt", "settlement"))
            require(clock < issue["time_ns"] < response["time_ns"] < paid["time_ns"])
            clock = paid["time_ns"]
            require(issue["kind"] in ("reset", "dispatch"))
            serial += issue["kind"] == "dispatch"
            require(issue["number"] == response["number"] == paid["number"] == serial)
            before, prior = prior, response["value"]
            if issue["kind"] == "reset":
                segment += 1
                continue
            button, x, y = issue["value"]["action"]
            require(1 <= button <= 7 and button in before["available_actions"])
            require(0 <= x < 64 and 0 <= y < 64 if button == 6 else x == y == -1)
            require(prior["action_input"] == dict(id=button, data={"x": x, "y": y} if button == 6 else {}))
            continuous = (button != 7 and not prior["full_reset"] and
                          before["levels_completed"] == prior["levels_completed"] and
                          before["state"] == prior["state"] == "NOT_FINISHED")
            if length == 300:
                require(continuous is paid["value"]["continuous"])
            if inputs is not None:
                inputs.add((source.name[:4], (button, x, y),
                            sha256(np.asarray(before["frame"][-1], dtype=np.uint8).tobytes()).hexdigest()))
            if continuous:
                images = np.asarray([before["frame"][-1], *prior["frame"]], dtype=np.uint8)
                require(images.shape[1:] == (64, 64) and len(images) >= 2)
                if prefixes is not None:
                    menu = sum(1 << i for i in set(before["available_actions"]))
                    prefixes.extend(pack("<4i", index, serial, segment, menu))
                yield pack("<7i", index, serial, button, x, y, prior["levels_completed"], len(images)) + images.tobytes()
            else:
                segment += 1
        require(serial == length)


def export(path):
    sources = sorted(HISTORY.glob("*.jsonl.gz"))
    require(len(sources) == 25)
    check = sha256()
    prefixes = bytearray()
    with path.open("xb") as out:
        for index, source in enumerate(sources, 1):
            for record in rows(source, index, prefixes):
                check.update(record)
                out.write(record)
    require(check.hexdigest() == SUMMARY)
    require(sha256(prefixes).hexdigest() == MENU)
    with path.with_suffix(".menu").open("xb") as out:
        out.write(prefixes)
    print("verified", check.hexdigest(), path.stat().st_size, sha256(prefixes).hexdigest())


if __name__ == "__main__":
    export(Path(sys.argv[1]))
