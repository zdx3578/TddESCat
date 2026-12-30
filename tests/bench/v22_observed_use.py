"""Original-reader differential replay, separate from the online acceptance ledger."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

import numpy as np
from scripts.v22_generated_reads import original
from scripts.v22_operational import require
from scripts.v22_unified_search import inventory, Observer, MODES
from tddesc_tools.run import runtime_paths, julia_command, julia_environment

BASE = "6db2f2d96bff9cedf02d610b4d3a06eaead11925"
ARCHIVE = ROOT/"docs/changelog/2026-12-26-V21共同程序与参照系/多维偏序递归商算子实发/evidence/final/public"
GROUPS = ("shadow", "full", *MODES[2:])


def packed(frame):
    img = np.asarray(frame, dtype=np.uint8)
    require(img.shape == (64, 64), "unmatched public grid")
    return img.tobytes()


def emit(stream, row):
    print(json.dumps(row, separators=(",", ":"), ensure_ascii=False), file=stream)


def material(output):
    count = actions = resets = 0
    hashes = {}
    with (output/"frames.jsonl").open("x") as stream, (output/"index.jsonl").open("x") as index:
        for archive in sorted(ARCHIVE.glob("*.jsonl.gz")):
            location = str(archive.relative_to(ROOT))
            body = archive.read_bytes()
            sealed = subprocess.check_output(["git", "show", BASE+":"+location], cwd=ROOT)
            require(body == sealed, "changed public archive")
            before, reset = None, True
            hashes[location] = sha256(body).hexdigest()
            with gzip.open(archive, "rt") as lines:
                for line in lines:
                    entry, receipt, settlement = map(json.loads, (line, next(lines), next(lines)))
                    require(entry["number"] == receipt["number"] == settlement["number"] and
                            receipt["kind"] == "receipt" and settlement["kind"] == "settlement",
                            "lost public receipt")
                    after = receipt["value"]
                    if entry["kind"] == "reset":
                        resets += 1
                        reset = True
                    else:
                        require(entry["kind"] == "dispatch" and before is not None, "unbound public action")
                        actions += 1
                        cmd = entry["value"]["action"]
                        prior = packed(before["frame"][-1])
                        menu = before["available_actions"]
                        fields = {"x": cmd[1], "y": cmd[2]} if cmd[0] == 6 else {}
                        require(cmd[0] in menu and after["action_input"] == dict(id=cmd[0], data=fields)
                                and sha256(prior).hexdigest() == entry["value"]["input"], "changed command")
                        usable = (1 <= cmd[0] <= 6 and not after["full_reset"]
                                  and before["levels_completed"] == after["levels_completed"]
                                  and before["state"] == after["state"] == "NOT_FINISHED")
                        if usable:
                            count += 1
                            emit(index, dict(i=count, archive=location, number=entry["number"]))
                            emit(stream, dict(i=count, reset=reset, menu=menu, command=cmd, prior=prior.hex()))
                            emit(stream, dict(i=count, windows=[packed(f).hex() for f in after["frame"]]))
                        reset = not usable
                    before = after
    require(len(hashes) == 25 and actions == 1250 and count == 1235, "incomplete archive")
    return dict(source=BASE, archives=hashes, comparable=count, dispatched=actions, resets=resets)


def frame(text):
    return np.frombuffer(bytes.fromhex(text), dtype=np.uint8)


def audit(output, mode):
    identity, catalog = inventory()
    observer = Observer(mode, identity["program"], catalog)
    counts = Counter()
    with (output/(mode+".jsonl")).open() as report, (output/"frames.jsonl").open() as src, \
            (output/(mode+".checked.jsonl")).open("x") as checked:
        for line in report:
            row, v, paid = map(json.loads, (line, next(src), next(src)))
            i, issue = v["i"], row["issue"]
            require(i == paid["i"] == row["i"] == issue["sequence"] and v["menu"] == issue["menu"]
                    and issue["command"] == v["command"] and not issue["requests"], "changed diagnostic input")
            if v["reset"]:
                observer.blocks.start("a"+str(i), 4096)
            event = dict(event_id=f"r{i}", before_ref=observer.blocks.reads[-1])
            sample = original(event, v["command"], frame(v["prior"]), list(map(frame, paid["windows"])))
            result = observer.settle(sample, issue, row["record"])
            counts.update(result["counts"])
            emit(checked, dict(i=i, **result))
        require(next(src, None) is None, "missing observer call")
    return dict(counts)


def main(output):
    runtime = runtime_paths(ROOT)
    output.mkdir(parents=True, exist_ok=False)
    source = material(output)
    args = julia_command(ROOT, runtime, "-O0", "--compiled-modules=existing", str(Path(__file__).with_suffix(".jl")),
                         str(output/"frames.jsonl"), str(output), *GROUPS)
    start = perf_counter_ns()
    with (output/"native.log").open("xb") as log:
        subprocess.run(args, cwd=ROOT, env=julia_environment(runtime), check=True, stdout=log, stderr=log)
    native = perf_counter_ns()-start
    results = {mode: audit(output, mode) for mode in GROUPS}
    require(all(c["observed"] == source["comparable"] for c in results.values()) and
            results["shadow"]["applied"] == results["no_discovery"]["applied"] == results["no_retention"]["applied"] == 0,
            "partial archive or unauthorized use")
    files = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir())}
    with (output/"observed.json").open("x") as report:
        emit(report, dict(kind="public_history_replay", formal_acceptance=False, source=source, native_ns=native,
                          elapsed_ns=perf_counter_ns()-start, groups=results, files=files))
    print(output/"observed.json")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
