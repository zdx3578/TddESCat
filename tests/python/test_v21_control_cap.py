"""Small independent cases. These tests neither import the SDK nor use archived game answers."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from tests.bench import v21_control_cap_checks as audit
from tests.bench import v21_control_cap_inputs as records
from tests.bench import v21_control_cap_native as native
from tests.bench import v21_control_cap_pixels as pixel
from tests.bench import v21_control_cap_plans as plans
from tests.bench import v21_control_cap_receipts as playback
from tests.bench import v21_control_cap_score as scores
from tests.bench import v21_control_cap_sdk as driver
from tests.bench import v21_control_cap_verify as gate
from tests.bench.v21_unseen_protocol import Reply


def panel(moves, marks, targets):
    n = len(moves[0])
    cells = [[[i*3, 2], [i*3+1, 2]] for i in range(n)]
    rules = [dict(command=[k, -1, -1], move=move, raw=move, alternatives="1",
                  blocks=[dict(sources=[i], targets=[j]) for i, j in enumerate(move, 1)])
             for k, move in enumerate(moves, 1)]
    goal = dict(color=20, start=marks, targets=targets, refs=[], relations=["center"], reason="ready")
    model = dict(members=cells, operations=rules, residual=dict(mode="hold"), goals=[goal])
    return model, goal


def straight_layers(graph):
    """Forward brute force oracle for each finite question."""
    targets = [set(group) for group in graph["subsets"]]
    complete = set.intersection(*targets)
    agenda = [(complete, None)]
    for zone in targets:
        agenda.extend([(zone, None), (complete, zone)])
    layers = []
    for goal, zone in agenda:
        distances = []
        for i in range(len(graph["states"])):
            path = audit.first_path(graph["table"], i, goal, zone)
            distances.append(-1 if path is None else len(path))
        layers.append(dict(distances=distances))
    return dict(layers=layers, joint=sorted(complete))


def synthetic_binding():
    query = dict(left=[1, 1, 2], right=[2, 1, 1], move=[2, 3, 1])
    line = "binding 5 3 1 1 2 2 3 2 3 2 3 1 1 2 3 1 1 2\n"
    return dict(kind="binding", request=query, key=records.stamp(query), reply=line,
                result=native.binding_response(query, line.encode()))


def reply(data):
    return Reply(0, ("NOT_FINISHED", 0, 1, len(data)), (6,), True, bytes(data))


class FiniteProof(unittest.TestCase):
    def test_nontrivial_class(self):
        data = synthetic_binding()
        audit.check_binding(data)
        self.assertEqual(data["result"]["count"], "2")

    def test_mixed_partition(self):
        data = synthetic_binding()
        data["result"]["classes"] = [1, 2, 1]
        with self.assertRaisesRegex(ValueError, "wrong quotient"):
            audit.check_binding(data)

    def test_duplicate_projection(self):
        data = synthetic_binding()
        data["result"]["right"][1] = 2
        with self.assertRaisesRegex(ValueError, "wrong finite pullback"):
            audit.check_binding(data)

    def test_partial_equalizer(self):
        data = synthetic_binding()
        data["result"]["agreement"].pop()
        with self.assertRaisesRegex(ValueError, "equalizer"):
            audit.check_binding(data)

    def test_different_hypothesis_not_more_support(self):
        data = synthetic_binding()
        signature = data["request"]
        base = deepcopy(signature)
        picked = native.narrow(signature, [1, 2, 3], 1, [1], [[1, 0, 0], [0, 1, 0]])
        self.assertEqual(len(set(picked["left"])), 3)
        self.assertEqual(base, signature)

    def test_minimum_displacement_tie(self):
        groups = [[[0, 0]], [[2, 0]], [[1, 1]], [[1, 3]]]
        with self.assertRaisesRegex(ValueError, "nonunique"):
            pixel.preference(groups, ([1, 1, 2, 3], [2, 3, 1, 1]), [3, 4, 1, 2], 24)

    def test_different_occupancy_and_return(self):
        view = dict(operations=[dict(alternatives="2", blocks=[dict(sources=[1, 2], targets=[1, 2])])])
        goal = dict(start=[1], targets=[1])
        repeated = plans.final_support(view, goal, [1, 1], 100)
        one = plans.final_support(view, goal, [1], 100)
        self.assertEqual((one["yes"], repeated["yes"]), ("1", "2"))

    def test_ambiguity_cutoff_is_pending(self):
        view, q = panel([[2, 3, 4, 1]], [2], [1])
        self.assertEqual(plans.final_support(view, q, [1, 1, 1], 1)["pending"], "1")

    def test_full_pixel_coverage(self):
        model, q = panel([[2, 3, 1, 4], [1, 4, 3, 2]], [1, 4], [2, 3])
        self.assertEqual(plans.graph(model, q), audit.reconstruct(model, q))

    def test_bounded_and_unreachable(self):
        model, q = panel([[2, 1, 4, 3]], [1, 2], [1, 4])
        graph = plans.graph(model, q)
        cap = straight_layers(graph)
        answer, candidates = plans.policy(graph, q, cap)
        self.assertEqual(answer["distance"], -1)
        self.assertFalse(answer["selected"])
        self.assertEqual(candidates[(1,)][0]["reason"], "unreachable_probe")

    def test_holding_blocks_but_release_works(self):
        model, q = panel([[2, 3, 4, 5, 1]], [1, 2], [1, 5])
        graph = plans.graph(model, q)
        cap = straight_layers(graph)
        answer, choices = plans.policy(graph, q, cap)
        self.assertEqual(answer["distance"], 4)
        self.assertEqual(answer["partial"][0]["holding"], -1)
        self.assertIsNone(answer["partial"][1]["holding"])
        result = dict(answer=answer, branches=[dict(keys=list(k), roles=r) for k, r in sorted(choices.items())])
        audit.check_policy(graph, q, result, cap)
        result["branches"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            audit.check_policy(graph, q, result, cap)

    def test_holding_independent_motion(self):
        model, q = panel([[1, 3, 4, 2]], [1, 2], [1, 4])
        g = plans.graph(model, q)
        answer, _ = plans.policy(g, q, straight_layers(g))
        self.assertEqual(answer["partial"][0]["holding"], 2)
        self.assertEqual(answer["partial"][0]["stable"]["at"], 0)

    def test_shared_edges_keep_command_count(self):
        model, q = panel([[2, 3, 1], [2, 3, 1]], [1], [3])
        g = plans.graph(model, q)
        result, _ = plans.policy(g, q, straight_layers(g))
        self.assertEqual(result["count"], "4")
        self.assertEqual(len(result["alternatives"]), 2)


class PublicControls(unittest.TestCase):
    def test_reopen_on_new_membership(self):
        model, _ = panel([[2, 3, 1]], [1], [3])
        twins = dict(exact=model, pooled=model)
        seen = {}
        for step in (1, 2):
            meta = dict(index=step, menu=[1], consecutive=True)
            self.assertEqual([v["first"] for v in plans.openings(meta, twins, seen)], [1, 1])
        model["goals"][0]["start"] = [3]
        self.assertEqual([v["first"] for v in plans.openings(meta, twins, seen)], [2, 2])
        plans.openings(dict(meta, consecutive=False), {"exact": {}, "pooled": {}}, seen)
        self.assertFalse(seen)

    def test_no_motion_invalidates_control(self):
        command = [6, 1, 0]
        archive = {k: (dict(command=command), reply([5, 2, 2, 4])) for k in (1, 2)}
        with self.assertRaisesRegex(ValueError, "negative"):
            pixel.support([command], [[1, 0], [2, 0]], archive, 1, 2, {1: {0}, 2: set()})

    def test_stationary_click_must_be_static(self):
        command = [6, 1, 0]
        archive = {k: (dict(command=command), reply([5, 2, 2, 4])) for k in (1, 2)}
        with self.assertRaisesRegex(ValueError, "trigger moved"):
            pixel.support([command], [[1, 0], [2, 0]], archive, 1, 2, {1: {0}, 2: {2}})

    def test_nonconstant_exterior(self):
        self.assertIsNone(pixel.one_increment([0, 4, 0]))
        self.assertEqual(pixel.one_increment([2, 2, 2]), 2)

    def test_posterior_respects_scope_and_stays_local(self):
        op = dict(blocks=[dict(sources=[1, 2], targets=[1, 2])], alternatives="2", move=[2, 1, 3])
        model = dict(operations=[op])
        post = scores.Posterior(model)
        self.assertEqual(post.observe(1, op, [2, 5, 8], [5, 2, 8])["remaining"], "1")
        self.assertEqual(post.observe(1, op, [5, 2, 8], [2, 5, 7])["remaining"], "0")
        self.assertEqual(scores.Posterior(model).counts, [2])

    def test_untrusted_archive_rejected(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            with records.writer(folder/"one.gz") as emit:
                emit(dict(k=1))
            self.assertEqual(list(records.records(folder/"one.gz")), [dict(k=1)])
            (folder/"sealed.json").write_text('{"registered":"false"}')
            (folder/"registered.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "broken pre-execution"):
                driver.check(SimpleNamespace(signed=folder))

    def test_new_file_exclusive(self):
        with TemporaryDirectory() as name:
            file = Path(name)/"output.gz"
            file.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                with records.writer(file):
                    pass
            self.assertEqual(file.read_bytes(), b"existing")

    def test_ordered_window_perturbation_changes_receipt(self):
        left = playback.Sample(dict(state="NOT_FINISHED"), (2, 1, 1), b"\x02\x04")
        right = playback.Sample(dict(state="NOT_FINISHED"), (2, 1, 1), b"\x03\x04")
        self.assertEqual(left.frames[-1], right.frames[-1])
        self.assertNotEqual(left.signature(), right.signature())

    def test_cut_on_menu_terminal_or_level_change(self):
        h = dict(available_actions=[1, 2], levels_completed=4, state="NOT_FINISHED", full_reset=False)
        self.assertIsNone(driver.stop_reason(h, h))
        self.assertEqual(driver.stop_reason(dict(h, available_actions=[1]), h), "menu")
        self.assertEqual(driver.stop_reason(dict(h, levels_completed=5), h), "level")
        self.assertEqual(driver.stop_reason(dict(h, state="GAME_OVER"), h), "terminal")

    def test_explicit_matching_release(self):
        before = playback.Sample(dict(levels_completed=0), (1, 1, 3), b"\x02\x05\x02")
        after = playback.Sample(dict(levels_completed=1, state="NOT_FINISHED"), (2, 1, 3),
                                b"\x05\x02\x02\x03\x02\x05")
        model = dict(members=[[[0, 0]], [[1, 0]]])
        target = dict(color=2, start=[1], targets=[2], refs=[dict(site=2, pixels=[[2, 0]])])
        frames, actual = scores.observe(target, model, dict(start=before, replies=[after], stop="level"))
        self.assertTrue(actual["goal"])
        self.assertEqual(len(frames[1]), 1)
        self.assertEqual(actual["progress"], 1)

    def test_gate_src_pinned(self):
        files = gate.files()
        self.assertIn("v21_control_cap_checks.py", files)
        self.assertEqual(set(map(len, files.values())), {64})


if __name__ == "__main__":
    unittest.main()
