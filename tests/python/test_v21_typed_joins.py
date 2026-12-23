"""Reject malformed typed join inputs before any projection can erase the difference."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v14_program_process import checked_join_operation


def empty_join():
    scope = ["public", "e", "colors", "role", "before"]
    columns = [["Role", "before"], ["Color", "timeless"]]
    row = dict(values=["role-1", 1], witness="read", valid=True, sources=["e"])
    table = dict(columns=columns, scope=scope, role="observation", closed=False, enumerated=True,
                 domain_complete=False, completion_ref=None, witnesses_complete=True, rows=[row])
    layout = dict(shared=[[0, 0]], output=[0], distinct=[[1, 3]])
    context = dict(types=dict(left=["Role"], right=["Role"]), layout=deepcopy(layout), before="e", cutoff=2)
    join = dict(context=context, left=[row["values"]], right=[], pairs=[], request="physical")
    return dict(inputs=[table, dict(table, rows=[])], output=dict(table, rows=[], columns=[columns[0]]),
                proof={}, backend="empty_input", join=join, layout=layout, scope=scope, sources=["e"])


class TypedJoin(unittest.TestCase):
    def test_duplicate_input_even_with_another_proof_cannot_be_hidden(self):
        for proof in ("read", "other"):
            info = empty_join()
            rows = info["inputs"][0]["rows"]
            rows.insert(0, dict(rows[0], witness=proof))
            with self.assertRaises(ValueError):
                checked_join_operation(info)

    def test_no_matches_still_requires_a_typed_layout(self):
        self.assertEqual(checked_join_operation(empty_join()), "physical")
        for field, values in (("shared", [[[False, 0]], [[0, 0], [0, 0]], [[0, 1]], [[0, 0, 0]], [[2, 0]]]),
                              ("distinct", [[[-1, 1]], [[0, 1]], [[1, 1]], [[0, False]], [[0, 4]]]),
                              ("output", [[-1], [True], [False], [99], [0, 0]])):
            for value in values:
                info = empty_join()
                info["layout"][field] = info["join"]["context"]["layout"][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    checked_join_operation(info)
        for value in (True, -1, 16, 1.0, "1"):
            info = empty_join()
            info["inputs"][0]["rows"][0]["values"][1] = value
            with self.assertRaises(ValueError):
                checked_join_operation(info)
        for change in (dict(before="later"), dict(cutoff=True), dict(layout=dict(empty_join()["layout"], output=[False])),
                       dict(types=dict(left=["Color"], right=["Color"]))):
            info = empty_join()
            info["join"]["context"].update(change)
            with self.assertRaises(ValueError):
                checked_join_operation(info)

    @unittest.skipUnless(os.getenv("TDDE_TYPED_JOINS"), "Requires original typed relation operations")
    def test_original_join_inputs_and_all_projections(self):
        from hashlib import sha256
        public = Path(os.environ["TDDE_TYPED_JOINS"])
        files = json.loads((public / "artifact-index.json").read_bytes())["files"]
        events = [json.loads(f.read_bytes()) for f in (public / "events").glob("*.json")]
        sequence = {e["event_id"]: e["sequence"] for e in events if e["completion"] == "confirmed"}
        seen = set()
        routes = set()
        examples = {}
        for item in files:
            name = Path(item["path"])
            if name.parent != Path("public/learning/operations"):
                continue
            raw = (public / "learning/operations" / name.name).read_bytes()
            self.assertEqual((len(raw), sha256(raw).hexdigest()), (item["bytes"], item["sha256"]))
            op = json.loads(raw)
            if op["operation"] != "Join" or not op.get("body"):
                continue
            self.assertEqual(name.stem, item["sha256"])
            self.assertNotIn(name.stem, seen)
            seen.add(name.stem)
            info = op["body"]
            if "maintenance" in info["join"]:
                self.assertEqual(op["cutoff"], info["scope"][1])
            self.assertLessEqual(sequence[info["scope"][1]], sequence[op["cutoff"]])
            self.assertTrue(all(sequence[ref] <= sequence[op["cutoff"]] for ref in info["sources"]))
            checked_join_operation(info)
            routes.add(info["backend"])
            if info["join"]["pairs"] and any(node["kind"] == "or" for node in info["proof"].values()):
                examples.setdefault("alternatives", info)
            if "maintenance" not in info["join"] and info["join"]["left"]:
                examples.setdefault("direct", info)
        self.assertLessEqual({"index", "scan", "empty_input"}, routes)
        self.assertEqual(set(examples), {"alternatives", "direct"})
        for info in examples.values():
            rows = info["inputs"][0]["rows"]
            rows.insert(0, dict(rows[0], witness="superseded"))
            with self.assertRaises(ValueError):
                checked_join_operation(info)
            rows.pop(0)
            info["join"]["context"]["before"] += "-unrelated"
            with self.assertRaises(ValueError):
                checked_join_operation(info)
