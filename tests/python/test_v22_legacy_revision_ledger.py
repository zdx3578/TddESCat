from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.bench.v22_legacy_revision_ledger import compare, legacy_index, legacy_rows, pretty


class OriginalRevisionLedger(TestCase):
    def test_streamed_row_bytes_match_original_encoder_with_mixed_endpoint(self):
        terms = [dict(code="x", ports=[1, 2], guard=[]), dict(code="y", ports=[], guard=['"\\\n甲'])]
        columns = [[1, 2] * 258, [], [2]]
        packed = dict(effect="abc", numeric=dict(slots=columns), keys=[None, [], -1.3])
        expanded = dict(packed, numeric=[[terms[i-1] for i in seq] for seq in columns])
        row = dict(counterexamples=[], event_ref="event", parent_meaning=packed, ok=True, replacement_meaning=packed)
        full = dict(row, parent_meaning=expanded, replacement_meaning=expanded)
        endpoint = dict(kind="endpoint", reward=None)
        literal = [full, endpoint]
        self.assertEqual(b"".join(legacy_rows([row, endpoint], terms, 1)), pretty(literal, 8))
        self.assertEqual(b"".join(legacy_rows([], [], 0)), b"[]")
        record = dict(event="event", command="c0001", revisions=literal, prior_level_reuse=[])
        verification = dict(obligation_ledger=[record, dict(record, command="c0002", revisions=[])],
                            assessed_queries=[], progress=[1])
        report = dict(independent_verification=verification, other="unchanged")
        raw = json.dumps(report, ensure_ascii=False, indent=2).encode()
        file = json.dumps(dict(revisions=[row], revision_terms=dict(terms=terms))).encode()
        with TemporaryDirectory() as root:
            public = Path(root)
            (public/"checks").mkdir()
            (public/"checks/c0001.json").write_bytes(file)
            new = deepcopy(verification)
            new["obligation_ledger"][0].update(
                revision_source=dict(format="checked-revision-rows/v1", check_sha256=hashlib.sha256(file).hexdigest(),
                                     count=1),
                revisions=[dict(counterexamples=[], event_ref="event", ok=True), endpoint])
            fresh = dict(independent_verification=new)
            for stride in (23, 64, 65536, 1 << 20):
                index = legacy_index(BytesIO(raw), block=stride)
                self.assertEqual(index["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(compare(index, fresh, public), dict(events=2, rows=2,
                                 bytes=len(pretty(literal, 8))+2, linked=1, other_differences=[]))
            with self.assertRaises(ValueError):
                legacy_index(BytesIO(raw[:-100]))
            bad = deepcopy(fresh)
            bad["independent_verification"]["obligation_ledger"][0]["revisions"][0]["ok"] = False
            with self.assertRaises(ValueError):
                compare(index, bad, public)
            (public/"checks/c0001.json").write_bytes(file + b"\n")
            with self.assertRaises(ValueError):
                compare(index, fresh, public)
