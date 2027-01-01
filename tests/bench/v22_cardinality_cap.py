"""Cross-check the position witnesses on both sides of every observed edit.

Run after v22_row_cardinality. Only identical tables of (site, old, new)
can share a native certificate. The rank comparison is a size check; it
does not discover an actual motion or provide any execution permission.
"""

import argparse
from collections import Counter, defaultdict
import gzip
from pathlib import Path
import subprocess
import json

from tests.bench import v22_blind_review as b
from tests.bench.v21_unseen_protocol import require, canonical, digest, save


def inputs(folder, review, registry):
    spec, logs = b.registered(folder)
    reference = b.read(review / "report.json")
    source = review / "counts.jsonl.gz"
    require(
        reference["seal"] == b.sha(spec) and reference["data"] == digest(source),
        "different reviewed version",
    )
    ids = []
    event = 0
    summary = Counter()
    with gzip.open(source, "rb") as stream:
        for slot, entry in enumerate(logs):
            game = entry["game"]
            file = folder / "public" / (game + ".jsonl.gz")
            require(digest(file) == entry["raw"], "mutated public delivery")
            for n, prior, reply, offer, _ in b.replay(file, spec, slot, event):
                event += 1
                if not reply.aligned:
                    continue
                r = json.loads(next(stream))
                require(
                    (r["game"], r["step"], r["event"], r["command"])
                    == (game, n, event, offer["dispatch"]["command"])
                    and r["input"] == b.previous(prior, r["command"]),
                    "changed audited occurrence",
                )
                old, new = prior.image, reply.image
                edits = tuple(
                    (i, x, y)
                    for i, (x, y) in enumerate(zip(old, new, strict=True), 1)
                    if x != y
                )
                a, c = Counter(old), Counter(new)
                require(
                    r["changed"] == len(edits)
                    and r["deficit"] == sum((c - a).values())
                    and r["added_labels"] == sorted(set(c) - set(a))
                    and r["lost_labels"] == sorted(set(a) - set(c)),
                    "different carrier",
                )
                require(
                    sorted(
                        (int(t["label"]), t["before"], t["after"]) for t in r["roles"]
                    )
                    == sorted((k, count, c[k]) for k, count in a.items()),
                    "unmatched role",
                )
                for e in r["first"]:
                    label = int(e["label"])
                    for side, col in (("removed", 1), ("added", 2)):
                        require(
                            e[side]
                            == [
                                list(divmod(m[0] - 1, 64))
                                for m in edits
                                if m[col] == label
                            ],
                            "different first witness",
                        )
                key = registry.setdefault(edits, len(registry) + 1)
                ids.append((event, key))
                summary.update(events=1, changed_cells=len(edits), deficit=r["deficit"])
        require(
            not stream.read(1)
            and all(reference["all"][k] == n for k, n in summary.items()),
            "missing charge",
        )
    return dict(
        seal=reference["seal"], data=reference["data"], instances=ids, summary=summary
    )


def certificate(idx, edits, reply):
    # Evaluate the signed membership at each actual pixel. Check every
    # element and orientation, even when the marginal counts agree.
    lost, gained = defaultdict(list), defaultdict(list)
    for site, x, y in edits:
        lost[x].append(site)
        gained[y].append(site)
    labels = sorted(lost.keys() | gained.keys())
    expected = ["row", str(idx), str(len(labels))]
    for k in labels:
        a, b = lost[k], gained[k]
        expected.extend(map(str, (k, len(a), len(b), int(len(a) == len(b)), *a, *b)))
    require(reply.split() == expected, "noncommuting or incomplete membership")
    return dict(
        key=idx,
        edits=edits,
        answer=reply,
        roles=len(labels),
        balanced=all(len(lost[k]) == len(gained[k]) for k in labels),
        deficit=sum(max(0, len(gained[k]) - len(lost[k])) for k in labels),
    )


def check(gap, sources, output):
    require(len(sources) > 0 and len(sources) % 2 == 0, "need a run and its review")
    output.mkdir(parents=True, exist_ok=False)
    registry = {}
    batches = [
        inputs(f, r, registry) for f, r in zip(sources[::2], sources[1::2], strict=True)
    ]
    require(len({r["seal"] for r in batches}) == len(batches), "repeated batch")
    script = Path(__file__).with_name("v22_row_cardinality.g")
    table = "".join(
        " ".join([str(i), *(str(v) for row in edits for v in row)]) + "\n"
        for edits, i in registry.items()
    )
    print(
        "native tables",
        len(registry),
        "cover",
        sum(len(q["instances"]) for q in batches),
        flush=True,
    )
    run = subprocess.run(
        [gap, "-A", "-q", "-b", "--quitonbreak", script],
        text=True,
        input=table,
        check=True,
        stdout=subprocess.PIPE,
    )
    reply = run.stdout.splitlines()
    versions = reply.pop(0).split()
    require(len(versions) == 4 and versions[0] == "native", "missing native header")
    records = output / "certificates.jsonl.gz"
    costs = {}
    with gzip.open(records, "xb") as stream:
        for (edits, i), line in zip(registry.items(), reply, strict=True):
            cert = certificate(i, edits, line)
            costs[i] = cert["deficit"]
            stream.write(canonical(cert) + b"\n")
    for q in batches:
        require(
            sum(costs[i] for _, i in q["instances"]) == q["summary"]["deficit"],
            "wrong unfolded deficit",
        )
    save(
        output / "report.json",
        dict(
            versions=versions[1:],
            worker=digest(script),
            data=digest(records),
            tables=len(registry),
            batches=batches,
            control=False,
        ),
    )
    print(*versions, [dict(row["summary"]) for row in batches])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gap", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    check(**vars(parser.parse_args()))
