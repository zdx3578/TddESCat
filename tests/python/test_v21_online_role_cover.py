from copy import deepcopy
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_role_cover_audit import checked_paid_role, expected_method, expected_projection
from tests.bench.v14_computation_process import digest


class PaidRoleCover(unittest.TestCase):
    def setUp(self):
        self.groups = {key: key for key in "paqbrs"}
        self.events = {}
        for n, (k, frame) in enumerate((
                ("p", [[0, 0, 0]]), ("a", [[1, 2, 2]]),
                ("q", [[0, 0], [0, 0]]), ("b", [[1, 1], [1, 0]]),
                ("r", [[3, 3], [3, 3]]), ("s", [[7, 7], [7, 3]]))):
            before = dict(a="p", b="q", s="r").get(k)
            event = dict(event_id=k, sequence=n, before_ref=before, action=dict(id=1))
            raw = dict(game_id="public", guid="same", levels_completed=0, state="NOT_FINISHED", frame=[frame])
            self.events[k] = (event, raw)
        a = dict(event="a", reads=["p"], family="numeric_guard", receipt=dict(phase=1, anchor=1, fields=["x"]),
                 pairs=[[[0, 1]], [[0, 2]]], proof=minimal_distinction_cover([[1], [1]], [2, 3]))
        b = dict(event="b", reads=["q"], family="count_decoder", receipt=dict(phase=1),
                 pairs=[[[0, 0], [0, 1]], [[0, 1], [0, 0]]],
                 proof=minimal_distinction_cover([[2], [1]], [[1, 2], [1, 3]]))
        self.checks = {s["event"]: dict(discovery_sources=[dict(material=s, definition=digest(s))]) for s in (a, b)}
        learned = expected_method([a, b], [digest(a), digest(b)], self.groups)
        cases = [dict(event="s", before="r", context=[3, 7], inputs=dict(x=x, y=y), answer=[x, y])
                 for x, y in [(0, 0), (0, 1), (1, 0)]]
        report = expected_projection(learned, cases, self.groups)
        use = dict(version=1, reader="count_decoder", method=learned["definition"],
                   inputs=[dict(event=c["event"], definition=digest(c)) for c in (a, b)],
                   deliveries=[dict(phase=1, definition=report["definition"], work=report["work"], selected=[1, 2])])
        out = b | dict(event="s", reads=["r"], receipt=dict(phase=1, role_cover=report["definition"]))
        self.check = dict(role_cover=use, discovery_sources=[dict(material=out, definition=digest(out))])

    def replay(self, check):
        return checked_paid_role(check, self.events["s"][0], self.events.__getitem__, self.checks.__getitem__, self.groups)

    def test_reconstruct_original_and_current_readers(self):
        self.assertEqual(self.replay(self.check), self.check["role_cover"])
        for item in (dict(phase=2), dict(selected=[1]), dict(work=0), dict(definition="0"*64)):
            changed = deepcopy(self.check)
            changed["role_cover"]["deliveries"][0].update(item)
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.replay(changed)

    def test_lost_publication_overlap_and_future_are_fatal(self):
        with self.assertRaises(ValueError):
            self.replay(self.check | dict(discovery_sources=[]))
        forged = deepcopy(self.check)
        forged["role_cover"]["inputs"][0]["event"] = "s"
        with self.assertRaisesRegex(ValueError, "Future"):
            self.replay(forged)
        self.groups["s"] = self.groups["a"]
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.replay(self.check)

    def test_sources_are_original_and_heldout_is_not_reordered(self):
        self.events["p"][1]["frame"] = [[[1, 0, 0]]]
        with self.assertRaises(ValueError):
            self.replay(self.check)
        self.events["p"][1]["frame"] = [[[0, 0, 0]]]
        self.events["s"][1]["frame"] = [[[7, 3], [7, 7]]]
        with self.assertRaises(ValueError):
            self.replay(self.check)
