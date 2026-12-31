"""核对逐个偏移、证据生效顺序和实际修订结果。不能把终值位置当作整幅画面。"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require, digest
from tests.bench.v22_inverse_reads import Picture


def comparable(proof):
    data = dict(proof)
    del data["checks"]
    offsets = data["offsets"]
    if offsets is not None:
        h, w = data["shape"]
        mask = int(offsets, 16)
        require(0 <= mask < 1 << ((2*h-1)*(2*w-1)) and mask.bit_count() == data["count"],
                "invalid relative support")
        data["offsets"] = [[i % (2*w-1)+1-w, i//(2*w-1)+1-h] for i in range(mask.bit_length()) if mask >> i & 1]
    return data


def compare(step, row, julia, picture, history, targets):
    packet = row["packet"]
    expected = None
    if packet is not None:
        require(packet["frame"] == picture.seal and packet["command"] == row["command"] and
                digest(targets) == digest(packet["targets"]) and
                packet["records"] == history and packet["seal"] == digest({k: v for k, v in packet.items()
                                                                          if k != "seal"}), "stale proof")
        expected = dict(proofs=[comparable(p) for p in packet["proofs"]], answers=packet["answers"], authority=False)
        require(packet["authority"] is False, "changed authority")
    require(digest(julia) == digest(dict(step=step, command=row["command"], verdict=expected)),
            f"different native solution at step {step}")


def check(directory, answers):
    registration = directory/"frozen.json"
    manifest = json.loads(registration.read_bytes())
    report = json.loads((directory/"summary.json").read_bytes())
    require(manifest["control"] is False and manifest["formal_acceptance"] is False
            and file_digest(registration) == report["registration"] and
            set(report["outputs"]) == {"receipts.jsonl.gz", "native.jsonl.gz"} and
            all(file_digest(directory/k) == v for k, v in report["outputs"].items()), "changed evidence inputs")
    require(manifest["arms"] == ["unchanged", "offered", "conditional", "rechecked"]
            and manifest["scope"] == "issued_terminal_sites", "different arms or scope")
    excluded = set(map(tuple, manifest["exclusions"]))
    require(len(excluded) == manifest["initial_inputs"] == len(manifest["exclusions"]), "duplicate exclusions")
    verified, roots, totals, kinds = {}, set(), Counter(), Counter()
    order = iter(sorted(manifest["sources"]))
    current = None
    seen = Counter()
    altered = []
    with gzip.open(directory/"native.jsonl.gz") as src, gzip.open(directory/"receipts.jsonl.gz") as frozen, \
            answers.open("rb") as native:
        picture = None
        stream = map(json.loads, src)
        rows = map(json.loads, frozen)
        comparisons = map(json.loads, native)
        for item in stream:
            if item["op"] == "start":
                if item["game"] != current:
                    current = next(order)
                    require(item["game"] == current, "unexpected game")
                    sequence = 0
                else:
                    sequence += 1
                previous = digest([manifest["sources"][current], sequence])
                picture = Picture(item["frame"])
                verified.clear()
                continue
            require(item["op"] == "issue" and picture is not None, "missing issue")
            row, julia = next(rows), next(comparisons)
            game, event = row["game"], row["event"]
            cmd = tuple(item["command"])
            sequence += 1
            key = (picture.seal, *cmd)
            require(game == current and row["before"] == previous and event == digest([manifest["sources"][current],
                                                                                      sequence])
                    and row["first"] is (key not in excluded), "detached command history")
            excluded.add(key)
            previous = event
            seen[game] += 1
            totals["events"] += 1
            require(row["command"] == list(cmd) and seen[game] == row["step"] and event not in roots and
                    (row["packet"] is not None) == bool(item["targets"]), "wrong action or duplicate receipt")
            roots.add(event)
            compare(totals["events"], row, julia, picture, verified.get(cmd, []), item["targets"])
            result = julia["verdict"] or {}
            choices = {t["site"]: t for t in result.get("answers", [])}
            targets = dict(item["targets"])
            require(len(targets) == len(item["targets"]) and len(choices) == len(result.get("answers", [])) and
                    set(choices) == {n for n, a in targets.items() if picture.pixels[n-1] != a},
                    "missing or duplicate target")
            totals.update(issued=len(targets), compared=len(row["facts"]), guards=len(choices),
                          proofs=len(result.get("proofs", [])))
            close = next(stream)
            require(close["op"] == "close" and close["event"] == event and
                    close["continuous"] is (row["boundary"] == "continuous"), "wrong settlement")
            after = Picture(close["frame"])
            paid = set()
            local = Counter()
            for f in row["facts"]:
                n, actual = f["site"], f["actual"]
                require(close["continuous"] and n in targets and n not in paid and actual == after.pixels[n-1],
                        "unknown or duplicate input")
                paid.add(n)
                old, offered = picture.pixels[n-1], targets[n]
                decision = choices.get(n)
                reason = decision["reason"] if decision else "unchanged"
                revised = old if reason == "restore" else offered
                confirmed = old if decision and decision["rechecked"] else offered
                require(f["reason"] == reason and f["values"] == [old, offered, revised, confirmed],
                        "claim differs from native application")
                kinds[reason] += 1
                for arm, value in zip(manifest["arms"], f["values"], strict=True):
                    totals[arm+"_correct"] += int(value == actual)
                    if arm in ("conditional", "rechecked") and value != offered:
                        suffix = "gain" if value == actual else "loss" if offered == actual else "both_wrong"
                        local[arm+"_"+suffix] += 1
            require(close["unpaid"] == sorted(set(targets)-paid), "unreported or double-paid input")
            totals["unresolved"] += len(close["unpaid"])
            totals["no_opportunity"] += int(not paid)
            if local:
                altered.append(dict(game=game, step=row["step"], event=event, command=cmd, first=row["first"],
                                    counts=dict(local)))
                totals.update(local)
            if close["continuous"]:
                require(cmd[0] != 7 and picture.shape == after.shape, "unpaid transition used as a source")
                verified.setdefault(cmd, []).append([event, picture.seal, after.seal])
            else:
                verified.clear()
            picture = after
        require(next(rows, None) is None and next(comparisons, None) is None, "unconsumed records")
    reference = report["totals"]
    require(set(seen) == set(manifest["sources"]) and set(seen.values()) == {manifest["horizon"]}
            and totals["issued"] == reference["proposed"] and all(
                reference.get(k, 0) == totals[k] for k in ({"events", "compared", "unresolved", "no_opportunity"} |
                    {arm+"_correct" for arm in manifest["arms"]} |
                    {arm+"_"+key for arm in ("conditional", "rechecked") for key in ("gain", "loss", "both_wrong")}))
            and all(kinds[k] == reference.get("reason_"+k, 0) for k in kinds), "incomplete paired comparison")
    return dict(registration=report["registration"], native=file_digest(answers), totals=totals, classifications=kinds,
                events=altered, authority=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("answers", type=Path)
    args = p.parse_args()
    print(json.dumps(check(args.directory, args.answers), sort_keys=True))
