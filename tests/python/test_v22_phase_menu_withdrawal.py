from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest
from scripts.v22_phase_projection import audit_projection, projection, settle_projection
from tests.bench.v22_phase_menu_withdrawal import prepare, replacements, settle, stream


class ChangedPrograms(TestCase):
    def setUp(self):
        image = np.zeros((1, 2), dtype=np.uint8)
        blank = image.ravel()
        history = [(2, 1, 2), (1, 2, 3), (2, 3, 1), (1, 3, 3), (1, 1, 1)]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"), [a, -1, -1], blank,
                            [blank+x, blank+y, blank]) for i, (a, x, y) in enumerate(history)]
        p = self.prefix = Prefix(samples, image, [1, -1, -1])
        plan = self.issue = dict(before="e5", command=p.command, extent=[1, 2], reads=[f"e{i}" for i in range(6)],
                                 image=sha256(image.tobytes()).hexdigest(), phases=list(p.phases()))
        ticket = plan["phase_projection"] = projection(p, plan)
        plan["seal"] = digest(plan)
        self.sample = original(dict(before_ref="e5", event_id="e6"), p.command, blank, [blank+1, blank+1, blank])
        index = next(i for i, r in enumerate(ticket["rows"]) if r["value"] == [1, 1])
        refs = [ticket["rows"][index]["program"]]
        change = projection(p, plan, refs)
        revised = dict(plan, phase_projection=change)
        del revised["seal"]
        revised["seal"] = digest(revised)
        self.offer = dict(changed=[index+1], restored=plan["seal"], sources=[dict(source="e5", plan=None)],
                          programs=[dict(refs=refs, seal=revised["seal"], phase_projection=change)])
        self.paid = dict(phase_projection=settle_projection(audit_projection(p, plan, (), strict=True), self.sample))
        patch = settle_projection(audit_projection(p, revised, refs, strict=True), self.sample)
        self.result = dict(restored=digest(self.paid), programs=[dict(refs=refs, revoked=ticket["id"], payment=patch)],
                           sources=[dict(source="e5", revoked=ticket["id"], payment=None)])

    def test_no_survival_of_unseen_step_or_missing_row_on_reissue(self):
        p, issue = self.prefix, self.issue
        for wrong in (None, dict(self.offer, changed=[]), dict(self.offer, programs=[]), dict(self.offer, sources=[]),
                      dict(self.offer, restored="invented"), dict(self.offer, sources=[dict(source="e5", plan=issue)])):
            self.assertRaises(ValueError, prepare, p, issue, wrong)
        wrong = deepcopy(self.offer)
        wrong["programs"][0]["phase_projection"] = issue["phase_projection"]
        self.assertRaises(ValueError, prepare, p, issue, wrong)

    def test_checked_reversion_is_not_a_new_receipt(self):
        arms = prepare(self.prefix, self.issue, self.offer)
        output = settle(arms, self.paid, self.result, self.sample)
        self.assertEqual(output["programs"][0]["lost_fixed"], 2)
        self.assertEqual(output["targets"][0]["active"], ["e5"])
        self.assertEqual(output["targets"][0]["actual"], [1, 1])
        self.assertEqual(output["targets"][0]["projected"], [1, 1])
        self.assertEqual(output["targets"][0]["phase"], 2)
        self.assertEqual(output["targets"][0]["original"], [3, 3])
        self.assertEqual(output["sources"][0]["direct"], [output["targets"][0]["program"]])
        self.assertEqual(output["sources"][0]["status"], "no_current")
        for wrong in (dict(self.result, programs=[]), dict(self.result, sources=[]), dict(self.result, restored="bad")):
            self.assertRaises(ValueError, settle, arms, self.paid, wrong, self.sample)
        wrong = deepcopy(self.result)
        wrong["programs"][0]["payment"] = self.paid["phase_projection"]
        self.assertRaises(ValueError, settle, arms, self.paid, wrong, self.sample)

    def test_alternative_whole_member_is_distinct_from_an_overlapping_subgroup(self):
        trial = prepare(self.prefix, self.issue, self.offer)
        old, projected = trial["targets"][0]
        key = projected["program"]
        reuse = replacements(trial["targets"], trial["actual"])[key]
        self.assertEqual(reuse["active"], ["e5"])
        self.assertEqual(reuse["base_value"], 3)
        self.assertEqual(reuse["value"], [1, 1])
        self.assertEqual(reuse["status"], "same")
        self.assertEqual(reuse["program"], key)
        broken = deepcopy(trial["actual"])
        broken["phases"][-1]["members"] = old["members"][:1]
        split = replacements(trial["targets"], broken)[key]
        self.assertEqual(split, dict(status="unissued", covered=1))
        self.assertEqual(replacements(trial["targets"], None)[key], dict(status="unissued", covered=0))

    def test_fresh_reply_cannot_be_inserted_before_reconstruction(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            query = dict(op="issue", step=6, command=self.prefix.command)
            with gzip.open(root/"responses.jsonl.gz", "wt") as log:
                json.dump(dict(request=digest(query), reply=self.offer), log)
                log.write("\n")
            with stream(root, True) as replay:
                self.assertEqual(replay(**query), self.offer)
            with self.assertRaisesRegex(ValueError, "changed native request"), stream(root, True) as replay:
                replay(**query, visible=dict(answers=[1, 1]))
            with self.assertRaisesRegex(ValueError, "surplus"), stream(root, True):
                pass
