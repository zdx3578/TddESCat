"""Fresh-target attribution, prior withdrawals and adversarial ticket changes."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v22_transfer_target import agent_text, file_digest, prepare_target
from tests.bench.v22_transfer_audit import Target, digest, transferred
from tests.bench.v22_transfer_receipts import score


def frame(x):
    image = np.full((12, 12), 2, dtype=np.uint8)
    image[[3, 7], x] = 9
    return image


def prefix():
    t = Target(dict(arm="sealed", table=[[0, 1, 0, 15, 1]]), "a"*64)
    t.observe(frame(4), frame(5), "a", "b", (4, -1, -1), 1)
    return t


def query(t, *, action=4, levels=()):
    return list(transferred(t.history, frame(5), (action, -1, -1), t.source["table"], levels, []))


class Runtime(unittest.TestCase):
    def test_role_must_be_local(self):
        t = prefix()
        self.assertEqual(query(t, action=1), [])
        issued, = query(t)
        self.assertEqual(issued["providers"], ["game"])
        self.assertEqual(len(issued["changes"]), 4)
        self.assertEqual(issued["game"]["wrong"], 6)
        self.assertEqual(issued["game"]["blank"], 2)
        contrary, = query(t, levels=[[0, 1, 0, 15, 3]])
        self.assertTrue(contrary["dispute"] and not contrary["changes"])
        t.observe(frame(5), frame(4), "b", "c", (4, -1, -1), 1)
        t.observe(frame(4), frame(5), "c", "d", (4, -1, -1), 1)
        suspended, = query(t)
        self.assertFalse(suspended["providers"])
        self.assertEqual(suspended["game"]["status"], 9)
        self.assertIn("c", suspended["game"]["blockers"])
        self.assertEqual(t.source["table"], [[0, 1, 0, 15, 1]])
        t.boundary()
        self.assertFalse(query(t))

    def test_attribution(self):
        trials = query(prefix(), levels=[[0, 1, 0, 15, 1]])
        changes = trials[0]["changes"]
        proof = dict(trials=trials, program="p", items=[dict(slot=1, providers=["game", "level"], changes=changes)],
                     extra=changes)
        yes = dict(status="settled", program="p", hits=4, added=4, confirmed=[True])
        counts, sources, _ = score(proof, frame(5), frame(6), True, yes)
        self.assertEqual((counts["correct"], counts["exact"]), (4, 1))
        self.assertEqual((sources["game"]["shared"], sources["level"]["shared"]), (1, 1))
        self.assertFalse(sources["game"]["exclusive"] or sources["level"]["exclusive"])
        overlap = dict(proof, extra=[])
        counts, _, _ = score(overlap, frame(5), frame(6), True, dict(yes, hits=0, added=0))
        self.assertEqual((counts["correct"], counts["exact"]), (0, 1))
        with self.assertRaises(ValueError):
            score(proof, frame(5), frame(5), True, yes)
        counts, _, _ = score(proof, frame(5), frame(5), True, dict(yes, hits=0, confirmed=[False]))
        self.assertEqual((counts["wrong"], counts["empty_false"]), (4, 1))
        unknown, _, _ = score(proof, frame(5), frame(6), False, dict(status="boundary", program="p"))
        self.assertTrue(unknown["unknown"] and not unknown["correct"])

    def test_common_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"sources").mkdir()
            game = "target-new"
            profiles = []
            for arm in ("cold", "sealed"):
                packet = root/"sources"/f"{game}-{arm}.json"
                packet.write_text(json.dumps(dict(arm=arm)))
                checksum = file_digest(packet)
                job = prepare_target(root, game, arm, dict(packets={game: {arm: checksum}}), dict(budget=50))
                profile = tomllib.loads(job["agent"].read_text())
                self.assertEqual(profile["execution"].pop("v22_transfer_file"), str(packet))
                self.assertEqual(profile["execution"].pop("v22_transfer_sha256"), checksum)
                self.assertNotIn("prior_evidence", profile["learning"])
                self.assertEqual(file_digest(job["agent"]), job["seal"]["agent"])
                profiles.append(profile)
                packet.write_text("{}")
                with self.assertRaises(ValueError):
                    agent_text(packet, checksum)
            self.assertEqual(*profiles)

    def test_native_ticket(self):
        path = Path(os.getenv("TDDE_V22_TRANSFER_CASE", ROOT/"tests/fixtures/v22_transfer.json"))
        fixture = json.loads(path.read_bytes())
        t = prefix()
        t.source = fixture["packet"]
        t.checksum = fixture["seal"]

        def check(ticket, owner="base"):
            return t.prepare(ticket, "b", tuple(ticket["forecast"]["command"]), owner, frame(5), 1)

        original = check(fixture["test"])
        self.assertEqual(digest(fixture["test"]["transport"]), digest(original))
        self.assertEqual(check(fixture["alternative"], "other")["trials"], [])
        for field in ("colour", "landing", "before", "wrong", "blank", "reads", "prior", "probe",
                      "archived", "missing", "future", "excess"):
            with self.subTest(field=field):
                ticket = deepcopy(fixture["test"])
                proof = ticket["transport"]
                trial, = proof["trials"]
                if field == "colour":
                    trial["v"] = trial["u"]
                elif field == "landing":
                    proof["items"][0]["changes"][0][-1] += 1
                elif field == "before":
                    proof["before"] = "a"
                elif field in ("wrong", "blank"):
                    trial["game"][field] = 1
                elif field == "reads":
                    ticket["reads"] = []
                elif field == "prior":
                    proof["library"] = "f"*64
                elif field == "probe":
                    proof["probe"]["issued"] = False
                elif field == "archived":
                    proof["archived"] = ["a"]
                elif field == "missing":
                    proof["trials"] = []
                elif field == "future":
                    trial["witness"] = "c"
                else:
                    proof["answer"] = True
                with self.assertRaises(ValueError):
                    check(ticket)


if __name__ == "__main__":
    unittest.main()
