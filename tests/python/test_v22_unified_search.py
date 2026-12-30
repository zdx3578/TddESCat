"""Public-only checks of the search observer and the native contract."""
import unittest
from scripts import v22_unified_search as search


class SearchObserver(unittest.TestCase):
    def test_minima_are_invariant_to_names_and_distinguish_missing_values(self):
        # Occurrence ordinals are witnesses and never features.
        old = [1, 1, 1, 1]
        raw = [(), ((1, 2),), ((2, 2),), ((1, 3),)]
        shared = [1, 2, 2, 2]
        self.assertEqual(search.minima(old, shared, raw, 2), [[1, 2]])
        self.assertEqual(search.minima(old, [1, 2, 3, 4], raw, 2), [[]])
        self.assertEqual(search.minima(old, shared, [(), (), (), ()], 2), [])
        self.assertRaises(ValueError, search.minima, old, [1, 2], raw, 2)

    def test_unknown_is_not_a_negative(self):
        self.assertIsNone(search.minima([1, 1], [1, 1], [None, ()], 2))

    def test_no_alias_can_count_the_same_causal_opportunity_twice(self):
        self.assertEqual(search.count_chains([]), {})

    def test_aliases_keep_the_real_opportunity_count(self):
        row = dict(event="e", unified_search=dict(occurrence="a", counts=dict(observed=1, delivered=1)))
        self.assertEqual(search.count_chains([row, row, dict(event="z")]), dict(observed=1, delivered=1))

    def test_check_every_optimal_program_even_when_one_is_enough(self):
        from scripts.v22_search_proofs import check_proof, canonical
        from scripts.v22_operational import digest
        raw = [((1, 3),), ((2, 4),), ()]
        parent = [1, 1, 1]
        shared = [1, 1, 1]
        self.assertEqual(search.minima(parent, shared, raw, 2), [[1], [2]])
        proof = dict(status="ready", good=[], conflicts=[dict(fields=[], witness=[1, 2], split=[1, 2])])
        for i in (1, 2):
            name = f"projection_{i}"
            proof["good"].append(dict(fields=[i], image=digest(canonical(raw)),
                                      steps=[dict(role=name, inputs=["streams", "size"], version=1),
                                             dict(role="image", inputs=["parent", "shared", name], version=1)]))
        self.assertEqual(check_proof(proof, parent, shared, raw, 2), [[1], [2]])
        for tampering in (dict(good=proof["good"][:1]), dict(conflicts=[]),
                          dict(conflicts=[dict(fields=[], witness=[1, 1], split=[])])):
            self.assertRaises(ValueError, check_proof, dict(proof, **tampering), parent, shared, raw, 2)
        proof["good"][0]["steps"][0]["inputs"].append("answer")
        self.assertRaises(ValueError, check_proof, proof, parent, shared, raw, 2)

    def test_waiting_interest_is_scoped_by_command_prior_and_actual_members(self):
        from types import SimpleNamespace
        requests = search.Requests()
        row = dict(prior=1, sites=[1, 3], status="inseparable", conflict=[1, 2])
        reader = dict(anchor="a", reads=["a", "b", "c"], rows=[row], command=[6, 11, 12])
        issue = dict(reader, mode="full", requests=requests.before(reader, "full"))
        self.assertEqual(issue["requests"][0]["conflict"], ["b", "c"])
        self.assertFalse(requests.before(reader, "no_discovery"))
        result = requests.settle(issue, reader, SimpleNamespace(event="d"))
        known = dict(reader, reads=[*reader["reads"], "d"], rows=[dict(row, status="known", conflict=None, value=2)])
        self.assertFalse(requests.before(dict(known, command=[6, 11, 13]), "full"))
        follow = requests.before(known, "full")
        self.assertEqual(follow[0]["old"], result[0]["id"])
        out = requests.settle(dict(known, mode="full", requests=follow), known, SimpleNamespace(windows=[[2, 3, 1]]))
        self.assertEqual((out[0]["status"], out[0]["tested"], out[0]["correct"]), ("refuted", 2, 1))
        self.assertFalse(requests.before(known, "full"))

    def test_unknown_erased_price_and_unversioned_mode_are_rejected(self):
        from unittest.mock import patch
        charges = {s: dict(elapsed_ns=1, allocated=10, compile_ns=0) for s in search.STAGES}
        self.assertEqual(search.cost_summary(charges)["added_ns"], len(charges)-1)
        charges["solve"]["elapsed_ns"] = False
        self.assertRaises(ValueError, search.cost_summary, charges)
        with patch.object(search, "supplied", return_value=True):
            row = dict(unified_search_mode="full", unified_search_build="f", unified_search_version=1)
            self.assertEqual(search.declaration("c", row, "f"), "full")
            for x in (dict(unified_search_mode="x"), dict(unified_search_build="other"),
                      dict(unified_search_version=True)):
                self.assertRaises(ValueError, search.declaration, "c", dict(row, **x), "f")
        with patch.object(search, "supplied", return_value=False):
            self.assertRaises(ValueError, search.declaration, "c", row, "f")
