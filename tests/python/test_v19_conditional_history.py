"""Finite relation checks independent of an environment or control policy."""

from copy import deepcopy
import unittest

from scripts.v19_conditional_history import checked_tree, history_record, history_report, paid_history_continuation


class ConditionalHistoryTests(unittest.TestCase):
    def test_consecutive_branch_and_held_out_leaf_are_one_trial(self):
        first = dict(definition="same", before="root", paid=[], node=1, rank=2, next=2, next_rank=1, confirmation_group="g1",
                     training=["earlier"], key="a", outside=True, actual="shared", served=True,
                     selected=False, outcome="history_branch_observed", action=dict(id=1), dispatched=dict(id=1))
        last = dict(first, before="e1", paid=["e1"], node=2, rank=1, next=3, next_rank=0, confirmation_group="g2",
                    selected=True, outcome="history_program_supported", actual="identified")
        a = dict(event="e1", conditional_history=first)
        b = dict(event="e2", conditional_history=last)
        pending = history_report([a])
        self.assertEqual(pending["trials"][0]["status"], "pending")
        self.assertEqual(pending["supported_trials"], 0)
        solved = history_report([a, b])
        self.assertEqual([solved[k] for k in ("offered_nodes", "served_nodes", "selected_nodes",
                         "paid_continuations", "supported_trials")], [2, 2, 1, 1, 1])
        self.assertEqual(history_report([a, {}])["interrupted_trials"], 1)
        missed = dict(last, outcome="not_served", selected=False, served=False, outside=None, actual=None,
                      next=None, next_rank=None, dispatched=dict(id=2))
        interrupted = history_report([a, dict(b, conditional_history=missed)])
        self.assertEqual((interrupted["interrupted_trials"], interrupted["paid_continuations"]), (1, 0))
        for change in (dict(definition="other"), dict(paid=["older"]), dict(training=[]),
                       dict(outside=False), dict(next_rank=1), dict(actual=None), dict(key="b"),
                       dict(before="older"), dict(node=3), dict(dispatched=dict(id=3)), dict(confirmation_group="g1")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                history_report([a, dict(b, conditional_history=dict(last, **change))])
        with self.assertRaises(ValueError):
            history_report([a, {}, b])

    def test_accompanying_observation_cannot_claim_another_node(self):
        o = dict(material=self.program, paid=[], node=1, definition="tree", before="e13", key="k")
        trial = dict(question="q", action=dict(id=2), subject=[o], control=False)
        arb = dict(choice=dict(question="different"), served=["q"], ready=["q"])
        event = dict(action=trial["action"], before_ref="e13")
        observed = dict(definition="tree", node=1, next=2, outside=True, actual="a")
        settlement = ("resolved", "history_branch_observed")
        row = history_record(arb, trial, event, settlement, observed)
        self.assertTrue(row["served"] and not row["selected"])
        self.assertNotIn("comparison", row)
        with self.assertRaises(ValueError):
            history_record(arb, trial, event, settlement, dict(observed, node=2))
        with self.assertRaises(ValueError):
            history_record(arb, trial, event, None, None)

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

    def test_only_a_paid_nonterminal_child_rejoins_the_round(self):
        m = dict(self.program, version=2)
        checked_tree(m, self.rows)
        o = dict(material=m, before="e14", node=3, paid=["e14"], reads=["e14"])
        self.assertTrue(paid_history_continuation(o, "e14"))
        self.assertFalse(paid_history_continuation(dict(o, material=self.program), "e14"))
        self.assertFalse(paid_history_continuation(dict(o, paid=[]), "e14"))
        for change in [dict(before="e15"), dict(node=1), dict(node=7), dict(reads=[]), dict(paid=["e14", "e14"])]:
            with self.assertRaises(ValueError):
                paid_history_continuation(dict(o, **change), "e14")

    def test_unknown_continuations_are_not_another_paid_answer(self):
        for change in [dict(leads=[1, 7, 10]), dict(labels=[1, 2, 3, 4]), dict(training=["e13"]), dict(lag=1)]:
            with self.assertRaises(ValueError):
                checked_tree(dict(self.program, **change), self.rows)
        self.rows[5]["command"] = [4, -1, -1]
        with self.assertRaises(ValueError):
            checked_tree(self.program, self.rows)
