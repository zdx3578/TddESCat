import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_click_queries import check_click_queries
from scripts.v21_query_endpoints import verify_source
from tests.python import test_v21_query_endpoints as examples


class ClickQuery(unittest.TestCase):
    def test_typed_command_and_resumption(self):
        example = examples.QueryEndpoints()
        example.setUp()
        click = dict(id=6, x=3, y=2)
        example.build(click, support=False)
        example.binding["action"] = click
        request = example.row["request"]
        request.update(action=click, site=dict(kind="object", point=[3, 2]))
        example.batch["click_query_version"] = 1
        verify_source(example.row, example.binding, example.reader, example.batch, [example.offer])
        request["site"]["point"] = [2, 2]
        with self.assertRaises(ValueError):
            verify_source(example.row, example.binding, example.reader, example.batch, [example.offer])
        with self.assertRaises(ValueError):
            check_click_queries(dict(transfer=False, click_query_version=1, attempts=[]), click, [[0]])

    @unittest.skipUnless(os.environ.get("TDDE_CLICK_QUERY_CASE"), "Julia click question binding")
    def test_exact_public_support(self):
        case = json.loads(Path(os.environ["TDDE_CLICK_QUERY_CASE"]).read_text())
        rows = case["attempts"]
        batch = dict(attempts=rows, transfer=False, click_query_version=1)
        chosen = dict(id=6, x=0, y=0)
        check_click_queries(batch, chosen, case["frame"])
        for key in ("point", "kind", "component", "alternatives"):
            altered = deepcopy(batch)
            altered["attempts"][0]["request"]["site"][key] = "changed"
            with self.assertRaises(ValueError):
                check_click_queries(altered, chosen, case["frame"])
        with self.assertRaises(ValueError):
            check_click_queries(dict(batch, attempts=rows+rows[:1]), chosen, case["frame"])
        with self.assertRaises(ValueError):
            check_click_queries(batch, case["action"], case["frame"])
