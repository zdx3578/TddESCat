import unittest

from scripts.v19_method_order import generator_body
from scripts.v21_method_pairs import checked_pair_window, checked_pairs, expected_peer, measured_extents
from tests.bench.v14_computation_process import digest
from tests.bench.v21_method_pair_replay import mutations


class MethodPair(unittest.TestCase):
    def test_counterexample_and_disjoint_control(self):
        problem = dict(needs=[dict(action=dict(id=2))], strategies=[dict(menu=[], alternate=[2, 3, 4])])
        p = dict(op="different", outer="all", inner="any", left=["action", "id"], right=["alternate"],
                 quantifier="any", recovery="requirement")
        paths = [dict(program=p, accepted=True)]
        generator = dict(body=generator_body(), definition="gen")
        header = dict(problem=digest(problem), status="verified", paths=paths)
        audit = dict(header, work=1, execution=dict(generator=generator, interrupted=None))
        reads = measured_extents(problem, audit)
        self.assertEqual(reads, [2])
        seal = digest(dict(header, generator="gen", interrupted=None, reads=reads))
        alternatives = [expected_peer(problem, audit, field) for field in ["quantifier", "recovery"]]
        self.assertEqual(alternatives[0]["conflict"], dict(row=1, column=1, actual=False))
        self.assertEqual(alternatives[0]["reads"], [1])
        self.assertEqual(alternatives[1]["reads"], [])
        pair = dict(version=1, reads=reads, alternatives=alternatives, elapsed_ns=2, seal=seal)
        checked_pairs(problem, dict(audit, pairs=pair))
        for bad in mutations(pair):
            with self.assertRaises(ValueError):
                checked_pairs(problem, dict(audit, pairs=bad))
        body = dict(discovery=dict(method_pair_version=1, methods=[dict(audit=audit)]),
                    preservation_problems=[problem])
        session = dict(method_pair_version=1, recursive_discovery_version=7)
        with self.assertRaises(ValueError):
            checked_pair_window(session, body)
        audit["pairs"] = pair
        checked_pair_window(session, body)
        with self.assertRaises(ValueError):
            checked_pair_window({}, body)

    def test_interruption_does_not_read_the_next_cell(self):
        task = dict(needs=[dict(action=dict(id=i)) for i in (1, 2)], strategies=[dict(menu=[1, 3, 4])])
        stop = dict(op="different", quantifier="all", left=["action", "id"], right=["menu"], row=1, column=2)
        actual = measured_extents(task, dict(paths=[], execution=dict(interrupted=stop)))
        self.assertEqual(actual, [1])
