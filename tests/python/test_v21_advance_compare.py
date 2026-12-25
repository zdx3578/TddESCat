from dataclasses import replace
from unittest import TestCase

from tests.bench.v21_advance_compare import (
    PrefixStudy, Sample, checks, classify, compare_segments, consistent, distinction, merge, patch_witness, verdict,
)


def sample(n=2, *, previous=(b"earlier",), after=b"a", order=b"windows", prefix=b"prefix"):
    return Sample("test", n, (1, -1, -1), b"f", after, order, b"before", b"episode", prefix, previous, None)


def plan():
    return [dict(axes="1,2,1,0,13,3,7,uniform,2,1,1,2", clocks="always,2:3:3:4:4:5,1:2",
                 advances="", state=""),
            dict(axes="1,2,1,0,13,3,7,uniform,3,0,1,2", clocks="", advances="1,always,1,3,0,change", state="")]


def judge(rows, variant="clock"):
    tape = [sample(i) for i in range(1, 4)]
    return checks(tape[-1], rows, tape, variant)


def result(error=None, missing=None):
    first = {}
    if error:
        first["endpoint_error"] = dict(depth=error)
    if missing:
        first["endpoint_unknown"] = missing
    return dict(first=first, horizons={str(n): dict(why="comparable",
                endpoint=(error or 6) > n and (missing or 6) > n, explicit=False,
                final=False, order=False, length=False) for n in (2, 3, 5)})


