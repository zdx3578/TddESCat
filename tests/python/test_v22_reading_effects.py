"""Independent reading populations, adverse witnesses and paid re-use."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from scripts.v21_spatial_crossing import side_targets
from scripts.v21_timing_effects import windows
from scripts.v21_unclaimed import ObservationAudit
from scripts.v22_health import identity
from scripts.v22_reading_effects import MEASURES, ReadingEffects, first_difference, iter_readings, reading_batch
from scripts.v22_reading_roles import read_query, review_roles
from scripts.v22_reading_windows import numeric_readings, phase_signature


def fixture(name="reader_runtime"):
    data = json.loads((Path(__file__).parents[1]/"fixtures"/("v22_"+name+".json")).read_text())
    history = {r["event"]: r for r in data["history"]}
    return data["report"], history, data["frame"], data["report"]["stamp"]["menu"]


def observation(*frames):
    return dict(game_id="game", guid="session", state="NOT_FINISHED", levels_completed=0,
                frame=list(frames), available_actions=[1, 2], full_reset=False)


def event(step, cmd=1):
    return dict(event_id=f"e{step}", before_ref=f"e{step-1}", command_ref=f"c{step}",
                response_blob=f"b{step}", completion="confirmed", action={"id": cmd}, sequence=step,
                dispatch=dict(decision_sha256=f"d{step}"))


class Readers(unittest.TestCase):
    def setup_audit(self, **session):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root/"learning").mkdir()
        (root/"learning/session.json").write_text(json.dumps(session))
        return ReadingEffects(root, 5)

    def test_direction_reverses_without_ordinal_authority(self):
        work, = list(review_roles(*fixture()))
        pattern, table = work["job"]["pattern"], work["table"]
        def read(point):
            return read_query(pattern, table, (3, 2), (6, *point), 0)
        left, right = read((2, 2)), read((4, 2))
        self.assertNotEqual(left["answer"], right["answer"])
        table["reader"]["policies"].reverse()
        self.assertEqual(read((4, 2))["answer"], right["answer"])
        unknown = read((2, -1))
        self.assertIsNone(unknown["answer"])
        self.assertTrue(unknown["missing_policy"])

    def test_all_competing_deletions_and_off_support_disagreement(self):
        report, history, frame, menu = fixture()
        work, = list(review_roles(report, history, frame, menu))
        self.assertEqual(work["table"]["cuts"], [[[1, 2]], [[1, 2]]])
        for value in ([], [[2, 1]], [[1, 1]], [[1, 2], [1, 2]]):
            bad = deepcopy(report)
            bad["reading_review"]["rows"][0]["extra"] = value
            with self.assertRaisesRegex(ValueError, "competition"):
                list(review_roles(bad, history, frame, menu))
        # Equivalent during training, but the next point combines the two values differently.
        table = dict(reader=None, family=[("preceding",), ("command",)],
                     indices=[{(1,): (5,), (2,): (3,)}, {(1,): (5,), (2,): (3,)}])
        for _ in range(2):
            query = read_query([(0, 0, 3)], table, (0, 0), (1, -1, -1), 2)
            self.assertIsNone(query["answer"])
            self.assertEqual(query["disputed"], [1, 2])
            table["family"].reverse()
            table["indices"].reverse()

    def test_missing_fit_consumer_wrong_source_and_version(self):
        for change in ("version", "origin", "consumer", "producer", "family"):
            report, history, frame, menu = fixture()
            p, = report["programs"]
            if change == "version":
                p["version"] = "other"
            elif change == "origin":
                p["atoms"][0][1][0] += 1
            elif change == "consumer":
                report["offers"].clear()
            elif change == "producer":
                report["reading_review"]["rows"].clear()
            else:
                p["alternatives"].pop()
            with self.subTest(change=change), self.assertRaises(ValueError):
                list(review_roles(report, history, frame, menu))

    def test_paid_translation_checks_all_members_and_actual_command(self):
        report, history, frame, menu = fixture()
        offered, = report["offers"]
        ledger = SimpleNamespace(history=history)
        before = dict(frame=[frame], available_actions=menu)
        revised = deepcopy(frame)
        revised[2][3] = revised[3][3] = 0
        claim = dict(kind="operational", slot=1, supplier=offered["supplier"],
                     targets=[[3, 2, 1, 0], [3, 3, 1, 0]])

        def read(after, claims):
            r = self.setup_audit()
            r.groups.update(e1="g1", e2="g2", e3="g3")
            r.row = dict(event="e3", step=1, segment=1, group="g3", action=offered["command"],
                         readings={t: [] for t in MEASURES})
            decision = dict(adjacent_effect=dict(operational=dict(claims=claims)))
            r._roles(report, ledger, decision, before, dict(frame=[after]), True)
            return {q["metric"]: q for rows in r.row["readings"].values() for q in rows}

        self.assertNotIn("direction_members", read(revised, []))
        hit = read(revised, [claim])
        self.assertTrue(hit["direction_members"]["result"])
        self.assertTrue(hit["dimension_separates"]["result"])
        self.assertTrue(hit["families_effect"]["result"])
        self.assertFalse(hit["dimension_stale"]["result"])
        revised[3][3] = 1
        miss = read(revised, [claim])
        self.assertFalse(miss["direction_members"]["result"])
        self.assertEqual(miss["families_effect"]["evidence"]["first_wrong"], [3, 3, 0, 1])
        with self.assertRaisesRegex(ValueError, "changed role member"):
            read(revised, [dict(claim, slot=2)])

    def test_blocked_classes_keep_both_witnesses_but_no_offer(self):
        frame = [[4, 2, 0]]
        history = {str(i): dict(event=str(i), before="root", prior=frame, command=[(i+1)//2, -1, -1],
                                after=[[7, 8, 0]] if i % 2 else frame) for i in range(1, 5)}
        report = dict(stamp=dict(locked=False, before="root", settled=4), programs=[], offers=[],
                      events=list(history), counts=dict(no_action_read=1),
                      reading_review=dict(version=1, rows=[dict(slot=1, status="blocked", pairs=[[1, 2], [3, 4]])]))
        work, = list(review_roles(report, history, frame, [1, 2]))
        self.assertEqual(len(work["table"]["initial"]), 2)
        self.assertEqual(work["queries"], [])
        report["reading_review"]["rows"][0]["pairs"].pop()
        with self.assertRaisesRegex(ValueError, "blocked role"):
            list(review_roles(report, history, frame, [1, 2]))
        report.pop("reading_review")
        self.assertFalse(next(review_roles(report, history, frame, [1, 2]))["declared"])

    def test_phase_restore_and_clock_command_credit(self):
        original = [[1, 1]]
        ticket = dict(pool=["00000102", "00000201"], lag=dict(kind="exact", phases=[1, 2]))
        observed = windows(original, [[[2, 1]], original])
        self.assertTrue(phase_signature(ticket, "lag", observed)[0])
        self.assertFalse(phase_signature(ticket, "lag", observed[:1])[0])
        self.assertEqual(phase_signature(ticket, "lag", observed[::-1])[1]["phase"], 0)
        ticket["lag"]["phases"] = None
        self.assertIsNone(phase_signature(ticket, "lag", observed)[0])

    def test_delay_once_late_unissued_reset_and_repeated_source(self):
        review = self.setup_audit()
        t = dict(model_ref="m", column=1, start="e0", steps=[["a", "1"], ["b", "2"]],
                 scopes={}, events=[])
        first = dict(events=["e1"], status="continuation")
        second = dict(events=["e1", "e2"], status="matched")
        for label in ("done", "reset", "unissued"):
            review.row = dict(step=1, segment=1, event="e1", readings={"08": []}, boundary="continuous")
            review.windows.observe_delay(review, label, t, first, event(1), True)
            self.assertFalse(review.row["readings"]["08"])
            if label == "reset":
                review.windows.boundary()
                self.assertEqual(review.windows.pending("08")[-1]["status"], "truncated")
                with self.assertRaisesRegex(ValueError, "delay source"):
                    review.windows.observe_delay(review, label, dict(t, events=["e1"]), second, event(2), True)
                continue
            review.row.update(event="e2", step=2)
            review.windows.observe_delay(review, label, dict(t, events=["e1"]), second, event(2), label == "done")
            if label == "done":
                result, = review.row["readings"]["08"]
                self.assertTrue(result["result"])
                self.assertEqual(result["evidence"]["owner"], "e1")
                with self.assertRaises(ValueError):
                    review.windows.observe_delay(review, label, t, second, event(2), True)
            else:
                self.assertFalse(review.row["readings"]["08"])

    def test_clearance_uses_occupied_members_not_equal_boxes(self):
        def frame(x, full=False, shift=0):
            image = [[0]*16 for _ in range(10)]
            for y in range(2, 7):
                image[y][7+shift] = 3
            for u in range(7, 10):
                image[6][u+shift] = 3
                if full:
                    image[5][u+shift] = 3
            image[3][x+shift:x+shift+2] = [2, 2]
            return image

        def query(before, shift):
            q = dict(role=[[0, 0, 2], [1, 0, 2]], orientations=[], before_ref="e0", scope="s", action={"id": 1},
                     binding=dict(point=[5+shift, 3], orientation=1), occupation_version=2,
                     forecast=dict(destination=[10+shift, 3], orientation=1))
            q["side_forecast"] = dict(version=1, references=side_targets(q, before)[0])
            return q

        answers = []
        for dense, shift in ((False, 0), (True, 0), (False, 1)):
            before = frame(5, dense, shift)
            q = query(before, shift)
            _, values, targets, samples = numeric_readings(q, event(1), observation(before),
                                                          observation(frame(8, dense, shift), frame(10, dense, shift)))
            self.assertLess(values["references"][0]["clearance"][0], 0)
            answers.append((targets[0], samples[0]["samples"][0]["gap"]))
        self.assertEqual([k[1] for k in answers], [2, 1, 2])
        self.assertEqual(answers[0][0]["box"], answers[1][0]["box"])
        self.assertNotEqual(answers[0][0]["reference"], answers[1][0]["reference"])
        with self.assertRaisesRegex(ValueError, "crossing"):
            numeric_readings(query(frame(5), 0), event(1), observation(frame(5, True)), observation(frame(10, True)))

    def test_same_gap_three_times_first_legal_but_unselected(self):
        audit = self.setup_audit(unclaimed_version=1)
        raw = ObservationAudit()
        prior, data = observation([[0, 0]]), observation([[2, 0]])
        for step in (1, 2, 3):
            e = event(step)
            check = dict(coverage=dict(confirmation_group="g"), evidence=dict(residual=[[0, 0]], alternatives=[]))
            candidates = [dict(question=p["scope"], observation_probe=p)
                          for p in raw.pending(prior, e["before_ref"]) if p["mode"] == "repeat"]
            decision = dict(unclaimed_version=1, task_arbitration=dict(candidates=candidates))
            check["unclaimed"] = raw.settle(prior, data, e, decision, check, [])
            audit.row = dict(event=e["event_id"], step=step, segment=1, readings={"16": []})
            audit.windows.omissions(audit, e, decision, check, prior, data)
            if step == 1:
                self.assertTrue(audit.row["readings"]["16"][0]["result"])
            if step == 2:
                self.assertFalse(audit.row["readings"]["16"][0]["result"])
        self.assertEqual(len(audit.seen_gaps), 1)
        self.assertEqual(len(audit.first_reads), 1)
        self.assertFalse(audit.row["readings"]["16"])

    def test_equal_colours_do_not_hide_unpublished_position(self):
        audit = self.setup_audit(unclaimed_version=1)
        prior, data = observation([[0, 0]]), observation([[2, 2]])
        e = event(1)
        check = dict(coverage=dict(confirmation_group="g"),
                     evidence=dict(residual=[[0, 0], [1, 0]], alternatives=[]))
        decision = dict(unclaimed_version=1, task_arbitration=dict(candidates=[]))
        check["unclaimed"] = ObservationAudit().settle(prior, data, e, decision, check, [])
        self.assertEqual(len(check["unclaimed"]["missed"]["rows"]), 1)
        audit.row = dict(event=e["event_id"], step=1, segment=1, readings={"16": []})
        audit.windows.omissions(audit, e, decision, check, prior, data)
        readings = audit.row["readings"]["16"]
        self.assertEqual({tuple(r["evidence"]["spec"]["point"]): r["result"] for r in readings},
                         {(0, 0): True, (1, 0): False})

    def test_public_first_difference_survives_registration(self):
        ticket = dict(forecast=dict(edits=[[0, 0, 0, 1, 2], [0, 1, 0, 1, 2], [0, 2, 0, 1, 3]]), transport=None,
                      generation=dict(proposed=[], removed=[]), registration=dict(changes=[[2, 0, 1, 3]]))
        d = first_difference(ticket, np.asarray([[1, 1, 1]]), np.asarray([[2, 2, 1]]))
        self.assertEqual(d["first"]["registered"]["site"], [2, 0])
        self.assertFalse(d["causal_authority"])

    def test_provenance_approval_and_reuse_must_be_separate(self):
        audit = self.setup_audit()
        audit.groups.update(e1="g1", e2="g2", e3="g2", e4="g4")
        for n in range(1, 5):
            audit.row = dict(step=n, event=f"e{n}", segment=1, readings={"16": []})
            audit.sample("omission_answer", "u", n != 1, "result", consumed=True, training=["e1"],
                         version="a" if n == 1 else "b", changed=True)
            self.assertEqual(len(audit.revisions), int(n == 4))
        self.assertEqual(audit.revisions[0]["admission"]["event"], "e2")
        self.assertEqual(audit.revisions[0]["event"], "e4")

    def test_shared_sources_restore_every_read_and_reject_rehashed_drift(self):
        r = self.setup_audit()
        r.row = dict(event="e1", step=1, segment=1, group="g1", readings={t: [] for t in MEASURES})
        r.steps.append(r.row)
        for i, supplier in enumerate(({}, {"supplier": None}, {"supplier": "s"})):
            evidence = dict(job=1, definition="d", origin=[3, 2], command=[6, 4, 2], **supplier)
            r.sample("direction_agree", i, True, "issued", consumed=True, version="v", evidence=evidence)
            r.sample("families_agree", i, True, "issued", consumed=True, version="v", evidence=evidence)
        report = r.finish(dict(game="g", last_prefix="p", actions=1))
        self.assertEqual(len(report["sources"]["evidence"]), 1)
        self.assertIn("s", report["sources"]["hashes"])
        for task in ("12", "17"):
            one, = report["tasks"][task]["events"]
            self.assertEqual(list(iter_readings(report, one)), r.row["readings"][task])

        def replay(edited):
            edited["digest"] = identity({k: v for k, v in edited.items() if k != "digest"})
            return reading_batch([dict(game="g", receipts=dict(last_prefix="p"),
                                       health=dict(actions=1, reading_effects=edited))])
        self.assertEqual(replay(report)["rates"], report["rates"])
        for change in ("unused", "swap", "negative", "false", "shadow", "first_error", "header"):
            edited = deepcopy(report)
            event = edited["tasks"]["12"]["events"][0]
            ref = event["readings"][0]["source"]
            if change == "unused":
                edited["sources"]["hashes"].append("unused")
            elif change == "swap":
                ref[0], ref[1] = ref[1], ref[0]
            elif change == "negative":
                ref[3] = -1
            elif change == "false":
                ref[3] = False
            elif change == "shadow":
                edited["sources"]["evidence"][0]["supplier"] = "s"
            elif change == "header":
                event["event"] = "other"
            else:
                edited["tasks"]["12"]["first_error"] = {"reason": "injected"}
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay(edited)

    def test_reset_does_not_inflate_metrics_or_issue_authority(self):
        r = self.setup_audit()
        r.check(event(0, 0), None, None, None, {}, None)
        row = dict(event="e1", before="e0", step=1, command="c1", action=[1, -1, -1], segment=1,
                   decision="d1", boundary="continuous")
        ledger = SimpleNamespace(rows=[row])
        r.check(event(1), dict(action={"id": 1}), {}, observation([[0]]), observation([[0]]), ledger)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            r.check(event(1), {}, {}, {}, {}, ledger)
        report = r.finish(dict(game="game", actions=1, last_prefix="p"))
        self.assertEqual(set(report["tasks"]), set(MEASURES))
        self.assertTrue(all(q["rate"] is None for q in report["rates"].values()))
        self.assertEqual(report, json.loads(json.dumps(report)))
        wrapped = dict(game="game", health=dict(actions=1, reading_effects=report), receipts=dict(last_prefix="p"))
        self.assertEqual(reading_batch([wrapped])["rates"], report["rates"])
        report["tasks"]["17"]["revisions"].append({"state": "reused"})
        with self.assertRaisesRegex(ValueError, "changed reading review"):
            reading_batch([wrapped])
        report["tasks"]["17"]["revisions"].clear()
        report["counts"]["rd_clock_phase_hits"] = 1
        with self.assertRaises(ValueError):
            reading_batch([wrapped])


if __name__ == "__main__":
    unittest.main()
