"""Replay complete ordered commitments against all public windows, independently of Julia."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from scripts.v21_common_actions import require
from scripts.v21_ordered import check_order, net_edits, settle_order


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def parse_net(field):
    if field in ("unknown", "hold"):
        return set()
    rows = [tuple(map(int, item.split(","))) for item in field.split()]
    require(rows and all(len(e) == 4 for e in rows)
            and len({e[:2] for e in rows}) == len(rows), "duplicated or malformed net edit")
    return set(rows)


def parse_order(item):
    words = item["windows"]
    data = []
    if words != "-":
        for phase in words.split("|"):
            require(phase == "." or phase.strip(), "unnamed empty window")
            data.append([] if phase == "." else [list(map(int, e.split(","))) for e in phase.split()])
    return dict(version=int(item["version"]), status=item["status"], unknown=item["unknown"],
                count=int(item["count"]) or None, windows=data,
                **{k: item[k].split(",") if item[k] else [] for k in ("sources", "counterexamples")})


def check_julia(observed, result, name, step):
    require(observed[:2] == [name, str(step)], "wrong settlement identity")
    expected = {}
    for k, v in result.items():
        if v is None:
            expected[k] = "-"
        elif isinstance(v, list):
            expected[k] = ",".join(map(str, v))
        else:
            expected[k] = str(v).lower()
    actual = dict(item.split("=", 1) for item in observed[2:])
    require(len(actual) == len(observed)-2 and actual == expected,
            f"phase discrepancy at {name}/{step}: {actual}, wanted {expected}")


def accumulate(t, score, n, nonempty, has_net):
    t["dispatch"] += 1
    if score["status"] == "boundary":
        t["excluded"] += 1
        return
    t["steps"] += 1
    t["windows"] += n
    t["multi"] += n > 1
    t["return_steps"] += score["returns"] > 0
    t["returned_sites"] += score["returns"]
    t["duration"] += score["expected"] == n
    if score["expected"] is None:
        t["unknown_count"] += 1
    else:
        t["missing_windows"] += score["missing"]
        t["extra_windows"] += score["extra"]
    t["nonempty"] += nonempty
    t["net_exact"] += has_net
    if score["status"] == "unknown":
        t["unknown_content"] += 1
        t["unpredicted_windows"] += n
        t["unpredicted_returns"] += score["returns"]
        return
    t["issued"] += 1
    t["exact"] += score["exact"]
    t["nonempty_exact"] += score["exact"] and nonempty
    t["net_and_path"] += score["exact"] and has_net
    t["net_without_path"] += has_net and not score["exact"]
    t["multi_exact"] += score["exact"] and n > 1
    t["return_exact"] += score["exact"] and score["returns"] > 0
    for k in ("returned", "missed_returns", "false_returns", "matched", "transitions"):
        t[k] += score[k]


def review(source, folder, output, validator, events):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    public = sorted(source.glob("*.jsonl.gz"))
    require({p.name: digest(p) for p in public} == manifest["captures"], "different public captures")
    require({f: digest(folder / f) for f in ("ordered.tsv", "order-scores.tsv")} == manifest["phases"]
            and digest(folder / "frozen.tsv") == manifest["frozen"], "unsealed commitment or score")
    totals = Counter()
    by_game = defaultdict(Counter)
    by_status = defaultdict(Counter)
    first, scopes = Counter(), Counter()
    with ((folder / "ordered.tsv").open() as phases, (folder / "frozen.tsv").open() as results,
          (folder / "order-scores.tsv").open() as settlements, gzip.open(output, "xt") as log):
        programs = csv.DictReader(phases, delimiter="\t")
        signed = csv.DictReader(results, delimiter="\t")
        answers = csv.reader(settlements, delimiter="\t")
        for path in public:
            name = path.name.split(".")[0]
            history = {}
            prior = level = None
            for row in events(path, validator):
                if row[0] == "issue":
                    step, command = int(row[1]), tuple(row[2:])
                    if command[0] == 0:
                        continue
                    item, ticket = next(programs), next(signed)
                    require(all(t["capture"] == name and t["step"] == str(step) for t in (item, ticket))
                            and tuple(int(ticket[k]) for k in ("action", "column", "row")) == command,
                            "misaligned order issuance")
                    raw = ticket["generated"]
                    net = parse_net(raw)
                    issued = parse_order(item)
                    predicted = check_order(issued, prior, net, raw == "hold", history.keys(), command, history)
                    continue
                _, k, aligned, height, width, next_level, pixels, *_ = row
                require(step == k, "missing or reordered action")
                frames = list(np.frombuffer(bytes.fromhex(pixels), np.uint8).reshape(-1, height, width))
                if next_level != level:
                    history.clear()
                if command[0]:
                    result = settle_order(issued, prior, predicted, frames, aligned)
                    check_julia(next(answers), result, name, step)
                    truth = net_edits(prior, frames[-1]) if aligned else None
                    correct = bool(aligned and raw != "unknown" and truth == net)
                    for bucket in (totals, by_game[name], by_status[issued["status"]]):
                        accumulate(bucket, result, len(frames), bool(truth), correct)
                    if result.get("first_error"):
                        first[result["first_error"]] += 1
                    scopes[issued["unknown"]] += 1
                    record = dict(capture=name, step=step, command=command, status=issued["status"],
                                  sources=issued["sources"], unknown=issued["unknown"],
                                  net_exact=correct, score=result)
                    log.write(json.dumps(record, separators=(",", ":")) + "\n")
                    if aligned:
                        require(str(step) not in history, "duplicated phase source")
                        history[str(step)] = command, prior, frames
                prior, level = frames[-1], next_level
        require(all(next(rows, None) is None for rows in (programs, signed, answers)), "trailing rows")
    require(totals["steps"] == manifest["counts"]["continuous"] and
            totals["issued"] + totals["unknown_content"] == totals["steps"] and
            totals["returned_sites"] == sum(totals[k] for k in ("returned", "missed_returns", "unpredicted_returns")),
            "phase accounting failed")
    return dict(totals=totals, by_game=by_game, by_status=by_status, scopes=scopes, first_error=first,
                seals=manifest["phases"], captures=manifest["captures"], rows=digest(output))


def check(job):
    args, name = job
    sys.path.insert(0, str((args.reference / "bench").resolve()))
    from capture import events, load_validator
    from cycle import CONTEXT, HISTORY
    source = args.experiment / (CONTEXT / "joint/live" if name == "joint" else HISTORY / name)
    result = review(source, args.results / name, args.output / f"{name}.jsonl.gz",
                    load_validator(args.experiment), events)
    print(name, dict(result["totals"]), flush=True)
    return name, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "experiment", "results", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(args.jobs) as pool:
        batches = dict(pool.map(check, [(args, name) for name in ("first", "second", "third", "joint")]))
    (args.output / "summary.json").write_text(json.dumps(batches, indent=2, sort_keys=True)+"\n")


if __name__ == "__main__":
    main()
