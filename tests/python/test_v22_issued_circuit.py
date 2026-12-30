"""The selected action alone cannot certify a whole circuit batch."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from tests.bench.v22_issued_circuit import WORK, recorded_work, verify_menu, verify_scope, verify_work, wire_digest


def seal(record):
    record["digest"] = wire_digest({k: v for k, v in record.items() if k != "digest"})


def fixture():
    actions = [dict(id=6, x=i, y=0) for i in (2, 0, 1)]
    rows = [dict(action=a, conditions=[5, a["x"], 0, guard], random=[],
                 role=None, reads=wire_digest(["before"]), history_definition=None, history_value=None)
            for a, guard in zip(actions, [1, None, 0], strict=True)]
    schema = [dict(kind="action", domain=list(range(1, 8))), dict(kind="x", domain=[0, 1, 2]),
              dict(kind="y", domain=[0]), dict(kind="predicate", domain=[0, 1]),
              dict(kind="response", domain=[0, 1])]
    job = dict(schema=schema, schema_digest=wire_digest(schema), targets=[5],
               posterior_contract=dict(before=[0, 1, 2, 3], receipt=[4]))
    q = dict(format="circuit-prediction/v3", command="c000000017", provenance="live_decision",
             before_ref="e16", model_ref="model", action=actions[1], conditions=rows[1]["conditions"][:],
             random=[], reads=["before"], role=None, history_definition=None, history_value=None,
             schema_digest=job["schema_digest"], posterior_contract=job["posterior_contract"],
             targets=[schema[-1]], outside=[], members=[dict(weight=1.0)])
    seal(q)
    decision = dict(circuit_prediction=q, before_ref=q["before_ref"], action=q["action"],
                    candidates=[dict(action=a) for a in actions])
    panel = dict(command=q["command"], before_ref=q["before_ref"], model_ref=q["model_ref"],
                 schema_digest=q["schema_digest"], seal=q["digest"], rows=copy.deepcopy(rows), selected=2)
    seal(panel)
    return panel, decision, job


class IssuedCircuit(unittest.TestCase):
    def test_recover_each_predicate_in_the_original_order(self):
        panel, decision, job = fixture()
        evidence, columns = verify_menu(panel, decision, job)
        self.assertEqual(evidence, [[5, 2, 0, 1, None], [5, 0, 0, None, None], [5, 1, 0, 0, None]])
        self.assertEqual(columns, [[], [], []])
        panel["rows"][0]["conditions"][3] = None
        with self.assertRaisesRegex(ValueError, "Changed reconstructed menu"):
            verify_menu(panel, decision, job)

    def test_reject_changed_bindings_after_resealing(self):
        edits = (
            lambda p: p.update(selected=1),
            lambda p: p.update(before_ref="later"),
            lambda p: p["rows"].reverse(),
            lambda p: p["rows"].pop(),
            lambda p: p["rows"][0].update(random=[4]),
            lambda p: p["rows"][1].update(random=[3]),
            lambda p: p["rows"][1].update(reads=wire_digest([])),
            lambda p: p["rows"][1].update(role="other"),
            lambda p: p["rows"][0]["conditions"].__setitem__(1, 0),
            lambda p: p["rows"][0]["conditions"].__setitem__(3, True),
            lambda p: p["rows"][2]["conditions"].__setitem__(3, 2),
        )
        for edit in edits:
            panel, decision, job = fixture()
            edit(panel)
            seal(panel)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                verify_menu(panel, decision, job)
        panel, decision, job = fixture()
        decision["circuit_prediction"]["members"][0]["weight"] = 0.5
        with self.assertRaisesRegex(ValueError, "Invalid prediction seal"):
            verify_menu(panel, decision, job)

    def test_generation_scope_and_unfinished_members_stay_bound(self):
        bound = dict(id="job", job=dict(structures=[dict(identity="done"), dict(identity="pending")],
                                        targets=[5]), members={"done": {}, "pending": {}})
        members = [dict(id=i, parameters=i + "-fit", posterior_ref=p, log_weight=w, weight_status="supported")
                   for i, p, w in [("done", "ready", -1.0), ("pending", None, -2.0)]]
        scope = wire_digest(dict(job="job", members=[["done", "done-fit", "ready"],
                                                     ["pending", "pending-fit", None]]))
        stratum = wire_digest(dict(scope=scope, context="scene", role=None,
                                   conditions=[[1, 0], []], targets=[5]))
        weights = wire_digest(dict(generation=scope, prior_events=["paid"],
                                   weights=[["done", -1.0, "supported"], ["pending", -2.0, "supported"]]))
        q = dict(members=members, scope=scope, stratum=stratum, context="scene", role=None, conditions=[1, 0],
                 random=[], weight_events=["paid"], weight_version=weights)
        verify_scope(bound, q)
        for mutate in (lambda r: r["members"].reverse(), lambda r: r["members"].pop(),
                       lambda r: r["members"][1].update(posterior_ref="promoted"),
                       lambda r: r["members"][0].update(log_weight=-1.5),
                       lambda r: r["weight_events"].clear(), lambda r: r["conditions"].reverse()):
            wrong = copy.deepcopy(q)
            mutate(wrong)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                verify_scope(bound, wrong)

    def test_omitting_nonselected_predicates_changes_integral_work(self):
        work = dict.fromkeys(WORK, 12)
        expected = dict(work, calls=2, design_reports=2)
        verify_work(expected, work, 2)
        for key in WORK:
            actual = dict(work)
            actual[key] -= 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_work(expected, actual, 2)
        with self.assertRaises(ValueError):
            verify_work(expected, work, 1)
        fields = dict(mass_calls=12, mass_blocks=12, mass_padding=12*127, mass_values=12)
        charged = dict(expected, mass_reports=2, **fields)
        measured = dict(work, **fields)
        verify_work(charged, measured, 2)
        for key in fields:
            wrong = dict(measured)
            wrong[key] -= 1
            with self.subTest(field=key), self.assertRaises(ValueError):
                verify_work(charged, wrong, 2)
        with self.assertRaises(ValueError):
            verify_work(expected, measured, 2)
        with self.assertRaises(ValueError):
            verify_work(charged, work, 2)

    def test_only_the_next_record_pays_for_arbitration(self):
        a = dict(command="c000000017", before="e16", stage="arbitration", sequence=2, generation="source")
        b = dict(a, stage="seal", sequence=3, calls=[dict(operation="query_circuit",
                                                        status="completed", counts={"calls": 2})])
        with tempfile.TemporaryDirectory() as path:
            public = Path(path)
            trace = public / "learning/execution.jsonl"
            trace.parent.mkdir()
            for rows in ([a, b], [a, dict(b, generation="restarted")], [a, dict(b, sequence=4)],
                         [a, dict(b, before="e15")], [a, dict(b, command="c000000018")],
                         [a, b, a, b], [a], [a, dict(b, calls=[])]):
                trace.write_text("".join(json.dumps(row) + "\n" for row in rows))
                if rows == [a, b]:
                    self.assertEqual(recorded_work(public, a["command"], a["before"]), {"calls": 2})
                else:
                    with self.assertRaises(ValueError):
                        recorded_work(public, a["command"], a["before"])
