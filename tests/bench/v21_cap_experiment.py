"""Run the two native engines against a pinned set of real Public25 captures."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from v21_cap_report import audit

ROOT = Path(__file__).resolve().parents[2]
BENCH = Path(__file__).resolve().parent
EVIDENCE = ROOT/"docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence"


def validate_inputs():
    with (EVIDENCE/"native-cap/git-blobs.tsv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row["path"].startswith("interventions/"):
                continue
            data = (EVIDENCE/row["path"]).read_bytes()
            digest = hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()
            if len(data) != int(row["bytes"]) or digest != row["git_blob"]:
                raise ValueError("public capture mismatch " + row["path"])


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("julia", "gap", "gap-root", "historical", "output"):
        parser.add_argument("--"+argument, type=Path, required=True)
    args = parser.parse_args()
    validate_inputs()
    args.output.mkdir(parents=True, exist_ok=False)
    for name in ("third", "first", "second"):
        capture = EVIDENCE/name
        destination = args.output/name
        with tempfile.TemporaryFile() as source:
            subprocess.run([sys.executable, BENCH/"v21_cap_stream.py", capture], check=True, stdout=source)
            source.seek(0)
            subprocess.run([args.julia, "--startup-file=no", BENCH/"v21_cap_replay.jl",
                            args.historical, args.gap, args.gap_root, destination], check=True, stdin=source)
        audit(destination, capture, EVIDENCE/"third-same-prefix.json" if name == "third" else None)
        with (destination/"package.jsonl").open("w") as receipts:
            subprocess.run([args.julia, "--startup-file=no", "--project="+str(ROOT/"julia/TddESCat"),
                            BENCH/"v21_adjacent_receipts.jl", capture], check=True, stdout=receipts)
        package = json.loads((destination/"package.jsonl").read_text().splitlines()[-1])
        result = json.loads((destination/"report.json").read_text())["total"]
        expected = {**result["stages"]["complete"], "continuous":result["continuous"],
                    "nonempty":result["nonempty"], "changed":result["changed"]}
        if package["total"] != result["issued"] or package["totals"] != expected:
            raise ValueError("package and CAP replay disagree on " + name)
    print("Native CAP experiment and package replay finished")


if __name__ == "__main__":
    run()
