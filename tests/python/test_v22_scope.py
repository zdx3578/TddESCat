import unittest

from scripts.v22_scope_trials import compare, select
from tests.bench.v22_scope_audit import boundary, check_conflict, parts


class ScopeEvidence(unittest.TestCase):
    def test_domains_and_terminal_answers(self):
        frame = [[0, 2, 0]]
        row = dict(members=[[1, 0]], before=[2], click=[0, 0])
        bound = [[0, 0, 2]]
        dims, _ = parts([(0, row)], [frame], bound, training=False)
        self.assertEqual(dims, (1, 1))
        with self.assertRaisesRegex(ValueError, "wrong visibility"):
            parts([(0, dict(row, answer=[0]))], [frame], bound, training=False)
        with self.assertRaisesRegex(ValueError, "unbound preimage"):
            parts([(0, row)], [[[0, 0, 0]]], bound, training=False)
        self.assertEqual(boundary(bound, 1), [(-1, 0), (0, -1), (0, 1), (1, 0)])
        self.assertEqual(len(boundary([[0, 0, 2], [0, 1, 2]], 1)), 6)

    def test_failed_obligation_and_no_change(self):
        check_conflict((1, 2), [[0, 0]], [1, 2])
        with self.assertRaisesRegex(ValueError, "obstruction"):
            check_conflict((1, 2), [[0, 1]], [1, 2])
        with self.assertRaisesRegex(ValueError, "hidden contradiction"):
            check_conflict((0, 0), [[1, 1]], [1, 2])
        q = dict(members=[[0, 0]], before=[1], click=[1, 0])
        with self.assertRaisesRegex(ValueError, "no supported"):
            select([q, q], [[1], None])
        self.assertEqual(select([q, q], [None, [0]])["index"], 1)

    def test_unknown_cannot_receive_credit(self):
        counts = compare([dict(before=[1])]*5, [[1], [0], None, [1], [1]],
                         [[1], [1], [0], None, [0]], [[1], [1], [0], [1], None])
        self.assertEqual(counts, dict(questions=5, both=1, lost=1, recovered=2, holds=2, changes=1,
                                      unknown=2, incomparable=1))

    def test_joint_conflict_with_unknown_survives_permutations_and_removal(self):
        from itertools import permutations, product
        from tests.bench.v22_scope_audit import section_reference

        mixed = withdrawn = 0
        for word in product((None, 1, 2), repeat=3):
            values = [(v, [i] if v else []) for i, v in enumerate(word, 1)]
            proof = section_reference(values)
            known = {x for x in word if x}
            self.assertEqual(proof["values"], sorted(known))
            self.assertEqual(bool(proof["conflict"]), len(known) > 1)
            self.assertEqual(bool(proof["gaps"]), None in word)
            mixed += proof["code"] == -2
            for perm in permutations(values):
                other = section_reference(perm)
                self.assertEqual((proof["code"], proof["values"]), (other["code"], other["values"]))
            for i in range(3):
                subset = values.copy()
                subset[i] = (None, [])
                fresh = section_reference(subset)
                self.assertEqual(fresh["rows"], [r for r in proof["rows"] if r[0] != i+1])
                withdrawn += 1
        self.assertEqual((mixed, withdrawn), (6, 81))

    def test_wire_cannot_hide_missing_values_conflicts_or_roots(self):
        from tests.bench.v22_scope_audit import checked_section
        rows = [(None, []), (2, [2, 5]), (1, [4])]
        wire = [3, 2, 1, 2, 1, 1, 1, 2, 1, 2, 2, 2, 2, 2, 2, 5, 3, 1, 1, 4]
        self.assertEqual(checked_section(iter(wire), rows, -2)["conflict"], [1, 2])
        for i in range(len(wire)):
            broken = list(wire)
            broken[i] += 1
            with self.assertRaises(ValueError):
                checked_section(iter(broken), rows, -2)
        for false_code in (-1, 0, 1, 2):
            with self.assertRaises(ValueError):
                checked_section(iter(wire), rows, false_code)

    def test_receipts_require_same_build_and_distinct_phases(self):
        from copy import deepcopy
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v21_capture_identity import file_digest
        from scripts.v22_reader_receipts import source_binding

        with TemporaryDirectory() as base:
            source, consumer = Path(base)/"derived", Path(base)/"next"
            source.mkdir()
            consumer.mkdir()

            def save(where, key, data):
                (where/(key+".json")).write_text(json.dumps(data))
            manifest = dict(verifier=dict(commit="a", dirty=False, scripts={"audit":"exact"}),
                            stage="derived", source_sha256="s", source_tree="tree", profile="prod",
                            tools={"python":"native"}, backend={"versions":[1]}, runtime="p", agent="a",
                            suite="sdk", games=["example"], config={}, official={"game":"v"}, machine="m")
            save(source, "manifest", manifest)
            seal = dict(stage="derived", complete=True, manifest=file_digest(source/"manifest.json"),
                        started_ns=1, ended_ns=5)
            save(source, "status", seal)
            save(consumer, "status", dict(stage="refine", started_ns=6))
            following = dict(manifest, stage="refine")
            save(consumer, "manifest", following)
            checked = source_binding(source, consumer, "refine")
            self.assertEqual(checked["commit"], "a")
            (source/"trial-001.jsonl.gz").write_bytes(b"alternate branch")
            self.assertNotEqual(source_binding(source, consumer, "refine")["artifacts"], checked["artifacts"])
            for k in ("official", "source_tree", "profile", "backend", "runtime", "source_sha256", "agent", "games"):
                save(consumer, "manifest", dict(following, **{k:"other"}))
                self.assertRaises(ValueError, source_binding, source, consumer, "refine")
            for k in ("commit", "scripts", "dirty"):
                wrong = deepcopy(following)
                wrong["verifier"][k] = "other"
                save(consumer, "manifest", wrong)
                self.assertRaises(ValueError, source_binding, source, consumer, "refine")
            building = dict(manifest, stage="constructions", extensions={"native":"y"})
            del building["official"]
            save(consumer, "manifest", building)
            save(consumer, "status", dict(stage="constructions", started_ns=6))
            self.assertEqual(source_binding(source, consumer, "constructions")["commit"], "a")
            save(consumer, "status", dict(stage="constructions", started_ns=6, complete=False))
            self.assertRaises(ValueError, source_binding, source, consumer, "constructions")
            save(consumer, "status", dict(stage="constructions", started_ns=4))
            self.assertRaises(ValueError, source_binding, source, consumer, "constructions")
            save(consumer, "status", dict(stage="constructions", started_ns=6))
            save(source, "status", dict(seal, complete=False))
            self.assertRaises(ValueError, source_binding, source, consumer, "constructions")

    def test_later_intervention_can_only_use_training_branches(self):
        from scripts.v22_reader_isolation import chronological
        self.assertEqual(chronological([(9,12), (14,17)], [(20,24), (25,28)]), dict(train_end=17, test_start=20))
        for test in ([(14,22)], [(18,16)], []):
            self.assertRaises(ValueError, chronological, [(11,17)], test)

    def test_withdrawn_support_may_have_a_real_substitute_on_another_panel(self):
        from scripts.v22_reader_isolation import deletion

        panel = dict(frame=[[2, 2, 0, 2, 2]], arms=[
            dict(command=[6,0,0], frames=[[[1,1,0,2,2]]]),
            dict(command=[6,3,0], frames=[[[2,2,0,1,1]]])])
        target = dict(frame=[[0,2,2,0,0]], commands=[[6,1,0]], menu=[6])
        unique = deletion([panel], target, 0)
        self.assertEqual(unique["status"], "lost")
        self.assertEqual(unique["members"], [[1,0], [2,0]])
        alternative = dict(frame=[[2,2,0,0,2,2]], arms=[
            dict(command=[6,0,0], frames=[[[1,1,0,0,2,2]]]),
            dict(command=[6,4,0], frames=[[[2,2,0,0,1,1]]])])
        self.assertEqual(deletion([panel, alternative], target, 0)["status"], "substitute")
        self.assertEqual(deletion([panel, panel], target, 0)["status"], "lost")
