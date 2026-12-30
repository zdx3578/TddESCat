"""A candidate selection never sees a closure before it establishes the original demand."""
import tempfile
import unittest
from pathlib import Path

from scripts.v22_operational import digest
from tests.bench.v22_public_control_sources import history_check, audit_report, publish, load, retained


class Source(unittest.TestCase):
    def stream(self):
        initial = digest(["sandbox"])
        move = (0, -1, -1)
        reply = dict(state="NOT_FINISHED")
        stream = [dict(event="reset", action=move, prefix=initial, response=reply),
                  dict(event="observe", action=(2, -1, -1), prefix=digest([initial, move, reply]), response=reply)]
        return stream, digest([stream[-1]["prefix"], stream[-1]["action"], reply])

    def test_complete_normalized_prefix_survives_shipping(self):
        history, prefix = self.stream()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"history.json.gz"
            pin = publish(path, dict(game="sandbox", prefix=prefix, history=history))
            data = load(path, pin)
            self.assertEqual(data["history"], history)
            with self.assertRaises(ValueError):
                publish(path, data)
            with self.assertRaises(ValueError):
                load(path, "tampered")

    def test_modified_intermediate_response_is_detected(self):
        history, prefix = self.stream()
        history_check("sandbox", history, prefix)
        history[0]["response"] = dict(state="WIN")
        with self.assertRaises(ValueError):
            history_check("sandbox", history, prefix)

    def test_no_authority_or_elsewhere_credited_scope(self):
        result = dict(source=dict(formal=True, games=["one", "two"]), games={"one": {}, "two": {}})
        audit_report(result)
        with self.assertRaises(ValueError):
            audit_report(dict(result, games={"one": {}}))
        with self.assertRaises(ValueError):
            audit_report(dict(result, source=dict(formal=False, games=["one", "two"])))

    def test_only_keep_the_union_of_all_needed_prefixes(self):
        history = list(range(50))
        items = [dict(index=16, category="preparation", continuation=[]),
                 dict(index=12, category="same_command", continuation=[1, 2, 3, 4])]
        self.assertEqual(retained(history, items), 18)
        self.assertEqual(retained(history, items[1:]), 17)
        self.assertEqual(retained(history, []), 0)
        self.assertEqual(retained(history, [dict(items[0], index=49)]), 50)


if __name__ == "__main__":
    unittest.main()
