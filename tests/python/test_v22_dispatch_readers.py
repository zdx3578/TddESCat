"""Only the paid public role may appear in the official reader audit."""
import unittest

from tests.bench.v22_dispatch_readers import reconcile, scope_stats, summary


def release():
    actual = dict(event="next", opened="origin", key="K", old=2, prior=4, current=3, actual=0, avoided=4)
    src = dict(service="served", step=1, event="origin", command=[2, -1, -1],
               effect=dict(id="projection"), reused=actual, markers=dict(same_role="next"))
    record = dict(kind="experiment", selected=src["command"], proposed=src["command"], effect="projection",
                  served=True, reused=dict(actual, step=2), direct=True, companion=False)
    issued = dict(step=1, event=src["event"], request=record)
    return [issued, dict(step=2, event="next")], [src]


class Dispatch(unittest.TestCase):
    def test_prohibit_non_experiment_reusing_unrelated_evidence(self):
        invoices, observed = release()
        reconcile(invoices, observed)
        with self.assertRaises(ValueError):
            reconcile(invoices, [])
        with self.assertRaises(ValueError):
            reconcile(invoices, [dict(observed[0], command=[3, -1, -1])])
        invoices[0]["request"]["kind"] = "prepare"
        with self.assertRaises(ValueError):
            reconcile(invoices, observed)

    def test_prohibit_charging_the_follow_up_twice(self):
        invoices, observed = release()
        with self.assertRaises(ValueError):
            reconcile(invoices, observed*2)
        invoices[0]["request"]["reused"]["avoided"] += 1
        with self.assertRaises(ValueError):
            reconcile(invoices, observed)

    def test_zero_opportunities_are_kept(self):
        fields = {"first", "same_command", "same_members", "same_role"}
        viewed = {k: dict(links=[], totals=dict(links=0, readers=0)) for k in fields}
        batch = dict(steps=32, services={}, closures={}, channels=viewed, experiments=[])
        result = summary(batch)
        self.assertEqual(result["counts"]["steps"], 32)
        self.assertEqual(result["counts"]["offered"], 0)
        self.assertEqual(set(result["channels"]), fields)

    def test_absent_meeting_is_never_zero_loss(self):
        self.assertEqual(scope_stats([], "single"), dict(available=0, unknown=0))
        self.assertEqual(scope_stats([dict(record=dict(confirmation=None))], "confirmation"),
                         dict(available=0, unknown=1))


if __name__ == "__main__":
    unittest.main()
