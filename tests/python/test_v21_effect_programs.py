import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import semantic_digest, transition_condition_scene
from scripts.v21_effect_programs import checked_image, historical_image
from scripts.v21_native_report import observations


class SetImageAccounting(unittest.TestCase):
    def setUp(self):
        frame = [[0, 2, 4, 0], [0]*4, [0, 9, 9, 0]]
        self.before = dict(frame=[frame], state="NOT_FINISHED", game_id="test", guid="g", levels_completed=0)
        self.after = dict(self.before, frame=[[[0, 9, 9, 0], *frame[1:]]])
        action = dict(id=1)
        self.scene = transition_condition_scene(frame, action)
        self.event = dict(action=action, command_ref="c3", sequence=3, event_id="e3", before_ref="e2")
        term = dict(kind="relative_partition", dx=0, dy=-2, palette=[2, 4],
                    shape=json.dumps([[0, 0, 9], [1, 0, 9]]))
        rule = dict(parts=[dict(input_color=c, query_color=9, selectors=[term],
                                operation=["copy", 0, 2], total=False) for c in [2, 4]])
        domain = dict(rule=rule, key="k", phase=0, rule_type="JointSupportTransform")
        domain_ref = semantic_digest(domain)
        signature = semantic_digest([[[1, 0, 1, 9]], [[2, 0, 1, 9]]])
        expected = dict(known=2, total=2, conflict=False, overlap=[], pending=[],
                        claims=[dict(query_color=9, cells=[[x, 0, 1, 9]]) for x in (1, 2)])
        self.pred = dict(event_reads=["e1", "e2"], action=action, created_before_command=dict(command_id="c3", sequence=3),
                         predicted_values={"endpoint-k": expected})
        self.ticket = dict(key="k", domain_definition=domain, domain_ref=domain_ref, reads=["e1"], signature=signature,
                           expected=expected, query_refs=[], version="v", supported_here=False)
        self.check = dict(queries=[], status="established")
        for i in (1, 2):
            op = ["part", i, ["pixel", i, 0, 1, 9]]
            ref = semantic_digest(dict(definition_version="v", obligation=["k", op, 9], binding=[signature, op],
                                       before_ref="e2", action=action, context="ctx", window="final", phase=-1))
            q = dict(operand=op, definition_version="v", before_ref="e2", context="ctx", semantic_digest="k",
                     query_ref=ref, independent=True, expected=9, window="final", phase=-1, domain_ref=domain_ref)
            self.ticket["query_refs"].append(q)
            self.check["queries"].append(dict(q, event="e3", observable=True, raw_value=9, agreement="established"))

    def compute(self):
        return checked_image(self.ticket, self.event, self.before, self.after, self.check, self.pred, self.scene)

    def test_counts_and_boundary(self):
        result = self.compute()
        self.assertEqual((result["pixels"], result["matched"]), (2, 2))
        image = dict(result, key="k", signature="s", residual_pixels={"supported": 1})
        step = dict(set_images=[image], producer=False, visual="final_changed", contrast=dict(kind="new"))
        totals = observations([step, step])["set_image_trials"]
        self.assertEqual([totals[k] for k in ("definitions", "bindings", "trials", "actions", "matched")],
                         [1, 1, 2, 2, 4])
        self.after["levels_completed"] = 1
        self.assertEqual(self.compute()["status"], "boundary")

    def test_cannot_drop_a_port_or_relabel_a_wrong_pixel(self):
        q = self.ticket["query_refs"].pop()
        with self.assertRaises(ValueError):
            self.compute()
        self.ticket["query_refs"].append(q)
        self.after["frame"][0][0][1] = 3
        with self.assertRaises(ValueError):
            self.compute()
        self.check["queries"][0].update(raw_value=3, agreement="refuted")
        self.check["status"] = "refuted"
        self.assertEqual(self.compute()["matched"], 1)
        self.ticket["reads"].append("e3")
        with self.assertRaises(ValueError):
            self.compute()

    def test_empty_set_freezes_role_requests_without_predicting_pixels(self):
        self.before["frame"][0][0] = [0]*4
        self.scene = transition_condition_scene(self.before["frame"][-1], self.event["action"])
        signature = semantic_digest([None, None])
        claims = [dict(kind="support_transform", source_color=c, query_color=9, unbound=True,
                       known=0, total=1, cells=[], missing=[]) for c in [2, 4]]
        expected = dict(kind="joint_support", claims=claims, known=0, total=2, conflict=False,
                        write_set=[], overlap=[], pending=[1, 2])
        self.ticket.update(expected=expected, signature=signature)
        self.pred["predicted_values"].clear()
        self.check.update(status="unresolved", query_status="unresolved")
        for i, (q, row, part) in enumerate(zip(self.ticket["query_refs"], self.check["queries"], claims, strict=True), 1):
            op = ["part", i, ["role", part["source_color"]]]
            ref = semantic_digest(dict(definition_version="v", obligation=["k", op, None], binding=[signature, op],
                                       before_ref="e2", action=self.event["action"], context="ctx", window="final", phase=-1))
            q.update(operand=op, query_ref=ref, independent=False, expected=None)
            row.update(q, observable=False, raw_value=None, raw_effect=None, agreement="unresolved",
                       applicability="unknown", status="unresolved")
        self.assertEqual(self.compute(), dict(status="unbound", pixels=0))
        self.ticket["supported_here"] = True
        with self.assertRaisesRegex(ValueError, "historical"):
            self.compute()
        self.ticket["supported_here"] = False
        self.pred["predicted_values"]["endpoint-k"] = expected
        with self.assertRaises(ValueError):
            self.compute()
        self.pred["predicted_values"].clear()
        self.check["queries"][0]["observable"] = True
        with self.assertRaises(ValueError):
            self.compute()
        self.check["queries"][0]["observable"] = False
        self.ticket["query_refs"].pop()
        with self.assertRaises(ValueError):
            self.compute()

    def test_unbound_now_can_only_use_a_complete_earlier_witness(self):
        with TemporaryDirectory() as folder:
            public = Path(folder)
            (public / "blobs").mkdir()

            def store(record):
                data = json.dumps(record).encode()
                key = sha256(data).hexdigest()
                (public / "blobs" / key).write_bytes(data)
                return key

            history = {"e1": dict(before_ref=None, action=dict(id=0), completion="confirmed", sequence=1,
                                  response_blob=store(self.before)),
                       "e2": dict(before_ref="e1", action=self.event["action"], completion="confirmed", sequence=2,
                                  response_blob=store(self.after))}
            domain = dict(self.ticket["domain_definition"], restricted=False, guard=[], excluded=[])
            trial = dict(self.ticket, domain_definition=domain, version="k", scope="hypothesis",
                         contrast=True, numeric_applicability="proven", reads=["e1", "e2"], supported_here=True)
            result = historical_image(trial, self.event, -1, public, history)
            self.assertEqual(result, dict(before="e1", event="e2", pixels=2))
            current = dict(status="unbound", pixels=0, historical_support=result,
                           residual_pixels={}, key="k", signature="absent")
            step = dict(set_images=[current], producer=False, visual="level_boundary", contrast=dict(kind="excluded"))
            counts = observations([step])["set_image_trials"]
            self.assertEqual((counts["unbound_supported_earlier"], counts["matched"], counts["claimed"]), (1, 0, 0))
            for mutation in (dict(version="other"), dict(reads=["e1"]), dict(reads=["e1", "e3"]),
                             dict(domain_definition=dict(domain, restricted=True))):
                with self.assertRaises(ValueError):
                    historical_image(dict(trial, **mutation), self.event, -1, public, history)
            for mutation in (dict(action=dict(id=2)), dict(sequence=3), dict(before_ref="other"),
                             dict(response_blob=store(self.before)),
                             dict(response_blob=store(dict(self.after, levels_completed=1)))):
                with self.assertRaises(ValueError):
                    historical_image(trial, self.event, -1, public, dict(history, e2=dict(history["e2"], **mutation)))

    def test_known_claim_cannot_hide_its_prediction_as_unbound(self):
        self.pred["predicted_values"].clear()
        with self.assertRaisesRegex(ValueError, "frozen definition"):
            self.compute()
