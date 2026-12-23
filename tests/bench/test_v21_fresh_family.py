import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_cross_family_invention import verify
from tests.bench.v21_fresh_capture import jobs
from tests.bench.v21_fresh_family import (
    BUILD, check_diagnostic, classify_endpoint, compare_repetitions, incoming_stage, seal, strip_cost, verify_seal,
)
from tests.bench.v21_fresh_sources import FRESH_SEAL, phase_id, preregistration


class FreshBoundaries(unittest.TestCase):
    def test_earlier_only(self):
        self.assertEqual(incoming_stage(10, 6, [], 10), "prefix")
        self.assertEqual(incoming_stage(11, 6, [], 10), "needs_start")
        self.assertIsNone(incoming_stage(12, 6, [1], 10))
        self.assertEqual(incoming_stage(10, 7, [1], 10), "isolated")
        with self.assertRaises(ValueError):
            incoming_stage(12, 8, [1], 10)

    def test_all_action_categories(self):
        identity = dict(game="bounded", ordinary_action_budget=2)
        states = dict(version=1, complete=True, stale=0, head_ok=True, distinct_actions=3)
        report = dict(build=identity, game_id="bounded", source_unchanged=True, unverified_questions=[],
                      actual_actions=3, origin=dict(status="verified_bounded_launch"), member_checkpoints=states)
        self.assertEqual(check_diagnostic(report, identity, [0, 1, 7, 0, 6]), dict(ordinary=2, isolated=1, resets=2))
        for actions in ([0, 1, 1, 2], [0, 1, 7], [1, 7, 2], [0, 1, 7, 8]):
            with self.assertRaises(ValueError):
                check_diagnostic(report, identity, actions)
        states["distinct_actions"] -= 1
        with self.assertRaises(ValueError):
            check_diagnostic(report, identity, [0, 1, 7, 0, 6])

    def test_all_phases_and_ownership(self):
        matrix = [[2, 1, 7], [0, 8, 3]]
        old, owners = {phase_id(matrix)}, {}

        def observe(k, phases, root="game", action=1):
            event = dict(action=dict(id=action), frame_count=len(phases))
            return classify_endpoint(event, {"frame": phases}, k, old, owners, root, 10)

        self.assertEqual(observe(10, [matrix])["endpoint"], "unused")
        self.assertEqual(observe(11, [[[2]], matrix, [[0]]])["endpoint"], "excluded")
        self.assertEqual(owners, {})
        self.assertEqual(observe(12, [[[2]]])["endpoint"], "fresh")
        self.assertEqual(observe(13, [[[2]]])["endpoint"], "fresh")
        self.assertEqual(observe(13, [[[2]]], "other", 7)["endpoint"], "unused")
        with self.assertRaises(ValueError):
            observe(14, [[[2]]], "other")

    def test_interrupted_cases_never_relabelled(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            tasks = jobs(base, base)
            flags = dict(games={t["game"]: False for t in tasks})
            build = dict(sha=BUILD, inputs={"config/v14_public25.toml": preregistration()["agent_sha256"]})
            header = dict(build=build, registration=FRESH_SEAL, slots=1, jobs=tasks)
            (base/"batch.json").write_text(json.dumps(header))
            (base/"status.json").write_text(json.dumps(flags))
            ledger = seal(base)
            self.assertEqual((len(ledger["groups"]), len(ledger["pending"])), (15, 15))
            (base/"sources.json").write_text(json.dumps(ledger))
            with self.assertRaises(ValueError):
                verify_seal(base)
            header["jobs"][1]["budget"] -= 1
            (base/"batch.json").write_text(json.dumps(header))
            with self.assertRaises(ValueError):
                seal(base)
            with self.assertRaises(ValueError):
                verify(base, base, reanalysis="open", fresh=True)
            with self.assertRaises(ValueError):
                verify(base, base, development=base, fresh=True)

    def test_only_timers_can_change(self):
        with TemporaryDirectory() as tmp:
            p, q = Path(tmp)/"cold", Path(tmp)/"hot"
            p.mkdir()
            q.mkdir()
            for n in (1, 2, 3, 4, 5):
                for folder, t in ((p, 50), (q, 30)):
                    arm = dict(work=77, bytes=80, ns=t, compilation_ns=0, gc_ns=2)
                    batch = dict(work=77, bytes=90, ns=2*t, compilation_ns=12, gc_ns=2,
                                 opportunities=[dict(packets=[dict(attempts={"learned": arm})])])
                    record = dict(registration=FRESH_SEAL, cost=None, batches=[batch])
                    (folder/f"{n}.json").write_text(json.dumps(record))
            compare_repetitions(p, q)
            arm["work"] += 1
            (q/"5.json").write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                compare_repetitions(p, q)
            with self.assertRaises(ValueError):
                compare_repetitions(q, q)
            with self.assertRaises(ValueError):
                strip_cost(dict(ns=0))
