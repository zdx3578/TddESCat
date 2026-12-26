from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import v22_cap_extensions as extensions
from tests.bench.v22_constructions import compare, glue, independent, reference


class PartialObservations(unittest.TestCase):
    def test_holes_never_turn_into_a_total_section(self):
        a = reference([1, 0, 1, 0], [1, 0, 0, 2])
        self.assertEqual((a["status"], a["values"], a["union"]), ("partial", [1, 0, 1, 2], [1, 3, 4]))
        b = reference([1, 1, 0], [0, 2, 2])
        self.assertEqual((b["status"], b["values"], b["conflicts"]), ("conflict", [1, 0, 2], [2]))
        with self.assertRaises(ValueError):
            glue(lambda *args: [1, 1, 0, 1, 1, 2, 1], [2], [1])
        with self.assertRaises(ValueError):
            reference([], [])

    def test_rebinding_is_not_an_isomorphism_by_default(self):
        row = [[3, 3, 2, 2], [1, 2, 3], [1, 1, 2], [1, 1, 2], [1, 2]]
        first, details = independent([row])
        self.assertEqual((first, details[:4]), ([], [2, 2, 0, 0]))
        wrong = [*row[:-1], [2, 2]]
        self.assertEqual(independent([row, wrong])[0], [2, 1, 1, 2])
        with self.assertRaises(ValueError):
            independent([[*row[:-1], [3, 2]]])
        with self.assertRaises(ValueError):
            compare(lambda *args: [1, 0, 0, 0, 3, 0]+details, [row], 1)

    def test_pinned_release_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root/"pkg/extension"
            pkg.mkdir(parents=True)
            (pkg/"code.g").write_text("stable")
            entry = dict(tree=extensions.tree(pkg))
            with patch.object(extensions, "location", return_value=root), \
                    patch.object(extensions, "packages", return_value={"extension": entry}):
                self.assertEqual(extensions.identify()["package_root"], tmp)
                (pkg/"code.g").write_text("different")
                with self.assertRaisesRegex(ValueError, "changed native"):
                    extensions.identify()
                (pkg/"link").symlink_to("code.g")
                with self.assertRaisesRegex(ValueError, "unexpected link"):
                    extensions.tree(pkg)
