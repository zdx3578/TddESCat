"""Compare two chronological dispatches and score every registered and unregistered command."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import gzip
import json
from pathlib import Path

import numpy as np

from scripts.v21_action_category import require, verify_category
from scripts.v21_dimension_program import encode
from scripts.v21_process_audit import path
from scripts.v21_viewport_audit import composed_runs, matching_runs, original_domain, strongest, verify_native
from tests.bench.v21_rebound_check import score
from tests.bench.v21_transport_compare import extract, ordered
from tests.bench.v21_unseen_protocol import Issue, RESET, digest, events


def partition(width, before, actual, proposal, original, shift):
    groups = defaultdict(Counter)
    height = len(before)//width
    for position, v in actual:
        x, y = position % width - shift[0], position//width - shift[1]
        if x < 0 or x >= width or y < 0 or y >= height:
            role = "entering"
        else:
            role = "moved" if before[y*width+x] == v else "residual"
        groups[role].update(actual=1, correct=int((position, v) in proposal),
                            prior=int((position, v) in original))
    return groups


def freeze(old_rows, new_rows, game, prior, issue, history, tally):
    old, original = extract(next(old_rows), game, prior, issue)
    ticket, proposal = extract(next(new_rows), game, prior, issue)
    require(old["version"] == 48 and ticket["version"] == 49 and ticket["category"]
            and old["transport"] == ticket["transport"], "changed source or protocol")
    tally.update(verify_category(ticket["category"]))
    for key in ("confirmed", "expects_empty"):
        require(old["forecast"][key] == ticket["forecast"][key], "changed confirmed result")
    proof = ticket["registration"]
    if proof:
        require(ticket["transport"] is None, "unaccounted second layer")
        tally.update(verify_native(proof, True))
        w = prior.width
        before = np.frombuffer(prior.image, np.uint8).reshape(-1, w)
        final = {(k % w, k//w, prior.image[k], b) for k, b in proposal}
        local = original_domain(ticket, before, issue.command, final, history)
        require({(y*w+x, b) for x, y, _, b in local} == original, "different local model")
    else:
        require(proposal == original and old["generation"]["ordered"] == ticket["generation"]["ordered"],
                "unattributed change")
    return old, original, ticket, proposal


def one(stream, old_rows, new_rows, stats, tally, samples, signature):
    prior = None
    history = {}
    game = stream.name.split(".")[0]
    for value in events(stream):
        if isinstance(value, Issue):
            issue = value
            if issue.command != RESET:
                frozen = freeze(old_rows, new_rows, game, prior, issue, history, tally)
            continue
        if prior and (value.current[1:] != prior.current[1:]):
            history.clear()
        if issue.command == RESET:
            prior = value
            continue
        old, original, ticket, proposal = frozen
        proof = ticket["registration"]
        picked = tuple(proof["shift"]) if proof else None
        scopes = ("all", game, f"action{issue.command[0]}")
        if not value.aligned:
            for group in scopes:
                stats[group]["boundary"].update(unknown=1, offers=int(bool(proof)))
        else:
            w = value.width
            size = len(value.image)
            actual = {(k, b) for k, (a, b) in enumerate(zip(prior.image, value.image, strict=True)) if a != b}
            images = [value.pixels[i:i+size] for i in range(0, len(value.pixels), size)]
            windows = path(prior.image, images, w)
            start = np.frombuffer(prior.image, np.uint8).reshape(-1, w)
            frames = [np.frombuffer(x, np.uint8).reshape(-1, w) for x in images]
            history[str(value.step)] = (issue.command, start, frames)
            motion = strongest(start, frames[-1]) if len(frames) >= 2 else None
            spans = matching_runs(start, frames, motion) if motion else []
            target = motion if spans else None
            mixed = composed_runs(start, frames, motion) if motion and not spans else []
            general = motion if spans or mixed else None
            first, last = ordered(old, windows), ordered(ticket, windows)
            totals = dict(before=score(actual, original, original), after=score(actual, original, proposal),
                          before_order=first, after_order=last,
                          change=Counter(removed_wrong=len(original - proposal - actual),
                                         removed_correct=len((original - proposal) & actual),
                                         lost_order=int(first["perfect"] > last["perfect"]),
                                         gained_order=int(first["perfect"] < last["perfect"])))
            totals["view"] = Counter(positive=int(bool(target)), announced=int(bool(proof)),
                                     correct=int(bool(proof) and picked == target),
                                     wrong_distance=int(bool(proof and target) and picked != target),
                                     unannounced=int(bool(target) and not proof),
                                     false_positive=int(bool(proof) and not target))
            totals["composed"] = Counter(positive=int(bool(general)), additional=int(bool(mixed)),
                                         announced=int(bool(proof)), correct=int(bool(proof) and picked == general),
                                         wrong_distance=int(bool(proof and general) and picked != general),
                                         unannounced=int(bool(general) and not proof),
                                         false_positive=int(bool(proof) and not general))
            if target:
                totals.update(partition(w, prior.image, actual, proposal, original, target))
            if picked or general:
                samples.append(dict(game=game, step=value.step, command=issue.command, announced=picked,
                                    observed=target, composed_shift=general, spans=spans, mixed=mixed,
                                    mode=proof and proof["mode"],
                                    witness=proof and proof["source"], native=proof and proof["native"],
                                    signed_duration=ticket["generation"]["ordered"]["count"], **totals))
            for group in scopes:
                for name, total in totals.items():
                    stats[group][name].update(total)
            signature.update(encode([game, value.step, sorted(actual), sorted(original), sorted(proposal),
                                     target, picked, first, last]).encode())
        prior = value


def compare(root, previous, current, directory):
    directory.mkdir()
    stats = defaultdict(lambda: defaultdict(Counter))
    signature = sha256()
    tally = Counter()
    samples = []
    files = [root] if root.is_file() else sorted(root.glob("*.jsonl.gz"))
    require(files, "missing public files")
    with gzip.open(previous) as old, gzip.open(current) as new:
        a, b = map(json.loads, old), map(json.loads, new)
        for stream in files:
            one(stream, a, b, stats, tally, samples, signature)
        require(next(a, None) is None and next(b, None) is None, "unused signatures")
    result = dict(versions=[48, 49], category=tally, groups=stats, sources={p.name: digest(p) for p in files},
                  prior=digest(previous), issued=digest(current), mapping=signature.hexdigest())
    (directory/"scores.json").write_text(encode(result)+"\n")
    (directory/"applications.jsonl").write_text("".join(encode(x)+"\n" for x in samples))
    print(encode(stats["all"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "previous", "current", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    compare(args.source, args.previous, args.current, args.output)
