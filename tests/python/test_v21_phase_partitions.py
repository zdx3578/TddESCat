from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from scripts.v21_phase_partitions import checked_partitions, phase_partitions
from scripts.v21_response_clocks import only_clocks, face


class PublicPhases(unittest.TestCase):
    def test_sequential_boundaries_and_a_remote_merge(self):
        frame = [[1, 1, 1, 2, 2], [0, 0, 0, 2, 2]]
        middle = deepcopy(frame)
        middle[0][1] = 0
        prior = dict(game_id="game", guid="session", levels_completed=0, state="NOT_FINISHED", frame=[frame])
        event = dict(completion="confirmed", event_id="a", before_ref="b", action={"id": 1})
        response = dict(prior, frame=[middle, frame])
        rows = phase_partitions(event, prior, response)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["witness"]["side"] for r in rows}, {"split", "merge"})
        self.assertEqual(phase_partitions(event, prior, dict(response, levels_completed=1)), [])
        self.assertEqual(phase_partitions(event, prior, response, isolated=True), [])
        self.assertEqual(phase_partitions(dict(event, action={"id": 7}), prior, response), [])
        session = dict(frozen=False, phase_partition_version=1)
        check = dict(phase_partitions=rows)
        self.assertEqual(checked_partitions(session, session, event, prior, response, check), rows)
        for corrupt in (lambda r: r.pop(), lambda r: r[0]["members"].pop(),
                        lambda r: r[0]["witness"]["evidence"].update(writes=3),
                        lambda r: r[1]["witness"].update(side="changed")):
            damaged = deepcopy(check)
            corrupt(damaged["phase_partitions"])
            with self.assertRaises(ValueError):
                checked_partitions(session, session, event, prior, response, damaged)
        one = dict(prior, frame=[middle])
        remote = dict(event, action=dict(id=6, x=4, y=1), event_id="c")
        contact = dict(event, action=dict(id=6, x=1, y=0), event_id="d")
        remote_row, = phase_partitions(remote, prior, one)
        actual, = phase_partitions(contact, prior, one)
        self.assertNotIn("point", remote_row["witness"])
        self.assertEqual(actual["witness"]["point"], [1, 0])
        from scripts.v14_public_validation import check_partition_source
        from scripts.v21_scoped_claims import digest
        template = [[0, 0, 1], [1, 0, 1], [2, 0, 1]]
        for record, source in ((remote_row, remote), (actual, contact), (rows[0], event), (rows[1], event)):
            key = source["event_id"]
            term = dict(witness=record["witness"], members=[[0, 0]], shape=json.dumps(template),
                        ref="partition-role/" + digest([template, [[0, 0]]]))
            originals = {"b": (dict(event_id="b", sequence=1), prior),
                         key: (dict(source, sequence=2), response if key == "a" else one)}
            check_partition_source(term, dict(sequence=3), set(originals), originals.__getitem__)
            wrong = deepcopy(term)
            wrong["witness"]["evidence"]["changes"] = "wrong"
            with self.assertRaises(ValueError):
                check_partition_source(wrong, dict(sequence=3), set(originals), originals.__getitem__)
        if path := os.environ.get("TDDE_PARTITION_SAMPLE"):
            self.assertEqual(json.loads(Path(path).read_bytes()), dict(rows=rows, remote=remote_row, actual=actual))

    def test_overlap_and_equal_cardinality(self):
        key = face((0, 0, 3, 1, 1), 1)
        left = SimpleNamespace(pixels=[[1, 1, 1], [0, 0, 2]], faces={key: (0, 0, 3, 1, 1)})
        right = SimpleNamespace(pixels=[[0, 1, 1], [0, 0, 2]], faces={key: (1, 0, 2, 1, 1)}, ticks={key: (1, 0)})
        clocks = [dict(box=[1, 0, 2, 1, 1], edge=1, color=0)] * 2
        self.assertTrue(only_clocks((None, None, left, right), clocks))
        right.pixels[1][2] = 3
        self.assertTrue(only_clocks((None, None, left, right), clocks, exact=False))
        self.assertFalse(only_clocks((None, None, left, right), clocks))
