"""Replay sealed commands before their replies and compare two ordered commitments."""
from collections import Counter
from pathlib import Path
import argparse
import gzip
import json

import numpy as np

from scripts.v21_action_category import require, verify_category
from scripts.v21_process_audit import ProcessAudit, encode, path
from tests.bench.v21_unseen_protocol import Issue, events


def old_effect(row):
    ticket = row["ticket"]
    generation = dict(ticket["generation"])
    generation.pop("ordered")
    return {**row, "ticket": dict(forecast=ticket["forecast"], generation=generation)}


def frame(prior, name):
    w = prior.width
    pixels = prior.image
    return dict(game_id=name, levels_completed=prior.current[1], available_actions=prior.menu,
                frame=[[pixels[i:i+w] for i in range(0, len(pixels), w)]])


def score(order, actual):
    if not order["windows"]:
        return False
    return [sorted(w) for w in order["windows"]] == actual


def compare(capture, previous, updated):
    name = capture.name.split(".")[0]
    counts = Counter()
    audit = ProcessAudit()
    prior = pair = None
    for item in events(capture):
        if isinstance(item, Issue):
            if not item.command[0]:
                audit.reset()
                pair = None
                continue
            old, current = (json.loads(next(stream)) for stream in (previous, updated))
            require(encode(old_effect(old)) == encode(old_effect(current)), "Changed endpoint or another generator")
            require((current["game"], current["number"], tuple(current["command"])) ==
                    (name, item.step, item.command), "Different prefix or command")
            image = np.frombuffer(bytes.fromhex(current["screen"]), np.uint8).reshape(current["shape"], order="F")
            require(image.shape == (prior.height, prior.width) and image.tobytes() == prior.image,
                    "Unexpected public input")
            ticket = current["ticket"]
            require(ticket["version"] in (46, 47), "Expected information-state protocol")
            if ticket["category"] is not None:
                counts.update(verify_category(ticket["category"]))
            cmd, x, y = item.command
            event = dict(before_ref=str(prior.step), action=dict(id=cmd, x=x, y=y))
            plan = audit.prepare(event, frame(prior, name), ticket)
            info = ticket["information"]
            reads = set(old["ticket"]["reads"])
            if info:
                reads.update(info["sources"])
            require(ticket["reads"] == sorted(reads), "Wrong process dependencies")
            left, right = (r["ticket"]["generation"]["ordered"] for r in (old, current))
            if info:
                counts[info["mode"]] += 1
                counts["cut"] += bool(info["cuts"])
                counts["applied"] += info["applied"]
            if not info or not info["applied"]:
                require(encode(left) == encode(right), "Unexpected phase change")
            pair = (plan, left, right)
            counts["issued"] += 1
            continue

        if pair:
            size = item.height * item.width
            frames = tuple(item.pixels[i:i+size] for i in range(0, len(item.pixels), size))
            plan, left, right = pair
            outcome, gain = audit.observe(plan, str(item.step), item.aligned, frames)
            if gain:
                counts["test_" + outcome["outcome"]] += 1
            if item.aligned:
                actual = path(prior.image, frames, prior.width)
                a, b = score(left, actual), score(right, actual)
                counts["continuous"] += 1
                counts["before"] += a
                counts["after"] += b
                counts["gain"] += b and not a
                counts["loss"] += a and not b
                counts["changed"] += left["windows"] != right["windows"]
                counts["old_known"] += bool(left["windows"])
                counts["new_known"] += bool(right["windows"])
                if right["status"] == "process":
                    counts["committed_correct"] += b
                    counts["committed_wrong"] += not b
        if prior and (prior.current[1], prior.width, prior.height) != (item.current[1], item.width, item.height):
            # The matrix runner discards the previous level on boundary.
            audit = ProcessAudit()
        prior = item
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after", "public"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    totals = Counter()
    with gzip.open(args.before) as previous, gzip.open(args.after) as updated:
        for capture in sorted(args.public.glob("*.jsonl.gz")):
            row = compare(capture, previous, updated)
            totals.update(row)
            print(json.dumps(dict(game=capture.name, **row), sort_keys=True), flush=True)
        require(totals["issued"] and not next(previous, None) and not next(updated, None), "Incomplete pairing")
    print(json.dumps(totals, sort_keys=True))


if __name__ == "__main__":
    main()
