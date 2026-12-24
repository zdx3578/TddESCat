"""Reconcile every issued action with the pre-existing public benchmark ledger."""
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import sys

REFERENCE = Path(__file__).resolve().parents[2] / (
    "docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/native-cap/parameter"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit(directory, batch):
    reference = REFERENCE / batch
    require((directory / "conflicts.tsv").read_bytes() == (reference / "conflicts.tsv").read_bytes(),
            "Native solver's distinctions changed")
    totals = Counter()
    per_action = defaultdict(Counter)
    gains = Counter()
    with gzip.open(reference / "prefixes.tsv.gz", "rt") as archive, gzip.open(
            directory / "sequence.tsv.gz", "rt") as report:
        records = iter(csv.DictReader(report, delimiter="\t"))
        for old in csv.DictReader(archive, delimiter="\t"):
            totals["issued"] += 1
            if old["continuous"] == "0":
                totals["boundary"] += 1
                continue
            row = next(records)
            require(all(old[field] == row[field] for field in
                        ("capture", "step", "action", "column", "row", "changed")), "different prefix")
            require(all(old["complete_" + field] == row["old_" + field] for field in
                        ("exact", "hits", "wrong", "covered")), "baseline mismatch")
            fields = {key: int(value) for key, value in row.items()
                      if key not in ("capture", "step", "action", "column", "row")}
            require(fields["hits"] == fields["old_hits"] + fields["added_hits"] - fields["removed_hits"]
                    and fields["wrong"] == fields["old_wrong"] + fields["added"] - fields["added_hits"]
                    - fields["removed"] + fields["removed_hits"], "writes do not reconcile")
            require(row["action"] != "7", "undo reached training")
            count = Counter(fields)
            count.update(continuous=1, nonempty=int(fields["changed"] > 0),
                         missed=fields["changed"] - fields["hits"],
                         old_missed=fields["changed"] - fields["old_hits"],
                         control_steps=int(fields["control_removed"] > 0))
            if fields["changed"]:
                won = fields["exact"] > fields["old_exact"]
                lost = fields["exact"] < fields["old_exact"]
                count.update(old_full=fields["old_exact"], full=fields["exact"],
                             gained=int(won), lost=int(lost),
                             gain_one_or_two_gaps=int(won and 1 <= count["old_missed"] <= 2),
                             loss_at_most_two_wrong=int(lost and fields["wrong"] <= 2))
                gains[row["capture"]] += int(won) - int(lost)
            totals.update(count)
            per_action[row["action"]].update(count)
        require(next(records, None) is None and totals["issued"] == 7500, "coverage")
    require(totals["full"] == totals["old_full"] + totals["gained"] - totals["lost"], "full count")
    return dict(totals=totals, actions=per_action,
                improved_games=sum(value > 0 for value in gains.values()),
                regressed_games=sum(value < 0 for value in gains.values()))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    result = {batch: audit(root / batch, batch) for batch in ("first", "second", "third")}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
