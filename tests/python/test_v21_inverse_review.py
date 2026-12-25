"""Finite regression oracles for the offline inverse review. These tests never launch a game."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import combinations
import unittest

from tests.bench.v21_inverse_review import (
    check_distances, count_paths, encode, forward, freeze, model, optimal, projections, witnesses,
)
from tests.bench.v21_inverse_review_audit import Histories, Ledger, occupancy, score_writes
from tests.bench.v21_inverse_review_run import digest, verify_files
from tests.bench.v21_inverse_review_hold import concepts, hold_distances, interventions, refine
from tests.bench.v21_inverse_review_production import phase_check, selected_screen, validate_policy, validate_stage
from tests.bench.v21_inverse_review_withdraw import edits, recompute


def fixture():
    return dict(question=dict(targets=[3, 4], color=11, start=[1, 2]),
                report=dict(projection=dict(required=[], unknown=[])),
                sites=[[x, 0] for x in range(4)],
                members=[[[x, 0], [x, 1]] for x in range(4)],
                bindings=[[1, -1, -1], [6, 3, 1]], menu=[1, 6], moves=[[2, 3, 4, 1], [1, 3, 2, 4]],
                extent=[2, 4], reference=[11, 11, 11, 11, 4, 4, 7, 7])


def triangle():
    graph = dict(states=[[0], [1], [2]], table=[[1], [2], [0]], subsets=[[2]], moves=[[1, 2, 0]], targets=[2])
    layers = [dict(name=name, queries=3, distances=[2, 1, 0]) for name in ("joint", "reach")]
    layers.append(dict(name="keep", queries=1, distances=[-1, -1, 0]))
    return dict(graph=graph, cap=dict(joint=[2], layers=layers))


class CommonOperator(unittest.TestCase):
    def test_purpose_projection_recovers_every_member_from_the_original(self):
        stage = fixture()
        graph = model(stage, 6)
        first, second = freeze(graph, stage, 0, [0, 0])
        self.assertEqual(first["values"], [7, 7, 11, 11, 11, 11, 4, 4])
        self.assertEqual(second, dict(command=[1, -1, -1], state=5, values=[4, 4, 7, 7, 11, 11, 11, 11]))
        self.assertEqual(graph["states"], [list(s) for s in combinations(range(4), 2)])
        self.assertEqual(stage, fixture())

    def test_bad_map_or_incomplete_projection_is_never_silently_accepted(self):
        for change in (lambda f: f["moves"][0].__setitem__(0, 1),
                       lambda f: f["report"]["projection"]["required"].append(3),
                       lambda f: f["report"]["projection"]["unknown"].append(0),
                       lambda f: f["members"][0].pop(),
                       lambda f: f["members"][0].append([1, 0]),
                       lambda f: f["bindings"][1].__setitem__(1, 64)):
            case = fixture()
            change(case)
            with self.assertRaises(ValueError):
                model(case, 6)
        with self.assertRaisesRegex(ValueError, "budget"):
            model(fixture(), 5)

    def test_distinguish_earliest_recovery_and_first_touch_lock(self):
        table = [[1, 2], [1, 4], [3, 2], [6, 3], [5, 4], [6, 5], [6, 6]]
        partial, goal = {1, 3, 6}, {6}
        self.assertEqual(forward(table, 0, partial), 1)
        self.assertEqual(forward(table, 1, goal, allowed=partial), -1)
        self.assertEqual(1+forward(table, 1, goal), 4)
        self.assertEqual(forward(table, 0, goal, sticky=partial), 3)

    def test_command_identity_and_distinct_first_states_survive_merging(self):
        table = [[1, 1, 2], [3, 1, 1], [2, 3, 3], [3, 3, 3]]
        steps = [2, 1, 1, 0]
        self.assertEqual(list(optimal(table, steps, 0)), [(0, 0), (1, 0), (2, 1), (2, 2)])
        self.assertEqual(count_paths(table, steps), [4, 1, 2, 1])
        self.assertEqual(witnesses(table, [1, 0, 0, -1], 0), {1: (0,), 2: (2,)})

    def test_projected_reads_reject_an_equalizer_with_the_right_size_but_wrong_members(self):
        graph = dict(triangle()["graph"], cells=[[[i, 0]] for i in range(3)])
        wire = ("native 4\njoint_ids 0 3\ninverse 0 1 2\ninverse 1 1 1\n"
                "inverse 2 1 3\njoint 3 2 1 0\n")
        _, joint, _, proof = projections(graph, wire)
        self.assertEqual((joint, proof["inverse_members"]), ([2], 3))
        with self.assertRaisesRegex(ValueError, "equalizer"):
            projections(graph, wire.replace("inverse 0 1 2", "inverse 0 1 3"))
        with self.assertRaisesRegex(ValueError, "commute"):
            projections(dict(graph, table=[[2], [1], [0]]), wire)

    def test_phase_is_independent_of_numbering_but_not_direction(self):
        graph = triangle()["graph"]
        self.assertEqual(phase_check(graph, 0, 2), dict(period=3, steps=2, numberings=6))
        with self.assertRaises(ValueError):
            phase_check(graph, 0, 1)
        with self.assertRaises(ValueError):
            phase_check(dict(graph, moves=[[0, 2, 1]]), 0, 2)

    def test_each_layer_counts_out_of_scope_and_checks_native_query_total(self):
        record = triangle()
        stats = check_distances(**record)
        self.assertEqual((stats["checked"], stats["unreachable"], stats["equalizers"]), (9, 2, 7))
        for change in (lambda c: c["layers"][2]["distances"].__setitem__(0, 0),
                       lambda c: c["layers"][0].update(queries=2), lambda c: c["joint"].clear()):
            fake = deepcopy(record)
            change(fake["cap"])
            with self.assertRaises(ValueError):
                check_distances(**fake)


class Holding(unittest.TestCase):
    def test_minimal_generators_have_negative_witnesses(self):
        properties = {0: {"A", "B", "C"}, 1: {"A", "B", "C", "D"}, 2: {"A"}, 3: {"B", "C"}}
        answer = concepts(properties, {0, 1})
        self.assertEqual(answer["minimal_generators"], [["A", "B"], ["A", "C"]])
        self.assertEqual(answer["deletion_witnesses"]["A+B"], {"A": 3, "B": 2})
        for positives in (set(), {0}, {0, 1, 8}):
            with self.assertRaises(ValueError):
                concepts(properties, positives)

    def test_unknown_propagates_to_predecessors_only_and_retracts_known_support(self):
        table = {1: [0, 2], 2: [1, -2], 3: [0, -1]}
        attrs = {(s, k): [k == 0, True, True, False] for s in table for k in range(2)}
        summary = recompute(table, attrs)
        self.assertEqual(summary[:3], ([1, 2, 1], [1, 1, 1], [1, 2]))
        self.assertEqual(summary[5:], (2, 1, [1, 2, 2, 0], [3, 6, 6, 0], "closed"))
        # Even an observed path does not turn a partially unknown row into a measured class.
        table[2][1] = -1
        self.assertEqual(recompute(table, attrs)[5:7], (6, 3))
        copy = deepcopy(table)
        for i, (source, key, target) in enumerate(edits(table), 1):
            copy[source][key] = target
            if i % 12 == 6:
                self.assertEqual(recompute(copy, attrs)[-1], "no_positive")
            if i % 12 == 0:
                self.assertEqual(copy, table)

    def test_refinement_preserves_order_with_equal_distances_and_a_cycle(self):
        edges = {1: ["lost", 1], 2: [2, "lost"], 3: [3, "lost"], 4: [5, 2], 5: ["complete", 1]}
        distances, predecessors = hold_distances(edges)
        answer = refine(edges, distances, predecessors)
        self.assertEqual(distances, {1: -1, 2: -1, 3: -1, 4: 2, 5: 1})
        self.assertEqual((answer["ability_classes"], answer["distance_classes"]), (2, 3))
        self.assertEqual([c["members"] for c in answer["quotient"]], [[1], [2, 3], [4], [5]])
        with self.assertRaises(ValueError):
            hold_distances({1: [2]})

    def test_no_missing_or_duplicate_intervention_as_evidence(self):
        graph = model(fixture(), 6)
        probe = dict(source=1, key=0, after=[4], attrs=[False, True, False, True])
        for rows in ([probe], [probe, probe], []):
            with self.assertRaisesRegex(ValueError, "intervention"):
                interventions(graph, [], rows)

    def test_policy_relabels_by_exact_fibres_including_indistinguishable_swaps(self):
        graph = dict(states=[[0, 1], [0, 2], [1, 2]], moves=[[0, 2, 1], [2, 1, 0]], targets=[0, 1])
        layers = [None, None, dict(distances=[0, 1, -1]), None, dict(distances=[0, -1, 1])]
        examples, fields = [], []
        for source in (1, 2):
            for key in (0, 1):
                advance = source == key+1
                examples.append(dict(source=source, key=key, trial=len(examples), after=[0 if advance else source],
                                     completed=advance, advances=advance, attrs=[advance, True, True, advance],
                                     remaining=1))
                fields.append(dict(fixed=advance, other=True, covered=True, changed=advance, exchange=not advance))
        summary = interventions(graph, layers, examples)
        self.assertEqual((summary["inferred_exchanges"], summary["alternatives"]), (2, []))
        concepts = dict(status="closed", examples=4, positive=2, unknown=0, extraneous=0,
                        closure=["fixed", "other", "covered", "changed"], support=[2, 4, 4, 2],
                        generators=[dict(reads=[k], witnesses=[2]) for k in ("fixed", "changed")])
        policy = dict(scope="bound_model", domain=2, reachable=2, reach_classes=1, distance_classes=1,
                      exchanges=2, concepts=concepts, partition=dict(labels=[2, 1], rounds=[1, 2],
                                                                  quotient=[[1, 0], [0, 2]]))
        live = dict(policy=policy, policy_states=[[1, 3], [2, 3]], policy_attributes=fields)
        self.assertEqual(validate_policy(live, graph, summary, examples)["attributes_checked"], 4)
        for change in (lambda r: r["policy"]["partition"].update(labels=[1, 1]),
                       lambda r: r["policy"]["partition"]["quotient"][0].reverse(),
                       lambda r: r["policy"]["concepts"]["generators"][0].update(witnesses=[1]),
                       lambda r: r["policy_states"].reverse(),
                       lambda r: r["policy_attributes"][0].update(covered=False)):
            case = deepcopy(live)
            change(case)
            with self.assertRaises(ValueError):
                validate_policy(case, graph, summary, examples)

    def test_missing_or_relabelled_pixel_is_a_failed_reading(self):
        graph = model(fixture(), 6)
        ids = {tuple(s): i for i, s in enumerate(graph["states"])}
        self.assertEqual(occupancy(graph, ids, [[11, 11, 5, 7]]*2)[0], 0)
        for image in ([[11, 11, 5, 7], [11, 5, 5, 7]], [[11, 5, 5, 7]]*2):
            with self.assertRaises(ValueError):
                occupancy(graph, ids, image)


class Correspondence(unittest.TestCase):
    def test_cumulative_production_writes_require_the_original_binding(self):
        stage = fixture()
        graph = model(stage, 6)
        values = [7, 11, 11, 4]
        edits = [[x, y, v, values[x]] for x, v in enumerate((11, 11, 4, 7)) for y in (0, 1) if v != values[x]]
        stage.update(trace=[[2, 3]], steps=[dict(command=[1, -1, -1], source=[4, 1, 2, 3],
                                               values=values, writes=edits)])
        samples = [(None, [[values, values]])]
        trial = dict(path=[0], ids=[0], chain=[0, 3])
        self.assertEqual(selected_screen(stage, graph, trial, samples)[0]["hits"], 6)
        for change in (lambda s: s["steps"][0]["writes"].append(edits[0]),
                       lambda s: s["steps"][0].update(source=[1, 2, 3, 4]),
                       lambda s: s.update(trace=[[3, 4]])):
            copy = deepcopy(stage)
            change(copy)
            with self.assertRaises(ValueError):
                selected_screen(copy, graph, trial, samples)

    def test_member_hit_may_leave_unclaimed_screen_writes(self):
        tally = Counter()
        self.assertEqual(score_writes(tally, [1, 2], [2, 1], [2, 1], 4), (True, False))
        self.assertEqual((tally["outside"], tally["hits"], tally["writes"]), (2, 2, 2))
        self.assertEqual(score_writes(tally, [2, 1], [3, 1], [2, 3], 1), (False, False))
        self.assertEqual((tally["hits"], tally["writes"], tally["member_edits"]), (2, 3, 3))
        self.assertEqual(score_writes(tally, [2], [2], [2], 0), (True, True))
        self.assertEqual((tally["empty_member"], tally["exact_nonempty_member"]), (1, 1))

    def test_same_public_history_does_not_create_an_independent_repetition(self):
        readings = Histories()
        screens = [[i] for i in range(5)]
        result = (2, 0, "NOT_FINISHED", (1,), 1)
        for i in range(3):
            readings.add("room", (1, 0), 1, [0], 1, [1, 2], [2, 1], result, i)
        readings.add("room", (1, 0), 1, [2], 3, [1, 3], [3, 1], result, 3)
        stats = readings.report(screens)["room"]
        self.assertEqual((stats["occurrences"], stats["distinct_prefix_actions"], stats["edges"]), (4, 2, 1))
        self.assertEqual(stats["different_source_members"], 1)
        readings.add("room", (1, 0), 1, [3], 4, [1, 4], [4, 1], (3, *result[1:]), 4)
        with self.assertRaisesRegex(ValueError, "inconsistent public outcome"):
            readings.report(screens)

    def test_archived_checksum_requires_a_complete_ledger(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root/"sdk.jsonl.gz"
            ledger.write_bytes(b"test")
            (root/"SHA256SUMS").write_text(f"{digest(ledger)}  {ledger.name}\n")
            verify_files(root)
            ledger.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "damaged"):
                verify_files(root)
            ledger.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                verify_files(root)

    def test_unknown_sample_cannot_substitute_for_a_dispatch_receipt_pair(self):
        cmd = [6, 2, 1]
        stream = BytesIO(encode(dict(kind="dispatch", time_ns=1, command=cmd))+b"\n"
                         +encode(dict(kind="receipt", time_ns=2, sample=0))+b"\n")
        with self.assertRaisesRegex(ValueError, "invalid receipt"):
            Ledger(stream).receipt(cmd)

    def test_all_julia_edges_counts_and_held_domains_checked(self):
        record = triangle()
        stats = dict(start=0, minimum=2, targets=[dict(first=2, earliest_stable=2, stable={"2": 1})])
        live = dict(start=[1], targets=[3], moves=[[2, 3, 1]], count="1", baseline=[1, 1],
                    joint=[dict(state=[i], distance=3-i, count="1", edges=[[1, [i+1]]] if i != 3 else [])
                           for i in (1, 2, 3)],
                    partial=[dict(role=1, site=3, first=2, holding=[dict(state=[3], distance=0)],
                                  reach=[dict(state=[i], distance=3-i) for i in (1, 2, 3)],
                                  stable=dict(at=2, count="1", path=[1, 1], state=[3], remaining=0))])
        result = validate_stage(record, live, [1, 1], stats)
        self.assertEqual((result["counts"], result["edges"], result["holding_checked"]), (3, 2, 3))
        for change in (lambda x: x["joint"][0]["edges"].clear(), lambda x: x["joint"][1].update(count="2"),
                       lambda x: x["joint"][0].update(state=[2]), lambda x: x["joint"].pop(),
                       lambda x: x["partial"][0]["stable"].update(at=1),
                       lambda x: x["partial"][0]["stable"].update(path=[0, 1]),
                       lambda x: x["partial"][0]["holding"].append(dict(state=[1], distance=2))):
            case = deepcopy(live)
            change(case)
            with self.assertRaises(ValueError):
                validate_stage(record, case, [1, 1], stats)
