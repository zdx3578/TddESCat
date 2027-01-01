from pathlib import Path
import gzip
import json
import os
import tempfile
import unittest

from tests.bench import v22_whole_live as v


class Sample:
    def call(self, game, issue):
        c, x, y = issue.command
        frame = [[0] * 64 for _ in range(64)]
        frames = []
        if c:
            for t in range(4):
                for i, n in enumerate((3, 5, 6, 9, 10, 12)):
                    if (n >> t) & 1:
                        frame[0][i] ^= 1
                frames.append([row.copy() for row in frame])
        return dict(
            state="NOT_FINISHED",
            levels_completed=0,
            win_levels=1,
            full_reset=not c,
            available_actions=[1],
            frame=frames or [frame],
            action_input=dict(id=c, data={}),
        )


class MovingInput(Sample):
    def call(self, game, issue):
        # A distinct input outside the commissioned roles. Its edit mask
        # duplicates a prior generator, never adding a new observation.
        answer = super().call(game, issue)
        if issue.command[0]:
            for t, frame in enumerate(answer["frame"]):
                frame[-1][-1] = 8 if t == 0 else issue.step
                if issue.step == 2:
                    frame[0][3] = 0
        return answer


class Menu(Sample):
    def call(self, game, issue):
        answer = super().call(game, issue)
        answer["available_actions"] = [6, 7]
        if issue.command[0] == 6:
            answer["action_input"]["data"] = {
                "x": issue.command[1],
                "y": issue.command[2],
            }
        return answer


class WholePublic(unittest.TestCase):
    def test_pairing_only_compares_the_same_domain(self):
        result = v.paired_effect(
            dict(
                first=dict(correct=2, bool_correct=1),
                second={},
                third=dict(bool_correct=2),
            )
        )
        self.assertEqual(result["net"], -1)
        self.assertEqual(result["except_best"], -2)
        self.assertEqual(result["contributing"], 2)

    def test_three_levels_of_evidence(self):
        trial = dict(
            paths=[[1, 2], [1, 3]],
            stage="new",
            column=1,
            substituted_position=1,
            abstracted=[True, True, True],
            predicted=[True, True, False],
        )
        admission = dict(ranked=True, served=True, changed=False, changed_question=True)
        order = dict(whole_trial=trial, whole_admission=admission)
        receipt = dict(
            status="supported",
            gain=1,
            actual=[True, True, False],
            failure=None,
            substitutions=[dict(position=1, status="differs", views=[[], [2], []])],
        )
        counts = v.classify(order, receipt)
        self.assertEqual(counts["correct"], 1)
        self.assertEqual(counts["bool_correct"], 0)
        self.assertEqual(counts["used/differs/supported"], 1)
        self.assertEqual(counts["substitution_independent"], 1)
        self.assertEqual(counts["substitution_correct"], 0)
        self.assertEqual(counts["used/agrees/supported"], 0)

    def test_native_binding_and_immutable_payment(self):
        if not os.environ.get("TDDE_WHOLE_JULIA"):
            self.skipTest("needs native Julia")
        spec = dict(v.settings(), steps=5)
        with tempfile.TemporaryDirectory() as d:
            out = Path(os.environ.get("TDDE_WHOLE_DEMO", d))
            out.mkdir(exist_ok=True)
            path = out / "demo.jsonl.gz"
            with v.client(
                out,
                Path(os.environ["TDDE_WHOLE_JULIA"]),
                v.CONFIG,
                v.worker(),
                "fixture",
            ) as request:
                with gzip.open(path, "xb") as stream:
                    expected = v.session(v.Journal(stream, request, Sample()), spec, 0)
                for slot, demo in enumerate((MovingInput(), Menu()), 1):
                    another = out / f"test-{slot}.jsonl.gz"
                    with gzip.open(another, "xb") as stream:
                        result = v.session(v.Journal(stream, request, demo), spec, slot)
                    with gzip.open(another, "rb") as stream:
                        self.assertEqual(
                            result, v.session(v.Journal(stream, None, None), spec, slot)
                        )
                    if slot == 1:
                        self.assertGreater(
                            result["counts"]["used/differs/supported"], 0
                        )
                        self.assertGreater(
                            result["counts"]["whole_exchange_withdrawn"], 0
                        )
                        self.assertGreater(result["counts"]["substitution_correct"], 0)
                    else:
                        self.assertGreater(result["counts"]["6/sent"], 0)
                        self.assertEqual(
                            result["counts"]["7/sent"], result["counts"]["isolated"]
                        )
                        self.assertGreater(result["counts"]["isolated"], 0)
            self.assertGreater(expected["counts"]["substituted"], 0)
            self.assertGreater(expected["counts"]["whole_served"], 0)
            # Repeated identical input is never a fresh confirmation.
            self.assertEqual(expected["counts"]["correct"], 0)
            with gzip.open(path, "rb") as stream:
                self.assertEqual(
                    expected, v.session(v.Journal(stream, None, None), spec, 0)
                )
            with gzip.open(path, "rb") as stream:
                values = list(map(json.loads, stream))
            issue = next(
                e["value"]["data"]
                for e in values
                if e["kind"] == "dispatch"
                and e["value"]["data"]["order"]["whole_trial"]
            )
            issue["order"]["whole_trial"]["substituted_position"] = 0
            issue["order"]["seal"] = v.sha(
                {k: z for k, z in issue["order"].items() if k != "seal"}
            )
            with gzip.open(out / "corrupt.gz", "xb") as stream:
                for row in values:
                    stream.write(v.canonical(row) + b"\n")
            with (
                gzip.open(out / "corrupt.gz", "rb") as stream,
                self.assertRaises(ValueError),
            ):
                v.session(v.Journal(stream, None, None), spec, 0)
