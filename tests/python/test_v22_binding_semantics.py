from copy import deepcopy
from itertools import product
from unittest import TestCase

from scripts import v22_binding_semantics as B
from scripts.v22_binding_frontier import Frontier
from scripts.v22_factor_uses import extension_for


def columns(rows):
    return list(map(list, zip(*(B.LABELS[i] for i in rows), strict=True)))


def samples(x, y):
    return [(c, c[j]) for j, c in enumerate((columns(x), columns(y)))]


def frontier(tables):
    f = Frontier(tables, True)
    for _ in f.queue:
        pass
    return dict(state="complete", programs=f.programs, witnesses=f.witnesses, tested=f.tested,
                aliases=f.aliases, classes=len(f.nodes))


class BindingProofs(TestCase):
    def test_cases_and_malformed_members(self):
        self.assertEqual(list(B.POSITIONS.values()), list(range(1, 33)))
        for n in range(1, 5):
            for rows in product(range(4), repeat=n):
                self.assertEqual([B.CASES[i-1] for i in B.indices(columns(rows))], [
                    (tuple(B.LABELS[x] for x in sorted(set(rows))), B.LABELS[j]) for j in rows])
        for bad in ([], [[]], [[], []], [[1], [0]], [[True], []], [[True], [False], [False]]):
            with self.assertRaises(ValueError):
                B.indices(bad)
        bad = dict(symbol="input//1/0", port=3, args=[])
        with self.assertRaises(ValueError):
            B.signature([bad])
        with self.assertRaises(ValueError):
            B.signature([dict(bad, port=1), dict(bad, port=2)])

    def test_minimum_layer_aliases_cannot_drop_proofs(self):
        rows = samples([1, 3], [1, 2, 3])
        proof = frontier(rows)
        self.assertEqual((proof["tested"], proof["classes"], proof["aliases"]), (3902, 584, 3320))
        self.assertEqual(list(map(B.signature, proof["programs"])), [0xa5a84ac9]*3)
        Frontier(rows, True).verify(proof, 65536)
        for omitted in ("programs", "witnesses"):
            bad = deepcopy(proof)
            bad[omitted].pop()
            with self.assertRaises(ValueError):
                Frontier(rows, True).verify(bad, 65536)

    def test_distinguish_observable_on_one_member(self):
        rows = samples([1], [2])
        proof = frontier(rows)
        self.assertEqual(list(map(B.signature, proof["programs"])), [0x81084849, 0, 0])
        self.assertEqual(B.split([0x81084849, 0]), [dict(bit=1, rows=[3], member=1, no=[2], yes=[1])])
        f = Frontier(rows, True)
        pending = dict(state="pending", programs=[], witnesses=[proof["witnesses"][0]],
                       tested=1, aliases=0, classes=1)
        f.verify(pending, 1)
        f.verify(proof)
        with self.assertRaises(ValueError):
            Frontier(rows, True).verify(proof, 1)

    def test_new_fibre_can_be_separated_while_the_first_cannot(self):
        # Columns 3 and 4 never match either of the original endpoints.
        # Only the second conflict can be ruled out by comparing them.
        left = dict(sites=[1, 2], images=[[1, 1], [2, 2], [1, 4], [1, 5]])
        right = dict(sites=[1, 2], images=[[1, 1], [2, 2], [1, 4], [1, 4]])
        rows = [(left, [False, True]), (right, [True, False])]
        witness = {3: dict(roots=["a"]), 5: dict(roots=["b"])}
        first = [[1, 1], [2, 1]]
        before = ([], first, False, None)
        order = dict(anchor="root", build="build", catalog="catalog")
        check = extension_for(before, rows, witness, right, None, order=order, index=2)["proof"]
        self.assertEqual(check["port"], [3, 4])
        self.assertEqual(check["before"]["conflicts"], [first, [[1, 2], [2, 2]]])
        # A changed second row also changes the *support* of its table.
        self.assertEqual(check["after"]["conflicts"], [])
        rows[1] = left, [True, False]
        answer = extension_for(before, rows, witness, right, None, order=order, index=2)
        self.assertIsNone(answer["proof"]["port"])
        blocked = ([], first, True, answer["proof"]["key"])
        self.assertIsNone(extension_for(blocked, rows, witness, right, None, order=order, index=2)["proof"])
        order["build"] = "new"
        self.assertIsNotNone(extension_for(blocked, rows, witness, right, None, order=order, index=2)["proof"])


class PortableImplementation(TestCase):
    @staticmethod
    def proposal(port):
        import numpy as np
        from types import SimpleNamespace
        from scripts.v22_factor_edits import induction
        from scripts.v22_factor_uses import Review
        from scripts.v22_factor_implementations import link_for, portable_program
        from scripts.v22_factor_trials import propose
        review = Review()
        groups = {f"e{i}": f"g{i}" for i in range(1, 21)}
        source = dict(images=[[1, 1], [3, 4], [2, 2], [9, 9], [3, 5]], extra=[[True, False]])

        def lesson(tag, at):
            for stamp in (at, at+2):
                review.witnesses[tag][stamp] = dict(x=source)
            roots = [f"e{(i+1)//2}" for i in (at, at+2)]
            return dict(parent=tag, training=[at], issued=at+1, settled=at+2, ancestor=None,
                        old=[dict(symbol="input//1/0", port=1, args=[])],
                        replacement=[dict(symbol="input//1/0", port=8, args=[])],
                        roots=roots+[groups[i] for i in roots])
        a, b = lesson("a0", 5), lesson("b0", 9)
        rule = induction(a, b, 8, [])
        step = dict(index=3, extension=dict(ports=[port]))
        program = portable_program(review, step, b, 8)
        review.port_programs[rule["id"]] = program
        review.published["X"] = rule
        command = (6, 2, 0)
        events = [f"e{i}" for i in range(1, 13)]
        samples = []
        for i in range(2, 13):
            prior = [1, 8, 8] if i == 12 else [1, 9, 9] if i == 10 else [9, 9, 9]
            sample = SimpleNamespace(event=f"e{i}", before=f"e{i-1}", command=command, prior=prior,
                                     windows=[[8, 8, 8] if i == 12 else prior])
            samples.append(sample)
        plan = dict(before="e12", anchor="e1", mode="full", reads=events, protection=dict(remaining=2))
        projections = {command: {"x": dict(phase=0, members=[[1, 0], [2, 0]], value=6)}}
        trial = propose(review, plan, samples, np.uint8([[1, 1, 1]]), [command], projections, None, groups)
        return link_for(review, "X", program, rule), trial

    def test_extension_has_no_teacher_addresses(self):
        for port in ([2, 5], [2, -1]):
            link, trial = self.proposal(port)
            self.assertEqual(trial["extension"]["program"], link["proof"]["portable"])
            self.assertEqual(link["proof"]["portable"]["ports"], [[3, port[1]]])
            self.assertEqual(trial["extension"]["events"], ["e11", "e12"] if port[1] < 0 else [])
            self.assertEqual((trial["sites"], trial["predicted"], trial["removed"]), ([2, 3], [6, 6], [8, 8]))
