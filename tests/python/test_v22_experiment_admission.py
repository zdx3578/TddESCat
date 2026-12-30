"""旧选票只用于检验准入，不给假设动作发放新的实收。"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from unittest import TestCase

from tests.bench.v22_experiment_records import FORMAT, project
from tests.bench.v22_experiment_admission import add_offer, can_compare, check_native, comparison, followup, ready, records


class AdmissionTests(TestCase):
    def setUp(self):
        self.base = dict(question="base", source="base", control=True, ready=True)
        self.operational = dict(question="ops", source="operational", control=False, ready=True)
        self.choice = dict(command=[6, 3, 5], binding="binding", problem="problem")
        self.arb = dict(round=2, remaining_actions=4, candidates=[self.base, self.operational])

    def test_a_single_new_question_keeps_the_original_protection(self):
        arb = deepcopy(self.arb)
        expanded, probe = add_offer(arb, "before", self.choice)
        self.assertEqual(arb, self.arb)
        self.assertEqual(ready(arb), {"base"})
        self.assertEqual(ready(expanded), {"base", probe["question"]})
        self.assertFalse(probe["control"])
        self.assertEqual(probe["action"], dict(id=6, x=3, y=5))
        self.base["control"] = False
        self.assertEqual(ready(self.arb), {"base", "ops"})
        self.arb["branch_continuations"] = ["base"]
        self.assertEqual(ready(self.arb), {"base"})
        with self.assertRaises(ValueError):
            add_offer(expanded, "before", self.choice)

    def test_projection_keeps_full_menus_and_rejects_post_treatment_ballots(self):
        decision = dict(candidates=[dict(action=dict(id=2)), dict(action=dict(id=1))],
                        task_arbitration=self.arb, generated_reads=dict(reads=["a", "b"]),
                        generated_route=dict(offer=None, rebind=dict(status="none")))
        initial = project(decision, 1, {"expired"})
        self.assertEqual(initial["commands"], [[2, -1, -1], [1, -1, -1]])
        self.assertIn("candidates", initial["ballot"])
        self.assertIsNone(project(decision, 2, {"base"})["ballot"])
        with self.assertRaises(ValueError):
            project(decision, 3, set())
        with self.assertRaises(ValueError):
            project(decision, 1, {"base"})
        with self.assertRaises(ValueError):
            project(dict(decision, search_experiment={}), 1, set())
        self.base["search_probe"] = {}
        with self.assertRaises(ValueError):
            project(decision, 1, set())

    def test_native_comparison_binds_the_original_prefix_and_every_question(self):
        plan = dict(choice=self.choice, status="proposal", counts=dict(waiting=1))
        ballot = dict(old=["base"], new=["base", "probe"])
        row = dict(i=1, before="prefix", q="probe", ballot=ballot, **plan)
        check_native(row, 1, "prefix", plan, "probe", {"base"})
        for mutation in (dict(i=2), dict(before="later"), dict(q="other"), dict(choice=None),
                         dict(counts={}), dict(ballot=None), dict(ballot=dict(ballot, old=[])),
                         dict(ballot=dict(ballot, new=["probe"]))):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                check_native(dict(row, **mutation), 1, "prefix", plan, "probe", {"base"})

    def test_only_an_unchanged_ranked_exact_command_can_read_the_archived_response(self):
        vote = dict(ranked=True, selected=[6, 3, 5])
        self.assertTrue(can_compare(vote, self.choice, [6, 3, 5]))
        self.assertFalse(can_compare(dict(vote, ranked=False), self.choice, [6, 3, 5]))
        self.assertFalse(can_compare(vote, self.choice, [6, 3, 6]))
        self.assertFalse(can_compare(dict(vote, selected=[1, -1, -1]), self.choice, [1, -1, -1]))

    def test_an_incomplete_changed_or_extended_archive_never_passes(self):
        def encode(value):
            return (json.dumps(value)+"\n").encode()

        reset = dict(completion="confirmed", before_ref=None, event_id="first", sequence=1, action=dict(id=0))
        body = b"".join(map(encode, (dict(format=FORMAT, sessions=1), dict(kind="start", count=1, supervision="s"),
                                     dict(kind="receipt", event=reset, data={}))))
        sealed = body + encode(dict(kind="end", digest=sha256(body).hexdigest()))
        self.assertEqual(len(list(records(BytesIO(sealed)))), 1)
        for altered in (body, sealed.replace(b"first", b"later"), sealed+b"{}", sealed.replace(b"confirmed", b"sent")):
            with self.assertRaises(ValueError):
                list(records(BytesIO(altered)))

    def test_followup_is_checked_against_the_same_empty_feedback_control(self):
        base = dict(choice=dict(self.choice, values=[5]))
        history = {"problem": dict(event="prior", retired=None)}
        event = dict(before_ref="now", action=dict(id=6, x=3, y=5))

        def fit(memory, mode, audit=None):
            self.assertEqual(memory, history)
            if mode == "no_retention":
                return base
            return dict(choice=dict(self.choice, path="reuse", values=[4], fallback=5))

        row, = followup(fit, base, history, None, event)
        self.assertTrue(row["changed_read"])
        self.assertFalse(row["changed_offer"])
        self.assertIsNone(row["vote"])
        with self.assertRaisesRegex(ValueError, "no-retention"):
            followup(lambda *_: {}, base, history, None, event)

    def test_even_an_exact_companion_needs_an_independent_origin(self):
        vote = dict(ranked=True, selected=[6, 3, 5])
        choice = dict(self.choice, sources=["first"], sites=[1], ports=[2], values=[5], reference=3, fallback=5)
        event = dict(event_id="after", before_ref="now", action=dict(id=6, x=3, y=5))
        groups = dict(first="a", now="b", after="c")

        def observed(roots, ids=("first", "now")):
            return comparison(vote, choice, ids, roots, event, "continuous", dict(frame=[[[5]]]))

        self.assertEqual(observed(groups)["feedback"], 0)
        self.assertEqual(observed(groups)["net"], 1)
        self.assertIsNone(observed(dict(groups, first=None))["net"])
        self.assertIsNone(observed(dict(groups, after="b"))["feedback"])
        with self.assertRaises(ValueError):
            observed(groups, ("after", "first", "now"))
        with self.assertRaises(ValueError):
            observed(groups, ("now",))
