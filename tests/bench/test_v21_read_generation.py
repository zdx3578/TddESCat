"""Public witness, search and cross-language replay checks."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python/src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.v21_effect_invention import InventionAudit, validate_route
from scripts.v21_read_generation import ReadGenerationAudit, source_scope, read_cases, unedited


def verify_cycles(records, *, comparisons=None, factorized=False, opportunity=False, health=None):
    audit = ReadGenerationAudit(compare_uses=comparisons is not None, factorized=factorized, opportunity=opportunity)
    for row in records:
        audit.verify(row["packet"], row["source"], row["groups"], row["routes"],
                     invalid=set(row["invalid"]), ports=row["ports"])
        if health is not None:
            event = audit.last["event"]
            before = audit.last["before"]
            def issue(ref, prior, reading):
                health.accept(dict(event_id=ref, command_ref=ref, action=dict(id=1), before_ref=prior),
                              (dict(event_id=prior), dict(game_id="fixture")), reading)
            if health.previous is not None:
                issue(before, health.previous, None)
            issue(event, before, audit.last)
    if comparisons is not None:
        comparisons.update(audit.comparisons())
        if health is not None:
            from types import SimpleNamespace
            from scripts.v22_read_health import measured_methods, method_counts
            inspected, charged = measured_methods(SimpleNamespace(reader=audit, read_health=health))
            assert charged == comparisons
            assert method_counts(inspected)["method_used"] == len(charged["applications"])
    return audit.report()


def opportunity_cycles(records):
    """Verify skipped roots, independent later uses, and ancestor withdrawals."""
    totals = {}
    from scripts.v22_read_health import ReadHealth
    health = ReadHealth()
    report = verify_cycles(records, comparisons=totals, factorized=True, opportunity=True, health=health)
    if len(report["grants"]) != 3 or report["counts"]["no_opportunity"] < 2:
        raise AssertionError("Missing read opportunity trajectory")
    first, second, third = totals["publications"]
    applications = {row["order"]: row for row in totals["applications"]}
    grants = health.report()["grants"]
    stats = health.report()["counts"]
    latest = grants[third["definition"]]
    events = {step["event"]: step["sample"] for step in health.steps if step["sample"]}
    if not (latest["local"] and latest["eligible"] == latest["reasons"]["used"]
            and events["f15"]["work"]["status"] == "reduced"
            and events["f16"]["reasons"][third["definition"]] == "withdrawn"
            and events["f17"]["reasons"][third["definition"]] == "withdrawn"
            and events["f21"]["reasons"][third["definition"]] == "parent_unavailable"
            and events["f18"]["work"] is None
            and events["f19"]["reasons"][third["definition"]] == "used"
            and events["f20"]["reasons"][third["definition"]] == "shared"
            and stats["used"] == stats["local_reuse"] == len(applications)
            and stats["assessed"] == stats["opportunities"] + report["counts"]["no_opportunity"]
            and stats["opportunities"] == report["counts"]["opportunity_roots"]):
        raise AssertionError("Detached read health")
    pair = applications[10]["pairs"][0]
    if (events["f10"]["questions"] != 2 or len(applications[10]["pairs"]) != 2 or
            events["f10"]["work"]["child"]["states"] != pair["child"]["states"]):
        raise AssertionError("Double-counted a shared search")
    if (third["prior"] != second["definition"] or third["through"] != 14
            or applications[14]["grant"] != second["definition"]
            or applications[15]["grant"] != third["definition"]
            or applications[16]["grant"] != second["definition"]
            or applications[17]["grant"] != first["definition"] or 18 in applications
            or applications[19]["grant"] != third["definition"]):
        raise AssertionError("Incorrect post-validation consumer")
    if any(records[i-1]["packet"]["scope"]["root"] in third["roots"] for i in (10, 13)):
        raise AssertionError("Screened material received a vote")
    if applications[15]["pairs"][0]["status"] != "reduced":
        raise AssertionError("Third edit not consumed by actual search")
    for fault in ("missing", "cost", "witness", "source", "premature", "selector", "skip", "revoke"):
        wrong = deepcopy(records)
        skip = wrong[9]["packet"]
        first_test = wrong[0]["packet"]
        if fault == "missing":
            skip.pop("opportunity")
        elif fault == "cost":
            skip["opportunity"]["conclusions"] += 1
        elif fault == "witness":
            skip["opportunity"]["witness"] = first_test["opportunity"]["witness"]
        elif fault == "source":
            skip["sources"] = []
        elif fault == "premature":
            wrong[13]["packet"]["proof"] = third["definition"]
        elif fault == "selector":
            first_test["opportunity"]["witness"]["selectors"].append(8)
        elif fault == "skip":
            first_test["decision"]["status"] = "no_opportunity"
        else:
            wrong[17]["invalid"] = []
        try:
            verify_cycles(wrong, factorized=True, opportunity=True)
        except ValueError:
            continue
        raise AssertionError("Incorrect opportunity accepted " + fault)
    try:
        verify_cycles(records, factorized=True)
    except ValueError:
        return report
    raise AssertionError("Accepted downgraded read opportunity protocol")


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
    if len(sys.argv) == 3:
        report["opportunity"] = opportunity_cycles(json.loads(Path(sys.argv[2]).read_bytes()))
    print(json.dumps(report, sort_keys=True))
