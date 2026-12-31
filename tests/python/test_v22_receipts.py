from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v22_receipts import Receipts, aggregate, position_feedback, position_recovery, prediction, ratios, route_contrast, window_edges
from scripts.v22_timing import ARBITRATION_PHASES, METRICS, design_cost, distribution, measure


def interval(seq, start, duration, stage="ready", command="a", generation="first"):
    return dict(sequence=seq, monotonic_ns=start, previous_ns=duration, stage=stage, command=command,
                generation=generation, counters={}, reuse={})


class ReceiptTests(unittest.TestCase):
    def test_factor_version_reaches_step_check_as_presence_only(self):
        from types import SimpleNamespace

        event = dict(event_id="e1", action=dict(id=1))
        data = dict(game_id="case", state="NOT_FINISHED", levels_completed=0, win_levels=1, full_reset=False,
                    available_actions=[1], frame=[[[0]]], action_input=dict(id=1, data={}))
        for version in (None, *range(9)):
            with self.subTest(version=version):
                ledger = Receipts()
                reader = None if version is None else SimpleNamespace(factor_protocol=version)
                ledger.route_review.experiments = reader
                # Later factor replay still needs the exact signed protocol.
                with patch("scripts.v22_receipts.v22_step_contract.verify", side_effect=StopIteration) as handoff:
                    with self.assertRaises(StopIteration):
                        ledger(event, {}, {}, data, data)
                self.assertIs(handoff.call_args.kwargs["factors"], bool(version))
                self.assertIs(handoff.call_args.kwargs["experiments"], version is not None)
                if reader:
                    self.assertEqual(reader.factor_protocol, version)

    def test_reader_commitment_covers_five_ordered_original_files(self):
        from hashlib import sha256
        from tempfile import TemporaryDirectory

        from scripts.v22_operational import digest
        from scripts.v22_receipts import receipt_evidence, save_read_evidence

        with TemporaryDirectory() as folder:
            root = Path(folder)
            names = ("steps.json", "uses.json", "deletions.json", "law_history.json", "handoffs.json")
            file = root/"sample.json"
            save_read_evidence(file, {"反例": 1, "reads": ["b", "a"]})
            original = file.read_bytes()
            save_read_evidence(file, {"reads": ["b", "a"], "反例": 1})
            self.assertEqual(original, file.read_bytes())
            save_read_evidence(file, {"reads": ["a", "b"], "反例": 1})
            self.assertNotEqual(original, file.read_bytes())
            parts = []
            for i, name in enumerate(names):
                data = json.dumps([i]).encode()
                (root/name).write_bytes(data)
                parts.append([name, sha256(data).hexdigest()])
            expected = receipt_evidence(root)
            self.assertEqual(expected, digest(parts))
            self.assertNotEqual(expected, digest(parts[::-1]))
            for name in names:
                source = root/name
                data = source.read_bytes()
                source.write_bytes(data+b" ")
                self.assertNotEqual(expected, receipt_evidence(root))
                source.unlink()
                self.assertRaises(FileNotFoundError, receipt_evidence, root)
                source.write_bytes(data)
            self.assertEqual(expected, receipt_evidence(root))

    def test_position_provenance(self):
        fixture = Path(__file__).resolve().parents[1]/"fixtures/v22_position_recovery.json"
        case = json.loads(fixture.read_bytes())
        checked = position_recovery(**case)
        self.assertEqual((checked["scopes"], checked["visits"], len(checked["questions"])), (1, 72, 1))
        self.assertTrue(checked["chosen"])
        self.assertFalse(checked["control"])
        prior, previous, cmd = case["prior"], case["previous"], checked["selected"]["action"]
        self.assertIsNone(position_feedback(checked, prior, previous, dict(cmd, x=0), None))
        self.assertIsNone(position_feedback(checked, prior, previous, cmd, None)["changed"])
        seen = deepcopy(prior["frame"][-1])
        self.assertFalse(position_feedback(checked, prior, previous, cmd, seen)["changed"])
        seen[3][4] = 0
        self.assertTrue(position_feedback(checked, prior, previous, cmd, seen)["changed"])
        self.assertEqual(checked["reused"], [])
        # The position question was issued in another prefix, with an independently known effect.
        active = deepcopy(case)
        source = active["sources"]["2"]
        source["position"] = dict(scope=checked["selected"]["scope"], offset=[-4, -2], question="old", changed=False)
        reuse = position_recovery(**active)["reused"]
        self.assertEqual([(i["event"], i["question"], i["changed"]) for i in reuse], [("2", "old", False)])
        source["position"]["changed"] = True
        with self.assertRaises(ValueError):
            position_recovery(**active)
        for part in ("removed", "altered", "boundary", "missing", "scope", "roots", "visits",
                     "binding", "action", "chosen", "control", "competitor", "lock", "no_trace", "question"):
            trial = deepcopy(case)
            decision = trial["decision"]
            trace = decision["position_recovery"]
            review = trace["reviews"][0]
            agenda = decision["task_arbitration"]
            proposal = agenda["candidates"][0]
            report = decision["operational_domain"]
            if part == "removed":
                del report["events"][2]
            elif part == "altered":
                trial["sources"]["2"]["prior"]["state"] = "WIN"
            elif part == "boundary":
                trial["sources"]["2"]["prior"]["levels_completed"] += 1
            elif part == "missing":
                del trial["sources"]["2"]
            elif part == "scope":
                review["scope"]["history"] = [7]
            elif part == "roots":
                review["reads"].pop()
            elif part == "visits":
                review["evaluated"] -= 1
            elif part == "binding":
                proposal["subject"][1][1] += 1
            elif part == "action":
                proposal["action"]["x"] -= 1
            elif part == "chosen":
                agenda["choice"]["question"] = "unrelated"
            elif part == "control":
                proposal["control"] = True
            elif part == "competitor":
                report["offers"].append(dict(command=[6, 1, 1], admitted=True))
            elif part == "lock":
                report["stamp"]["locked"] = True
            elif part == "no_trace":
                del decision["position_recovery"]
            else:
                agenda["choice"]["question"] = proposal["question"] = "other"
            with self.subTest(part=part), self.assertRaises(ValueError):
                position_recovery(**trial)

    def test_timing_distributions_and_open_tail(self):
        self.assertIsNone(distribution([]))
        times = distribution([n*10**6 for n in range(1, 21)])
        self.assertEqual((times["p95_ms"], times["median_ms"], times["max_ms"]), (19, 10.5, 20))
        events = [interval(1, 100, None), interval(2, 200, 100, "programs", "b"),
                  interval(3, 400, 200, "programs", "b"), interval(1, 20, None, generation="resumed")]
        spans, tails = measure(events)
        self.assertEqual([r["command"] for r in spans], ["a", "b"])
        self.assertEqual(sum(r["elapsed_ns"] for r in spans), 300)
        self.assertEqual(len(tails), 2)
        for key, value in (("sequence", 4), ("previous_ns", 199), ("generation", "other"),
                           ("monotonic_ns", 100), ("settlement", {"phases": [], "start_ns": 200})):
            mutated = deepcopy(events)
            mutated[2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                measure(mutated)

    def test_arbitration_intervals(self):
        n = len(ARBITRATION_PHASES)
        phases = [dict(phase=name, end_ns=101+i, **dict.fromkeys(METRICS, 1))
                  for i, name in enumerate(ARBITRATION_PHASES)]
        events = [dict(interval(1, 100, None, "arbitration"), arbitration_version=1),
                  dict(interval(2, 100+n, n, "prediction"), arbitration=dict(complete=True, start_ns=100, phases=phases))]
        self.assertEqual(measure(events)[0][0]["arbitration"]["phases"], phases)
        for key, value in (("phase", "unknown"), ("end_ns", 0), ("wall_ns", True), ("compile_ns", -1)):
            mutated = deepcopy(events)
            mutated[1]["arbitration"]["phases"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                measure(mutated)
        for index, key in ((1, "arbitration"), (0, "arbitration_version")):
            mutated = deepcopy(events)
            mutated[index].pop(key)
            with self.assertRaises(ValueError):
                measure(mutated)
        events[1]["arbitration"]["phases"].pop()
        with self.assertRaises(ValueError):
            measure(events)
        events[1].update(stage="closed", monotonic_ns=99+n, previous_ns=n-1)
        events[1]["arbitration"]["complete"] = False
        self.assertFalse(measure(events)[0][0]["arbitration"]["complete"])

    def test_separate_batch_costs(self):
        counts = dict(calls=2, design_reports=1, designs=8, distinct_designs=7, draws=24,
                      requested_draws=192, requested_outcomes=768, batch_groups=1, design_bindings=384,
                      evaluated_masses=310, circuit_calls=48, draw_updates=24)
        row = dict(operation="query_circuit", counts=counts)
        result = design_cost([row, row])
        self.assertEqual((result["query_calls"], result["other_or_unmeasured"], result["designs"]), (4, 2, 16))
        for item in (dict(row, operation="solve"), dict(row, counts=dict(counts, batch_groups=8)),
                     dict(row, counts=dict(counts, draws=True)), dict(row, counts=dict(counts, invalid_design_reports=1)),
                     dict(row, counts=dict(calls=1, draws=1)), dict(row, counts=dict(calls=True)),
                     dict(row, operation="solve", counts=dict(calls=1, draws=0)),
                     dict(row, counts=dict(counts, evaluated_masses=400))):
            with self.assertRaises(ValueError):
                design_cost([item])

    def test_frozen_physical_work_is_separate_from_logical_designs(self):
        mass = dict(calls=1, mass_reports=1, mass_calls=2, mass_blocks=1, mass_values=4, mass_padding=125)
        batch = dict(mass, design_reports=1, designs=2, distinct_designs=2, draws=1, requested_draws=2,
                     requested_outcomes=4, batch_groups=1, design_bindings=4, evaluated_masses=4,
                     circuit_calls=2, draw_updates=1)

        def read(counts, operation="query_circuit"):
            return design_cost([dict(operation=operation, counts=counts)])

        self.assertEqual((read(mass)["batched"], read(batch)["batched"]), (0, 1))
        self.assertEqual(read(batch)["mass_padding"], 125)
        for wrong in (dict(mass, mass_padding=124), dict(mass, mass_values=True),
                      dict(mass, mass_reports=2), dict(mass, mass_blocks=-1), dict(mass, mass_reports=0),
                      dict(batch, circuit_calls=1), dict(batch, evaluated_masses=3)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                read(wrong)
        for field in mass.keys() - {"calls"}:
            with self.subTest(field=field), self.assertRaises(ValueError):
                read({k: v for k, v in mass.items() if k != field})
        with self.assertRaises(ValueError):
            read(mass, "solve")

    def test_empty_change_with_ordered_restoration(self):
        initial = dict(frame=[[[0, 1]]])
        current = dict(frame=[[[0, 1]], [[2, 1]], [[0, 1]]])
        truth, windows, restored = window_edges(initial, current)
        self.assertEqual((truth, windows, restored), (set(), [0, 1, 1], 1))
        ticket = dict(forecast=dict(edits=[[0, 0, 0, 0, 2]]), generation={})
        diff, counts = prediction(ticket, truth)
        self.assertEqual(sum(map(len, diff.values())), 0)
        self.assertEqual(counts["false_empty"], 1)
        self.assertEqual(ratios(counts)["false_alarm"], 1)
        self.assertIsNone(ratios(counts)["recall"])

    def test_multiple_paid_suppliers_keep_one_original_primary(self):
        action = dict(id=6, x=0, y=0)
        event = dict(event_id="paid", before_ref="p", command_ref="c", action=action,
                     dispatch=dict(decision_sha256="decision"))
        data = dict(game_id="blind", levels_completed=0, win_levels=1, state="NOT_FINISHED", full_reset=False,
                    frame=[[[0, 0]]], available_actions=[6], action_input=dict(id=6, data={}))
        offers = [dict(supplier=i, program=1, command=[6, 0, 0], origin=[i, 0], basis=[],
                       admitted=True, group=1, question=str(i))
                  for i in range(2)]
        program = dict(axes=["command"], version="shared", alternatives=[], atoms=[], pattern=[[0, 0, 0]], deletions=[])
        claims = [dict(supplier=i, kind="operational", slot=i+1, targets=[[i, 0, 0, 1]], question=str(i),
                       experiment="contrast", positive=[], negative=[], opponent=None) for i in range(2)]
        report = dict(offers=offers, events=[], programs=[program])
        proof = dict(primary=1, claims=claims)
        menu = dict(command=[6, 0, 0], actions=[dict(id=6, ready=1, offered=1, legal=2, selected=1)])
        decision = dict(operational_domain=report, action_opportunities=menu, task_arbitration=dict(
            choice=dict(source="operational")), adjacent_effect=dict(operational=proof))
        outcomes = [dict(supplier=i, hit=i == 1, changed=i == 1, observed=[i]) for i in range(2)]
        check = dict(adjacent_effect=dict(operational=outcomes))
        with patch("scripts.v22_receipts.make_pairs", return_value=[]), patch(
                "scripts.v22_receipts.classify", return_value="terminal"), patch(
                "scripts.v22_receipts.deletion_evidence", return_value=dict(witnesses=[])) as deletion:
            ledger = Receipts(strict_regions=False, strict_projection=False, strict_availability=False)
            ledger(event, decision, check, data, data)
            self.assertEqual([u["primary"] for u in ledger.uses], [False, True])
            self.assertEqual(ledger.by_action[6]["object_primary"], 1)
            self.assertEqual(ledger.by_action[6]["object_paid"], 2)
            self.assertEqual(deletion.call_count, 1)
            proof["primary"] = 3
            with self.assertRaises(ValueError):
                Receipts(strict_regions=False, strict_projection=False, strict_availability=False)(event, decision, check, data, data)

    def test_unknown_source_removal_credit(self):
        arb = dict(source_replay=dict(contrasts=[
            dict(source="operational", late=None, replay=dict(choice=None), changed_command=None)]))
        self.assertIsNone(route_contrast(arb, [1, -1, -1])["early"])
        arb["source_replay"]["contrasts"][0]["changed_command"] = True
        with self.assertRaises(ValueError):
            route_contrast(arb, [1, -1, -1])

    def test_action_and_game_denominators(self):
        def game(name, **scores):
            return dict(game=name, partial=False, counts=Counter(scores), rates=ratios(scores), actions=7,
                        peak=0, by_action={a: dict(counts=Counter(issued=1)) for a in range(1, 8)},
                        consumption=0, plans=0)
        rows = [game("a", hits=1, predicted=1), game("b", hits=0, predicted=5), game("c")]
        report = aggregate(rows)
        self.assertEqual(report["rates"]["precision"], 1/6)
        self.assertEqual(report["game_means"]["precision"], dict(games=2, mean=0.5))
        self.assertEqual(report["by_action"][5]["issued"], 3)
        with self.assertRaises(ValueError):
            aggregate(rows+rows[:1])
        rows[-1]["partial"] = True
        with self.assertRaises(ValueError):
            aggregate(rows)
