"""Malformed signatures or missing paid uses invalidate independent guard studies."""
from hashlib import sha256
from unittest import TestCase

from scripts.v22_guard_review import GuardReview
from scripts.v22_operational import digest


def setup():
    prior = dict(frame=[[[0, 0]]], available_actions=[1])
    ticket = dict(version=1, before="previous", command=[1, -1, -1], reads=["previous"], anchor="previous",
                  status="no_samples", extent=[1, 2], image=sha256(bytes(2)).hexdigest(),
                  repairs=[], rows=[], phases=[], untouched=2, order=dict(ports=[], edges=[]))
    ticket["seal"] = digest(ticket)
    actual = dict(event="next", source=ticket["seal"], status="settled", uses=[])
    return prior, ticket, actual


class Stream(TestCase):
    def test_binding_and_one_use_only(self):
        prior, ticket, actual = setup()
        observer = GuardReview()
        observer.prepare("previous", prior, ticket["command"], ticket)
        row = observer.settle("next", prior, actual, "continuous")
        self.assertEqual((row["step"], row["event"]), (1, "next"))
        self.assertEqual(observer.finish()["counts"]["paid"], 1)
        self.assertRaises(ValueError, observer.settle, "next", prior, actual, "continuous")

    def test_deleted_claims_or_rebound_to_foreign_prefix_invalidates_whole_case(self):
        prior, ticket, actual = setup()
        observer = GuardReview()
        self.assertRaises(ValueError, observer.prepare, "somewhere", prior, ticket["command"], ticket)
        self.assertRaises(ValueError, observer.prepare, "previous", prior, ticket["command"], None)
        observer.prepare("previous", prior, ticket["command"], ticket)
        self.assertRaises(ValueError, observer.finish)
        self.assertRaises(ValueError, observer.settle, "next", prior, dict(actual, uses=[{}]), "continuous")

    def test_reject_extra_answers_at_boundaries(self):
        prior, ticket, actual = setup()
        observer = GuardReview()
        observer.prepare("previous", prior, ticket["command"], ticket)
        self.assertRaises(ValueError, observer.settle, "next", prior, actual, "terminal")
