"""Independent order algebra and replay. No solver, SDK or public actions run here."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import unittest

from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import Evidence, key, natural_join, order_read, order_truth


def scope(comparison, members, *, name="axis", **definition):
    signature = dict(name=name, role="member", unit="point", version=1, comparison=comparison)
    signature.update(definition)
    atoms = list(map(key, members))
    return dict(axis=name, domain="reference", definition=signature, known=atoms, possible=atoms)


class DirectedOrder(unittest.TestCase):
    def test_only_the_continuous_command_suffix_is_an_association_input(self):
        from tests.bench.v14_program_process import _checked_order_value

        def history(action, previous, version=2, schema=5):
            value = scope("prefix", previous, name="time", role="history", unit="command", version=version)
            value["domain"] = f"public-association/v1/{action}/time"
            return _checked_order_value(value, schema, True)

        self.assertEqual(history(1, [3, 3])[0], "time")
        self.assertEqual(history(7, [])[0], "time")
        self.assertEqual(history(2, [0, 1, 7], version=1, schema=4)[0], "time")
        for action, previous in ((1, [1, 7, 2]), (2, [0, 1]), (7, [3])):
            with self.assertRaisesRegex(ValueError, "isolated"):
                history(action, previous)
        with self.assertRaisesRegex(ValueError, "definition"):
            history(1, [2], version=1)

    def test_original_history_excludes_plausible_but_unobserved_commands(self):
        from tests.bench.v21_order_replay import check_prefixes

        timeline = {"e": (2, ["1", "3"])}
        value = dict(axis="time", domain="public-association/v1/2/time", known=["1", "3"], possible=["1", "3"])
        row = dict(bindings=dict(event="e"), value=value)
        info = dict(order_schema=5, input=dict(contents=dict(rows=[row])))
        self.assertEqual(check_prefixes(info, timeline), {"e"})
        for changed in (["3", "1"], ["2", "1", "3"], ["3"]):
            value.update(known=changed, possible=changed)
            with self.assertRaisesRegex(ValueError, "suffix"):
                check_prefixes(info, timeline)

    def test_definition_and_domain_are_part_of_the_comparison(self):
        left = scope("subset", [0])
        right = scope("subset", [0, 1])
        self.assertIs(order_truth(left, right), True)
        self.assertIs(order_truth(right, left), False)
        self.assertIsNone(order_truth(left, dict(right, domain="other")))
        for attr, value in (("role", "support"), ("unit", "pixel"), ("version", 2), ("comparison", "prefix")):
            with self.subTest(attr=attr):
                other = dict(right, definition=dict(right["definition"], **{attr: value}))
                self.assertIsNone(order_truth(left, other))
        for op in ("none", "unregistered", "simulates"):
            self.assertIsNone(order_truth(scope(op, [0]), scope(op, [0])))
        for op in ("extension", "implies", "submap", "transition_subset"):
            self.assertIs(order_truth(scope(op, [0]), scope(op, [0, 1])), True)

    def test_context_and_typed_bindings(self):
        context = dict(program=dict(op="project", input="object", columns=[4, 5]),
                       clock="command", frame="subject", phase="before", uses=["recall"])
        left = scope("subset", [0], **context)
        for attr, value in (("clock", "frame"), ("frame", "world"), ("phase", "after"),
                            ("uses", ["filter"]), ("program", dict(context["program"], columns=[5, 4]))):
            with self.subTest(attr=attr):
                other = scope("subset", [0], **dict(context, **{attr: value}))
                self.assertIsNone(order_truth(left, other))
        joined = natural_join([[dict(x=0), dict(y=7)], [dict(x=False, z=2)]])
        self.assertEqual(joined, {key(dict(x=False, y=7, z=2))})

    def test_unsupported_use_is_open_even_when_both_signatures_match(self):
        left = scope("subset", [0], program=None, clock="command", frame="subject",
                     phase="before", uses=["predict"])
        self.assertIsNone(order_truth(left, left))
        self.assertIs(order_truth(left, left, use="predict"), True)
        self.assertIsNone(order_truth(left, left, use="control"))
        for uses in ([], ["control"], ["recall", "recall"]):
            bad = dict(left, definition=dict(left["definition"], uses=uses))
            with self.assertRaises(ValueError):
                order_truth(bad, bad)

    def test_finite_order_matches_all_completions(self):
        universe = [set(), {1}, {2}, {1, 2}]
        intervals = []
        for lower, upper in product(universe, repeat=2):
            if lower <= upper:
                value = scope("subset", sorted(lower))
                value["possible"] = list(map(key, sorted(upper)))
                intervals.append((value, [x for x in universe if lower <= x <= upper]))
        for (left, xs), (right, ys) in product(intervals, repeat=2):
            outcomes = {x <= y for x in xs for y in ys}
            expected = outcomes.pop() if len(outcomes) == 1 else None
            self.assertIs(order_truth(left, right), expected)

    def test_open_bounds_do_not_award_missing_evidence(self):
        left = scope("subset", [0])
        open_left = dict(left, possible=None)
        self.assertIsNone(order_truth(open_left, left))
        self.assertIs(order_truth(left, open_left), True)
        self.assertIs(order_truth(open_left, scope("subset", [])), False)
        self.assertIsNone(order_truth(left, dict(scope("subset", []), possible=["0"])))
        with self.assertRaises(ValueError):
            order_truth(dict(left, possible=[]), left)

    def test_sequence_operator_respects_repeats_on_any_axis(self):
        left = scope("prefix", [1, 1])
        right = scope("prefix", [1, 2, 1])
        self.assertIs(order_truth(left, right), False)
        self.assertIs(order_truth(left, dict(right, possible=None)), False)
        self.assertIs(order_truth(left, right, mode="subsequence"), True)
        self.assertIsNone(order_truth(left, right, mode="subset"))
        self.assertIs(order_truth(scope("subsequence", [1, 1]), scope("subsequence", [1, 2])), False)
        self.assertIs(order_truth(scope("subsequence", [1, 2]), scope("subsequence", [0, 1, 2])), True)
        self.assertIs(order_truth(scope("subset", [1], name="time"), scope("subset", [2, 1], name="time")), True)

    def test_closed_simulation_requires_a_matching_continuation_per_left_edge(self):
        def graph(*arcs, source="frozen", output=1):
            states = [dict(id=i, observation=0, terminal=not successors,
                           enabled=["advance"] if successors else [],
                           transitions=[dict(action="advance", output=output, next=j) for j in successors])
                      for i, successors in enumerate(arcs)]
            return scope("simulates", [dict(initial=0, states=states, source=source)])

        loop = graph([0])
        cycle = graph([1], [0])
        choice = graph([0, 1], [])
        stop = graph([1], [2], [])
        self.assertIs(order_truth(loop, cycle), True)
        self.assertIs(order_truth(cycle, loop), True)
        self.assertIs(order_truth(loop, choice), True)
        self.assertIs(order_truth(choice, loop), False)
        self.assertIs(order_truth(loop, stop), False)
        self.assertIs(order_truth(loop, graph([0], output=2)), False)
        for missing in (graph([1]), graph([0], source=""), graph([0], output=True),
                        dict(loop, possible=None), scope("simulates", [[1, 2, 3]])):
            self.assertIsNone(order_truth(loop, missing))

    def test_partition_refinement_checks_the_input_classes(self):
        fine = scope("refines", [[1, 1], [2, 2], [3, 3]])
        coarse = scope("refines", [[1, False], [2, False], [3, True]])
        self.assertIs(order_truth(fine, coarse), True)
        self.assertIs(order_truth(coarse, fine), False)
        self.assertIsNone(order_truth(fine, dict(coarse, possible=None)))
        self.assertIs(order_truth(dict(coarse, possible=None), fine), False)
        self.assertIsNone(order_truth(fine, scope("refines", [[1, 1]])))
        for bad in ([[1]], [[1, 1], [1, 2]]):
            with self.assertRaises(ValueError):
                order_truth(scope("refines", bad), coarse)


def projection(columns, rows):
    program = dict(op="project", input="object", columns=columns)
    name = "projection_" + semantic_digest(program)
    projected = sorted({key([row[col - 1] for col in columns]) for row in rows})
    signature = dict(name=name, role="member", unit="incidence", version=1, comparison="subset",
                     program=program, clock="command", frame="subject", phase="before", uses=["recall"])
    return dict(axis=name, domain="public-association/v1/6/" + name, definition=signature,
                known=projected, possible=projected)


def sign(info):
    packet = info["input"]
    packet["stamp"] = semantic_digest(packet["contents"])


def receipt(schema=2, *, signed=True, partial=False):
    objects = [["selected", "contains", 0, y, 7] for y in range(2)]
    members = [
        ("set", "support", "pixel", "subset", [[0, 0], [0, 1]]),
        ("attribute", "satisfier", "location", "extension", [[0, 0]]),
        ("condition", "satisfier", "public-color", "implies", [1]),
        ("object", "member", "incidence", "submap", objects),
        ("mechanism", "endpoint", "witnessed-transition", "transition_subset" if schema == 2 else "simulates",
         [[6, 7, 7]]),
        ("time", "history", "command", "prefix", [0, 6, 6]),
    ]
    values = []
    for axis, role, unit, op, rows in members:
        v = scope(op, rows, name=axis, role=role, unit=unit, version=schema if axis == "mechanism" else 1)
        v["domain"] = "public-association/v1/6/" + axis
        if not signed:
            del v["definition"]
        values.append(v)
    if partial:
        values[2]["possible"] = None
    if schema == 2:
        values.append(projection([4, 5], objects))
    requests = deepcopy(values)
    if schema == 2:
        values.append(projection([5], objects))
    instance = "event/" + semantic_digest(objects)
    binding = dict(event="event", instance=instance, subject="role-1")
    reads = sorted(["prior", "event", instance])
    rows = [dict(id=instance + "/" + v["axis"], indexed=True, value=v,
                 reads=reads.copy(), bindings=binding.copy()) for v in values]
    groups = sorted([[v["axis"], v["domain"]] for v in values])
    checkpoint = dict(rows=sorted(rows, key=lambda row: row["id"]), closed=groups,
                      versions=[[*group, 2] for group in groups])
    postings = [dict(axis=r["axis"], domain=r["domain"], atom=atom,
                     digest=sha256(atom.encode()).hexdigest(), records=[instance + "/" + r["axis"]])
                for r in requests for atom in r["known"]]
    info = dict(input=dict(contents=checkpoint), requests=requests, query_event="event", postings=postings,
                known=[] if partial else [binding], unknown=[binding] if partial else [], reads=reads,
                ranked=[instance], eligible={instance: "event"}, consumer="recall_associations",
                shared_conflict=None, missing=[])
    if schema == 2:
        info["order_schema"] = 2
    sign(info)
    return info


class PublicRecall(unittest.TestCase):
    def replay(self, info):
        state = Evidence()
        result = order_read(info, state, {}, dict(prior=1, event=2, future=3), "event")
        self.assertEqual(result, ("event", info["input"]["contents"], info["ranked"]))
        return state

    def rejected(self, info, *, resign=True):
        if resign:
            sign(info)
        state = Evidence()
        with self.assertRaises(ValueError):
            order_read(info, state, {}, dict(prior=1, event=2, future=3), "event")
        self.assertFalse(state.counts)

    def test_production_legacy_and_partial(self):
        for info in (receipt(1, signed=False), receipt(1), receipt()):
            state = self.replay(info)
            self.assertEqual(state.counts["P14"]["shared_binding"], 1)
            self.assertEqual(state.counts["P15"]["canonical_hit"], len(info["postings"]))
            self.assertFalse(any(axis.startswith("projection_") for axis in state.counts["P13"]))
        partial = receipt(partial=True)
        self.assertEqual(self.replay(partial).counts["P13"]["unknowns"], 1)
        partial["known"], partial["unknown"] = partial["unknown"], []
        self.rejected(partial)
        historical = receipt(1)["requests"][4]
        self.assertIsNone(order_truth(historical, historical))

    def test_unbound_subject_and_count_members(self):
        info = dict(receipt(), order_schema=3, role_semantics="present-or-unbound")
        rows = info["input"]["contents"]["rows"]
        for row in rows:
            row["bindings"]["subject"] = None
        info["known"][0]["subject"] = None
        self.rejected(info)
        info["unknown"], info["known"] = info["known"], []
        self.replay(info)
        for row in rows:
            row["bindings"]["subject"] = "count-domain-token"
        info["unknown"][0]["subject"] = "count-domain-token"
        info["known"], info["unknown"] = info["unknown"], []
        self.rejected(info)
        attr = next(r["value"] for r in rows if r["value"]["axis"] == "attribute")
        attr["definition"].update(role="member", version=2, unit="relative-component-color")
        post = next(r for r in info["postings"] if r["axis"] == "attribute")
        for pigment in (7, 8):
            atom = key([0, 0, pigment])
            post.update(atom=atom, digest=sha256(atom.encode()).hexdigest())
            attr.update(known=[atom], possible=[atom])
            info["requests"][1] = deepcopy(attr)
            sign(info)
            if pigment == 7:
                self.replay(info)
            else:
                self.rejected(info)

    def test_schema_and_material_must_agree(self):
        for schema in (True, 0, 1, 3):
            self.rejected(dict(receipt(), order_schema=schema))
        self.rejected(dict(receipt(1), order_schema=2))
        old = receipt(1)
        old["requests"][0].pop("definition")
        self.rejected(old)
        for schema in (1, 2):
            for attr, wrong in (("version", True), ("comparison", "submap"), ("unit", "cell"),
                                ("role", "changed"), ("name", "object")):
                with self.subTest(schema=schema, attr=attr):
                    info = receipt(schema)
                    info["requests"][0]["definition"][attr] = wrong
                    self.rejected(info)
                    for row in info["input"]["contents"]["rows"]:
                        if row["value"]["axis"] == "set":
                            row["value"]["definition"][attr] = wrong
                    self.rejected(info)

    def test_projection_recomputed_for_requested_and_unrequested_axes(self):
        for columns in ([4, 5], [5]):
            info = receipt()
            value = next(row["value"] for row in info["input"]["contents"]["rows"]
                         if row["value"]["definition"].get("program", {}).get("columns") == columns)
            value["possible"] = value["known"] = ["[0]"]
            if len(columns) == 2:
                info["requests"][-1] = deepcopy(value)
            self.rejected(info)
        for attr, wrong in (("clock", "other"), ("frame", "other"), ("phase", "after"),
                            ("uses", ["plan"]), ("program", dict(op="project", input="object", columns=[1]))):
            info = receipt()
            info["requests"][-1]["definition"][attr] = wrong
            self.rejected(info)
        info = receipt()
        del info["requests"][-1]["definition"]["uses"]
        self.rejected(info)

    def test_candidate_ranking_and_query_identity_are_replayed(self):
        info = receipt()
        checkpoint = info["input"]["contents"]
        # A second binding of the same event agrees on all but two axes.
        extra = "event/" + semantic_digest("other")
        rows = deepcopy(checkpoint["rows"])
        for row in rows:
            axis = row["value"]["axis"]
            row["id"] = extra + "/" + axis
            row["bindings"].update(instance=extra, subject="role-2")
            row["reads"] = sorted(["event", "prior", extra])
            if axis == "time":
                row["value"].update(known=["0", "6"], possible=["0", "6"])
            elif axis == "attribute":
                row["value"].update(known=["[1,1]"], possible=["[1,1]"])
        checkpoint["rows"] = sorted(checkpoint["rows"] + rows, key=lambda row: row["id"])
        for version in checkpoint["versions"]:
            version[2] += 1
        for hit in info["postings"]:
            if hit["axis"] != "attribute":
                hit["records"] = sorted(hit["records"] + [extra + "/" + hit["axis"]])
        info["eligible"][extra] = "event"
        info["reads"] = sorted(info["reads"] + [extra])
        info["ranked"].append(extra)
        sign(info)
        self.replay(info)
        self.rejected(dict(info, ranked=info["ranked"][::-1]))
        # Same event alone cannot justify splicing queries from both bindings.
        info["requests"][5] = next(row["value"] for row in rows if row["value"]["axis"] == "time")
        self.rejected(info)

    def test_named_but_unclosed_dimension_is_not_complete(self):
        info = receipt()
        removed = info["input"]["contents"]["closed"].pop()
        self.rejected(info)
        info["missing"] = [removed]
        sign(info)
        self.assertEqual(self.replay(info).counts["P13"]["unknowns"], 1)
        info["shared_conflict"] = dict(failed=1, reason="empty_dimension")
        self.rejected(info)

    def test_checkpoint_identity_provenance_and_canonical_members(self):
        for mutation in (
            lambda x: x["requests"].clear(),
            lambda x: x["requests"].append(deepcopy(x["requests"][-1])),
            lambda x: x["requests"][0].update(domain="public-association/v1/5/set"),
            lambda x: x["requests"][5]["known"].pop(),
            lambda x: x["input"]["contents"]["rows"].pop(),
            lambda x: x["input"]["contents"]["rows"][0].update(id="forged"),
            lambda x: x["input"]["contents"]["rows"][0]["bindings"].update(subject="other"),
            lambda x: x["input"]["contents"]["rows"][0]["reads"].append("future"),
            lambda x: x["input"]["contents"]["rows"][0]["value"].update(possible=[]),
            lambda x: x["input"]["contents"]["rows"][0]["value"].update(known=["[0, 0]"]),
            lambda x: x["input"]["contents"]["versions"].append(x["input"]["contents"]["versions"][0]),
            lambda x: x["eligible"].update({x["ranked"][0]: "future"}),
            lambda x: x["postings"].pop(),
            lambda x: x["postings"][0].update(digest="other"),
            lambda x: x["ranked"].clear(),
            lambda x: x["known"].append(x["known"][0]),
        ):
            info = receipt()
            mutation(info)
            self.rejected(info)
        info = receipt()
        info["input"]["stamp"] = "stale"
        self.rejected(info, resign=False)



def frontier_case():
    template = receipt()["requests"][:6]
    template[5]["definition"]["version"] = 2
    template[5].update(known=["1"], possible=["1"])
    shapes = dict(ref=[(0, 0), (1, 0), (0, 1)], aa=[(0, 0), (1, 0)], zz=[(0, 0), (0, 1)],
                  bb=[(0, 0)], rival=[(0, 0)])
    ids = {k: k+"/"+semantic_digest(v) for k, v in shapes.items()}
    rows, reads = [], set()
    for name, shape in shapes.items():
        objects = [["selected", "contains", *p, 7] for p in sorted(shape)]
        values = deepcopy(template) + [projection([col], objects) for col in (4, 3)]
        for i, members in ((0, sorted(shape)), (3, objects), (4, [[6, 7, 8 if name == "rival" else 7]])):
            values[i]["known"] = values[i]["possible"] = list(map(key, members))
        bindings = dict(event=name, instance=ids[name], subject="role-1")
        if name == "ref":
            requests, known = values, [bindings]
        sources = sorted(["prior", name, ids[name]])
        reads.update(sources)
        rows.extend(dict(id=ids[name]+"/"+v["axis"], indexed=True, value=v,
                         reads=sources, bindings=bindings) for v in values)
    groups = sorted([[v["axis"], v["domain"]] for v in requests])
    checkpoint = dict(rows=sorted(rows, key=lambda r: r["id"]), closed=groups,
                      versions=[[*g, len(shapes)+1] for g in groups])
    postings = [dict(axis=v["axis"], domain=v["domain"], atom=a, digest=sha256(a.encode()).hexdigest(),
                     records=sorted(row["id"] for row in rows if row["value"]["axis"] == v["axis"]
                                    and a in row["value"]["known"]))
                for v in requests for a in v["known"]]
    study = dict(ref=ids["ref"], eligible=[ids["rival"]], unresolved=[], selected=[],
                 alternatives=[dict(columns=[j], deletions=[dict(column=j, rival=ids["rival"])]) for j in (4, 3)])
    guard = dict(scope=None, rule="rule", slot=1, input=[ids[i] for i in ("zz", "aa", "zz", "rival", "bb", "ref")],
                 order=[6, 2, 1, 3, 5, 4])
    info = dict(order_schema=8, role_semantics="present-or-unbound", input=dict(contents=checkpoint),
                requests=requests, query_event="ref", postings=postings, known=known, unknown=[],
                reads=sorted(reads), ranked=list(ids.values()), eligible={v: k for k, v in ids.items()},
                consumer="recall_associations", shared_conflict=None, missing=[], contrasts=study,
                spatial=None, context=None, shape_hints=[], guard_use=guard,
                projection_votes=[[0, 0], [2, 0], [0, 2], [2, 2], [2, 2]])
    sign(info)
    return info, {"prior": 1, **{name: i for i, name in enumerate(shapes, 2)}}


class CommonProjection(unittest.TestCase):
    def test_effect_signals_scope_and_windows(self):
        from scripts.v22_health import History
        from scripts.v22_order_frontier import frontier_observations, order_frontier

        info, seq = frontier_case()
        trial = order_frontier(info, seq, "rival")
        excluded = [dict(trial, guard=None), dict(trial, separation_complete=None)]
        self.assertEqual(frontier_observations(excluded, "rival"), {})
        with self.assertRaises(ValueError):
            frontier_observations([trial], "prior")
        history = History(5)
        for step in range(1, 16):
            # Three disjoint windows with 0, 1 and 2 failed separations.
            sample = dict(trial, cutoff=str(step))
            rows = [sample, sample, dict(sample, separation_complete=step not in (10, 14, 15))]
            observations = frontier_observations(rows, str(step))
            self.assertEqual(len(observations), 1)
            signal = history.update(step, next(iter(observations.values())))
        self.assertEqual(signal["trend"], "worsening_twice")
        self.assertEqual(signal["failures_latest_first"], [2, 1, 0])
        self.assertEqual(signal["first_failure"], 14)
        self.assertEqual(history.update(16, True)["event"], "recovered")
        different = dict(trial, guard=dict(trial["guard"], owner="other"))
        self.assertEqual(len(frontier_observations([trial, different], "rival")), 2)

    def test_common_answer_and_guard_occurrences(self):
        from scripts.v22_order_frontier import order_frontier

        info, seq = frontier_case()
        result = order_frontier(info, seq, "rival")
        self.assertEqual(result["opportunity"], 1)
        self.assertTrue(result["separation_complete"])
        self.assertEqual(result["guard"]["occurrences"], 6)
        self.assertEqual(result["conflicts"], 2)
        self.assertEqual(result["without_projections"]["moved"], 2)
        self.assertEqual(result["removals"][0]["columns"], [4])
        self.assertEqual(result["removals"][1]["first"]["position"], 2)
        self.assertEqual(order_frontier(receipt(), dict(prior=1, event=2), "event")["status"], "unobserved")
        for mutate in (
            lambda v: v["requests"].pop(),
            lambda v: v["projection_votes"].pop(),
            lambda v: v["projection_votes"][1].__setitem__(0, 0),
            lambda v: v["projection_votes"][0].__setitem__(0, False),
            lambda v: v["contrasts"].update(selected=[4]),
            lambda v: v["contrasts"]["alternatives"][0]["deletions"].clear(),
            lambda v: v["ranked"].reverse(),
            lambda v: v["guard_use"]["order"].pop(),
            lambda v: v["guard_use"]["order"].__setitem__(2, 3),
            lambda v: v["shape_hints"].append({}),
            lambda v: v.update(order_schema=7),
        ):
            broken = deepcopy(info)
            mutate(broken)
            with self.assertRaises(ValueError):
                order_frontier(broken, seq, "rival")
        with self.assertRaises(ValueError):
            order_frontier(info, seq, "ref")


class ProjectionCover(unittest.TestCase):
    def test_all_rivals_and_deletion_witnesses(self):
        from tests.bench.v14_program_process import _check_projection_cover

        def case(height, color, outcome):
            members = [["selected", "contains", 0, i, color] for i in range(height)]
            return {"object": dict(value=scope("subset", members, name="object")),
                    "mechanism": dict(value=scope("transition_subset", [[1, color, outcome]], name="mechanism"))}

        rows = dict(q=case(2, 3, 7), position=case(1, 3, 8), color=case(2, 4, 8), same=case(2, 3, 8))
        rows["q"]["p"] = dict(value=dict(axis="p", definition=dict(program=dict(columns=[4, 5]))))
        cover = dict(ref="q", eligible=["color", "position"], unresolved=[dict(id="same", reason="same_subject")],
                     selected=[4, 5], alternatives=[dict(columns=[4, 5], deletions=[
                         dict(column=4, rival="position"), dict(column=5, rival="color")])])
        info = dict(eligible={k: k for k in rows}, query_event="q", contrasts=cover,
                    requests=[r["value"] for r in rows["q"].values()])
        _check_projection_cover(info, rows)
        for k, v in (("unresolved", []), ("eligible", ["position"]), ("selected", [5]), ("alternatives", [])):
            with self.assertRaises(ValueError):
                _check_projection_cover(dict(info, contrasts=dict(cover, **{k: v})), rows)
        cover["alternatives"][0]["deletions"][0]["rival"] = "color"
        with self.assertRaises(ValueError):
            _check_projection_cover(info, rows)


if __name__ == "__main__":
    unittest.main()
