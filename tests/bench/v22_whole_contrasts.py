"""Read-only sensitivity check for an already frozen whole panel.

What was selected for service is distinct from the positive context
inside its source certificate. Neither this check nor the fixed answer
is a new proposal, trial, teaching event or control declaration.
"""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from tests.bench.v21_unseen_protocol import canonical, digest, require, save
from tests.bench.v22_whole_live import review, sha


def ink(image, site):
    require(type(site) is int and 1 <= site <= 4096, "bad role")
    row, col = divmod(site - 1, 64)
    return image[row][col]


def inspect(occurrence, paths, column):
    """Recompute only the named positions from the public pictures."""
    before, frames = occurrence
    require(column in (1, 2, 3) and frames and all(paths), "incomplete views")
    values = {}
    for k in set().union(*paths):
        x = ink(before, k)
        seen = set()
        for t, image in enumerate(frames, 1):
            y = ink(image, k)
            if y != x:
                seen.add((t, x, y)[column - 1])
            x = y
        values[k] = seen
    return [set.intersection(*(values[k] for k in path)) for path in paths]


def observations(left, right):
    return [bool(left), bool(right), bool(left & right)]


def reconcile(trial, receipt, old, current):
    """Inspect both signed examples, including self-pairs and failed guards."""
    proof = trial["proof"]
    before, new = current
    left, right = trial["paths"]
    third = proof["alt"]
    paths = left, right, third
    col = trial["column"]
    a, b, c = inspect(old, paths, col)
    actual = [sorted(s) for s in (a, b)]
    require(
        proof["outputs"] == actual
        and sorted(a & c) == proof["support"]
        and a & c
        and not a & b,
        "wrong signed contrast",
    )
    require(
        proof["cert"]["event"] == trial["sources"][0]
        and proof["cert"]["column"] == col,
        "changed designation",
    )
    require(
        trial["predicted"] == observations(a, b)
        and trial["abstracted"] == observations(a, c),
        "wrong source answer",
    )

    def same_prior(path):
        return all(ink(old[0], site) == ink(before, site) for site in path)

    require(same_prior(left) and same_prior(right), "outside commissioned inputs")
    x, y, z = inspect((before, new), paths, col)
    raw = [sorted(k) for k in (x, y, x & y)]
    require(
        receipt["actual"] == observations(x, y) and receipt["supports"] == raw,
        "wrong paid observation",
    )
    record = dict(
        column=col,
        source=trial["sources"][0],
        paths=[left, right],
        alternative=third,
        original=receipt["actual"],
        prediction=trial["predicted"],
        fixed_hit=receipt["actual"] == [True, True, False],
        original_hit=receipt["actual"] == trial["predicted"],
    )
    # Eligibility is defined solely by the two pre-action states and
    # the signatures of the already signed paths in the source.
    if set(left) == set(third):
        return dict(record, kind="self")
    if a == c:
        return dict(record, kind="alias")
    if not same_prior(third):
        return dict(record, kind="other_input")
    pair = [observations(x, y), observations(x, z)]
    hits = [pair[0] == observations(a, b), pair[1] == observations(a, c)]
    return dict(
        record,
        kind="distinct",
        witness=sorted(x & z),
        contrast=pair[1],
        contrast_hit=hits[1],
        both=all(hits),
        fixed=sum(q == [True, True, False] for q in pair),
        full=sum(hits),
        # An answer determined by slot alone is also a valid diagnostic.
        slot_hits=int(pair[0] == [True, True, False]) + int(pair[1] == [True, True, True]),
        overlap=[len(set(left) & set(k)) for k in (right, third)],
        members=all((x, y, z)),
    )


def measure(rows):
    c = Counter()
    sources = set()
    for r in rows:
        c["served"] += 1
        c["original_correct"] += r["original_hit"]
        c["fixed_correct"] += r["fixed_hit"]
        c[r["kind"]] += 1
        if r["kind"] == "distinct":
            sources.add(r["source"])
            c["shares_position_left_right"] += bool(r["overlap"][0])
            c["shares_position_left_alternative"] += bool(r["overlap"][1])
            c["slot_hits"] += r["slot_hits"]
            c["both_correct"] += r["both"]
            c["all_members"] += r["members"]
            c["positive_retained"] += r["contrast_hit"]
            c["source_answers"] += r["full"]
            c["fixed_answers"] += r["fixed"]
    require(
        c["served"] == sum(c[k] for k in ("self", "alias", "other_input", "distinct"))
        and c["both_correct"] <= c["all_members"] <= c["distinct"],
        "mixed contexts",
    )
    c["distinct_sources"] = len(sources)
    return dict(c)


def observations_for(source, game, rows):
    memory = {}
    with gzip.open(source / "public" / (game + ".jsonl.gz"), "rb") as f:
        for line in f:
            msg = json.loads(line)
            kind = msg["kind"]
            if kind == "anchor":
                memory.clear()
                before = msg["value"]["data"]["frame"][-1]
            elif kind == "receipt":
                frames = msg["value"]["data"]["frame"]
                sample = (before, frames)
                row = next(rows)
                require(
                    row["game"] == game
                    and msg["number"] == row["step"]
                    and row["identity"]
                    == sha(
                        [
                            bytes(v for line in before for v in line).hex(),
                            row["command"],
                        ]
                    ),
                    "moved pre-action input",
                )
                if row["counts"].get("observed"):
                    trial = row["trial"]
                    key, cmd, domain = memory[trial["sources"][0]]
                    require(
                        cmd == row["command"] and row["admission"]["served"],
                        "changed source action",
                    )
                    out = reconcile(trial, row["receipt"], domain, sample)
                    yield dict(
                        out,
                        game=game,
                        from_step=key,
                        step=row["step"],
                        command=cmd,
                        event=row["event"],
                        fresh=row["fresh"],
                        stage=trial["stage"],
                        binding=trial["binding"],
                    )
                if row["boundary"] == "continuous":
                    memory[row["event"]] = (row["step"], row["command"], sample)
                else:
                    memory.clear()
                before = frames[-1]


def run(source, index, output):
    output.mkdir(parents=True, exist_ok=False)
    verified = output / "replay"
    review(source, index, verified)
    meta = json.loads((verified / "report.json").read_bytes())
    stages = verified / "stages.jsonl.gz"
    require(meta["stages"] == digest(stages), "changed verified window")
    sessions = [
        json.loads(z) for z in (source / "progress.jsonl").read_bytes().splitlines()
    ]
    with gzip.open(stages, "rb") as stream:
        rows = (r for packet in map(json.loads, stream) for r in packet["rows"])
        data = [r for s in sessions for r in observations_for(source, s["game"], rows)]
        require(next(rows, None) is None, "unclaimed windows")
    summary = {}
    for key, label in (("all", "counts"), ("fresh", "new")):
        counts = measure([r for r in data if key == "all" or r["fresh"]])
        old = meta[label]
        require(
            counts.get("served", 0) == old.get("observed", 0)
            and counts.get("original_correct", 0) == old.get("correct", 0),
            "changed service denominator",
        )
        summary[key] = counts
    target = output / "paid.jsonl"
    target.write_bytes(b"".join(canonical(entry) + b"\n" for entry in data))
    result = dict(
        seal=meta["seal"],
        study="post_hoc_signed_context_check",
        control=False,
        grants=0,
        rows=digest(target),
        summary=summary,
    )
    save(output / "report.json", result)
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("source", "index", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.source, args.index, args.output)
