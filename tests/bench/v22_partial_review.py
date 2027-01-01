"""Check one-hole outputs independently and pair them with the first experiment."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
from scripts.v22_answer_balance import Balance
from tests.bench.v22_relation_replay import BATCHES, ROOT, digest, pack, require
from tests.bench.v22_relation_certificates import checked


def encode(row, active=False):
    proposal = row["active"] if active else row
    require(proposal["choices"][-1] == "unobserved", "missing outside case")
    numbering = {tuple(point): i + 1 for i, point in enumerate(proposal["choices"][:-1])}
    def address(point):
        return numbering[tuple(point)]
    def rename(edges):
        return [[address(a), address(b)] for a, b in edges]
    comparisons = []
    for edges, laws in row["peers"]:
        selected = []
        for first, second, support in laws:
            if active:
                # Independent witness test on public traversals, without scores.
                unchanged = set(first + second)
                for point in support:
                    for path in (first, second):
                        value = point
                        for leg in path:
                            nxt = next(t for s, t in (row["prior"], edges)[leg] if s == value)
                            if value != nxt:
                                unchanged.discard(leg)
                            value = nxt
                if unchanged:
                    continue
            selected.append([first, second, [address(point) for point in support]])
        if selected:
            comparisons.append([rename(edges), selected])
    return pack([rename(row["prior"]), address(row["point"]), len(numbering) + 1, comparisons])


def identifier(row):
    return (row["batch"], row["event"], row["game"], tuple(row["command"]), row["frame"], row["color"])


def assess(folder, gap):
    all_cases, records, seen, attempts = {}, [], set(), Counter()
    active = digest(Path(__file__).with_name("v22_partial_relations.py").read_bytes())
    for batch in BATCHES:
        checked(folder, batch)
        summary = json.loads((folder / (batch + ".partial.json")).read_bytes())
        path = folder / (batch + ".partial")
        require(digest(path.read_bytes()) == summary["ledger"] and active == summary["program"], "changed replay")
        attempts.update(summary["stats"])
        tags = set()
        for game, step, frame, command, side in json.loads((folder / (batch + ".calls")).read_bytes()):
            key = (game, frame, tuple(command))
            if key not in seen:
                tags.add((game, step, frame, tuple(command)))
                seen.add(key)
        for row in map(json.loads, path.read_text().splitlines()):
            require(all(source < row["event"] for source in row["sources"]), "invalid roots")
            key = encode(row)
            stored = all_cases.setdefault(key, row["feasible"])
            require(stored == row["feasible"], "incompatible point renaming")
            second = encode(row, active=True)
            other = all_cases.setdefault(second, row["active"]["feasible"])
            require(other == row["active"]["feasible"], "inconsistent active witness")
            if (row["game"], row["event"], row["frame"], tuple(row["command"])) in tags:
                records.append((key, second, row))
            if row["arm"] == "contrast":
                attempts["extra_opportunities"] += 1
    script = folder / "partial.g"
    with script.open("x") as stream:
        stream.write('Read("tests/gap/v22_partial_relations.g");;\n')
        for index, item in enumerate(all_cases):
            stream.write(f"CheckPartial({index},{item[1:-1]});;\n")
        stream.write('Print("CERTIFIED\\n");QUIT;\n')
    log = folder / "partial.log"
    with log.open("xb") as stream:
        call = subprocess.run([str(gap.resolve()), "-A", "-b", "-q", "--quitonbreak", str(script.resolve())],
                              cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    lines = log.read_text().splitlines()
    require(not call.returncode and lines[-1] == "CERTIFIED", "see partial.log")
    results = [json.loads(line[8:]) for line in lines if line.startswith("PARTIAL ")]
    require(len(results) == len(all_cases), "request missing")
    for index, (case, answers) in enumerate(all_cases.items()):
        require(results[index] == [index, answers], "different equalizer")
    verified = {key: result[1] for key, result in zip(all_cases, results, strict=True)}
    checklist = {identifier(row): row for row in map(json.loads, (folder / "challenges.jsonl").read_text().splitlines())}
    tables = defaultdict(Balance)
    outcomes = Counter()
    independent = set()
    for key, second, row in records:
        available = verified[key]
        answer = row["choices"][available[0]] if len(available) == 1 else None
        if answer == "unobserved":
            answer = None
        require(answer == row["answer"], "answer not derived from the equalizer")
        other = verified[second]
        active_answer = row["active"]["choices"][other[0]] if len(other) == 1 else None
        if active_answer == "unobserved":
            active_answer = None
        require(active_answer == row["active"]["answer"], "changed active answer")
        if row["multiple"]:
            witness = checklist.pop(identifier(row))
            require(witness["scores"]["forced"] == answer and witness["actual"] == row["actual"],
                    "frozen challenge does not match earlier prediction")
        degree = "varying" if row["multiple"] else "single"
        if active_answer is not None:
            independent.add((degree + "/active", row["batch"], row["game"], row["event"], row["arm"]))
        if answer is not None:
            outcomes[degree + "_events"] += 1
            independent.add((degree, row["batch"], row["game"], row["event"], row["arm"]))
        for label in ["all", degree, row["batch"]+"/"+degree, row["arm"]+"/"+degree]:
            tables[label + "/active"].record(row["game"], row["last"], active_answer, row["actual"])
            tables[label + "/revision"].record(row["game"], answer, active_answer, row["actual"])
            if active_answer is not None:
                tables[label + "/active_paired"].record(row["game"], row["last"], active_answer, row["actual"])
            tables[label].record(row["game"], row["last"], answer, row["actual"])
            if answer is not None:
                tables[label + "/paired"].record(row["game"], row["last"], answer, row["actual"])
    require(not checklist, "missed initial challenge")
    report = dict(attempts=attempts, requests=len(all_cases), distinct_action_steps=Counter(r[0] for r in independent),
                  certificate=digest(script.read_bytes()), native=digest(log.read_bytes()),
                  results={label: table.summarize() for label, table in tables.items()})
    with (folder / "partial-results.json").open("x") as stream:
        print(pack(report), file=stream)
    print(pack({name: report[name] for name in report if name != "results"}))
    for name in ("varying", "varying/active", "varying/active_paired", "varying/revision", "single/active"):
        print(name, report["results"][name]["all"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("gap", type=Path)
    options = parser.parse_args()
    assess(options.folder, options.gap)
