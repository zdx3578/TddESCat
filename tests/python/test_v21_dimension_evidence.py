"""Recheck admitted effects and correlations without running a solver or dispatching commands."""
from copy import deepcopy
import unittest

from scripts.v21_queries import components, digest, verify_dimension_evidence


FRAME = [[3, 3, 0, 4], [3, 3, 0, 0]]
GROUPS = components(FRAME)


def motion():
    support = [[x, y, 3] for x in range(2) for y in range(2)]
    return dict(port=1, family="translation", signature=dict(name="translation", role="support",
                unit="screen-pixel", version=1, comparison="none"),
                binding=dict(before=[0, 0], support=support, relative=False, click_origin=None),
                expression=dict(trained_unit=1, bound_unit=2, delta=[1, 0]), expected=[2, 0],
                rows=None, branches=[], reads=[], gaps=[], complete=True)


def count(color=4):
    signature = dict(name="count", role="members", unit="discrete-component", version=1, comparison="none")
    cells = next(cells for c, cells in GROUPS if c == color)
    x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
    template = sorted([[x - x0, y - y0, color] for x, y in cells])
    source = dict(template=template, include_displays=True, exclusions=[], visibility=[])
    instance = digest(["all-visible-component-count", template])
    quantity = dict(instance=instance, unit=signature["unit"], before=1, capacity=None)
    binding = dict(**quantity, source=dict(source, meters=[]), reads=[])
    slots = {f"component-count/color/{i}": int(i in (0, 3, 4)) for i in range(16)}
    state = dict(slots=slots, features={**slots, "value": 1, "role-members": 1, "command": 1})
    contract = dict(**quantity, family="count", source=source, state=state, meters=[],
                    component_palette=list(range(16)), language={})
    search = dict(grammar_revision=2, cursor="3", claims=2, events=["e-training"],
                  obligations=dict(indistinguishable=[], missing=[]))
    branches = []
    for i, code in enumerate(("1", "17")):
        expr = dict(code=code, ports=[], guard=[])
        branches.append(dict(definition=digest([instance, expr]), expression=expr, applicable="proven",
                             status="read", raw=i, value=i, reads=["e-training"], definitions=[]))
    return dict(port=2, family="count", signature=signature, binding=binding, contract=contract,
                expected=None, branches=branches, reads=["e-training"], gaps=["value_conflict"],
                known_bounds=[0, 1], search=search, complete=True)


def refusal():
    joint = dict(gap=None, complete=True,
                 rows=[dict(port=2, branch=i + 1, values=[[2, 0], i]) for i in range(2)])
    evidence = dict(rule="observed-e-training", references=[], command=[1, -1, -1], before_ref="prior",
                    window="final", use="exact", truth="unknown_truth", reason="competing_measurement_successors",
                    effects=[motion(), count()], reads=["e-training", "prior"], joint=joint, gaps=["value_conflict"])
    return dict(reason=evidence["reason"], evidence=evidence)


