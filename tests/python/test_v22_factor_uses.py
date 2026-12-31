from collections import Counter
from copy import deepcopy
from itertools import combinations, product
from types import SimpleNamespace
from unittest import TestCase

import numpy as np

from scripts import v22_factor_uses as F
from scripts import v22_factor_selection as compare
from scripts import v22_factor_trials as trials
from scripts.v22_factor_edits import abstract, bind, induction, rebind
from scripts.v22_operational import digest


def read(i):
    return [dict(symbol="input//1/0", port=i, args=[])]


class FactorUses(TestCase):
    def test_prequential_selection_keeps_conflicting_ties_and_one_receipt(self):
        images = {"signed": [0], "a": [1], "b": [2]}
        history = [dict(context=["x"], rewards=[["a", 1, 2], ["b", 1, 2]])]
        for programs in (list(images), list(reversed(images))):
            tie = compare.choose(history, ["x"], 1, programs, images, [])
            self.assertEqual((tie["agreed"], tie["id"]), (False, "signed"))
            self.assertEqual(compare.choose(history, ["x"], 1, programs, images, ["a"])["id"], "b")
            self.assertEqual(compare.choose(history, ["y"], 1, programs, images, ["a"])["id"], "signed")
        bad = [dict(context=["x"], rewards=[["a", 1, -1], ["b", -1, 100]])]
        self.assertEqual(compare.choose(bad, ["x"], 0, list(images), images, [])["id"], "signed")
        choice = dict(selected="unchanged", direct=dict(id="signed"), blocked=[], changed=True, different=True,
                      active=dict(id="unchanged", options=["unchanged"]), context=["x"],
                      programs=["signed", "unchanged"], concrete=["signed", "unchanged"])
        original = dict(state="measured", original=0, selected=1, direct=0, best=["signed"],
                        rewards=[["signed", 0, 0], ["unchanged", -1, -1]], retired=["unchanged"],
                        restored=[], replayed=False, net=-1, intervention=-1, positions=-1)
        ledger = []

        def pay(payment):
            compare.measure(ledger, choice, payment, [], [1], [0], [0], True, "e", "g", Counter())

        for change in (dict(positions=1), dict(net=1), dict(retired=[]), dict(replayed=True)):
            with self.assertRaises(ValueError):
                pay(dict(original, **change))
        pay(original)
        with self.assertRaises(ValueError):
            pay(original)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["blocked"], ["unchanged"])

    def test_incompatible_writes_block_the_entire_slot(self):
        use = dict(execution=dict(image=None), edits=[])

        def row(site, value):
            return dict(sites=[site], paths=["signed", "x"], images=[[0], [value]]), use

        rows = [row(1, 1), row(2, 1), row(1, 2)]
        self.assertNotIn("slot/x", compare.frames(rows, [0, 0], [0, 0]))
        self.assertEqual(compare.frames(rows[:2], [0, 0], [0, 0])["slot/x"], [1, 1])

    def test_transferred_proposal_is_pre_issue_and_disjoint(self):
        def witness(e, at):
            return dict(old=read(1), replacement=read(2), parent=e, roots=[e], settled=at, ancestor=None)
        r = F.Review()
        role = induction(witness("a", 5), witness("b", 9), 7, [])
        r.published["S"] = role
        c = (6, 2, 0)
        frame = np.uint8([[1, 1, 1]])
        group = {e: e for e in "abcdefg"}
        samples = [SimpleNamespace(command=c, event=e, windows=[[8, 8, 8] if e == "f" else [9, 9, 9]])
                   for e in "abcdef"]
        origin = dict(anchor="o", before="f", mode="full", reads=list("oabcdef"), protection=dict(remaining=2))
        table = {c: {"x": dict(phase=0, members=[[1, 0], [2, 0]], value=6)}}

        def bid(plan=origin, commands=None, offer=None, groups=group):
            return trials.propose(r, plan, samples, frame, commands or [c], table, offer, groups)

        q = bid()
        self.assertEqual(q["events"], list("fed"))
        self.assertEqual(q["guaranteed"], 4)
        self.assertEqual(q["predicted"], [6, 6])
        self.assertEqual(q["result"], digest([8, 6, 6]))
        self.assertIsNone(bid(commands=[(6, 1, 0)]))
        self.assertIsNone(bid(offer=dict(kind="continue")))
        self.assertIsNone(bid(groups=dict(group, d="a", c="a")))
        self.assertIsNone(bid(dict(origin, protection=dict(remaining=1))))
        for mode in ("no_discovery", "shadow", "no_retention", "no_opportunity"):
            self.assertIsNone(bid(dict(origin, mode=mode)))
        plan = dict(origin, factor_trial=q)
        probe = trials.probe_for("f", q)
        key = probe["question"]
        action = dict(id=6, x=2, y=0)
        offer = dict(question=key, action=action, subject=[q["problem"]], factor_probe=probe, control=False,
                     ready=True, reason="test_factor_program", source="effect_discrimination")
        cut = dict(source="factor_experiment", removed=[1], changed_command=True, changed_question=True,
                   replay=dict(choice=dict(action=dict(id=2), question="q")))
        ar = dict(candidates=[offer], source_replay=dict(contrasts=[cut]), choice=offer,
                  ranking_ready=[key], ready=[key], served=[key])
        vote = trials.admission(ar, plan, list(c))
        for changes in (dict(source_replay={}), dict(candidates=[]), dict(ranking_ready=[]),
                        dict(candidates=[dict(offer, control=True)]), dict(candidates=[dict(offer, search_probe={})])):
            with self.assertRaises(ValueError):
                trials.admission(dict(ar, **changes), plan, list(c))
        order = dict(plan, factor_admission=vote, selected=list(c), authority=False, seal="test")

        def receipt(color=8, edge="continuous", roots=group):
            return trials.measure(order, "g", edge, dict(frame=[[[color, 6, 6]]]), roots)

        self.assertEqual(receipt(7)["status"], "refuted")
        self.assertEqual(receipt(7)["errors"], 0)
        self.assertEqual(receipt(edge="reset")["status"], "unknown")
        self.assertEqual(receipt(roots=dict(group, g="f"))["status"], "unknown")
        paid = dict(event="g", before="f", seal="test", factor_trial=receipt())
        event = dict(event_id="g", before_ref="f", action=action)
        contract = dict(offer, before_ref="f", queries=[])
        record = dict(search_experiment=order, action=action)
        proof = dict(search_experiment=paid)
        self.assertEqual(trials.verify_service(record, contract, event, proof), ("resolved", "factor_measured"))
        with self.assertRaises(ValueError):
            trials.verify_service(record, dict(contract, before_ref="e"), event, proof)
        out = Counter()
        trials.settle(r, order, paid, out)
        self.assertEqual(out["factor_trial_added"], 1)
        self.assertIsNone(bid())
        with self.assertRaises(ValueError):
            trials.settle(r, order, paid, out)

    def test_frozen_prefix_only_and_cross_table_expression_failure(self):
        x = F.profile([1, 2], ["u", "v", "s"], [[1, 1], [2, 2], [3, 3]])
        rows = [(x, [True, False])]
        core = F.obstruction(rows, 2)
        self.assertEqual(core, [[1, 1], [1, 2]])
        self.assertEqual(F.obstruction([(x, [True, True]), (x, [False, False])], 2),
                         [[1, 1], [2, 1]])
        w = ([], core, False)
        frames = [[1, 4], [5, 6], [4, 1]]
        out = F.extension_for(w, rows, [5], x, frames)
        self.assertEqual(out["ports"], [[1, -1]])
        self.assertEqual(out["proof"]["columns"], [[True, False]])
        self.assertEqual(out["columns"], [[False, True]])
        self.assertIsNone(F.extension_for(w, rows, [3], x, frames)["proof"]["port"])
        self.assertIsNone(F.extension_for(([], core, True), rows, [5], x, frames)["proof"])
        with self.assertRaises(ValueError):
            F.extension_for(([[1, -5]], [], False), rows, [5], x, frames)

    def test_all_joint_classes_including_three_way_failure(self):
        subsets = [list(a) for n in range(4) for a in combinations(range(3), n)]
        cols = [[0, 1, 0, 1], [0, 0, 1, 1]]
        for rows in product(subsets, repeat=3):
            allowed = []
            for k in ((), (0,), (1,), (0, 1)):
                groups = {tuple(cols[j][i] for j in k) for i in range(3)}
                if all(any(all(v in rows[i] for i in range(3) if tuple(cols[j][i] for j in k) == g)
                           for v in range(3)) for g in groups):
                    allowed.append(set(k))
            self.assertEqual(F.minimal(cols, rows), {frozenset(k) for k in allowed if not any(a < k for a in allowed)})
        rows = [[1, 2], [2, 3], [1, 3], [7, 8]]
        for query, scope, expected in ((0, "conflict", []), (1, "local", [7, 8]), (2, "unknown", [])):
            r = F.conclusion([[0, 0, 0, 1, query]], rows, dict(status="inseparable"))
            self.assertEqual((r["scope"], r["options"]), (scope, expected))
            self.assertEqual(r["core"], [1, 2, 3] if query == 0 else [])
        with self.assertRaises(ValueError):
            F.conclusion(cols, rows[:3], dict(status="complete", minimal=[[1, 2]]))

    def test_role_does_not_vote_by_multiplicity(self):
        x = F.profile([1, 2], ["a", "b", "c"], [[1, 2], [1, 4], [1, 4]])
        use = dict(execution=dict(value=1, image=None, order=[2, 1]), edits=[], valid=True)
        r = F.observe(x, use, [1, 4])
        self.assertEqual(r["allowed"], [[1, 2, 3], [2, 3], [2]])
        self.assertEqual(r["counts"], [4, 3])
        self.assertEqual(r["verdicts"], [True, None, True])
        self.assertEqual(F.obligations([(x, use)], [0, 0, 0], [1, 3, 7]),
                         dict(domain=[3], operation=[2], relation=[1], selection=[]))
        self.assertIsNone(F.surfaces([(x, dict(use, execution=dict(image=v))) for v in x["images"]],
                                     [1, 2], [1, 2], [1, 2])["active"])

    def test_unknown_never_supplies_a_confirmation(self):
        frame = np.uint8([[1, 1]])
        cost = dict(elapsed_ns=1, allocated=0, compile_ns=0)
        order = dict(seal="s", before="e", anchor="a", reads=["a", "e"], selected=[1, -1, -1],
                     served=False, mode="full")
        plan = dict(order="s", at=4, version=5, control=False, uses=[], state="signed", pending=None,
                    selection=None, cost=cost)
        plan["seal"] = digest(plan)
        issue = dict(factor_uses=plan, step_review=dict(factors=plan["seal"]),
                     adjacent_effect=dict(forecast=dict(edits=[], expects_empty=True)))
        paid = dict(state="checked", event="p", seal=plan["seal"], separation="unknown", group=None,
                    retain=False, checked=[], original=1, binding=None, selection=None,
                    costs=dict(feedback=cost, verification=dict(fixed_ns=0, chosen_ns=0, direct_ns=0)),
                    surface_scores=F.surfaces([], [1, 1], [1, 1], [2, 1]),
                    gaps=dict(domain=[1], operation=[], relation=[], selection=[]))
        review = F.Review(version=5)
        frozen = review.prepare(order, frame, issue)

        def opened(row):
            return review.settle(frozen, order, dict(event="p", boundary="continuous"), row,
                                 dict(frame=[[[2, 1]]]), dict(p=None, e="E"))

        self.assertEqual(opened(paid)["factor_gap_domain"], 1)
        self.assertFalse(review.missing)
        for change in (dict(gaps={}), dict(retain=True), dict(event="e"), dict(separation="separate"),
                       dict(binding={}), dict(costs=dict(feedback=cost, verification=dict(
                           fixed_ns=1, chosen_ns=0, direct_ns=0))),
                       dict(original=0), dict(surface_scores=dict(paid["surface_scores"], proposed=0))):
            with self.assertRaises(ValueError):
                opened(dict(paid, **change))
        for change in (dict(at=2), dict(state="unsigned"), dict(pending={}), dict(control=True)):
            p = dict(plan, **change)
            del p["seal"]
            p["seal"] = digest(p)
            with self.assertRaises(ValueError):
                review.prepare(order, frame, dict(issue, factor_uses=p, step_review=dict(factors=p["seal"])))

    def test_reconstruct_from_different_parent_and_delete(self):
        def sample(parent, at):
            return dict(old=read(1), replacement=read(2), parent=parent, roots=[parent], settled=at, ancestor=None)
        a, b = sample("a", 5), sample("b", 9)
        rule = induction(a, b, 3, [])
        x = F.profile([3, 5, 9], ["s", "p", "r"], [[1, 2, 1], [3, 3, 3], [1, 4, 5]])
        r = rebind([rule], x, 2, [3, 3, 3], None, F.evaluate)
        self.assertEqual(r["image"], [3, 2, 1])
        self.assertTrue(r["opportunity"])
        self.assertFalse(rebind([rule], x, 2, r["image"], None, F.evaluate)["opportunity"])
        self.assertFalse(rebind([rule], x, 2, r["without"], rule["id"], F.evaluate)["opportunity"])
        self.assertIsNone(bind(abstract(a, dict(b, replacement=read(3)), 3), read(1)))
        for wrong in (dict(parent="a"), dict(roots=["a"]), dict(replacement=read(3))):
            with self.assertRaises(ValueError):
                induction(a, dict(b, **wrong), 3, [])
        for bad in (read(0), read(4), read(1)+read(3), [dict(symbol="input//1/1", port=1, args=[])],
                    [dict(symbol="complement/1/1/0", port=0, args=[1])]):
            with self.assertRaises(ValueError):
                F.evaluate(deepcopy(x), 2, bad)
