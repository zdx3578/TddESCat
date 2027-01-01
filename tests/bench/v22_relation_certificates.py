"""Export only pre-receipt structural requests, recompute with native GAP CAP, compare decisions."""
import argparse
import json
import subprocess
from pathlib import Path

from tests.bench.v22_relation_replay import BATCHES, ROOT, digest, pack, require


def checked(folder, batch):
    info = json.loads((folder / (batch + ".json")).read_bytes())
    for name, expected in info["implementation"].items():
        require(digest(Path(__file__).with_name(name).read_bytes()) == expected, "different program")
    for suffix, key in ((".jsonl", "events"), (".calls", "calls")):
        require(digest((folder / (batch + suffix)).read_bytes()) == info[key], "modified ledger")
    return info


def request(data, point):
    return [data["edges"], point, data["programs"], data["graph"],
            [[item["edges"], item["graphs"], item["laws"]]
             for item in data["comparison"]["witnesses"]]]


def export(folder):
    cases = {}
    counts = {}
    for batch in BATCHES:
        checked(folder, batch)
        counts[batch] = 0
        with (folder / (batch + ".jsonl")).open() as stream:
            for row in map(json.loads, stream):
                if not row.get("multiple"):
                    continue
                for item in [row] + ([row["masked"]] if "masked" in row else []):
                    require(all(parent < row["event"] for parent in item["sources"]), "future origin")
                    for peer in item["comparison"]["witnesses"]:
                        require(peer["command"] != row["command"] and
                                all(parent < row["event"] for parent in peer["sources"]), "peer leak")
                    key = pack(request(item, row["point"]))
                    answer = item["comparison"]["value"]
                    expected = [item["answer"] or [], answer or []]
                    require(cases.setdefault(key, expected) == expected, "ambiguous certificate")
                    counts[batch] += 1
    return cases, counts


def certify(folder, gap):
    cases, counts = export(folder)
    program = ROOT / "tests/gap/v22_relation_induction.g"
    runner = folder / "relations.g"
    with runner.open("x") as output:
        output.write('Read("tests/gap/v22_relation_induction.g");;\n')
        for index, question in enumerate(cases):
            output.write(f"CertifyRelation({index},{question});;\n")
        output.write('Print("FINISHED ",relationChecks,"\\n");QUIT;\n')
    log = folder / "native.log"
    with log.open("xb") as writer:
        status = subprocess.run([str(gap.resolve()), "-A", "-q", "-b", "--quitonbreak", str(runner.resolve())],
                                cwd=ROOT, stdout=writer, stderr=subprocess.STDOUT, check=False)
    lines = log.read_text().splitlines()
    require(status.returncode == 0 and lines and lines[-1].startswith("FINISHED "), "native run failed: see native.log")
    replies = [json.loads(line[6:]) for line in lines if line.startswith("REPLY ")]
    require(len(replies) == len(cases), "incomplete reply set")
    for index, expected in enumerate(cases.values()):
        require(replies[index] == [index, *expected], "native decision mismatch at " + str(index))
    proof = dict(requests=counts, distinct=len(cases), program=digest(program.read_bytes()),
                 source=digest(runner.read_bytes()), results=digest(log.read_bytes()), completed=lines[-1])
    with (folder / "native.json").open("x") as output:
        print(pack(proof), file=output)
    print(pack(proof))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("gap", type=Path)
    options = parser.parse_args()
    certify(options.folder, options.gap)
