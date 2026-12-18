from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_spatial_probe, semantic_digest
from scripts.v21_phase_occupation import occupation
from tests.bench.v14_computation_process import frame_identity


class TimeCoverageTest(unittest.TestCase):
    def test_ordered_probe_rejects_bridging_a_missing_middle(self):
        # The frozen pre-action translation identifies the role. Only the
        # intervening observation is missing in the next three-phase answer.
        action = {"id": 5}
        prior = dict(game_id="game", guid="session", state="NOT_FINISHED", levels_completed=0,
                     available_actions=[5], frame=[[[0, 2, 3, 0, 0, 0, 0]]])
        source = dict(prior, frame=[[[2, 3, 0, 0, 0, 0, 0]]], available_actions=[1, 5])
        response = dict(prior, full_reset=False, frame=[
            [[0, 0, 2, 3, 0, 0, 0]], [[0] * 7], [[0, 0, 0, 2, 3, 0, 0]]])
        start = dict(sequence=1, action={"id": 0}, before_ref=None)
        prev = dict(sequence=2, action={"id": 1}, before_ref="start")
        event = dict(sequence=3, event_id="end", before_ref="prev", action=action)
        receipts = {"start": (start, source), "prev": (prev, prior)}
        role = [[0, 0, 2], [1, 0, 3]]
        context = semantic_digest([0, *frame_identity(prior["frame"][-1]), [5], [1, -1, -1]])
        scope = semantic_digest([context, role, []])
        subject = ["test_unbound_spatial_action", [1, 0], scope]
        question = semantic_digest(["spatial", [*subject, [5, -1, -1]]])

        def binding(x):
            return dict(point=[x, 0], orientation=1)

        query = dict(before_ref="prev", scope=scope, action=action, reads=["start", "prev"],
                     role=role, orientations=[], binding=binding(1), occupation_version=2)
        contract = dict(question=question, before_ref="prev", action=action, queries=[], source="spatial",
                        reason=subject[0], subject=subject, spatial_probe=query)
        phases = [dict(phase=0, status="observed", binding=binding(2)),
                  dict(phase=1, status="unbound", binding=None),
                  dict(phase=2, status="observed", binding=binding(3))]
        domain = semantic_digest(["prev", scope, action])
        required = dict(scope=domain, clock="response", unit="phase", start=0, finish=2,
                        start_order=0, finish_order=0, start_closed=True, finish_closed=True)
        timing = dict(status="unknown", required=required, available=dict(required, finish=0),
                      missing=[1], failed=[], margin_lower=None)
        observed = dict(boundary="continuous", first_landing=[2, 0], final=binding(3), phases=phases,
                        occupation=dict(origin=[1, 0, 2, 0], sequence=[[2, 0, 3, 0], None, [3, 0, 4, 0]],
                                        status="no_interval", missing=[1], references=[], timing=timing))
        prediction = dict(predicted_values={"question-" + question: contract}, event_reads=query["reads"])

        def read(record):
            return checked_spatial_probe(contract, dict(contract, observed=record), {}, prediction,
                                         event, prior, response, receipts.__getitem__)

        self.assertEqual(read(observed), ("pending", "spatial_window_unresolved"))
        for forged in (dict(missing=[]), dict(available=required), dict(status="covered"), dict(margin_lower=0),
                       dict(required=dict(required, finish_closed=False)),
                       dict(required=dict(required, clock="command_boundary"))):
            altered = deepcopy(observed)
            altered["occupation"]["timing"].update(forged)
            with self.assertRaisesRegex(ValueError, "raw ordered frames"):
                read(altered)
        query["occupation_version"] = True
        with self.assertRaisesRegex(ValueError, "occupation contract"):
            read(observed)
        query["occupation_version"] = 1
        del observed["occupation"]["timing"]
        self.assertEqual(read(observed), ("resolved", "spatial_transport_observed"))

    def test_reference_passage_and_gaps(self):
        def frame(point):
            pixels = [[0] * 12 for _ in range(8)]
            for y in range(3, 6):
                pixels[y][5] = 3
            if point is not None:
                x, y = point
                pixels[y][x:x + 2] = [2, 2]
            return pixels

        def binding(point):
            return None if point is None else dict(point=list(point), orientation=1)

        start, crossing, exit_point = (1, 4), (4, 1), (8, 4)
        query = dict(role=[[0, 0, 2], [1, 0, 2]], orientations=[], binding=binding(start),
                     before_ref="before", scope="query", action={"id": 1}, occupation_version=2)

        def check(path, reverse=False):
            phases = [dict(phase=i, binding=binding(p)) for i, p in enumerate(path)]
            result = occupation(query, frame(start), list(map(frame, path)),
                                phases[::-1] if reverse else phases, "continuous")
            return result["references"][0]["time_coverage"]

        measured = check([crossing, exit_point, exit_point])
        self.assertEqual((measured["status"], measured["margin_lower"]), ("covered", 1))
        self.assertEqual(measured["required"]["finish"], 1)
        self.assertEqual(check([exit_point]), dict(status="unknown", reason="unsampled"))
        self.assertEqual(check([crossing, None, exit_point])["reason"], "missing_binding")
        segmented = check([crossing, exit_point, crossing, exit_point])
        self.assertEqual((segmented["status"], segmented["failed"]), ("refuted", [1]))
        with self.assertRaisesRegex(ValueError, "reordered"):
            check([crossing, exit_point], reverse=True)
