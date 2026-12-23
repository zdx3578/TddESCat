"""Exercise the on-disk graph reader independently from the active journal."""
import json
import unittest
from unittest.mock import patch

from scripts.v21_member_checkpoints import NamedGraph, check_member_checkpoints
from scripts.v21_membership import MembershipAudit


class PaidGraph(unittest.TestCase):
    @staticmethod
    def graph():
        return dict(nodes=8, page_size=8, pages=["block"], root=["ref", 1])

    @staticmethod
    def rows():
        return [["named", ["run"], [["ref", 2]]],
                ["named", ["state"], [["ref", 3]]],
                ["named", ["membership"], [["ref", 4]]],
                ["named", ["ref", 5], [["ref", 6], ["ref", 7], ["ref", 8]]],
                ["tuple", [["symbol", k] for k in ("active", "pending", "settled")]],
                ["array", 1, [0], [], False], ["array", 1, [0], [], False],
                ["dict", 1, [["e", 3]]]]

    def test_table_cannot_hide_duplicate_key_or_dangling_label(self):
        def read(rows):
            return NamedGraph(self.graph(), lambda _: json.dumps(rows).encode()).ownership()

        self.assertEqual(read(self.rows()), ({"e": 3}, 0, 0))
        for corrupt in (lambda rows: rows[-1][-1].append(["e", 3]),
                        lambda rows: rows[-1][-1][0].__setitem__(1, True),
                        lambda rows: rows[4][1].__setitem__(0, ["symbol", "pending"]),
                        lambda rows: rows[5].__setitem__(2, [1]),
                        lambda rows: rows[2][2][0].__setitem__(1, 9)):
            rows = self.rows()
            corrupt(rows)
            with self.assertRaises(ValueError):
                read(rows)

    def test_successful_last_snapshot_cannot_cover_earlier_missed_charge(self):
        event = dict(event_id="e", sequence=3, response_blob="r", action=dict(id=2))
        meta = dict(graph=self.graph(), changes=dict(phase="settled"), event="e", sequence=3, response="r")
        good, bad = self.rows(), self.rows()
        bad[-1][-1].clear()
        source = dict(head=dict(meta, parent="first"),
                      first=dict(meta, graph=dict(self.graph(), pages=["stale"]), parent=None),
                      block=good, stale=bad)

        def lookup(_, key):
            return json.dumps(source[key]).encode()

        def file(_, key):
            return (json.dumps(dict(manifest="head") if "current" in str(key) else event).encode(),)

        with patch("scripts.v21_member_checkpoints.public_blob", lookup), \
                patch("scripts.v21_member_checkpoints.read_public_file", file):
            result = check_member_checkpoints(None, enforce=False)
            self.assertEqual((result["head_ok"], result["stale"], result["first"]["different"]), (True, 1, ["e"]))
            with self.assertRaisesRegex(ValueError, "Missing committed"):
                check_member_checkpoints(None, enforce=True)
            bad[-1][-1].append(["e", 3])
            self.assertEqual(check_member_checkpoints(None, enforce=True, expected=1)["stale"], 0)
            with self.assertRaisesRegex(ValueError, "Missing committed"):
                check_member_checkpoints(None, enforce=True, expected=2)
            source["first"]["parent"] = "head"
            with self.assertRaisesRegex(ValueError, "Cyclic"):
                check_member_checkpoints(None, enforce=True)

    def test_unknown_versions(self):
        for version in (True, 1, 2):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                MembershipAudit(dict(member_checkpoint_version=version))
