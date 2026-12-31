"""Role gluing must keep ambiguity out of the published program."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_open_programs import RoleProgramAudit
from scripts.v21_role_interfaces import check_role_pushout, resolution, role_questions
from scripts.v21_unclaimed import ObservationAudit, answer, omissions


class RoleResolutionTests(unittest.TestCase):
    def setUp(self):
        self.c = dict(ref="c", event="e", before="x", after="y", complete=True,
                      ports=[dict(ref=k, phase=p, sort=s) for k, p, s in (
                          ("e", "event", "Event"), ("x", "before", "RoleBefore"), ("y", "after", "RoleAfter"))],
                      incidence=[["e", "x"], ["x", "y"]], rows=[dict(x=1, y=True), dict(x=1, y=1)])

    def test_shared_occurrences_preserve_private_parallel_roles(self):
        span = dict(version=2, edges=[[1, 2], [1, 3], [1, 4], [5, 3], [3, 4], [3, 4]],
                    legs=[[1, 2, 3, 4, 5], [1, 2, 3, 4, 6]])
        vertices = dict(e=1, a=2, b=3, c=4, p=5)
        parts = [dict(incidence=[("e", "a"), ("e", "b"), ("e", "c"), ("p", "b"), ("b", "c")])
                 for _ in range(2)]
        check_role_pushout(parts, vertices, span)
        for invalid in (None, dict(span, version=1), dict(span, legs=span["legs"][:1]),
                        dict(span, legs=span["legs"][:1]*2), dict(span, edges=span["edges"][:-1]),
                        dict(span, edges=span["edges"][:-1]+[[4, 3]]),
                        dict(span, legs=[[True, 2, 3, 4, 5], span["legs"][1]])):
            with self.assertRaises(ValueError):
                check_role_pushout(parts, vertices, invalid)
        parts[1]["incidence"][2] = ("c", "e")
        with self.assertRaises(ValueError):
            check_role_pushout(parts, vertices, span)

    def test_joined_not_marginal(self):
        d = resolution([self.c])
        self.assertEqual((d["status"], d["common"], d["basis"]), ("ambiguous", {"x": 1}, ["y"]))
        d = resolution([self.c, dict(self.c, ref="other", rows=[dict(x=1, y=True)])])
        self.assertEqual(d["status"], "bound")
        self.assertIs(d["common"]["y"], True)
        self.assertEqual(resolution([dict(self.c, distinct=[["x", "y"]])]), d)
        for rows in ([], [dict(x=1)], [dict(x=1, y=None)], [dict(x=1, y=2)]):
            d = resolution([dict(self.c, rows=rows, complete=False)])
            self.assertEqual((d["status"], d["common"]), ("unknown", {}))

    def test_only_joint_states_are_distinguished(self):
        shared = dict(self.c, rows=[dict(x=a, y=b) for a, b in ((1, 1), (2, 1), (2, 2))])
        result = resolution([shared])
        self.assertEqual((result["basis"], result["cases"], result["distinguished"]), (["x", "y"], 3, 3))
        self.assertEqual(resolution([self.c, dict(shared, ref="d", event="o")])["conflict"]["reason"],
                         "different_event")

    @unittest.skipUnless(os.environ.get("TDDE_ROLE_CASES"), "Julia role witnesses")
    def test_independent_role_cases_and_observed_rebinding(self):
        path = Path(os.environ["TDDE_ROLE_CASES"])
        for item in json.loads(path.read_bytes()):
            self.assertEqual(resolution(item["contracts"]), item["result"])
        case = json.loads(Path(str(path)+".public").read_bytes())
        event, evidence = case["event"], case["evidence"]

        def frame(*xs):
            board = [[0]*14 for _ in range(7)]
            for x in xs:
                board[2][x] = 3
            return dict(frame=[board], guid="s", game_id="game", levels_completed=0, state="NOT_FINISHED",
                        available_actions=[1, 2])
        left, right = frame(2, 8), frame(4, 10)
        self.assertEqual(role_questions(evidence, event, left, right), [case["q"]])
        with self.assertRaises(ValueError):
            role_questions(evidence, event, left, frame(4))
        check = dict(evidence=dict(evidence, residual=[]), coverage={"confirmation_group": "g1"})
        opened = omissions(left, right, event, {"unclaimed_version": 2}, check)
        roles = [r for r in opened["rows"] if r["spec"]["kind"] == "role_destination"]
        self.assertEqual(roles, case["opened"]["rows"])
        self.assertFalse(any(r in omissions(left, right, event, {}, check)["rows"] for r in roles))
        audit = ObservationAudit()
        audit.settle(left, right, event, {"unclaimed_version": 2}, check, [])
        spec = case["q"]["spec"]
        for xs, value in (((4,), 1), ((10,), 2), ((6,), None), ((4, 5), None), ((4, 10), 0)):
            self.assertEqual(answer(spec, frame(2), frame(*xs), event, []), value)
        self.assertFalse(any(p["spec"] == spec for p in audit.pending(left, "r3")))
        self.assertEqual(audit.facts[case["probe"]["scope"]].keys(), set(case["probe"]["facts"]))

    def test_ambiguous_job_cannot_be_closed_or_silently_dropped(self):
        session = dict(role_resolution_version=1, open_program_version=1, unclaimed_version=2)
        event = dict(event_id="r2", before_ref="r1", action=dict(id=1))
        check = dict(evidence=dict(public_delta={}, alternatives=[]))
        failure = dict(event="r2", before="r1", action=event["action"], interfaces=[self.c],
                       result=resolution([self.c]))
        job = dict(open_program_version=1, role_resolution_version=1, bindings={}, role_questions={},
                   dispositions={"r2": "unresolved_effect_interfaces"}, scope_complete=False,
                   interface_failures={"r2": failure})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "learning" / "job-000001" / "observations.json"
            path.parent.mkdir(parents=True)

            def verify(current):
                path.write_text(json.dumps(current))
                audit = RoleProgramAudit(root, session, True)
                audit.observe(event, check)
                return audit.report()
            self.assertEqual(verify(job)["multiple"], 1)
            forged = deepcopy(job)
            forged["interface_failures"]["r2"]["interfaces"][0]["rows"].pop()
            for invalid in (forged, dict(job, scope_complete=True), dict(job, interface_failures={}),
                            dict(job, role_questions={"r2": [1]})):
                with self.assertRaises(ValueError):
                    verify(invalid)
