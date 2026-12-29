"""Independent joint settlement with actual content-addressed dispatch pages."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS
from scripts.v22_health import identity
from scripts.v22_joint_settlement import pending_quantity_refs, quantity_expectation
from tests.bench.v22_guard_images import check_users, revision_links


class JointSettlement(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "learning/cognitive-journal").mkdir(parents=True)
        (self.root / "blobs").mkdir()

    def blob(self, value):
        raw = json.dumps(value).encode()
        ref = sha256(raw).hexdigest()
        (self.root / "blobs" / ref).write_bytes(raw)
        return ref

    def build(self, *, empty=False, empty_last=False, invisible=False, refuted=False,
              broken_projection=False, independent=False):
        nodes = []

        def put(row):
            nodes.append(row)
            return ["ref", len(nodes)]

        def named(**fields):
            return put(["named", list(fields), list(fields.values())])

        def vector(items):
            return put(["array", 1, [len(items)], items, None])

        self.event = dict(event_id="e", before_ref="b", command_ref="c", action=dict(id=1), sequence=2,
                          dispatch=dict(before_response="pre", decision_sha256="signed"))
        before = dict(frame=[[[1, 0, 2]]])
        after = dict(frame=[[[0 if invisible else 1, 0, 2]]])
        self.rows, self.queries, self.values = {}, [], {}
        fragments, claims = [], []
        for port in (1, 2):
            template = [[0, 0, port]]
            instance = identity(["all-visible-component-count", template])
            channel = "count-" + instance
            key = identity(["version", port, channel])
            source = dict(template=template, include_displays=True, exclusions=[],
                          visibility=[[0, 0, 1]] if invisible and port == 1 else [])
            scope = dict(family="count", unit="discrete-component", instance=instance, capacity=None, source=source)
            self.values["numeric-scope-"+key] = scope
            forecasts = ([] if empty else [1] if invisible else [1, 2]) if port == 1 else [2 if refuted else 1]
            if empty_last:
                forecasts = [1] if port == 1 else []
            expected = forecasts[0] if len(forecasts) == 1 else None
            if broken_projection and port == 1:
                expected = 1
            images = vector([named(applicable=["enum", 1, 0], value=n) for n in forecasts])
            fragments.append(named(family=["symbol", "count"], expected=expected, instance=instance, images=images))
            for value in forecasts:
                ref = str(port) + str(value)
                q = dict(query_ref=ref, definition="d", definition_version="version", semantic_digest="meaning",
                         qualification="qualification", channel=channel, context="context", before_ref="b",
                         phase=-1, window="final", port=port, value=value, guard="proven", holds=True,
                         semantics="sufficient", action=dict(id=1), numeric_scope=key, expression=dict(code="1"),
                         definition_reads=[])
                self.queries.append(q)
                self.values["claim-"+ref] = {k: q[k] for k in EFFECT_CLAIM_FIELDS}
                claims.append(named(**q, independent_port=independent and port == 2))
                observed = not (invisible and port == 1)
                actual = 1 if observed else None
                self.rows[ref] = dict(query_ref=ref, event="e", actual=actual, raw_value=actual,
                    raw_effect=actual == value if observed else None, observable=observed,
                    observation_reason="observed" if observed else "unobserved_role", independent=False,
                    status="unknown", agreement="unknown", joint_status="refuted" if refuted else "unresolved",
                    applicability="applicable")
        claim_set = put(["struct", 2, [vector(claims)]])
        group = named(choice=named(fragments=vector(fragments)), claims=claim_set)
        item = named(action=named(id=1), forecasts=vector([group]))
        ticket = named(item=item, kind=["symbol", "action"], before="b", decision_sha256="signed")
        root = named(run=named(ticket=ticket))
        types = self.blob([["type", "Truth"], ["type", "FrozenReceiptClaims"]])
        graph = dict(root=root, page_size=128, nodes=len(nodes), types=types, pages=[self.blob(nodes)])
        manifest = dict(graph=graph, event="b", changes=dict(phase="dispatch"), sequence=1, response="pre")
        (self.root / "learning/cognitive-journal/b-dispatch.json").write_text(json.dumps(dict(manifest=self.blob(manifest))))
        self.args = self.root, self.event, self.queries, self.rows, before, after, self.rows.keys()

    def inspect(self):
        return pending_quantity_refs(*self.args, ticket=dict(predicted_values=self.values))

    def test_projection_keeps_zero_and_ignores_only_disproved_guards(self):
        self.assertEqual(quantity_expectation([(0, 0), (0, 0), (1, 4)]), 0)
        for alternatives in ([], [(0, 1), (2, 1)], [(0, 1), (0, 2)], [(0, 1), (0, None)], [(1, 3)]):
            self.assertIsNone(quantity_expectation(alternatives))
        for alternative in ((True, 2), (0, False), (3, 0)):
            with self.assertRaises(ValueError):
                quantity_expectation([alternative])

    def test_conflict_missing_role_empty_port_and_refuted_tuple(self):
        for kw, expected in (({}, {"11", "12", "21"}), (dict(invisible=True), {"21"}),
                             (dict(empty=True), {"21"}), (dict(empty_last=True), {"11"}),
                             (dict(refuted=True), {"11", "12", "22"})):
            self.build(**kw)
            self.assertEqual(self.inspect(), expected)
            for q in self.queries:
                ref = q["query_ref"]
                if ref not in expected:
                    continue
                proof = dict(event="e", scope=q["numeric_scope"], queries=[ref], expression=q["expression"])
                votes, first, failures = check_users({ref: (q, self.rows[ref])}, proof, 1, set(), deferred=expected)
                self.assertEqual((dict(votes), first, failures), (dict(dependent_unknown=1), None, set()))
                with self.assertRaisesRegex(ValueError, "missing independent"):
                    check_users({ref: (q, self.rows[ref])}, proof, 1, set())
                with self.assertRaisesRegex(ValueError, "unrelated"):
                    revision_links("e", [dict(event_ref="e", refuted_queries=[ref])], {}, {ref}, failures)

    def test_visibility_must_be_lost_in_the_recorded_frame(self):
        self.build(invisible=True)
        self.args[5]["frame"] = self.args[4]["frame"]
        self.assertFalse(self.inspect())

    def test_missing_last_port_still_blocks_a_vote_at_the_first_port(self):
        self.build(empty_last=True)
        self.assertFalse(pending_quantity_refs(None, *self.args[1:], ticket=dict(predicted_values=self.values)))
        self.rows["11"].update(status="supported", agreement="supported")
        with self.assertRaisesRegex(ValueError, "unsupported verdict"):
            self.inspect()
        self.rows["11"].update(joint_status="established")
        with self.assertRaisesRegex(ValueError, "changed joint observation"):
            self.inspect()

    def test_forged_abstention_or_support_cannot_change_its_family(self):
        for kw in (dict(broken_projection=True), dict(independent=True)):
            self.build(**kw)
            with self.assertRaises(ValueError):
                self.inspect()
        for field, value in (("status", "supported"), ("agreement", "refuted"), ("raw_effect", False),
                             ("joint_status", "refuted"), ("actual", True), ("raw_value", 2),
                             ("independent", True), ("event", "foreign")):
            self.build()
            self.rows["21"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.inspect()
        self.build()
        self.event["dispatch"]["decision_sha256"] = "later"
        with self.assertRaisesRegex(ValueError, "dispatch ticket"):
            self.inspect()
        self.build()
        self.values["claim-21"]["definition_version"] = "other"
        with self.assertRaisesRegex(ValueError, "foreign or repeated"):
            self.inspect()

    def test_dependent_exclusion_cannot_refute_a_guard(self):
        self.build()
        q = dict(self.queries[-1], guard="disproven", holds=False, semantics="total")
        row = dict(self.rows["21"], applicability="inapplicable")
        proof = dict(event="e", scope=q["numeric_scope"], queries=["21"], expression=q["expression"])
        exclusions = set()
        votes, first, failures = check_users({"21": (q, row)}, proof, 1, set(),
                                             deferred={"21"}, exclusions=exclusions)
        self.assertEqual((dict(votes), first, failures, exclusions), (dict(exclusion_unknown=1), None, set(), set()))
        with self.assertRaisesRegex(ValueError, "negative guard"):
            check_users({"21": (q, row)}, proof, 1, set())
        for field, value in (("status", "refuted"), ("observable", False), ("raw_value", False)):
            with self.assertRaisesRegex(ValueError, "invalid dependent"):
                check_users({"21": (q, dict(row, **{field: value}))}, proof, 1, set(), deferred={"21"})
