"""A competed answer can be reinstated and revoked without a target label."""
import unittest

from scripts.v22_region_feedback import repair_region


class RegionFeedbackTests(unittest.TestCase):
    def test_failed_pair_needs_different_live_commands_and_unanimity(self):
        def q(x, y, other=False):
            items = [dict(id="a", origin=[6, x-1, y])]
            if other:
                items.append(dict(id="b", origin=[6, x+1, y]))
            return dict(command=[6, x, y], options=items)

        questions = [q(2, 1, True), q(2, 2), q(2, 3, True), q(3, 3)]
        receipts = [dict(command=c["command"], scope="s", event="e"+str(i), answer="c")
                    for i, c in enumerate(questions[:2], 1)]
        full = repair_region("s", questions, receipts)
        self.assertEqual([c["command"] for c in full["claims"]], [[6, 2, 3]])
        self.assertEqual(full["claims"][0]["proofs"][0]["triggers"], ["e1"])
        self.assertEqual(full, repair_region("s", list(reversed(questions)), list(reversed(receipts))))
        self.assertFalse(repair_region("s", questions, receipts[:1])["claims"])
        for paid in receipts:
            self.assertFalse(repair_region("s", questions, receipts, retired=[paid["event"]])["claims"])
        alternate = [receipts[0], dict(receipts[1], answer="a")]
        self.assertFalse(repair_region("s", questions, alternate)["claims"])
        self.assertFalse(repair_region("s", [q(2, i) for i in range(1, 4)], receipts)["claims"])
        self.assertRaisesRegex(ValueError, "scope", repair_region, "elsewhere", questions, receipts)
        self.assertRaises(ValueError, repair_region, "s", questions, receipts+receipts)
        self.assertRaises(ValueError, repair_region, "s", questions+questions, receipts)

    def test_prior_intent_binds_the_later_prefix_as_well_as_the_result(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v22_region_feedback import verify_ancestor, seal
        with TemporaryDirectory() as target:
            base = Path(target)
            header = dict(prefix="p", later="q", event="a")
            intent = seal(base/"intent.json", header, True)
            files = {k: seal(base/(k+".json"), [k], True) for k in ("request", "training", "issued")}
            decision = seal(base/"decisions.json", dict(intent=intent, contexts=["p", "q"], files=files), True)
            summary = dict(header, decisions=decision, files=files)
            summary["later"] = dict(paid=dict(end=32))
            verify_ancestor(base, summary, header)
            self.assertRaises(ValueError, verify_ancestor, base, summary, dict(header, later="r"))
            self.assertRaises(ValueError, verify_ancestor, base, dict(summary, decisions="missing"), header)
            (base/"request.json").write_text("[]")
            self.assertRaises(ValueError, verify_ancestor, base, summary, header)
