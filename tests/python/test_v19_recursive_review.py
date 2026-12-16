import unittest

from scripts.v19_recursive_review import recursive_report, recursive_service_step


class RecursiveReview(unittest.TestCase):
    def setUp(self):
        self.first = dict(event="first", action=dict(id=1))
        self.second = dict(event="second", action=dict(id=1))
        self.binding = dict(event="first", scope=False, parameters=False, matches=[],
                            withdrawals=[], trials=[], epochs=[], work=0)
        self.check = dict(coverage=dict(domain=dict(context_coverage=dict(
            new_binding=True, confirmed_key=[1, -1, -1]))))
        self.first["recursive_service"] = recursive_service_step(
            {}, self.check, dict(event_id="first", action=dict(id=1), completion="confirmed"), self.binding)

    def test_count_the_reader_separately_from_eligibility_and_repetition(self):
        a = dict(self.binding, event="second", scope=True, matches=[dict(key=[1, -1, -1], events=["first"])])
        event = dict(event_id="second", action=dict(id=1), completion="confirmed")
        with self.assertRaises(ValueError):
            recursive_service_step({}, self.check, event, a)
        self.check["coverage"]["domain"]["context_coverage"]["new_binding"] = False
        self.second["recursive_service"] = recursive_service_step({}, self.check, event, a)
        self.second["family_service"] = [dict(stage="not_selected", paid=False)]
        summary = recursive_report([self.first, self.second])
        self.assertEqual(summary["actions"], 2)
        self.assertEqual(summary["eligible_commands"], 1)
        self.assertEqual(summary["repeated_commands"], 1)
        self.assertEqual(summary["family_paid"], 0)
        self.assertEqual(summary["holdouts"], 0)
        with self.assertRaises(ValueError):
            recursive_report([self.first, self.first])
        with self.assertRaises(ValueError):
            recursive_report([self.first, {}])
        self.assertIsNone(recursive_report([{}]))

    def test_preparation_never_counts_as_reading_the_object(self):
        request = dict(kind="role_readout", scope="s", witness=dict(reader=None, reason="outside_frame", origins=[[]]),
                       service=dict(stage="preparation_scheduled", served=["prep"]))
        decision = dict(discovery_obligations=[request])
        event = dict(event_id="first", action=dict(id=1), completion="confirmed")
        step = recursive_service_step(decision, self.check, event, self.binding)
        self.assertEqual(step["role_readouts"][0]["readouts"], 0)
        with self.assertRaises(ValueError):
            recursive_service_step(decision, self.check, dict(event, completion="pending"), self.binding)

    def test_changed_priority_is_not_a_second_terminal_receipt(self):
        contact = dict(binding="binding", signature=1, point=[2, 3], terminal=1, event="first",
                       action=self.first["action"], paid=True, endpoint=True, outcome="blocked")
        self.first["recursive_service"]["contact"] = contact
        retry = dict(contact, event="second", signature=2, endpoint=False, outcome=None,
                     rejections=[dict(event="first", signature=1)], priority=dict(command_changed=True))
        self.second["recursive_service"] = dict(self.first["recursive_service"],
            binding=dict(self.binding, event="second"), contact=retry)
        rows = [self.first, self.second]
        summary = recursive_report(rows)
        self.assertEqual((summary["priority_changes"], summary["paid_retries"], summary["terminal_retries"]),
                         (1, 1, 0))
        for change in (dict(binding="elsewhere"), dict(signature=1), dict(terminal=4), dict(point=[3, 2])):
            self.second["recursive_service"]["contact"] = dict(retry, **change)
            with self.assertRaises(ValueError):
                recursive_report(rows)
        self.second["recursive_service"]["contact"] = retry
        with self.assertRaises(ValueError):
            recursive_report([self.second])
        contact["outcome"] = "progress"
        with self.assertRaises(ValueError):
            recursive_report(rows)
