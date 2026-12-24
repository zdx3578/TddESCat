"""Diagnose release predictions with a separately maintained public colour history."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v14_public_prefix import continuous_history
from scripts.v21_effect_tasks import points, require
from tests.bench.v21_effect_invention import review
from tests.bench.v21_transport_comparison import calls


def leaving(program):
    version = program.get("transport_version", 0)
    return version == 3 or (version in (4, 5) and not program["readers"][0]["arrival"])


def grade_candidate(before, after, proposed):
    if proposed is None or proposed == before:
        return "open"
    return "correct" if proposed == after else "extra" if before == after else "wrong"


def diagnose(public, replay):
    review(public, replay)
    _, grades = calls(replay)
    known = {}
    releases = set()
    previous = None
    order = 0
    counts = defaultdict(Counter)
    first = {}
    for path in sorted((public / "events").glob("*.json"), key=lambda f: int(f.stem.split("-c")[-1])):
        event = json.loads(path.read_bytes())
        if not event["action"]["id"]:
            previous = public_response(public, event)
            known.clear()
            releases.clear()
            continue
        order += 1
        row = replay["rows"][order - 1]
        before = previous["frame"][-1]
        decision = row["decision"]
        call = next((item for item in decision["menu"]["calls"] if item["command"] == decision["command"]), None)
        frozen = {}
        contested = set()
        if call:
            for relation in call["response"]["relations"]:
                contested.update((relation["phase"]["index"], *conflict["point"]) for conflict in relation["conflicts"])
            for part in call["response"]["trace"]["parts"]:
                if part["definition"] not in releases:
                    continue
                info = part.get("release")
                for j, (x, y, _) in enumerate(part["cells"]):
                    site = part["phase"]["index"], x, y
                    require(site not in frozen, "Duplicated raw release")
                    witness = known.get((x, y))
                    if info:
                        read = info["reads"][j]
                        expected = [order - witness[1], witness[0]] if witness else [0, -1]
                        require(read == expected, "Inconsistent pre-cover point")
                    frozen[site] = (part["old"], part["value"], witness, part["admission"] is not None,
                                    info["fit"]["status"] if info else "original")
        # Current frames become available only after the alternatives and
        # the set of relevant component commitments have been fixed.
        response = public_response(public, event)
        frames = response["frame"]
        seen = set()
        for (i, x, y), (old, value, prior, admitted, fit) in frozen.items():
            phase = len(frames)-1 if i is None else i
            site = (order, phase, x, y)
            disputed = (i, x, y) in contested
            if site not in grades and (not disputed or phase >= len(frames)
                                       or not continuous_history(event, previous, response)):
                counts["ineligible"]["ungraded"] += 1
                continue
            require(site not in seen, "Duplicate release at a resolved phase")
            seen.add(site)
            new = frames[phase][y][x]
            expected = grade_candidate(old, new, value)
            require(before[y][x] == old, "Different prior value")
            if disputed:
                require(site not in grades, "Contested cell was scored")
                counts["contested"][expected] += 1
            else:
                require(grades[site] == (expected, old, value), "Different issued release")
                counts["issued"][expected] += 1
            past = prior[0] if prior else None
            alternative = grade_candidate(old, new, past)
            vote = None if prior and past != value else value
            counts["original"][expected] += 1
            counts["previous_value"][alternative] += 1
            counts["disagreement_open"][grade_candidate(old, new, vote)] += 1
            counts["joint"][expected + "_" + alternative] += 1
            counts["source"]["known" if prior else "unknown"] += 1
            if prior:
                counts["source"]["adjacent" if prior[1] == order - 1 else "earlier"] += 1
                if past != value:
                    bucket = "admitted" if admitted else "pending"
                    counts["conflicts"][bucket + "_" + expected] += 1
                    counts["fit"][fit + "_" + expected] += 1
                    first.setdefault(expected, dict(at=site, old=old, proposed=value, observed=new, prior=past,
                                                    last_cover=prior[1], source_event=prior[2], stage=bucket))
        if continuous_history(event, previous, response):
            for x, y in points(before):
                if before[y][x] != frames[-1][y][x]:
                    known[x, y] = (before[y][x], order, event["event_id"])
        else:
            known.clear()
        for item in row["judgment"]["generation"]["accepted"]:
            if leaving(item["program"]):
                releases.add(item["definition"])
        previous = response
    require(order == len(replay["rows"]), "Unaccounted action")
    return dict(game=replay["game"], first=first, counts=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("replay", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    for source, sample in zip(args.public, json.loads(args.replay.read_bytes()), strict=True):
        print(json.dumps(diagnose(source, sample), sort_keys=True), flush=True)
