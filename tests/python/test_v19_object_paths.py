from unittest import TestCase

from scripts.v14_control_qualification import object_control_path, retire_object_controls


class ObjectControlPathTest(TestCase):
    def test_reconstruct_and_withdraw_complete_paths(self):
        event = dict(event_id="e", response_blob="r", before_ref="p", action={"id": 1})
        read = dict(action=event["action"], before_ref="p", unit="u", source="s", version="v", scope="key")
        probe = dict(premise=dict(joint=True), action_object=dict(read=read))
        target = dict(binding="key", interpretation=dict(unit="u", version="v"))
        use = dict(definition=dict(target=target), object_requirement=dict(read, kind="joint_role", missing=False))
        c = dict(question="q", control_use=use, role_binding_probe=probe)
        row = dict(read, consumer="reader", event="e", question="q", result="supported", source_outside=True, missing=[])
        unit = dict(stability=dict(rows=[row]), interpretation_uses=[dict(row, response_blob="r")])
        check = dict(action_object_unit=unit)
        self.assertEqual(object_control_path(c, check, event), ("v", "reader"))
        with self.assertRaises(ValueError):
            object_control_path(dict(c, control_use=dict(definition=use["definition"])), check, event)
        with self.assertRaises(ValueError):
            object_control_path(c, dict(action_object_unit=dict(unit, stability=dict(rows=[]))), event)
        with self.assertRaises(ValueError):
            object_control_path(c, check, dict(event, before_ref="wrong"))
        row.update(source_outside=False)
        self.assertIsNone(object_control_path(c, check, event))
        registry = {"grant": dict(withdrawn=False, object_paths=[("v", "a"), ("v", "b")]),
                    "other": dict(withdrawn=False)}
        for consumer in ("a", "b"):
            retire_object_controls(registry, dict(revisions=[dict(withdrawals=[dict(consumer=consumer)])]))
            self.assertEqual(registry["grant"]["withdrawn"], consumer == "b")
            self.assertFalse(registry["other"]["withdrawn"])
