"""Public input, old projection, quotient, nomination and scoring invariants."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import unittest

from tests.bench import v21_cross_control_protocol as p
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_control_protocol import Receipt
from tests.bench.v21_cross_control_bounds import alternatives, clauses
from tests.bench.v21_cross_control_profile import History, exchanged, labels, proposal
from tests.bench.v21_cross_control_check import confirm, direct, summarize
from tests.bench.v21_cross_control_freeze import decide, measure
from tests.bench.v21_cross_control_grade import Report, edit_delta, restore


class ObservedTransfers(unittest.TestCase):
    def setUp(self):
        self.history = History()
        self.cmd = (1, -1, -1)
        self.reset = (0, -1, -1)
        self.history.settle(self.reset, self.frame(0, 0, False), [])
        self.history.settle(self.cmd, self.frame(1, 1), [])
        self.b = dict(reader=1, content=7, substrate=2, members=[[1, 0]], previous=self.cmd, command=self.cmd,
                      old_port=0, new_port=0, quarter_turns=0, offset=[1, 0], transform=[1, 0], arm="revised")
        self.signature = dict(bindings=self.b, conditions=dict(guard={"complete_colour": True}),
                              first_program=None, first_binding=None, first_command=1)

    @staticmethod
    def frame(step, position, aligned=True):
        values = bytearray([2]*10)
        values[position] = 7
        return dict(step=step, image=values.hex(), width=5, continuous=aligned, menu=[1, 2, 6, 7])

    def test_whole_exchange_and_no_extrapolation(self):
        key, features, payload = self.history.confirm(self.signature, {}, self.cmd)
        self.assertEqual(key, (0, 0, 0))
        self.assertEqual(payload, {1: 2, 2: 7})
        self.assertTrue(features["observed_here"])
        for change in (dict(members=[[0, 0]]), dict(quarter_turns=1), dict(old_port=1), dict(reader=2)):
            with self.assertRaises(ValueError):
                self.history.confirm(dict(self.signature, bindings={**self.b, **change}), {}, self.cmd)
        with self.assertRaises(ValueError):
            self.history.confirm(dict(self.signature, first_program=1), {}, self.cmd)
        with self.assertRaises(ValueError):
            self.history.confirm(dict(self.signature, conditions={"guard": {"continues": False}}), {}, self.cmd)
        self.history.failures[key].append((1, features))
        with self.assertRaises(ValueError):
            self.history.confirm(self.signature, {}, self.cmd)

    def test_only_real_command_changes_local_support(self):
        self.history.settle(self.cmd, self.frame(2, 2), [])
        self.assertEqual(self.history.first_program, {(0, 0, 0): 2})
        self.assertEqual(len(self.history.first_binding), 1)
        self.history.settle((7, -1, -1), self.frame(3, 2, False), [])
        self.assertFalse(self.history.roles)
        self.assertFalse(self.history.tried)
        self.assertEqual(self.history.first_command, {self.cmd: 1})
        self.assertEqual(labels([dict(first_command=1, first_binding=None, first_program=None),
                                 dict(first_command=1, first_binding=None, first_program=2)]),
                         dict(first_command="after", first_binding="before", first_program="mixed"))

    def test_shape_translation_and_mixed_boundary(self):
        before = bytes([7, 2, 2, 2, 2, 7, 2, 2, 2, 2])
        after = bytes([2, 7, 2, 2, 2, 2, 7, 2, 2, 2])
        roles = exchanged(before, after, 5, 1, self.cmd)
        self.assertEqual(len(roles), 1)
        self.assertEqual(roles[0].members, ((1, 0), (1, 1)))
        barred = proposal(roles[0], [1, 2], self.cmd, 1, after, 5)
        self.assertIsNone(barred)
        mixed = bytes([2, 7, 2, 2, 2, 2, 2, 7, 2, 2])
        self.assertFalse(exchanged(before, mixed, 5, 1, self.cmd))


class CrossControl(unittest.TestCase):
    def setUp(self):
        pixels = bytes([1, 2, 7, 9])
        commands = [[1, -1, -1], [2, -1, -1], [6, 1, 0]]
        self.q = dict(stream=8, game="t-a", step=7, prefix="x", image=sha256(pixels).hexdigest(),
                      before=pixels.hex(), extent=[2, 2], menu=[1, 2, 6, 7], first=0, segment=3, action=commands[0],
                      baseline=commands[1], commands=commands, target=[[0, 0, 1, 3], [1, 0, 2, 4]])
        self.local = [dict(command=c, status="unknown", edits=[], held=[], programs=[], reads=[0, 5])
                      for c in commands]
        self.q["local"] = dict(selected=commands[0], forecasts=self.local)
        self.legacy = dict(game="t-a", stream=8, step=7, floor=3, results=[])
        self.proposal = dict(game="t-a", step=7, prefix="x",
                             arms={k: {"forecasts": deepcopy(self.local)} for k in p.ARMS[2:]})
        self.shared = self.proposal["arms"]["shared"]["forecasts"]
        self.shared[2].update(status="write", edits=[[0, *v] for v in self.q["target"]], reads=[5], programs=["p"])
        self.shared[1].update(held=[[0, 0, 0, 1, 1], [0, 1, 0, 2, 2]], programs=["rival"])
        self.bank = {k: dict(id=k, family="t", sources=[[1, "s-b", 4]], arm="shared", first_program=None,
                             first_binding=None, first_command=None, conditions={"type": "public"},
                             bindings=dict(stream=8, step=7, command=c, reader=6, previous=commands[0], prefix="x",
                                           transform=[1, 0], members=[[0, 0]], content=1, substrate=2))
                     for c, k in zip(commands, ("anchor", "rival", "p"), strict=True)}
        self.support = self.bank["p"]
        self.known = p.SourceIndex({1: "s-b", 8: "t-a", 9: "t-b"},
                                   {(1, "s-b", 4): "s", (9, "t-b", 2): "t", (8, "t-a", 6): "u"},
                                   {(8, "t-a", 6): tuple(commands[0])}, {(8, tuple(commands[0])): 6})

    def score(self):
        pool, used = set(), set()
        table = measure(self.q, self.proposal, self.legacy, {}, self.bank, Counter(), pool, used)
        values = {(n, hit, clear): str(int(n == hit)+2*int(hit == 0)+4*int(n == hit and clear))
                  for n, hit, clear in pool}
        return table, decide(self.q, table, values)

    def test_all_choices_bound_to_same_target(self):
        table, plan = self.score()
        self.assertTrue(plan["changed_choice"])
        self.assertEqual(plan["choices"]["shared"]["strict"], "supported")
        self.assertEqual(plan["choices"]["shared"]["selected"], [6, 1, 0])
        self.assertEqual(plan["choices"]["revised"]["selected"], self.q["action"])
        self.assertEqual(len(plan["branches"]), 3)
        raw, _ = p.actions(self.q, self.proposal, self.local, self.bank)
        self.assertTrue(confirm(self.q, raw, table, plan, set(), Counter()))
        for field in ("choices", "branches", "target", "prefix"):
            changed = deepcopy(plan)
            if field == "choices":
                changed["choices"]["shared"]["strict"] = "unknown"
            elif field == "branches":
                changed["branches"].pop()
            else:
                changed[field] = "other"
            with self.assertRaises(ValueError):
                confirm(self.q, raw, table, changed, set(), Counter())

    def test_partial_cannot_replace_and_silence_does_not_prove_contrast(self):
        self.shared[1]["held"].pop()
        self.assertEqual(self.score()[1]["choices"]["shared"]["strict"], "unknown")
        self.shared[2]["edits"].pop()
        choice = self.score()[1]["choices"]["shared"]
        self.assertEqual(choice["selected"], self.q["action"])
        self.assertEqual(choice["strict"], "unknown")

    def test_existing_complete_choice_kept(self):
        self.shared[0].update(status="write", edits=self.shared[2]["edits"], programs=["anchor"])
        plan = self.score()[1]
        self.assertFalse(plan["changed_choice"])
        self.assertEqual(plan["choices"]["shared"]["selected"], self.q["action"])

    def test_status_and_value_agreement(self):
        a, b = direct(self.shared[2], self.q["target"]), direct(self.shared[1], self.q["target"])
        self.assertEqual(summarize(a, b, self.q["target"]), p.relation([True, True], [False, False]))
        self.assertEqual(p.relation([None, True], [None, False])["both_unknown"], 1)
        self.assertEqual(p.relation([False, None], [True, True])["different"], 1)

    def test_rejects_moved_command_and_future_or_crossed_sources(self):
        for edit in (dict(command=[7, -1, -1]), dict(programs=[]), dict(programs=["not_proved"]),
                     dict(reads=[7]), dict(reads=[2]), dict(status="unknown"), dict(held=[[0, 0, 0, 1, 1]]),
                     dict(edits=[[0, 0, 0, 0, 3]]), dict(edits=[[1, 0, 0, 1, 3]])):
            proposal = deepcopy(self.proposal)
            proposal["arms"]["shared"]["forecasts"][2].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                p.actions(self.q, proposal, self.local, self.bank)

    def test_family_and_source_isolation(self):
        known = self.known
        self.assertEqual(p.program_manifest([self.support], known), {"p": self.support})
        for bad in (dict(sources=[[1, "s-b", 5]]), dict(sources=[[9, "t-b", 2]]),
                    dict(sources=[]), dict(bindings={})):
            with self.assertRaises(ValueError):
                p.program_manifest([dict(self.support, **bad)], known)
        with self.assertRaises(ValueError):
            p.program_manifest([self.support, self.support], known)

    def test_first_exposure_is_pre_action_and_binding_specific(self):
        for bad in (dict(first_command=6), dict(first_program=7), dict(first_program=1), dict(first_binding=6)):
            with self.assertRaises(ValueError):
                p.program_manifest([dict(self.support, **bad)], self.known)
        with self.assertRaises(ValueError):
            p.program_manifest([self.bank["anchor"]], self.known)
        p.program_manifest([dict(self.bank["anchor"], first_command=6, first_program=6, first_binding=6)],
                           self.known)
        for bad in (dict(arm="revised"), dict(bindings={**self.support["bindings"], "step": 6}),
                    dict(bindings={**self.support["bindings"], "transform": [0, 1]}),
                    dict(bindings={**self.support["bindings"], "prefix": "different"}),
                    dict(bindings={**self.support["bindings"], "command": self.q["action"]})):
            with self.assertRaises(ValueError):
                p.actions(self.q, self.proposal, self.local, {**self.bank, "p": dict(self.support, **bad)})

    def test_projection_only_adds_held_where_supported(self):
        row = dict(index=2, key="k", pixels=[1], status="probe", reads=["4"], expected="retained",
                   votes=[dict(key=[1], hits=[1], value="retained", withdrawn=[])])
        source = {("t-a", "k"): dict(kind="projection", rows=[dict(value="retained")], selected=[[1]])}
        self.legacy.update(results=[row])
        forecast = p.projected(self.q, self.legacy, source, Counter())
        self.assertEqual(forecast[1]["held"], [[0, 1, 0, 2, 2]])
        self.assertEqual(forecast[1]["status"], "unknown")
        self.assertEqual(self.local[1]["held"], [])
        row["votes"][0]["withdrawn"] = ["4"]
        with self.assertRaises(ValueError):
            p.projected(self.q, self.legacy, source, Counter())
        row.update(expected=None, status="withdrawn")
        self.assertEqual(p.projected(self.q, self.legacy, source, Counter()), self.local)
        row["votes"][0]["withdrawn"] = ["7"]
        with self.assertRaises(ValueError):
            p.projected(self.q, self.legacy, source, Counter())

    def test_physical_scoring_keeps_both_arm_outcomes(self):
        table, agenda = self.score()
        _, predictions = p.actions(self.q, self.proposal, self.local, self.bank)
        header = dict(state="NOT_FINISHED", levels_completed=1, full_reset=False)
        before = Receipt(header, 2, 2, bytes.fromhex(self.q["before"]))
        commands = list(map(tuple, self.q["commands"]))
        item = SimpleNamespace(target=self.q["target"], action=commands[0], baseline=commands[1],
                               commands=commands, before=before, step=7, capture="t-a", comparable=True)
        chosen = SimpleNamespace(selected=commands[0], forecasts=dict(zip(commands, predictions["local"], strict=True)))
        predictions = restore(item, chosen, table, agenda)
        reply = Receipt(header, 2, 2, bytes([3, 4, 7, 9]))
        branches = {c: dict(status="ok", receipt=reply if c == commands[2] else before) for c in commands}
        changes = []
        panel = Report("example")
        result = panel.settle(item, predictions, table, agenda, branches, changes.append)
        self.assertEqual(result["shared"]["answer"]["strict"], 1)
        self.assertEqual(result["shared"]["answer"]["joint"], 1)
        self.assertEqual(result["local"]["answer"]["strict"], 0)
        self.assertEqual(panel.pairs["local.shared"]["joint_gained"], 1)
        self.assertEqual(len(changes), 2)
        loss, moves = edit_delta(item, predictions["shared"][commands[2]], predictions["local"][commands[2]], reply)
        self.assertEqual(loss["lost_correct"], 2)
        self.assertEqual(len(moves), 2)
        self.assertEqual(agenda["table"], stamp(table))

    def test_unknown_is_not_a_negative_commitment(self):
        edits = [[0, 0, 0, 1, 8]]
        marked = [[0, 1, 0, 2, 2]]
        self.assertEqual(clauses(dict(status="write", edits=edits, held=marked), self.q["target"]),
                         {"opposed_write": 1, "opposed_member_hold": 1})
        self.assertEqual(clauses(dict(status="hold", edits=[], held=[]), self.q["target"]),
                         {"opposed_screen_hold": 2})
        self.assertEqual(clauses(dict(status="write", edits=edits, held=[]), self.q["target"]),
                         {"opposed_write": 1, "unknown": 1})

    def test_postsettlement_bound_is_not_a_choice(self):
        table, plan = self.score()
        physical = dict(game=self.q["game"], step=self.q["step"], commands=self.q["commands"],
                        target=2, rival=1, selected=0, known=[[0, 2, 0, 0], [1, 2, 0, 1], [2, 2, 2, 0]],
                        blocked=False, complete=[2], joint=[], total_untried=3, undisplayed=0)
        report = alternatives(self.q, physical, plan, table)
        self.assertEqual(report["strict"], [2])
        self.assertEqual(report["joint"], [])
        self.assertEqual(report["policy"]["fixed"]["strict"], 0)
        self.assertEqual(report["policy"]["all"]["strict"], 1)
        physical["known"][1][2] = 1
        with self.assertRaises(ValueError):
            alternatives(self.q, physical, plan, table)
        physical["blocked"] = True
        self.assertFalse(alternatives(self.q, physical, plan, table)["strict"])

    def test_no_target_is_not_a_free_success(self):
        self.q.update(target=[], local=dict(forecasts=[], selected=None))
        for arm in self.proposal["arms"].values():
            arm["forecasts"] = []
        table, plan = self.score()
        self.assertFalse(plan["changed"])
        self.assertFalse(plan["branches"])
        self.assertFalse(confirm(self.q, {key: [] for key in p.ARMS}, table, plan, set(), Counter()))
