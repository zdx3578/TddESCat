"""Check the queued catalog against its immutable public graph before comparing answers."""
import json
import os
from pathlib import Path
import unittest

from scripts.v18_numeric_dispatch import DispatchGraph
from tests.bench.v19_seed_projection import digest, seed


def graph(wire):
    nodes = wire["nodes"]
    pages = [nodes[i:i + 1024] for i in range(0, len(nodes), 1024)]
    blobs = {digest(data): json.dumps(data).encode() for data in [wire["types"], *pages]}
    descriptor = dict(root=wire["root"], nodes=len(nodes), page_size=1024, types=digest(wire["types"]),
                      pages=list(map(digest, pages)))
    return DispatchGraph(descriptor, blobs.__getitem__)


class CatalogTests(unittest.TestCase):
    def test_changed_library_shape_program_or_active_template_rejected(self):
        signature = dict(arity=2)
        library = ["definition"]
        stamp = digest(["typed-output-template-v1", "translation", "program", signature, library])
        wire = {
            "root": ["ref", 1], "types": [],
            "nodes": [["named", ["signature", "program", "library", "catalog_template"],
                       [["ref", 2], "program", ["ref", 3], stamp]],
                      ["dict", 0, [["arity", 2]]], ["array", 0, [1], library, False],
                      ["array", 0, [1], library, False]],
        }

        def read(family="translation", owner=3, active=False):
            view = graph(wire)
            return seed(view, view.root, family, [None, None, None, ["ref", owner]], {}, active=active)

        self.assertEqual(read()["signature"], digest(["program", signature]))
        for change in [dict(family="count"), dict(owner=4), dict(active=True)]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "catalog template"):
                read(**change)
        for i, value in [(1, "other"), (3, "wrong")]:
            row = wire["nodes"][0][2]
            saved, row[i] = row[i], value
            with self.assertRaisesRegex(ValueError, "catalog template"):
                read()
            row[i] = saved
        wire["nodes"][1][2][0][1] = 1
        with self.assertRaisesRegex(ValueError, "catalog template"):
            read()

    def test_julia_graph_when_available(self):
        filename = os.environ.get("TDDE_CATALOG_CASE")
        if not filename:
            return
        view = graph(json.loads(Path(filename).read_bytes()))
        root = view.named(view.root)
        front = view.struct(root["front"], "RelationConstructionFrontier", 16)
        family = view.value(root["family"])

        def read(name):
            return [seed(view, ref, family, front, {}) for ref in view.vector(root[name])]

        self.assertNotEqual(root["a"], root["b"])
        self.assertEqual(len(read("a")), 2)
        self.assertEqual(read("a"), read("eager"))
        self.assertEqual(read("a"), read("b"))
        for left, right in zip(view.vector(root["a"]), view.vector(root["b"]), strict=True):
            self.assertEqual(view.named(left)["signature"], view.named(right)["signature"])
            self.assertIn("catalog_template", view.named(left))
