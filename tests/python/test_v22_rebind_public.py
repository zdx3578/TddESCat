"""Independent Public50 adapter tests use no official observations."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase

from scripts.v22_operational import digest
from tests.bench.v22_rebind_public import (
    Passage, check_schedule, enrollment, replay_record, restore,
)
from tests.python.test_v22_rebind_trials import example


def initial():
    view = dict(frame=[[[1, 2]]], available_actions=[1, 7])
    command = [1, -1, -1]
    plan = dict(version=1, status="no_samples", anchor="a", before="a", reads=["a"],
                command=command, extent=[1, 2], rows=[], repairs=[], phases=[], untouched=2,
                image=sha256(bytes([1, 2])).hexdigest(), order=dict(ports=[], edges=[]))
    plan["seal"] = digest(plan)
    paid = dict(status="settled", event="b", source=plan["seal"], uses=[])
    return view, command, plan, paid


def recorded():
    data = []
    capture = Passage(data.append)
    capture.reset()
    view, command, plan, paid = initial()
    capture.prepare("a", view, command, plan)
    assert len(data) == 1 and "event" not in data[0]
    capture.settle("b", view, paid, "continuous")
    return data, capture


class PublicTransfer(TestCase):
    def test_locked_sources_and_order(self):
        spec = enrollment()
        self.assertEqual(spec["ordinary_actions"], 1250)
        entries = [dict(game=x, actions=50, missing=0, source=spec["source"], status="complete")
                   for x in spec["games"]]
        self.assertEqual(check_schedule(spec, entries)["missing"], 0)
        self.assertRaises(ValueError, check_schedule, spec, entries[::-1])
        self.assertRaises(ValueError, check_schedule, spec, entries[:-1])
        self.assertRaises(ValueError, check_schedule, spec, entries[:-1]+[dict(entries[-1], source="old")])
        self.assertRaises(ValueError, check_schedule, spec, entries[:-1]+[dict(entries[-1], actions=51)])
        entries[-1].update(actions=0, missing=50, status="unavailable")
        self.assertEqual(check_schedule(spec, entries)["missing"], 50)

    def test_response_follows_actual_signed_caller_and_cannot_change_it(self):
        packets, old = recorded()
        new = Passage()
        for packet in packets:
            replay_record(new, packet)
        self.assertEqual(old.finish(), new.finish())
        self.assertEqual(old.effects.frames["positions"], 2)
        self.assertRaises(ValueError, replay_record, Passage(), packets[1])
        for field, value in (("claim", None), ("revoked", ["b"]), ("step", 2),
                             ("menu", [7]), ("before", "other"), ("start", False)):
            self.assertRaises(ValueError, replay_record, Passage(), dict(packets[0], **{field: value}))
        forged = deepcopy(packets[1])
        forged["paid"]["source"] = "bogus"
        new = Passage()
        replay_record(new, packets[0])
        self.assertRaises(ValueError, replay_record, new, forged)
        self.assertRaises(ValueError, new.finish)

    def test_lose_prefix_without_bridging_it(self):
        prefix, plan = example()
        raw = restore(prefix, "a4")
        self.assertEqual(raw["event"], "a0")
        self.assertEqual([r["event"] for r in raw["samples"]], plan["reads"][1:])
        full = prefix.samples
        prefix.samples = full[2:]
        self.assertEqual(restore(prefix, "a4")["event"], "a2")
        prefix.samples = (full[0], *full[2:])
        self.assertRaises(ValueError, restore, prefix, "a4")
        prefix.samples = full
        self.assertRaises(ValueError, restore, prefix, "other")

    def test_isolated_does_not_answer_a_prediction(self):
        view, command, _, _ = initial()
        data = []
        capture = Passage(data.append)
        capture.reset()
        capture.prepare("a", view, command, None, isolated=True)
        capture.settle("b", view, None, "isolated_probe")
        self.assertEqual(len(capture.samples), 1)
        self.assertEqual(capture.effects.frames["excluded"], 1)
        self.assertIsNone(data[0]["claim"])
        capture.prepare("b", view, [7, -1, -1], None)
        capture.settle("c", view, None, "boundary")
        self.assertEqual(len(capture.samples), 0)
        self.assertEqual(capture.finish()["effects"]["frames"]["excluded"], 2)
