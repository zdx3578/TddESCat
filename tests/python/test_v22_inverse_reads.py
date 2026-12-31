from collections import Counter
from copy import deepcopy
import gzip
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest
from tests.bench.v22_inverse_check import check, comparable, compare
from tests.bench.v22_inverse_reads import Picture, Reads, narrow, offset_list
from tests.bench.v22_inverse_calls import ARMS, before_calls, settle
from tests.bench.v22_inverse_support import Evidence, Support, enumerate_factors, finite_basis


def oracle(frames, source, target):
    h, w = frames[0][0].shape
    offsets = set()
    for dy in range(1-h, h):
        for dx in range(1-w, w):
            if all((b.pixels[j] == target) == (
                    0 <= j % w+dx < w and 0 <= j//w+dy < h and a.pixels[j+dx+w*dy] == target)
                   for a, b in frames for j, c in enumerate(a.pixels) if c == source):
                offsets.add((dx, dy))
    return offsets


def image(*values):
    return Picture([values])


CMD = (1, -1, -1)


class Inverse(unittest.TestCase):
    def test_all_filtered_ternary_rows_and_binary_squares(self):
        tested = 0
        for width, height, labels in ((3, 1, 3), (2, 2, 2), (1, 3, 3)):
            boards = [Picture([p[i:i+width] for i in range(0, len(p), width)])
                      for p in product(range(labels), repeat=width*height)]
            for a, b in product(boards, repeat=2):
                expected = oracle([(a, b)], 0, 1)
                m = a.role(0)
                hit = m & b.role(1)
                domain = narrow((1 << (2*a.zero+1))-1, a.role(1), hit, m ^ hit, a.zero, Counter())
                self.assertEqual(expected, set(offset_list(domain, a)))
                tested += 1
        self.assertEqual(tested, 1714)

    def test_incremental_intersection_and_late_first_positive(self):
        boards = [image(*row) for row in product((0, 1), repeat=3)]
        for a, b, c, d in product(boards, repeat=4):
            trace = Reads()
            trace.observe(CMD, "x", a, b)
            trace.freeze(CMD, image(0, 0, 0), [(1, 1)])
            trace.observe(CMD, "y", c, d)
            packet = trace.freeze(CMD, image(0, 0, 0), [(2, 1)])
            item = trace.index[CMD, 0, 1]
            if item.positive:
                self.assertEqual(oracle([(a, b), (c, d)], 0, 1), set(offset_list(item.domain, a)))
            else:
                self.assertIsNone(item.domain)
                self.assertEqual(packet["answers"][0]["reason"], "no_split")

    def test_exact_admission_retraction_and_isolation(self):
        t = Reads()
        a, b = image(1, 0, 0, 0), image(0, 1, 0, 0)
        q = image(0, 0, 1, 0)
        targets = [(2, 1), (4, 1)]
        t.observe(CMD, "birth", a, b)
        one = t.freeze(CMD, q, targets)
        self.assertEqual([r["reason"] for r in one["answers"]], ["restore", "agrees"])
        self.assertFalse(one["answers"][0]["rechecked"])
        self.assertEqual(t.freeze([6, 0, 0], q, targets)["answers"][0]["reason"], "no_split")
        t.observe(CMD, "next", b, q)
        earlier = t.freeze(CMD, q, targets)
        self.assertTrue(earlier["answers"][0]["rechecked"])
        t.verify(earlier, CMD, q, targets)
        t.observe(CMD, "refuted", a, a)
        self.assertEqual(t.freeze(CMD, q, targets)["answers"][0]["reason"], "inconsistent")
        with self.assertRaises(ValueError):
            t.verify(earlier, CMD, q, targets)
        t.revoke({"refuted"})
        self.assertEqual(t.freeze(CMD, q, targets), earlier)
        t.revoke({"next"})
        self.assertEqual(t.freeze(CMD, q, targets), one)
        one["proofs"][0]["offsets"] = "0"
        with self.assertRaises(ValueError):
            t.verify(one, CMD, q, targets)
        with self.assertRaises(ValueError):
            t.observe(CMD, "refuted", a, a)

    def test_disagreement_outside_and_third_value(self):
        t = Reads()
        t.observe(CMD, "one", image(1, 0, 1, 0, 0, 0), image(0, 1, 0, 0, 0, 0))
        # The only positive is bracketed by two targets. A further
        # source at position four eliminates one of those offsets.
        self.assertEqual(t.freeze(CMD, image(0, 0, 0, 1, 0, 0), [(6, 1)])["answers"][0]["reason"], "outside")
        t = Reads()
        a = image(1, 0, 1, 2, 0, 2)
        t.observe(CMD, "x", a, image(1, 1, 1, 2, 0, 2))
        read = t.freeze(CMD, image(1, 0, 0, 0, 0, 0), [(2, 1), (4, 1)])
        self.assertEqual([r["reason"] for r in read["answers"]], ["ambiguous", "restore"])
        t.observe(CMD, "z", a, image(1, 1, 1, 2, 2, 2))
        self.assertEqual(t.freeze(CMD, a, [(5, 1)])["answers"][0]["reason"], "other_values")

    def test_first_negative_does_not_confirm_the_new_distinction(self):
        t = Reads()
        t.observe(CMD, "only-hit", image(1, 0, 1, 2, 2), image(1, 1, 1, 2, 2))
        mixed = image(1, 0, 1, 2, 0), image(1, 1, 1, 2, 0)
        t.observe(CMD, "first-split", *mixed)
        q = image(0, 0, 0, 0, 0)
        answer = t.freeze(CMD, q, [(3, 1)])["answers"][0]
        self.assertEqual(answer["reason"], "restore")
        self.assertFalse(answer["rechecked"])
        t.observe(CMD, "later", *mixed)
        self.assertTrue(t.freeze(CMD, q, [(3, 1)])["answers"][0]["rechecked"])
        t.revoke({"first-split"})
        self.assertFalse(t.freeze(CMD, q, [(3, 1)])["answers"][0]["rechecked"])

    def test_bad_commands_and_binding(self):
        t = Reads()
        frame = image(0, 1)
        for cmd in ((0, -1, -1), (7, -1, -1), (2, 0, 0), (6, True, 7), (6, 64, 2)):
            with self.assertRaises(ValueError):
                t.freeze(cmd, frame, [(1, 1)])
        for items in ([(1, 1), (1, 1)], [(0, 1)], [(2, False)]):
            with self.assertRaises(ValueError):
                t.freeze(CMD, frame, items)
        t.observe((6, 2, 2), "a", frame, image(1, 0))
        self.assertEqual(t.freeze((6, 2, 3), frame, [(1, 1)])["proofs"][0]["observed"], 0)
        with self.assertRaises(ValueError):
            t.observe(CMD, "b", frame, image(0))


class TerminalRegistration(unittest.TestCase):
    def test_issuance_and_unknown(self):
        t = dict(id="r", method="expr", generation=1, purpose="terminal", members=[1], ports=[2, 7], sensors=[2])
        c = dict(t, inputs=[0, -1, 1], expected=1)
        prior, after = [[0, 1]], [[1, 0]]
        queries, origins = before_calls(dict(calls=[c]), {"r": t}, prior, CMD, None)
        self.assertEqual(queries, [(1, 1)])
        with self.assertRaises(ValueError):
            before_calls(dict(calls=[c, c]), {"r": t}, prior, CMD, None)
        with self.assertRaises(ValueError):
            before_calls(dict(calls=[dict(c, inputs=[0, -1, 0])]), {"r": t}, prior, CMD, None)
        packet = Reads().freeze(CMD, Picture(prior), queries)
        ok = dict(c, status="supported", actual=1)
        unpaid = dict(c, status="unknown", actual=None)

        def observe(uses, continuous):
            return settle(dict(uses=uses), origins, packet, prior, after, continuous)

        self.assertEqual(observe([ok], True)[0]["values"], [0, 1, 1, 1])
        self.assertFalse(observe([unpaid], False))
        for uses, valid in (([ok], False), ([], True), ([ok, ok], True), ([dict(ok, actual=0)], True),
                            ([dict(unpaid, actual=1)], False), ([dict(ok, method="x")], True)):
            with self.assertRaises(ValueError):
                observe(uses, valid)

    def test_detached_same_site_and_native_witness(self):
        before, after = image(1, 0, 0, 0), image(0, 1, 0, 0)
        prior = Reads()
        prior.observe(CMD, "e1", before, after)
        q = [[3, 1], [2, 1]]
        packet = prior.freeze(CMD, after, q)
        with self.assertRaises(ValueError):
            prior.verify(packet, CMD, after, q[:1])
        row = dict(packet=packet, command=list(CMD))
        native = dict(step=7, command=CMD, verdict=dict(authority=False, answers=packet["answers"],
                      proofs=[comparable(p) for p in packet["proofs"]]))
        compare(7, row, native, after, packet["records"], q)
        with self.assertRaises(ValueError):
            compare(7, row, native, after, [], q)
        bad = deepcopy(native)
        bad["verdict"]["proofs"][0]["offsets"] = [[1, 0]]
        with self.assertRaises(ValueError):
            compare(7, row, bad, after, packet["records"], q)
        packet["authority"] = True
        packet["seal"] = digest({k: v for k, v in packet.items() if k != "seal"})
        with self.assertRaises(ValueError):
            compare(7, row, native, after, packet["records"], q)

    def test_ledger_rejects_a_changed_denominator_even_after_resealing(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            frame = [[0, 1]]
            queries = [[1, 1], [2, 1]]
            cmd = list(CMD)
            registration = dict(horizon=1, sources=dict(g="origin"), arms=ARMS, initial_inputs=0, exclusions=[],
                                scope="issued_terminal_sites", formal_acceptance=False, control=False)
            (d/"frozen.json").write_text(json.dumps(registration))
            event = digest(["origin", 1])
            packet = Reads().freeze(cmd, Picture(frame), queries)
            positions = [dict(game="g", step=1, first=True, event=event, before=digest(["origin", 0]),
                              command=cmd, packet=packet, facts=[], boundary="terminal")]
            runs = [dict(op="start", game="g", frame=frame), dict(op="issue", command=cmd, targets=queries),
                    dict(op="close", frame=frame, event=event, continuous=False, unpaid=[1, 2])]
            native = dict(step=1, command=cmd, verdict=dict(authority=False, answers=packet["answers"],
                          proofs=[comparable(p) for p in packet["proofs"]]))
            (d/"julia").write_text(json.dumps(native))
            totals = dict(events=1, no_opportunity=1, proposed=2, compared=0, unresolved=2)

            def audit():
                outputs = {}
                for name, entries in (("native.jsonl.gz", runs), ("receipts.jsonl.gz", positions)):
                    with gzip.open(d/name, "wt") as stream:
                        stream.writelines(json.dumps(entry)+"\n" for entry in entries)
                    outputs[name] = file_digest(d/name)
                (d/"summary.json").write_text(json.dumps(dict(
                    registration=file_digest(d/"frozen.json"), totals=totals, outputs=outputs)))
                return check(d, d/"julia")

            self.assertEqual(audit()["totals"]["unresolved"], 2)
            for body, key, changed in ((totals, "unresolved", 1), (positions[0], "first", False),
                                       (positions[0], "before", event), (runs[2], "unpaid", [1]),
                                       (runs[1], "targets", queries[:1])):
                old = body[key]
                body[key] = changed
                with self.assertRaises(ValueError):
                    audit()
                body[key] = old


class FiniteIncidence(unittest.TestCase):
    def test_factorization_is_weaker_than_required_equation(self):
        # Reading False maps to arrival, reading True to its complement.
        self.assertEqual(enumerate_factors(1+16), (False, True, True, False, False))
        # A visible predicate can work, while misses take two different values.
        self.assertEqual(enumerate_factors(8+2+4), (False, True, False, True, False))
        self.assertEqual(enumerate_factors(8+2), (False, True, True, True, True))
        lines = ["gap test"] + ["incidence "+str(i)+" "+" ".join(map(str, map(int, enumerate_factors(i))))
                                for i in range(1, 64)]
        with TemporaryDirectory() as tmp:
            q = Path(tmp)/"basis"
            q.write_text("\n".join(lines))
            self.assertEqual(len(finite_basis(q)), 63)
            lines[17] = "incidence 17 0 1 1 1 0"
            q.write_text("\n".join(lines))
            with self.assertRaises(ValueError):
                finite_basis(q)

    def test_independent_support_against_all_offsets(self):
        table = {i: enumerate_factors(i) for i in range(1, 64)}
        stats, excluded, retained = Counter(), Counter(), Counter()
        for a, b, c in product(product(range(2), repeat=3), repeat=3):
            p = Support(0, 1)
            rows = [Evidence(np.array([x]), np.array([y])) for x, y in ((a, b), (b, c))]
            history = Reads()
            for i, (x, y) in enumerate(((a, b), (b, c)), 1):
                history.observe(CMD, str(i), image(*x), image(*y))
                proof = history.freeze(CMD, image(0, 0, 1), [(1, 1)])["proofs"][0]
                p.extend(rows[:i], stats)
                p.certify(comparable(proof), table, stats, excluded, retained)
        self.assertGreater(stats["two_value_factor"], 0)
        self.assertGreater(stats["impossible"], 0)
        self.assertGreater(stats["unbounded"], 0)
        self.assertGreater(sum(excluded.values()), 0)
        self.assertGreater(sum(retained.values()), 0)
