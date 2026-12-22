"""Small integer expressions and actual local arithmetic timings only."""
from time import monotonic_ns
from unittest import TestCase

from scripts.v18_scalar_work import check_scalar_stream, check_scalar_summary, replay_scalar, scalar_columns


class ScalarColumns(TestCase):
    def test_aliases_share_only_equivalent_arithmetic(self):
        rows = [dict(code="5", ports=[name, "b"], values=[3, 1], result="2",
                     start_ns=i, lookup_ns=i, value_ns=i, stop_ns=i,
                     source=1 if i else None, checked=i == 1) for i, name in enumerate(("a", "x", "y"))]
        totals = check_scalar_stream(rows, 2)
        self.assertEqual(totals["hits"], 2)
        physical = dict(calls=3, unshared=0, reused=2, aliases=2, checks=1, saved=1, evaluations=2)
        projection = dict(requests=3, covered=3, templates=1, verified=1, rejected=0, reused=2)
        summary = dict(totals, rows=rows, version=2, physical=physical, projection=projection, bypassed=0,
                       route="verified_projection", competition=[dict(total=9, expanded=2, deferred=7, disputed=1)])
        self.assertEqual(check_scalar_summary(summary, totals)["physical"], physical)
        plan = dict(version=1, programs=2, transferred=1, refinements=1, verified=4, aliases=4, bodies=5,
                    usage=[1, 1, 0, 0])
        row = summary["competition"][0]
        check_scalar_summary(dict(summary, competition=[dict(row, projection=plan)]), totals)
        for changes in (dict(bodies=3), dict(verified=1), dict(aliases=3), dict(usage=[1, 0, 0, 0]),
                        dict(transferred=2), dict(refinements=5), dict(version=True)):
            with self.assertRaisesRegex(ValueError, "Declaration projection"):
                check_scalar_summary(dict(summary, competition=[dict(row, projection=dict(plan, **changes))]), totals)
        activation = dict(version=1, ports=1, candidates=12, protected=2, dormant=10, before_filter=19)
        def check_activation(a):
            check_scalar_summary(dict(summary, competition=[dict(row, projection=plan, meter_activation=a)]), totals)
        check_activation(activation)
        for update in (dict(ports=0), dict(protected=1), dict(before_filter=10), dict(dormant=True), dict(version=2)):
            with self.assertRaisesRegex(ValueError, "meter activation"):
                check_activation(dict(activation, **update))
        classes = dict(activation, version=2, mixed=8, prefiltered=6)
        check_activation(classes)
        for update in (dict(mixed=11), dict(prefiltered=12), dict(prefiltered=5), dict(version=1)):
            with self.assertRaisesRegex(ValueError, "meter activation"):
                check_activation(dict(classes, **update))
        gone = dict(version="mechanism-" + "1"*64, active=0, withdrawn=4, dormant=0, protected=2,
                    attempted=4, programs=1, aliases=0)
        live = dict(gone, version="mechanism-" + "2"*64, active=9, attempted=9, withdrawn=0, protected=0,
                    programs=2, aliases=4)
        a = dict(version=3, ports=1, candidates=2, protected=2, dormant=0, before_filter=4, mixed=0, prefiltered=0)
        empty = dict(total=0, expanded=0, deferred=0, disputed=0, meter_activation=a, attempts=[gone])
        mixed = dict(row, projection=plan, attempts=[gone, live], meter_activation=dict(a, before_filter=13))
        check_scalar_summary(dict(summary, competition=[empty, mixed]), totals)
        for bad in (dict(empty, attempts=[]), dict(empty, projection=plan), dict(mixed, attempts=[live]),
                    dict(mixed, attempts=[gone, dict(live, active=8)]), dict(mixed, attempts=[gone, dict(live, programs=0)])):
            with self.assertRaises(ValueError):
                check_scalar_summary(dict(summary, competition=[bad]), totals)
        shared = dict(plan, version=2, reuses=3, reused_rows=6)
        check_scalar_summary(dict(summary, competition=[dict(row, projection=shared)]), totals)
        for invalid in (dict(shared, reuses=0), dict(shared, reused_rows=13), dict(shared, reused_rows=True),
                        dict(shared, version=1), dict(plan, version=2)):
            with self.assertRaisesRegex(ValueError, "Declaration projection"):
                check_scalar_summary(dict(summary, competition=[dict(row, projection=invalid)]), totals)
        frames = dict(projection, inputs=2, scans=1, meter_reads=1, meter_reuses=1)
        self.assertEqual(check_scalar_summary(dict(summary, projection=frames), totals)["projection"], frames)
        for invalid in (dict(frames, scans=0), dict(frames, meter_reuses=2), dict(projection, scans=1)):
            with self.assertRaises(ValueError):
                check_scalar_summary(dict(summary, projection=invalid), totals)
        for extra in (dict(physical=dict(physical, checks=0)), dict(projection=dict(projection, verified=0)),
                      dict(route="recheck_components"), dict(competition=[dict(total=9, expanded=3, deferred=7, disputed=1)])):
            with self.assertRaises(ValueError):
                check_scalar_summary(dict(summary, **extra), totals)
        for change in (dict(checked=False), dict(values=[1, 3], result="-2"), dict(source=None)):
            with self.assertRaises(ValueError):
                check_scalar_stream([rows[0], dict(rows[1], **change)], 2)
        with self.assertRaises(ValueError):
            check_scalar_stream(rows, 1)

    def test_ordered_and_implicit_columns(self):
        self.assertEqual(scalar_columns("17", []), ())
        self.assertEqual(scalar_columns("5", ["a"]), ("a", ""))
        self.assertEqual(replay_scalar("5", ["a"], [7, 2]), 5)
        self.assertEqual(replay_scalar("5", ["", "a"], [2, 7]), -5)
        self.assertEqual(replay_scalar("4", ["a", "a"], [2, 2]), 4)
        self.assertIsNone(replay_scalar("4", ["a", "a"], [None, None]))
        for values in ([2, 3], [2], [2, False], [None, 0], [2, 2, 2]):
            with self.assertRaises(ValueError):
                replay_scalar("4", ["a", "a"], values)

    def test_exact_natural_codes_and_limits(self):
        self.assertEqual(replay_scalar("6", [], [2**62, 2**62]), 2**124)
        self.assertEqual(replay_scalar("17", [], []), 1)
        for code, ports in (("01", []), ("-2", []), (str(2**128), []),
                            ("0", ["x"]*33), ("0", ["é"*513])):
            with self.assertRaises(ValueError):
                scalar_columns(code, ports)

    def test_actual_arithmetic_stream(self):
        rows, known = [], {}
        for a, b in ((9, 4), (6, 1), (9, 4), (4, 9), (9, 4)):
            start = monotonic_ns()
            source = known.get((a, b))
            lookup = monotonic_ns()
            if source is None:
                answer = a - b
                value = monotonic_ns()
                known[a, b] = len(rows)+1
            else:
                answer = int(rows[source-1]["result"])
                value = lookup
            rows.append(dict(code="5", ports=["a", "b"], values=[a, b], result=str(answer),
                             source=source, start_ns=start, lookup_ns=lookup, value_ns=value, stop_ns=monotonic_ns()))
        report = check_scalar_stream(rows)
        self.assertEqual((report["requests"], report["evaluations"], report["hits"]), (5, 3, 2))
        self.assertEqual(report["wall_ns"], sum(r["stop_ns"]-r["start_ns"] for r in rows))
        for changed in (dict(source=2), dict(source=3), dict(source=True), dict(result="0"),
                        dict(source=None), dict(ports=["b", "a"]), dict(value_ns=0)):
            with self.assertRaises(ValueError):
                check_scalar_stream([*rows[:-1], rows[-1] | changed])
        with self.assertRaises(ValueError):
            check_scalar_stream(rows*103)

    def test_off_rank_work_is_independently_enclosed(self):
        from scripts.v18_scalar_work import checked_scalar_work

        def stream(n):
            return dict(before="source", version=2, rows=[], bypassed=0, requests=0, evaluations=0, hits=0,
                        physical=dict(calls=0, unshared=0, reused=0, aliases=0, checks=0, saved=0, evaluations=0),
                        projection=dict(requests=0, covered=0, templates=0, verified=0, rejected=0, reused=0),
                        route="no_repeated_projection",
                        competition=[dict(action=[n, -1, -1], total=0, expanded=0, deferred=0, disputed=0, attempts=[])])
        event = dict(before_ref="source", action=dict(id=2))
        extra = dict(elapsed_ns=4, work=stream(2))
        decision = dict(**event, scalar_work=stream(1), candidates=[dict(action=dict(id=i)) for i in (1, 2)],
                        timing_seconds=dict(action_ranking=0, task_arbitration=0, action_binding_and_prediction=4e-9),
                        scalar_supplement=extra)
        self.assertEqual(checked_scalar_work(decision, {}, event, 2, ledger=True)["supplement"]["elapsed_ns"], 4)
        for duration in (None, 0, -1, True, "4", float("nan"), float("inf")):
            timing = dict(action_ranking=0, task_arbitration=10)
            if duration is not None:
                timing["action_binding_and_prediction"] = duration
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                checked_scalar_work(dict(decision, timing_seconds=timing), {}, event, 2, ledger=True)
        for bad in (None, dict(extra, work=stream(1)), dict(extra, elapsed_ns=10**10),
                    dict(extra, work=dict(stream(2), before="elsewhere"))):
            with self.assertRaises(ValueError):
                checked_scalar_work(dict(decision, scalar_supplement=bad), {}, event, 2, ledger=True)
