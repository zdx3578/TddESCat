from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.bench import v22_inverse_sites as sites
from tests.bench.v22_inverse_reads import Picture, Reads

TABLE = {i: sites.models(i) for i in range(32)}
CMD = [1, -1, -1]


class SiteFactors(TestCase):
    def test_all_pairs_of_subsets_and_all_distinguished_sites(self):
        masks = set()
        for yes in range(16):
            for no in range(16):
                for query in range(4):
                    code, size, conflict = sites.extension(yes, no, query, TABLE)
                    masks.add(code)
                    allowed = [s for s in range(16) if s & yes == yes and not s & no and s >> query & 1]
                    self.assertEqual(size, min(map(int.bit_count, allowed), default=None))
                    self.assertEqual(size == 1, 1 << query in allowed)
                    if allowed:
                        self.assertIsNone(conflict)
                        self.assertEqual([s for s in allowed if s.bit_count() == size], [yes | (1 << query)])
                    else:
                        self.assertTrue(no >> conflict & 1)
                        self.assertTrue(conflict == query or yes >> conflict & 1)
        self.assertEqual(masks, set(TABLE))

    def test_reject_equally_long_table_with_inverted_claim(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"report"
            data = ["gap 4"] + [f"site {k} {int(a)} {int(b)}" for k, (a, b) in TABLE.items()]
            p.write_text("\n".join(data))
            self.assertEqual(sites.native_basis(p), TABLE)
            for corrupt in (data[:-1], data + data[-1:], data[:4] + ["site 3 1 0"] + data[5:]):
                p.write_text("\n".join(corrupt))
                with self.assertRaises(ValueError):
                    sites.native_basis(p)

    def test_unobserved_site_and_competing_models(self):
        self.assertEqual(sites.extension(1, 4, 1, TABLE)[1:], (2, None))
        self.assertEqual(sites.extension(1, 4, 0, TABLE)[1:], (1, None))
        self.assertEqual(sites.extension(1, 4, 2, TABLE)[1:], (None, 2))
        self.assertEqual(sites.extension(9, 8, 0, TABLE)[1:], (None, 3))

    def test_challenger_needs_command_specific_earlier_recheck(self):
        a, b = map(Picture, ([[1, 0, 1, 2, 0]], [[1, 1, 1, 2, 0]]))
        f = Picture([[0, 0, 0, 0, 0]])
        history = Reads()
        def issue():
            return sites.freeze(history, f, [6, 3, 1], [(2, 1), (3, 1)], TABLE)[2]
        history.observe([6, 3, 1], "a", a, b)
        history.observe([6, 3, 2], "other", a, b)
        self.assertFalse(issue()["proposals"])
        history.observe([6, 3, 1], "b", a, b)
        plan = issue()
        self.assertEqual(plan["teachers"], ["a", "b"])
        self.assertEqual([t["minimum"] for t in plan["proposals"]], [1, 2])
        self.assertEqual(len(plan["bases"]), 1)
        history.revoke({"a"})
        self.assertFalse(issue()["proposals"])
        self.assertEqual(plan["teachers"], ["a", "b"])

    def test_unknown_is_not_charged_and_strict_must_match(self):
        frame = Picture([[0, 0]])
        close = dict(continuous=True, unpaid=[2])
        trial = dict(site=1, possible=True, singleton=True)
        plan = dict(proposals=[trial, dict(trial, site=2)])
        row = dict(facts=[dict(site=1, values=[0, 1, 0, 0], actual=1, method="m", purpose="terminal")])
        args = ([[1, 1], [2, 1]], frame, Picture([[1, 0]]), close)
        result = sites.payment(plan, row, *args)
        self.assertEqual([result[k] for k in ("fixed_prevented", "strict_loss", "singleton_correct",
                                              "unknown_trials", "unresolved", "compared")], [1]*6)
        with self.assertRaises(ValueError):
            sites.payment(dict(proposals=[]), row, *args)
        with self.assertRaises(ValueError):
            sites.payment(plan, dict(facts=row["facts"]*2), *args)
        with self.assertRaises(ValueError):
            sites.payment(plan, row, *args[:-1], dict(close, unpaid=[]))

    def test_issue_commitment_precedes_payment_and_rejects_stale_claims(self):
        frame = [[0, 1]]
        issue = dict(op="issue", command=CMD, targets=[])
        expected = dict(step=1, command=CMD, bases=[], teachers=[], proposals=[])
        close = dict(op="close", continuous=True, event="e", frame=frame)
        row = dict(game="g", event="e", first=True, facts=[], packet=None, boundary="continuous", command=CMD)
        def run(proof):
            def requests():
                yield dict(op="start", frame=frame)
                yield issue
                yield close
            return sites.evaluate(requests(), iter([row]), iter(proof), TABLE, StringIO())
        self.assertEqual(run([expected])["totals"]["events"], 1)
        before = deepcopy(expected)
        before["teachers"].append("e")
        with self.assertRaisesRegex(ValueError, "competitors"):
            run([before])
        with self.assertRaisesRegex(ValueError, "unconsumed"):
            run([expected, expected])

    def test_preregistration_must_cover_the_same_batch_before_the_first_action(self):
        observed = dict(registration="run", public50_exists=False, time_ns=3)
        study = dict(observed=observed, parent="pre", registered_ns=4)
        launch = dict(parent="run", budget=50, started_ns=6)
        frozen = dict(launch=launch, registration="pre")
        sites.verify_plan(study, frozen, "pre")
        for row in (dict(study, parent="other"), dict(study, registered_ns=6),
                    dict(study, observed=dict(observed, public50_exists=True)),
                    dict(study, observed=dict(observed, time_ns=7)),
                    dict(study, observed=dict(observed, registration="other"))):
            with self.assertRaisesRegex(ValueError, "wrong parent or late"):
                sites.verify_plan(row, frozen, "pre")
        with self.assertRaisesRegex(ValueError, "wrong parent or late"):
            sites.verify_plan(study, dict(frozen, launch=dict(launch, budget=300)), "pre")
