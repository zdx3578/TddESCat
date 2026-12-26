"""Check the independent inverse-image verifier, including negative and unanswered members."""
from copy import deepcopy
import json
import os
from pathlib import Path
from random import Random
import unittest

from scripts.v21_goal_fiber import verify_projection, verify_vote


def quotient(keys):
    reps = list(dict.fromkeys(keys))
    return [1+reps.index(x) for x in keys]


def reference(available, values, width):
    blocks, chosen = [], []
    keys = list(zip(available, map(tuple, values), strict=True))
    for i in range(0, len(keys), width):
        rows = keys[i:i+width]
        columns = list(zip(*(row for _, row in rows), strict=True))
        distinct = sorted(set(columns), key=lambda c: (sum(v == 1 for v in c), columns.index(c)))
        counts = []
        active = [j for j, row in enumerate(rows) if row[0]]
        for column in distinct:
            active = [j for j in active if column[j] == 1]
            counts.append(len(active))
        selected = [k+1 for k in active]
        chosen.extend(i+j for j in selected)
        blocks.append(dict(allowed=[2 if b else 1 for b, _ in rows],
                           binding=[distinct.index(c)+1 for c in columns],
                           columns=[[v+2 for v in c] for c in distinct],
                           classes=quotient(rows), selected=selected, counts=counts, sent=0, received=0))
    return dict(version=1, native=False, pieces=blocks, selected=chosen, classes=quotient(keys), block=width)


class GoalProjectionTests(unittest.TestCase):
    def test_realized_vote_requires_complete_distinct_answers(self):
        target = [[2, 5, 0, 7], [4, 5, 2, 7]]
        anchor, rival, choice = [[6, x, 3] for x in [4, 5, 6]]
        models = [dict(command=anchor, edits=target[:1], held=[], hold=False),
                  dict(command=rival, edits=[], held=[], hold=True),
                  dict(command=choice, edits=target, held=[], hold=False)]
        proof = reference([True, False, True], [[1, 0], [-1, -1], [1, 1]], 2)
        scores = [dict(hit=1, distinct=1, contradicted=0, unknown=1, shared=0, status="unknown"),
                  dict(hit=0, distinct=0, contradicted=2, unknown=0, shared=0, status="comparison"),
                  dict(hit=2, distinct=2, contradicted=0, unknown=0, shared=0, status="covered")]
        vote = dict(selected=choice, reason="complete_substitute", strict="supported", scores=scores,
                    projection=proof)
        self.assertEqual(verify_vote(target, models, anchor, rival, vote, native=False), [3])
        for forged in (dict(vote, selected=anchor), dict(vote, strict="unknown"), dict(vote, reason="covered"),
                       dict(vote, scores=[dict(scores[0], distinct=True), *scores[1:]])):
            with self.assertRaises(ValueError):
                verify_vote(target, models, anchor, rival, forged, native=False)
        for corrupt in (dict(models[1], hold=False), dict(models[1], edits=target),
                        dict(models[1], held=[[2, 5, 1, 1]]), dict(models[1], command=[7, -1, -1])):
            with self.assertRaises(ValueError):
                verify_vote(target, [models[0], corrupt, models[2]], anchor, rival, vote, native=False)

    def test_random_order_duplicates_and_crossing_boundaries(self):
        random = Random(35123)
        for n in [1, 2, 15, 31, 32, 33, 97]:
            for m in [1, 2, 7]:
                a = [random.choice((True, False)) for _ in range(n)]
                y = [[random.randint(-1, 1) for _ in range(m)]*2 for _ in range(n)]
                if n > 3:
                    a[1] = a[-1] = True
                    y[1] = y[-1] = [1]*2*m
                    y[2] = [0]*2*m
                    y[3] = [-1]*2*m
                for width in [1, 4, 13, 32]:
                    with self.subTest(n=n, m=m, width=width):
                        expected = [k+1 for k in range(n) if a[k] and min(y[k]) == 1]
                        proof = reference(a, y, width)
                        self.assertEqual(verify_projection(proof, a, y, native=False), expected)

    def test_cannot_promote_or_coarsen(self):
        access = [True, True, False, True]
        rows = [[1, 1], [0, 1], [1, 1], [-1, 1]]
        original = reference(access, rows, 2)
        for local, name, value in [
            (True, "allowed", [2, 1]), (True, "binding", [1, 1]), (True, "counts", [2, 1]),
            (True, "columns", [[3, 3], [3, 2]]), (True, "selected", [True]),
            (True, "classes", [1, 1]), (True, "sent", False), (False, "version", True),
            (False, "block", 0), (False, "classes", [1, 2, 1, 3]),
            (False, "selected", [1, 2]), (False, "selected", [1, 3]), (False, "selected", [1, 4]),
        ]:
            with self.subTest(local=local, name=name, value=value):
                trial = deepcopy(original)
                part = trial["pieces"][0] if local else trial
                part[name] = value
                with self.assertRaises(ValueError):
                    verify_projection(trial, access, rows, native=False)
        for a, b in [([1, True, False, True], rows), (access, [[1, True], *rows[1:]]),
                     (access, [[1, 1], *rows[:2], [0]]), ([True]*4, rows)]:
            with self.assertRaises(ValueError):
                verify_projection(original, a, b, native=False)

    @unittest.skipUnless("TDDE_GOAL_FIBER" in os.environ, "requires Julia goal commitments")
    def test_actual_goal_fiber(self):
        d = json.loads(Path(os.environ["TDDE_GOAL_FIBER"]).read_bytes())
        proof = d["certificate"]
        args = (d["access"], d["answers"])
        self.assertEqual(verify_projection(proof, *args, native=proof["native"]), [28, 55])
        for k in ("sent", "received"):
            wrong = deepcopy(proof)
            wrong["pieces"][-1][k] += 1
            with self.assertRaisesRegex(ValueError, "traffic"):
                verify_projection(wrong, *args, native=proof["native"])
        with self.assertRaises(ValueError):
            verify_projection(proof, *args, native=not proof["native"])
