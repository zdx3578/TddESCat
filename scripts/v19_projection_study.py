"""Induce reader transformations from frozen chains, without replaying a game."""
import argparse
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v14_public_prefix import public_blob, read_public_file
from tddesc_tools.projection_learning import Problem, ReaderProgram, digest, publish, validate
from tddesc_tools.review_catalog import ReviewCatalog


def roots(public, through=None):
    header = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])
    ref = through or header["manifest"]
    seen = set()
    while ref:
        if ref in seen:
            raise ValueError("Cyclic evidence")
        seen.add(ref)
        manifest = json.loads(public_blob(public, ref))
        yield ref, manifest
        ref = manifest["parent"]


def read_problem(public, family, through=None):
    # An ancestor is an original receipt, never the game name or a method
    # suggestion. Every manifest is an independent reader, not a new trial.
    xs, ys, events = [], [], set()
    def evaluate(key):
        raw = public_blob(public, key)
        if family == "response_size":
            return len(raw)
        if family == "type_count":
            return len(json.loads(raw))
        if family == "response_fields":
            return tuple(sorted(json.loads(raw)))
        raise ValueError("Unknown observation")
    for ref, root in roots(public, through):
        event = root["event"]
        events.add(event)
        source = root["graph"]["types"] if family == "type_count" else root["response"]
        xs.append((source, len(xs), ref))
        ys.append((evaluate(source), len(ys), ref))
    return Problem(family, frozenset(events), tuple(xs), tuple(ys), (0,)), evaluate


def reproduce(rule, sample):
    p, evaluate = sample
    start = perf_counter_ns()
    normal = tuple((evaluate(ref), i, owner) for ref, i, owner in p.inputs)
    normal_ns = perf_counter_ns()-start
    start = perf_counter_ns()
    runtime = ReaderProgram(rule)
    answer = tuple(runtime.apply(p.inputs, evaluate, generation=p.family))
    if normal != p.answers or answer != normal:
        raise ValueError("Changed value, order or evidence identity")
    return dict(version=runtime.version, original_ns=normal_ns, transformed_ns=perf_counter_ns()-start,
                statistics=dict(runtime.stats), output=digest(answer), original_calls=len(normal))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--train", type=Path, nargs=2)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--head")
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--result", type=Path, required=True)
    a = parser.parse_args()
    if a.train and a.selection and not a.holdout:
        samples = [read_problem(p, f)[0] for p, f in zip(a.train, ("response_size", "type_count"), strict=True)]
        candidate = ReviewCatalog().request("partition_refinement", problems=samples)
        independent = read_problem(a.selection, "response_fields", a.head)
        check = validate(candidate, independent[0])
        program = publish(candidate, check)
        with a.archive.open("x") as file:
            json.dump(program, file, indent=2)
            file.write("\n")
    elif a.holdout and not a.train and not a.selection:
        program = json.loads(a.archive.read_text())
        independent = read_problem(a.holdout, "type_count", a.head)
        if not independent[0].ancestors.isdisjoint(program["selection"]["ancestors"]):
            raise ValueError("Holdout leaked into method selection")
        check = validate(program["rule"], independent[0])
    else:
        parser.error("Separate fitting from held-out evaluation")
    result = dict(verification=check, measurements=reproduce(program, independent))
    a.result.write_text(json.dumps(result, indent=2)+"\n")
    print(result["measurements"])


if __name__ == "__main__":
    main()
