"""Reconstruct additional read-separation problems from closed, independent trials."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/"python/src"),
                    str(Path(__file__).resolve().parents[2])]

from scripts.v22_forks import Issue, normalize, timeline, validate_reply
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import Observation, canonical, cells, consume, pair_table, problem


def cuts(public, identity, counts, final):
    prior = previous = before = None
    rows, cut = [], 0
    history = timeline(public, identity)
    last = history[-1]
    require(last["step"] == 50 and digest([last["prefix"], last["action"], last["response"]]) == final,
            "unsealed trial")
    for event in history:
        step, command = event["step"], event["action"]
        issue = Issue(step, command, {})
        header, frames = normalize(dict(event["response"], game_id=identity), list(command), identity)
        prior = validate_reply(dict(header, frame=frames), issue, prior)
        end = cells(frames[-1])
        if not prior.aligned or command[0] in (0, 7):
            if len(rows) > cut:
                yield tuple(rows)
            previous = None
            rows, cut = [], 0
        else:
            counts["aligned"] += 1
            if previous is not None:
                changes = tuple((i, a, b) for i, (a, b) in enumerate(zip(before, end, strict=True)) if a != b)
                rows.append(Observation(step, (command[0], previous), before, changes))
            previous = command[0]
            if step % 5 == 0 and len(rows) > cut:
                yield tuple(rows)
                cut = len(rows)
        before = end
    if len(rows) > cut:
        yield tuple(rows)


def extract(directory):
    manifest = json.loads((directory/"subset.json").read_bytes())
    completed = {row["game"] for row in json.loads((directory/"result.json").read_bytes())["rows"]
                 if row["status"] == "audited" and "receipts" in row}
    require(set(manifest["games"]) == completed and len(completed) == 4, "missing paid trial")
    data = {}
    # Preallocate two disjoint panels by capture identity, before opening
    # any request. No harvesting the faster questions from either panel.
    for game in sorted(completed, key=digest):
        public = directory/"captures"/game/game/"public"
        counts, cases = Counter(), []
        metadata = json.loads((directory/"checks"/game/"status.json").read_bytes())
        receipt = metadata["receipts"]
        require(metadata["commit"] == manifest["launch"]["commit"] and metadata["status"] == "audited"
                and metadata["budget"] == receipt["actions"] == 50 and receipt["game"] == game,
                "different completed budget")
        for rows in cuts(public, game, counts, receipt["last_prefix"]):
            counts["cuts"] += 1
            group = canonical(row.commands for row in rows)
            answer = canonical(row.answer for row in rows)
            while True:
                q, _ = problem(group, answer, rows)
                if q is None:
                    break
                gains = [a-b-c+d for a, b, c, d in pair_table(group, q["columns"], answer)]
                projected = [gains[i-1] for i in q["origin"]]
                cols = q["columns"]
                # The live producer returns immediately on one real class.
                # Keep that result for the next refinement regardless.
                body = [[len(projected)], group, answer, [len(cols)], [x for col in cols for x in col], q["origin"]]
                group, use = consume(q, projected)
                if len(cols) == 1:
                    counts["trivial"] += 1
                    continue
                top = max(gains)
                value = [len(cols), 2*len(cols)+2, top, *[i for i, g in enumerate(projected, 1) if g == top]]
                cases.append(dict(step=rows[-1].step, question=body, result=value, support=[r.step for r in rows],
                                  question_digest=digest(q), consumer=digest(use)))
        data[game] = dict(counts=counts, cases=cases, source=receipt["last_prefix"],
                          commitments=receipt["commitments"])
    return dict(source=manifest["launch"]["commit"], data=data)


if __name__ == "__main__":
    report = extract(Path(sys.argv[1]))
    with Path(sys.argv[2]).open("xb") as stream:
        stream.write(gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0))
    print(report["source"], digest(report))
    for game, row in report["data"].items():
        print(game, row["counts"], len(row["cases"]))
