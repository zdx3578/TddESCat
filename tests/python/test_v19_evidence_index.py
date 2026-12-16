from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v19_evidence_index import archive, inventory, reconcile


class EvidenceIndexTests(unittest.TestCase):
    def setUp(self):
        status = "verified_bounded_launch"
        origin = dict(status=status, launch_identity="verified", replay_verified=True, attempt_completed_or_won=True,
                      commit="c", source_sha256="s", config_sha256="k", official=dict(game_id="g"))
        source = dict(launch_identity="verified", implementation_commit="c", solver_source_sha256="s", config_sha256="k")
        self.report = dict(scope=status, game="g", origin=origin, provenance=source, recorded_categories=2,
                           through=dict(manifest="head", event="b"), read_only_categories=dict(observations=[]),
                           terminal_diagnosis=dict(final_verdicts=2, settled_windows=[]), windows=[])
        self.cost = dict(actions=[], manifest="head", confirmed_at_snapshot=2, profiled_actions=2, queries=2,
                         distinct_confirmation_groups=1, ungrouped_actions=0,
                         group_evidence=dict(query_read_overlap={"unresolved": 2}))
        for index, (before, event, key) in enumerate([("reset", "a", "supported"), ("a", "b", "refuted")], 1):
            self.cost["actions"].append(dict(event=event, before=before, confirmation_group="one",
                                             action=dict(id=6, x=3, y=index), queries=1, statuses={key: 1}))
            self.report["read_only_categories"]["observations"].append(
                dict(source=before, target=event, command=[6, 3, index]))
            counts = dict(per_action=[1], total=1, status={key: 1})
            self.report["windows"].append(dict(start=index, end=index, adjudicated=1, publication="committed",
                                               discovery=dict(effect_queries=counts)))
            self.report["terminal_diagnosis"]["settled_windows"].append(dict(events=[event], phase="settled"))

    def test_boundary_reason_never_reclassifies_support_or_moves_readers(self):
        self.cost["version"] = 4
        for row in self.cost["actions"]:
            row["families"] = dict(count=1)
        e = self.cost["group_evidence"]
        e.update(direct_read_reasons=dict(reset_only=2), reasons_by_family=dict(count=dict(reset_only=2)),
                 reasons_by_event={k: dict(reset_only=1) for k in ("a", "b")})
        reconcile(self.report, self.cost, "head")
        for key, changed in (("query_read_overlap", dict(disjoint_recorded_reads=2)),
                             ("reasons_by_event", dict(b=dict(reset_only=2))),
                             ("reasons_by_family", dict(count=dict(reset_only=1, empty_reads=1)))):
            invalid = deepcopy(self.cost)
            invalid["group_evidence"][key] = changed
            with self.assertRaises(ValueError):
                reconcile(self.report, invalid, "head")

    def test_same_sources_can_share_a_confirmation_group(self):
        reconcile(self.report, self.cost, "head")
        self.cost["actions"][0]["confirmation_group"] = None
        with self.assertRaises(ValueError):
            reconcile(self.report, self.cost, "head")
        self.cost["ungrouped_actions"] = 1
        self.cost["group_evidence"]["query_read_overlap"] = dict(unresolved=1, ungrouped=1)
        reconcile(self.report, self.cost, "head")

    def test_refuse_different_launch_snapshot_or_coverage(self):
        for path, value in [
            (("scope",), "audited_public_prefix"), (("origin", "replay_verified"), False),
            (("provenance", "config_sha256"), "other"), (("through", "manifest"), "earlier"),
            (("windows", 1, "publication"), "pending"), (("windows", 1, "start"), 1),
            (("read_only_categories", "observations", 1, "command"), [6, 3, 1]),
            (("terminal_diagnosis", "settled_windows", 1, "events"), ["a"]),
        ]:
            report = deepcopy(self.report)
            item = report
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                reconcile(report, self.cost, "head")
        self.report["windows"].pop()
        self.report["terminal_diagnosis"]["settled_windows"].pop()
        with self.assertRaisesRegex(ValueError, "Missing final window"):
            reconcile(self.report, self.cost, "head")

    def test_swapping_outcomes_preserves_totals_but_changes_windows(self):
        a, b = self.cost["actions"]
        a["statuses"], b["statuses"] = b["statuses"], a["statuses"]
        with self.assertRaisesRegex(ValueError, "Window"):
            reconcile(self.report, self.cost, "head")

    def test_inventory_separates_public_evidence_and_derived_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            public = root / "public"
            public.mkdir()
            (root / "private").write_bytes(b"excluded")
            (public / "item").write_bytes(b"original")
            dst = root / "files.jsonl"
            index = inventory(public, dst)
            self.assertEqual(index["files"], 1)
            self.assertEqual(index["public_bytes"], 8)
            self.assertEqual(index["sha256"], hashlib.sha256(dst.read_bytes()).hexdigest())
            self.assertEqual(json.loads(dst.read_bytes()), dict(path="item", bytes=8,
                             sha256=hashlib.sha256(b"original").hexdigest()))
            with self.assertRaises(ValueError):
                archive(root, public / "derived")
            (public / "link").symlink_to(root / "private")
            with self.assertRaisesRegex(ValueError, "symlink"):
                inventory(public, root / "other.jsonl")
