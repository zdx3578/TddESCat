"""Check evidence locality, causal use and re-binding of the offline dimension programs."""
import copy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from scripts.v21_common_dimensions import ReceiptIndexer, control_values
from scripts.v21_condition_dimensions import Conditions, Context, smallest, verify_guard
from scripts.v21_dimension_program import Catalog, identify
from scripts.v21_dimension_store import Library
from scripts.v21_holding_dimensions import readers
from scripts.v21_receipt_dimensions import SCHEMA, UNITS


class DimensionSignatures(unittest.TestCase):
    def test_reuse_without_data_and_no_unpaid_identity(self):
        c = Catalog()
        ports = readers(c)
        first = ports["features"]["fixed_site"]
        second = ports["features"]["other_moves"]
        k = c.combine("hold", "all", first, second)
        self.assertEqual(c.combine("hold", "all", second, first), k)
        a = c.bind(dict(occupancy=[1, 2], protected_site=1, transfer=[1, 3, 2]))
        b = c.bind(dict(occupancy=[1, 2], protected_site=2, transfer=[1, 3, 2]))
        self.assertTrue(a.get(k, "plan", "before").value)
        old = dict(a.readings)
        self.assertIs(a.get(k, "predict", "before"), old[k])
        self.assertEqual(old, a.readings)
        self.assertFalse(b.get(k, "plan", "before").value)
        self.assertEqual(len(a.requests), 2)
        self.assertNotIn("occupancy", c.nodes[k]["program"])
        with self.assertRaises(ValueError):
            c.combine("hold", "all", second, ports["features"]["still_covered"])
        self.assertNotEqual(c.combine("hold", "all", second, first, version=2), k)
        saved = c.export()
        self.assertEqual(saved, Catalog.restore(saved).export())
        for change in ({"uses": ["act"]}, {"clock": "other"}, {"program": {"op": "guess"}},
                       {"phase": "final"}, {"unit": "count"}):
            changed = copy.deepcopy(saved)
            changed[-1].update(change)
            with self.assertRaises((ValueError, KeyError)):
                Catalog.restore(changed)
        with self.assertRaises(ValueError):
            Catalog.restore(list(reversed(saved)))

    def test_selected_information_is_visible_and_typed(self):
        c = Catalog()
        self.assertEqual(identify([c.nodes[c.port(name)] for name in UNITS]), SCHEMA)
        self.assertFalse(c.select("plan", "before"))
        ports = readers(c)
        e = c.bind(dict(occupancy=[1], transfer=[2, 1], observed_occupancy=[2]))
        self.assertTrue(e.get(ports["check"]).value)
        self.assertIn(ports["features"]["fixed_site"], c.select("plan", "before", "boolean"))
        self.assertNotIn(ports["check"], c.select("predict", "before"))
        for key, use, phase in ((ports["check"], "plan", "final"), (ports["check"], "verify", "before"),
                                (ports["truth"], "plan", "before"), (c.port("state"), "predict", "indexed"),
                                (c.port("issued"), "filter", "before")):
            with self.assertRaises(ValueError):
                e.get(key, use, phase)
        with self.assertRaises(ValueError):
            c.combine("bad", "equal", c.port("writes"), c.port("stable_at"))
        with self.assertRaises(ValueError):
            c.combine("bad", "all", ports["check"], ports["check"])
        for values in (dict(transfer=[1, 1], occupancy=[1]), dict(transfer=[1], occupancy=[2]),
                       dict(transfer=[True], occupancy=[1]), dict(transfer=[1], occupancy=[1, 1])):
            with self.assertRaises(ValueError):
                c.bind(values).get(c.by_name["predicted_occupancy", 1])

    def test_missing_is_distinct_from_zero(self):
        c = Catalog()
        k = c.combine("precision", "rate", c.port("correct_writes"), c.port("writes"))
        self.assertEqual(c.bind(dict(writes=0, correct_writes=0)).get(k).reason, "nonpositive_denominator")
        self.assertEqual(c.bind(dict(writes=5)).get(k).reason, "missing_input")
        self.assertEqual(c.bind(dict(writes=2, correct_writes=0)).get(k).value, [0, 1])
        self.assertEqual(c.bind(dict(writes=4, correct_writes=2)).get(k).value, [1, 2])
        self.assertEqual(c.bind({}, unknown={"writes": "not_scheduled"}).get(c.port("writes")).reason,
                         "not_scheduled")


