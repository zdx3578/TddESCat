"""Separate paid results, binding dependencies and actual use of a prior resolution."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_queries import verify_batch
from scripts.v21_query_lineage import QueryLineage, dimensions, reuse
from scripts.v21_receipt_dimensions import ReceiptAudit
from tests.python.test_v21_effect_readers import effect_prefix

VERSION = "mechanism-" + "a" * 64
OTHER = "mechanism-" + "b" * 64


def packet(step):
    """A previously audited zero and an unread sibling. The follow-up reopens only the sibling."""
    first = step == 1
    event, before = f"e{step}", f"e{step-1}"
    action = dict(id=6, x=2, y=4)
    row = dict(step=step, event=event, before=before, action=action, group="g", menu=[6])
    answers = [dict(requirement=dict(kind="exact", port=i), value=None, gap="open_branch") for i in (1, 2)]
    ports = [dict(reader=f"reader-{i}") for i in (1, 2)]
    duties = [dict(key="a", rejection=1, use=1, attempt="old", status="due" if first else "resolved",
                   previous=None if first else "e1"),
              dict(key="b", rejection=1, use=2, attempt=event, status="due", previous=None)]
    readers = ["reader-1", "reader-2"] if first else ["reader-2"]
    plan = dict(projection=dict(answers=answers), ports=ports)
    binding = dict(action=action, duties=duties, reads=["e1"] if not first else [], readers=readers,
                   rejections=[dict(evidence=dict(rule="local"), condition=dict(version=VERSION, reads=[]), plan=plan)])
    attempt = dict(id="request", request=dict(use="local_effect", action=action), reason="unresolved_joint_output",
                   before=before, previous=None if first else "e0", pending_since="e0", change="first" if first else
                   "inputs_changed", version=event, attempt=step, bindings=[binding])
    p = dict(question="question", action=action, served=True, selected=True, requests=["request"], readers=readers)
    batch = dict(effect_query_version=1, before=before, proposals=[p], attempts=[attempt], changed=False,
                 without=dict(action=action))
    checks = ([dict(duty=1, value=0, verdict="observed"), dict(duty=2, value=None, verdict="unread")] if first
              else [dict(duty=2, value=False, verdict="observed")])
    outcome = dict(id="request", status="partial" if first else "observed", readers=readers, checks=checks,
                   complete=not first, remaining=[2] if first else [])
    result = dict(event=event, question="question", requests=["request"], outcomes=[outcome],
                  observations=[dict(id=i, excluded=[]) for i in readers])
    return row, dict(action=action, query_batch=batch), dict(action=action, event_ref=event, query_results=[result])


class LineageTests(unittest.TestCase):
    def test_one_service_can_resolve_one_use_and_keep_another_pending(self):
        history = QueryLineage()
        for i in (1, 2):
            history.observe(*packet(i), True)
        result = history.report()
        self.assertEqual(result["lineages"][0]["first_gap"]["step"], 1)
        self.assertEqual(result["steps"][0]["services"][0]["uses"]["remaining"], ["b"])
        self.assertEqual(result["steps"][1]["services"][0]["uses"]["remaining"], [])
        self.assertEqual(result["counts"]["check_verdicts"], {"observed": 2, "unread": 1})
        self.assertEqual(result["counts"]["next_choice_used_resolution"], 1)
        self.assertEqual(result["counts"]["confirmation_groups"], 1)
        self.assertEqual(result["counts"]["service_events"], 2)
        self.assertEqual(result["counts"]["changed"], 0)
        self.assertIsNone(result["counts"]["measured_value_use"])

    def test_shared_readers_are_one_event_and_one_set_of_observations(self):
        history = QueryLineage()
        row, decision, check = packet(1)
        batch, result = decision["query_batch"], check["query_results"][0]
        batch["attempts"].append(dict(batch["attempts"][0], id="other", request=dict(use="first_instruction")))
        batch["proposals"][0]["requests"].append("other")
        result["requests"].append("other")
        result["outcomes"].append(dict(result["outcomes"][0], id="other"))
        history.observe(row, decision, check, True)
        counts = history.report()["counts"]
        self.assertEqual((counts["request_services"], counts["service_events"], counts["observation_rows"]), (2, 1, 2))
        with self.assertRaises(ValueError):
            history.observe(row, decision, check, True)
        result["observations"].append(result["observations"][0])
        with self.assertRaises(ValueError):
            QueryLineage().observe(row, decision, check, True)

    def test_same_event_reference_is_insufficient_for_next_choice(self):
        first = packet(1)
        history = QueryLineage()
        history.observe(*first, True)
        prior = history.active["request"]["paid"]
        batch = packet(2)[1]["query_batch"]
        b = batch["attempts"][0]["bindings"][0]
        p = batch["proposals"][0]
        for alt, before, retired in [(None, "e1", {}), (dict(p, selected=False), "e1", {}),
                                     (dict(p, readers=["reader-1"]), "e1", {}),
                                     (dict(p, readers=["reader-1", "reader-2"]), "e1", {}),
                                     (p, "later", {}), (p, "e1", {VERSION: dict(step=1)})]:
            self.assertFalse(reuse(b, prior, alt, before, retired)[0]["next_choice_used_resolution"])
        with self.assertRaises(ValueError):
            reuse(dict(b, action=dict(id=6, x=4, y=2)), prior, p, "e1", {})
        with self.assertRaises(ValueError):
            reuse(b, {}, p, "e1", {})
        for mutation in (dict(previous="e2"), dict(key="b"), dict(status="waiting")):
            changed = deepcopy(b)
            changed["duties"][0].update(mutation)
            with self.assertRaises(ValueError):
                reuse(changed, prior, p, "e1", {})

    def test_boundary_or_withdrawal_cannot_become_fresh_authority(self):
        history = QueryLineage()
        history.observe(*packet(1), False)
        with self.assertRaises(ValueError):
            history.observe(*packet(2), True)
        history = QueryLineage()
        row, d, c = packet(1)
        c["revisions"] = [dict(withdrawn=VERSION, event_ref="e1", replacement=OTHER)]
        history.observe(row, d, c, True)
        history.observe(*packet(2), True)
        self.assertEqual(history.report()["counts"]["next_choice_used_resolution"], 0)
        self.assertEqual(history.report()["counts"]["mechanism_revisions"], 1)

    def test_version_is_not_the_rule_or_a_sibling_mechanism(self):
        history = QueryLineage()
        row, decision, check = packet(1)
        check["revisions"] = [dict(withdrawn=OTHER, event_ref="e1", replacement=VERSION)]
        history.observe(row, decision, check, True)
        history.observe(*packet(2), True)
        self.assertEqual(history.report()["counts"]["next_choice_used_resolution"], 1)
        for invalid in ("local", "", OTHER, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                history = QueryLineage()
                history.observe(*packet(1), True)
                row, decision, check = packet(2)
                rejection = decision["query_batch"]["attempts"][0]["bindings"][0]["rejections"][0]
                rejection["condition"] = dict(version=invalid, reads=[]) if invalid is not None else None
                history.observe(row, decision, check, True)

    def test_port_retains_its_reading_but_cannot_restore_a_retired_parent(self):
        from tests.bench.v14_computation_process import digest
        history = QueryLineage()
        for step in (1, 2):
            row, decision, check = packet(step)
            decision["query_batch"]["effect_query_version"] = 2
            binding = decision["query_batch"]["attempts"][0]["bindings"][0]
            rejection = binding["rejections"][0]
            rejection["evidence"].update(command=[6, 2, 4], effects=[{}, {}])
            ports = [dict(rule="local", command=[6, 2, 4], port=i, support=[], refuted=[], unknown=[],
                          status="insufficient", branches=[]) for i in (1, 2)]
            rejection["condition"] = dict(version=VERSION if step == 1 else OTHER, reads=[],
                ports=[dict(p, applicable="unknown_truth", version=digest(p)) for p in ports])
            if step == 1:
                check["revisions"] = [dict(withdrawn=VERSION, event_ref="e1", replacement=OTHER)]
            else:
                saved = dict(key="a", event="e1", value=0, verdict="observed")
                binding["duties"][0]["rechecked"] = dict(saved, seal=digest(saved))
            history.observe(row, decision, check, True)
        link, = history.report()["steps"][1]["attempts"][0]["bindings"][0]["uses"]
        self.assertEqual(link["source_version"], VERSION)
        self.assertEqual(link["current_version"], OTHER)
        self.assertEqual(link["port_version"], digest(ports[0]))
        self.assertEqual(link["retired"]["withdrawn"], VERSION)
        self.assertFalse(link["next_choice_used_resolution"])
        self.assertEqual(history.report()["counts"]["measured_value_use"], 0)
        rejection["condition"]["ports"][0]["version"] = digest(ports[1])
        with self.assertRaisesRegex(ValueError, "Changed effect role"):
            reuse(binding, history.active["request"]["paid"], None, "e1", history.retired)

    def test_retired_slot_proof_cannot_be_reused_after_a_boundary(self):
        history = QueryLineage()
        row, d, c = packet(1)
        attempt = d["query_batch"]["attempts"][0]
        attempt.update(reason="unverified_slot_route", request=dict(use="slot_route", proof="original"))
        attempt["bindings"][0].pop("duties")
        result = c["query_results"][0]
        result["observations"][0]["excluded"] = ["route"]
        result["outcomes"] = [dict(id="request", status="separated", readers=["reader-1", "reader-2"])]
        history.observe(row, d, c, False)
        self.assertEqual(history.report()["counts"]["slot_retirements"], 1)
        row.update(event="later", step=2, before="reset")
        d["query_batch"]["before"] = attempt["before"] = "reset"
        c["event_ref"] = result["event"] = "later"
        with self.assertRaisesRegex(ValueError, "Retired slot route"):
            history.observe(row, d, c, True)

    def test_missing_use_and_duplicate_receipt_rejected(self):
        for change in ("double", "missing", "removed", "invented", "value"):
            row, d, c = packet(1)
            result = c["query_results"][0]
            o = result["outcomes"][0]
            if change == "double":
                c["query_results"].append(result)
            elif change == "missing":
                o["checks"].pop()
            elif change == "removed":
                o["remaining"] = []
            elif change == "invented":
                o["complete"] = True
            else:
                o["checks"][1]["value"] = False
            with self.subTest(change=change), self.assertRaises(ValueError):
                QueryLineage().observe(row, d, c, True)

    @unittest.skipUnless(os.environ.get("TDDE_EFFECT_CASES"), "Julia production reader fixture")
    def test_julia_reentry_distinguishes_archived_status_and_rechecked_value(self):
        history, heads = QueryLineage(), {}
        rows = json.loads(Path(os.environ["TDDE_EFFECT_CASES"]).read_bytes())
        for i, row in enumerate(effect_prefix(rows), 1):
            verify_batch(**row, heads=heads)
            e = row["event"]
            item = dict(step=i, event=e["event_id"], before=e["before_ref"], menu=row["prior"]["available_actions"],
                        group=None, action=e["action"])
            history.observe(item, row["decision"], row["check"], True)
        summary = history.report()["counts"]
        self.assertEqual((summary["partial"], summary["complete"], summary["remaining_occurrences"]), (1, 1, 1))
        self.assertEqual(summary["prior_duty_states"], {"resolved": 4})
        self.assertEqual(summary["next_choice_used_resolution"], 1)
        self.assertEqual(summary["changed"], 0)
        version = row["decision"]["query_batch"]["effect_query_version"]
        self.assertEqual(summary["measured_value_use"], 1 if version == 2 else None)

    @unittest.skipUnless(os.environ.get("TDDE_RECEIPT_CASE"), "Julia response dimension fixture")
    def test_a_frozen_receipt_row_is_not_a_preselection_read(self):
        case = json.loads(Path(os.environ["TDDE_RECEIPT_CASE"]).read_bytes())
        audit, seen = ReceiptAudit(), {}
        for i, row in enumerate(case["rows"]):
            event = row["event"]
            d = dict(query_batch=dict(transfer=False), receipt_dimensions=row["contract"])
            c = dict(receipt_dimensions=row["result"])
            audit.verify(dict(receipt_dimensions_version=1), d, c, event, *case["observations"][i:i+2])
            current = dict(event=event["event_id"], before=event["before_ref"], key=row["contract"]["command"],
                           action=event["action"], services=[])
            outcome = dimensions(current, d, c, seen)
            self.assertEqual(outcome["stage"], "after_selection")
            if outcome["sources"]:
                bad = deepcopy(d)
                bad["receipt_dimensions"]["rows"][0]["source"] = current["event"]
                with self.assertRaises(ValueError):
                    dimensions(current, bad, c, seen)
            seen[current["event"]] = dict(current, receipt=outcome)
        self.assertEqual(seen["r3"]["receipt"]["joint"], "counterexample")


@unittest.skipUnless(os.environ.get("TDDE_LINEAGE_DIR"), "Original archived reports")
class ArchivedRequests(unittest.TestCase):
    def test_original_sessions_and_protocols(self):
        root = Path(os.environ["TDDE_LINEAGE_DIR"])
        short, pair = (json.loads((root / f"lineage-{label}.json").read_bytes()) for label in ("short", "pair"))
        rows = [s["query_lineage"]["counts"] for s in short["sessions"]]
        self.assertEqual([sum(r[k] for r in rows) for k in ("attempts", "request_ids", "lineages")], [375, 75, 77])
        self.assertTrue(all(r["next_choice_used_resolution"] is None for r in rows))
        lp, ls = [s["query_lineage"]["counts"] for s in pair["sessions"]]
        self.assertEqual(lp["attempts"], 0)
        self.assertEqual((ls["attempts"], ls["lineages"], ls["service_events"]), (51, 5, 4))
        self.assertEqual(ls["check_verdicts"], dict(observed=56, supported=16, refuted=8))
        self.assertEqual((ls["complete"], ls["partial"], ls["bindings_read_prior_event"]), (4, 0, 8))
        self.assertEqual(ls["next_choice_used_resolution"], 0)
        self.assertIsNone(ls["measured_value_use"])
        for session in short["sessions"] + pair["sessions"]:
            counts = session["query_lineage"]["counts"]
            self.assertEqual(counts["receipt_dimensions"], 0)
            for k in ("attempts", "service_events", "observation_rows", "changed"):
                self.assertEqual(counts[k], sum(w["lineage_counts"][k] for w in session["windows"]))


if __name__ == "__main__":
    unittest.main()
