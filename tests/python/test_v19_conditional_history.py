"""Finite relation checks independent of an environment or control policy."""

from copy import deepcopy
import unittest

from scripts.v19_conditional_history import checked_tree


class ConditionalHistoryTests(unittest.TestCase):
    def setUp(self):
        rows = []

        def emit(command, detail, lead=False):
            i = len(rows)
            rows.append(dict(command=[command, -1, -1], summary="same" if lead else "other",
                             detail=detail, event=f"e{i+1}", before=f"e{i}"))

        for label in range(1, 5):
            emit(label, "same", True)
            emit(5, "a" if label <= 2 else "b")
            emit(2 if label <= 2 else 3, str(label))
        emit(3, "same", True)
        self.rows = rows
        nodes = []

        def node(i, ports, rank, action=None, pairs=()):
            nodes.append(dict(id=i, ports=ports, rank=rank, action=action and [action, -1, -1],
                              branches=[dict(answer=k, next=v) for k, v in pairs]))

        node(1, [1, 2, 3, 4], 2, 5, (("a", 2), ("b", 3)))
        node(2, [1, 2], 1, 2, (("1", 4), ("2", 5)))
        node(3, [3, 4], 1, 3, (("3", 6), ("4", 7)))
        for i in range(1, 5):
            node(i+3, [i], 0)
        self.program = dict(version=1, scope="observed_continuations", before="e13", input="same",
                            command=[5, -1, -1], lag=0, field="command", leads=[1, 4, 7, 10],
                            labels=[r["command"] for r in rows[:-1:3]], training=sorted(f"e{i}" for i in range(13)),
                            nodes=nodes)

    def test_adaptive_commands_and_rank(self):
        nodes, key = checked_tree(self.program, self.rows)
        self.assertEqual(key, [3, -1, -1])
        self.assertNotEqual(nodes[2]["action"], nodes[3]["action"])
        for node, change in [(1, dict(rank=1)), (1, dict(ports=[1, 3])), (2, dict(action=[3, -1, -1])),
                             (3, dict(branches=[])), (4, dict(rank=1))]:
            program = deepcopy(self.program)
            program["nodes"][node-1].update(change)
            with self.assertRaises(ValueError):
                checked_tree(program, self.rows)

    def test_unknown_continuations_are_not_another_paid_answer(self):
        for change in [dict(leads=[1, 7, 10]), dict(labels=[1, 2, 3, 4]), dict(training=["e13"]), dict(lag=1)]:
            with self.assertRaises(ValueError):
                checked_tree(dict(self.program, **change), self.rows)
        self.rows[5]["command"] = [4, -1, -1]
        with self.assertRaises(ValueError):
            checked_tree(self.program, self.rows)
