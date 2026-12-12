from hashlib import sha256
import unittest

from tests.bench.v14_numeric_process import checked_guard_generation


class GuardGenerationTests(unittest.TestCase):
    def test_exact_count_pattern_requires_each_distinct_column(self):
        from tests.bench.v14_construction_process import count_guard_pattern

        counts = [[1, 2, 0, 1], [1, 2, 0, 2], [2, 2, 0, 3], [1, 3, 0, 1], [1, 2, 1, 1], None]
        result = count_guard_pattern(counts, [0, 1], [2, 3, 4])
        self.assertEqual(result["concept"], dict(intent=[1, 2, 3], extent=[1, 2], possible=[1, 2, 6]))
        self.assertEqual(result["cover"]["selected"], [1, 2, 3])
        self.assertEqual(result["cover"]["deletion"], [dict(column=i, source=i+2) for i in (1, 2, 3)])
        for positive, negative in (([0, 1], [2, 5]), ([0, 5], [2, 3]), ([0, 1], [2, 3, 0]), ([0, 1], [2, 2])):
            self.assertIsNone(count_guard_pattern(counts, positive, negative))

    def test_missing_omission_cannot_claim_transfer(self):
        def predicate(name):
            return dict(kind="Call", operator=name, args=[dict(kind="Param", index=0)])
        body = dict(kind="Call", operator="intersect", args=[predicate("third"), predicate("positive")])
        term = dict(kind="ApplyMethod", method="refined", operators=["third"])
        program = "(intersect (third $0) (positive $0))"
        transfer = dict(version=1, status="unproven", omissions=None)
        proposal = dict(kind="first_generation", order=1, first=1, repair_transfer=transfer)
        application = dict(term=term, port=1, generation=dict(proposal, version=1))
        candidate = dict(program=program, connectivity=4, generators=["typed_construction_method"],
                         entry=dict(definition=dict(body=body)), construction_method=application)
        proposal.update(program=sha256(program.encode()).hexdigest(), trace=term, connectivity=4, outcome="supported")
        history = dict(version=1, port=1, available=["refined"], proposals=[proposal])
        self.assertEqual(checked_guard_generation(history, [], [candidate]), dict(supported=1))
        transfer["status"] = "witnessed"
        with self.assertRaisesRegex(ValueError, "omission witnesses"):
            checked_guard_generation(history, [], [candidate])

    def test_repair_lineage_excludes_training_scopes_and_withdrawn_descendants(self):
        from tests.bench.v14_numeric_process import (
            checked_guard_withdrawals, guard_repair_dependencies, verify_guard_repair_use,
        )

        def call(name):
            return dict(kind="ApplyMethod", method=name, operators=["even"])

        operand = dict(kind="Param", index=0)
        methods = {"parent":dict(body=operand), "child":dict(
            body=dict(kind="Call", args=[call("parent"), operand]),
            repair=dict(version=1, sources=[dict(port=1, scope=s) for s in ("even", "odd")])),
            "nested":dict(body=dict(kind="Call", args=[call("child"), operand]))}
        lineage = {ref: guard_repair_dependencies(ref, methods) for ref in ("child", "nested")}
        self.assertEqual(lineage, {"child":["child"], "nested":["child", "nested"]})
        policy = dict(version=1, cutoff="integers", sequence=1, lineage=lineage, failures=[])
        generation = dict(scope="third", port=1, repairs=policy, available=["parent","child","nested"])
        verify_guard_repair_use(generation, ["nested"], methods)
        for change in (dict(scope="even"), dict(port=2)):
            with self.assertRaisesRegex(ValueError, "nonindependent"):
                verify_guard_repair_use(dict(generation, **change), ["nested"], methods)
        contrary = dict(method="child", sequence=1, query="divisibility", status="refuted")
        with self.assertRaisesRegex(ValueError, "omitted"):
            checked_guard_withdrawals(generation, evidence=[contrary], prefix={"integers":1})
        policy["failures"].append(contrary)
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            checked_guard_withdrawals(generation)
        generation["available"] = ["parent"]
        checked_guard_withdrawals(generation, evidence=[contrary], prefix={"integers":1})
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            verify_guard_repair_use(generation, ["nested"], methods)

    def test_rewriting_an_existing_expression_does_not_change_its_origin(self):
        # Check syntax provenance only. No public event or command is constructed.
        term = dict(kind="ApplyMethod", method="parity", operators=["even"])
        body = dict(kind="Call", operator="even", args=[dict(kind="Param", index=0)])
        program = "(even $0)"
        key = sha256(program.encode()).hexdigest()
        ordinary = dict(program=key, kind="ordinary", order=1, first=1, generator="predicate",
                        connectivity=4, outcome="supported")
        rewrite = dict(program=key, kind="equivalent_source", order=2, first=1, trace=term,
                       connectivity=4, outcome="reused")
        history = dict(version=1, port=1, available=["parity"], proposals=[ordinary, rewrite])
        source = dict(version=1, order=2, first=1, kind="equivalent_source")
        candidate = dict(program=program, connectivity=4, generators=["predicate", "typed_construction_method"],
                         entry=dict(definition=dict(body=body)),
                         construction_method=dict(term=term, generation=source, port=1))
        self.assertEqual(checked_guard_generation(history, [], [candidate]), dict(supported=1, reused=1))
        source.update(kind="first_generation", first=2)
        with self.assertRaisesRegex(ValueError, "original generation"):
            checked_guard_generation(history, [], [candidate])
        rewrite.update(kind="first_generation", outcome="supported", first=2)
        with self.assertRaisesRegex(ValueError, "first producer"):
            checked_guard_generation(history, [], [candidate])

    def test_unknown_does_not_refute_a_predicate(self):
        term = dict(kind="ApplyMethod", method="parity", operators=["partial"])
        proposal = dict(program=sha256(b"(partial $0)").hexdigest(), kind="first_generation",
                        order=1, first=1, trace=term, connectivity=4, outcome="unknown",
                        unknown=dict(index=1, observed="unknown_truth", witness=None))
        history = dict(version=1, port=1, available=["parity"], proposals=[proposal])
        labels = [dict(verdict="proven")]
        self.assertEqual(checked_guard_generation(history, labels, []), dict(unknown=1))
        proposal.update(outcome="counterexample", counterexample=proposal.pop("unknown"))
        with self.assertRaisesRegex(ValueError, "unknown as false"):
            checked_guard_generation(history, labels, [])


