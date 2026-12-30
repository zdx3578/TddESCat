"""Bind a co-served failure to its pre-action evidence and any withdrawn attempt."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import v22_authority, v22_commitment, v22_step_contract
from scripts.v22_operational import digest


def companion(question="repair", event="lost"):
    return dict(question=question, source="relation", reason="revise_failed_trace",
                subject=["revise_failed_trace", [4, -1, -1], [], [], dict(event=event, attribution="unresolved")],
                before_ref="restart", action={"id": 4}, queries=[], model=None, revision_input=event)


def ticket(*rows):
    return dict(command_id="c000000036", action={"id": 4}, before_ref="restart",
                public_relation_task=dict(intent="test_preparation_omission"),
                question_contracts=list(rows), task_arbitration={"served": [c["question"] for c in rows]})


class RevisionInput(unittest.TestCase):
    def test_signed_producer_owns_the_switch(self):
        evidence = {}
        with patch("scripts.v22_capabilities.snapshot", side_effect=lambda _, tags: evidence.update(tags) or tags):
            self.assertTrue(v22_step_contract.revision_inputs("complete-failure-consumer"))
        with patch("scripts.v22_capabilities.snapshot", return_value={}):
            self.assertFalse(v22_step_contract.revision_inputs("legacy-no-failure-consumer"))
        for path in evidence:
            with self.subTest(path=path), patch("scripts.v22_capabilities.snapshot",
                    return_value={k: v for k, v in evidence.items() if k != path}), self.assertRaises(ValueError):
                v22_step_contract.revision_inputs("broken-failure-" + path)

    def test_native_rights_bind_owner_in_issuer_order(self):
        choice = ticket(companion("z"), companion("a"))
        choice["generated_route"] = dict(reads=["base"], scope=digest(["base"]))
        expected = [digest(["base"]), digest(["revision_input", "z", "lost"]),
                    digest(["revision_input", "a", "lost"])]
        self.assertEqual(v22_authority.rights(choice), [dict(kind=5, scope=None, version=v, count=0) for v in expected])

    def test_missing_foreign_or_duplicated_sources(self):
        c = companion()
        self.assertEqual(v22_authority.revision_sources(ticket(c), expected=True), [("repair", "lost")])
        with self.assertRaises(ValueError):
            v22_authority.revision_sources(ticket(c), expected=False)
        for broken in (ticket(dict(c, revision_input="other")), ticket(dict(c, source="foreign")),
                       ticket(dict(c, reason="other")), ticket(dict(c, queries=["borrowed"])), ticket(c, c),
                       ticket(dict(c, model={"fitted": True})), dict(ticket(c), task_arbitration={"served": []}),
                       dict(ticket(c), public_relation_task={"intent": "revise_failed_trace"})):
            with self.subTest(choice=broken), self.assertRaises(ValueError):
                v22_authority.rights(broken)
        c.pop("revision_input")
        self.assertEqual(v22_authority.revision_sources(ticket(c), expected=False), [])
        with self.assertRaises(ValueError):
            v22_authority.revision_sources(ticket(c), expected=True)
        selected = dict(ticket(c), public_relation_task={"intent": "revise_failed_trace"})
        self.assertEqual(v22_authority.revision_sources(selected, expected=True), [])

    def test_only_original_unsigned_attempt_may_lose_its_source(self):
        cause = dict(reason="revision_input", question="repair", previous="lost", current=None, excluded=["lost"])
        c = companion()
        self.assertEqual(self.replay(ticket(c), ticket(), cause), 1)
        self.assertEqual(self.replay(ticket(c), ticket(companion("later", "new")), cause), 1)
        for before, after, change in (
            (ticket(c), ticket(), dict(question="other")), (ticket(c), ticket(), dict(unpaid=True)),
            (ticket(c), ticket(), dict(current="lost")), (ticket(c), ticket(), dict(excluded=[])),
            (ticket(c), ticket(), dict(previous="replaced", excluded=["replaced"])), (ticket(c, c), ticket(), {}),
            (ticket(dict(c, revision_input="other")), ticket(), {}),
            (ticket(c), ticket(companion("new-owner")), {}),
            (ticket(c), ticket({k:v for k,v in c.items() if k != "revision_input"}), {}),
        ):
            with self.subTest(change=change, before=before, after=after), self.assertRaises(ValueError):
                self.replay(before, after, dict(cause, **change))

    def replay(self, before, after, cause):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            body = json.dumps(before).encode()
            key = hashlib.sha256(body).hexdigest()
            (path/"blobs").mkdir()
            (path/"blobs"/key).write_bytes(body)
            slot = before["command_id"]
            directory = path/"learning"/"unsent"/"revisions"/slot
            directory.mkdir(parents=True)
            row = dict(version=1, sent=False, slot=slot, before="restart", action=before["action"],
                       decision=key, cause=deepcopy(cause))
            (directory/"c000000001.json").write_text(json.dumps(row))
            event = dict(command_ref=slot, before_ref="restart", dispatch=dict(decision_sha256="sent"))
            return v22_commitment.audit_unsent(path, dict(after, unsent_revisions=[row]), event, {})
