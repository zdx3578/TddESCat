"""由原始签发重读的决策增长对照只比较相同可见前缀。"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v22_choice_growth import compare, query_counts, revisions, scan


def put(directory, name, obj, blob=False):
    raw = json.dumps(obj).encode()
    directory.mkdir(parents=True, exist_ok=True)
    signature = sha256(raw).hexdigest()
    (directory/(signature if blob else name+".json")).write_bytes(raw)
    return signature


def capture(root, decisions):
    put(root/"learning", "session", dict(common_action_version=57))
    before = response = None
    for step, pixel in enumerate([None, *decisions]):
        name = f"c{step+2:09d}"
        event = "e-example-"+name
        action = dict(id=0) if pixel is None else dict(id=6, x=pixel, y=0)
        dispatch = None
        if step:
            choice = dict(action=action, source="probe", reason="unobserved", control=False)
            arb = dict(choice=choice, comparison=dict(reason="same", unit="fair", unknown=[]),
                       candidates=[choice], ranking_ready=[], served=[])
            signature = put(root/"decisions", name, dict(command_id=name, action=action,
                            task_arbitration=arb, query_batch=dict(readers=[], proposals=[], changed=False)))
            dispatch = dict(before_response=response, decision_sha256=signature)
            evidence = dict(event_ref=event, action=action, before_ref=before, effects=[])
            put(root/"checks", name, dict(event_ref=event, action=action, evidence=evidence, revisions=[]))
        data = {k: v for k, v in action.items() if k != "id"}
        obs = dict(game_id="sample", state="NOT_FINISHED", levels_completed=0, win_levels=1, full_reset=False,
                   frame=[[[step % 2, 1]]], available_actions=[6], action_input=dict(id=action["id"], data=data))
        response = put(root/"blobs", "", obs, True)
        shared = dict(completion="confirmed", sequence=step+2, dispatch=dispatch, event_id=event,
                      before_ref=before, response_blob=response)
        put(root/"commands", name, dict(command_id=name, **shared))
        put(root/"events", event, dict(command_ref=name, action=action, frame_count=1, **shared))
        before = event


class ChoiceGrowthTest(unittest.TestCase):
    def test_comparison_stops_at_first_command_change_and_counts_repetition(self):
        with TemporaryDirectory() as path:
            left, right = Path(path)/"a", Path(path)/"b"
            capture(left, [0, 0, 1])
            capture(right, [0, 1, 1])
            a, b = scan(left), scan(right)
            self.assertEqual([row["repeat_of"] for row in a["rows"]], [None, 1, None])
            self.assertEqual([row["repeat_of"] for row in b["rows"]], [None, None, 2])
            self.assertIsNone(a["rows"][0]["paid"])
            self.assertEqual(compare(a, b)["common_steps"], 1)
            self.assertEqual(compare(a, b)["different_command"], 2)
            b["rows"][1]["slots"] = 45
            self.assertFalse(compare(a, b)["workload"])
            self.assertEqual(compare(a, a)["common_steps"], 3)
            changed = deepcopy(a)
            changed["rows"][0]["after"] = "new"
            self.assertEqual(compare(a, changed)["different_outcome"], 1)
            self.assertEqual(compare(a, changed)["common_steps"], 0)

    def test_unsigned_dispatch_and_wrong_check_fail(self):
        with TemporaryDirectory() as path:
            public = Path(path)
            capture(public, [0, 1])
            filename = public/"decisions/c000000003.json"
            filename.write_bytes(filename.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "dispatch"):
                scan(public)
            capture(public, [0, 1])
            filename = public/"checks/c000000003.json"
            obj = json.loads(filename.read_bytes())
            obj["action"]["x"] = 1
            filename.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError, "action"):
                scan(public)
            capture(public, [0, 1])
            filename.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                scan(public, partial=True)

    def test_missing_tail_is_explicit(self):
        with TemporaryDirectory() as path:
            public = Path(path)
            capture(public, [0, 1])
            (public/"checks/c000000004.json").unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                scan(public)
            partial = scan(public, partial=True)
            self.assertEqual(partial["pending"], "e-example-c000000004")
            self.assertEqual(len(partial["rows"]), 1)

    def test_distinct_predictions_do_not_merge_bindings(self):
        def probe(x, values):
            choices = [dict(value=v, definition=str(i)) for i, v in enumerate(values)]
            return dict(action=dict(id=6, x=x, y=0), probe=dict(kind="quantity_samples",
                        binding=dict(instance="a", unit="unit"), alternatives=choices))
        rows = [probe(0, [1, 1]), probe(1, [1, 2]), probe(0, [])]
        counts = query_counts(dict(readers=rows, proposals=[], changed=False))
        self.assertEqual([counts[k] for k in ("readers", "visits", "definitions", "bindings",
                                               "bound_commands", "single", "split", "empty")], [3, 4, 2, 1, 2, 1, 1, 1])
        self.assertIsNone(query_counts(None)["query_served"])

    def test_slots_are_not_models_or_distinct_refutations(self):
        meaning = dict(numeric=dict(slots=[[1, 2, 1]]), effect="a")
        revision = dict(event_ref="ex", withdrawn="w", replacement="r", refuted_queries=["a", "a"],
                        counterexamples=[], parent_meaning=meaning, replacement_meaning=meaning)
        check = dict(event_ref="ex", revisions=[revision], revision_terms=dict(count=6, terms=[{}, {}]))
        counts = revisions(check)
        self.assertEqual([counts[k] for k in ("models", "slots", "catalog", "refuted", "unique_refuted")],
                         [1, 6, 2, 2, 1])
        check["revision_terms"]["count"] = 7
        with self.assertRaisesRegex(ValueError, "slot"):
            revisions(check)
