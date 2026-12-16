import unittest

from scripts.v19_recursive_review import recursive_report, recursive_service_step, retry_summary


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

    def test_prior_public_frame_survives_the_binding_lookup(self):
        action, key = dict(id=1), [1, -1, -1]
        event = dict(event_id="second", before_ref="first", action=action, completion="confirmed")
        binding = dict(self.binding, event="second", scope=True, matches=[dict(key=key, events=["first"])])
        self.check["coverage"]["domain"]["context_coverage"]["new_binding"] = False
        candidate = dict(reason="retry", role=[1, 2], frontier=[1, 0], destination=[1, 1],
                         executes_contact=False, terminal_contact_step={"from": [1, 1]},
                         contact_trial=dict(binding="b", terminal=1, current=True),
                         contact=dict(conditions=dict(signature=2), selected_at="first"))
        arb = dict(spatial_start_version=4, served=["q"],
                   candidates=[dict(source="spatial", reason="retry", question="q", action=action)])
        decision = dict(task_arbitration=arb, contact_candidate=candidate, spatial_experiment=candidate)
        check = dict(self.check, spatial_feedback=dict(event="second", first_landing=[1, 1], after=[1, 1]))
        context = dict(levels_completed=3)
        service = recursive_service_step(decision, check, event, binding, prior=context, response=context)
        self.assertEqual(service["previous"], ["first"])
        self.assertEqual(service["contact"]["level"], 3)
        self.assertTrue(service["contact"]["matched"])
        # Independent transfer reviews without public frames remain supported.
        service = recursive_service_step(decision, check, event, binding)
        self.assertNotIn("level", service["contact"])

    def test_preparation_never_counts_as_reading_the_object(self):
        request = dict(kind="role_readout", scope="s", witness=dict(reader=None, reason="outside_frame", origins=[[]]),
                       service=dict(stage="preparation_scheduled", served=["prep"]))
        decision = dict(discovery_obligations=[request])
        event = dict(event_id="first", action=dict(id=1), completion="confirmed")
        step = recursive_service_step(decision, self.check, event, self.binding)
        self.assertEqual(step["role_readouts"][0]["readouts"], 0)
        with self.assertRaises(ValueError):
            recursive_service_step(decision, self.check, dict(event, completion="pending"), self.binding)

    def test_terminal_receipt_is_linked_through_exact_preparations(self):
        start = dict(event="start", before="signal", selected_at="signal", step=2, binding="x", current=True,
                     signature=15, point=[1, 0], terminal_from=[1, 1], terminal=1, priority=dict(command_changed=False),
                     rejections=[dict(event="blocked", signature=13)], paid=True, endpoint=False, level=0,
                     level_after=0, matched=True, origin=[2, 2], after=[2, 1], destination=[2, 1], action={"id": 1})
        hop = dict(start, event="hop", before="start", step=3, origin=[2, 1], after=[1, 1], destination=[1, 1])
        del hop["priority"], hop["rejections"]
        end = dict(hop, event="end", before="hop", step=4, endpoint=True, origin=[1, 1], destination=[1, 0],
                   after=None, matched=None, outcome="progress", level_after=1)
        events = ["signal", "start", "hop", "end"]

        def run(last=end, middle=hop, order=events):
            return retry_summary(order, dict(start=start, hop=middle, end=last))

        self.assertEqual(run(order=events[:3])["retry_paths"][0]["status"], "open")
        result = run()
        self.assertEqual(result["terminal_retries"], 1)
        self.assertEqual(result["retry_paths"][0]["preparation"], [2, 3])
        self.assertEqual(result["retry_progress"], 1)
        self.assertEqual(run(dict(end, outcome=None))["verified_terminal_retries"], 0)
        refreshed = dict(end, selected_at="hop", continued="confirmation2")
        linked = dict(hop, continued="confirmation1", prepared="confirmation2")
        self.assertEqual(run(refreshed, linked)["terminal_retries"], 0)
        start.update(prepared="confirmation1")
        verified = run(refreshed, linked)
        self.assertEqual(verified["retry_progress"], 1)
        self.assertEqual(verified["retry_paths"][0]["verified_preparation_links"], 2)
        self.assertEqual(verified["retry_paths"][0]["terminal_selected_at"], "hop")
        for other in (dict(continued="wrong"), dict(selected_at="old"), dict(current=False)):
            self.assertEqual(run(dict(refreshed, **other), linked)["terminal_retries"], 0)
        for other in (dict(prepared="wrong"), dict(selected_at="start"), dict(continued=None)):
            self.assertEqual(run(refreshed, dict(linked, **other))["terminal_retries"], 0)
        self.assertEqual(run(dict(end, outcome="blocked", level_after=0))["retry_progress"], 0)
        for change in (dict(paid=False), dict(selected_at="x"), dict(origin=[5, 5]), dict(current=False),
                       dict(before="old"), dict(binding="y"), dict(signature=13), dict(after=[4, 5])):
            self.assertEqual(run(middle=dict(hop, **change))["terminal_retries"], 0)
        for change in (dict(action={"id": 2}), dict(level_after=0), dict(destination=[9, 9])):
            with self.assertRaises(ValueError):
                run(dict(end, **change))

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
