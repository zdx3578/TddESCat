from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from unittest import TestCase

from scripts.v14_public_prefix import (
    VerifiedRevisionHeader, expand_effect_verdicts, expand_revision_terms, read_public_check, review_revision_headers,
)
from scripts.v14_public_validation import materialized_revisions, revision_ledger, revision_witnesses, semantic_digest


class RevisionTerms(TestCase):
    def test_shared_projection_reopens_original_and_never_shares_editable_data(self):
        from scripts.v22_evidence_effects import original_check

        for check in self.column_check():
            for row in check["revisions"]:
                row["refuted_queries"] = []
            check["feedback"] = {"scope": ["甲", False, 1.0, None, -0.0]}
            raw = json.dumps(check, ensure_ascii=False).encode()
            expected = expand_revision_terms(json.loads(raw), revision_headers=True)
            with TemporaryDirectory() as root:
                public = Path(root)
                (public / "checks").mkdir()
                path = public / "checks" / "c.json"
                path.write_bytes(raw)

                def read():
                    return read_public_check(public, path.name, revision_headers=True)

                with patch("scripts.v14_public_prefix.expand_revision_terms", wraps=expand_revision_terms) as verify:
                    with review_revision_headers(public):
                        first = read()
                        self.assertEqual(first, expected)
                        first["revisions"][0]["refuted_queries"].append("forged")
                        first["feedback"]["scope"].clear()
                        second = read()
                        self.assertEqual(second, expected)
                        self.assertTrue(all(type(r) is VerifiedRevisionHeader for r in second["revisions"]))
                        self.assertFalse(original_check(public, path.name, raw, first))
                        self.assertTrue(original_check(public, path.name, raw, second))
                        self.assertEqual(verify.call_count, 1)
                        # Full readers remain independently mutable. The other
                        # filename and the nested audit are distinct scopes.
                        full = read_public_check(public, path.name)
                        self.assertIn("parent_meaning", full["revisions"][0])
                        read_public_check(public, "other", raw=raw, revision_headers=True)
                        with review_revision_headers(public):
                            self.assertEqual(read(), expected)
                        self.assertEqual(read(), expected)
                        self.assertEqual(verify.call_count, 4)
                        damaged = json.loads(raw)
                        damaged["revisions"][0]["parent_semantics"] = "0"*64
                        path.write_bytes(json.dumps(damaged).encode())
                        with self.assertRaisesRegex(ValueError, "meaning changed"):
                            read()
                        path.write_bytes(raw[:-1])
                        with self.assertRaises(json.JSONDecodeError):
                            read()
                        path.unlink()
                        with self.assertRaises(FileNotFoundError):
                            read()
                        path.write_bytes(raw)
                        self.assertEqual(read(), expected)
                        self.assertEqual(verify.call_count, 5)
                    self.assertEqual(read(), expected)
                    self.assertEqual(verify.call_count, 6)

    def test_invalidated_scopes_refutations_and_full_budget_always_recompute(self):
        check, _ = self.column_check()
        refuted = json.dumps(check).encode()
        for row in check["revisions"]:
            row["refuted_queries"] = []
        raw = json.dumps(check).encode()

        def read(contents):
            return read_public_check(None, "c", raw=contents, revision_headers=True)

        with patch("scripts.v14_public_prefix.expand_revision_terms", wraps=expand_revision_terms) as verify:
            with self.assertRaisesRegex(ValueError, "rollback"):
                with review_revision_headers(None):
                    read(raw)
                    raise ValueError("rollback")
            read(raw)
            with review_revision_headers(None):
                first = read(refuted)
                second = read(refuted)
                first["revisions"][3]["parent_meaning"]["numeric"][0][0]["code"] = "mutated"
                self.assertNotEqual(first, second)
                self.assertIn("replacement_meaning", second["revisions"][3])
            self.assertEqual(verify.call_count, 4)
            with patch("scripts.v14_public_prefix._ReviewedChecks.limit", 1), review_revision_headers(None):
                self.assertEqual(read(raw), read(raw))
            self.assertEqual(verify.call_count, 6)

    def test_sealed_verdicts_always_reopen_dispatch_and_independent_declarations(self):
        import zlib
        from scripts.v14_public_prefix import EFFECT_DECLARATIONS_CODEC, VERDICT_INPUTS, VERDICT_OUTPUTS
        from tests.bench.v14_computation_process import digest

        check, _ = self.column_check()
        for row in check["revisions"]:
            row["refuted_queries"] = []
        count = 2049
        declarations = [dict(dict.fromkeys(VERDICT_INPUTS, "frozen"), query_ref=sha256(str(i).encode()).hexdigest())
                        for i in range(count)]
        source = json.dumps(declarations).encode()
        blob = zlib.compress(source)
        chunk = dict(count=count, bytes=len(source), sha256=sha256(blob).hexdigest())
        storage = dict(codec=EFFECT_DECLARATIONS_CODEC, count=count, chunks=[chunk])
        dispatch = json.dumps(dict(command_id="cmd", effect_declarations_storage=storage)).encode()
        decision = sha256(dispatch).hexdigest()
        query = sha256("".join(r["query_ref"] for r in declarations).encode()).hexdigest()
        verdicts = dict(templates=[dict(dict.fromkeys(VERDICT_OUTPUTS, None), event="e")], slots=[1]*count)
        check.update(effect_query_checks=dict(verdicts, format="sealed-effect-verdicts/v1", count=count,
                                             decision_sha256=decision, query_sha256=query, output_sha256=digest(verdicts)),
                     coverage=dict(queries=dict(format="sealed-effect-coverage/v1", count=count, decision_sha256=decision)))
        raw = json.dumps(check).encode()
        with TemporaryDirectory() as root:
            public = Path(root)
            (public / "decisions").mkdir()
            (public / "blobs").mkdir()
            command, archive = public / "decisions" / "cmd.json", public / "blobs" / chunk["sha256"]
            command.write_bytes(dispatch)
            archive.write_bytes(blob)

            def read():
                return read_public_check(public, command.name, raw=raw, revision_headers=True)

            with review_revision_headers(public):
                self.assertEqual(len(read()["effect_query_checks"]), count)
                archive.write_bytes(blob + b" ")
                with self.assertRaisesRegex(ValueError, "Public blob changed"):
                    read()
                archive.write_bytes(blob)
                command.write_bytes(dispatch + b" ")
                with self.assertRaisesRegex(ValueError, "Invalid sealed verdict"):
                    read()

    def test_grounded_ports_authenticate_unread_meanings_without_materializing_them(self):
        from tests.bench.v14_numeric_process import grounded_inputs
        term = dict(code="x", ports=[1], guard=[])
        meaning = dict(numeric=dict(slots=[[1] * 1025]))
        digest = semantic_digest(dict(numeric=[[term] * 1025]))
        change = dict(parent_meaning=meaning, replacement_meaning=meaning,
                      parent_semantics=digest, replacement_semantics=digest)
        effect = dict(family="translation", values=[1, 2])
        evidence = dict(event_ref="e", before_ref="b", effects=[effect])
        receipt = dict(evidence=evidence, revisions=[change],
                       revision_terms=dict(format="mechanism-numeric-terms/v1", count=2050, terms=[term]))
        with TemporaryDirectory() as tmp:
            original, derived = Path(tmp) / "original", Path(tmp) / "derived"
            bindings = derived / "learning" / "a"
            bindings.mkdir(parents=True)
            (bindings / "observations.json").write_text(json.dumps(
                dict(bindings=dict(port=dict(event_ref="e", role_slots=[[3, 4]], effects=[effect])))))
            (original / "events").mkdir(parents=True)
            (original / "checks").mkdir()
            (original / "events" / "e.json").write_text(json.dumps(dict(command_ref="c", before_ref="b")))
            check = original / "checks" / "c.json"
            check.write_text(json.dumps(receipt))
            with patch("scripts.v14_public_prefix._copy_json_tree", side_effect=AssertionError):
                self.assertEqual(grounded_inputs(derived, original=original),
                                 {"e": [["(link $3 $4 (vec i1 i2))"] * 2]})
            evidence["before_ref"] = "other"
            check.write_text(json.dumps(receipt))
            self.assertFalse(grounded_inputs(derived, original=original))
            change["replacement_semantics"] = "0" * 64
            check.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "meaning changed"):
                grounded_inputs(derived, original=original)

    def test_audit_headers_stream_all_occurrences_and_only_expand_refuted_queries(self):
        terms = [dict(code='行,"\\\n' + str(i), ports=[True, i], guard=[dict(b=None, a="é")])
                 for i in range(2)]
        columns = [[], [1, 2] * 513, [1], []]
        front = dict(条件=["甲", -2.5], numeric=dict(slots=columns), a=[None, []], z=3)
        actual = dict(front, numeric=[[terms[i - 1] for i in seq] for seq in columns])
        digest = semantic_digest(actual)
        row = dict(parent_meaning=front, replacement_meaning=front, parent_semantics=digest,
                   replacement_semantics=digest, refuted_queries=[], event_ref="event")
        check = dict(revisions=[row, dict(row, refuted_queries=["q"])],
                     revision_terms=dict(format="mechanism-numeric-terms/v1", count=4108, terms=terms))
        raw = json.dumps(check).encode()
        full = read_public_check(None, "unused", raw=raw)
        partial = read_public_check(None, "unused", raw=raw, revision_headers=True)
        header, challenge = partial["revisions"]
        self.assertNotIn("parent_meaning", header)
        self.assertNotIn("replacement_meaning", header)
        self.assertEqual(challenge, full["revisions"][1])
        self.assertEqual(full["revisions"][0]["parent_meaning"], actual)
        self.assertEqual(revision_ledger(full["revisions"], sha256(raw).hexdigest()),
                         revision_ledger(partial["revisions"], sha256(raw).hexdigest()))
        with self.assertRaises(ValueError):
            revision_ledger(partial["revisions"], None)
        challenge["parent_meaning"]["numeric"][1][0]["ports"].clear()
        self.assertEqual(challenge["replacement_meaning"], actual)
        header["refuted_queries"].append("q")
        with self.assertRaises(ValueError):
            revision_ledger(partial["revisions"], sha256(raw).hexdigest())
        for value in (True, 0, 1.0, -1, 2, 3):
            damaged = json.loads(raw)
            damaged["revisions"][0]["parent_meaning"]["numeric"]["slots"][1][0] = value
            with self.assertRaises(ValueError):
                expand_revision_terms(damaged, revision_headers=True)
        for mutator in (
            lambda m: m["numeric"]["slots"][1].reverse(),
            lambda m: m["numeric"]["slots"][1].__setitem__(514, 2),
            lambda m: m["numeric"]["slots"].pop(),
            lambda m: m["条件"].append(1),
        ):
            damaged = json.loads(raw)
            mutator(damaged["revisions"][0]["replacement_meaning"])
            with self.assertRaisesRegex(ValueError, "meaning changed"):
                expand_revision_terms(damaged, revision_headers=True)
        single = dict(check, revisions=[row], revision_terms=dict(check["revision_terms"], count=2054))
        with patch("scripts.v14_public_prefix._copy_json_tree", side_effect=AssertionError):
            self.assertEqual(len(expand_effect_verdicts(single, None, None, revision_headers=True)["revisions"]), 1)

    def test_ledger_reopens_the_exact_numeric_receipt_once_per_event(self):
        term = dict(code="y", ports=["n"], guard=[])
        meaning = dict(numeric=[[term]*601])
        key = semantic_digest(meaning)
        ref = dict(numeric=dict(slots=[[1]*601]))
        original = [dict(event_ref="event", domain_continuous=True, withdrawn="prior", replacement="next",
                         refuted_queries=[q], parent_meaning=ref, replacement_meaning=ref,
                         parent_semantics=key, replacement_semantics=key) for q in ("a", "b")]
        raw = json.dumps(dict(revisions=original,
                              revision_terms=dict(format="mechanism-numeric-terms/v1", count=2404,
                                                  terms=[term]))).encode()
        expanded = read_public_check(None, "unused", raw=raw)["revisions"]
        ports = [dict(version="prior", semantics=key, port=1, status="refuted", ref=x, adopted=True)
                 for x in ("a", "b")]
        extra = [dict(domain_continuous=False, reason="endpoint", parent_meaning={}, replacement_meaning={})]
        literal = dict(event="event", command="cmd", verified_ports=ports,
                       **revision_ledger(expanded, None, extra))
        entry = dict(event="event", command="cmd", verified_ports=ports,
                     **revision_ledger(expanded, sha256(raw).hexdigest(), extra))
        self.assertEqual(literal["revisions"], expanded+extra)
        self.assertLess(len(json.dumps(entry)), len(json.dumps(literal)))
        with TemporaryDirectory() as path:
            public = Path(path)
            (public/"events").mkdir()
            (public/"checks").mkdir()
            origin = public/"events/event.json"
            origin.write_text(json.dumps(dict(event_id="event", command_ref="cmd")))
            file = public/"checks/cmd.json"
            file.write_bytes(raw)
            recovered = materialized_revisions(public, entry)
            self.assertEqual(recovered, literal["revisions"])
            recovered[0]["parent_meaning"]["numeric"][0][0]["code"] = "new"
            self.assertEqual(recovered[0]["replacement_meaning"], meaning)
            with patch("scripts.v14_public_validation.read_public_check", wraps=read_public_check) as opened:
                self.assertEqual(revision_witnesses([entry], public=public), revision_witnesses([literal]))
                self.assertEqual(opened.call_count, 1)
            for mutation in ("order", "omit", "action", "count", "identity", "alias"):
                damaged = deepcopy(entry)
                if mutation == "order":
                    damaged["revisions"][:2] = reversed(damaged["revisions"][:2])
                elif mutation == "omit":
                    del damaged["revisions"][1]
                elif mutation == "action":
                    damaged["command"] = "foreign"
                elif mutation == "count":
                    damaged["revision_source"]["count"] = True
                elif mutation == "identity":
                    damaged["revisions"][0]["parent_semantics"] = "0"*64
                else:
                    damaged["revisions"][0]["refuted_queries"] = ["b"]
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    materialized_revisions(public, damaged)
            file.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "source changed"):
                revision_witnesses([entry], public=public)
            with self.assertRaises(ValueError):
                revision_witnesses([entry])

    def test_witness_rechecks_both_meanings_on_every_first_middle_and_last_row(self):
        with TemporaryDirectory() as path:
            public = Path(path)
            (public/"events").mkdir()
            (public/"checks").mkdir()
            (public/"events/e.json").write_text(json.dumps(dict(event_id="e", command_ref="cmd")))
            source = public/"checks/cmd.json"
            for check in self.column_check():
                for chosen in (0, 4, 9):
                    for i, row in enumerate(check["revisions"]):
                        row.update(domain_continuous=True, withdrawn="old", replacement="new",
                                   refuted_queries=["q"] if i == chosen else [])
                    raw = json.dumps(check).encode()
                    source.write_bytes(raw)
                    rows = expand_revision_terms(check)["revisions"]
                    old = dict(version="old", semantics=rows[chosen]["parent_semantics"], port=1,
                               status="supported", ref="prior", adopted=True, template=[], support=[[0, 0]])
                    new = dict(old, version="new", semantics=rows[chosen]["replacement_semantics"],
                               reads=["e"], ref="next")
                    first = dict(event="a", action=1, level=1, revisions=[], verified_ports=[old])
                    last = dict(event="z", before="e", action=3, level=2, revisions=[],
                                selected_experiment_queries=[], selected_question=None, verified_ports=[new])
                    ports = [dict(old, status="refuted", ref="q", reads=["a"])]
                    entry = dict(event="e", before="a", action=2, level=2, selected_experiment_queries=[],
                                 command="cmd", verified_ports=ports,
                                 **revision_ledger(rows, sha256(raw).hexdigest()))
                    literal = dict(entry, revisions=rows)
                    del literal["revision_source"]
                    expected = revision_witnesses([first, literal, last])
                    self.assertEqual([1, 1, 1, 1], list(map(len, expected)))
                    self.assertEqual(materialized_revisions(public, entry), rows)
                    partial = materialized_revisions(public, entry, revision_headers=True)
                    self.assertEqual(partial[chosen], rows[chosen])
                    self.assertEqual([i for i, r in enumerate(partial) if not isinstance(r, VerifiedRevisionHeader)],
                                     [chosen])
                    with patch("scripts.v14_public_validation.read_public_check", wraps=read_public_check) as opened:
                        with review_revision_headers(public):
                            for _ in range(2):
                                self.assertEqual(revision_witnesses([first, entry, last], public=public), expected)
                        self.assertEqual(opened.call_count, 2)
                        self.assertTrue(all(c.kwargs["revision_headers"] for c in opened.call_args_list))
                    for i in (0, 4, 9):
                        for side in ("parent", "replacement"):
                            damaged = json.loads(raw)
                            damaged["revisions"][i][side+"_meaning"]["effect"] = "other"
                            blob = json.dumps(damaged).encode()
                            source.write_bytes(blob)
                            with self.assertRaisesRegex(ValueError, "source changed"):
                                revision_witnesses([entry], public=public)
                            # Also invalidate the actual meaning after the
                            # physical checksum of this variant has passed.
                            altered = deepcopy(entry)
                            altered["revision_source"]["check_sha256"] = sha256(blob).hexdigest()
                            with self.subTest(index=i, chosen=chosen, side=side), self.assertRaisesRegex(
                                    ValueError, "meaning changed"):
                                revision_witnesses([altered], public=public)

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

    @staticmethod
    def column_check():
        terms = [dict(code=str(i), ports=["x"], guard=[["n", i]]) for i in range(1, 33)]
        slots = [list(range(1, 33)) + [1, 1, 3, 2], [], list(range(1, 33)) * 32]
        numeric = [[terms[i-1] for i in col] for col in slots]
        conditions = [[dict(x=["甲"], n=1)], [dict(x=["乙"], n=2)]]
        counts = sum(map(len, slots)) * 2 * 10
        columns = [[1, -31, 1, 1, 3, 2], [], [1, -31]*32]
        baseline = dict(format="mechanism-numeric-terms/v1", count=counts, terms=terms)
        compressed = dict(baseline, format="mechanism-numeric-terms/v2", columns=columns, conditions=conditions)
        def example(table, compact):
            rows = []
            for i in range(10):
                row = dict(lineage=i, event_ref="e", refuted_queries=["q"] if i == 3 else [])
                for j, side in enumerate(("parent", "replacement")):
                    meaning = dict(effect="a", numeric=numeric, conditions=conditions[j])
                    row[side+"_semantics"] = semantic_digest(meaning)
                    row[side+"_meaning"] = (dict(meaning, numeric=dict(columns=[1, 2, 3]), conditions=j+1)
                                            if compact else dict(meaning, numeric=dict(slots=slots)))
                rows.append(row)
            return json.loads(json.dumps(dict(revisions=rows, event_ref="e", revision_terms=table)))
        return example(baseline, False), example(compressed, True)

    def test_column_runs_are_lossless_for_full_headers_and_window_readers(self):
        from scripts.v14_public_prefix import restore_revision_columns
        from scripts.v22_window_archive import RevisionPage, archive_chunks
        from tests.bench.v22_legacy_revision_ledger import check_rows
        old, new = self.column_check()
        self.assertEqual(restore_revision_columns(new), old)
        expanded = expand_revision_terms(new)
        self.assertEqual(expanded, expand_revision_terms(old))
        self.assertEqual(expand_revision_terms(new, revision_headers=True),
                         expand_revision_terms(old, revision_headers=True))
        rows = expanded["revisions"]
        rows[0]["parent_meaning"]["conditions"][0]["x"][0] = "丙"
        rows[0]["parent_meaning"]["numeric"][0][0]["ports"][0] = "y"
        self.assertEqual(rows[1]["parent_meaning"]["conditions"][0]["x"][0], "甲")
        self.assertEqual(rows[1]["parent_meaning"]["numeric"][0][0]["ports"][0], "x")
        self.assertEqual(restore_revision_columns(new), old)
        with TemporaryDirectory() as folder:
            public = Path(folder)
            (public/"checks").mkdir()
            def render(check):
                raw = json.dumps(check, ensure_ascii=False).encode()
                (public/"checks/c01.json").write_bytes(raw)
                digest = sha256(raw).hexdigest()
                page = RevisionPage(public, "c01", "e", digest)
                headers = [{k: v for k, v in row.items() if not k.endswith("_meaning")} for row in check["revisions"]]
                event = dict(event="e", command="c01", revisions=headers, revision_source=dict(
                    format="checked-revision-rows/v1", check_sha256=digest, count=len(headers)))
                return (sha256(b"".join(archive_chunks(page))).hexdigest(),
                        sha256(b"".join(check_rows(public, event))).hexdigest())
            self.assertEqual(render(old), render(new))

    def test_column_reader_rejects_damaged_runs_and_references_without_mutating_input(self):
        _, new = self.column_check()

        def reject(edit):
            bad = deepcopy(new)
            edit(bad["revision_terms"], bad["revisions"][0]["parent_meaning"])
            before = deepcopy(bad)
            with self.assertRaises(ValueError):
                expand_revision_terms(bad, revision_headers=True)
            self.assertEqual(bad, before)

        for words in ([-1], [0], [True], [1, 2], [1, -2, -1], [1, -(2**63)], [32, -1], [33], []):
            reject(lambda t, _: t["columns"].__setitem__(0, words))
        for field in ("columns", "conditions"):
            reject(lambda t, _: t[field].append(deepcopy(t[field][0])))
            reject(lambda t, _: t[field].append([4]))
        for index in (True, 1.0, 0, -1, 2, 4):
            reject(lambda _, m: m["numeric"]["columns"].__setitem__(0, index))
            reject(lambda _, m: m.__setitem__("conditions", index))
        reject(lambda t, _: t["conditions"][0][0].__setitem__("n", 42))
        reject(lambda t, _: t.update(count=t["count"]-1))
        reject(lambda t, _: t.update(count=t["count"]+1))
        reject(lambda t, _: t.update(extra=0))

    def test_reuse_is_local_to_the_whole_authenticated_meaning(self):
        from scripts import v14_public_prefix as reader
        old, new = self.column_check()
        expected = expand_revision_terms(old, revision_headers=True)
        with patch.object(reader, "_ordered_meaning_digest", wraps=reader._ordered_meaning_digest) as measured:
            self.assertEqual(expand_revision_terms(new, revision_headers=True), expected)
            self.assertEqual(measured.call_count, 2)
            self.assertEqual(expand_revision_terms(new, revision_headers=True), expected)
            self.assertEqual(measured.call_count, 4)
        for key, value in (("effect", "changed"), ("conditions", 2), ("numeric", dict(columns=[3, 2, 1])),
                           ("unread", True)):
            changed = deepcopy(new)
            changed["revisions"][-1]["parent_meaning"][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "meaning changed"):
                expand_revision_terms(changed, revision_headers=True)
        for position in (3, -1):
            changed = deepcopy(new)
            changed["revisions"][position]["replacement_semantics"] = "0"*64
            with self.assertRaisesRegex(ValueError, "meaning changed"):
                expand_revision_terms(changed, revision_headers=True)
        new["revision_terms"]["terms"][0]["code"] = "changed"
        with self.assertRaisesRegex(ValueError, "meaning changed"):
            expand_revision_terms(new, revision_headers=True)
