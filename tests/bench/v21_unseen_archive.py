"""Recount a sealed real run at a different path without invoking engines or opening an SDK."""

from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import gzip
import json
import tarfile

from tests.bench.v21_unseen_audit import metadata, recount_panel
from tests.bench.v21_unseen_protocol import canonical, digest, require


def compare_rows(first, second):
    with gzip.open(first) as a, gzip.open(second) as b:
        for line, expected in zip(a, b, strict=True):
            require(line == expected, "altered step or scope")


def extract(frozen, dest):
    with tarfile.open(frozen, mode="r|xz") as archive:
        for member in archive:
            require(member.isdir() or member.isreg(), "link or device in capture")
            target = dest / member.name
            require(not target.exists(), "duplicate capture entry")
            archive.extract(member, dest, filter="data")


def verify(root, seal, archive_sha, dest):
    require(digest(root / "registered.json") == seal, "changed registration")
    record = json.loads((root / "registered.json").read_bytes())
    frozen = root / "frozen.tar.xz"
    require(digest(frozen) == archive_sha, "changed source archive")
    extract(frozen, dest)
    for key, filename in [("known", "known.bin"), ("rules", "rules.jsonl")]:
        require(digest(dest / filename) == record[key], "changed development bank")
    folder = dest / "live"
    launch = json.loads((folder / "attempt.json").read_bytes())["launch"]
    original = Path(launch["injected"][-1]).parent
    job, end, inputs = metadata(dest, record, seal, folder, archived_launch=original)
    require(job["mode"] == "fresh" and job["batch"] is None, "not a fresh capture")
    coverage, rebuilt, scopes, complete, rows = recount_panel(
        dest, record, folder, dest / "review", job, end, inputs)
    review = root / "review"
    saved = json.loads((review / "unseen.json").read_bytes())
    require(complete and saved["budget_complete"] and saved["seal"] == seal and
            saved["mode"] == "fresh" and saved["batch"] is None, "wrong trial")
    require(canonical(coverage) == canonical(saved["coverage"]) and
            canonical(rebuilt) == canonical(saved["reconstruction"]), "wrong coverage")
    require(canonical(scopes) == canonical(saved["scopes"]), "changed scope metrics")
    require(digest(review / "audit.jsonl.gz") == saved["rows"], "wrong step ledger")
    compare_rows(rows, review / "audit.jsonl.gz")
    for arm in job["arms"]:
        score = review / arm / "review.json"
        require(digest(score) == saved["archived_scorer"][arm], "changed external score")
        independent = json.loads(score.read_bytes())["methods"]["generated"]
        for key, value in scopes["all"]["methods"][arm].items():
            if key in independent:
                require(value == independent[key], "external score disagreement")
    return coverage


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("seal")
    parser.add_argument("archive_sha")
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        print(verify(args.root, args.seal, args.archive_sha, Path(work)))
