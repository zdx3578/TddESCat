"""A joint observation can have both payable and dependent component readers."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS
from scripts.v14_public_validation import semantic_digest
from scripts.v22_growth_readers import dependent_motions, measured


class MixedComponentTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("learning/cognitive-journal", "blobs", "predictions"):
            (self.root / folder).mkdir(parents=True)

    def blob(self, item):
        raw = json.dumps(item).encode()
        ref = sha256(raw).hexdigest()
        (self.root / "blobs" / ref).write_bytes(raw)
        return ref

    def build(self, *, contrary=False, moved_port=False, corrupt_basis=False, forged_read=False):
        nodes = []

        def put(row):
            nodes.append(row)
            return ["ref", len(nodes)]

        def named(**values):
            return put(["named", list(values), list(values.values())])

        def array(values):
            return put(["array", 1, [len(values)], values, None])

        def wire(value):
            return array([wire(v) for v in value]) if isinstance(value, list) else value

        event = dict(event_id="e", before_ref="b", command_ref="c", action=dict(id=1), sequence=2,
                     dispatch=dict(before_response="pre", decision_sha256="signed"))
        prior = dict(frame=[[[1, 1, 0, 2, 0, 2, 0, 3, 0, 4], [0]*10]])
        data = dict(frame=[[[0, 0, 0, 2, 0, 2, 0, 7, 0, 4], [1, 1]+[0]*8],
                           [[0, 0, 0, 0, 2, 0, 0, 7, 0, 5], [1, 1]+[0]*8]])
        effects = [dict(family="translation", before=[[0, 0, 1], [1, 0, 1]], after=[[0, 1, 1], [1, 1, 1]],
                        values=[0, 1], changed=[[0, 0], [0, 1], [1, 0], [1, 1]],
                        context=dict(unmatched_before=1, stationary=0))]
        for x, old, new in ((7, 3, 7), (9, 4, 5)):
            effects.append(dict(family="pigment", before=[[x, 0, old]], after=[[x, 0, new]],
                                changed=[[x, 0]], values=[old, new], context={}))
        evidence = dict(effects=effects, event_ref="e", before_ref="b", action=event["action"], complete=False,
                        alternatives=["intermediate_frames_require_separate_interpretation"],
                        public_delta=dict(response_trace=[dict(response_frame=0, changed_pixels=5),
                                                          dict(response_frame=1, changed_pixels=4)]))
        claims, fragments, declarations, rows, values = [], [], [], {}, {}
        cases = (("translation", [[3, 0, 2]], [0, 0], None), ("pigment", [[7, 0, 3]], 7, 7),
                 ("translation", effects[0]["before"], [0, 0] if contrary else [0, 1], [0, 1]),
                 ("pigment", [[9, 0, 4]], 5, 5))
        for i, (kind, basis, value, actual) in enumerate(cases, 1):
            ref, independent = str(i), i <= 2
            q = dict(query_ref=ref, definition="d", definition_version="v", qualification="q",
                     semantic_digest="s", channel=f"{kind}-{basis[0][0]}-0", context="j", before_ref="b",
                     phase=-1, window="final", port=i, value=value, operand=basis, guard="proven", holds=True,
                     semantics="sufficient", action=dict(id=1), numeric_scope=None, expression=None,
                     definition_reads=["reader"], reads=["b"], source_slice="src" if independent else None,
                     binding="bind" if independent else None)
            declarations.append(q)
            values["claim-"+ref] = {key: q[key] for key in EFFECT_CLAIM_FIELDS}
            frozen = dict(q, value=wire(value), independent_port=independent,
                          operand_digest=semantic_digest([] if corrupt_basis and i == 1 else basis))
            if moved_port and i == 1:
                frozen["port"] = 4
            if forged_read and i == 3:
                frozen["independent_port"] = True
            claims.append(named(**frozen))
            fragments.append(named(family=["symbol", kind], expected=wire(value), basis=wire(basis)))
            verdict = "supported" if independent and actual is not None else "unknown"
            keys = ("query_ref", "channel", "context", "definition", "definition_version",
                    "semantic_digest", "phase", "window", "qualification")
            rows[ref] = dict({key: q[key] for key in keys}, event="e", actual=actual, raw_value=actual,
                             raw_effect=None if actual is None else actual == value, observable=actual is not None,
                             observation_reason="observed" if actual is not None else "local_receipt_incomplete",
                             independent=independent, status=verdict, agreement=verdict,
                             joint_status="refuted" if contrary else "unresolved", applicability="applicable")
        claim_set = put(["struct", 2, [array(claims)]])
        forecast = named(choice=named(fragments=array(fragments)), claims=claim_set)
        item = named(action=named(id=1), forecasts=array([forecast]))
        ticket = named(item=item, kind=["symbol", "action"], before="b", decision_sha256="signed")
        root = named(run=named(ticket=ticket))
        types = self.blob([["type", "Int64"], ["type", "FrozenReceiptClaims"]])
        graph = dict(root=root, page_size=128, nodes=len(nodes), types=types, pages=[self.blob(nodes)])
        manifest = dict(graph=graph, event="b", changes=dict(phase="dispatch"), sequence=1, response="pre")
        (self.root/"learning/cognitive-journal/b-dispatch.json").write_text(json.dumps(dict(manifest=self.blob(manifest))))
        prediction = dict(predicted_values=values, event_reads=["b"], query_scope=list(values))
        (self.root/"predictions/c.json").write_text(json.dumps(prediction))
        check = dict(effect_query_checks=list(rows.values()), evidence=evidence)
        return self.root, event, check, declarations, rows, {"reader"}, prior, data

    def test_missing_independent_sibling_blocks_only_dependent_readers(self):
        for contrary in (True, False):
            args = self.build(contrary=contrary)
            deferred = dependent_motions(*args)
            self.assertEqual(deferred, {"3", "4"})
            observed = [measured(q, args[4][q["query_ref"]], args[2]["evidence"]["effects"], *args[-2:],
                                 deferred=deferred) for q in args[3]]
            self.assertEqual(observed, [None, True, None, None])
            self.assertFalse(dependent_motions(*args[:5], set(), *args[6:]))

    def test_reject_changed_value_membership_and_invented_independence(self):
        for field in ("moved_port", "corrupt_basis", "forged_read"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                dependent_motions(*self.build(**{field: True}))
        args = self.build()
        for key, field, value in (("1", "observable", True), ("2", "status", "unknown"),
                                  ("3", "agreement", "supported"), ("4", "independent", True),
                                  ("4", "raw_effect", False), ("3", "raw_value", [False, True]), ("2", "joint_status", "refuted")):
            copy = deepcopy(args)
            copy[4][key][field] = value
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                dependent_motions(*copy)
        with self.assertRaises(ValueError):
            args[-1]["frame"][0][0][5] = 0
            dependent_motions(*args)

    def test_no_erasing_observed_sibling_or_claiming_a_match_as_authority(self):
        for index in (0, 1, 2):
            args = self.build()
            args[2]["evidence"]["effects"].pop(index)
            with self.subTest(index=index), self.assertRaises(ValueError):
                dependent_motions(*args)
        args = self.build()
        args[2]["evidence"]["effects"].append(deepcopy(args[2]["evidence"]["effects"][1]))
        self.assertRaises(ValueError, dependent_motions, *args)
        args = self.build()
        args[3][0]["operand"][0][0] = 5
        self.assertRaises(ValueError, dependent_motions, *args)
