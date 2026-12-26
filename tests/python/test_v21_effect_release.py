from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import digest, emitted_rows
from scripts.v21_effect_release import History, alternatives, applies, unresolved
from tests.bench.v21_effect_invention import review


class TemporalTests(unittest.TestCase):
    def setUp(self):
        values = [1, 7, 1, 7, 1, 2, 7, 7]
        self.prefix = [((1 if i in (2, 4) else 2, -1, -1), dict(before=f"r{i-1}", event=f"r{i}"),
                        [[values[i-1]]], [[[values[i]]]]) for i in range(1, len(values))]
        self.previous = (dict(event_id="r7"), dict(frame=[[[7]]]))
        self.image = dict(definition="d", program=dict(old=7, value=1, phase=dict(index=0), transport_version=3),
                          binding=dict(command=[1, -1, -1]), sources=[self.prefix[i][1] for i in (1, 3)])
        self.cells = [[0, 0, 1]]

    def test_boundary_blocks_only_reads_reaching_beyond_current_suffix(self):
        # The latest value has not changed since a break. Reading stops
        # at the first unavailable predecessor, even for a repeated cell.
        rows = self.prefix[-1:]
        bounded = History(rows, self.previous, interrupted=True)
        info = bounded.expect(self.image, self.cells * 2)
        self.assertEqual(info, dict(sources=["r7", "r6"], inspected=1, reads=[[0, -1]],
                                    fit=dict(status="blocked", events=[], matches=0, counterexample=None)))
        self.assertEqual(History(rows, self.previous).expect(self.image, self.cells)["fit"]["status"], "unopposed")
        self.assertEqual(bounded.expect(self.image, [])["fit"]["status"], "unopposed")
        part = dict(definition="d", cells=self.cells, value=1, release=info)
        other = dict(definition="e", cells=self.cells, value=4)
        self.assertEqual(emitted_rows([[7]], 0, [part])["writes"], [])
        self.assertEqual(emitted_rows([[7]], 0, [part, other])["writes"], [[0, 0, 7, 4]])
        # A recent different value answers a read without touching the break.
        base = deepcopy(self.image)
        base["program"]["value"] = 2
        known = History(self.prefix[-2:], self.previous, interrupted=True).expect(base, self.cells)
        self.assertEqual((known["reads"], known["fit"]["status"]), ([[2, 2]], "unopposed"))

    def test_boundary_encountered_while_inducing_an_alternative(self):
        # The first query succeeds. Fitting the rival explanation requires
        # a predecessor that is missing in the shortened segment.
        bounded = History(self.prefix[1:], self.previous, interrupted=True)
        info = bounded.expect(self.image, self.cells)
        self.assertEqual(info["reads"], [[2, 2]])
        self.assertEqual(info["fit"]["status"], "blocked")
        self.assertEqual(info["fit"]["events"], ["r4"])
        self.assertEqual(info["fit"]["matches"], 1)
        self.assertEqual(info["sources"][-1], "r1")

    def test_competing_explanations(self):
        history = History(self.prefix, self.previous)
        info = history.expect(self.image, self.cells)
        self.assertEqual(info["reads"], [[2, 2]])
        self.assertEqual(info["sources"], [f"r{i}" for i in reversed(range(8))])
        self.assertEqual(info["inspected"], 4)
        self.assertEqual(info["fit"], dict(status="competing", events=["r4", "r2"], matches=2, counterexample=None))
        part = dict(definition="d", cells=self.cells, value=1, release=info)
        self.assertTrue(unresolved(part))
        self.assertEqual(list(alternatives(part)), [(0, 0, 2, "d/history/r6")])
        self.assertTrue(applies(self.image["program"]))
        result = emitted_rows([[7]], 0, [part])
        self.assertEqual(result["writes"], [])
        self.assertFalse(result["full"])
        self.assertEqual(result["conflicts"], [
            dict(point=[0, 0], options=[dict(value=1, proof=["d/1"]), dict(value=2, proof=["d/history/r6"])])
        ])

    def test_phase_boundaries_and_previous_values(self):
        self.prefix[3][3].insert(0, [[5]])
        history = History(self.prefix, self.previous)
        info = history.expect(self.image, self.cells)
        self.assertEqual(info["fit"]["status"], "refuted")
        self.assertEqual(info["fit"]["counterexample"],
                         dict(event="r4", x=0, y=0, observed=1, value=5, depth=5))
        self.image["program"]["phase"]["index"] = None
        self.assertEqual(history.expect(self.image, self.cells)["fit"]["status"], "competing")
        self.image["sources"].pop()
        self.assertEqual(history.expect(self.image, self.cells)["fit"]["status"], "insufficient")
        self.image["program"]["value"] = 2
        info = history.expect(self.image, self.cells)
        self.assertEqual((info["fit"]["status"], info["inspected"]), ("unopposed", 2))
        self.assertEqual(info["sources"], ["r7", "r6", "r5"])
        empty = History([], self.previous).expect(self.image, self.cells)
        self.assertEqual(empty["reads"], [[0, -1]])
        self.assertEqual(empty["inspected"], 0)

    def test_gaps_are_not_alternative_values(self):
        for rows in (self.prefix[1:4] + self.prefix[5:], self.prefix[::-1], self.prefix[:-1],
                     self.prefix[:-1] + [((7, -1, -1), *self.prefix[-1][1:])]):
            with self.assertRaises(ValueError):
                History(rows, self.previous)
        for field in ("before", "event"):
            changed = deepcopy(self.prefix)
            changed[4][1][field] = "other"
            with self.assertRaises(ValueError):
                History(changed, self.previous)
        for v in (4, 5):
            self.assertFalse(applies(dict(transport_version=v, readers=[dict(arrival=True)])))
            self.assertTrue(applies(dict(transport_version=v, readers=[dict(arrival=False)])))

    @unittest.skipUnless(os.getenv("TDDE_RELEASE"), "Needs an original public release trajectory")
    def test_historical_reseal_does_not_manufacture_evidence(self):
        root, replay = os.environ["TDDE_RELEASE"].split(":")
        source = json.loads(Path(replay).read_bytes())[0]
        self.assertEqual(source["effect_transport_version"], 6)
        self.assertGreater(review(Path(root), source)["release_sent_contested"], 0)
        for change in ("proof", "target", "origin", "amount", "earlier", "fit", "missing", "choice"):
            with self.subTest(change=change):
                report = deepcopy(source)
                call, part = next((c, p) for row in report["rows"] for c in row["decision"]["menu"]["calls"]
                                  if c["command"] == row["decision"]["command"]
                                  for p in c["response"]["trace"]["parts"]
                                  if p.get("release", {}).get("fit", {}).get("status") == "competing")
                response, info = call["response"], part["release"]
                if change == "proof":
                    info["fit"]["events"].pop()
                if change == "target":
                    info["reads"][0][1] += 1
                if change == "origin":
                    info["sources"][1] = info["sources"][0]
                if change == "amount":
                    info["inspected"] += 1
                if change == "earlier":
                    info["reads"][0][0] += 1
                if change == "fit":
                    info["fit"]["status"] = "insufficient"
                if change == "missing":
                    del part["release"]
                if change == "choice":
                    call["proposed"] = True
                response["seal"] = digest({k: v for k, v in response.items() if k != "seal"})
                with self.assertRaisesRegex(ValueError, "altered generated relation"):
                    review(Path(root), report)
