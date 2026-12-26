"""Compare post-settlement factors and select the strongest shared witness."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from tests.bench.v21_unseen_protocol import BATCHES, HISTORY, JOINT, Issue, events, require


def catalogue(base):
    paths = []
    for name in BATCHES:
        directory = base / (JOINT if name == "joint" else HISTORY / name)
        group = sorted(directory.glob("*.jsonl.gz"))
        require(len(group) == 25, "incomplete input")
        paths.extend(group)
    return paths


def unpack(row, paths):
    source = paths[row["stream"]-1]
    require(source.name == row["game"]+".jsonl.gz", "wrong historical stream")
    prior = None
    for item in events(source):
        if isinstance(item, Issue):
            command = item.command
        elif item.step == row["step"]:
            require(item.aligned and list(command) == row["command"] and
                    row["dimensions"] == [item.height, item.width], "not a comparable public action")
            return dict(row, before=prior.image.hex(), after=item.image.hex())
        else:
            prior = item
    raise ValueError("missing witness")


def compare(rows, fields):
    index = defaultdict(list)
    for row in rows:
        values = [row[k] for k in fields]
        index[json.dumps(values, separators=(",", ":"))].append(row)
    shared = []
    witness = None
    count = 0
    for group in index.values():
        if len({v["game"] for v in group}) < 2:
            continue
        count += 1
        shared.extend(group)
        first = max(group, key=lambda v: v["common"])
        other = max((v for v in group if v["game"] != first["game"]), key=lambda v: v["common"])
        if witness is None or other["common"] > witness[1]["common"]:
            witness = first, other
    return dict(classes=count, pieces=len(shared), games=len({v["game"] for v in shared}),
                events=len({(v["stream"], v["step"]) for v in shared}),
                edits=sum(v["common"] for v in shared)), witness


def audit(data, source, output):
    paths = catalogue(source)
    rows = []
    with data.open() as file:
        for line in file:
            row = json.loads(line)
            require(row["common"] == 2*len(row["members"]) == row["total"]-row["residual"],
                    "incorrect expansion counts")
            rows.append(dict(row, button=row["command"][0]))
    result = {}
    cases = None
    for attrs in (("anchor", "palette", "button", "members", "shift"),
                  ("palette", "button", "members", "shift"), ("button", "members", "shift"),
                  ("members", "shift"), ("members",), ("shift",), ()):
        fields = ("dimensions", "binding", *attrs)
        totals, pair = compare(rows, fields)
        result["keep_"+"+".join(fields)] = totals
        if attrs == ("members", "shift"):
            cases = pair
    require(cases is not None, "missing shared relation")
    output.write_text(json.dumps([unpack(v, paths) for v in cases], sort_keys=True)+"\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "source", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.data, args.source, args.output), sort_keys=True))
