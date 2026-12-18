from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import ordered_event_paths
from scripts.v21_native_report import attach_windows, visual_response
from scripts.v21_public25 import aggregate


def sample():
    row = dict(game="a", commit="rev", build="solver", launch_build="hash", template="policy",
               config="config", overrides={}, diagnostic={"budget": 1}, state="NOT_FINISHED",
               actions=1, peak=0, unique_clicks=0, menu_opportunities={2: 1, 6: 1},
               action_counts={2: 1}, control={"admitted": 1, "settled": 1},
               queried=dict(actions=1, proposals=1, selected=1, changed=0), windows=[dict(first=1, last=1)],
               trace=[dict(event="e", action={"id": 2}, boundary="continuous", levels=0, previous_level=0,
                           visual="transient_only", producer=False,
                           blockers={"unverified_binding": 2}, requests={"local_effect": 2}, changes={"first": 2})])
    domains = {str(i): dict(menus=int(i in (2, 6)), paid=int(i == 2), ready_menus=int(i == 2),
                            offered_menus=int(i == 2), distinct_commands=int(i == 2),
                            parameter_opportunities=4096 if i == 6 else int(i == 2), isolation_violations=0)
               for i in range(1, 8)}
    unit = dict(event="e", action={"id": 2}, boundary="continuous", binding="spatial_forecast")
    coverage = dict(ordinary=1, independent_model_complete=True, observations=[unit], domains=domains,
                    control_opportunities={}, windows=[dict(start=1, end=1, domains=domains)])
    verified = dict(recorded_categories=1, action_coverage_v19=coverage, terminal_diagnosis=True,
                    scoped_control=dict(grants=1, scope_receipts=1, selected_adoptions=0,
                                        independently_supported=0, withdrawals=[]))
    discovery = [dict(category=dict(target="e", phases=2, status="work_limit", conflict=["d", "e"]))]
    return row, verified, discovery


class NativeBatch(unittest.TestCase):
    def test_transient_changes_and_isolation(self):
        event = dict(action=dict(id=6))
        prior = dict(frame=[[[1]]], game_id="g", guid="s", state="NOT_FINISHED", levels_completed=0)
        after = dict(prior, frame=[[[2]], [[1]]])
        self.assertEqual(visual_response(event, prior, after), "transient_only")
        self.assertEqual(visual_response(event, prior, prior), "unchanged")
        self.assertEqual(visual_response(event, prior, dict(after, frame=[[[2]]])), "final_changed")
        self.assertEqual(visual_response(event, prior, dict(after, levels_completed=1)), "level_boundary")
        self.assertEqual(visual_response(dict(action=dict(id=7)), prior, after), "isolated")

    def test_order_by_command_across_guid_changes(self):
        with TemporaryDirectory() as temp:
            events = Path(temp) / "events"
            events.mkdir()
            names = ["e-ffffffffffffffff-c000000002.json", "e-0000000000000000-c000000003.json"]
            for name in reversed(names):
                (events / name).touch()
            self.assertEqual([p.name for p in ordered_event_paths(Path(temp))], names)

    def test_uses_online_status_and_distinct_denominators(self):
        row, verified, discovery = sample()
        attach_windows(row, verified, discovery)
        summary = aggregate(["a", "b"], {"a": row}, ["b"], {})
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["actions"], 1)
        self.assertEqual(summary["blockers"], {"unverified_binding": 2})
        self.assertEqual(summary["patterns"], {"work_limit": 1})
        self.assertEqual(summary["control"]["selected_adoptions"], 0)
        self.assertEqual(summary["queries"]["changed"], 0)
        self.assertEqual(summary["games"]["a"]["windows"][0]["untried"], [6])
        self.assertEqual(summary["parameter_coverage"]["6"]["parameter_opportunities"], 4096)
        self.assertEqual(summary["parameter_coverage"]["6"]["paid"], 0)

    def test_rejects_incomplete_or_detached_windows(self):
        row, verified, discovery = sample()
        with self.assertRaises(ValueError):
            attach_windows(deepcopy(row), verified, [])
        discovery[0]["category"]["target"] = "another"
        with self.assertRaisesRegex(ValueError, "detached"):
            attach_windows(row, verified, discovery)

    def test_rejects_mixed_builds_and_incomplete_census(self):
        a, verified, discovery = sample()
        attach_windows(a, verified, discovery)
        for field in ("commit", "launch_build", "template", "build", "overrides"):
            b = dict(a, game="b")
            b[field] = "other"
            with self.assertRaisesRegex(ValueError, "pool"):
                aggregate(["a", "b"], {"a": a, "b": b}, [], {})
        with self.assertRaisesRegex(ValueError, "census"):
            aggregate(["a"], {"a": dict(a, patterns={})}, [], {})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            aggregate(["a", "b"], {"a": a}, ["a"], {})
