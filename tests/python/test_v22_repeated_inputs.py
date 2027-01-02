from copy import deepcopy
from unittest import TestCase
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from hashlib import sha256
from scripts.v21_projection import RepeatedInputs, prefer_unseen
from tests.bench.v14_computation_process import digest


def append(index, ref, key, after, *, loss=False):
    index.append(dict(event_id=ref, before_ref=index.last, action=key, response_blob=after, completion="confirmed"),
                 dict(state="GAME_OVER" if loss else "NOT_FINISHED", levels_completed=0))


class Repeats(TestCase):
    def test_history_source_and_competing_interpretations(self):
        with TemporaryDirectory() as tmp:
            public = Path(tmp)
            (public/"blobs").mkdir()
            sample = dict(source={"counterexample": "c"}, steps=[["6:2:1", "u"], ["1:-1:-1", "w"]])
            model = json.dumps(dict(spectral=dict(tests=[sample]))).encode()
            ref = sha256(model).hexdigest()
            (public/"blobs"/ref).write_bytes(model)
            idx = RepeatedInputs()
            for a, b, c in ("abc", "def"):
                append(idx, a, dict(id=0), "initial")
                append(idx, b, dict(id=6, x=2, y=1), "intermediate")
                append(idx, c, dict(id=1), "last")
            append(idx, "g", dict(id=0), "initial")
            ticket = digest(dict(model_ref=ref, column=0, before_ref="g"))
            row = dict(ticket=ticket, model=ref, column=0, source=["b", "c"], reproduction=["e", "f"])
            arb = dict(candidates=[], passive_history=[row], repeated_inputs=idx.project("g", 0))
            idx.check(arb, "g", 0, public)
            for field, value in (("source", ["b", "f"]), ("reproduction", ["b", "c"]), ("ticket", "bad")):
                bad = deepcopy(arb)
                bad["passive_history"][0][field] = value
                with self.assertRaises(ValueError):
                    idx.check(bad, "g", 0, public)
            bad = deepcopy(arb)
            bad["repeated_inputs"]["rows"][0]["loss"] = True
            with self.assertRaises(ValueError):
                idx.check(bad, "g", 0, public)
            with self.assertRaises(ValueError):
                idx.check(dict(arb, candidates=[dict(source="relation", reason="test_history_response",
                          subject=[0, 0, 0, 0, dict(history=dict(ticket=ticket))])]), "g", 0, public)
            with self.assertRaises(ValueError):
                idx.project("b", 0)
            append(idx, "h", dict(id=6, x=2, y=1), "contradiction")
            append(idx, "i", dict(id=0), "initial")
            self.assertIsNone(idx.project("i", 0))
            self.assertEqual(arb["repeated_inputs"]["rows"][0]["sources"], ["b", "e"])

    def test_terminal_preference_never_rewrites_a_duty_or_escapes_the_ready_domain(self):
        idx = RepeatedInputs()
        append(idx, "start", dict(id=0), "initial")
        self.assertIsNone(idx.project("start", 0))
        append(idx, "other", dict(id=1), "last", loss=True)
        append(idx, "back", dict(id=0), "initial")
        old = dict(action=dict(id=1), question="q", source="intervention",
                   control=False, unvisited=False, unit="observation")
        fresh = dict(old, action=dict(id=2), question="r")
        proof = idx.project("back", 0)
        self.assertTrue(proof["rows"][0]["loss"])
        self.assertFalse(idx.project("back", 1)["rows"][0]["loss"])
        ready, priority = {"q", "r"}, {"q"}
        arb = dict(repeated_inputs=proof)
        pair = [old, fresh]
        self.assertEqual(prefer_unseen(pair, priority, ready, arb), ([fresh], ready))
        self.assertEqual(prefer_unseen(pair, priority, priority, arb), (pair, priority))
        self.assertEqual(prefer_unseen(pair, priority, ready, dict(arb, branch_continuations=["q"])), (pair, priority))
        for guard in (dict(control=True), dict(unvisited=True), dict(common_probe=dict(question_supported=True)),
                      dict(source="repeat_confirmation"), dict(operational_probe=True), dict(source="relation")):
            group = [old, dict(old, **guard), fresh]
            self.assertEqual(prefer_unseen(group, priority, ready, arb), (group, priority))
