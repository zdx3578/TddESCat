"""Compile native training diagrams into the versioned target-side command vocabulary."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from scripts.v21_rebound_actions import Rebound
from tests.bench.v21_rebound_compile import compile_all
from tests.bench.v21_rebound_control import tables
from tests.bench.v21_rebound_protect import protect

OPEN = "*"


def label(family):
    return sha256(family.encode()).hexdigest()


def build(actions, guards):
    """Identifiers serve only to exclude suppliers. Remove all instance bindings."""
    folds = {}
    require(set(actions["folds"]) == set(guards["folds"]) and OPEN in actions["folds"],
            "training fold missing")
    for family, graph in actions["folds"].items():
        source = guards["folds"][family]
        approved = Rebound(family, graph["programs"], source["guards"])
        programs = []
        for key, p in sorted(approved.proofs.items()):
            a, b = key
            suppliers = sorted({label(g.split("-")[0]) for _, g, _ in p["sources"]})
            programs.append(dict(ports=[a, b], power=approved.table[key], proof=p["id"], suppliers=suppliers))
        tests = []
        for g in approved.guards:
            require(set(g["when"]) == {"experienced"} and type(g["when"]["experienced"]) is bool,
                    "runtime cannot read this learned predicate")
            suppliers = sorted({label(x.split("-")[0]) for _, x, _ in g["witnesses"]})
            tests.append(dict(when=g["when"], proof=g["proof"], suppliers=suppliers))
        require(len(tests) == 1 and not tests[0]["when"]["experienced"],
                "guard requires a new runtime counterexample model")
        policy = dict(operators=programs, projection=graph["proof"], guard=tests[0],
                      experiments=source["provenance"])
        folds[OPEN if family == OPEN else label(family)] = dict(policy, digest=identify(policy))
    return dict(version=1, actions=identify(actions), guards=identify(guards), exclusions=folds)


def learn(directory, output, gap, roots):
    output.mkdir()
    theory = output/"programs.json"
    route = output/"predicates.json"
    # The unrestricted supplier set is for games that were never present
    # in training. No target family can consume this fallback.
    compile_all(directory/"course80", theory, gap, roots, extra_families=(OPEN,))
    protect(directory/"gaps80", theory, route, gap, roots)
    actions, guards = tables(theory, route)
    practice, chosen = tables(directory/"cap80.json", directory/"protect82-conditions.json")
    for k in practice["folds"]:
        require(practice["folds"][k] == actions["folds"][k] and chosen["folds"][k] == guards["folds"][k],
                "unseen fold changed a held-out prediction")
    library = build(actions, guards)
    (output/"TransportLibrary.json").write_text(encode(library)+"\n")
    print(json.dumps(dict(policies=len(library["exclusions"]), signature=identify(library))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("roots")
    args = parser.parse_args()
    learn(args.directory, args.output, args.gap, args.roots)
