"""A physical page may contain retired tasks with reused queue slots."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.bench.v21_probe_projection import project


class CurrentQueues(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base/"blobs").mkdir()
        (self.base/"learning/cognitive-journal").mkdir(parents=True)

    def store(self, value):
        encoded = json.dumps(value).encode()
        key = sha256(encoded).hexdigest()
        (self.base/"blobs"/key).write_bytes(encoded)
        return key

    def archive(self, *, both=False):
        def ref(index):
            return ["ref", index]
        types = self.store([["type", name] for name in
                            ("OnlineKnowledge", "RelationConstructionBank", "RelationConstructionFrontier")])
        labels = ["family", "front", "seeds", "base_question"]+[f"role{i}" for i in range(6)]
        task = ["named", labels, [["symbol", "translation"], ref(8), ref(7), "x"]+[None]*6]
        capture = [
            ["named", ["run"], [ref(2)]],
            ["named", ["state"], [ref(3)]],
            ["named", ["knowledge"], [ref(4)]],
            ["struct", 1, [ref(5)]], ["struct", 2, [ref(6)]],
            ["dict", 4, [["x", ref(9)]]+([["y", ref(10)]] if both else [])],
            ["array", 4, [1], [ref(11)], False],
            ["struct", 3, ["question", "catalog", ref(12), ref(13), None, ref(13)]],
            task, task,
            ["named", ["signature", "library", "program", "prediction_probe"],
             [ref(12), ref(13), "read", "published"]],
            ["dict", 4, [["scope", "same"]]], ["array", 4, [0], [], False],
        ]
        head = self.store(dict(graph=dict(page_size=128, nodes=len(capture), pages=[self.store(capture)],
                                          types=types, root=ref(1))))
        (self.base/"learning/cognitive-journal/latest").write_text(json.dumps(dict(manifest=head)))

    def test_retired_owner_is_not_a_second_active_queue(self):
        self.archive()
        output = self.base/"result"
        with redirect_stdout(StringIO()):
            with self.assertRaisesRegex(ValueError, "shared mutable task queue"):
                project(self.base, "latest", output)
            project(self.base, "latest", output, current_tasks=True)
        counts = json.loads(output.read_bytes())["summary"]["counts"]
        self.assertEqual([counts[key] for key in ("probes", "queues", "current_tasks", "late_queues", "initial_queues")], [1]*5)

    def test_shared_live_queue_still_rejected(self):
        self.archive(both=True)
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "shared mutable task queue"):
            project(self.base, "latest", self.base/"result", current_tasks=True)

    def test_partially_scanned_owner_population_rejected(self):
        self.archive()
        with self.assertRaisesRegex(ValueError, "full directory"):
            project(self.base, "latest", self.base/"result", 1, current_tasks=True)
