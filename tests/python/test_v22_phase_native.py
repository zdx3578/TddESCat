"""Native answers must bind every phase to the same pre-action evidence."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_phase_native import stream, confirm
from tests.bench.v22_phase_projection import commitments, prepare
from tests.python.test_v22_phase_projection import request


class Native(TestCase):
    def setUp(self):
        self.raw = request()
        self.ticket = prepare(self.raw, commitments(self.raw))
        self.before = "t"
        self.native = dict(rule=self.ticket["rule"], before=self.before, command=self.ticket["command"],
                           reads=self.ticket["reads"], rows=self.ticket["rows"])

    def test_every_native_clause_is_verified_not_only_the_output_colour(self):
        self.assertEqual(confirm(self.ticket, self.before, self.native), 2)
        for field, value in (("candidate", [1, 1]), ("status", "withdrawn"), ("sources", ["s"]),
                             ("projection", {}), ("phase", 0), ("members", [[0, 0]]), ("joint_sources", [])):
            bad = deepcopy(self.native)
            bad["rows"][0][field] = value
            with self.assertRaisesRegex(ValueError, "native"):
                confirm(self.ticket, self.before, bad)
        for altered in (dict(self.native, before="q"), dict(self.native, rows=self.native["rows"][1:])):
            with self.assertRaisesRegex(ValueError, "native"):
                confirm(self.ticket, self.before, altered)

    def test_only_measured_history_precedes_the_query(self):
        rows = [dict(event="s", response=dict(frame=[[[1, 1]]])),
                dict(event="t", action=(2, -1, -1), response=dict(frame=[[[2, 2]], [[3, 3]], [[1, 1]]])),
                dict(event="next", action=(2, -1, -1), response=dict(frame=[[[4, 4]]]))]
        report = [dict(step=2, plan=self.ticket)]
        prompts = list(stream(rows, report))
        self.assertEqual([cmd["op"] for cmd, _ in prompts], ["begin", "observe", "prepare"])
        request, ticket = prompts[-1]
        self.assertEqual(set(request), {"op", "command", "before"})
        self.assertEqual(ticket, self.ticket)
        self.assertNotIn("next", str(prompts))
        rows[1]["event"] = "wrong"
        with self.assertRaisesRegex(ValueError, "prefix"):
            list(stream(rows, report))
