from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_projection_evidence import commitments

DATA = os.environ.get("TDDE_TRANSPORT")


@unittest.skipUnless(DATA, "Needs a public transport replay")
class ProjectionEvidence(unittest.TestCase):
    def test_contract_for_individual_writes(self):
        _, filename = DATA.split(os.pathsep)
        run = json.loads(Path(filename).read_bytes())[0]
        for j, row in enumerate(run["rows"], 1):
            d = row["decision"]
            judgment = row["judgment"]["judgment"]
            if not judgment:
                continue
            c, = [call for call in d["menu"]["calls"] if call["command"] == d["command"]]
            report = c["response"]
            prior = dict(event_id=report["scope"]["before"])
            latest = dict(event_id=judgment["event"])
            claims = commitments(row, j, prior, latest, set())
            if not claims:
                continue
            self.assertTrue(all(stage == "other" for stage, _ in claims.values()))
            all_parts = {p["definition"] for p in report["trace"]["parts"]}
            detailed = commitments(row, j, prior, latest, all_parts)
            self.assertEqual(set(detailed), set(claims))
            self.assertTrue(all(stage in {"pending", "admitted"} and sources
                                for stage, sources in detailed.values()))
            with self.assertRaisesRegex(ValueError, "outside"):
                commitments(row, j, latest, prior, all_parts)
            for fix in ("first", "slot", "remove"):
                changed = deepcopy(row)
                choice = changed["decision"]
                call, = [c for c in choice["menu"]["calls"] if c["command"] == choice["command"]]
                relation = next(r for r, v in zip(call["response"]["relations"], judgment["verdicts"], strict=True)
                                if v["score"] and r["writes"])
                if fix == "first":
                    relation["proofs"][0]["first"] = [-1, -1]
                elif fix == "slot":
                    proof = relation["proofs"][0]["proof"]
                    proof[0] = proof[0].split("/")[0] + "/-1"
                else:
                    relation["proofs"].clear()
                with self.assertRaisesRegex(ValueError, "proof|supporting part"):
                    commitments(changed, j, prior, latest, all_parts)
            return
        self.fail("Replay did not grade any commitment")
