"""Check the finite port map independently of any task or game."""

import unittest
from itertools import permutations

from scripts.v18_rebound_preparation import rebound_matches, rebound_ports


class ClickRebindingTests(unittest.TestCase):
    def test_recheck_object_and_relative_position_at_the_paid_point(self):
        from scripts.v14_click_binding import click_partition, click_site
        from scripts.v14_public_validation import semantic_digest
        from scripts.v18_rebound_preparation import rebound_click_matches

        action = dict(id=6, x=2, y=1)
        frame = [[0]*5, [0, 1, 1, 0, 0], [0]*5]
        site = click_site(click_partition(frame), [2, 1], semantic_digest)
        source = dict(click_binding=dict(selected=site))
        self.assertTrue(rebound_click_matches(action, source, dict(frame=[frame])))
        for changed in ([0, 0, 1, 1, 0], [0, 2, 2, 0, 0], [0]*5):
            current = dict(frame=[[frame[0], changed, frame[2]]])
            self.assertFalse(rebound_click_matches(action, source, current))


def edge(a, b):
    return dict(family="translation", before=[a], after=[b], values=[b-a])


class LocalPortMaps(unittest.TestCase):
    def test_only_bijective_observed_edges_can_bind(self):
        written = [edge(1, 3), edge(2, 4)]
        consumed = [edge(4, 6), edge(3, 5)]
        outputs = [dict(writer=1, output_port=i, producer=2, relation=i) for i in (1, 2)]
        links = [dict(row, kind="role_support", writer_event=1, usage="observed_input", input_port=3-i)
                 for i, row in enumerate(outputs, 1)]

        def bind(reads, actual=consumed):
            return rebound_ports(outputs, 1, 1, written, actual, reads)

        self.assertEqual(bind(links), [dict(output_port=1, input_port=2), dict(output_port=2, input_port=1)])
        self.assertIsNone(bind(links, consumed[::-1]))
        self.assertIsNone(bind(links[:-1]))
        self.assertIsNone(bind(links+links[:1]))
        for change in (dict(input_port=2), dict(writer_event=2), dict(usage="task_read"), dict(input_port=0),
                       dict(relation=3), dict(producer=1), dict(input_port=True), dict(kind="other")):
            self.assertIsNone(bind([links[0], dict(links[1], **change)]))

    def test_reordering_needs_full_signature_and_a_live_link(self):
        written = [edge(1, 3), edge(2, 4)]
        for rows in permutations([*written, edge(10, 11)]):
            ports = [rows.index(w)+1 for w in written]
            self.assertEqual(rebound_matches(written, rows, [1, 2], lambda *_: True), ports)
            self.assertEqual(rebound_matches(written, rows, [1, 2], lambda i, j: i == 2), [0, ports[1]])
            self.assertEqual(rebound_matches(written, [*rows, written[0]], [1, 2], lambda *_: True), [0, ports[1]])
        changed = [dict(written[0], values=[1]), dict(written[1], family="another")]
        self.assertEqual(rebound_matches(written, changed, [1, 2], lambda *_: True), [0, 0])
