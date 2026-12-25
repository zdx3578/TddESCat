"""Behavioral tests for frozen multi-action predictions without a game or an SDK."""

from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import gzip

import numpy as np

from tests.bench import v21_path_bundle as bundle
from tests.bench.v21_path_freeze import Journal, chain, commands, driver_identity
from tests.bench.v21_path_metrics import aggregate, boundaries, ordered_difference, review_game
from tests.bench.v21_path_records import Forecast, Observation, boundary, expected_next, interpret
from tests.bench.v21_path_tasks import covers, hold_edges, locations, occurrence
from tests.bench.v21_unseen_protocol import Issue, Reply, digest, save


FIRST = np.asarray([[1, 2, 3], [4, 5, 6]], dtype=np.uint8)
SECOND = np.asarray([[1, 2, 3], [4, 6, 6]], dtype=np.uint8)
THIRD = np.asarray([[7, 2, 3], [4, 6, 6]], dtype=np.uint8)
ACTION = (1, -1, -1)
MENU = (1, 6)
HISTORY = {"1": (ACTION, FIRST, [SECOND])}


def packet():
    return dict(before=sha256(FIRST.tobytes()).hexdigest(), after=sha256(SECOND.tobytes()).hexdigest(),
                dependencies="1", net="1,1,5,6", version="1", count="1", sources="1", counterexamples="",
                status="direct", unknown="none", windows="1,1,5,6", next="tail")


def forecast(before, after, marker="tail"):
    return Forecast("net", before, after, [after], 1, marker)


def sample():
    first = forecast(FIRST, SECOND, "continue")
    second = forecast(SECOND, THIRD)
    return [Observation(1, ACTION, MENU, FIRST, [SECOND], None, True, [first, second]),
            Observation(2, ACTION, MENU, SECOND, [THIRD], None, False, [second])]


def take(rows):
    details = []
    result = review_game("sample", rows, details.append)
    return aggregate([result])["totals"][2], details[0]


