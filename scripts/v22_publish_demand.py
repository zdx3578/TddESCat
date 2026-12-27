"""Rebuild demand slicing and both levels of independent cost receipts."""
from pathlib import Path
import json
import sys

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]),
                    str(Path(__file__).resolve().parents[1]/"python/src")]

from scripts.v22_operational import digest, require
from scripts.v22_publish_pairs import QUESTIONS, cost_receipts, proof as pair_proof
from tests.bench.v22_demand_audit import (
    PACKAGE, PARENT, ROUNDS, ROOT, STAGES, TRANSFER, batches, question_text, schedule,
)


def derive(parent):
    raw, *gates = [list(map(int, line.split())) for line in parent.splitlines()]
    require(len(gates) == 3 and raw and len(raw) > 3*raw[0]+1, "absent pair method")
    size = raw[0]
    dag = {i: raw[3*i-2:3*i+1] for i in range(1, size+1)}
    count, *terms = raw[3*size+1:]
    signs, masks = terms[:count], terms[count:2*count]
    # Holding the anchor constant leaves a relation on the other two
    # coordinates. Recover its coefficients by inclusion-exclusion on
    # observed equality patterns, independently of the GAP projection.
    require(count == 4 and len(terms) == 2*count+16, "incomplete signed count")
    truth = [sum(c for c, mask in zip(signs, masks) if x & mask == mask) for x in range(8)]
    require(truth == terms[2*count:2*count+8] and sum(truth) == 1 and truth[1] == 1,
            "different pair relation")
    residual = [sum((-1)**(x^y).bit_count()*truth[1+2*y] for y in range(4) if x & y == y)
                for x in range(4)]
    arity = [len({m for m in masks if bool(m & 2) == varies}) for varies in (False, True)]
    # The pair evaluator reads columns and pulls answers back to names.
    # The count expressions themselves only need to be built on fallback.
    need = set()
    for i, (op, left, right) in dag.items():
        require(0 <= left < i and 0 <= right < i, "cyclic demand graph")
        if op == 2:
            need.add(i)
        if op == 9:
            need.update((i, right))
    for i in reversed(dag):
        if i in need and dag[i][0] != 9:
            need.update(j for j in dag[i][1:] if j)
    late = sorted(set(dag)-need)
    require(need and late and 0 not in need, "no deferred producer")
    return [*raw, *arity, *residual, len(need), *sorted(need), len(late), *late,
            *(x for row in gates for x in row)]


def verify(groups, record, mode="trial"):
    require(mode in ("trial", "installed", "withdrawn", "ancestor") and record["mode"] == mode
            and record["parent"] == PARENT and record["questions"] == QUESTIONS
            and record["transfer"] == TRANSFER, "unbound demand stages")
    return cost_receipts(groups, record, STAGES, ROUNDS, schedule, 9, [PARENT, QUESTIONS, TRANSFER])


def proof(folder):
    pairs = folder.parent/"v22_pairs"
    parent = pair_proof(pairs)
    require(parent == (ROOT/PACKAGE/"gap/pairs.proof").read_bytes(), "unpublished parent")
    questions = pairs/"production.tsv.gz"
    require(digest(question_text(questions)) == QUESTIONS, "different input")
    groups = batches(questions, folder/"transfer.json.gz")
    receipt = verify(groups, json.loads((folder/"trial.json").read_bytes()))
    return "".join(" ".join(map(str, row))+"\n" for row in [derive(parent), *receipt]).encode("ascii")


if __name__ == "__main__":
    sys.stdout.buffer.write(proof(Path(sys.argv[1])))
