"""Pure command-boundary predicates and policy certificates, without an SDK session."""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import unittest

from scripts.v19_discovery import checked_family_control
from scripts.v19_family_audit import family_ledger, replay_tree
from scripts.v21_contact_boundary import (
    ContactSurveyHistory, audited_motion, boundary_maintenance, boundary_settlement, read_frame,
)
from tests.bench.autonomous_audit import COMPARISONS, OBSERVED_CONTACT_DOMAIN, progress_induction, progress_variables
from tests.bench.v14_computation_process import canonical


class ContactBoundary(unittest.TestCase):
    def setUp(self):
        self.frame = [[0, 0, 0], [0, 12, 2]]
        self.raw = bytes([0, 0, 0, 12, 0, 2])
        digest = sha256(self.raw).hexdigest()
        self.pixels = {digest: self.raw.hex()}
        self.view = dict(frame=digest, shape=[2, 3], history=[5], actions=[2, 3])
        field = dict(box=dict(x=2, y=1, width=1, height=1), scale=1, background=0)
        site = dict(value=dict(mask=1, pigment=2, width=1, height=1), field=field)
        goal = dict(goal_action=dict(id=2), preparation=dict(targets=[[2, 1]], model="m"))
        self.scope = dict(goal=goal, role=[[0, 0, 12]], role_reads=["role", "motion"], orientations=[],
                          sites=[[[2, 1], site]], motion=dict(delta=[1, 0], orientation=1), model="m", field=field)

    def test_column_major_hash_and_shape(self):
        self.assertEqual(read_frame(self.view, self.pixels), self.frame)
        for new in ([0, 3], [2, 4]):
            with self.assertRaises(ValueError):
                read_frame(dict(self.view, shape=new), self.pixels)
        with self.assertRaises(ValueError):
            read_frame(self.view, {self.view["frame"]: bytes(reversed(self.raw)).hex()})

    def test_maintenance_distinguishes_refutation_from_missing(self):
        self.assertIs(boundary_maintenance(self.scope, self.frame), True)
        for row, answer in (([0, 12, 3], False), ([0, 0, 12], False), ([0, 12, 0], None),
                            ([12, 12, 2], None), ([0, 0, 2], None)):
            self.assertIs(boundary_maintenance(self.scope, [[0] * 3, row]), answer)
        self.assertIsNone(boundary_maintenance(dict(self.scope, role_reads=[]), self.frame))

    def test_registered_orientations_compete_for_one_binding(self):
        # A two-colour role and its 180-degree rotation may both be present.
        role = [[0, 0, 12], [1, 0, 13]]
        alternate = [[0, 0, 13], [1, 0, 12]]
        scope = dict(self.scope, role=role, orientations=[alternate])
        base = [[0, 0, 0], [12, 13, 2]]
        self.assertIsNone(boundary_maintenance(scope, base))
        scope["role_reads"] = ["a", "b", "c"]
        self.assertIs(boundary_maintenance(scope, base), True)
        self.assertIsNone(boundary_maintenance(scope, [[13, 12, 0], [12, 13, 2]]))
        turned = [[0, 0, 0], [13, 12, 2]]
        self.assertIs(boundary_maintenance(scope, turned), True)
        row = dict(maintain=True, plan=None, reads=[])
        self.assertIsNone(boundary_settlement(scope, self.view, turned, row, "before", {}, {}))
        scope["motion"]["orientation"] = None
        self.assertIsNone(boundary_settlement(scope, self.view, base, row, "before", {}, {}))

    def test_original_motion_must_start_in_the_advertised_orientation(self):
        self.scope["motion"]["event"] = "move"
        start = dict(frame=[[[0, 0, 0], [12, 0, 2]]], levels_completed=0, available_actions=[2])
        finish = dict(frame=[self.frame], levels_completed=0)
        rows = dict(move=(dict(action=dict(id=2), before_ref="pose"), finish), pose=({}, start))
        audited_motion(self.scope, rows.__getitem__)
        for bad in (2, True):
            self.scope["motion"]["orientation"] = bad
            with self.assertRaisesRegex(ValueError, "original displacement"):
                audited_motion(self.scope, rows.__getitem__)

    def test_unbound_consumer_cannot_settle(self):
        row = dict(maintain=True, plan=None, reads=[])
        def settle(view=self.view, r=row):
            return boundary_settlement(self.scope, view, self.frame, r, "before", {}, {})
        self.assertIsNone(settle())
        self.assertIsNone(settle(dict(self.view, history=[])))
        self.assertIs(settle(dict(self.view, actions=[3])), False)
        self.scope["motion"]["delta"] = [-1, 0]
        self.assertIs(settle(), False)
        for bad in (dict(row, maintain=False), dict(row, reads=["missing"]), dict(row, plan={})):
            with self.assertRaises(ValueError):
                settle(r=bad)

    def test_survey_replay_stops_before_consumer_response(self):
        # At this stride one motif is a reachable site. The second is the
        # context window. Its larger x is not a second target.
        frame = [[0] * 18 for _ in range(12)]
        for x, y in ((2, 2), (3, 3)):
            frame[y][x] = 12
        for x, y in ((8, 2), (9, 2), (8, 3), (13, 7), (14, 7), (13, 8)):
            frame[y][x] = 2
        for i in range(6):
            frame[0][6+i] = frame[5][6+i] = frame[i][6] = frame[i][11] = 6
        survey = dict(role=[[0, 0, 12], [1, 1, 12]], origin=[2, 2], stride=[6, 3], event="start")
        history = ContactSurveyHistory()
        prefix = dict(frame=[frame], levels_completed=0)
        def receipt(ref):
            self.assertEqual(ref, "start")
            return dict(sequence=0), prefix
        current = dict(event_id="next", before_ref="start")
        request = dict(discovery_obligations=[dict(family=dict(contact_boundary="proof"))])
        domain = history.before(current, dict(request, site_surveys=[survey]),
                                dict(site_transitions=[dict(invalid=True)]), receipt, {})
        self.assertEqual(set(domain.remaining()), {(8, 2)})
        self.assertEqual(domain.reads(), {"start"})
        self.assertEqual(domain.field["box"]["x"], 13)
        with self.assertRaisesRegex(ValueError, "site_transition"):
            history.before(dict(event_id="later", before_ref="next"), request, {},
                           lambda ref: (dict(before_ref="start", sequence=1), prefix), {})

    def test_admission_and_induction_are_both_required(self):
        scope, frame, view = self.scope, self.frame, self.view
        point, site = scope["sites"][0]
        site["event"] = "site"
        scope.update(domain=OBSERVED_CONTACT_DOMAIN, domain_reads=["site"])
        scope["motion"]["event"] = "motion"
        scope["goal"]["level"] = 0
        facts = dict(previous_action=5, remaining=scope["sites"], domain_version=scope["domain"], domain_reads=["site"])
        samples = {e: dict(event=e, action=id_, point=point, site=site, facts=facts, outcome=outcome,
                           context=site["value"], before="earlier", motion_event="motion")
                   for e, id_, outcome in (("p", 2, "progress"), ("n", 3, "entered"))}
        cases = [dict(event=e, inputs=progress_variables(facts, s["action"]), answer=s["outcome"] == "progress")
                 for e, s in samples.items()]
        table = [[2, True], [3, False]]
        model = "progress-" + canonical([scope["domain"], [["action", table]]])
        scope["model"] = scope["goal"]["preparation"]["model"] = model
        progress = dict(model=model, facts=facts, rules=[dict(variable="action", rows=table)], action=2,
                        reads=["site", "earlier", "p", "n"], sample_events=["p", "n"], judgment="progress",
                        induction=progress_induction(cases, cases[0]["inputs"], [("action",)]))
        conditions = dict(signature=15, sample_events=["n", "p"], occurrences=[], scope_rules=[], scope_events=[],
                          reads=["site", "earlier", "p", "n", "motion"], judgment="admitted",
                          rules=[dict(same=list(columns), different=[]) for width in range(5)
                                 for columns in combinations(COMPARISONS, width)])
        plan = dict(point=point, field=scope["field"], site=site, selected_at="current",
                    conditions=conditions, progress=progress, context=site["value"])
        reads = [*conditions["reads"], "current"]
        row = dict(maintain=True, plan=plan, reads=reads)
        receipts = dict.fromkeys(reads, dict(frame=[frame], levels_completed=0))
        def settle():
            return boundary_settlement(scope, view, frame, row, "current", samples, receipts)
        self.assertIs(settle(), True)
        for change, key, value in ((conditions, "judgment", "blocked"), (progress, "judgment", "enter_only"),
                                   (progress, "sample_events", ["p"]), (progress, "induction", {}),
                                   (facts, "previous_action", 4), (plan, "selected_at", "later")):
            old = change[key]
            change[key] = value
            with self.assertRaises(ValueError):
                settle()
            change[key] = old

    def test_replay_rejects_old_or_new_tree_after_a_guard_is_lost(self):
        rows = [dict(maintain=True, settled=False), dict(maintain=True, settled=True)]
        proof = dict(states=[1, 2], goal=[2], belief=[1], versions={"edge": "v"},
                     projected_inputs=dict(contact_boundary=dict(rows=rows)))
        tree = [dict(belief=[2], action=None, branches=[], dependencies={}),
                dict(belief=[1], action=[2, -1, -1], branches=[dict(label="ok", child=1)],
                     dependencies={"edge": "v"})]
        def replay():
            return replay_tree(tree, proof, lambda *_: ({"ok": {2}}, {"edge"}))
        self.assertEqual(replay(), (1, True))
        for index, key in ((0, "maintain"), (1, "maintain"), (1, "settled")):
            for value in (None, False, 1):
                rows[index][key] = value
                self.assertEqual(replay(), (1, False))
            rows[index][key] = True

    def test_lost_obligations_or_missing_public_prefix(self):
        goal = dict(definition="g", preparation=dict(kind="admissible_contact"))
        result = dict(scope="declared_model", work=0, elapsed_ns=1, chosen=False)
        for guarded in (True, False):
            proof = dict(projected_inputs=dict(contact_boundary={}) if guarded else {})
            key = canonical(proof)
            row = dict(before="r", goal="g", projection=key, index=1)
            task = canonical(row)
            row.update(task=task, family=deepcopy(result))
            decision = dict(contact_boundary_version=1, family_audit_version=1, goal_producers=dict(goals=[goal]),
                            family_searches=[task], family_proofs={key: proof})
            with self.assertRaisesRegex(ValueError, "lost its command-boundary"):
                family_ledger(decision, {}, dict(before_ref="r"), [row])
            if guarded:
                with self.assertRaisesRegex(ValueError, "Changed the contact obligation"):
                    checked_family_control(row, {}, decision)
                row["family"]["contact_boundary"] = "d"
                with self.assertRaisesRegex(ValueError, "Unbound contact preparation"):
                    checked_family_control(row, {}, decision)
