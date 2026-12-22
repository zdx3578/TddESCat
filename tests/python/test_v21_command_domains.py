"""Ordinary commands, qualified opportunities and visible contrasts have separate denominators."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_command_domains import (CLICKS, CommandDomains, address, group_bounds, masks, packed,
                                          primary_control, projection)
from scripts.v21_goal_settlements import service_scope


def unpack(value):
    if isinstance(value, str):
        return int(value, 16)
    return sum(1 << bit for bit in value)


def case(seq, number=1, previous=1, change=1):
    act = dict(id=number)
    ref, before, key = str(seq), str(seq-1), "c"+str(seq)
    previous_frame = dict(game_id="test", guid="session", levels_completed=0, state="NOT_FINISHED",
                          available_actions=[1, 2, 7], action_input=dict(id=previous), frame=[[[1, 2]]])
    chosen = dict(question="primary", ready=True, action=act)
    arb = dict(ready=["primary"], choice=chosen, candidates=[chosen])
    decision = dict(command_id=key, before_ref=before, task_arbitration=arb, action=act, question_contracts=[])
    event = dict(event_id=ref, before_ref=before, completion="confirmed", action=act, frame_count=1,
                 sequence=seq, command_ref=key)
    unit = dict(source=dict(event=ref, before=before, action=act), boundary="continuous",
                phases=[dict(phase=0, from_before=change)])
    check = dict(event_ref=ref, action_object_unit=unit)
    actions = [dict(id=k, legal=1, offered=int(k == number), ready=int(k == number), selected=int(k == number))
               for k in previous_frame["available_actions"]]
    census = dict(before_ref=before, commands=3, components=2, selected_without_motion_reader=2,
                  isolated=number == 7, actions=actions, motion_readers=[])
    return decision, check, event, previous_frame, census, {ref: ref, before: before}, {}, {}


class Domains(unittest.TestCase):
    def test_bit_partition_does_not_credit_a_neighbor_or_an_alias(self):
        self.assertEqual(address(dict(id=6, x=63, y=63)), (6, 1 << 4095))
        for mask in [0, CLICKS, 1, 1 << 4095, 5, 11 << 185]:
            self.assertEqual(unpack(packed(mask)), mask)
        actions = [dict(id=6, x=x, y=0) for x in [0, 0, 1, 2, 3]]
        offers = [dict(ready=i > 0, action=a, question=str(i)) for i, a in enumerate(actions)]
        arb = dict(ready=["1", "2", "3"], ranking_ready=["1", "2"], choice=offers[1], candidates=offers)
        offers[-1]["ready"] = False
        d = dict(task_arbitration=arb, action=actions[1])
        p = dict(available_actions=[6])
        o = dict(commands=4096, actions=[dict(id=6, legal=4096, offered=4, ready=3, selected=1)])
        result, _ = masks(p, d, o)
        self.assertEqual(result[6], [CLICKS, 15, 7, 3, 1])
        self.assertEqual(list(map(unpack, projection(result)["6"])), [8, 4, 2, 1])
        for change in [dict(id=6, x=64, y=0), dict(id=6, x=False, y=0), dict(id=1, x=0), dict(id=0)]:
            with self.assertRaises(ValueError):
                address(change)
        for ranks in ([], ["missing"], ["2"], ["0", "1"]):
            with self.assertRaises(ValueError):
                masks(p, dict(d, task_arbitration=dict(arb, ranking_ready=ranks)), o)
        with self.assertRaises(ValueError):
            masks(p, d, dict(o, commands=4095))

    def test_isolated_actions_and_breaks_clear_both_sides(self):
        audit = CommandDomains()
        for i, a, p in ((2, 1, 1), (3, 2, 1), (4, 7, 2), (5, 1, 7), (6, 2, 1), (7, 2, 2), (9, 1, 1)):
            audit.observe(*case(i, a, p, change=i))
        result = audit.report(7)
        self.assertEqual([r["tail"] for r in result["windows"]], [False, True])
        contrast, = result["contrasts"]
        self.assertEqual((contrast["first"], contrast["second"], contrast["source"]), ("2", "3", "overlap"))
        self.assertFalse(contrast["clock_excluded"])
        repeat, = result["repeats"]
        self.assertEqual((repeat["first"], repeat["second"], repeat["change"]), ("6", "7", "none"))
        self.assertTrue(repeat["different_response"])
        self.assertEqual(result["domains"]["7"]["readable"], 0)
        self.assertEqual(result["domains"]["4"]["status"], "no_opportunity")
        self.assertEqual(result["domains"]["2"]["distinct"]["paid"], 1)
        with self.assertRaises(ValueError):
            audit.observe(*case(9))
        with self.assertRaises(ValueError):
            audit.report(6)
        with self.assertRaises(ValueError):
            audit.observe(*case(8))
        for ix, attr, value in [(1, "event_ref", "other"), (2, "frame_count", 0),
                                (2, "completion", "sent"), (4, "isolated", True)]:
            args = case(10)
            args[ix][attr] = value
            with self.assertRaises(ValueError):
                audit.observe(*args)

    def test_group_range_does_not_turn_unknown_or_missing_into_a_success(self):
        def paid(group, vote="supported", **kwargs):
            service = dict(status="adoption", group=group, scope="s", qualified=True, verified=True,
                           outside=True, eligible=True, conflict=False, settlement=vote)
            service.update(kwargs)
            return dict(group=group, control=service)
        self.assertIsNone(group_bounds([paid(None)])["observed_range"])
        rows = [paid("a"), paid("a"), paid("b", "refuted"), paid("b"), paid("c", qualified=False),
                paid("d", eligible=False), paid("e", verified=False), paid("f", outside=False), paid(None)]
        summary = group_bounds(rows)
        self.assertEqual(summary["scope_groups"], 6)
        self.assertEqual(summary["unresolved"], 4)
        self.assertEqual(summary["ungrouped_receipts"], 1)
        self.assertEqual(summary["observed_range"], [1/6, 1-1/6])
        self.assertFalse(summary["independent_sampling"])

    def test_co_service_qualification_and_issuance_are_distinct(self):
        d, check, e = case(4)[:3]
        q, s = "primary", "target"
        grant = dict(id="g")
        d["scoped_use_version"] = 4
        d["task_arbitration"]["choice"]["control_use"] = dict(mode="adopt", scope=s, grant="g")
        use = dict(question=q, scope=s, grant=grant, participation="dispatch", before_ref="3",
                   definition=dict(action=e["action"]))
        d["question_contracts"] = [dict(control_use=use)]
        r = dict(event="4", question=q, scope=s, grant=grant, participation="dispatch",
                 status="supported", source_outside=True, group="group", scope_conflict=False, withdrawal=None)
        controls = {q: dict(receipt=r, verified=True)}
        fact = dict(event="4", id="f", scope=service_scope(q, s), reader=q, purpose="control",
                    outcome="supported", eligible=True)
        check["scoped_settlement"] = dict(facts=[fact])
        row = dict(action=e["action"], grant="g", scope=s, question=q)
        rank = dict(event="4", before="3", available=[row])
        result = primary_control(d, check, controls, rank)
        self.assertTrue(result["qualified"] and result["verified"] and result["eligible"])
        self.assertFalse(primary_control(d, check, controls, None)["qualified"])
        with self.assertRaises(ValueError):
            primary_control(d, check, controls, dict(rank, available=[dict(row, scope="other")]))
        with self.assertRaises(ValueError):
            primary_control(d, check, {q: dict(receipt=dict(r, event="5"), verified=True)}, rank)
        changed = deepcopy(d)
        changed["question_contracts"][0]["control_use"]["participation"] = "shared"
        shared = primary_control(changed, check, controls, rank)
        self.assertEqual((shared["status"], shared["shared"]), ("none", 1))
        self.assertNotIn("adopted", shared)

    @unittest.skipUnless(os.getenv("TDDE_DOMAINS_PUBLIC"), "real public command prefix")
    def test_original_command_grid_including_the_incomplete_tail(self):
        from scripts.v14_click_binding import checked_click_binding
        from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
        from scripts.v20_control import checked_action_opportunities
        from tests.bench.v21_domain_matrix import confirmed

        public = Path(os.environ["TDDE_DOMAINS_PUBLIC"])
        groups = confirmation_groups(json.loads((public / "learning/session.json").read_bytes()))
        audit = CommandDomains()
        receipts, count = {}, 0
        tested = False
        for _, _, event, prior, raw, d, check in confirmed(public, 10**9):
            receipts[event["event_id"]] = event, raw
            if not d:
                continue
            count += 1
            grid = {}
            checked_click_binding(d, check, event, prior, raw, required=True, grid_report=grid)
            record_confirmation_group(groups, event, d, check, receipts.__getitem__)
            census = checked_action_opportunities(d, event, prior)
            args = (d, check, event, prior, census, groups, {})
            if event["action"]["id"] == 6 and not tested:
                with self.assertRaises(ValueError):
                    audit.observe(*args, dict(grid, point_count=grid["point_count"]+1))
                wrong = deepcopy(grid)
                wrong["address"]["point"][0] ^= 1
                with self.assertRaises(ValueError):
                    audit.observe(*args, wrong)
                tested = True
            audit.observe(*args, grid)
            last = audit.rows[-1]
            for i, stages in last["masks"].items():
                self.assertEqual(stages[1], sum(map(unpack, projection(last["masks"])[str(i)])))
        result = audit.report(count)
        self.assertTrue(tested)
        self.assertEqual(result["windows"][-1]["last"], count)
        self.assertEqual(result["windows"][-1]["tail"], bool(count % 5))
        clicks = result["domains"]["6"]
        self.assertEqual(clicks["occurrences"]["offered"], sum(clicks["offered_classes"].values()))
        self.assertEqual(clicks["occurrences"]["legal"], clicks["menus"] * 4096)
        self.assertEqual(clicks["distinct"]["paid"] + unpack(clicks["untried_legal"]).bit_count(), 4096)
        self.assertEqual(sum(clicks["selected_kind"].values()), clicks["occurrences"]["paid"])
