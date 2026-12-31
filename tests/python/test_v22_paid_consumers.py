from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v22_operational import digest
from scripts.v22_placement_evidence import grid
from tests.bench import v22_paid_consumers as c
from tests.python import test_v22_revision_trials as motion
from tests.python import test_v22_whole_trials as masks


def pack(rows):
    return dict(game="case", rows=rows, evidence=digest(rows))


def base(k=1):
    return dict(step=k, action=[k, -1, -1], available=[1, 2, 6, 7], group=f"g{k}", event=f"e{k}",
                boundary="continuous", arbitration=dict(sources={}))


class Consumers(unittest.TestCase):
    def test_strict_differences_precede_outcomes(self):
        source = [[1, 1, 1], [2, 2, 2]]
        claim = dict(targets=[1, 2], protected=[1], omitted=[2], contested=[], foreign=[])
        obs = dict(prior=1, value=3, obligation=claim)
        order = dict(placements=dict(state="checked", obstacles=[obs]))
        forecast = dict(command=[1, -1, -1], edits=[[0, 0, 0, 1, 3]], expects_empty=False)
        row, = c.original_targets(order, forecast, source)
        self.assertEqual((row["strict"], row["added"], row["omitted"], row["slot"]), (True, [2], [2], None))
        forecast["edits"].append([0, 2, 0, 1, 3])
        self.assertFalse(c.original_targets(order, forecast, source)[0]["strict"])
        claim["protected"] = [1, 2]
        with self.assertRaises(ValueError):
            c.original_targets(order, forecast, source)

    def test_whole_service_is_not_a_primary_vote(self):
        offer = dict(whole_probe={}, source="effect_discrimination", reason="test_whole_projection",
                     control=False, question="whole", action=dict(id=2), ready=True)
        other = dict(source="base", question="base", action=dict(id=1), ready=True)
        cut = dict(source="whole_experiment", replay=dict(choice=other), changed_command=False, changed_question=False)
        arb = dict(choice=other, candidates=[other, offer], served=["base"], ranking_ready=["whole", "base"],
                   source_replay=dict(contrasts=[cut]))
        result = c.ballots(dict(task_arbitration=arb), {}, dict(action=other["action"]))
        vote = result["sources"]["whole_experiment"]
        self.assertEqual((vote["ranked"], vote["primary"], vote["served"], vote["removals"]), (1, 0, 0, 1))
        arb["served"].append("whole")
        with self.assertRaises(ValueError):
            c.ballots(dict(task_arbitration=arb, question_contracts=[]),
                      dict(question_settlement=dict(questions=[])), dict(action=other["action"]))
        arb["served"].pop()
        cut["changed_command"] = True
        with self.assertRaises(ValueError):
            c.ballots(dict(task_arbitration=arb), {}, dict(action=other["action"]))

    def test_ancestry_separation_and_motion_reuse_are_recomputed(self):
        groups = ConfirmationGroups(e1="g1", e2="g2")
        plan = masks.plan()
        q = c.whole.propose({}, plan, [masks.sample(1, masks.SOURCE)], masks.PRIOR, [masks.COMMAND], None, groups)
        issued = dict(question=c.whole.probe_for("e1", q)["question"], ranked=True, served=True)
        order = dict(plan, whole_trial=q, whole_admission=issued, selected=masks.COMMAND)
        data = dict(frame=masks.sample(2, masks.CHANGED).windows)
        result = c.whole.measure(order, "e2", "continuous", data, groups, masks.PRIOR)
        row = c.result_sources(order, dict(whole_trial=result, event="e2"), groups)["whole"]
        self.assertEqual((row["status"], row["failure"], row["gain"]), ("refuted", "membership", 0))
        with self.assertRaises(ValueError):
            c.result_sources(order, dict(whole_trial=result, event="e2"), dict(groups, e2="g1"))
        order, groups, _ = motion.composition()
        update = c.revision.measure(order, "e5", "continuous", dict(frame=[motion.image_at(5)]),
                                    groups, motion.image_at(4))
        paid = dict(event="e5", revision=update)
        image = c.result_sources(order, paid, ConfirmationGroups(groups))["prediction"]
        self.assertEqual(image["status"], "supported")
        self.assertEqual(len(image["roots"]["source_groups"]), 3)
        # A historical observation with a missing prefix group cannot count as independent.
        row = base()
        row["sources"] = dict(prediction=image)
        self.assertEqual(c.summarize([pack([row])])["totals"]["service_prediction_verified_supported"], 1)
        image["roots"].update(source_status="unknown", source_outside=False)
        current = c.summarize([pack([row])])["totals"]
        self.assertEqual(current["service_prediction_verified_supported"], 0)
        self.assertEqual(current["service_prediction_unresolved_ancestry"], 1)

    def test_distinct_actions_and_roots(self):
        rows = [base(1), base(2)]
        rows[0]["group"] = rows[0]["event"]
        rows[1]["group"] = rows[0]["event"]
        result = c.summarize([pack(rows)])
        self.assertEqual(set(result["actions"]), {"ACTION"+str(k) for k in range(1, 8)})
        self.assertEqual(result["totals"]["issued"], 2)
        self.assertEqual(result["totals"]["group_repeated"], 1)
        self.assertEqual(result["actions"]["ACTION7"]["counts"], dict(menus=2, issued=0, continuous=0))
        with self.assertRaises(ValueError):
            c.summarize([pack(rows), pack(rows)])
        with self.assertRaises(ValueError):
            c.summarize([dict(pack(rows), rows=rows[:1])])

    def test_closure_requires_both_batch_and_manifest(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def write(name, body):
                path = folder/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(body))
                return sha256(path.read_bytes()).hexdigest()
            games = list(map(str, range(25)))
            launch = dict(commit="sha", launch_build=dict(source_sha256="build"), budget=50, games=games)
            sig = write("manifest.json", dict(launch=launch, stage="public50", source_sha256="build",
                                             games=games, verifier=dict(dirty=False, commit="sha")))
            status = dict(schema=22, stage="public50", started_ns=1)
            write("status.json", status)
            self.assertEqual(c.header(folder, "sha", partial=True)[1], sig)
            with self.assertRaises(ValueError):
                c.header(folder, "sha", partial=False)
            result = dict(games=25, planned_actions=1250, lengths=dict(incomplete=[]))
            for item in ("collection-evidence", "health", "review-latency"):
                key = "step_health" if item == "health" else item.replace("-", "_")
                result[key] = write("checks/"+item+".json", dict(status="verified"))
            write("status.json", dict(status, complete=True, manifest=sig, ended_ns=2, summary=result))
            self.assertEqual(c.header(folder, "sha", partial=False)[1], sig)
            write("checks/health.json", dict(status="changed"))
            with self.assertRaises(ValueError):
                c.header(folder, "sha", partial=False)
            with self.assertRaises(ValueError):
                c.header(folder, "wrong", partial=True)


