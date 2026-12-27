"""Public witness, search and cross-language replay checks."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from scripts.v21_effect_invention import InventionAudit, validate_route
from scripts.v21_read_generation import ReadGenerationAudit, source_scope, read_cases, unedited


def verify_cycles(records, *, comparisons=None, factorized=False):
    audit = ReadGenerationAudit(compare_uses=comparisons is not None, factorized=factorized)
    for row in records:
        audit.verify(row["packet"], row["source"], row["groups"], row["routes"],
                     invalid=set(row["invalid"]), ports=row["ports"])
    if comparisons is not None:
        comparisons.update(audit.comparisons())
    return audit.report()


class ReadGenerationTests(unittest.TestCase):
    def test_unknown_origin_and_shared_predecessor(self):
        rows = [dict(event="one", before="pre"), dict(event="two", before="other")]
        groups = dict(one="a", pre="c")
        self.assertFalse(source_scope(rows, groups)["known"])
        groups["two"] = "b"
        a = source_scope(rows, groups)
        self.assertEqual(a["support"], ["a", "b", "c", "one", "other", "pre", "two"])
        audit = ReadGenerationAudit()
        audit.sources[a["root"]] = dict(support=a["support"], ids=[])
        later = source_scope([dict(event="next", before="pre")], dict(next="d"))
        self.assertEqual(audit.choice(later, set())[1:3], ("shared", [a["root"]]))
        self.assertEqual(audit.choice(later, {"one"})[-1], [a["root"]])

    def test_cannot_reorder_counterexamples_or_divert_charges(self):
        table = {(0, 0): ((1, 0, 0), {1: {1}}), (1, 0): ((1, 1, 0), {2: {1}}),
                 (1, 1): ((1, 2, 0), {2: {1}})}
        route = dict(locations=3, distinct=3, ambiguous=0, value=2,
                     conflict=[dict(left=[1, 0, 0], right=[1, 2, 0], selected=[], cut=[1, 2])])
        with self.assertRaisesRegex(ValueError, "first phase"):
            validate_route(route, 3, table)
        route.update(work=14, selected=[1], conflict=[dict(selected=[], cut=[1, 2, 3])])
        ports = [dict(cost=1, inputs=[]) for _ in range(4)]
        counts, examples = read_cases(unedited(), dict(root="a"), 1, [route, route], ports=ports)
        self.assertEqual((counts["states"], len(examples)), (10, 1))
        with self.assertRaisesRegex(ValueError, "work"):
            read_cases(unedited(), dict(root="a"), 1, [dict(route, work=8)], ports=ports)

    def test_contract_precedes_loading_frames(self):
        for factor, claimed in ((1, 0), (0, 1), (True, 1), (1, True), (2, 2)):
            session = dict(effect_invention_version=1, read_generation_version=1,
                           confirmation_source_version=2, frozen=False, read_factor_version=factor)
            decision = dict(read_generation_version=1, read_factor_version=claimed)
            with self.assertRaisesRegex(ValueError, "read factor protocol"):
                InventionAudit().verify(session, decision, {}, {}, None, None)
        for options in (dict(frozen=True), dict(frozen=False, read_generation_version=True),
                        dict(frozen=False, confirmation_source_version=1), dict(frozen=False)):
            session = dict(effect_invention_version=1, read_generation_version=1,
                           confirmation_source_version=2) | options
            with self.assertRaisesRegex(ValueError, "generator protocol"):
                InventionAudit().verify(session, dict(effect_invention={}), dict(effect_invention={}), {}, None, None)


if __name__ == "__main__":
    emitted = json.loads(Path(sys.argv[1]).read_bytes())
    costs = {}
    report = verify_cycles(emitted, comparisons=costs)
    assert report == verify_cycles(emitted)
    assert len(report["grants"]) == 2
    first = emitted[0]["packet"]
    if "execution" in first:
        verified = verify_cycles(emitted, factorized=True)
        assert verified["grants"] == report["grants"]
        assert first["questions"] == 2 and len(first["sources"]) == 1
        assert first["execution"]["reused"] and verified["counts"]["reused_rounds"] > 0
        for field in ("missing", "representative", "charge", "order"):
            changed = deepcopy(emitted)
            current = changed[0]["packet"]
            if field == "missing":
                current.pop("execution")
            elif field == "representative":
                current["execution"]["reused"][0][1] += 1
            elif field == "charge":
                current["execution"]["executed"]["states"] += 1
            else:
                current["execution"]["reused"].reverse()
            try:
                verify_cycles(changed, factorized=True)
            except ValueError:
                continue
            raise AssertionError("Forged execution "+field)
    parent, child = costs["publications"]
    assert child["prior"] == parent["definition"] and child["parent"] == parent["child"]
    used = {row["order"]: row for row in costs["applications"]}
    assert sorted(used) == [9, 10, 11, 12, 13, 14, 16, 18, 20]
    assert used[13]["before"] == parent["child"] and used[13]["after"] == child["child"]
    assert all(used[i]["grant"] == parent["definition"] for i in (9, 12, 14, 16))
    assert all(used[i]["grant"] == child["definition"] for i in (13, 18, 20))
    assert costs["charged"] == costs["compared"] == 9 and costs["outcomes"] == {"reduced": 9}
    assert [costs["matched_costs"][arm]["states"] for arm in ("parent", "child")] == [39, 24]
    for change in ("epoch", "proof", "sources", "counters", "program", "order", "scope"):
        wrong = deepcopy(emitted)
        altered = wrong[12]["packet"]
        altered[change] = wrong[0]["packet"][change]
        assert altered[change] != emitted[12]["packet"][change]
        try:
            verify_cycles(wrong)
        except ValueError:
            continue
        raise AssertionError(change)
    print(json.dumps(report, sort_keys=True))
