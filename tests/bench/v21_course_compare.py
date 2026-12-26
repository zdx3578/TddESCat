"""Score only committed sites of each registered phase against ordered public receipts."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.v21_action_category import require, verify_category
from scripts.v21_dimension_program import encode
from scripts.v21_process_audit import path
from scripts.v21_reference_course import recount
from scripts.v21_viewport_audit import frozen_layer, original_domain, verify_native
from tests.bench.v21_rebound_check import score
from tests.bench.v21_transport_compare import extract, ordered
from tests.bench.v21_unseen_protocol import Issue, RESET, digest, events


def freeze(rows, game, prior, issue, history, tally):
    (old, original), (new, proposal) = [extract(next(stream), game, prior, issue) for stream in rows]
    require((old["version"], new["version"]) == (50, 52) and new["category"], "wrong protocol")
    tally.update(verify_category(new["category"]))
    require(original == proposal and all(old[k] == new[k] for k in ("transport", "information", "holding")),
            "unrelated change")
    before = np.frombuffer(prior.image, np.uint8).reshape(-1, prior.width)
    proof = new["registration"]
    if proof:
        require(not new["transport"], "second modification")
        final = {(k % prior.width, k//prior.width, prior.image[k], b) for k, b in proposal}
        original_domain(new, before, issue.command, final, history)
        require(dict(old["registration"], course=proof["course"], native=proof["native"],
                     visibility=proof["visibility"]) == proof and
                old["registration"]["visibility"] == proof["visibility"][:len(old["registration"]["visibility"])],
                "changed registration")
    else:
        require(not old["registration"], "registration removed")
    course = proof and proof["course"]
    f0, f1 = old["forecast"], new["forecast"]
    g0, g1 = old["generation"], new["generation"]
    if not course:
        require(f0 == f1 and g0 == g1 and old["reads"] == new["reads"], "unattributed difference")
    else:
        source = set(g1["ordered"]["sources"])
        require(not g0["ordered"]["windows"] and not g1["ordered"]["windows"]
                and g0["ordered"]["count"] is None and not f0["expects_empty"]
                and dict(f0, reads=sorted(set(f0["reads"]) | source)) == f1
                and dict(g0, ordered=g1["ordered"]) == g1
                and set(new["reads"]) == set(old["reads"]) | source, "overlapping time channels")
        tally.update(verify_native(proof, True))
    return old, new, proposal, course, before


def scan(stream, rows, tally, groups, samples, signature):
    game = stream.name.split(".")[0]
    prior, history = None, {}
    for reply in events(stream):
        if isinstance(reply, Issue):
            issue = reply
            if issue.command != RESET:
                old, new, proposal, course, before = freeze(rows, game, prior, issue, history, tally)
            continue
        if prior and prior.current[1:] != reply.current[1:]:
            history.clear()
        if issue.command == RESET:
            prior = reply
            continue
        scopes = ("all", game, f"action{issue.command[0]}")
        if not reply.aligned:
            for key in scopes:
                groups[key]["boundary"].update(unknown=1, offers=int(bool(course)))
            prior = reply
            continue
        size = len(prior.image)
        data = [reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size)]
        windows = path(prior.image, data, prior.width)
        frames = [np.frombuffer(buf, np.uint8).reshape(before.shape) for buf in data]
        history[str(issue.step)] = (issue.command, before, frames)
        actual = {(k, b) for k, (a, b) in enumerate(zip(prior.image, reply.image, strict=True)) if a != b}
        baseline, current = ordered(old, windows), ordered(new, windows)
        count = Counter()
        if course:
            g = new["generation"]
            metric = recount(before, frames, g["programs"]["heading"], frozen_layer(before, g), course)
            require(not baseline["claims"] and not current["claims"], "double score")
            current.update(claims=metric["writes"], hits=metric["hits"])
            count.update({k: metric[k] for k in
                          ("predicted", "actual", "known", "correct", "complete", "exact", "hits", "writes")})
            count.update(cases=1, closed=int(course["loop"] is not None), stopped=int(bool(metric["stopped"])),
                         width_times_height=size, unknown=size*len(data)-metric["known"])
            samples.append(dict(game=game, step=reply.step, command=issue.command,
                                sources=g["ordered"]["sources"], loop=course["loop"], duration=course["duration"],
                                native=new["registration"]["native"], changes=len(actual), **metric))
        for key in scopes:
            for name, counts in (("endpoint", score(actual, proposal, proposal)),
                                 ("before", baseline), ("after", current), ("course", count)):
                groups[key][name].update(counts)
        signature.update(encode([game, issue.step, sorted(proposal), baseline, current, count]).encode())
        prior = reply


def compare(source, previous, current, output):
    output.mkdir()
    groups = defaultdict(lambda: defaultdict(Counter))
    samples = []
    signature = sha256()
    tally = Counter()
    inputs = [source] if source.is_file() else sorted(source.glob("*.jsonl.gz"))
    require(inputs, "empty receipt collection")
    with gzip.open(previous) as a, gzip.open(current) as b:
        rows = (map(json.loads, a), map(json.loads, b))
        for stream in inputs:
            scan(stream, rows, tally, groups, samples, signature)
        require(all(next(r, None) is None for r in rows), "trailing tickets")
    result = dict(versions=[50, 52], groups=groups, category=tally, mapping=signature.hexdigest(),
                  prior=digest(previous), issued=digest(current), sources={p.name: digest(p) for p in inputs})
    (output/"scores.json").write_text(encode(result)+"\n")
    (output/"applications.jsonl").write_text("".join(encode(s)+"\n" for s in samples))
    print(encode(groups["all"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "previous", "current", "output"):
        parser.add_argument(key, type=Path)
    compare(**vars(parser.parse_args()))
