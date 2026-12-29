"""Independent source identity, accounting and formal coverage."""
from unittest import TestCase
from tests.bench.v22_dispatch_sources import coverage, complete_rows


class Sources(TestCase):
    def test_partial_rows_or_swapped_commit_cannot_grant_formal_status(self):
        games = [f"game-{n}" for n in range(25)]
        build = "ab"*20
        pin = dict(launch=dict(budget=50, games=games, commit=build, launch_build=dict(source_sha256="1"*64)),
                   games=games, stage="public50", source_sha256="1"*64,
                   verifier=dict(commit=build, dirty=False))
        self.assertEqual(coverage(pin, build, games[:3], preview=True), 50)
        self.assertRaises(ValueError, coverage, pin, build, games[:3], preview=False)
        self.assertRaises(ValueError, coverage, pin, build, games+[games[0]], preview=True)
        self.assertRaises(ValueError, coverage, pin, "cb"*20, games, preview=False)
        self.assertRaises(ValueError, coverage, dict(pin, stage="public300"), build, games, preview=False)
        self.assertRaises(ValueError, coverage, dict(pin, source_sha256="0"*64), build, games, preview=True)

    def test_different_full_command_or_missing_comparison_is_rejected(self):
        row = dict(step=1, command="c", action=[6, 4, 3], event="e", prefix="p", before="r",
                   source="s", decision="d", level=1, progress=1, request=dict(pair_id="i"))
        prior = dict(row, progress=[1, 2], generated_route=dict(pair="i"))
        complete_rows([row], [prior])
        self.assertRaises(ValueError, complete_rows, [row], [dict(prior, action=[6, 4, 2])])
        self.assertRaises(ValueError, complete_rows, [row], [dict(prior, generated_route={})])
        self.assertRaises(ValueError, complete_rows, [row], [dict(prior, progress=[1, 3])])
