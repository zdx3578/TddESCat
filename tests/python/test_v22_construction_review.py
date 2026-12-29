"""The article mapping is a post-run test index, not a discovery input."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import v22_construction_review as review


class ConstructionChecks(unittest.TestCase):
    def test_physical_invocations_are_not_collapsed_to_titles(self):
        lab = '去名程序的闭包、时点、按用途读取与撤证'
        raw = ('Test Summary: | Pass Total Time\n'+lab+'   |  2    2  0.2s\n'
               +lab+' |  5   5  1m05.9s\n').encode()
        trace = dict(sections=2, passed=7)
        rows = review.summaries(raw, trace)
        result = review.probe_rows("finite_capabilities", rows, lab)
        self.assertEqual(result["term"]["log_lines"], [2, 3])
        for other in (raw.splitlines()[1], raw.replace(b'5   5', b'5   6'), raw.replace(b'2    2', b'0    0'),
                      raw.replace(b'5   5', b'6   6')):
            with self.assertRaises(ValueError):
                review.summaries(other, trace)
        for wrong in ("", "different source"):
            with self.assertRaises(ValueError):
                review.probe_rows("finite_capabilities", rows, wrong)
        rows[1]["title"] += " suffix"
        with self.assertRaises(ValueError):
            review.probe_rows("finite_capabilities", rows, lab)

    def test_all_test_sections_point_to_real_sources(self):
        probes = set()
        sources = {}
        for suite, titles in review.PROBES.items():
            source = (review.index.ROOT/f"tests/julia/v22_{suite}.jl").read_text()
            self.assertTrue(all(title in source for title in titles.values()))
            self.assertTrue(probes.isdisjoint(titles))
            probes.update(titles)
            sources[suite] = source
        watched = {p for _, mappings in review.MAPPING.values() for row in mappings for p in row.split()}
        self.assertEqual(probes, watched)
        self.assertEqual([len(t) for _, t in review.MAPPING.values()], [6, 12, 8, 10])
        engine = (review.index.ROOT/"julia/TddESCat/src/RevisionPrograms.jl").read_text()
        tests = sources["generated_methods"]
        review.recursive_source(engine, tests)
        for a, b in ((engine.replace(":chrono", ":apo"), tests), (engine, tests.replace("v.effects==0", ""))):
            with self.assertRaises(ValueError):
                review.recursive_source(a, b)

    def test_no_mixed_or_mutated_articles(self):
        raw = b'authoritative'
        with tempfile.TemporaryDirectory() as base, patch.dict(review.REFERENCES, {13: review.sha256(raw).hexdigest()}):
            d = Path(base)
            path = d/'13-paper.md'
            with self.assertRaises(ValueError):
                review.reference(d, 13)
            path.write_bytes(raw)
            self.assertEqual(review.reference(d, 13), path)
            path.write_bytes(raw+b' ')
            with self.assertRaises(ValueError):
                review.reference(d, 13)
            path.write_bytes(raw)
            (d/'13-alias.md').write_bytes(raw)
            with self.assertRaises(ValueError):
                review.reference(d, 13)

    def test_lost_alias_or_source_cannot_hide_in_equal_totals(self):
        measured = dict(program=dict(domain=[[1]], roots=[1], aliases=[[2]]), archives={"x": "raw"},
                        source="start", fixed=dict(totals=dict(n=1)), training=[1], functions=1, fresh=[],
                        checks=dict(n=1))
        pin = review.sha256(json.dumps(measured, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        data = dict(measured, traffic=dict(startup_ns=12, runtime_ns=104, sent=5, received=91))
        with patch.object(review, "FIXED", pin):
            self.assertEqual(review.controls(data)["holdout"], dict(n=1))
            for changed in (dict(data, program=dict(data["program"], aliases=[])), dict(data, archives={"x": "other"}),
                            dict(data, traffic=dict(data["traffic"], sent=0))):
                with self.assertRaises(ValueError):
                    review.controls(changed)


if __name__ == "__main__":
    unittest.main()