class TestCodeIdentity(TestCase):
    def test_diagnostic_log_and_all_four_game_tables_are_distinct(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch

        from tests.bench import v21_advance_compare as compare

        with TemporaryDirectory() as root:
            path = Path(root)
            compare.save(path / "summary.json", {})
            args = SimpleNamespace(output=path / "results", baseline=[path], clock=None, state=None)
            prior = compare.Session("baseline", path, {}, {}, "code")
            with patch.object(compare, "session", return_value=prior), \
                    patch.object(compare, "batch_result", return_value=(compare.merge([]), {})):
                compare.run(args)
            notices = compare.read(args.output / "summary.json")["evidence"]
            expected = {b + ".jsonl.gz" for b in compare.BATCHES}
            self.assertEqual(set(notices), expected | {"conflicts.jsonl.gz", "second-errors.jsonl.gz"})

    def test_do_not_pool_batches_with_different_issuer_code(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from tests.bench.v21_advance_compare import BATCHES, digest, save, session

        with TemporaryDirectory() as root:
            path = Path(root)
            save(path / "summary.json", dict(complete=True))
            save(path / "resources.json", dict(summary=digest(path / "summary.json")))
            raw = []
            for name in BATCHES:
                here = path / name
                here.mkdir()
                save(here / "sealed.json", dict(source=dict(batch=name, model={"module": "build"})))
                raw.append(here)
            self.assertEqual(set(session("clock", path, raw).roots), set(BATCHES))
            other = path / "changed"
            other.mkdir()
            save(other / "sealed.json", dict(source=dict(batch=BATCHES[-1], model={"module": "different"})))
            with self.assertRaises(ValueError):
                session("clock", path, raw[:-1] + [other])


class TestConditionalClocks(TestCase):
    def test_signed_index_and_schedule(self):
        self.assertEqual(judge(plan()), dict(programs=1, fitted=1, change=1))

    def test_reject_changed_paid_phase(self):
        rows = plan()
        rows[1]["advances"] = "1,always,1,3,1,change"
        with self.assertRaises(ValueError):
            judge(rows)

    def test_reject_private_as_public(self):
        for witnesses in ("1:3", "-1:2", "2:1", "1:1"):
            rows = plan()
            rows[0]["clocks"] = "always,2:3:3:4:4:5," + witnesses
            with self.assertRaises(ValueError):
                judge(rows)

    def test_match_tick_with_action_and_root_advance(self):
        rows = plan()
        tape = [sample(i) for i in range(1, 4)]
        key = (1, 2, 1, 0, 13, 3, 7)
        self.assertEqual(checks(tape[-1], rows, tape, "clock", {key: [True, True]})["command_tick"], 1)
        with self.assertRaises(ValueError):
            checks(tape[-1], rows, tape, "clock", {key: [False, True]})
        rows[0]["axes"] = "1,2,1,0,13,3,7,uniform,2,2,1,2"
        with self.assertRaises(ValueError):
            judge(rows)

    def test_reject_late_invention(self):
        rows = plan()
        rows[1]["clocks"] = rows[0]["clocks"]
        with self.assertRaises(ValueError):
            judge(rows)

    def test_count_stop_once_and_require_same_reason(self):
        rows = plan()
        rows[1]["advances"] = "1,always,0,-1,0,revised"
        rows.append(dict(rows[1]))
        totals = judge(rows)
        self.assertEqual((totals["stop_revised"], totals["already_stopped"]), (1, 1))
        rows[2]["advances"] = "1,always,0,-1,0,disconnected"
        with self.assertRaises(ValueError):
            judge(rows)

    def test_no_resurrection_after_disagreement(self):
        rows = plan()
        rows.insert(1, dict(rows[1], advances="1,always,1,-1,0,interrupted"))
        rows[2]["advances"] = "1,always,2,3,1,change"
        rows[2]["axes"] = "1,2,1,0,13,3,7,uniform,3,1,1,2"
        with self.assertRaises(ValueError):
            judge(rows)

    def test_paired_scope_and_contact_witness(self):
        rows = plan()
        rows[1]["state"] = "held|absent|1|0|0|0|0|absent"
        self.assertEqual(judge(rows, "state")["bound"], 1)
        with self.assertRaises(ValueError):
            judge(rows)
        rows[1]["state"] = "held|absent|3|0|0|0|0|absent"
        with self.assertRaises(ValueError):
            judge(rows, "state")

    def test_marker_support_and_local_withdrawal(self):
        witness = replace(sample(1), pixels=b"\x01\x02\x03", result=b"\x02\x03\x01", width=3)
        query = replace(sample(2), width=3)
        absent = b"\x03\x01\x02"
        self.assertEqual(patch_witness("known,1,1", query, [witness], witness.result), "known")
        self.assertEqual(patch_witness("unseen,1,1", query, [witness], absent), "unseen")
        for label, value in (("known,1,1", absent), ("unseen,1,1", witness.pixels), ("known,1,2", absent),
                             ("known,2,1:1", witness.result), ("known,8,1", witness.result)):
            with self.assertRaises(ValueError):
                patch_witness(label, query, [witness], value)

    def test_prohibit_true_repair(self):
        path = [dict(depth=1, action=1, column=-1, row=-1, before=b"f".hex(), after=b"bad".hex()),
                dict(depth=2, action=1, column=-1, row=-1, before=b"correct".hex(), after=b"a".hex())]
        with self.assertRaises(ValueError):
            consistent(result(1), path, [sample(i) for i in range(1, 6)], 0)


class TestFirstDisagreement(TestCase):
    def test_unknown_is_not_fixed(self):
        self.assertEqual(verdict(result(missing=2), "endpoint", 2), "unknown")
        self.assertEqual(verdict(result(error=2, missing=4), "endpoint", 5), "wrong")
        self.assertEqual(verdict(result(error=3), "endpoint", 2), "correct")

    def test_recovered_and_lost_recounted(self):
        base = [result(2), plan()]
        clock = [result(), plan()]
        state = [result(missing=2), plan()]
        group = dict(baseline=base, clock=clock, state=state)
        totals = classify(distinction(group, result()))
        self.assertEqual((totals["restored"], totals["state_loss"], totals["state_unknown"]), (1, 1, 1))
        self.assertEqual(totals["first_correct_fresh_correct"], 1)
        self.assertEqual(totals["clock_five"], 1)

    def test_unmeasured_residual_is_not_credited(self):
        base = result(2)
        base["first"]["order_unknown"] = 1
        group = dict(baseline=(base, plan()), clock=(result(2), plan()))
        totals = classify(distinction(group, result()))
        self.assertEqual(totals["residual_first_unknown_fresh_correct"], 1)
        self.assertEqual(totals["restored"], 0)

    def test_no_changed_denominator(self):
        scores = merge([])["horizons"]
        alt = result()
        alt["horizons"]["3"]["why"] = "isolated"
        with self.assertRaises(ValueError):
            compare_segments(dict(baseline=(result(2), plan()), clock=(alt, plan())), scores)

    def test_unchanged_failure_not_an_intervention_hit(self):
        scores = merge([])["horizons"]
        compare_segments(dict(baseline=(result(2), plan()), clock=(result(2), plan())), scores)
        self.assertEqual(scores[2]["clock_gain_endpoint"], 0)
        self.assertEqual(scores[5]["comparable"], 1)


class TestSufficiency(TestCase):
    def test_earlier_history_can_separate(self):
        study = PrefixStudy()
        study.add("a", sample(), sample(3, after=b"one"), True)
        study.add("b", sample(previous=(b"else",), prefix=b"other"), sample(3, after=b"two"), False)
        rows = []
        stats = study.summarize(rows.append)
        self.assertEqual(stats["current"]["minimum_errors"], 1)
        self.assertEqual(stats["previous"]["conflicts"], 0)
        self.assertEqual(stats["full_prefix"]["conflicts"], 0)
        self.assertEqual(stats["current"]["failed_participants"], 1)

    def test_even_prefix_can_be_insufficient_on_constructed_rows(self):
        study = PrefixStudy()
        first = sample()
        study.add("a", first, sample(3, after=b"different"), True)
        study.add("b", replace(first, order=b"new"), sample(3), True)
        stats = study.summarize(lambda x: None)
        self.assertEqual(stats["full_prefix"]["conflicts"], 1)
        self.assertEqual(stats["with_first_endpoint"]["conflicts"], 1)
        self.assertEqual(stats["with_first_order"]["conflicts"], 0)

    def test_actions_and_build_are_distinctions(self):
        study = PrefixStudy()
        study.add("a", sample(), sample(3), False)
        study.add("b", replace(sample(), path="other"), sample(3, after=b"new"), False)
        study.add("c", sample(), replace(sample(3, after=b"new"), command=(5, -1, -1)), False)
        self.assertFalse(any(v["conflicts"] for v in study.summarize(lambda x: None).values()))


class TestMeasuredPrograms(TestCase):
    def test_cached_source_does_not_make_own_evidence(self):
        from tests.bench.v21_advance_laws import audit_axes

        def screen(n):
            return bytes([9]*n + [4]*(7-n))

        start = replace(sample(1), pixels=screen(0), result=screen(1), width=7)
        second = replace(sample(2), pixels=screen(1), result=screen(2), width=7)
        query = replace(sample(3), pixels=screen(2), width=7)
        axis = ((0, 0, 1, 0, 7, 4, 9), "uniform", 2, 1, 1, 2)
        cache = {}

        def review(ticks):
            return audit_axes([start, second, query], query, [["always", ticks, "1:2"]], 3, [axis], cache)

        self.assertEqual(review("2:3:4:5")["verified_uniform"], 1)
        with self.assertRaises(ValueError):
            review("2:3:4:4")

    def test_zero_frontier_does_not_keep_elapsed_before_a_gap(self):
        from tests.bench.v21_advance_laws import check_table

        rows = [(sample(i), (i-1)//2, i//2) for i in range(1, 5)]
        rows.append((sample(6), 0, 0))

        def review(query, ticks):
            check_table("interval", query, rows, 0, 1, 8, ticks, 2)

        review(sample(7), [0, 1, 1])
        for disconnected in (sample(8), replace(sample(7), segment=1)):
            review(disconnected, [0, 0, 1])
            with self.assertRaises(ValueError):
                review(disconnected, [0, 1, 1])

    def test_ambiguous_rounding_stops(self):
        from tests.bench.v21_advance_laws import rounded

        self.assertEqual(rounded([1, 0, 1], 3, 17, False), [2])
        with self.assertRaises(ValueError):
            rounded([1, 0, 1], 3, 17, True)

    def test_frozen_discrete_rate(self):
        from tests.bench.v21_advance_laws import fit

        self.assertEqual(fit([0, 1, 0, 1, 0, 1], 6), [3, 3, 4, 4, 5, 5])
        self.assertEqual(fit([1, 1, 4], 3), [])
        self.assertEqual(fit([1, 3, 1, 4], 2), [])

    def test_reacquire_after_discontinuity(self):
        from tests.bench.v21_advance_laws import admissible

        rows = [(sample(1), 0, 1), (sample(2), 1, 1), (sample(4), 2, 3)]
        self.assertEqual(admissible("uniform", rows, 1), [[1, 0], []])
        self.assertEqual(admissible("uniform", rows + [(sample(6), 0, 1)], 1), [[1, 0], [], [1]])

    def test_clock_membership_and_external_gate(self):
        from tests.bench.v21_advance_laws import command_ticks

        active = replace(sample(1), command=(6, 1, 2))
        inactive = replace(sample(2), command=(6, 1, 4))
        rows = [(active, 0, 1), (inactive, 1, 1)]
        cmds = [active.command, inactive.command, (6, 1, 9), (2, -1, -1)]
        self.assertEqual(command_ticks("clock_type", "clock_type", rows, cmds), [True, True, True, False])
        self.assertEqual(command_ticks("clock_command_lag", "clock_command", rows, cmds),
                         [True, False, True, False])
        self.assertEqual(command_ticks("bound_clock", "bound_clock", rows, cmds), [True, False, False, False])
        self.assertEqual(command_ticks("quantized", "cohort", rows, cmds), [None, None, None, True])
        with self.assertRaises(ValueError):
            command_ticks("dwell", "always", rows, cmds)

    def test_waiting_for_later_observed_level(self):
        from tests.bench.v21_advance_laws import dwell, next_dwell

        rows = [(sample(i+1), i//2, (i+1)//2) for i in range(8)]
        self.assertEqual(dwell(rows, 1, 4), [4, 4, 5])
        self.assertEqual(next_dwell([3, 2, 3, 2]), 3)

    def test_single_shared_period(self):
        from tests.bench.v21_advance_laws import quantized

        rows = [(replace(sample(i+1), changed=2), i, i+1) for i in range(5)]
        self.assertEqual(quantized(rows, 2, 1, 6), [5, 6, 7, 8, 9, 10])
        with self.assertRaises(ValueError):
            quantized(rows, 3, 1, 6)
