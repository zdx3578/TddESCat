import copy
import unittest

from tddesc_compute.spectral_history import spectral_history
from tddesc_compute.worker import digest


class ProspectiveHistoryTest(unittest.TestCase):
    def setUp(self):
        self.episodes = [{"origin": "root", "steps": [{"input": "1:-1:-1", "output": "same", "event": "pilot"}]}]

    def opportunity(self, status="completed", output="same", action="1:-1:-1", next_action=None):
        n = len(self.episodes)
        start = f"start-{n}"
        record = {"format": "frozen-history-protocol/v1", "model_ref": "f" * 64, "column": 0,
                  "source": "pilot", "origin": "root", "context": "root", "start": start, "level": 0, "history": [],
                  "prefix": digest(["controlled-history-prefix", "root"]), "scopes": {},
                  "projection": "all_declared_action_prefixes", "question": "d" * 64,
                  "steps": [[action, "same"], [next_action or action, "same"]], "prediction": "a" * 64, "status": status,
                  "reason": {"deviated": "not_selected", "terminated": "game_over"}.get(status), "receipts": []}
        record["ticket"] = digest({"model_ref": record["model_ref"], "column": 0, "before_ref": start})
        count = 1 if status in {"terminated", "continuation"} else 2
        steps = []
        for j in range(count):
            event = f"event-{n}-{j}"
            actual = {"input": record["steps"][j][0], "output": output if j else "same", "event": event}
            selected = status != "deviated" or not j
            record["receipts"].append({**actual, "command": f"command-{n}-{j}", "before": start,
                                       "boundary": "game_over" if status == "terminated" else None,
                                       "selected": selected, "applied": selected, "prediction": record["prediction"]})
            steps.append(actual)
            start = event
        self.episodes.append({"origin": "root", "steps": steps})
        return record

    def block(self, records):
        observational = spectral_history(self.episodes)
        full = spectral_history(self.episodes, prospective_tests=records)
        result = full.pop("prospective_identification")
        self.assertEqual(full, observational)
        self.assertEqual(full["intervention_control"], "unqualified")
        return result["blocks"][0], result["overlapping_tickets"]

    def test_frozen_construction_and_later_same_protocol_qualify_one_query(self):
        records = [self.opportunity() for _ in range(3)]
        block, duplicates = self.block(records[::-1])
        self.assertEqual(duplicates, [])
        self.assertEqual(block["training_tickets"], [r["ticket"] for r in records[:2]])
        self.assertEqual(block["validation_tickets"], [records[2]["ticket"]])
        query, = block["queries"]
        self.assertEqual(query["status"], "qualified")
        self.assertAlmostEqual(query["probability"], 1.0)
        self.assertAlmostEqual(query["heldout_log_loss"], 0.0)
        self.assertEqual(query["later_tickets"], [records[2]["ticket"]])
        self.assertEqual(query["fit"]["rank"], 1)
        shift, = query["shifted_cells"]
        self.assertEqual([len(cell["observed"][0]["events"]) for cell in shift["cells"]], [1, 2])
        self.assertEqual({r["ticket"] for r in shift["cells"][1]["observed"]}, set(block["training_tickets"]))

    def test_deviation_early_terminal_and_continuation_keep_unknown_risk(self):
        records = [self.opportunity(status) for status in ("completed", "deviated", "terminated", "continuation", "completed")]
        block, _ = self.block(records)
        short, long = block["matrix"][0]["cells"]
        self.assertEqual(short["probability"], 1.0)
        self.assertEqual(long["opportunities"], 4)
        self.assertEqual(len(long["observed"]), 1)
        self.assertEqual({r["reason"] for r in long["missing"]}, {"not_selected", "game_over", "continuation"})
        self.assertTrue(all(len(row["events"]) == 1 for row in long["missing"]))
        self.assertIsNone(long["probability"])
        self.assertEqual(block["queries"][0]["reason"], "missing_controlled_response")
        self.assertEqual(block["queries"][0]["required_protocols"], [records[0]["steps"]])

    def test_overlapping_window_cannot_supply_independent_measurements(self):
        records = [self.opportunity() for _ in range(3)]
        duplicate = copy.deepcopy(records[0])
        duplicate["model_ref"] = "e" * 64
        duplicate["ticket"] = digest({"model_ref": duplicate["model_ref"], "column": 0, "before_ref": duplicate["start"]})
        block, overlapping = self.block([*records, duplicate])
        self.assertEqual(set(overlapping), {records[0]["ticket"], duplicate["ticket"]})
        cell = block["matrix"][0]["cells"][1]
        self.assertEqual({m["ticket"] for m in cell["missing"]}, set(overlapping))
        self.assertEqual([m["ticket"] for m in cell["observed"]], [records[1]["ticket"]])
        self.assertIsNone(cell["probability"])

    def test_later_only_and_new_response_do_not_qualify(self):
        records = [self.opportunity(), self.opportunity(), self.opportunity(output="new")]
        block, _ = self.block(records)
        self.assertEqual(block["queries"][0]["reason"], "unpredicted_later_protocol_output")
        self.assertNotIn("operators", block["queries"][0])
        records[-1]["steps"][-1][-1] = "separately-declared"
        block, _ = self.block(records)
        self.assertEqual({q["reason"] for q in block["queries"]},
                         {"missing_later_same_protocol", "missing_earlier_same_protocol"})
        self.assertTrue(all(q["required_protocols"] == [q["steps"]] for q in block["queries"]))

    def test_missing_initial_action_and_shift_request_exact_commands(self):
        single = self.opportunity(action="2:-1:-1")
        single["steps"] = single["steps"][:1]
        single["receipts"] = single["receipts"][:1]
        longer = [self.opportunity(next_action="2:-1:-1") for _ in range(3)]
        block, _ = self.block(longer)
        query, = block["queries"]
        self.assertEqual(query["reason"], "missing_controlled_one_step_domain")
        self.assertEqual(query["required_protocols"], [[["2:-1:-1", "same"]]])
        with self.assertRaisesRegex(ValueError, "invalid declared horizon"):
            self.block([single, *longer])
        single["controlled_requirement"] = {"reason":query["reason"]}
        block, _ = self.block([single, *longer])
        measured = next(q for q in block["queries"] if q["steps"] == longer[0]["steps"])
        self.assertEqual(measured["reason"], "missing_controlled_shift")
        self.assertTrue(all(len(shift)==3 and shift[1:]==measured["steps"]
                            for shift in measured["required_protocols"]))
        self.assertEqual({tuple(shift[0]) for shift in measured["required_protocols"]},
                         {("1:-1:-1","same"),("2:-1:-1","same")})

    def test_unrelated_parameterized_query_does_not_borrow_control(self):
        ids = [self.opportunity(action=action, status=status) for action, status in
               (("6:6:8", "completed"), ("6:6:9", "completed"), ("6:6:8", "completed"),
                ("6:6:9", "terminated"), ("6:6:8", "completed"), ("6:6:9", "completed"))]
        block, _ = self.block(ids)
        by_action = {q["steps"][0][0]: q for q in block["queries"]}
        self.assertEqual(by_action["6:6:8"]["status"], "qualified")
        self.assertEqual(by_action["6:6:9"]["reason"], "missing_controlled_response")

    def test_marginal_disagreement_preserves_both_measured_protocols(self):
        longer = self.opportunity()
        single = self.opportunity()
        single["steps"] = single["steps"][:1]
        single["receipts"] = single["receipts"][:1]
        single["controlled_requirement"] = {"reason":"missing_controlled_one_step_domain"}
        single["receipts"][0]["output"] = "different"
        self.episodes[-1]["steps"][0]["output"] = "different"
        later = self.opportunity()
        block, _ = self.block([longer,single,later])
        query = next(q for q in block["queries"] if q["steps"] == longer["steps"])
        self.assertEqual(query["reason"], "inconsistent_controlled_shift_marginal")
        comparison = query["comparison"]
        self.assertEqual((comparison["direct"],comparison["shifted"]),(0.5,0.0))
        self.assertEqual(query["required_cells"], [dict(prefix=query["prefix"],steps=steps)
                                                 for steps in (comparison["shift"][:1],comparison["shift"])])
        self.assertNotIn("operators",query)

    def test_operator_rank_requests_the_other_measured_prefix(self):
        longer = self.opportunity()
        single = self.opportunity()
        single["steps"] = single["steps"][:1]
        single["receipts"] = single["receipts"][:1]
        single["controlled_requirement"] = {"reason":"missing_controlled_one_step_domain"}
        single["receipts"][0]["output"] = "different"
        self.episodes[-1]["steps"][0]["output"] = "different"
        prefix_step = dict(input="2:-1:-1",output="anchor",event="original-prefix")
        self.episodes[-1]["steps"].insert(0,prefix_step)
        single["history"] = [prefix_step]
        single["start"] = prefix_step["event"]
        single["receipts"][0]["before"] = single["start"]
        single["prefix"] = digest([longer["prefix"],prefix_step["input"],prefix_step["output"]])
        single["ticket"] = digest(dict(model_ref=single["model_ref"],column=single["column"],before_ref=single["start"]))
        later = self.opportunity()
        block, _ = self.block([longer,single,later])
        query = next(q for q in block["queries"] if q["steps"] == longer["steps"])
        self.assertEqual(query["reason"], "unclosed_controlled_operator")
        self.assertEqual(query["fit"]["rank"],2)
        self.assertEqual({r["prefix"] for r in query["required_cells"]},{single["prefix"]})
        self.assertEqual({len(r["steps"]) for r in query["required_cells"]},{2})
        self.assertEqual(len(query["required_cells"]),4)

    def test_unclosed_shift_requests_a_previously_executed_successor_prefix(self):
        earlier = self.opportunity(output="different")
        block, _ = self.block([earlier])
        query, = block["queries"]
        self.assertEqual(query["reason"],"unclosed_controlled_operator")
        head = earlier["steps"][0]
        parent = earlier["prefix"]
        child = digest([parent,*head])
        first, last = [r["event"] for r in earlier["receipts"]]
        self.assertEqual(query["basis_extension"],dict(parent=parent,prefix=child,head=head,
            ticket=earlier["ticket"],first_event=first,source=last))
        self.assertEqual(query["required_cells"],[dict(prefix=child,steps=word)
                                                 for word in ([head],earlier["steps"])])
        self.assertGreater(query["fit"]["shifted_support"][0]["closure_residual"],0)
        self.assertNotIn("operators",query)

    def test_independent_later_response_requests_a_new_observed_output(self):
        first, second, later = [self.opportunity(output=o) for o in ("same","same","different")]
        block, _ = self.block([first,second,later])
        query, = block["queries"]
        self.assertEqual(query["reason"],"unpredicted_later_protocol_output")
        events = [r["event"] for r in later["receipts"]]
        actual = [[r["input"],r["output"]] for r in later["receipts"]]
        self.assertEqual(query["later_counterexample"],dict(ticket=later["ticket"],events=events,likelihood=None))
        self.assertEqual(query["required_cells"],[dict(prefix=later["prefix"],steps=actual)])
        self.assertIn("operators",query["counterexample_fit"])
        self.assertNotIn("operators",query)


if __name__ == "__main__":
    unittest.main()
