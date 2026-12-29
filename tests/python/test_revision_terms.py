from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from unittest import TestCase

from scripts.v14_public_prefix import expand_effect_verdicts, expand_revision_terms, read_public_check
from scripts.v14_public_validation import materialized_revisions, revision_ledger, revision_witnesses, semantic_digest


class RevisionTerms(TestCase):
    def test_grounded_ports_authenticate_unread_meanings_without_materializing_them(self):
        from tests.bench.v14_numeric_process import grounded_inputs
        term = dict(code="x", ports=[1], guard=[])
        meaning = dict(numeric=dict(slots=[[1] * 1025]))
        digest = semantic_digest(dict(numeric=[[term] * 1025]))
        change = dict(parent_meaning=meaning, replacement_meaning=meaning,
                      parent_semantics=digest, replacement_semantics=digest)
        effect = dict(family="translation", values=[1, 2])
        evidence = dict(event_ref="e", before_ref="b", effects=[effect])
        receipt = dict(evidence=evidence, revisions=[change],
                       revision_terms=dict(format="mechanism-numeric-terms/v1", count=2050, terms=[term]))
        with TemporaryDirectory() as tmp:
            original, derived = Path(tmp) / "original", Path(tmp) / "derived"
            bindings = derived / "learning" / "a"
            bindings.mkdir(parents=True)
            (bindings / "observations.json").write_text(json.dumps(
                dict(bindings=dict(port=dict(event_ref="e", role_slots=[[3, 4]], effects=[effect])))))
            (original / "events").mkdir(parents=True)
            (original / "checks").mkdir()
            (original / "events" / "e.json").write_text(json.dumps(dict(command_ref="c", before_ref="b")))
            check = original / "checks" / "c.json"
            check.write_text(json.dumps(receipt))
            with patch("scripts.v14_public_prefix._copy_json_tree", side_effect=AssertionError):
                self.assertEqual(grounded_inputs(derived, original=original),
                                 {"e": [["(link $3 $4 (vec i1 i2))"] * 2]})
            evidence["before_ref"] = "other"
            check.write_text(json.dumps(receipt))
            self.assertFalse(grounded_inputs(derived, original=original))
            change["replacement_semantics"] = "0" * 64
            check.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "meaning changed"):
                grounded_inputs(derived, original=original)

    def test_audit_headers_stream_all_occurrences_and_only_expand_refuted_queries(self):
        terms = [dict(code='行,"\\\n' + str(i), ports=[True, i], guard=[dict(b=None, a="é")])
                 for i in range(2)]
        columns = [[], [1, 2] * 513, [1], []]
        front = dict(条件=["甲", -2.5], numeric=dict(slots=columns), a=[None, []], z=3)
        actual = dict(front, numeric=[[terms[i - 1] for i in seq] for seq in columns])
        digest = semantic_digest(actual)
        row = dict(parent_meaning=front, replacement_meaning=front, parent_semantics=digest,
                   replacement_semantics=digest, refuted_queries=[], event_ref="event")
        check = dict(revisions=[row, dict(row, refuted_queries=["q"])],
                     revision_terms=dict(format="mechanism-numeric-terms/v1", count=4108, terms=terms))
        raw = json.dumps(check).encode()
        full = read_public_check(None, "unused", raw=raw)
        partial = read_public_check(None, "unused", raw=raw, revision_headers=True)
        header, challenge = partial["revisions"]
        self.assertNotIn("parent_meaning", header)
        self.assertNotIn("replacement_meaning", header)
        self.assertEqual(challenge, full["revisions"][1])
        self.assertEqual(full["revisions"][0]["parent_meaning"], actual)
        self.assertEqual(revision_ledger(full["revisions"], sha256(raw).hexdigest()),
                         revision_ledger(partial["revisions"], sha256(raw).hexdigest()))
        with self.assertRaises(ValueError):
            revision_ledger(partial["revisions"], None)
        challenge["parent_meaning"]["numeric"][1][0]["ports"].clear()
        self.assertEqual(challenge["replacement_meaning"], actual)
        header["refuted_queries"].append("q")
        with self.assertRaises(ValueError):
            revision_ledger(partial["revisions"], sha256(raw).hexdigest())
        for value in (True, 0, 1.0, -1, 2, 3):
            damaged = json.loads(raw)
            damaged["revisions"][0]["parent_meaning"]["numeric"]["slots"][1][0] = value
            with self.assertRaises(ValueError):
                expand_revision_terms(damaged, revision_headers=True)
        for mutator in (
            lambda m: m["numeric"]["slots"][1].reverse(),
            lambda m: m["numeric"]["slots"][1].__setitem__(514, 2),
            lambda m: m["numeric"]["slots"].pop(),
            lambda m: m["条件"].append(1),
        ):
            damaged = json.loads(raw)
            mutator(damaged["revisions"][0]["replacement_meaning"])
            with self.assertRaisesRegex(ValueError, "meaning changed"):
                expand_revision_terms(damaged, revision_headers=True)
        single = dict(check, revisions=[row], revision_terms=dict(check["revision_terms"], count=2054))
        with patch("scripts.v14_public_prefix._copy_json_tree", side_effect=AssertionError):
            self.assertEqual(len(expand_effect_verdicts(single, None, None, revision_headers=True)["revisions"]), 1)

    def test_ledger_reopens_the_exact_numeric_receipt_once_per_event(self):
        term = dict(code="y", ports=["n"], guard=[])
        meaning = dict(numeric=[[term]*601])
        key = semantic_digest(meaning)
        ref = dict(numeric=dict(slots=[[1]*601]))
        original = [dict(event_ref="event", domain_continuous=True, withdrawn="prior", replacement="next",
                         refuted_queries=[q], parent_meaning=ref, replacement_meaning=ref,
                         parent_semantics=key, replacement_semantics=key) for q in ("a", "b")]
        raw = json.dumps(dict(revisions=original,
                              revision_terms=dict(format="mechanism-numeric-terms/v1", count=2404,
                                                  terms=[term]))).encode()
        expanded = read_public_check(None, "unused", raw=raw)["revisions"]
        ports = [dict(version="prior", semantics=key, port=1, status="refuted", ref=x, adopted=True)
                 for x in ("a", "b")]
        extra = [dict(domain_continuous=False, reason="endpoint", parent_meaning={}, replacement_meaning={})]
        literal = dict(event="event", command="cmd", verified_ports=ports,
                       **revision_ledger(expanded, None, extra))
        entry = dict(event="event", command="cmd", verified_ports=ports,
                     **revision_ledger(expanded, sha256(raw).hexdigest(), extra))
        self.assertEqual(literal["revisions"], expanded+extra)
        self.assertLess(len(json.dumps(entry)), len(json.dumps(literal)))
        with TemporaryDirectory() as path:
            public = Path(path)
            (public/"events").mkdir()
            (public/"checks").mkdir()
            origin = public/"events/event.json"
            origin.write_text(json.dumps(dict(event_id="event", command_ref="cmd")))
            file = public/"checks/cmd.json"
            file.write_bytes(raw)
            recovered = materialized_revisions(public, entry)
            self.assertEqual(recovered, literal["revisions"])
            recovered[0]["parent_meaning"]["numeric"][0][0]["code"] = "new"
            self.assertEqual(recovered[0]["replacement_meaning"], meaning)
            with patch("scripts.v14_public_validation.read_public_check", wraps=read_public_check) as opened:
                self.assertEqual(revision_witnesses([entry], public=public), revision_witnesses([literal]))
                self.assertEqual(opened.call_count, 1)
            for mutation in ("order", "omit", "action", "count", "identity", "alias"):
                damaged = deepcopy(entry)
                if mutation == "order":
                    damaged["revisions"][:2] = reversed(damaged["revisions"][:2])
                elif mutation == "omit":
                    del damaged["revisions"][1]
                elif mutation == "action":
                    damaged["command"] = "foreign"
                elif mutation == "count":
                    damaged["revision_source"]["count"] = True
                elif mutation == "identity":
                    damaged["revisions"][0]["parent_semantics"] = "0"*64
                else:
                    damaged["revisions"][0]["refuted_queries"] = ["b"]
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    materialized_revisions(public, damaged)
            file.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "source changed"):
                revision_witnesses([entry], public=public)
            with self.assertRaises(ValueError):
                revision_witnesses([entry])

    def test_shared_syntax_preserves_positions_across_ports_and_lineages(self):
        terms = [dict(code=str(i), ports=["v"], guard=[["test", i]]) for i in range(2)]
        meaning = dict(effect="a", numeric=[terms * 1025, [], terms[:1]])
        digest = semantic_digest(meaning)
        ref = dict(effect="a", numeric=dict(slots=[[1, 2] * 1025, [], [1]]))
        change = dict(parent_meaning=ref, replacement_meaning=ref, parent_semantics=digest, replacement_semantics=digest)
        table = dict(format="mechanism-numeric-terms/v1", count=4102, terms=terms)
        packed = dict(revision_terms=table, revisions=[change])
        result = expand_revision_terms(packed)
        self.assertEqual(result, dict(revisions=[dict(change, parent_meaning=meaning, replacement_meaning=meaning)]))
        # The small explicit verdict list has no sealed dispatch table.
        raw = dict(packed, effect_query_checks=[dict(query_ref="q")])
        expected = dict(result, effect_query_checks=raw["effect_query_checks"])
        self.assertEqual(expand_effect_verdicts(raw, None, None), expected)
        self.assertEqual(read_public_check(None, "unused", raw=json.dumps(raw)), expected)
        self.assertIs(expand_effect_verdicts(expected, None, None), expected)
        for altered in (dict(raw, revision_terms=dict(table, count=4103)),
                        dict(revisions=[change], effect_query_checks=[])):
            with self.assertRaises(ValueError):
                expand_effect_verdicts(altered, None, None)
            with self.assertRaises(ValueError):
                read_public_check(None, "unused", raw=json.dumps(altered))
        result["revisions"][0]["parent_meaning"]["numeric"][0][0]["ports"][0] = "foreign"
        self.assertEqual(result["revisions"][0]["replacement_meaning"], meaning)
        with self.assertRaisesRegex(ValueError, "Missing numeric revision catalog"):
            expand_revision_terms(dict(revisions=[change]))
        for value in (0, True, -1, 2, 1.0, 3):
            bad = deepcopy(packed)
            bad["revisions"][0]["parent_meaning"]["numeric"]["slots"][0][0] = value
            with self.assertRaises(ValueError):
                expand_revision_terms(bad)
        for update in (dict(count=4103), dict(format="invalid"), dict(terms=terms[::-1]), dict(terms=terms * 2),
                       dict(terms=terms + [dict(terms[0], code="2")])):
            with self.assertRaises(ValueError):
                expand_revision_terms(dict(packed, revision_terms=dict(table, **update)))
