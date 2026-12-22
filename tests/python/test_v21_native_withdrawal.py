from copy import deepcopy
import unittest

from tests.bench.v21_native_withdrawal import (
    MASK, ROLES, ballot, invariant, joined, judgment, observed, windows,
)


class NativeWithdrawal(unittest.TestCase):
    def test_single_switch_and_loopback_port_only(self):
        def experiment(role, sequence, **options):
            setting = {} if sequence is None else {MASK: sequence}
            return invariant(dict(case_sha256=role, diagnostic_overrides=setting, sha="build"),
                             dict(frozen=False, response_operator_version=44, **setting),
                             dict(environment=dict(base_url=options.pop("url", "http://127.0.0.1:456")),
                                  execution=dict(setting, **options)), role, 9)

        base = experiment("recorded", None)
        self.assertEqual(base, experiment("masked", 9, url="http://127.0.0.1:543"))
        self.assertNotEqual(base, experiment("masked", 9, other=True))
        for role, seq in [("masked", 8), ("restored", 9), ("masked", None), ("masked", 9.0)]:
            with self.assertRaises(ValueError):
                experiment(role, seq)
        with self.assertRaises(ValueError):
            experiment("masked", 9, url="http://example.org:456")

    def test_diagnostic_without_an_override_table(self):
        def run(role="recorded", **values):
            return invariant(values, dict(frozen=False, response_operator_version=49),
                             dict(environment=dict(base_url="http://127.0.0.1:4689"), execution={}), role, 9)

        self.assertEqual(run(), run("restored", diagnostic_overrides={}))
        with self.assertRaises(ValueError):
            run("masked")
        for invalid in (None, [], {"withdraw_scoped_use": "x"}):
            with self.assertRaises(ValueError):
                run(diagnostic_overrides=invalid)

    def test_frame_attribution_and_vote_membership(self):
        before = dict(frame=[[[1]]])
        after = dict(frame=[[[2]], [[1]], [[0, 1]]], levels_completed=1, state="NOT_FINISHED")
        self.assertEqual(observed(before, after)["phase_edits"], [1, 1, None])
        after["frame"].pop()
        self.assertTrue(observed(before, after)["returned"])
        item = dict(ready=True, question="q", source="intervention", reason="probe", action=dict(id=6, x=0, y=2))
        arb = dict(comparison=dict(scope="a"), choice=item, candidates=[item], service_index=8, ranking_ready=["q"])
        self.assertEqual(ballot(arb, {})["command"], (6, 0, 2))
        with self.assertRaises(ValueError):
            ballot(dict(arb, ranking_ready=["other"]), {})

    def pair(self):
        rows, events = [], []
        keys = {"a": 4, "b": 5, "c": 6}
        for i, ref in enumerate(keys, 1):
            action = (6, i, 1)
            active = dict(vote_domain="v", scope="s", question="q", command=action, reopened=[], probes=[])
            items = dict(event=ref, status="abstained", projection=dict(epoch="checked", events=[ref]))
            rows.append(dict(step=i, event=ref, seq=keys[ref], segment=1, visible_prefix="p", visible="obs",
                             available=[6], response=ref, dispatch=i, cost=dict(round_trip_seconds=i),
                             ballot=dict(active, service=i, candidates=4),
                             evidence=dict(prediction="pred", judgment=judgment(items, keys), status="abstained")))
            events.append(dict(event=ref, step=i, response=ref, dispatch=i, comparison=dict(masked=active, service=i),
                               masked=items, without="abstained", excluded=["a"] if i > 1 else [],
                               command=action, fixed_command_only=False))
        runs = {k: dict(identity=dict(chain=k, target="a"), events=deepcopy(rows), keys=keys, contract=1)
                for k in ROLES}
        return runs, dict(events=events, targets=["a"], replay_version=45, stopped_at=None)

    def test_stop_at_service_difference_on_same_command(self):
        runs, replay = self.pair()
        runs["masked"]["events"][1]["ballot"]["scope"] = "new"
        replay["events"][1]["comparison"]["masked"]["scope"] = "new"
        runs["masked"]["events"][2]["ballot"]["command"] = (5, -1, -1)
        report = joined(runs, replay)
        self.assertEqual(report["first"], dict(stop=2, scope=2))
        self.assertEqual(len(report["prefix"]), 2)
        self.assertEqual(report["runs"]["masked"]["events"][2]["ballot"]["command"], (5, -1, -1))
        self.assertIsNone(report["unissued_outcome"])

    def test_native_branch_has_no_counterfactual_and_restore_checked_beyond_branch(self):
        runs, replay = self.pair()
        other = runs["masked"]["events"][1]
        other["ballot"]["command"] = (6, 2, 3)
        replay["events"][1]["comparison"]["masked"]["command"] = (6, 2, 3)
        other["evidence"]["judgment"] = "independent"
        other["visible"] = "another frame"
        runs["restored"]["events"][2]["evidence"]["prediction"] = "other"
        result = joined(runs, replay)
        self.assertEqual(result["first"], dict(command=2, judgment=2, response=2, stop=2, restoration=3))
        self.assertIsNone(result["unissued_outcome"])
        self.assertFalse(result["prefix"][-1]["replay_errors"])
        self.assertEqual(result["restoration"][-1], dict(step=3, differences=["prediction"]))
        self.assertEqual(result["restoration"][1], dict(step=2, differences=[]))
        runs["restored"]["events"].pop()
        self.assertEqual(joined(runs, replay)["restoration"][-1], dict(step=3, differences=["missing"]))

    def test_detached_inputs_missing_probe_and_extra_native_history(self):
        runs, replay = self.pair()
        row = runs["masked"]["events"][1]
        row["ballot"]["probes"] = ["unexpected"]
        self.assertEqual(joined(runs, replay)["first"], dict(probes=2, replay_mismatch=2, stop=2))
        row["ballot"]["probes"] = []
        runs["masked"]["events"].pop()
        self.assertEqual(joined(runs, replay)["first"], dict(no_successor=3, stop=3))
        for field, value in (("contract", 2), ("identity", dict(chain="masked", target="a"))):
            with self.assertRaises(ValueError):
                joined(dict(runs, restored=dict(runs["restored"], **{field: value})), replay)
        runs["masked"]["events"][0]["visible_prefix"] = "inconsistent"
        with self.assertRaises(ValueError):
            joined(runs, replay)

    def test_tail_window_includes_unpredicted(self):
        runs, _ = self.pair()
        report = list(windows(runs["recorded"]["events"] * 2))
        self.assertEqual([w["tail"] for w in report], [False, True])
        self.assertEqual(report[1]["status"], dict(abstained=1))