class Dependencies(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"library.db"

    def test_future_and_cross_run_sources_roll_back(self):
        for case in ("future", "other_run", "withdrawn"):
            with self.assertRaises(ValueError), Library(self.path) as lib:
                a = lib.run("a", {"x": 1})
                other = lib.run("b", {"x": 2}) if case == "other_run" else a
                first = lib.source(a, "a", 10, [0])
                bad = lib.source(other, "b", 11 if case == "future" else 5, [1])
                if case == "withdrawn":
                    lib.revise(bad, True, "challenged")
                lib.grounds(first, "uses", [bad])
            with Library(self.path, readonly=True) as lib:
                self.assertEqual(lib.statistics()["source"], 0)

    def test_selective_overlapping_revocation_and_dependent_applications(self):
        with Library(self.path) as lib:
            c = lib.catalog
            a, b = c.port("writes"), c.port("correct_writes")
            precision = c.combine("ratio", "rate", b, a)
            certain = c.combine("exact", "equal", b, a)
            first = c.combine("representative", "all", certain, c.port("member_match"))
            lib.publish()
            run = lib.run("one", {"raw": 1})
            x, y, z = (lib.source(run, str(i), i, [i]) for i in range(3))
            e = c.bind(dict(writes=2, correct_writes=2, member_match=True))
            e.get(precision)
            e.get(first)
            ids = lib.record(z, "main", {}, e, dependencies={"past": (x, y)}, basis_by_name={"writes": "past"})
            origin = lib.explain(first, "test", {"method": "equal"}, 3, {"support": [ids[first]]})
            alternate = lib.explain(certain, "test", {"method": "independent"}, 7, {"other": [ids[b]]})
            r = lib.run("two", {"raw": 2})
            q = lib.source(r, "new", 0, [8])
            independent = lib.record(q, "rebind", {}, e)
            lib.apply(origin, independent[first], "verify")
            self.assertEqual(lib.supported(origin, "verify"), 1)
            with self.assertRaises(ValueError):
                lib.apply(origin, independent[precision], "verify")
            for src, remove, size in ((x, True, 4), (y, True, 0), (x, False, 0), (y, False, 4)):
                rev = lib.revise(src, remove, "check dependency")
                self.assertEqual(len(rev["changed"]), size)
                self.assertEqual(rev["examined"], 4)
                self.assertTrue(lib.usable(alternate))
                self.assertEqual(lib.value(independent[first]), (True, None))
                self.assertEqual(lib.value(ids[b]), (2, None))
                self.assertEqual(lib.verify(), 2*len(ids))
                self.assertEqual(lib.supported(origin, "verify"), int(src == y and not remove))
                self.assertEqual(lib.value(ids[first]), (True, None) if lib.usable(origin) else (None, "withdrawn"))
        with Library(self.path, readonly=True) as lib:
            self.assertEqual(lib.proofs("test"), [(origin, first), (alternate, certain)])
            self.assertEqual(lib.counts(precision), {"[1,1]": 2})
            self.assertEqual(lib.counts(first, r), {"true": 1})
            with self.assertRaises(sqlite3.OperationalError):
                lib.run("blocked", {"raw": 0})

    def test_corrupted_value_or_authorization(self):
        with Library(self.path) as lib:
            c = lib.catalog
            k = c.combine("exact", "equal", c.port("writes"), c.port("correct_writes"))
            lib.publish()
            r = lib.run("trace", {"a": 1})
            s = lib.source(r, "sample", 1, [1])
            e = c.bind(dict(writes=1, correct_writes=1))
            e.get(k)
            ids = lib.record(s, "one", {}, e)
            self.assertEqual(lib.verify(), 3)
        for statement in ("UPDATE reading SET value='false' WHERE id=?", "UPDATE consumer SET purpose='act' WHERE reading=?"):
            with self.assertRaises(ValueError), Library(self.path) as lib:
                lib.db.execute(statement, (ids[k],))
                lib.verify()
        with Library(self.path) as lib:
            lib.db.execute("DELETE FROM argument")
        with self.assertRaises(ValueError), Library(self.path):
            pass


class RecoverConditions(unittest.TestCase):
    def setUp(self):
        self.command = [3, -1, -1]
        self.history = {}
        self.rule = dict(command=self.command, move=[2, 1], members=[[[0, 0]], [[1, 0]]], sources=["a", "b"],
                         condition=dict(points=[], mask=9, unresolved=0, accepted=["a", "b"], rejected=["c", "d"],
                         deletion=[dict(field=1, positive="a", negative="c"), dict(field=4, positive="a", negative="d")]))
        for i, (name, action, count) in enumerate((("a", 1, 0), ("b", 1, 0), ("c", 2, 0), ("d", 1, 1))):
            self.history[name] = Context(i+1, None, self.command, (action, -1, -1, count), [3],
                                         np.array([[1, 2]]), np.array([[2, 1]] if i < 2 else [[1, 2]]))
        self.now = copy.deepcopy(self.history["a"])
        self.now.source = 5

    def test_each_field_has_a_deletion_counterexample(self):
        columns, _ = verify_guard(self.rule, self.history, self.now)
        self.assertEqual(columns, (0, 3))
        for patch in (dict(mask=1), dict(mask=11), dict(mask=64), dict(points=[[-1, 0]]), dict(deletion=[]),
                      dict(rejected=["d"]), dict(unresolved=1)):
            rule = copy.deepcopy(self.rule)
            rule["condition"].update(patch)
            with self.assertRaises(ValueError):
                verify_guard(rule, self.history, self.now)
        self.assertEqual(smallest({(2, 2), (3, 2)}, {(2, 2), (3, 3)}), (0, 1))
        with self.assertRaises(ValueError):
            verify_guard(self.rule, self.history, self.history["c"])

    def test_bound_evidence_does_not_export_allowed_values(self):
        with TemporaryDirectory() as tmp, Library(Path(tmp)/"data.db") as lib:
            run = lib.run("claim", {"before": 1})
            for i in range(5):
                self.assertEqual(lib.source(run, str(i), i, {"i": i}), i+1)
            audit = Conditions(lib)
            answer = audit.check(self.rule, self.history, self.now)
            self.assertEqual(audit.check(self.rule, self.history, self.now), answer)
            self.assertEqual(lib.value(answer), ([1, 0], None))
            self.assertEqual(audit.stats["origins"], 1)
            self.assertEqual(audit.stats["materialized"], 5)
            (oid, key), = lib.proofs("conditional_motion")
            self.assertNotIn("accepted", json.dumps(lib.catalog.nodes[key]))
            self.assertEqual(lib.verify(), 15)
            lib.revise(self.history["d"].source, True, "source retracted")
            self.assertEqual(lib.proofs("conditional_motion"), [])
            self.assertEqual(lib.value(answer), ([1, 0], None))
            self.assertFalse(lib.usable(oid))

    def test_reset_after_terminal_number_reuse_does_not_join_episodes(self):
        with TemporaryDirectory() as tmp, Library(Path(tmp)/"data.db") as lib:
            index = ReceiptIndexer(lib, "short", {"input": "public"})
            data = dict(available_actions=[3], levels_completed=0, frame=[[[1, 0]]], state="NOT_FINISHED")
            frames = np.array(data["frame"])
            index.index("0", data, dict(boundary="reset"), None, frames, [0, -1, -1], {}, instance={})
            index.index("1", data, dict(boundary="continuous", counts=[0], net=0, held=2, restored=0),
                        frames[-1], frames, self.command, dict(writes=0), instance={}, score=dict(changed=0, hits=0))
            index.index("2", {**data, "state": "GAME_OVER"}, dict(boundary="terminal"), frames[-1], frames,
                        self.command, {}, instance={})
            index.index("2", data, dict(boundary="reset"), None, frames, [0, -1, -1], {}, instance={})
            self.assertEqual(index.history, {})
            self.assertEqual(lib.statistics()["source"], 4)
            self.assertEqual(lib.counts(index.port("final_changes")), {"unknown:not_comparable": 3, "0": 1})
            self.assertEqual(lib.counts(index.metrics["edit_coverage"]), {"unknown:nonpositive_denominator": 1})
            self.assertNotIn("exact_nonempty", index.ports)

    def test_planning_counts_and_hold_at_are_bound_before_the_real_receipt(self):
        plan = dict(path=[2, 1, 1], question=dict(supported=[]), purpose=dict(distance=3, baseline=[1, 1, 2],
                    count="2", method="inverse", without=[4, -1, -1],
                    stable=dict(role=1, site=7, at=1, remaining=2, first=1, best=1, earliest_count="1")))
        control = dict(status="offered", plan=plan, command=self.command, adopted=False, step=1,
                       purpose="probe", elapsed_ns=45)
        result = control_values(dict(adjacent_effect=dict(control=control)),
                                dict(adjacent_effect=dict(control=dict(status="unissued"))))
        self.assertEqual(result["stable_remaining"], 2)
        self.assertEqual(result["stable_count"], 1)
        self.assertEqual(result["shortest_count"], 2)
        self.assertNotIn("member_match", result)
        self.assertNotIn("target_holds", result)
