"""Replay the ordinary control withdrawal fixture from its original proof records."""

import hashlib
from pathlib import Path
import sys

from tests.bench.v14_evidence_process import read, withdraw


def main(directory):
    fixture = read(directory / "support-fixture.json")
    refuted = {(event, tuple(claim)) for event, claim in fixture["refuted"]}
    adopted = {(event, tuple(claim)) for event, claim in fixture["adopted"]}
    records = list((directory / "learning" / "operations").glob("*.json"))
    assert len(records) == 2
    for path in records:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == path.stem
        record = read(path)
        assert record["family"] == "relation_contract" and record["operation"] == "withdraw"
        result = withdraw(record["body"], fixture["sequences"], record["cutoff"], refuted, adopted)
        assert result["selective"] and result["confirmed_refutation"] and result["next_control"]


if __name__ == "__main__":
    main(Path(sys.argv[1]))
