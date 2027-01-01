"""Native gate. Do not pass a proposed decoder, score or target to GAP."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess

from scripts.v22_failure_algebra import (Diagram, Failure, PRIMITIVES, closure,
    generalize, indices, instances, require, separate, total_maps)


def freeze(item):
    return tuple(map(freeze, item)) if isinstance(item, list) else item


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Gate:
    def __init__(self, process):
        self.process = process
        self.meter = Counter()
        self.trace = sha256()
        self.versions = self.receive()
        require(len(self.versions) == 4 and self.versions[0] == "ready", "no native startup")

    def receive(self):
        line = self.process.stdout.readline()
        require(line.endswith("\n"), "missing native result")
        self.trace.update(line.encode())
        return line.split()

    def call(self, *data):
        message = " ".join(map(str, data)) + "\n"
        self.trace.update(message.encode())
        self.process.stdin.write(message)
        self.process.stdin.flush()
        self.meter[data[0]] += 1
        return self.receive()

    def begin(self, table):
        self.table = table
        self.registers = {}
        reply = self.call("base", *(value + 1 for value in table.owners))
        require(reply == ["base", str(len(table.owners)), str(len(table.rows))], "bad base")

    def compute(self, term):
        if term not in self.registers:
            name, *parts = term
            if name == "slot":
                args = [index + 1 for index in indices(self.table.columns[parts[0]])]
            else:
                args = [self.compute(child)[0] for child in parts]
            result = self.call(name, *args)
            number = len(self.registers) + 1
            sort, expected = self.table.evaluate(term)
            require(result == [str(number), sort, str(expected)], "noncommuting set term")
            self.registers[term] = (number, int(result[2]))
        return self.registers[term]

    def section(self, term):
        number, mask = self.compute(term)
        result = self.call("total", number)
        require(result == ["total", *(str(index + 1) for index in indices(mask))],
                "wrong section")
        return tuple(self.table.values[int(code) - 1] for code in result[1:])


def verify_support(gate, pair, pattern, training):
    left, right = pair
    require(left["game"] != right["game"] and {left["game"], right["game"]} <= set(training)
            and set(left["frames"]).isdisjoint(right["frames"]), "overlapping instruction")
    terms = []
    for item in pair:
        original = Failure(**{key: freeze(value) for key, value in item["obligation"].items()})
        goals = tuple(item["goals"])
        require(goals[0] == original.decisions[0] and goals[1] != original.decisions[1]
                and all(goal in row for goal, row in zip(goals, original.rows, strict=True)),
                "not an execution failure")
        term = freeze(item["term"])
        require((item["size"], term) == separate(original), "unreproducible separation")
        for retired in ("image", "inverse"):
            require(separate(original, set(PRIMITIVES) - {retired}) is None,
                    "unexpected separation in reduced language")
        local = Diagram(original.rows)
        gate.begin(local)
        _, native = gate.compute(term)
        require(goals not in total_maps(local, closure(local, [])), "old proof contradicted")
        program = total_maps(local, closure(local, [(native, term)]))[goals]
        require(gate.section(program) == goals, "unrepaired training pair")
        terms.append(term)
    require(generalize(*terms) == pattern, "wrong method")


def compile_family(gate, diagram, patterns):
    gate.begin(diagram)
    candidates = []
    for pattern in patterns:
        for term in instances(pattern, diagram.width):
            _, native = gate.compute(term)
            candidates.append((native, term))
    relations = closure(diagram, candidates)
    maps = total_maps(diagram, relations)
    frozen = []
    for answer, program in maps.items():
        actual = gate.section(program)
        require(actual == answer, "wrong target graph")
        frozen.append(dict(program=program, output=actual))
    return dict(sets=len(relations), maps=frozen, signature=digest(sorted(maps)))


def certify(gate, reports):
    result = []
    for report in reports:
        support = set()
        patterns, reconstructed = [], []
        for learned in report["methods"]:
            pattern = freeze(learned["pattern"])
            pair, renewed = learned["parents"], learned["rebuild"]
            verify_support(gate, pair, pattern, report["training"])
            patterns.append(pattern)
            support.update(frame for item in pair for frame in item["frames"])
            if renewed:
                require({item["game"] for item in renewed}.isdisjoint(item["game"] for item in pair)
                        and all(support.isdisjoint(item["frames"]) for item in renewed),
                        "rebuild shares supporting evidence")
                verify_support(gate, renewed, pattern, report["training"])
                reconstructed.append(pattern)
        diagram = Diagram(product(range(3), repeat=3))
        old = compile_family(gate, diagram, [])
        generated = compile_family(gate, diagram, patterns)
        # The restored lineage starts from scratch without inheriting the old terms.
        rebuilt = compile_family(gate, diagram, reconstructed)
        result.append(dict(training=report["training"], report=digest(report), old=old,
                           generated=generated, rebuilt=rebuilt,
                           frames=sorted(support), restored=len(reconstructed)))
    return result


def native(gap, reports):
    checker = Path(__file__).with_suffix(".g").resolve()
    with subprocess.Popen([str(gap), "-A", "-q", "-b", "--quitonbreak", str(checker)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        try:
            gate = Gate(process)
            folds = certify(gate, reports)
            require(gate.call("done") == ["done"], "no terminal response")
            process.stdin.close()
            require(process.stdout.read() == "" and process.wait() == 0, "unsealed checker")
            return dict(folds=folds, meter=gate.meter, versions=gate.versions[1:],
                        trace=gate.trace.hexdigest())
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gap", type=Path)
    parser.add_argument("teaching", nargs=2, type=Path)
    args = parser.parse_args()
    print(json.dumps(native(args.gap.resolve(), [json.loads(item.read_text())
                                                for item in args.teaching]), sort_keys=True))
