"""The controller switches must be recoverable before seeing the answer."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v21_revisit_proofs import _context
from scripts.v22_operational import digest


class Prefix:
    """A real paged checkpoint with one event and an optional active review."""
    def __init__(self, root):
        self.root = root
        self.obs = dict(frame=[[[0]]], available_actions=[7, 6], game_id="g", guid="session", state="NOT_FINISHED",
                        full_reset=False, levels_completed=0)
        self.click = dict(id=6, x=0, y=0)
        self.event = dict(command_ref="c", event_id="b", before_ref="a", sequence=3,
                          dispatch=dict(before_response=self.blob(self.obs)))
        self.offer = dict(source="repeat_confirmation", subject=["a", "reproduce_response", "sequential"],
                          action=self.click)
        self.rows = []
        self.types = []

    def blob(self, value):
        data = json.dumps(value, separators=(",", ":")).encode()
        key = sha256(data).hexdigest()
        path = self.root/"blobs"/key
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return key

    def ref(self, *row):
        self.rows.append(row)
        return ["ref", len(self.rows)]

    def obj(self, name, *fields):
        self.types.append(["type", name])
        return self.ref("struct", len(self.types), fields)

    def named(self, **kw):
        return self.ref("named", list(kw), list(kw.values()))

    def mapping(self, **kw):
        return self.ref("dict", 0, list(kw.items()))

    def vector(self, *items):
        return self.ref("array", 0, [len(items)], items, None)

    def group(self, origin="a", question=None, followups=0, test=None):
        events = self.root/"events"
        events.mkdir(exist_ok=True)
        receipt = dict(event_id=origin, before_ref="root", sequence=2 if origin == "a" else 1,
                       response_blob=self.blob(self.obs), completion="confirmed", action=self.click,
                       dispatch=dict(before_response=self.blob(self.obs)))
        (events/(origin+".json")).write_text(json.dumps(receipt))
        observation = self.named(event=origin, before_ref="root", before_digest=_context(self.obs, digest),
                                 response_window=["symbol","ordered"])
        return self.obj("EffectConfirmationGroup", origin, "root", self.mapping(**self.click), "g", "session",
                        0, self.ref("tuple", [1, 1]), origin, self.vector(), self.vector(observation),
                        ["symbol","pending" if not question else "interrupted"], None, None,
                        ["symbol", question] if question else None, self.vector(*range(followups)), test)

    def seal(self, pending="a", groups=None, broken=None, **extra):
        if groups is None:
            groups = dict(a=self.group())
        view = self.obj("EffectConfirmationState", pending, self.mapping(**groups), None, None)
        fields = dict(continuation=None, program_cursor=None, relation_policy_cursor=None,
                      confirmations=view, relations=None)
        state = self.named(**(fields | extra))
        root = self.named(run=self.named(state=state, ticket=None))
        graph = dict(root=root, nodes=len(self.rows), page_size=128, pages=[self.blob(self.rows)],
                     types=self.blob(self.types))
        folder = self.root/"learning/cognitive-journal"
        folder.mkdir(exist_ok=True, parents=True)
        parent = None
        for phase in ("settled", "dispatch"):
            block = dict(schema_version=3, event="a", sequence=2, response=self.event["dispatch"]["before_response"],
                         parent=parent, changes=dict(phase=phase), graph=graph)
            if phase == "dispatch" and broken:
                block.update(broken)
            parent = self.blob(block)
            (folder/("a-"+phase+".json")).write_text(json.dumps(dict(manifest=parent)))
        return self


class TaskSource(unittest.TestCase):
    def setUp(self):
        from scripts.v22_task_prefix import read_task_prefix, check_confirmation
        self.read = read_task_prefix
        self.check = check_confirmation
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.f = Prefix(Path(folder.name))

    def read_prefix(self):
        return self.read(self.f.root, self.f.event, self.f.obs)

    def test_sequential_precedes_unrelated_revisits(self):
        f = self.f
        f.seal(groups=dict(a=f.group(), previous=f.group("previous", "reproduce_response")))
        facts, source = self.read_prefix()
        self.assertEqual(facts, dict(confirmation=True, program=False, policy=False, continuation=False))
        self.assertEqual(source["confirmation"], dict(action=f.click, subject=f.offer["subject"]))
        self.check([f.offer], source)
        for invalid in ([], [f.offer, f.offer], [dict(f.offer, action=dict(id=6, x=1, y=0))],
                        [dict(f.offer, subject=["previous","reproduce_response","revisit"])]):
            with self.assertRaises(ValueError):
                self.check(invalid, source)

    def test_pending_request_does_not_replace_its_original_receipt(self):
        f = self.f.seal()
        path = f.root/"events/a.json"
        original = json.loads(path.read_bytes())
        for changes in (dict(action=dict(id=7)), dict(event_id="older"), dict(completion="unconfirmed"),
                        dict(sequence=4), dict(before_ref="later")):
            path.write_text(json.dumps(original | changes))
            with self.assertRaisesRegex(ValueError, "confirmation origin"):
                self.read_prefix()

    def test_empty_and_cursor_changes(self):
        f = self.f
        f.seal(None, {}, program_cursor=f.obj("ProgramCursor", None, 1, *([None]*5)),
               relation_policy_cursor=f.obj("RelationPolicyCursor", *([None]*9)),
               continuation=f.named(command="c", target=None, model=None, policy=None))
        facts, source = self.read_prefix()
        self.assertEqual(facts, dict(confirmation=False, program=True, policy=True, continuation=True))
        self.check([], source)
        with self.assertRaises(ValueError):
            self.check([f.offer], source)
        f.seal(None, {}, program_cursor=f.obj("RelationPolicyCursor", *([None]*9)))
        with self.assertRaises(ValueError):
            self.read_prefix()

    def test_revisit_preference_uses_same_scene_and_least_followed(self):
        f = self.f
        q = "distinguish_history_response"
        f.seal(None, dict(older=f.group("older", q, 1), tie=f.group("tie", q), best=f.group("best", q)))
        facts, source = self.read_prefix()
        self.assertTrue(facts["confirmation"])
        self.assertEqual(source["confirmation"]["subject"], ["best", q, "revisit"])
        prior = deepcopy(f.obs)
        prior["frame"][0][0][0] = 3
        with self.assertRaises(ValueError):
            self.read(f.root, f.event, prior)
        f.obs["full_reset"] = True
        f.event["dispatch"]["before_response"] = f.blob(f.obs)
        f.seal()
        self.assertFalse(self.read_prefix()[0]["confirmation"])

    def test_scoped_revisit_needs_a_new_observed_suffix(self):
        from tests.bench.v14_computation_process import response_context
        f = self.f
        f.obs["action_input"] = dict(id=6, data=dict(x=0, y=0))
        f.event["dispatch"]["before_response"] = f.blob(f.obs)
        context = response_context(f.obs)

        def build(*, held=False, match=True, cycle=False):
            effect = f.obj("PublicEffects", "a" if match else "other", "previous", f.mapping(**f.click), *([None]*11))
            row = f.obj("RelationSample", effect, 0, 0, "state", context, "receipt", int(cycle), 1, None, False,
                        *([None]*7))
            fields = [None] * 32
            fields[1] = f.vector(row)
            fields[23] = f.mapping(**{context:f.obj("RelationHistoryScope", 2, True)})
            fields[27] = 1
            cell = digest([[[6,0,0], "receipt"]])
            test = f.named(definition=digest(["public_pre_action_suffix",context,2,True]),
                           outcomes=f.mapping(**{cell: "red"}), heldout=f.mapping(**({cell:"first"} if held else {})))
            f.seal(None, dict(older=f.group("older", "test_refined_history", test=test)),
                   relations=f.obj("RelationAgenda", *fields))
            return self.read_prefix()[1]["confirmation"]

        self.assertEqual(build()["subject"], ["older", "test_refined_history", "revisit"])
        self.assertIsNone(build(held=True))
        self.assertIsNone(build(match=False))
        with self.assertRaisesRegex(ValueError, "noncausal"):
            build(cycle=True)

    def test_dispatch_content_cannot_change_after_hashing(self):
        f = self.f.seal()
        tip = f.root/"learning/cognitive-journal/a-settled.json"
        key = json.loads(tip.read_bytes())["manifest"]
        path = f.root/"blobs"/key
        data = json.loads(path.read_bytes())
        (f.root/"blobs"/data["graph"]["pages"][0]).write_text("[]")
        with self.assertRaisesRegex(ValueError, "blob changed"):
            self.read_prefix()

    def test_reject_missing_parent_cross_run_and_future_checkpoint(self):
        f = self.f
        for changed in (dict(parent="0"*64),dict(response="1"*64),dict(event="other"),
                        dict(changes=dict(phase="settled")),dict(sequence=3)):
            f.seal(broken=changed)
            with self.assertRaises((OSError, ValueError)):
                self.read_prefix()
        f.seal(pending="other")
        with self.assertRaises(ValueError):
            self.read_prefix()
