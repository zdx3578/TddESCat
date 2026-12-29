"""刪除历史成员、改写源端口和捏造已付实验均应失败。"""
from copy import deepcopy
import unittest

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_generated_routes import (RouteReview, digest, frozen_effects, paired_request, paid_readings,
                                          summary, totals, verify_subgoal)


ONE, TWO = [1, -1, -1], [2, -1, -1]


def screen(x, v=3):
    return np.array([[x, x, v], [4, 4, 5]], dtype=np.uint8)


def change(n, cmd, before, after):
    return original(dict(event_id=f"e{n}", before_ref=f"e{n-1}"), cmd, before.ravel(), [after.ravel()])


class GeneratedRouteChecks(unittest.TestCase):
    def setUp(self):
        self.frame = screen(1)
        self.samples = [change(1, ONE, screen(1), screen(2)), change(2, TWO, screen(2), screen(1)),
                        change(3, TWO, screen(2, 8), screen(5, 8))]
        self.pred = frozen_effects(self.samples, self.frame, ONE)
        self.plan = dict(caller=TWO, wanted=[[0, 0, 2], [1, 0, 2]], holds=[[2, 0, 3]],
                         sources=["e1", "e2"], candidates=[ONE], blocked=[], possible=[], universal=[], unknown=[ONE])
        self.effect = dict(id=digest([[1, 2], 0, 2, 1]), members=[[0, 0], [1, 0]], phase=0, prior=2, value=1,
                           guards=self.plan["wanted"]+self.plan["holds"], evidence=[dict(value=1, sources=["e2"])],
                           guard_witnesses=[dict(guard=[2, 0, 3], source="e2", counterexample="e3")],
                           sources=["e2"], rivals=[])

    def test_joint_sources_and_necessary_guard(self):
        def validate(plan, effect, forecast):
            verify_subgoal(plan, effect, ONE, self.frame, self.samples, forecast)

        validate(self.plan, self.effect, self.pred)
        with self.assertRaises(ValueError):
            validate(dict(self.plan, universal=[ONE]), self.effect, self.pred)
        with self.assertRaises(ValueError):
            validate(self.plan, dict(self.effect, members=[[0, 0]]), self.pred)
        with self.assertRaises(ValueError):
            validate(dict(self.plan, holds=[]), dict(self.effect, guards=self.plan["wanted"], guard_witnesses=[]), self.pred)
        forged = deepcopy(self.effect)
        forged["guard_witnesses"][0]["counterexample"] = "e2"
        with self.assertRaises(ValueError):
            validate(self.plan, forged, self.pred)
        torn = deepcopy(self.pred)
        next(iter(torn.values()))["members"] = [[1, 0]]
        with self.assertRaises(ValueError):
            validate(self.plan, self.effect, torn)

    def test_bind_every_hidden_guard_to_the_original_opportunity(self):
        """Every removal and its training source must be recoverable, even for an empty context."""
        newer = deepcopy(self.samples[1])
        newer.before, newer.event = "e3", "e4"
        samples = [*self.samples, newer]
        effect, plan = deepcopy(self.effect), deepcopy(self.plan)
        plan["sources"].append("e4")
        effect["sources"].append("e4")
        effect["evidence"][0]["sources"].append("e4")
        # The older positive is also in scope, but was not the origin of this construction.
        with self.assertRaisesRegex(ValueError, "guard"):
            verify_subgoal(plan, effect, ONE, self.frame, samples, self.pred)
        effect["guard_witnesses"][0]["source"] = "e4"
        verify_subgoal(plan, effect, ONE, self.frame, samples, self.pred)
        effect = dict(self.effect, guards=self.plan["wanted"], guard_witnesses=[])
        plan = dict(self.plan, holds=[], possible=[ONE], universal=[ONE], unknown=[])
        verify_subgoal(plan, effect, ONE, self.frame, self.samples[:2], self.pred)
        effect.pop("guard_witnesses")
        with self.assertRaisesRegex(ValueError, "guard"):
            verify_subgoal(plan, effect, ONE, self.frame, self.samples[:2], self.pred)

    def test_invalid_predecessor_opens_a_new_observation_domain(self):
        audit = RouteReview()
        audit.align(self.samples, {}, "e3")
        audit.pending["one"] = dict(event="e1")
        audit.issued.append(dict(event="e2"))
        enabled = dict(operational_domain=dict(events=["e1", "e2", "e3"]))
        self.assertEqual(audit.align(self.samples, enabled, "e3"), self.samples)
        self.assertIn("one", audit.pending)
        retired = dict(operational_domain=dict(events=["e1", "e3"]))
        self.assertEqual(audit.align(self.samples, retired, "e3"), self.samples[2:])
        self.assertEqual(audit.anchor, "e2")
        self.assertNotIn("one", audit.pending)
        self.assertEqual(audit.issued, [dict(event="e2")])
        self.assertEqual(audit.align(self.samples, dict(operational_domain=dict(events=[])), "e3"), [])
        self.assertEqual(audit.anchor, "e3")

    def test_a_companion_can_read_only_the_same_unranked_command(self):
        from scripts.v22_generated_routes import companion
        offer = dict(kind="experiment", command=ONE)
        issue = dict(companion=True, question="q", offered=ONE, offer=offer, served=True,
                     changed=False, selected=ONE, without=ONE)
        arb = dict(service_vote_version=1, ranking_ready=["active"], ready=["active", "q"],
                   served=["active", "q"], choice=dict(question="active"))
        self.assertTrue(companion(issue, arb))
        self.assertFalse(companion(dict(issue, companion=False), dict(arb, ranking_ready=["active", "q"])))
        for changed in (dict(issue, companion=False), dict(issue, selected=TWO), dict(issue, without=TWO),
                        dict(issue, offer=dict(offer, kind="prepare")), dict(issue, changed=True), dict(issue, served=False)):
            with self.assertRaises(ValueError):
                companion(changed, arb)
        with self.assertRaises(ValueError):
            companion(issue, dict(arb, ranking_ready=["q", "active"]))
        with self.assertRaises(ValueError):
            companion(issue, dict(arb, served=["active", "q", "q"]))

    def test_no_future_frame(self):
        forecast = dict(command=ONE, effects=[dict(self.effect, phase=2)])
        issue = dict(selected=ONE, predictions=[forecast])
        early, = paid_readings(issue, [screen(1)])
        self.assertIsNone(early["matched"])
        self.assertEqual(early["observed"], [])
        truth, = paid_readings(issue, [screen(9), screen(1)])
        self.assertTrue(truth["matched"])
        bad = screen(1)
        bad[0, 1] = 8
        partial, = paid_readings(issue, [screen(9), bad])
        self.assertFalse(partial["matched"])
        self.assertEqual(paid_readings(dict(issue, selected=TWO), [screen(1)]), [])

    def test_same_issued_opportunity_once(self):
        review = RouteReview()
        old = dict(event="e1", command=ONE, value=1)
        review.pending["k"] = old
        issue = dict(served=False)
        self.assertEqual(review.close(issue, "e2", [], False, [1, 2]), ([], []))
        reads = [dict(key="k", value=4, observed=[1, 1], matched=False)]
        closed, used = review.close(issue, "e3", reads, False, [1, 2])
        self.assertEqual(closed, ["k"])
        self.assertEqual(used[0]["avoided"], -2)
        self.assertEqual(review.close(issue, "e4", reads, False, [1, 2]), ([], []))
        self.assertEqual(totals([dict(avoided=-2), dict(avoided=1)])["avoided"], -1)
        self.assertEqual(summary([])["reviewed"], 0)

    def test_link_a_rebuild_and_its_first_use_to_actual_programs(self):
        audit = RouteReview()
        offer = dict(kind="prepare", command=ONE, effect=self.effect, opened=None, plan=self.plan,
                     proof="new", scope="binding")
        audit.retired["binding"] = dict(event="e4", proof="former")
        prior = dict(k=dict(event="e1", command=ONE, value=1, program="p1"))
        reads = [dict(id="p2", key="k", value=4, observed=[1, 1], matched=False)]
        audit.pending = dict(prior)
        closed, reused = audit.close(dict(served=False), "e5", reads, False, [1, 2])
        evidence = audit.evidence(offer, prior, "e5", reads, closed, reused)
        self.assertEqual(evidence["proposal"]["revisions"], ["e4"])
        self.assertEqual(evidence["proposal"]["sources"], ["e1", "e2"])
        used = evidence["reused"]
        self.assertEqual((used["program"], used["current_program"]), ("p1", "p2"))
        self.assertEqual((used["opened"], used["event"], used["avoided"]), ("e1", "e5", -2))
        self.assertEqual(evidence["closed"], used)
        audit.reset()
        self.assertEqual(audit.evidence(offer, {}, "e6", [], [], [])["proposal"]["revisions"], [])

    def test_sealed_alternative_never_takes_answer(self):
        event = dict(command_ref="c", dispatch=dict(decision_sha256="d"))
        proposal = dict(kind="prepare", command=ONE, effect=self.effect, plan=self.plan, scope="s", proof="v")
        issue = dict(offer=proposal, served=True, changed=True, selected=ONE, without=TWO, before="e3")
        answers = {tuple(ONE): self.pred, tuple(TWO): {}}
        plan = paired_request(event, issue, self.frame, answers, 4, "frozen")
        self.assertEqual(plan["goals"], [[0, 0, 1, 2, 1], [1, 0, 1, 2, 1]])
        self.assertEqual(plan["holds"], [[2, 0, 3]])
        self.assertTrue(plan["separates"])
        self.assertEqual((plan["mode"], plan["generated_arm"]), ("changed", "selected"))
        for altered in (dict(issue, offer=None), dict(issue, without=[7, -1, -1]),
                        dict(issue, offer=dict(proposal, effect=dict(self.effect, phase=1)))):
            self.assertIsNone(paired_request(event, altered, self.frame, answers, 4, "frozen"))
        retained = dict(issue, selected=TWO, changed=False, served=False)
        declined = paired_request(event, retained, self.frame, answers, 4, "frozen")
        self.assertEqual((declined["mode"], declined["generated_arm"]), ("retained", "alternative"))
        self.assertEqual(declined["goals"], [[0, 0, 1, 1, 2], [1, 0, 1, 1, 2]])
        self.assertFalse(declined["served"])
        self.assertEqual(declined["alternative"], ONE)
        repeated = paired_request(event, dict(issue, changed=False, without=ONE), self.frame, answers, 4, "frozen")
        self.assertEqual(repeated["mode"], "replicated")
        self.assertEqual(repeated["goals"], [[0, 0, 1, 2, 2], [1, 0, 1, 2, 2]])
        self.assertFalse(repeated["separates"])


