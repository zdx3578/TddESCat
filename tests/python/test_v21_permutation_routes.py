import copy
import json
import os
import unittest
from pathlib import Path

from scripts.v21_permutation_routes import check_routes


def arbitration(offers, route):
    return dict(permutation_route=route, ranking_ready=route["actual"]["eligible"],
                choice=route["actual"]["choice"], history_starts=[], history_continuations=[], branch_continuations=[],
                comparison_before="event", service_index=0, remaining_actions=2, experiment_deadline_version=1,
                service_vote_version=1, coverage_service_version=1, action_comparison_version=3, spatial_start_version=1,
                candidates=offers)


class PermutationRoutes(unittest.TestCase):
    def test_non_exposure(self):
        with self.assertRaisesRegex(ValueError, "Unexposed"):
            check_routes({}, [], set(), False)

    @unittest.skipUnless(os.getenv("TDDE_PERMUTATION_ROUTES"), "Requires paired Julia permutation decisions")
    def test_same_frozen_offers(self):
        cases = json.loads(Path(os.environ["TDDE_PERMUTATION_ROUTES"]).read_text())
        self.assertEqual(len(cases), 6)
        for case in cases:
            offers, route = case["offers"], case["route"]
            arb = arbitration(offers, route)
            inputs = offers, set(route["independent"]), not case["fresh"]
            self.assertEqual(check_routes(arb, *inputs), route)
            for channel, key in (("actual", "propagated"), ("rank_only", "choice"), ("withdrawn", "eligible"),
                                 ("withdrawn", "deadline"), ("withdrawn", "changed_command")):
                changed = copy.deepcopy(arb)
                changed["permutation_route"][channel][key] = "forged"
                with self.assertRaisesRegex(ValueError, "Permutation"):
                    check_routes(changed, *inputs)
            changed = copy.deepcopy(arb)
            changed["permutation_route"]["rank_only"]["feedback"] = "supported"
            with self.assertRaisesRegex(ValueError, "Permutation"):
                check_routes(changed, *inputs)
