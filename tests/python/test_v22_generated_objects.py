from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_objects import GeneratedObjectAudit, counts, project, settle
from scripts.v22_generated_reads import original
from scripts.v22_operational import digest


def make(n, prior, frames, code=1):
    return original(dict(before_ref=f"e{n-1}", event_id=f"e{n}"), [code, -1, -1], np.asarray(prior),
                    [np.asarray(f) for f in frames])


def fixture():
    samples = [make(1, [1, 1, 0, 0], [[2, 2, 0, 0], [3, 3, 0, 0]]),
               make(2, [3, 3, 0, 0], [[1, 1, 0, 4]], code=2)]
    frame = np.array([1, 1, 0, 4])
    read = dict(seal="charged", before="e2", command=[1, -1, -1], anchor="e0", reads=["e0", "e1", "e2"],
                rows=[dict(sites=[1, 2], value=3, support=[1], status="known", conditions=dict(witnesses=[[]]))])
    return samples, frame, read


class Objects(TestCase):
    def test_distinct_whole_roles_and_partial_endpoint(self):
        samples, frame, read = fixture()
        read["rows"] = [dict(sites=[1], value=3, support=[1], status="known", conditions=dict(witnesses=[[]])),
                        dict(sites=[2], status="unseen")]
        plan = project(samples, frame, read, set())
        self.assertEqual(plan["calls"][0]["status"], "unbound")
        current = make(3, frame, [[4, 3, 0, 4]])
        credit = settle(plan, read, current, "e3", "continuous", set())["verdicts"][0]
        self.assertEqual(credit["terminal"], dict(status="refuted", correct=0, wrong=[1], missing=1, exchange=None))
        self.assertIsNone(credit["process"])
        read["rows"][0]["conditions"] = dict(witnesses=[[]])
        read["rows"][0]["value"] = 4
        read["rows"][1].update(status="known", value=3, support=[1], conditions=dict(witnesses=[[]]))
        plan = project(samples, frame, read, set())
        final = settle(plan, read, current, "e3", "continuous", set())
        self.assertEqual(final["verdicts"][0]["terminal"]["exchange"], [1, 2])
        self.assertEqual(counts(plan, final, 4)["distinguished_roles"], 1)

    def test_competing_paths_and_short_response(self):
        samples, frame, read = fixture()
        plan = project(samples, frame, read, set())
        self.assertEqual(plan["domains"], [[[1, 2]]])
        receipt = make(3, frame, [[2, 3, 1, 4]])
        withdrawn = set()
        result = settle(plan, read, receipt, "e3", "continuous", withdrawn)
        q, = plan["calls"]
        row, = result["verdicts"]
        self.assertEqual(row["process"]["wrong"], [2])
        self.assertEqual(row["process"]["missing"], 1)
        self.assertEqual(row["preservation"]["wrong"], [3])
        self.assertEqual(withdrawn, {q["path"], q["hold"]})
        self.assertEqual(project(samples, frame, read, withdrawn)["calls"][0]["status"], "withdrawn")
        samples.append(make(3, [1, 1, 0, 0], [[4, 4, 0, 0], [3, 3, 0, 0]]))
        read["rows"][0]["support"] = [1, 3]
        self.assertEqual([r["status"] for r in project(samples, frame, read, set())["calls"]],
                         ["ambiguous", "ambiguous"])
        other = project(samples, frame, read, withdrawn)["calls"]
        self.assertEqual([r["status"] for r in other], ["withdrawn", "issued"])

    def test_command_prior_external_input_and_equal_context(self):
        samples, frame, read = fixture()
        self.assertEqual(project(samples, frame, dict(read, command=[3, -1, -1]), set())["counts"]["matched"], 0)
        self.assertEqual(project(samples, samples[0].prior, read, set())["counts"]["same"], 1)
        self.assertEqual(project(samples, np.array([1, 4, 0, 4]), read, set())["counts"]["unrestored"], 1)
        samples.append(make(3, [1, 1, 1, 4], [[1, 1, 1, 4]]))
        conditions = dict(witnesses=[[[1, 3]]], guards=[[0, 3, 0]], status="complete", keys=[[1]], aliases=[[[0, 3, 0]]])
        read["rows"][0]["conditions"] = conditions
        q, = project(samples, frame, read, set())["calls"]
        self.assertEqual(q["guards"], [[1, 1, 3, 0, 3]])
        conditions["aliases"][0].append([0, 4, 4])
        q, = project(samples, frame, read, set())["calls"]
        self.assertEqual((q["guards"], q["aliases"]), ([], 1))

    def test_omission_resealed_damage_forged_scope_and_duplicate(self):
        samples, frame, read = fixture()
        plan = project(samples, frame, read, set())
        current = make(3, frame, [[1, 1, 0, 4], [3, 3, 0, 4]])
        settled = settle(plan, read, current, "e3", "continuous", set())
        event = dict(event_id="e3", before_ref="e2", action=dict(id=1), completion="confirmed")
        prior = dict(frame=[[frame.tolist()]], available_actions=[1, 2])
        data = dict(frame=[[w.tolist()] for w in current.windows])
        decision = dict(generated_reads=read, generated_objects=plan)
        check = dict(generated_objects=settled)
        audit = GeneratedObjectAudit()

        def verify(d, c):
            return audit.verify(samples, event, d, c, prior, data, "continuous")

        with self.assertRaisesRegex(ValueError, "obligation"):
            verify(dict(generated_reads=read), check)
        for key, value in (("members", [1]), ("sources", []), ("status", "withdrawn"), ("roles", [2])):
            damaged = deepcopy(plan)
            damaged["calls"][0][key] = value
            damaged["seal"] = digest({k: v for k, v in damaged.items() if k != "seal"})
            with self.assertRaisesRegex(ValueError, "obligation"):
                verify(dict(decision, generated_objects=damaged), check)
        with self.assertRaisesRegex(ValueError, "settlement"):
            verify(decision, dict(generated_objects=dict(settled, verdicts=[])))
        self.assertFalse(audit.invalid)
        self.assertEqual(verify(decision, check)["terminal_only"], 1)
        self.assertEqual(audit.invalid, {plan["calls"][0]["path"]})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            verify(decision, check)
