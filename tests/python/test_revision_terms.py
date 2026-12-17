from copy import deepcopy
import json
from unittest import TestCase

from scripts.v14_public_prefix import expand_effect_verdicts, expand_revision_terms, read_public_check
from scripts.v14_public_validation import semantic_digest


class RevisionTerms(TestCase):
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
