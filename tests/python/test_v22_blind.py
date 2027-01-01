from collections import defaultdict
import gzip
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import v22_relational_learner as syntax
from scripts.v22_answer_balance import Balance
from tests.bench import v22_blind as B, v22_blind_review as R, v22_blind_terms as V
from tests.bench.v21_unseen_protocol import canonical, Reply
from tests.bench.v22_directed_live import sha


def oracle(xs, ys):
    return ys if syntax.collision(xs, ys) is None else None


def frame(n, b=2):
    return bytes(int(n <= i < n + b) for i in range(4096))


def visible(*frames, aligned=True):
    return Reply(1, ("NOT_FINISHED", 0, 64, 64), (1, 2, 6, 7), aligned, b"".join(frames))


def wire(x):
    return json.loads(canonical(x))


class BlindTests(unittest.TestCase):
    def test_separation_ignores_undefined_votes_duplicates_and_undo(self):
        def offer(code, values, uncertain):
            return dict(
                command=[code, -1, -1],
                fibres={"0": dict(alternatives=list(values), undefined=uncertain, plan="abc")},
            )

        options = [offer(7, "abcde", False), offer(2, "abc", True), offer(1, "aaaa", False)]
        self.assertIsNone(B.separation(options))
        chosen = B.separation(options + [offer(3, "yxxy", False)])
        self.assertEqual(
            chosen,
            dict(command=[3, -1, -1], fibre=0, answers=["x", "y"], plan="abc", worst_remaining=1, pairs=1),
        )

    def test_lossless_verdict_and_input_key(self):
        raw = visible(frame(3))
        hold = sha([(0, 3), (0, 4)])
        self.assertEqual(B.compress({"1": [[0, 3], [0, 4]], "0": None}), {"1": hold, "0": None})
        self.assertNotEqual(R.previous(raw, (6, 3, 1)), R.previous(raw, (6, 1, 3)))
        self.assertNotEqual(R.previous(raw, (6, 3, 1)), R.previous(visible(frame(2)), (6, 3, 1)))
        for a in ([[0, 1], [0, 1]], [[0, 1], [0, 0]], [[64, 0]], [[False, 1]]):
            with self.assertRaises(ValueError):
                B.compress({"1": a})
        self.assertEqual(R.projected(raw, dict(production=dict(cells=[[3, 0]])))["1"], [(0, 4)])
        with self.assertRaises(ValueError):
            R.projected(raw, dict(production=dict(cells=[[3, 0], [3, 1]])))

    def test_ambiguous_table_is_not_last_answer(self):
        b = R.Baselines()
        command = (6, 3, 1)
        a, b1, c = [[(0, x)] for x in (0, 1, 2)]
        self.assertEqual(b.forecast("1", command, a), dict(hold=sha(a), shift=None, lookup=None))
        b.record("1", command, a, b1)
        self.assertEqual(b.forecast("1", command, a)["lookup"], sha(b1))
        self.assertEqual(b.forecast("1", command, b1)["shift"], sha(c))
        b.record("1", command, a, c)
        self.assertIsNone(b.forecast("1", command, a)["lookup"])
        self.assertIsNone(b.forecast("1", command, [(0, 62)])["shift"])
        self.assertIsNone(b.forecast("1", (6, 3, 2), a)["lookup"])

    def test_reversible_edits_and_reordered_frames(self):
        prior = visible(frame(1))
        answer = visible(frame(2), frame(1))
        actor = dict(event=2, plans=[], diagrams=[dict(inputs=[1, 1], outputs=[1, 2], factor=None)])
        payment = dict(event=2, changes=[[[1, 1, 0], [3, 0, 1]], [[3, 1, 0], [1, 0, 1]]], settlements={})
        R.verify_views(prior, answer, actor, payment, {})
        with self.assertRaises(ValueError):
            R.verify_views(prior, answer, actor, dict(payment, changes=[[], []]), {})
        actor["diagrams"][0]["factor"] = [1, 2]
        with self.assertRaises(ValueError):
            R.verify_views(prior, answer, actor, payment, {})

    def test_no_credit_for_incomplete_frame_or_new_role(self):
        scores = defaultdict(Balance)
        a = frame(4)
        one = {k: sha(v) for k, v in R.fibres(a).items()}
        d = dict(answers=dict(learn=one, cut=one))
        R.frame_result(d, {}, visible(a), visible(a), scores, "a")
        R.frame_result(d, {}, visible(a), visible(a[:4] + bytes([2]) + a[5:]), scores, "a")
        d["answers"]["learn"] = dict(one, **{"0": None})
        R.frame_result(d, {}, visible(a), visible(a), scores, "a")
        R.frame_result(d, {}, visible(a), visible(a, aligned=False), scores, "a")
        self.assertEqual(
            scores["frames-cut"].summarize()["all"]["candidate"], dict(right=1, wrong=1, unknown=1)
        )

    def test_independent_term_checker(self):
        g = ("get", 0)
        h = ("get", 1)
        atoms = [g, h, ("lit", 1), ("lit", -1), ("case", ("le", g, h), g, h), ("sub", h, g), ("add", h, g)]
        domain = [(0, 0), (1, 0), (63, 1)]
        for coupled, inputs in product((True, False), product(atoms, repeat=2)):
            groups = (inputs, (g, h))
            z = dict(detailed=False, programs=groups, method="generated" if coupled else None)
            outputs, unknown = syntax.interpret(groups, domain, (64, 64), coupled, defaultdict(int))
            self.assertEqual(V.expand(z, domain), (sorted(map(sha, outputs)), unknown))
        with self.assertRaises(ValueError):
            V.run(["get", -1], (2, 3))
        with self.assertRaises(ValueError):
            V.run(["case", g, h, h], (2, 3))

    def test_shared_prefix_methods_deletion_and_changed_terms(self):
        # Different source numbers with a common input are not independent.
        trials = {k: syntax.Trial(oracle, k == "learn") for k in ("learn", "cut")}
        origins = R.Origins()
        cmd = [2, -1, -1]
        n = 0
        for site in (1, 2, 3):
            origin = 5 if site < 3 else 18
            prior = visible(frame(origin), aligned=False)
            for trial in trials.values():
                trial.start([64, 64], list(prior.image), True)
            for j in (1, 2):
                n += 1
                offers = {}
                payments = {}
                rows = defaultdict(dict)
                answer = visible(frame(origin + site * j))
                for arm, trial in trials.items():
                    offers[arm] = wire(trial.ask([tuple(cmd)]))
                    trial.select(tuple(cmd))
                    payments[arm] = wire(trial.pay(n, [list(answer.image)], True))
                    for label, v in payments[arm]["settlements"].items():
                        rows[label][arm] = v["verdict"]
                origins.observe(
                    site,
                    "game",
                    n,
                    dict(offers=offers, command=cmd),
                    dict(transitions=payments),
                    R.previous(prior, cmd),
                    set(),
                    prior,
                    answer,
                    rows,
                )
                prior = answer
            for trial in trials.values():
                self.assertEqual(trial.step(dict(op="finish")), dict(closed=n))
        self.assertTrue(origins.methods and origins.targeted)
        self.assertFalse(any(t["distinct"] for t in origins.targeted))
        self.assertFalse(payments["cut"]["learning"])
        replay = V.Predictions()
        with self.assertRaises(ValueError):
            replay.verify(
                3, offers["learn"], payments["learn"], cmd, R.fibres(prior.image), origins.plan["learn"], True
            )

    def test_no_unbound_credits(self):
        prior = visible(frame(3))
        reply = visible(frame(3), aligned=False)
        ballot = dict(data=dict(served=True), seal="a")
        p = dict(
            control=dict(outcome=dict(valid=False, seal="a", checks=[])),
            transitions={"learn": {"settlements": {}}},
            diagrams={"learn": {"measured": {}}},
        )
        R.issued(dict(ballot=ballot), p, prior, reply)
        p["transitions"]["learn"]["settlements"]["1"] = {}
        with self.assertRaises(ValueError):
            R.issued(dict(ballot=ballot), p, prior, reply)

    def test_postdated_offer_and_corrupt_series(self):
        d = dict(event=2, commands=[], base=[])
        with self.assertRaises(ValueError):
            R.verify_offer(1, [], None, [], [], dict(dispatch=d, seal=sha(d)))
        with TemporaryDirectory() as temp:
            out = Path(temp) / "tamper.gz"
            with gzip.open(out, "wb") as f:
                f.write(canonical(dict(number=0, time_ns=10, kind="receipt", value={})) + b"\n")
            with self.assertRaisesRegex(ValueError, "sequence"):
                list(R.replay(out, dict(history=True, steps=1), 0, 0))
