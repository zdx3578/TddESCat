import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zlib

from scripts.v14_public_prefix import (
    EFFECT_QUESTION_LIST_CODEC, QUERY_BRANCH_CODEC, decode_public_decision,
    expand_query_branches, public_decision_matches,
)


def sample():
    rows = [dict(definition=f"p{i}", raw=2**85+i, reads=["same"]*160) for i in range(7)]
    raw = json.dumps(rows).encode()
    key = hashlib.sha256(raw).hexdigest()
    entry = dict(bytes=len(raw), payload=zlib.compress(raw).hex())

    def binding(action, values):
        proof = dict(command=action, effects=[dict(port=1, branches=values)])
        return dict(action=action, rejections=[dict(evidence=None), dict(evidence=proof, reason="blocked")])

    def packet(values):
        bindings = [binding(i, values) for i in (1, 3)]
        return dict(query_batch=dict(attempts=[dict(bindings=bindings, version="original")]))

    frozen = packet(dict(query_branch_list=key))
    frozen["query_branch_storage"] = dict(codec=QUERY_BRANCH_CODEC, entries={key: entry})
    return packet(rows), json.dumps(frozen).encode(), key


def branches(record, i):
    binding = record["query_batch"]["attempts"][0]["bindings"][i]
    return binding["rejections"][1]["evidence"]["effects"][0]["branches"]


class QueryBranchInventory(unittest.TestCase):
    def test_old_and_new_independent_callers(self):
        logical, data, _ = sample()
        self.assertIs(expand_query_branches(logical), logical)
        self.assertEqual(decode_public_decision(None, data), logical)
        frozen = json.loads(data)
        decision = expand_query_branches(frozen)
        self.assertEqual(decision, logical)
        self.assertEqual(frozen, json.loads(data))
        self.assertTrue(public_decision_matches(None, data, decision))
        self.assertTrue(public_decision_matches(None, data, frozen))
        branches(decision, 1)[0]["reads"][0] = "mutation"
        self.assertEqual(branches(decision, 0), branches(logical, 0))
        self.assertFalse(public_decision_matches(None, data, decision))

    def test_independently_restored_question_lists_and_branches(self):
        logical, data, _ = sample()
        values = ["fa"*32, "03"*32, "fa"*32]
        payload = b"".join(bytes.fromhex(v) for v in values)
        key = hashlib.sha256(payload).hexdigest()
        storage = dict(codec=EFFECT_QUESTION_LIST_CODEC, entries={key: len(values)})
        reason = "distinguish_effect_definitions"
        physical = dict(question_contracts=[dict(subject=dict(effect_question_list=key), reason=reason)],
                        effect_question_storage=storage)
        plain = dict(question_contracts=[dict(subject=values, reason=reason)])
        record = json.dumps(dict(json.loads(data), **physical)).encode()
        with TemporaryDirectory() as d:
            public = Path(d)
            (public / "blobs").mkdir()
            self.assertTrue(public_decision_matches(public, record, dict(logical, **physical)))
            (public / "blobs" / key).write_bytes(payload)
            for item in (logical, json.loads(data)):
                for question in (physical, plain):
                    self.assertTrue(public_decision_matches(public, record, dict(item, **question)))
            self.assertEqual(decode_public_decision(public, record), dict(logical, **plain))

    def test_mutated_branch_stores_and_missing_references(self):
        _, data, key = sample()
        for edit in (lambda s: s.update(codec="other"), lambda s: s["entries"].clear(),
                     lambda s: s["entries"].update(extra=s["entries"][key]),
                     lambda s: s["entries"][key].update(bytes=True),
                     lambda s: s["entries"][key].update(bytes=65536),
                     lambda s: s["entries"][key].update(payload="00"),
                     lambda s: s["entries"][key].update(payload=s["entries"][key]["payload"] + "00")):
            frozen = json.loads(data)
            edit(frozen["query_branch_storage"])
            with self.assertRaises(ValueError):
                expand_query_branches(frozen)
        frozen = json.loads(data)
        del frozen["query_branch_storage"]
        with self.assertRaises(ValueError):
            expand_query_branches(frozen)
        for edit in (dict(query_branch_list="1"*64), dict(extra=1), dict(query_branch_list=[key])):
            frozen = json.loads(data)
            branches(frozen, 1).update(edit)
            with self.assertRaises(ValueError):
                expand_query_branches(frozen)

    def test_reordered_complete_payload_is_not_its_old_digest(self):
        logical, data, key = sample()
        raw = json.dumps(branches(logical, 0)[::-1]).encode()
        frozen = json.loads(data)
        frozen["query_branch_storage"]["entries"][key]["payload"] = zlib.compress(raw).hex()
        with self.assertRaisesRegex(ValueError, "Changed query branches"):
            expand_query_branches(frozen)