class DimensionEvidence(unittest.TestCase):
    def replay(self, rejection):
        verify_dimension_evidence(rejection, FRAME, GROUPS, dict(id=1), 0, "prior")

    def rejected(self, rejection):
        with self.assertRaises(ValueError):
            self.replay(rejection)

    def test_rejection_is_not_joint_incompleteness(self):
        item = refusal()
        self.replay(item)
        e = item["evidence"]
        self.assertIsNone(e["effects"][1]["expected"])
        self.assertTrue(e["joint"]["complete"])
        self.assertEqual(e["truth"], "unknown_truth")
        self.replay(dict(reason="local_counterexample", evidence=None))
        self.rejected(dict(reason=item["reason"], evidence=None))

    def test_signature_and_scope_cannot_be_relabelled(self):
        for port in (0, 1):
            for field, value in (("role", "other"), ("name", "selection"), ("unit", "cell"),
                                 ("version", 2), ("version", True), ("comparison", "subset")):
                with self.subTest(port=port, field=field, value=value):
                    item = refusal()
                    item["evidence"]["effects"][port]["signature"][field] = value
                    self.rejected(item)
        for field, value in (("use", "plan"), ("window", "first"), ("truth", "proven"),
                             ("command", [True, -1, -1]), ("before_ref", "other"),
                             ("reads", ["prior"]), ("gaps", [])):
            item = refusal()
            item["evidence"][field] = value
            self.rejected(item)

    def test_motion_is_recomputed_before_combination(self):
        for mutation in (
            lambda m: m["binding"].update(before=[1, 0]),
            lambda m: m["binding"]["support"][0].__setitem__(2, 4),
            lambda m: m["binding"]["support"].append([0, 0, 3]),
            lambda m: m["expression"].update(bound_unit=1),
            lambda m: m["expression"].update(trained_unit=3),
            lambda m: m.update(expected=[1, 0]),
            lambda m: m.update(complete=False),
        ):
            item = refusal()
            mutation(item["evidence"]["effects"][0])
            self.rejected(item)
        item = refusal()
        e = item["evidence"]
        e["effects"][0]["expected"] = [1, 0]
        for row in e["joint"]["rows"]:
            row["values"][0] = [1, 0]
        self.rejected(item)

    def test_joint_receipt_must_preserve_the_exact_branch_rows(self):
        for mutation in (
            lambda e: e["effects"].reverse(),
            lambda e: e["effects"][0].update(port=True),
            lambda e: e["joint"].update(complete=False),
            lambda e: e["joint"]["rows"].pop(),
            lambda e: e["joint"]["rows"].reverse(),
            lambda e: e["joint"]["rows"][0].update(branch=2),
            lambda e: e["joint"]["rows"][0].update(port=1),
            lambda e: e["joint"]["rows"][0].update(values=[[2, 0], False]),
            lambda e: e["joint"].update(gap="duplicate_channel"),
        ):
            item = refusal()
            mutation(item["evidence"])
            self.rejected(item)

    def test_numeric_dependencies_bounds_and_identity(self):
        for mutation in (
            lambda f: f.update(known_bounds=[0, 2]),
            lambda f: f["branches"][0].update(value=False),
            lambda f: f["branches"][0].update(definition="wrong"),
            lambda f: f["branches"][0].update(definitions=["invented"]),
            lambda f: f["branches"][0].update(reads=["future"]),
            lambda f: f["binding"]["source"].update(include_displays=False),
            lambda f: f["search"].update(events=["changed"]),
            lambda f: f.update(complete=False),
        ):
            item = refusal()
            mutation(item["evidence"]["effects"][1])
            self.rejected(item)

    def test_multiple_varying_ports_do_not_create_a_cartesian_product(self):
        item = refusal()
        e = item["evidence"]
        e["effects"].append(dict(count(3), port=3))
        e["joint"] = dict(rows=[], complete=False, gap="unlinked_successors")
        e["gaps"].append("unlinked_successors")
        self.replay(item)
        e["joint"].update(rows=[dict(values=[[2, 0], 0, 1])], complete=True)
        self.rejected(item)

    def test_missing_and_duplicated_channels(self):
        item = refusal()
        e = item["evidence"]
        m = e["effects"][0]
        m.pop("expression")
        m.pop("rows")
        m.update(binding=None, expected=None, complete=False, gaps=["missing_binding"])
        e["joint"] = dict(rows=[], complete=False, gap="missing_binding")
        e["gaps"] = ["missing_binding", "value_conflict", "missing_binding"]
        e["reason"] = item["reason"] = "incomplete_effect_binding"
        self.replay(item)
        m["complete"] = True
        self.rejected(item)
        item = refusal()
        e = item["evidence"]
        e["effects"].append(dict(motion(), port=3))
        e["joint"] = dict(rows=[], complete=False, gap="duplicate_channel")
        e["gaps"].append("duplicate_channel")
        self.replay(item)

    def test_search_without_any_admitted_expression_remains_open(self):
        item = refusal()
        e = item["evidence"]
        e["effects"][1].update(branches=[], known_bounds=None, gaps=["no_expression"], complete=False)
        e["joint"] = dict(rows=[], complete=False, gap=None)
        e["gaps"] = ["no_expression"]
        self.replay(item)
        e["joint"]["complete"] = True
        self.rejected(item)


def verify_recorded_dimensions(public):
    """Reseal modified attempt copies to test semantics beyond the version digest."""
    import json

    from scripts.v14_public_prefix import expand_effect_question_lists, public_blob, read_public_check
    from scripts.v21_queries import audit, load, verify_batch, wire_hash

    tested = set()
    for row in audit(public)["trace"]:
        event = load(public / "events" / (row["event"] + ".json"))
        name = event["command_ref"] + ".json"
        previous = load(public / "events" / (event["before_ref"] + ".json"))
        prior, response = [json.loads(public_blob(public, x["response_blob"])) for x in (previous, event)]
        check = read_public_check(public, name)
        original = expand_effect_question_lists(public, load(
            public / "decisions" / name, event["dispatch"]["decision_sha256"]))
        for target, reason in (("signature", "dimension signature"), ("joint", "Joint dimensions"),
                               ("branch", "Quantity expression"), ("port", "effect port")):
            if target in tested:
                continue
            decision = deepcopy(original)
            batch = decision["query_batch"]
            candidate = next(((a, r["evidence"], effect) for a in batch["attempts"]
                              for b in a["bindings"] for r in b["rejections"] if r["evidence"]
                              for effect in r["evidence"]["effects"]
                              if (target != "branch" or effect["branches"])), None)
            if candidate is None:
                continue
            attempt, evidence, effect = candidate
            if target == "signature":
                effect["signature"]["unit"] = "wrong"
            elif target == "joint":
                evidence["joint"]["complete"] = not evidence["joint"]["complete"]
            elif target == "branch":
                effect["branches"][0]["definition"] = "wrong"
            else:
                effect["port"] += 1
            attempt["version"] = wire_hash(dict(context=batch["context"], bindings=attempt["bindings"],
                                                 reason=attempt["reason"]))
            with unittest.TestCase().assertRaisesRegex(ValueError, reason):
                verify_batch(decision, check, event, prior, response)
            tested.add(target)
        if len(tested) == 4:
            break
    if len(tested) != 4:
        raise ValueError("Need a public prefix with numeric branches to test all dimensions")
    return sorted(tested)


if __name__ == "__main__":
    unittest.main()
