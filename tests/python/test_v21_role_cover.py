from copy import deepcopy
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_role_cover_audit import role_call, verify_method, verify_projection, verify_reads
from tests.bench.v14_computation_process import digest


class RoleCoverReplay(unittest.TestCase):
    def setUp(self):
        first = dict(family="numeric_guard", event="a", reads=["p"], receipt=dict(anchor=1, phase=1, fields=["x"]),
                     pairs=[[[3, 1]], [[3, 2]]], proof=minimal_distinction_cover([[1], [1]], [2, 3]))
        second = dict(family="count_decoder", event="b", reads=["q"], receipt=dict(phase=1),
                      pairs=[[[3, 1], [4, 4]], [[1, 1], [4, 0]]],
                      proof=minimal_distinction_cover([[1], [2]], [[1, 2], [2, 3]]))
        self.sources = [first, second]
        self.pins = list(map(digest, self.sources))
        self.groups = dict(a="A", b="B", p="A", q="B", r="C", s="C")
        m = dict(version=1, body=role_call(1), parameters=[dict(inputs=[], output="record")],
                 bindings=[["anchor"], ["left"]], calls=[role_call("anchor"), role_call("left")],
                 sources=self.pins, reads=["a", "b", "p", "q"], origins=["A", "B", "A", "B"], groups=["A", "B"])
        self.learned = dict(status="generated", method=m, definition=digest(m))
        self.cases = [self.row(1, 2, 0), self.row(2, 2, 1)]
        claim = dict(method=digest(m), call=role_call("representative"), paths=[["site", "u"], ["site", "v"]],
                     cover=minimal_distinction_cover([[1]], [[1, 2]]),
                     reads=["r", "s"], origins=["C", "C"], groups=["C"], input=digest(self.cases))
        self.result = dict(status="covered", material=claim, definition=digest(claim), work=6)

    @staticmethod
    def row(u, v, label):
        return dict(event="s", before="r", context=4, answer=label, inputs=dict(site=dict(u=u, v=v)))

    def test_roles_reconstruct_both_invocations(self):
        self.assertEqual(verify_method(self.sources, self.pins, self.groups, self.learned), self.learned)
        self.assertEqual(verify_projection(self.learned, self.cases, self.groups, self.result), [("site", "u")])
        for role in ("anchor", "representative", "left"):
            forged = deepcopy(self.learned)
            forged["method"]["body"] = role_call(role)
            forged["definition"] = digest(forged["method"])
            with self.subTest(role=role), self.assertRaises(ValueError):
                verify_method(self.sources, self.pins, self.groups, forged)

    def test_no_conflicting_repeated_record_or_ancestry(self):
        sources = deepcopy(self.sources)
        sources[1]["pairs"][1][0] = [8, 8]
        with self.assertRaisesRegex(ValueError, "repeated row"):
            verify_method(sources, list(map(digest, sources)), self.groups, self.learned)
        with self.assertRaisesRegex(ValueError, "ancestry"):
            verify_method(self.sources, self.pins, self.groups | dict(q="A"), self.learned)
        for ref in ("s", "p"):
            with self.assertRaises(ValueError):
                verify_projection(self.learned, self.cases, self.groups | {ref: "B"}, self.result)

    def test_resealed_forgery_does_not_change_covered_ports_or_budget(self):
        for edit in (dict(paths=[["site", "v"]]), dict(call=role_call("left")),
                     dict(cover=minimal_distinction_cover([[2]], [[1, 2]])), dict(input=digest([]))):
            material = self.result["material"] | edit
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                verify_projection(self.learned, self.cases, self.groups,
                                  self.result | dict(material=material, definition=digest(material)))
        with self.assertRaises(ValueError):
            verify_projection(self.learned, self.cases, self.groups, self.result | dict(work=5))

    def test_missing_keys_and_post_refutation_reads(self):
        held = [self.row(1, 0, 0), self.row(3, 1, 1), self.row(2, 7, 0), self.row(2, 8, 1)]
        answers = [dict(value=0, status="supported"), dict(value=None, status="unknown"),
                   dict(value=1, status="refuted"), dict(value=None, status="withdrawn")]
        verify_reads(self.learned, self.cases, self.groups, self.result, held, answers)
        for index in range(len(answers)):
            forged = deepcopy(answers)
            forged[index] = dict(value=held[index]["answer"], status="supported")
            if index == 0:
                forged[index]["value"] = False
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "withdrawal"):
                verify_reads(self.learned, self.cases, self.groups, self.result, held, forged)
