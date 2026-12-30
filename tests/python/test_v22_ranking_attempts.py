from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import decode_public_decision, public_decision_matches
from scripts.v18_scalar_work import checked_attempts
from scripts.v19_count_demand_audit import selected_attempts
from scripts.v22_ranking_attempts import expand_ranking_attempts
from tddesc_tools.generation_diagnosis import decision_demand
from tddesc_tools.resource_watch import program_metrics


def packet(demand=True):
    codec = "public-click-attempts/v1"
    versions = [f"mechanism-{i:064d}" for i in range(10)]
    empty = dict(active=0, dormant=0, withdrawn=0, protected=0, attempted=0, programs=0, aliases=0)
    if demand:
        empty["demand"] = None
    work = dict(version=2, before="prior", competition=[dict(action=[1, -1, -1], attempts=[], total=0)])
    logical = dict(command_id="c000000003", before_ref="prior", action=dict(id=6, x=1, y=2),
                   count_branch_demand_version=int(demand), scalar_work=work)
    raw = deepcopy(logical)
    cells = []
    for x in range(1, 4):
        action, slots = [6, x, 2], [x, x + 1]
        groups = [dict(empty, version=v) for v in versions]
        rows = []
        for slot in slots:
            groups[slot-1].update(withdrawn=1, attempted=1)
            rows.append(deepcopy(groups[slot-1]))
        work["competition"].append(dict(action=action, attempts=groups, total=0))
        raw["scalar_work"]["competition"].append(dict(action=action, attempts=dict(slots=slots, rows=rows), total=0))
        cells.append([x + 1, action, slots, rows])
    body = json.dumps([codec, "prior", "c000000003", demand, versions, cells], sort_keys=True, separators=(",", ":"))
    header = dict(codec=codec, digest=sha256(body.encode()).hexdigest(), versions=versions)
    raw["scalar_work"]["attempt_storage"] = header
    return logical, raw


class RankingAttempts(unittest.TestCase):
    def test_restore(self):
        for demand in (False, True):
            logical, packet_data = packet(demand)
            raw = json.dumps(packet_data).encode()
            with TemporaryDirectory() as tmp:
                self.assertEqual(decode_public_decision(Path(tmp), raw), logical)
                self.assertTrue(public_decision_matches(Path(tmp), raw, logical))
                self.assertTrue(public_decision_matches(Path(tmp), raw, packet_data))
            restored = expand_ranking_attempts(packet_data)
            self.assertIs(expand_ranking_attempts(logical), logical)
            self.assertEqual(restored, logical)
            self.assertEqual(program_metrics(packet_data), program_metrics(logical))
            for vote in restored["scalar_work"]["competition"]:
                checked_attempts(vote)
            if demand:
                self.assertEqual(decision_demand(packet_data), decision_demand(logical))
                self.assertEqual(selected_attempts(packet_data), selected_attempts(logical))
            votes = restored["scalar_work"]["competition"]
            votes[1]["attempts"][0]["withdrawn"] += 1
            votes[1]["attempts"][-1]["withdrawn"] += 1
            self.assertEqual(votes[2]["attempts"][-1]["withdrawn"], 0)
            self.assertEqual(json.loads(raw), packet_data)

    def test_corruption(self):
        _, original = packet()
        for edit in (
                lambda r, w, v, g: r.update(before_ref="other"),
                lambda r, w, v, g: r.update(command_id="changed"),
                lambda r, w, v, g: r.update(count_branch_demand_version=True),
                lambda r, w, v, g: w.pop("attempt_storage"),
                lambda r, w, v, g: w["attempt_storage"].update(codec="changed"),
                lambda r, w, v, g: w["attempt_storage"]["versions"].reverse(),
                lambda r, w, v, g: v[1].update(action=v[2]["action"]),
                lambda r, w, v, g: v[1].update(attempts=[]),
                lambda r, w, v, g: v.pop(),
                lambda r, w, v, g: g["slots"].reverse(),
                lambda r, w, v, g: g.update(slots=[True, 2]),
                lambda r, w, v, g: g["rows"].pop(),
                lambda r, w, v, g: g["rows"][0].update(attempted=True),
                lambda r, w, v, g: g["rows"][0].update(attempted=2, withdrawn=2),
                lambda r, w, v, g: g["rows"][0].pop("demand"),
                lambda r, w, v, g: g["rows"][0].update(version=g["rows"][1]["version"])):
            raw = deepcopy(original)
            work = raw["scalar_work"]
            votes = work["competition"]
            edit(raw, work, votes, votes[1]["attempts"])
            with self.assertRaises(ValueError):
                expand_ranking_attempts(raw)


if __name__ == "__main__":
    unittest.main()
