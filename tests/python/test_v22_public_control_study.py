"""The formal sample may not be trimmed after a signed source declares its choices."""
import unittest

from tests.bench.v22_public_control_study import population, installed


class Study(unittest.TestCase):
    def test_preview_and_formal_cannot_be_interchanged(self):
        public = dict(source=dict(formal=True, games=["a"], build="version"), games={"a": {}})
        population(public, "version", False)
        with self.assertRaises(ValueError):
            population(public, "changed", False)
        with self.assertRaises(ValueError):
            population(public, "version", True)
        archived = dict(public, source=dict(public["source"], formal=False))
        population(archived, "version", True)
        with self.assertRaises(ValueError):
            population(archived, "version", False)

    def test_original_end_and_counts_must_survive_shipping(self):
        src = dict(build="known")
        member = dict(prefix="r", commitment="proof", counts=dict(rounds=dict(actions=8),
                        selected=dict(same_members=1)))
        sample = dict(game="game", build="known", source_prefix="r", counted=8, commitment="proof",
                      cases=[dict(category="same_members", step=5)])
        installed(src, "game", sample, member)
        for key, change in (("game", "alien"), ("source_prefix", "other"), ("cases", []), ("counted", 9)):
            with self.assertRaises(ValueError):
                installed(src, "game", dict(sample, **{key: change}), member)


if __name__ == "__main__":
    unittest.main()
