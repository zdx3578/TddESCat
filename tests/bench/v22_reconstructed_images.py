"""Open the issued file only for comparing each already reconstructed event."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import numpy as np

from scripts.v22_operational import digest, require
from scripts.v22_reconstructed_images import Reconstruction, LANGUAGE
from scripts.v22_motion_composition import diagnosis
from tests.bench.v22_motion_audit import check_equal


def difference(stats, event, before, after, c, plan, ordinary, hit):
    """Attribute the paid boundary once even if several internal paths agree."""
    paths = diagnosis(plan["image"], before, after)["paths"]
    require(all(p["matches"]["complete"] == hit for p in paths), "inconsistent error trace")
    needs = sorted({v for p in paths for v in p["needs"]})
    stats["extra_" + ("+".join(needs) or "exact")] += 1
    other, terms = [], []
    for model in (ordinary or {}).get("models", []):
        for call in model["predictions"]:
            if tuple(call["command"]) == c and (t := call.get("composition")) is not None:
                ext = t["external"]
                other.append([t["status"], [a["count"] for a in ext["alternatives"]]])
    for witness in plan["image"]["witnesses"]:
        t, = (p["composition"] for m in plan["models"] for p in m["predictions"]
              if p["composition"]["ref"] == witness["ref"])
        ext = t["external"]
        cert = ext["proof"]["certificate"]
        terms.append([cert["layer"], len(ext["writes"]), len(cert["terms"])])
    reason = "+".join(sorted({r[0] for r in other})) or "none"
    stats["ordinary_" + reason] += 1
    print("extra", json.dumps(dict(event=event, needs=needs, ordinary=other, generated=terms), sort_keys=True))


def abstention(stats, event, c, plan, ordinary, correct):
    """Keep a gap even if its missing witness has no reconstructed peer."""
    attempts = []
    for m in plan["models"]:
        for call in m["predictions"]:
            if tuple(call["command"]) != c:
                continue
            t = call["composition"]
            proof = t["external"]["proof"]
            cert = proof["certificate"] if proof else {}
            answers = sorted({term["answer"] for term in cert.get("terms", [])})
            attempts.append(dict(stage=t["status"], reason=cert.get("reason"), layer=cert.get("layer"),
                                 answers=answers))
    reasons = sorted({t["stage"] for t in attempts})
    stage = "+".join(reasons) or plan["state"]
    stats["missing_" + stage] += 1
    stats.update(missing=1, missing_correct=int(correct))
    print("missing", json.dumps(dict(event=event, correct=bool(correct), attempts=attempts,
                                     support=ordinary["seal"]), sort_keys=True))


def run(path, issued, ordinary, n):
    previous = before = None
    trial = Reconstruction()
    serial = clock = 0
    stats = Counter()
    with gzip.open(path, "rt") as raw, gzip.open(ordinary/path.name, "rt") as baseline:
        stream = map(json.loads, raw)
        for send in stream:
            if send["kind"] == "window":
                require(send["number"] == serial, "window out of order")
                continue
            reset = send["kind"] == "reset"
            require(reset or send["kind"] == "dispatch", "unknown dispatch")
            serial += int(not reset)
            event = f"{path.name[:4]}/{serial}" + ("/reset" if reset else "")
            c = (0, -1, -1) if reset else tuple(send["value"]["action"])
            if not reset:
                require(previous and before is not None and c[0] in previous["available_actions"],
                        "missing reset or unavailable button")
            plan = None if reset or c[0] == 7 else trial.issue(c)
            image = plan and plan["image"]
            seal = digest(plan) if plan else None
            if image:
                require(event not in image["sources"] and not plan["authority"] and
                        all(t["image"] is None for t in (trial.issue(c, method=False),
                                                         trial.issue(c, clock=False), trial.issue(c, {LANGUAGE}))),
                        "a removed operation still has live descendants")
            got, paid = next(stream), next(stream)
            require(serial == send["number"] == got["number"] == paid["number"] and
                    got["kind"] == "receipt" and paid["kind"] == "settlement" and
                    clock < send["time_ns"] < got["time_ns"] < paid["time_ns"], "incorrect receipt cursor")
            clock = paid["time_ns"]
            current = got["value"]
            ok = not reset and c[0] != 7 and not current["full_reset"] and (
                previous["levels_completed"] == current["levels_completed"] and
                previous["state"] == current["state"] == "NOT_FINISHED")
            after = np.asarray(current["frame"][-1], dtype=np.uint8)
            hit = report = None
            if ok:
                stats.update(continuous=1, windows=len(current["frame"]))
                if image:
                    forecast = before.copy()
                    used = set()
                    for phase, x, y, old, new in image["forecast"]:
                        require(phase == 0 and (x, y) not in used and 0 <= x < forecast.shape[1] and
                                0 <= y < forecast.shape[0] and before[y, x] == old and old != new,
                                "unbound edit")
                        used.add((x, y))
                        forecast[y, x] = new
                    hit = np.array_equal(forecast, after)
                    stats.update(issued=1, correct=int(hit))
                    stats[f"action_{c[0]}"] += 1
                for m in plan["models"]:
                    call, = m["predictions"]
                    composed = call["composition"]
                    ext = composed["external"]
                    require(ext["mode"] == "rebuilt", "specialized producer accessed")
                    stats["stage_" + composed["status"]] += 1
                    if ext["proof"]:
                        cert = ext["proof"]["certificate"]
                        stats.update(search=cert["charged"], checks=cert["checks"])
                report = trial.observe(event, c, before, after)
                require(digest(plan) == seal, "retroactive change")
                stats.update(joint=report["joint"], maps=report["candidates"], excluded=report["excluded"],
                             requests=report["requests"], pending=int(report["state"] == "pending"))
            else:
                trial = Reconstruction()
            if not reset:
                frozen = dict(event=event, c=c, ok=ok, seal=seal, hit=hit, report=report)
                check_equal(frozen, json.loads(next(issued)), event)
                # The engineering baseline is opened after reconstruction and
                # can neither teach the generator nor choose its answer.
                row = json.loads(next(baseline))
                require(row["total"] == serial and row["ok"] == ok and tuple(row["command"]) == c and
                        (row["plan"] is None or digest([row["plan"], row["image"]]) == row["seal"]),
                        "different engineering prefix")
                if ok and row["image"]:
                    answer = row["image"]
                    p = before.copy()
                    for _, x, y, a, b in answer["forecast"]:
                        require(before[y, x] == a, "mismatched comparison")
                        p[y, x] = b
                    normal = np.array_equal(p, after)
                    stats.update(normal=1, normal_correct=int(normal))
                    if image:
                        stats.update(paired=1, old=int(normal), new=int(hit),
                                     gained=int(hit and not normal), lost=int(normal and not hit),
                                     changed=int(digest(answer["forecast"]) != digest(image["forecast"])))
                    else:
                        abstention(stats, event, c, plan, row, normal)
                elif hit is not None:
                    stats.update(extra=1, extra_correct=int(hit))
                    difference(stats, event, before, after, c, plan, row["plan"], hit)
            previous, before = current, after
        require(serial == n and next(baseline, None) is None, "incomplete archive")
        require(stats["normal"] == stats["paired"] + stats["missing"] and
                stats["issued"] == stats["paired"] + stats["extra"] and
                stats["normal_correct"] == stats["old"] + stats["missing_correct"] and
                stats["correct"] == stats["new"] + stats["extra_correct"] and
                stats["new"] - stats["old"] == stats["gained"] - stats["lost"],
                "unbalanced issue or result count")
    return stats


def replay(root, n, sealed, ordinary):
    files = sorted(root.glob("*.jsonl.gz"))
    require(len(files) == 25, "missing game")
    total = Counter()
    with gzip.open(sealed, "rt") as issued:
        for path in files:
            stats = run(path, issued, ordinary, n)
            total.update(stats)
            print(path.name[:4], json.dumps(stats, sort_keys=True), flush=True)
        require(next(issued, None) is None and (total["continuous"], total["windows"]) ==
                {50: (1235, 4576), 300: (6954, 19381)}[n], "incomplete replay")
    print("total", json.dumps(total, sort_keys=True))


if __name__ == "__main__":
    replay(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