class NativeConsumers(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TDDE_WHOLE_HISTORY"), "native whole replay")
    def test_history_distinguishes_ranked_and_actually_served(self):
        from tests.bench.v22_whole_prefixes import history, original
        origins, basis = ConfirmationGroups(), None
        events = offered = changed = paid = unserved = 0
        with Path(os.environ["TDDE_WHOLE_HISTORY"]).open("rb") as source:
            for (group, tick, _, command, frames), raw in zip(history(), source, strict=True):
                events += 1
                if group != basis:
                    origins, basis = ConfirmationGroups(), group
                key, before = f"{group[0]}/{tick}", f"{group[0]}/{tick-1}"
                event = dict(event_id=key, before_ref=before)
                record = json.loads(raw)
                self.assertEqual(record["event"], key)
                observed = original(event, list(command), frames[0], frames[1:])
                origins[key] = key if observed.words else None
                if record["trial"] is None:
                    self.assertIsNone(record["paid"])
                    continue
                offered += 1
                if record["result"]["selected"] != list(command):
                    self.assertIsNone(record["paid"])
                    changed += 1
                    continue
                receipt, order = record["paid"]["receipt"], record["paid"]["order"]
                measured = c.whole.measure(order, key, "continuous", {"frame": frames[1:]}, origins, frames[0])
                self.assertEqual(c.digest(measured), c.digest(receipt["whole_trial"]))
                recovered = c.result_sources(order, receipt, origins)["whole"]
                self.assertEqual(recovered["binding"], record["trial"]["binding"])
                paid += int(measured["served"])
                unserved += int(recovered["status"] == "not_issued")
        self.assertEqual((events, offered, paid), (6954, 280, 50))
        self.assertEqual((unserved, changed), (230, 0))

    @unittest.skipUnless(os.environ.get("TDDE_PLACEMENT_CASES"), "native placement receipts")
    def test_native_nine_steps_do_not_pay_for_protected_cells(self):
        groups = ConfirmationGroups()
        rows = []
        positions, applications = c.PlacementHistory(), c.ApplicationHistory()
        for tick, case in enumerate(json.loads(Path(os.environ["TDDE_PLACEMENT_CASES"]).read_bytes()), 1):
            event, order = case["event"], case["order"]
            groups[event["event_id"]] = case["root"]
            if "placements" not in order:
                continue
            result = case["paid"]
            score = grid(order["placements"], case["forecast"], np.asarray(case["before"], dtype=np.uint8),
                         dict(frame=case["frames"]), result["boundary"])
            block = dict(issue=order["placements"], payments=result["placements"], grid=score, reads=order["reads"])
            query = dict(event=result["event"], before=order["before"], status=order["status"], counts=order["counts"],
                         placements=block, boundary=result["boundary"], binding=None, confirmation=case["root"],
                         implementations=0, executed=0, mode=order["mode"], selected=order["selected"], missing=0)
            reviewed = dict(step=tick, event=result["event"], before=order["before"], action=order["selected"],
                            decision=order["seal"], prefix=digest(order["reads"]), search_experiment=query)
            history = c.family_history(reviewed, positions, applications)
            frozen = c.original_targets(order, case["forecast"], case["before"])
            report = c.progress(frozen, dict(search_experiment=order, action_effect_task=case["task"]),
                                dict(search_experiment=case["paid"], action_effect_task=case["report"]),
                                event, groups, case["before"], case["frames"][-1])
            row = dict(base(), step=len(rows)+1, event=event["event_id"], placement=report, **history)
            rows.append(row)
        counts = c.summarize([pack(rows)])["totals"]
        self.assertEqual(counts["placement_rows"], 3)
        self.assertEqual([counts[k] for k in ("strict_domains", "consumed_domains", "consumed_actions",
                                             "consumed_added_sites", "endpoint_protected", "endpoint_whole_net")],
                         [2, 2, 2, 2, 2, 2])
        duplicate = deepcopy(rows[-1]["placement"]["records"][0])
        rows[-1]["placement"]["records"].append(duplicate)
        with self.assertRaises(ValueError):
            c.summarize([pack(rows)])
