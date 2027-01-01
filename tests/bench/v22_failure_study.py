"""Fresh-process reproduction of the stronger removal test and observed-source audit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.v22_failure_algebra import require
from tests.bench.v22_failure_sets import digest


def fresh(folder, name, module, *arguments):
    output = folder / (name + ".json")
    with output.open("xb") as sink:
        subprocess.run([sys.executable, "-B", "-m", "tests.bench.v22_failure_" + module,
                        *map(str, arguments)], stdout=sink, check=True)
    return output, json.loads(output.read_text(encoding="utf-8"))


def run(index, root, gap):
    with TemporaryDirectory() as location:
        folder = Path(location)
        material = [fresh(folder, "teach" + str(fold), "reduce", index, root, fold)
                    for fold in range(2)]
        output, verified = fresh(folder, "verified", "confirm", index, root, gap,
                                 *(path for path, report in material))
        for (_, report), fold in zip(material, verified["native"]["folds"], strict=True):
            require(fold["report"] == digest(report), "crossed instruction roots")
        _, decoding = fresh(folder, "decoding", "decoding", output)
        _, sources = fresh(folder, "locations", "sources", index, root)
        counts = verified["report"]["totals"]["all"]
        missing = counts["ceiling"]
        require(missing["outside_cells"] == sources["all"]["cells"] and
                missing["both"] + missing["missing_value"] == sources["all"]["frames"],
                "incompatible public receipts")
        require(sum(value for key, value in sources["all"].items()
                    if key.startswith("alternatives/")) == missing["outside_cells"],
                "source multiplicity error")
        return dict(index=sha256(index.read_bytes()).hexdigest(),
                    teaching=[report for _, report in material], verified=verified,
                    decoding=decoding, sources=sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.index.resolve(), args.root.resolve(), args.gap.resolve()),
                     sort_keys=True))