class TestPathReview(TestCase):
    def test_fresh_root_cannot_repair_a_frozen_projection(self):
        rows = sample()
        rows[0].proposals[1] = forecast(SECOND, FIRST)
        scores, record = take(rows)
        self.assertEqual((scores["endpoint_all"], scores["endpoint_fresh_only"]), (0, 1))
        self.assertEqual(record["first"]["endpoint_error"]["depth"], 2)
        self.assertEqual(record["first"]["order_error"]["window"], 1)
        self.assertEqual(scores["excluded_tail"], 1)

    def test_missing_net_never_becomes_a_hold(self):
        rows = sample()
        rows[0].proposals = [Forecast("unknown", FIRST, None, [], None, "no_prestate")]
        scores, record = take(rows)
        self.assertEqual(scores["endpoint_complete"], 0)
        self.assertEqual(scores["endpoint_unknown"], 1)
        self.assertEqual(record["first"]["endpoint_unknown"], 1)
        self.assertEqual(record["first"]["prior_unknown"], 2)
        self.assertEqual(scores["endpoint_all"], 0)

    def test_incorrect_prefix_can_arrive_at_correct_endpoint(self):
        rows = sample()
        rows[0].proposals = [forecast(FIRST, FIRST, "continue"), forecast(FIRST, THIRD)]
        scores, record = take(rows)
        self.assertEqual(scores["final_only"], 1)
        self.assertEqual(record["first"]["prior_error"]["depth"], 2)
        self.assertEqual(record["first"]["endpoint_error"]["depth"], 1)

    def test_same_endpoint_different_frames(self):
        rows = sample()
        rows[0].proposals[0] = replace(rows[0].proposals[0], frames=[FIRST, SECOND], count=2)
        scores, record = take(rows)
        self.assertEqual(scores["endpoint_all"], 1)
        self.assertEqual(scores["exact_end_inexact_order"], 1)
        self.assertEqual(record["first"]["order_error"]["predicted"], 5)
        self.assertEqual(record["first"]["length_error"]["expected"], 2)
        self.assertEqual(ordered_difference([FIRST], [FIRST, SECOND]), dict(window=2, expected=1, actual=2))

    def test_derived_net_and_duration_only_stay_separate(self):
        rows = sample()
        rows[0].proposals[0] = replace(rows[0].proposals[0], origin="ordered")
        rows[0].proposals[1] = replace(rows[0].proposals[1], frames=[])
        scores, _ = take(rows)
        self.assertEqual(scores["all_via_order"], 1)
        self.assertEqual(scores["explicit_all"], 0)
        self.assertEqual(scores["length_all"], 1)
        self.assertEqual(scores["order_all"], 0)

    def test_boundaries_never_cross_into_a_task(self):
        rows = sample()
        self.assertEqual(boundaries(rows), (None, None))
        rows[-1].reset = True
        self.assertEqual(boundaries(rows), (2, "reset"))
        rows[-1].reset = False
        for kind in ("terminal", "isolated", "level", "extent"):
            rows[-1].boundary = kind
            self.assertEqual(boundaries(rows), (2, kind))
            self.assertEqual(take(rows)[0]["comparable"], 0)
        item = Reply(1, ("NOT_FINISHED", 0, 2, 3), MENU, False, FIRST.tobytes())
        self.assertEqual(boundary(item, item, ACTION), "reset_flag")
        self.assertEqual(boundary(item, item, (7, -1, -1)), "isolated")
        self.assertEqual(boundary(item, replace(item, current=("GAME_OVER", 0, 2, 3)), ACTION), "terminal")
        self.assertEqual(boundary(item, replace(item, current=("NOT_FINISHED", 1, 2, 3)), ACTION), "level")

    def test_menu_legality_before_real_query(self):
        row = forecast(FIRST, SECOND)
        for next_action, why in (((7, -1, -1), "next_isolated"), ((2, -1, -1), "next_menu"),
                                 ((6, 3, 1), "next_extent"), ((6, 2, 1), "continue")):
            self.assertEqual(expected_next(row, [ACTION, next_action], 0, MENU), why)
        self.assertEqual(expected_next(row, [ACTION], 0, MENU), "tail")

    def test_refuse_wrong_projected_preimage_or_missing_witness(self):
        base = packet()
        result = interpret(base, FIRST, HISTORY, 2, ACTION, 1)
        self.assertTrue(np.array_equal(result.endpoint, SECOND))
        failures = [dict(before="0"), dict(after="0"), dict(dependencies="2"), dict(dependencies="-1,1"),
                    dict(dependencies=""), dict(sources="0"), dict(net="1,1,1,6"), dict(windows="1,1,1,6"),
                    dict(net="1,1,5,6 1,1,5,6"), dict(windows="1,1,5,6 1,1,5,6")]
        for change in failures:
            with self.subTest(change=change), self.assertRaises(ValueError):
                interpret(dict(base, **change), FIRST, HISTORY, 2, ACTION, 1)
        branch = dict(base, dependencies="-1,1")
        self.assertIsNotNone(interpret(branch, FIRST, HISTORY, 2, ACTION, 2).endpoint)
        with self.assertRaises(ValueError):
            interpret(branch, SECOND, HISTORY, 2, ACTION, 2)

    def test_command_projection_skips_receipt_even_when_unreadable(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "inputs.gz"
            with gzip.open(path, "wb") as stream:
                for step in range(1, 301):
                    stream.write(b'{"kind":"dispatch","number":%d,"value":{"action":[1,-1,-1]}}\n' % step)
                    stream.write(b'{"kind":"receipt",do not decode here\n')
            self.assertEqual(commands(path), [ACTION] * 300)
        event = Issue(1, ACTION, {})
        seal = chain(b"start", event, [ACTION], [b"yes"])
        self.assertNotEqual(seal, chain(b"start", event, [ACTION, ACTION], [b"yes"]))
        self.assertNotEqual(seal, chain(b"start", event, [ACTION], [b"no"]))

    def test_first_touch_and_sustained_cover(self):
        values = covers([(1,), (3,), (2,), (3,), (3,)], [1, 3])
        self.assertEqual(values[0], dict(site=1, first=0, stable=None, losses=[1]))
        self.assertEqual(values[1], dict(site=3, first=1, stable=3, losses=[2]))

    def test_holding_distance_from_actual_edges(self):
        before, middle, goal = (1, 7), (2, 7), (3, 7)

        def edge(source, rest, d, yes):
            return dict(origin=source, action=1, outcome=rest[0], target=7, suffix=rest,
                        signed_distance=d, signed_advance=yes, completed=yes, model_fixed=True)

        cases = [edge(before, [middle, goal], 2, True), edge(middle, [goal], 1, True),
                 edge((6, 7), [(4, 5)], -1, False)]
        self.assertEqual(hold_edges(cases, goal)["outcomes"], dict(advance=2, lost=1))
        cases[0]["suffix"] = [middle]
        with self.assertRaises(ValueError):
            hold_edges(cases, goal)

    def test_full_task_is_prebound(self):
        stage = dict(question=dict(color=5, refs=[dict(pixels=[[1, 0]], color=2)], start=[1], targets=[2]),
                     sites=[[1, 1], [0, 0]], members=[[[1, 1]], [[0, 0]]],
                     moves=[[2, 1]], bindings=[[1, -1, -1]], reference=FIRST.flatten(order="F").tolist(), extent=[2, 3])
        step = dict(command=[1, -1, -1], values=[1, 5], writes=[[1, 1, 5, 1], [0, 0, 1, 5]], side="unknown")
        task = dict(path=[1], trace=[[2]], steps=[step], goal=True)
        self.assertEqual(occurrence(stage, task, "source")[1][0][1], (2,))
        with self.assertRaises(ValueError):
            locations(stage, SECOND)
        step["writes"].pop()
        with self.assertRaises(ValueError):
            occurrence(stage, task, "source")


class TestEvidence(TestCase):
    def test_archive_restoration_and_integrity(self):
        with TemporaryDirectory() as root:
            source = Path(root) / "tests"
            source.mkdir()
            batched = Path(root) / "reference"
            batched.mkdir()
            for key in bundle.SHARED | bundle.INCLUDED | bundle.SMALL:
                payload = (key + "\n").encode()
                (source / key).write_bytes(payload)
                if key in bundle.SHARED:
                    (batched / (key + ".gz")).write_bytes(gzip.compress(payload))
            files = {p.name: dict(bytes=p.stat().st_size, sha256=digest(p)) for p in source.iterdir()}
            save(source / "sealed.json", dict(source=dict(batch="reference", archives={"capture": "test"}),
                                              pilot=False, files=files))
            packed = Path(root) / "packed"
            restored = Path(root) / "restored"
            with patch.object(bundle, "anchor", return_value=dict(captures={"capture": "test"})):
                bundle.collect(Path(root), source, packed)
                bundle.restore(Path(root), packed, restored)
                self.assertEqual({p.name for p in packed.iterdir()}, bundle.SAVED)
                for p in source.iterdir():
                    self.assertEqual(p.read_bytes(), (restored / p.name).read_bytes())
                (packed / "issued.jsonl.gz").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    bundle.restore(Path(root), packed, Path(root) / "changed")

    def test_no_readiness_without_all_rows(self):
        with TemporaryDirectory() as root, ExitStack() as stack:
            folder = Path(root)
            for name in ("frozen", "programs"):
                (folder / f"{name}.tsv").write_text("capture\tstep\nwhere\t1\n")
            (folder / "paths.tsv").write_text("capture\tstep\tdepth\taction\tcolumn\trow\tnext\n"
                                              "where\t1\t1\t1\t-1\t-1\tcontinue\n")
            journal = Journal(stack, folder)
            with self.assertRaises(ValueError):
                journal.packets("where", 1, [ACTION, ACTION])

    def test_driver_hook_is_the_only_allowed_change(self):
        with TemporaryDirectory() as root:
            driver = Path(root) / "input.jl"
            base = b"function driver(args)\nend\n"
            callback = (b"function driver(args,compare=nothing)\n"
                        b"                    if !isnothing(compare)\n"
                        b"                        compare(name,step,command,frame,menu,memory,state,overlap,payload,only(fields[6:end]))\n"
                        b"                    end\nend\n")
            driver.write_bytes(callback)
            driver_identity(driver, sha256(base).hexdigest())
            driver.write_bytes(callback + b"drift\n")
            with self.assertRaises(ValueError):
                driver_identity(driver, sha256(base).hexdigest())
