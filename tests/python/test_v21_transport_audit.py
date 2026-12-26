"""Recheck a supplied read program with new colours, game label and menu ids."""
import copy
import unittest

from scripts.v21_action_category import verify_ticket
from scripts.v21_process_audit import ProcessAudit
from scripts.v21_transport_audit import TransportAudit, check_settlement, contract, original_domain, projection


class RuntimeAudit(unittest.TestCase):
    def setUp(self):
        self.older = bytes([8, 6, 6, 6, 6, 6])
        self.before = bytes([6, 8, 6, 6, 6, 6])
        self.first = (3, -1, -1)
        self.command = (5, -1, -1)
        self.menu = [6, 5, 3, 7]
        self.game = "unpublished-x"
        library, policy = projection(self.game)
        row, = [p for p in policy["operators"] if p["ports"] == [0, 1]]
        self.assertEqual(row["power"], 2)
        steps = [[0, 0, 6, 8], [1, 0, 8, 6]]
        proof = dict(version=1, library=library, policy=policy["digest"], guard=policy["guard"]["proof"],
                     start="s", source="e", previous=list(self.first), program=row["proof"], ports=[0, 1],
                     power=2, items=[dict(offset=[1, 0], delta=[-1, 0], members=[[1, 0]], changes=steps)],
                     extra=copy.deepcopy(steps))
        net = [[0, *item] for item in steps]
        self.ticket = dict(version=48, transport=proof, reads=["s", "e"], category=None,
                           forecast=dict(command=list(self.command), predicted=2, edits=net,
                                         confirmed=[], expects_empty=False))
        self.review = TransportAudit()
        self.review.observe(self.first, "s", "e", self.older, True)

    def prepare(self, obj=None):
        self.review.prepare(self.ticket if obj is None else obj, self.game, "e", self.before, 3,
                            self.menu, self.command)

    def test_legal_rebinding_and_rejection(self):
        self.prepare()
        self.assertEqual(original_domain(self.ticket, {(0, 0, 6, 8), (1, 0, 8, 6), (0, 1, 6, 8)}), {(0, 1, 6, 8)})
        for field, value in (("previous", [4, -1, -1]), ("source", "future"), ("start", "e"),
                             ("power", 3), ("ports", [1, 0]), ("library", "unknown"),
                             ("program", "other"), ("policy", ""), ("guard", ""), ("extra", [])):
            bad = copy.deepcopy(self.ticket)
            bad["transport"][field] = value
            with self.assertRaises(ValueError):
                self.prepare(bad)
        self.menu.insert(0, 1)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_no_observation_no_invention(self):
        self.review.previous = None
        with self.assertRaises(ValueError):
            self.prepare()
        self.review.observe(self.command, "past", "a", self.before, True)
        self.review.observe(self.first, "a", "b", self.older, False)
        self.review.observe(self.first, "s", "e", self.older, True)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_missing_or_tainted_writes(self):
        blank = copy.deepcopy(self.ticket)
        blank["transport"] = None
        blank["forecast"].update(edits=[], predicted=0)
        with self.assertRaises(ValueError):
            self.prepare(blank)
        contaminated = copy.deepcopy(self.ticket)
        contaminated["forecast"]["confirmed"] = contaminated["forecast"]["edits"]
        with self.assertRaises(ValueError):
            self.prepare(contaminated)
        changed = copy.deepcopy(self.ticket)
        changed["transport"]["items"][0]["members"][0][0] = 2
        with self.assertRaises(ValueError):
            self.prepare(changed)

    def test_native_member_read_and_local_counterexample(self):
        eq = dict(basis=[[6, 6], [8, 8]], selected=[1, 2], weights=[1, 1])
        self.ticket["category"] = dict(equalizers=[eq])
        self.prepare()
        eq["selected"].pop()
        with self.assertRaises(ValueError):
            self.prepare()
        result = dict(status="settled", program=self.ticket["transport"]["program"],
                      hits=0, added=2, confirmed=[False])
        check_settlement(self.ticket, {"transport": result}, True, 3, self.before)
        with self.assertRaises(ValueError):
            check_settlement(self.ticket, {"transport": result}, True, 3, self.older)
        guard = {"transport": dict(status="boundary", program=result["program"])}
        check_settlement(self.ticket, guard, False, 3, None)

    def test_contract_consumes_pre_action_digest(self):
        session = dict(common_action_version=48, transport_library=contract())
        self.assertEqual(verify_ticket(self.ticket, session)["transport_added"], 2)
        with self.assertRaises(ValueError):
            verify_ticket(self.ticket, dict(session, transport_library=None))
        with self.assertRaises(ValueError):
            verify_ticket({k: v for k, v in self.ticket.items() if k != "transport"}, session)
        audit = ProcessAudit()
        audit.transport = self.review
        audit.reset()
        self.assertIsNone(audit.transport.previous)
        self.assertIn(self.first, audit.transport.experienced)


if __name__ == "__main__":
    unittest.main()
