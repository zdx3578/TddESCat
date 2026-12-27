"""End-to-end evidence joins, using minimal ledgers that have already passed the wire audit."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_object_closure import close_game, coverage


def ledger_case():
    rows = [dict(step=i, event=str(i), command="c"+str(i), prefix="p"+str(i), decision="d"+str(i),
                 before=str(i-1), action=[6, i, 0], retries=0, failures=[], refused=[])
            for i in range(1, 4)]
    rows[1].update(source="operational", comparisons={"early": [6, 1, 1]})
    missing = dict(supplier="no", kind="operational", question="q",
                   missing=[dict(reason="omitted", target=[2, 1, 1, 0], observed=None)])
    rows[1].update(retries=1, failures=[missing], refused=[
        dict(**missing, order=1, decision="d2", attempted=dict(id=6, x=2, y=0), issued=[6, 2, 0],
             issued_supplier=["yes"])])
    timeline = [dict(**r, response={"frame": [r["step"]]}) for r in rows]
    members = [[0, 0, 1], [0, 1, 1]]
    goals = [[2, 0, 1, 0], [2, 1, 1, 0]]
    key = digest(["obj", ["1"]])
    proof = dict(version="obj", goal_size=2, goal_offsets=digest(members), support=["1"],
                 readings=dict(radius=dict(status="separated", witness=dict(left_answer=[1], right_answer=[0]))))
    main = dict(step=2, event="2", law="a", action=[6, 2, 0], origin=[2, 0], supplier="yes", primary=True,
                program="obj", changed=True, hit=True, goals=goals, members=members, readings=["radius"],
                source_atoms=[["1", [2, 0]]], pairs=["pair"], basis="fixed", fixed_target=key,
                next_consumption=dict(event="3", step=3, binding=[2, 0], served=1, ready=2, shifted=True, program="edit"))
    later = dict(step=3, event="3", law="b", action=[6, 3, 0], origin=[3, 0], supplier="later", primary=True,
                 program="edit", hit=True, goals=[[3, 0, 1, 0], [3, 1, 1, 0]],
                 members=deepcopy(members), source_atoms=[["2", [2, 0]]])
    chain = dict(**main, connected=True, complete=True, discriminated=True, early=[dict(id="pair", arm=0)])
    linked = dict(game="g", chains=[chain, dict(**later, connected=False)], verified=1, reissued=1)
    plan = dict(id="pair", step=2, command="c2", prefix="p2", decision_sha256="d2", suppliers=["yes"],
                selected=[6, 2, 0], alternative=[6, 1, 1], goals=deepcopy(goals), holds=[], reasons=["early"])
    case = dict(plan=plan, verdict="selected_only",
                effects=dict(selected=dict(hit=True, changes=[True, True], holds=[]), alternative=dict(hit=False)))
    selected = dict(status="aligned", receipt=digest(timeline[1]["response"]), sha256="left")
    arm = dict(index=0, selected_reproduced=True, evidence=dict(selected=selected, alternative=dict(
        status="aligned", sha256="right")))
    ledger = SimpleNamespace(rows=rows, uses=[main, later], deletions={key: proof})
    return ledger, dict(game="g", cases=[case], arms=[arm]), linked, timeline


class ObjectClosure(unittest.TestCase):
    def test_two_payments_one_refusal_same_command(self):
        ledger, report, links, events = ledger_case()
        data = close_game("g", ledger, report, links, events)
        self.assertEqual(data["counts"]["rebound_hit"], 1)
        self.assertEqual(data["counts"]["refused"], 1)
        self.assertEqual(data["withdrawals"][0]["retries"][0]["reselected"], [6, 2, 0])
        self.assertFalse(data["causal_authority"])
        self.assertFalse(coverage([data])["complete_horizon"])
        with self.assertRaises(ValueError):
            coverage([data, data])
        full = [dict(data, game=str(i), counts=dict(data["counts"], actions=50)) for i in range(25)]
        self.assertTrue(coverage(full)["complete_horizon"])
        extended = [dict(row, counts=dict(row["counts"], actions=300)) for row in full]
        self.assertTrue(coverage(extended, budget=300)["complete_horizon"])
        self.assertFalse(coverage(extended)["complete_horizon"])
        self.assertFalse(coverage(full, budget=300)["complete_horizon"])
        with self.assertRaises(ValueError):
            coverage(full, budget=49)
        full[0]["counts"]["actions"] -= 1
        full[1]["counts"]["actions"] += 1
        self.assertFalse(coverage(full)["complete_horizon"])

    def test_new_multi_axis_claim_requires_all_witnesses(self):
        ledger, report, links, events = ledger_case()
        use = ledger.uses[0]
        use.update(axis_agreement=1, alternatives=[["radius"], ["offsets"]])
        proof = ledger.deletions[use["fixed_target"]]
        with self.assertRaisesRegex(ValueError, "missing sufficient"):
            close_game("g", ledger, report, links, events)
        proof["axis_deletions"] = [
            dict(axes=["radius"], readings=proof["readings"]),
            dict(axes=["offsets"], readings=dict(offsets=deepcopy(proof["readings"]["radius"])))]
        self.assertEqual(close_game("g", ledger, report, links, events)["counts"]["rebound_hit"], 1)
        proof["axis_deletions"][1]["readings"]["offsets"]["status"] = "unresolved"
        with self.assertRaisesRegex(ValueError, "unproven alternative"):
            close_game("g", ledger, report, links, events)

    def test_guard_cannot_claim_or_conceal_a_confirmed_effect(self):
        ledger, report, links, events = ledger_case()
        use = ledger.uses[0]
        proof = ledger.deletions[use["fixed_target"]]
        link = links["chains"][0]
        use["source_atoms"].extend([["1", [0,0]], ["1", [1,0]]])
        proof.update(scope_deletions=[[[0,0,1,2,3]]],
                     readings=dict(radius=dict(status="unresolved", witness=None, unknown=2)))
        guards = [dict(axes=["radius"], name="radius", rows=[1,2,3])]
        with self.assertRaisesRegex(ValueError, "missing or borrowed"):
            close_game("g", ledger, report, links, events)
        link["scope_guards"] = use["scope_guards"] = guards
        with self.assertRaisesRegex(ValueError, "domain guard"):
            close_game("g", ledger, report, links, events)
        link["connected"] = False
        links.update(verified=0, reissued=0)
        checked = close_game("g", ledger, report, links, events)
        self.assertEqual(len(checked["successes"]), 0)
        self.assertEqual(checked["counts"]["scope_limited"], 1)
        self.assertEqual(checked["scope_limited"][0]["restrictions"][0]["atoms"], use["source_atoms"])
        report["cases"][0]["plan"]["selected"] = [6, 2, 2]
        with self.assertRaisesRegex(ValueError, "unbound full-domain"):
            close_game("g", ledger, report, links, events)

    def test_member_holds_are_compared_separately(self):
        ledger, report, links, events = ledger_case()
        ledger.uses[0]["goals"][1][3] = 1
        case, = report["cases"]
        plan = case["plan"]
        plan["holds"] = [plan["goals"].pop()[:3]]
        case["effects"]["selected"].update(changes=[True], holds=[True])
        self.assertEqual(close_game("g", ledger, report, links, events)["counts"]["rebound_hit"], 1)
        for bad in ([], [[2, 0, 1]], [[2, 1, 2]]):
            changed = deepcopy(report)
            changed["cases"][0]["plan"]["holds"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                close_game("g", ledger, changed, links, events)

    def test_shifted_offer_and_later_revision_are_not_a_second_dispatch(self):
        ledger, report, links, events = ledger_case()
        ledger.uses[1]["origin"] = [2, 0]
        ledger.uses[1]["goals"] = deepcopy(ledger.uses[0]["goals"])
        links["chains"][1]["origin"] = [2, 0]
        result = close_game("g", ledger, report, links, events)
        self.assertEqual(result["counts"]["reissued"], 1)
        self.assertEqual(result["counts"]["reissued_elsewhere"], 0)
        ledger.uses[0]["next_consumption"]["served"] = 0
        ledger.uses.pop()
        links["chains"].pop()
        links["reissued"] = 0
        result = close_game("g", ledger, report, links, events)
        self.assertEqual(result["counts"]["connected"], 1)
        self.assertEqual(result["counts"]["version_changed"], 1)
        self.assertNotIn("revised", result["counts"])
        self.assertEqual(result["counts"]["reissued_hit"], 0)

    def test_different_preimage_or_approval_cannot_receive_credit(self):
        changes = [
            lambda a, b, c, d: a.uses[1]["members"].pop(),
            lambda a, b, c, d: a.uses[1]["goals"].pop(),
            lambda a, b, c, d: b["cases"][0]["effects"]["selected"]["changes"].pop(),
            lambda a, b, c, d: d.append(d[1]),
            lambda a, b, c, d: a.uses[1].update(source_atoms=[["2", [1, 0]]]),
            lambda a, b, c, d: a.uses[0].update(source_atoms=[["2", [1, 0]]]),
            lambda a, b, c, d: next(iter(a.deletions.values()))["readings"]["radius"].update(witness=None),
            lambda a, b, c, d: b["arms"][0].update(selected_reproduced=False),
            lambda a, b, c, d: b["cases"][0]["plan"].update(alternative=[6, 0, 5]),
            lambda a, b, c, d: b["cases"][0]["plan"]["goals"].pop(),
            lambda a, b, c, d: b["cases"][0].update(verdict="both"),
            lambda a, b, c, d: c["chains"].reverse(),
            lambda a, b, c, d: d[1].update(response={}),
            lambda a, b, c, d: a.rows[1]["refused"][0].update(order=3),
            lambda a, b, c, d: a.rows[1]["refused"][0]["issued_supplier"].append("no"),
            lambda a, b, c, d: a.rows[1]["refused"][0]["missing"].clear(),
        ]
        for i, change in enumerate(changes):
            with self.subTest(change=i):
                case = ledger_case()
                change(*case)
                with self.assertRaises(ValueError):
                    close_game("g", *case)

    def test_first_consumption_can_precede_first_paid_rebind(self):
        ledger, report, links, timeline = ledger_case()
        main, other = ledger.uses
        main["next_consumption"]["served"] = 0
        links["reissued"] = 0
        fourth = dict(ledger.rows[-1], event="4", step=4, command="c4", prefix="p4", before="3",
                      decision="d4", action=[6, 4, 0], comparisons={"early": [1, -1, -1]})
        timeline.append(dict(fourth, response={"frame": [4]}))
        ledger.rows.append(fourth)
        other.update(step=4, event="4", action=fourth["action"], pairs=["pair4"], program="revised-again")
        links["chains"][1] = dict(other, connected=False,
                                  early=[dict(id="pair4", verdict="selected_only", arm=1, reproduced=True)])
        arm = deepcopy(report["arms"][0])
        arm["index"] = 1
        arm["evidence"]["selected"]["receipt"] = digest(timeline[3]["response"])
        report["arms"].append(arm)
        plan = dict(report["cases"][0]["plan"], id="pair4", step=4, command="c4", prefix="p4",
                    decision_sha256="d4", suppliers=["later"], selected=[6, 4, 0], alternative=[1, -1, -1],
                    goals=deepcopy(other["goals"]))
        case = deepcopy(report["cases"][0])
        case["plan"] = plan
        case["effects"]["alternative"].update(changes=[False, True], holds=[])
        report["cases"].append(case)
        result = close_game("g", ledger, report, links, timeline)
        self.assertEqual(result["counts"]["reissued"], 0)
        self.assertEqual(result["counts"]["later_unique_events"], 1)
        self.assertEqual(result["counts"]["later_unique_pairs"], 1)
        data = result["successes"][0]["subsequent"]
        self.assertEqual([r["step"] for r in data.values()], [4, 4, 4])
        self.assertEqual(data["moved_primary_hit"]["comparison"]["alternative"], [1, -1, -1])
        for edit in (lambda b: b["cases"][1]["plan"].update(command="c3"),
                     lambda b: b["cases"][1]["plan"].update(holds=[[2, 2, 2]]),
                     lambda b: b["cases"][1]["effects"]["alternative"].update(hit=True),
                     lambda b: b["arms"][1]["evidence"]["selected"].update(receipt="different")):
            bad = deepcopy(report)
            edit(bad)
            with self.assertRaises(ValueError):
                close_game("g", ledger, bad, links, timeline)

    def test_primary_and_shifted_must_apply_to_one_paid_record(self):
        ledger, report, links, events = ledger_case()
        other = ledger.uses[1]
        other["primary"] = False
        later = dict(other, supplier="another", primary=True, origin=[2, 0], goals=ledger.uses[0]["goals"])
        ledger.uses.append(later)
        links["chains"].append(dict(later, connected=False))
        ledger.uses[0]["next_consumption"]["served"] = 2
        result = close_game("g", ledger, report, links, events)
        self.assertEqual(result["counts"]["later_moved"], 1)
        self.assertEqual(result["counts"]["later_moved_primary_hit"], 0)
        self.assertIsNone(result["successes"][0]["subsequent"]["moved_primary_hit"])