class GeneratedPairs(unittest.TestCase):
    def setUp(self):
        self.initial = dict(frame=[screen(1).tolist()], levels_completed=0, available_actions=[1, 2],
                            state="NOT_FINISHED", full_reset=False)
        self.replies = dict(selected=dict(self.initial, frame=[screen(2).tolist()]), alternative=self.initial)
        self.history = [dict(command="reset", event="e0", response=self.initial),
                        dict(command="c1", prefix="p", event="e1", response=self.replies["selected"],
                             decision="d", action=ONE, step=1)]
        offer = dict(kind="prepare", command=ONE, plan=dict(wanted=[[0, 0, 2], [1, 0, 2]], holds=[[2, 0, 3]]),
                     scope="s", proof="v", effect=dict(phase=0))
        issue = dict(served=True, changed=True, selected=ONE, without=TWO, before="e0", offer=offer)
        event = dict(command_ref="c1", dispatch=dict(decision_sha256="d"))
        forecasts = {tuple(ONE): {"a": dict(members=[[0, 0], [1, 0]], value=2, phase=0)}, tuple(TWO): {}}
        self.plan = paired_request(event, issue, screen(1), forecasts, 1, "p")
        self.arms = {k: dict(guid=k, card=k+"-card", status="aligned") for k in self.replies}

    def test_an_unchanged_offered_action_is_still_counted_in_its_own_menu(self):
        from scripts.v22_generated_routes import by_action
        active = dict(selected=ONE, without=ONE, changed=False, served=False, kind="experiment", handoff=None,
                      checks=0, matched=0, unread=0, damage=0, closed=0, reused=0, avoided=0, progress=0,
                      pair="precommitted", mode="retained", withdrawn=None, error=2, outside=None,
                      pending=0, offered=TWO, boundary="continuous", menu=[1, 2, 7], pending_by_action={})
        scores = by_action([dict(generated_route=active)])
        self.assertEqual((scores[1]["menus"], scores[1]["attempts"], scores[1]["no_answer"]), (1, 1, 1))
        self.assertEqual((scores[2]["menus"], scores[2]["attempts"], scores[2]["declined"]), (1, 0, 1))
        self.assertEqual((scores[2]["offers"], scores[2]["issued"]), (1, 0))
        self.assertEqual((scores[7]["menus"], scores[7]["excluded"]), (1, 1))
        self.assertEqual(scores[5]["menus"], 0)
        held = dict(active, answered=3, answered_by_action={2: 3}, closed=2, closed_by_action={2: 2})
        by_owner = by_action([dict(generated_route=held)])
        self.assertEqual((by_owner[1]["answered"], by_owner[2]["answered"]), (0, 3))
        self.assertEqual((by_owner[1]["closed"], by_owner[2]["closed"]), (0, 2))
        self.assertEqual(summary([dict(generated_route=held)])["closed"], 2)
        redirected = dict(active, reconsidered=1, transferred=1, handoff_net=None,
                          reconsidered_by_action={5: 1}, transferred_by_action={2: 1},
                          menu=[1, 2, 5, 7], kind="prepare")
        tracked = by_action([dict(generated_route=redirected)])
        self.assertEqual((tracked[5]["reconsidered"], tracked[2]["transferred"]), (1, 1))
        self.assertEqual((tracked[1]["reconsidered"], tracked[1]["transferred"]), (0, 0))
        with self.assertRaises(ValueError):
            by_action([dict(generated_route=dict(redirected, transferred_by_action={}))])
        awaiting = dict(active, pending=2)
        self.assertEqual(summary([dict(generated_route=awaiting), dict(action=[7, -1, -1])])["pending_at_end"], 0)

    def test_reuse_only_complete_pair(self):
        from scripts.v22_generated_forks import requests
        older = [dict(prefix="p", index=1, selected=ONE, alternative=TWO)]
        row, = requests(self.history, [self.plan], older)
        self.assertEqual(row["reuse"], 0)
        bad = dict(self.plan, predicted={"selected": [[-1, 0, 2]], "alternative": []})
        bad["id"] = digest({k: v for k, v in bad.items() if k != "id"})
        with self.assertRaises(ValueError):
            requests(self.history, [bad], older)
        row, = requests(self.history, [self.plan], [])
        self.assertIsNone(row["reuse"])
        for x in (dict(self.plan, before="late"), dict(self.plan, prefix="other"),
                  dict(self.plan, alternative=[6, 0, 6]), dict(self.plan, goals=self.plan["goals"][:1])):
            with self.assertRaises(ValueError):
                requests(self.history, [x], older)

    def test_no_directional_credit_for_replicating_the_original_command(self):
        from scripts.v22_generated_forks import compare_case, requests, statistics
        task = dict(self.plan, alternative=ONE, mode="replicated", without=ONE, separates=False,
                    goals=[[x, y, old, value, value] for x, y, old, value, alt in self.plan["goals"]],
                    predicted={k: self.plan["predicted"]["selected"] for k in self.replies})
        task["id"] = digest({k: v for k, v in task.items() if k != "id"})
        approved, = requests(self.history, [task], [])
        self.assertIsNone(approved["reuse"])
        copies = dict.fromkeys(self.replies, self.replies["selected"])
        result = compare_case("g", task, self.initial, self.arms, copies, True)
        self.assertTrue(result["replicated"])
        partial = compare_case("g", task, self.initial, self.arms, self.replies, True)
        self.assertFalse(partial["replicated"])
        summary = statistics([dict(game="g", receipts=[dict(reuse=None)], cases=[result])],
                             dict(bootstrap_seed=3, bootstrap_replicates=10))
        self.assertEqual(summary["by_mode"]["replicated"]["replicated"], 1)
        self.assertEqual(summary["counts"]["directional"], 0)
        self.assertEqual(summary["paired_games"], 0)
        task["mode"] = "changed"
        task["id"] = digest({k: v for k, v in task.items() if k != "id"})
        with self.assertRaises(ValueError):
            requests(self.history, [task], [])

    def test_unserved_proposal_does_not_claim_the_real_observation(self):
        from scripts.v22_generated_forks import compare_case, requests, statistics
        task = dict(self.plan, mode="retained", served=False, generated_arm="alternative", without=ONE)
        task["id"] = digest({k: v for k, v in task.items() if k != "id"})
        requests(self.history, [task], [])
        result = compare_case("g", task, self.initial, self.arms, self.replies, True)
        self.assertEqual(result["own_goal"], [False, True])
        summary = statistics([dict(game="g", receipts=[dict(reuse=None)], cases=[result])],
                             dict(bootstrap_seed=3, bootstrap_replicates=10))
        self.assertEqual(summary["by_mode"]["retained"]["alternative_only"], 1)
        self.assertEqual(summary["by_mode"]["retained"]["served"], 0)
        self.assertEqual(summary["by_mode"]["changed"]["planned"], 0)

    def test_partial_goals_cannot_be_spliced_into_a_shared_command(self):
        from scripts.v22_generated_forks import compare_case
        left, right = screen(1), screen(1)
        left[0, 0] = right[0, 1] = 2
        replies = dict(selected=dict(self.initial, frame=[left.tolist()]),
                       alternative=dict(self.initial, frame=[right.tolist()]))
        result = compare_case("g", self.plan, self.initial, self.arms, replies, True)
        goal = result["inverse"]["selected"]["target"]
        self.assertFalse(goal["preimage"])
        self.assertEqual(goal["unreachable"], 0)
        self.assertEqual([x["via"] for x in goal["conflict"]], ["selected", "alternative"])
        self.assertEqual([x["point"] for x in goal["conflict"]], [[0, 0], [1, 0]])
        replies["alternative"] = self.initial
        result = compare_case("g", self.plan, self.initial, self.arms, replies, True)
        gap = result["inverse"]["selected"]["target"]
        self.assertFalse(gap["conflict"])
        self.assertEqual(gap["unreachable"], 1)
        self.assertEqual(gap["first_missing"]["point"], [1, 0])

    def test_conditional_estimates_resample_whole_games_only(self):
        from scripts.v22_generated_forks import compare_case, statistics
        first = compare_case("g", self.plan, self.initial, self.arms, self.replies, True)
        reverse = dict(selected=self.initial, alternative=self.replies["selected"])
        other = compare_case("h", self.plan, self.initial, self.arms, reverse, True)
        def report(game, cases):
            return dict(game=game, cases=cases, receipts=[dict(reuse=None) for _ in cases])
        opts = dict(bootstrap_seed=41, bootstrap_replicates=200)
        twice = report("g", [first, dict(first, prefix="q")])
        single = statistics([twice], opts)["control"]["changed"]["target"]
        self.assertEqual((single["games"], single["prefixes"], single["estimate"]), (1, 2, 1.0))
        self.assertIsNone(single["interval95"])
        both = statistics([report("g", [first]), report("h", [other])], opts)["control"]
        self.assertEqual(both["changed"]["target"]["interval95"], [-1.0, 1.0])
        self.assertEqual(both["changed"]["protected"]["estimate"], 0)
        self.assertIsNone(both["retained"]["target"]["estimate"])
        self.assertEqual(both["changed"]["progress"]["prefixes"], 2)
        self.assertEqual(both["changed"]["direction"]["losses"], 1)

    def test_two_arms_external_progress_and_reversal(self):
        from scripts.v22_generated_forks import compare_case
        def verdict():
            return compare_case("anonymous", self.plan, self.initial, self.arms, self.replies, True)
        yes = verdict()
        self.assertTrue(yes["joint"] and yes["exact"] and yes["pure"])
        self.assertEqual((yes["members"], yes["protected"], yes["guard_visits"]), (2, 1, [1, 1]))
        self.assertEqual(yes["outside"], [0, 0])
        self.replies["selected"]["frame"].insert(0, screen(2, 5).tolist())
        lost = verdict()
        self.assertTrue(lost["joint"] and not lost["safe"] and lost["exact"])
        self.assertEqual(lost["damage"], [[[1, 2, 0, 3, 5]], []])
        self.assertEqual(lost["guard_visits"], [2, 1])
        result = lost["inverse"]["selected"]
        self.assertEqual(result["target"]["preimage"], ["selected"])
        self.assertEqual(result["protected"]["preimage"], [])
        self.assertEqual([item["role"] for item in result["protected"]["conflict"]], ["target", "guard"])
        self.replies["selected"]["frame"] = [screen(2, 4).tolist()]
        beyond = verdict()
        self.assertTrue(beyond["joint"] and not beyond["exact"] and not beyond["pure"])
        self.assertEqual(beyond["outside"], [1, 0])
        self.replies["alternative"] = dict(self.initial, frame=[screen(2).tolist()])
        self.replies["selected"] = dict(self.initial)
        self.assertTrue(verdict()["reversed"])
        self.replies["selected"] = dict(self.initial, levels_completed=1)
        self.arms["selected"]["status"] = "boundary"
        edge = verdict()
        self.assertFalse(edge["comparable"])
        self.assertEqual(edge["progress"], [1, 0])
        self.assertIsNone(edge["joint"])
        self.arms["selected"]["guid"] = self.arms["alternative"]["guid"]
        with self.assertRaises(ValueError):
            verdict()

    def test_replay_of_already_bound_wire_reuses_the_whole_pair_once(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from scripts.v21_collect import save
        from scripts.v22_forks import read
        from scripts.v22_generated_forks import review, run, statistics
        legacy = [dict(index=1, prefix="p", selected=ONE, alternative=TWO)]

        def reply(game, prefix, command, wire, seal):
            key = wire.parent.name
            self.assertEqual((game, prefix, command), ("g", self.history[:1], self.plan[key]))
            return self.arms[key], self.replies[key]

        with TemporaryDirectory() as folder, patch("scripts.v22_forks.official") as official, \
                patch("scripts.v22_forks.read_arm", side_effect=reply):
            root = Path(folder)
            save(root/"scheduled.json", legacy)
            for key in self.arms:
                (root/key).mkdir()
                (root/key/"0.jsonl.gz").touch()
            expected = run(None, root, "g", self.history, [self.plan])
            official.assert_not_called()
            ids = {(k, arm[k]) for arm in self.arms.values() for k in ("guid", "card")}
            self.assertEqual(review(root, "g", self.history, [self.plan], legacy, ids), expected)
            with self.assertRaisesRegex(ValueError, "reuse"):
                review(root, "g", self.history, [self.plan], legacy, set())
            stats = statistics([expected], dict(bootstrap_seed=3, bootstrap_replicates=10))
            self.assertEqual((stats["reuse"], stats["extra_arms"], stats["counts"]["directional"]), (1, 0, 1))
            self.assertFalse(stats["causal_credit"])
            self.assertIsNone(stats["direction_interval95"])
            evidence = root/"generated"/"control-evidence.json"
            clean = read(evidence)
            false = deepcopy(clean)
            false["prefixes"]["p"]["inverse"]["selected"]["target"]["preimage"] = ["alternative"]
            save(evidence, false)
            with self.assertRaisesRegex(ValueError, "inverse"):
                review(root, "g", self.history, [self.plan], legacy, ids)
            save(evidence, clean)
            expected["cases"][0]["outside"] = [1, 0]
            save(root/"generated"/"summary.json", expected)
            with self.assertRaisesRegex(ValueError, "claim"):
                review(root, "g", self.history, [self.plan], legacy, ids)


class PrefixBasis(unittest.TestCase):
    def test_partial_archive_checks_the_complete_opening_and_every_echo(self):
        from tests.bench.v22_generated_partial import authenticate
        game, start = "example", [0, -1, -1]
        a = dict(event="first", step=0, prefix=digest([game]), action=start,
                 command="c1", response=dict(action_input=dict(id=0, data={})))
        b = dict(event="second", step=1, prefix=digest([a["prefix"], start, a["response"]]), action=ONE,
                 command="c2", response=dict(action_input=dict(id=1, data={})))
        row = dict(game=game, history=[a, b], prefix=digest([b["prefix"], ONE, b["response"]]),
                   signed={"first": digest(a), "second": digest(b)}, plans=[], issued=[])
        self.assertEqual(authenticate(deepcopy(row), 1)["game"], game)
        for altered in [dict(row, signed={"first": "invalid", "second": "invalid"}),
                        dict(row, history=[a, dict(b, event="first")]), dict(row, history=[a, dict(b, action=TWO)]),
                        dict(row, prefix="different"), dict(row, issued=[dict(pair="missing")])]:
            with self.assertRaises(ValueError):
                authenticate(deepcopy(altered), 1)

    def test_reference_uses_only_available_complete_commands(self):
        from tests.bench.v22_generated_prefix import reference_command
        history = [dict(action=(0, -1, -1)), dict(action=(1, -1, -1)),
                   dict(action=(6, 17, 9), response=dict(available_actions=[1, 2, 6, 7]))]
        self.assertEqual(reference_command(history), TWO)
        history[-1]["response"]["available_actions"] = [6, 7]
        self.assertEqual(reference_command(history), [6, 17, 9])
        history[-1]["response"]["available_actions"] = [7]
        with self.assertRaises(ValueError):
            reference_command(history)

    def test_raw_initial_screen_is_never_replaced_by_unmatched_history(self):
        from contextlib import nullcontext
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from tests.bench import v22_generated_prefix as bench
        source = dict(full_reset=True, frame=[screen(1).tolist()], action_input=dict(id=0, data={}))
        actual = dict(source, full_reset=False)
        with patch.object(bench, "official", return_value=nullcontext("local")), \
                patch.object(bench, "capture_arm"), patch.object(bench, "read_arm", return_value=({}, actual)):
            with TemporaryDirectory() as base:
                folder = Path(base)
                (folder/"start.json").touch()
                self.assertEqual(bench.calibrate(None, folder, "g", source), actual)
                self.assertTrue(source["full_reset"])
            with TemporaryDirectory() as base:
                folder = Path(base)
                (folder/"start.json").touch()
                with self.assertRaises(ValueError):
                    bench.calibrate(None, folder, "g", dict(source, frame=[screen(5).tolist()]))
        clicked = dict(action_input=dict(id=6, data=dict(x=5, y=7)))
        restored = bench.http_binding(clicked, "g")
        self.assertEqual(bench.command(restored), (6, 5, 7))
        self.assertNotIn("game_id", clicked["action_input"]["data"])
        with self.assertRaises(ValueError):
            bench.http_binding(restored, "g")


class RebindingProof(unittest.TestCase):
    def setUp(self):
        self.effect = dict(id="a", prior=1, value=2, phase=0, members=[[0, 0], [1, 0]])
        self.plan = dict(caller=ONE, wanted=[[0, 0, 1], [1, 0, 1]], holds=[[2, 0, 3]])
        self.live = dict(event="before", sources=["first", "before"], plan=self.plan, effect=self.effect)

    def test_recompute_the_whole_witness_even_when_the_caller_is_not_selected(self):
        from scripts.v22_generated_routes import binding_proof
        base = dict(before="before", live=self.live, frame=screen(1), caller_admitted=True,
                    reads={"first", "before"})
        status = binding_proof(**base, forecast=lambda: {"a": self.effect})
        self.assertEqual(status, dict(status="natural", event="before", failures=[], missing=[]))
        wrong = dict(self.effect, id="b", value=4)
        status = binding_proof(**base, forecast=lambda: {"b": wrong})
        self.assertEqual(status, dict(status="rejected", event="before", failures=[[4, 1, 1, 2], [4, 2, 1, 2]],
                                      missing=[]))
        self.assertEqual(binding_proof(**base, forecast=dict), dict(status="missing", event="before"))
        for field, value, reason in (("before", "other", "expired"), ("reads", {"before"}, "withdrawn"),
                                     ("caller_admitted", False, "unavailable"), ("frame", screen(2), "lost")):
            with self.subTest(field=field):
                result = binding_proof(**dict(base, **{field: value}),
                                       forecast=lambda: self.fail("not entitled to request a forecast"))
                self.assertEqual(result, dict(status=reason, event="before"))
        self.assertEqual(binding_proof(**dict(base, live=None), forecast=dict), dict(status="absent"))


class OpportunityStudy(unittest.TestCase):
    def setUp(self):
        self.samples = [change(i, ONE, screen(1, 7 if i == 2 else 3), screen(4 if i == 2 else 2)) for i in range(1, 5)]
        self.history = {s.event: s for s in self.samples}
        self.e = dict(id="test", phase=0, value=2, prior=1, guards=[[2, 0, 3]], members=[[0, 0], [1, 0]],
                      evidence=[dict(value=2, sources=["e1", "e3", "e4"]), dict(value=4, sources=["e2"])],
                      sources=["e1", "e2", "e3", "e4"], rivals=[4])
        self.issue = dict(selected=ONE, predictions=[dict(command=ONE, effects=[self.e])], served=False)
        self.book = RouteReview()

    def test_exact_same_unpaid_observation_can_rotate_a_question_without_receiving_service(self):
        from scripts.v22_generated_routes import opportunity, use_key
        key = use_key(ONE, self.e)
        paid = paid_readings(self.issue, [screen(2)])
        self.book.account(self.issue, paid, "e3")
        self.assertIsNone(opportunity(ONE, self.e, self.book.opportunities[key], self.history, 3))
        self.book.account(self.issue, paid, "e4")
        recorded = self.book.opportunities[key]
        self.assertFalse(self.book.paid or self.book.stats or self.book.pending)
        check = opportunity(ONE, self.e, recorded, self.history, 3)
        self.assertEqual((check["opened"], check["event"], check["avoided"]), ("e3", "e4", 0))
        self.assertEqual((check["post"], check["misses"]), ([2, 2], [["e2", 2, 0, 3, 7]]))
        for samples in [dict(self.history, e2=change(2, ONE, screen(1), screen(4))),
                        dict(self.history, e5=change(5, ONE, screen(1), screen(4))),
                        {k: v for k, v in self.history.items() if k != "e3"}]:
            self.assertIsNone(opportunity(ONE, self.e, recorded, samples, 3))
        shorter = deepcopy(self.e)
        shorter["sources"].remove("e1")
        shorter["evidence"][0]["sources"].remove("e1")
        self.assertIsNone(opportunity(ONE, shorter, recorded, self.history, 3))
        changed = paid_readings(self.issue, [screen(4)])
        self.book.account(self.issue, changed, "e5")
        self.assertIsNone(opportunity(ONE, self.e, self.book.opportunities[key], self.history, 3))
        self.book.reset()
        self.assertFalse(self.book.opportunities)

    def test_same_loss_and_service_domain_only(self):
        from scripts.v22_generated_routes import opportunity, use_key
        key = use_key(ONE, self.e)
        for event in ("e3", "e4"):
            self.book.account(self.issue, paid_readings(self.issue, [screen(2)]), event)
        proof = opportunity(ONE, self.e, self.book.opportunities[key], self.history, 3)
        offer = dict(kind="experiment", scope="new", effect=dict(self.e, id="new"), trial=dict(key="other"))
        issue = dict(rested=[dict(proof, redirect="new", attempts=0)], offer=offer, experiments=2)
        decision = dict(candidates=[dict(action=dict(id=1))], task_arbitration=dict(remaining_actions=5))

        def verify(item):
            self.book.rested(dict(decision, generated_route=item), screen(1),
                             self.samples, {tuple(ONE): {"test": self.e}}, None, set(self.history))

        verify(issue)
        for change in (dict(kind="prepare"), dict(effect=dict(self.e, members=[[1, 0]])),
                       dict(scope="other"), dict(effect=dict(self.e, phase=1))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(dict(issue, offer=dict(offer, **change)))
        self.book.attempts["new"] = 1
        with self.assertRaises(ValueError):
            verify(issue)
        self.book.attempts.clear()
        self.book.stats["other"]["avoided"] = -1
        with self.assertRaises(ValueError):
            verify(issue)
        verify(dict(offer=dict(offer, kind="prepare"), experiments=1, rested=[proof]))