class BindingOrderTests(unittest.TestCase):
    def test_partial_bindings_use_only_independent_integer_examples(self):
        from tests.bench.v14_numeric_process import guard_binding_distinction

        # Fit the first two digits of a three-digit integer. A later domain
        # has a third digit not present among either of the old successes.
        def digit_row(n):
            return dict(operators=list(str(n)), sequence=n, event=n, before=-n, scope=str(n),
                        reads=[n+1000], status="supported" if n // 10 == 21 else "refuted")

        examples = list(map(digit_row, [110, 210, 211, 220]))
        domain = list(map(tuple, ("111", "201", "210", "219")))

        def fit(rows, *, inputs=(), sequence=300, scope="219"):
            return guard_binding_distinction(domain, rows, scope, sequence, set(inputs))

        proof = fit(examples)
        self.assertEqual(proof["matches"], [4])
        self.assertEqual(proof["witnesses"], [2, 3])
        self.assertEqual(proof["arguments"], ["2", "1"])
        self.assertEqual(proof["cover"]["deletion"], [dict(column=1, source=1), dict(column=2, source=4)])
        self.assertIsNone(fit(examples, inputs=[1211]))
        self.assertIsNone(fit(examples, scope="211"))
        self.assertIsNone(fit(examples, sequence=211))
        for change in (dict(scope="210"), dict(event=210), dict(operators=list("210")), dict(reads=[210])):
            self.assertIsNone(fit([*examples[:2], dict(examples[2], **change), examples[3]]))
        # After changing the arithmetic requirement, 212 is contrary. At
        # cutoff it may veto a generalization but cannot supply its columns.
        counter = dict(digit_row(212), status="refuted")
        blocked = fit([*examples, counter], inputs=[212])
        self.assertEqual((blocked["veto"], blocked["matches"]), ([5], []))
        reopened = fit([*examples, counter])
        self.assertEqual((reopened["cover"]["unresolved"], reopened["matches"]), ([5], []))

    def test_three_orders_and_withdrawal_use_the_same_executed_integer_terms(self):
        from tests.bench.v14_numeric_process import (
            checked_guard_search, guard_binding_distinction, guard_ordering_reads, guard_search_comparison,
        )

        # Only arithmetic terms. The old target is the prefix 21, the new
        # target requires divisibility by 3 as well.
        examples = [dict(method="digits", port=1, operators=list(str(n)), sequence=n,
                         event=n, before=-n, reads=[n+1000], query=n, scope=str(n),
                         status="supported" if n // 10 == 21 else "refuted") for n in (110, 211, 212, 220)]
        domain = list(map(tuple, ("111", "201", "211", "219")))
        proof = guard_binding_distinction(domain, examples, "thirds", 300, set())
        block = dict(method="digits", default=domain, sources=examples, sequence=300, cutoff=300,
                     support=[0, 0, 1, 0], exact_order=[3, 1, 2, 4], distinction=proof,
                     order=[3, 4, 1, 2], advanced=[3, 4], attempted=[1, 2, 3, 4], start=1)
        calls = []
        for i, index in enumerate(block["order"], 1):
            digits = list(domain[index-1])
            n = int("".join(digits))
            calls.append(dict(program=str(n), first=i, kind="first_generation",
                              trace=dict(kind="ApplyMethod", method="digits", operators=digits),
                              outcome="supported" if n // 10 == 21 and not n % 3 else "counterexample"))
        block["comparison"] = guard_search_comparison(block, calls)
        search = dict(version=3, schedules=[block])
        generation = dict(port=1, available=["digits"], scope="thirds", proposals=calls, search=search)
        checked_guard_search(generation, [], evidence=examples, prefix={300: 300})
        repeated = dict(examples[1], operators=list("219"), scope="thirds")
        with self.assertRaisesRegex(ValueError, "minimal binding distinction"):
            checked_guard_search(generation, [], evidence=[*examples, repeated], prefix={300: 300})
        self.assertEqual([block["comparison"][k]["evaluations"] for k in ("original", "exact", "applied")],
                         [4, 4, 2])
        self.assertEqual(block["comparison"]["transfer_delta"], 2)
        self.assertEqual(guard_ordering_reads(search, 2), sorted(
            ref for n in (110, 211, 212, 220) for ref in (-n, n, n+1000)))
        self.assertFalse(guard_ordering_reads(search, 5))
        with self.assertRaisesRegex(ValueError, "omitted"):
            checked_guard_search(generation, [], evidence=examples[1:], prefix={300: 300})
        block["comparison"]["transfer_delta"] += 1
        with self.assertRaisesRegex(ValueError, "evaluation order"):
            checked_guard_search(generation, [])
        block["comparison"]["transfer_delta"] -= 1
        proof["cover"]["deletion"].pop()
        with self.assertRaisesRegex(ValueError, "minimal binding distinction"):
            checked_guard_search(generation, [])

    def test_actual_evaluations_exclude_aliases_and_unreadable_terms(self):
        from time import perf_counter_ns
        from tests.bench.v14_numeric_process import checked_guard_intervals

        start = perf_counter_ns()
        values = tuple(range(20))
        target = tuple(i % 2 == 0 for i in values)
        labels = ["missing", "odd", "odd", "even"]
        ready = perf_counter_ns()-start
        maintenance = [dict(phase="eligibility", method=None, joint=False, after=0, start_ns=0, stop_ns=ready)]
        rows, proposals, seen = [], [], set()
        for i, name in enumerate(labels, 1):
            if name in seen:
                outcome = "reused"
            elif name == "missing":
                outcome = "unreadable"
            else:
                seen.add(name)
                before = perf_counter_ns()-start
                answer = tuple(n % 2 == (name == "odd") for n in values)
                outcome = "supported" if answer == target else "counterexample"
                rows.append(dict(order=i, start_ns=before, stop_ns=perf_counter_ns()-start))
            proposals.append(dict(program=name, outcome=outcome))
        stamping = perf_counter_ns()-start
        history = dict(proposals=proposals, search=dict(schedules=[]))
        end = perf_counter_ns()-start
        maintenance.append(dict(phase="trace", method=None, joint=False, after=4, start_ns=stamping, stop_ns=end))
        first = dict(order=4, program="even", evaluations=2, elapsed_ns=rows[-1]["stop_ns"], maintenance_ns=ready)
        summary = dict(first=first, evaluations=2, blocks=[], maintenance_ns=ready+end-stamping,
                       evaluation_ns=sum(r["stop_ns"]-r["start_ns"] for r in rows))
        cost = dict(version=1, elapsed_ns=end, maintenance=maintenance, evaluations=rows, summary=summary)
        self.assertEqual(checked_guard_intervals(history, cost)["first"], first)
        with self.assertRaisesRegex(ValueError, "executed calls"):
            checked_guard_intervals(history, dict(cost, summary=dict(summary, first=dict(first, evaluations=4))))
        with self.assertRaisesRegex(ValueError, "actual evaluation"):
            checked_guard_intervals(history, dict(cost, evaluations=rows[1:]))
        with self.assertRaisesRegex(ValueError, "intervals"):
            checked_guard_intervals(history, dict(cost, evaluations=[rows[0], dict(rows[1], start_ns=-1)]))

    def test_joint_bindings_continue_after_an_earlier_hit(self):
        from itertools import product
        from tests.bench.v14_numeric_process import checked_guard_joint_bindings, digest

        options = [["a", "b", "c"]] * 3
        sources = [["a"] * 3, ["b"] * 3]
        words = [(x, y, z) for z, y, x in product("abc", repeat=3)]
        singles = sorted(w for w in words if max(w.count("a"), w.count("b")) >= 2)
        joint = [w for w in words if w not in singles]
        key = digest(["guard-joint-v1", "letters", 1, "letters", sources, options])
        boundary = len(singles) + 1
        block = dict(method="letters", identity=key, options=options, sources=sources, previous=2, work=2,
                     single_start=1, single_attempted=list(range(1, boundary)), start=boundary,
                     attempted=list(range(boundary, boundary+4)), position=4, exhausted=False)
        proposals = [dict(kind="first_generation", outcome="supported",
                          trace=dict(kind="ApplyMethod", method="letters", operators=list(word)))
                     for word in singles + joint[:4]]
        history = dict(scope="letters", port=1, available=["letters"], proposals=proposals,
                       search=dict(schedules=[]), joint_bindings=dict(version=1, blocks=[block]))
        checked_guard_joint_bindings(history)
        # An evaluation error must preserve the attempted prefix, never
        # silently upgrade a truncated list of successful terms.
        pending = proposals.pop()
        last = block["attempted"].pop()
        with self.assertRaisesRegex(ValueError, "unfinished"):
            checked_guard_joint_bindings(history)
        proposals[-1]["outcome"] = "evaluation_error"
        checked_guard_joint_bindings(history)
        proposals[-1]["outcome"] = "supported"
        block["attempted"].append(last)
        proposals.append(pending)
        block["exhausted"] = True
        with self.assertRaisesRegex(ValueError, "unfinished"):
            checked_guard_joint_bindings(history)
        block["exhausted"] = False
        proposals[-1], proposals[-2] = proposals[-2], proposals[-1]
        with self.assertRaisesRegex(ValueError, "ordered binding"):
            checked_guard_joint_bindings(history)
        block["identity"] = digest(["changed"])
        with self.assertRaisesRegex(ValueError, "operator domain"):
            checked_guard_joint_bindings(history)
        block["identity"] = key
        history["joint_bindings"]["version"] = 2
        schedule = dict(method="letters", joint=True, default=joint[2:4], order=[2, 1],
                        start=boundary+2, attempted=block["attempted"][2:])
        history["search"]["schedules"].append(schedule)
        for p, index in zip(proposals[-4:], (1, 2, 4, 3)):
            p["joint_binding"] = dict(kind="recheck" if index <= 2 else "new", position=index)
        checked_guard_joint_bindings(history)
        proposals[-4]["joint_binding"]["kind"] = "new"
        with self.assertRaisesRegex(ValueError, "recheck"):
            checked_guard_joint_bindings(history)
        proposals[-4]["joint_binding"]["kind"] = "recheck"
        schedule["start"] -= 1
        with self.assertRaisesRegex(ValueError, "previous binding"):
            checked_guard_joint_bindings(history)

    def test_first_read_depends_on_scope_and_purpose_not_aliases(self):
        from tests.bench.v14_numeric_process import guard_read_origin

        seen = {}
        def read(index, purpose, stage, scope="letters"):
            return guard_read_origin(seen, scope, 1, "abc", purpose, index, dict(kind=stage))
        self.assertTrue(read(1, "prediction", "new")["first"])
        again = read(2, "prediction", "recheck")
        self.assertEqual(again, dict(first=False, first_for_purpose=False, first_event=1,
                                     purpose_event=1, stage="recheck"))
        later = read(3, "control", "recheck")
        self.assertEqual(later, dict(first=False, first_for_purpose=True, first_event=1,
                                     purpose_event=3, stage="recheck"))
        self.assertTrue(read(4, "control", "new", "other")["first"])

    def test_distinct_scopes_and_retired_preferences(self):
        from tests.bench.v14_numeric_process import guard_binding_order, guard_binding_support

        default = [("a",), ("b",), ("c",), ("d",)]
        def source(name, scope, status="supported"):
            return dict(operators=[name], scope=scope, status=status)
        rows = [source("a", "x"), source("a", "x"), source("b", "x"), source("b", "z"),
                source("c", "current"), source("d", "y"), source("d", "y", "refuted")]
        self.assertEqual(guard_binding_support(default, rows, "current"), [1, 2, 0, 0])
        self.assertEqual(guard_binding_order(default, rows, "current", version=1), [1, 2, 3, 4])
        self.assertEqual(guard_binding_order(default, rows, "current", version=2), [2, 1, 3, 4])

    def test_first_success_uses_a_fixed_program_set(self):
        from itertools import permutations
        from tests.bench.v14_numeric_process import guard_search_comparison

        programs = ["old", "x", "y", "y", "z"]
        for order in permutations(range(1, 6)):
            seen = {"old": 1}
            rows = [dict(program="old", kind="ordinary", first=1, outcome="supported")]
            for i in order:
                key = programs[i-1]
                reused = key in seen
                rows.append(dict(program=key, first=seen.setdefault(key,len(rows)+1),
                                 kind="equivalent_source" if reused else "first_generation",
                                 outcome="reused" if reused else "supported" if key == "y" else "unknown"))
            schedule = dict(order=order, attempted=list(range(2, 7)), start=2)
            result = guard_search_comparison(schedule, rows)
            actual = list(dict.fromkeys(programs[i-1] for i in order if i != 1))
            self.assertEqual(result["evaluated"], 3)
            self.assertEqual(result["delta"], 1-actual.index("y"))
            self.assertEqual(result["original"]["index"], 3)
            self.assertIsNone(guard_search_comparison(dict(schedule,attempted=[2]), rows))
