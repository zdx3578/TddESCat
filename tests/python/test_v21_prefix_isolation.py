"""Replay legacy prefix settlements and enforce the new ACTION7 boundary from original receipts."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_prefix import public_blob, read_public_check, read_public_decision_and_prediction
from scripts.v14_public_validation import checked_prefix_response, receipt_window_counts, semantic_digest
from scripts.v21_queries import check_protocol
from tests.bench.v14_computation_process import response_context


def fixture(*, typed=False, baseline=5, chosen=1, crossing=False, legacy=False):
    versions = {} if legacy else {"prefix_history_version": 2}
    available = [1, 4, 5, 7]
    view = dict(game_id="g", guid="episode", frame=[[[1, 0]]], available_actions=available,
                state="NOT_FINISHED", levels_completed=0, full_reset=False)
    ledger = {}
    prev = None
    for seq, (ref, ident) in enumerate(zip("abcdefg", (0, 7, 4, baseline, 7, 4, chosen)), 1):
        ledger[ref] = dict(event_id=ref, sequence=seq, action={"id": ident}, before_ref=prev), view
        prev = ref
    event, source = ledger["g"][0], ledger["d"][0]
    history = [7, 4] if crossing else [4]
    context = response_context(view)
    prefix = history
    scope = dict(kind="action_suffix", width=2)
    if typed:
        definition = semantic_digest(["public_pre_action_suffix", context, 2, True])
        scope = dict(kind="declared_history", width=2, receipts=True, definition=definition)
        prefix = [definition, [[[i, -1, -1], semantic_digest([context, []])] for i in history]]
    subject = [["prefix_contrast", prefix, source["action"]], [chosen, -1, -1]]
    key = semantic_digest(["experiment", subject])
    purpose = dict(prefix=prefix, baseline=source["action"], baseline_event="d", **versions)
    reads = list("bcdef") if crossing else list("cdf")
    query = dict(kind="prefix_contrast_response", window="ordered_receipts", question=key,
                 before="f", baseline_before="c", action=event["action"], level=0, available=available,
                 context=context, baseline_context=context, history_scope=scope, reads=reads,
                 baseline_history=list("bc" if crossing else "c"), current_history=list("ef" if crossing else "f"),
                 **purpose)
    contract = dict(question=key, source="experiment", reason="distinguish_public_experiment", subject=subject,
                    public_query=query)
    observed = dict(same_public_input=True, baseline=receipt_window_counts(source, view, view, include_edits=True),
                    response=receipt_window_counts(event, view, view, include_edits=True))
    row = dict(contract, observed=observed)
    award = dict(action=event["action"], obligation=purpose, duties=[dict(question=key, obligation=purpose)])
    decision = dict(experiment_obligation=award, question_contracts=[contract], **versions)
    prediction = dict(predicted_values={"question-" + key: contract}, event_reads=reads)
    return contract, row, decision, event, view, view, ledger.__getitem__, prediction


class PrefixIsolation(unittest.TestCase):
    def test_full_and_declared_reads_stop_at_seventh_command(self):
        for typed in (False, True):
            with self.subTest(typed=typed):
                self.assertEqual(checked_prefix_response(*fixture(typed=typed)),
                                 ("resolved", "ordered_prefix_contrast_observed"))
                with self.assertRaisesRegex(ValueError, "original action history"):
                    checked_prefix_response(*fixture(typed=typed, crossing=True))
                # Both action and receipt identities have to be checked.
                case = fixture(typed=typed)
                case[0]["public_query"]["current_history"] = ["c"]
                with self.assertRaisesRegex(ValueError, "original action history"):
                    checked_prefix_response(*case)

    def test_reset_or_level_change_ends_both_types_of_comparison(self):
        for typed in (False, True):
            args = list(fixture(typed=typed))
            receipt = args[6]
            receipt("b")[0]["action"]["id"] = 0
            self.assertEqual(checked_prefix_response(*args)[0], "resolved")
            receipt("b")[0]["action"]["id"] = 2

            def crossing(ref):
                row, view = receipt(ref)
                return row, dict(view, levels_completed=1) if ref == "a" else view

            args[6] = crossing
            self.assertEqual(checked_prefix_response(*args)[0], "resolved")
            # With no boundary the extra ordinary input cannot be hidden.
            args[6] = receipt
            with self.assertRaisesRegex(ValueError, "original action history"):
                checked_prefix_response(*args)
            receipt("c")[0]["action"]["id"] = 0
            with self.assertRaisesRegex(ValueError, "or reset"):
                checked_prefix_response(*args)

    def test_cannot_select_or_compare_seventh_command(self):
        for kwargs in (dict(baseline=7), dict(chosen=7)):
            with self.assertRaisesRegex(ValueError, "Seventh command"):
                checked_prefix_response(*fixture(**kwargs))

    def test_version_bound_to_every_dispatch_and_obligation(self):
        legacy = fixture(crossing=True, legacy=True)
        self.assertEqual(checked_prefix_response(*legacy)[0], "resolved")
        key = "prefix_history_version"
        session = dict(unified_cognition_version=1, prefix_history_version=2)
        normal = dict(session, query_batch={"transfer": False}) | fixture()[2]
        for decision, raw in ((normal, False), (session.copy(), True)):
            check_protocol(session, decision, raw)
            for version in (None, 1, True, 2.0, 3):
                broken = dict(decision, prefix_history_version=version)
                with self.assertRaisesRegex(ValueError, "experiment history version"):
                    check_protocol(session, broken, raw)
            broken = decision.copy()
            broken.pop(key)
            with self.assertRaisesRegex(ValueError, "experiment history version"):
                check_protocol(session, broken, raw)
            with self.assertRaisesRegex(ValueError, "experiment history version"):
                check_protocol({"unified_cognition_version": 1}, decision, raw)
        for strip in ("purpose", "query"):
            broken = deepcopy(normal)
            (broken["experiment_obligation"]["duties"][0]["obligation"] if strip == "purpose"
             else broken["question_contracts"][0]["public_query"]).pop(key)
            with self.assertRaisesRegex(ValueError, "experiment history version"):
                check_protocol(session, broken)
        for field in ("question_contracts", "experiment_obligation"):
            broken = normal.copy()
            broken.pop(field)
            with self.assertRaisesRegex(ValueError, "Missing or repeated"):
                check_protocol(session, broken)
        legacy[2][key] = 2
        with self.assertRaisesRegex(ValueError, "experiment history version"):
            checked_prefix_response(*legacy)

    @unittest.skipUnless(os.environ.get("TDDE_AR25_PREFIX"), "Optional archived AR25 receipt")
    def test_reconstruct_original_ar25_comparison_and_refuse_under_current_protocol(self):
        public = Path(os.environ["TDDE_AR25_PREFIX"])
        name = "c000000052.json"
        decision, prediction = read_public_decision_and_prediction(public, name)
        check = read_public_check(public, name)
        key = "76760c795b715625b49412a1fb9823af97718128de619233404bf4dadef2ad82"
        contract, = (c for c in decision["question_contracts"] if c["question"] == key)
        row, = (r for r in check["question_settlement"]["questions"] if r["question"] == key)

        def receipt(ref):
            event = json.loads((public / "events" / (ref + ".json")).read_bytes())
            return event, json.loads(public_blob(public, event["response_blob"]))

        event, response = receipt(check["event_ref"])
        before = receipt(event["before_ref"])[1]
        args = contract, row, decision, event, before, response, receipt, prediction
        self.assertEqual(checked_prefix_response(*args), ("resolved", "ordered_prefix_contrast_observed"))
        query = contract["public_query"]
        self.assertEqual(query["prefix"], [6, 7])
        for ref in (query["before"], query["baseline_before"]):
            self.assertEqual(receipt(ref)[0]["action"], {"id": 7})
        # Counterfactual protocol only. These are independent in-memory JSON copies.
        for record in (decision, query, row["public_query"], prediction["predicted_values"]["question-" + key]["public_query"],
                       decision["experiment_obligation"]["obligation"],
                       decision["experiment_obligation"]["duties"][0]["obligation"]):
            record["prefix_history_version"] = 2
        with self.assertRaisesRegex(ValueError, "Seventh command"):
            checked_prefix_response(*args)


if __name__ == "__main__":
    unittest.main()
