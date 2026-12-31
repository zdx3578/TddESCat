from copy import deepcopy
import unittest

from scripts.v22_operational import digest
from scripts.v22_pure_programs import audit_edit, demand, evaluate, machine, verify, VERSION


def weak():
    source = dict(op="input", port=1, axis=0, args=[], inputs=[], result="finite/3", version=1, effect="pure")
    read = dict(op="image", port=0, axis=1, args=[1], inputs=["finite/3"], result="finite/2",
                version=1, effect="pure")
    body = dict(version=VERSION, phase="receipt", handler="finite-relation",
                ports=[dict(slot=1, sort="finite/3", role=1)], nodes=[source, read], root=2, output="finite/2")
    needs = [[dict(consumer=2, port=1, sort="finite/3")], [dict(consumer=0, port=1, sort="finite/2")]]
    return dict(status="verified", body=body, uses=needs, reads=[[1]], definition=digest(body))


class PureProgramTests(unittest.TestCase):
    def test_counterexample(self):
        graph = weak()
        self.assertEqual(machine(graph, "agreement")["bad"], (False, True))
        scope = dict(roots=["a"], build="b", roles=[1], phase="receipt")
        values = [[False, True]]
        narrow = evaluate(graph, values, "first", domain=[1, 2], **scope)
        wide = evaluate(graph, values, "first", domain=[2, 1], **scope)
        self.assertFalse(wide["authority"])
        self.assertEqual(narrow["value"], [False, True])
        self.assertEqual(wide["value"], [True])
        self.assertNotEqual(wide["application"], narrow["application"])
        for change in (dict(roots=[]), dict(phase="before"), dict(roles=[2])):
            with self.assertRaises(ValueError):
                evaluate(graph, values, "first", domain=[2, 1], **(scope | change))

    def test_request_scope(self):
        graph = weak()
        view = dict(roles=[1], phase="receipt", domain=[1, 2], inputs=[[True, False]],
                    complete=True, headers=[3])
        context = dict(at=2, parent="p", roots=["o"], build="b")
        narrow = demand(view, "agreement", **context, scope="one")
        wide = demand(view, "agreement", **context)
        issued = audit_edit(graph, graph, view, narrow, "ed")
        rejected = audit_edit(graph, graph, view, wide, "ed")
        self.assertEqual(issued["after"]["status"], "proved")
        self.assertEqual(rejected["after"]["bad"], (False, True))
        self.assertNotEqual(issued["id"], rejected["id"])
        for key in ("o", "p", "b", "ed", issued["id"], issued["after"]["seal"],
                    narrow["seal"], issued["after"]["application"], graph["definition"]):
            with self.assertRaises(ValueError):
                audit_edit(graph, graph, view, narrow, "ed", invalid=[key])
        with self.assertRaises(ValueError):
            demand(dict(view, domain=[2, 1]), "agreement", **context, scope="one")
        with self.assertRaises(ValueError):
            audit_edit(graph, graph, dict(view, roles=[2]), narrow, "ed")

    def test_reject_unknown_or_untyped(self):
        good = weak()
        for patch in (dict(effect="read_future"), dict(axis=True), dict(version=True), dict(version=2), dict(op="arbitrary"),
                      dict(args=[2]), dict(args=[1, 1]), dict(axis=2), dict(inputs=["finite/1"])):
            other = deepcopy(good)
            other["body"]["nodes"][-1].update(patch)
            other["definition"] = digest(other["body"])
            with self.assertRaises(ValueError):
                verify(other)
