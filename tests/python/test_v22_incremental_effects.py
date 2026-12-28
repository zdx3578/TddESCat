"""Input, producer, consumption, continuation and counterexample checks for task 58."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v22_health import identity
from scripts.v22_incremental_counts import Counts, lineage, source_map, verify_fixture
from scripts.v22_incremental_effects import Effects, _task, batch
from scripts.v22_incremental_tickets import first_difference
from tests.bench.test_v1710_count_support import count_record, whole_count_record
from tests.bench.v14_program_process import checked_count_snapshot, count_necessity, derived_count_keys


def raw(record):
    return json.dumps(record, separators=(",", ":")).encode()


def address(record):
    return sha256(raw(record)).hexdigest()


def record(replace=False, prior=None):
    """Two distinct source rows for one projected value. Replace exactly one proof."""
    rows = [([30,1,1], "alternate" if replace else "first"), ([30,1,2], "first")]
    packet = whole_count_record(count_record("frame", rows, [30]))
    body = packet["body"]
    u = body["count_update"]
    ref = body["count_query"]["ref"]
    u["certificate"]["necessity"] = count_necessity(3)
    u.update(instance=ref, count_dependency_version=2, count_synthesis_version=2, before_operation=None,
             predecessor_program=None, derivation=derived_count_keys([x for x,_ in rows], 3, [0], [1],
                                                                     search_decoders=True),
             snapshot=semantic_digest(["count-distinct-input-v2", ref,body["scope"],3,"observation",
                                        body["layout"],body["inputs"]]),
             delivery=dict(domain_inserted=1,domain_removed=0,domain_replaced=0,input_completion_changed=False,
                           domain_completion_changed=False, rebuilt=1,carried=0,available=True))
    if prior:
        old = prior["body"]["count_update"]
        u.update(before_operation=address(prior), before_snapshot=old["snapshot"], before_completion=old["completion"],
                 predecessor_program=body["count_method"]["program"]["ref"],
                 change=dict(inserted=0, removed=0, replacements=int(replace), inspected=4, appeared=0, disappeared=0))
        u["delivery"].update(domain_inserted=0,rebuilt=int(replace),carried=int(not replace))
        body["count_method"]["executed"] = "step"
        body["backend"] = "grouped_row_support"
        if replace:
            old_row = prior["body"]["output"]["rows"][0]
            new_row = body["output"]["rows"][0]
            complete = body["output"]["completion_ref"]
            u["output_transition"] = dict(operation=address(prior),before=old["output_snapshot"],
                edits=dict(inserted=[],removed=[],replaced=[[old_row["values"],old_row["witness"],new_row["witness"]]],
                           completion=dict(before=complete, after=complete)))
    return packet


def steps():
    return [dict(event=ref, step=i, before=before, segment=1, action=[1,-1,-1], ticket=dict(status="unobserved"))
            for i, (before,ref) in enumerate(zip(["reset","first","alternate","frame"],
                                                  ["first","alternate","frame","paid"], strict=True), 1)]


def ticket(ok=True):
    proof = identity(["first","second"])
    return dict(status="incremental", expected=proof, prior=proof, current=proof,
                reader=proof if ok else identity(["first","foreign"]), dispatch=identity("dispatch"),
                source=identity("source"), rows=2, unique=2, changed_pages=2, changed_descriptors=1,
                reused_pages=2, modified=1, added=0, examined=4, elapsed_ns=12,
                first_difference=None if ok else dict(stage="settlement",index=1,expected="second",actual="foreign"))


class IncrementalCounts(unittest.TestCase):
    def audit(self, records, *, shared=False):
        with TemporaryDirectory() as root:
            public = Path(root)
            ops = public/"learning/operations"
            ops.mkdir(parents=True)
            views = Counts(public, 2)
            for item in records:
                ref = address(item)
                (ops / (ref+".json")).write_bytes(raw(item))
                if shared:
                    views.on_count(ref, item, checked_count_snapshot(item["body"], required_version=2))
            return views.collect({s["event"]:s["step"] for s in steps()}, {})[0]

    def test_multiple_supports_equal_value_replacement_and_real_reader(self):
        a = record()
        b = record(True, a)
        result = self.audit([b, a])
        self.assertEqual(result, self.audit([a, b], shared=True))
        old, new = result
        self.assertEqual(old["value"], new["value"])
        self.assertNotEqual(old["support"], new["support"])
        self.assertEqual(new["delta"]["replacements"], 1)
        events = steps()
        events[2]["counts"] = result
        task = _task(events, 5, [])
        self.assertEqual(task["counts"]["exact"], 1)
        self.assertEqual(task["counts"]["used"], 0)
        self.assertEqual(task["pending"]["missing_delta_price"], 1)
        reader = dict(reader="guard", port=["query","definition"], event="paid", cutoff="frame", adopted=False)
        new["readers"].append(reader)
        task = _task(events, 5, [])
        self.assertEqual((task["counts"]["used"], task["counts"]["adopted"]), (1,0))
        self.assertTrue(task["revisions"][0]["consumed"])
        self.assertFalse(task["revisions"][0]["independent"])
        events[3]["segment"] += 1
        with self.assertRaisesRegex(ValueError, "stale"):
            _task(events, 5, [])
        events[3]["segment"] -= 1
        new["readers"].append(reader)
        with self.assertRaisesRegex(ValueError, "repeated"):
            _task(events, 5, [])

    def test_same_snapshot_replay_only_scans(self):
        a = record()
        result = self.audit([a, record(False,a)])
        e = steps()
        e[2]["counts"] = result
        c = _task(e, 5, [])["counts"]
        self.assertEqual((c["verified_unchanged"], c["scanned_rows"], c["rebuilt"], c["proof_revisions"]), (1,4,0,0))

    def test_missing_or_foreign_predecessor_and_duplicate_delivery(self):
        a = record()
        b = record(True, a)
        with self.assertRaisesRegex(ValueError, "missing exact prior"):
            self.audit([b])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.audit([a,a], shared=True)
        b["body"]["count_update"]["before_snapshot"] = "0"*64
        with self.assertRaisesRegex(ValueError, "foreign predecessor"):
            self.audit([a,b])

    def test_unreported_replacement_and_wrong_output_proof(self):
        a = record()
        b = record(True,a)
        b["body"]["count_update"]["change"]["replacements"] = 0
        with self.assertRaisesRegex(ValueError, "replacements.*30, 1, 1"):
            self.audit([a,b])
        b = record(True,a)
        b["body"]["count_update"]["output_transition"]["edits"]["replaced"].clear()
        with self.assertRaisesRegex(ValueError, "proof replacement"):
            self.audit([a,b])

    def test_source_and_bucket_mutations(self):
        a = record()
        b = record(True,a)
        b["body"]["output"]["rows"][0]["sources"] = ["first"]
        with self.assertRaisesRegex(ValueError, "proof alternative"):
            self.audit([a,b])
        b = record(True,a)
        b["body"]["count_update"]["delivery"].update(rebuilt=0, carried=1)
        with self.assertRaisesRegex(ValueError, "reusable group"):
            self.audit([a,b])
        a["body"]["inputs"][0]["rows"][0]["sources"] *= 2
        with self.assertRaisesRegex(ValueError, "witness source"):
            source_map(a["body"])

    def test_cyclic_and_unrooted_updates_are_rejected(self):
        for rows in ([dict(operation="a",parent="a")],
                     [dict(operation="a",parent="b"),dict(operation="b",parent="a")],
                     [dict(operation="a",parent="absent")]):
            with self.assertRaisesRegex(ValueError, "cyclic"):
                lineage(rows)

    def test_legacy_omitted_does_not_acquire_credit(self):
        a = count_record("frame", [([30,1,1],"first")], [30])
        a = whole_count_record(a)
        with TemporaryDirectory() as temp:
            public = Path(temp)
            root = public/"learning/operations"
            root.mkdir(parents=True)
            (root/(address(a)+".json")).write_bytes(raw(a))
            marker = dict(operation="CountDistinct",family="relations",cutoff="frame",status="sample_limit")
            (root/"test-sampled.json").write_bytes(raw(marker))
            records, markers, _ = Counts(public, 0).collect({"first":1,"frame":2}, {})
            events = steps()
            events[2].update(counts=records, omissions=markers)
            result = _task(events, 5, [])
            self.assertIsNone(result["rates"]["incremental_count_exact"]["rate"])
            self.assertEqual(result["pending"]["sample_limit"],1)
            self.assertEqual(result["pending"]["missing_delivery"],1)

    def test_old_consumer_cannot_settle_a_new_or_withdrawn_proof(self):
        first = record()
        second = record(False, first)
        tables = self.audit([first, second, record(True, second)])
        e = steps()
        e[2]["counts"] = tables
        reader = dict(reader="guard", port=["query","definition"], event="paid", cutoff="frame", adopted=True)
        tables[1]["readers"].append(reader)
        t = _task(e,5,[])
        self.assertEqual(t["counts"]["used"], 0)
        self.assertEqual(t["pending"]["superseded_reader"], 1)
        replacement = tables[2]["witness"]["replacements"]
        self.assertEqual(replacement["before_sources"], ["first"])
        self.assertEqual(replacement["after_sources"], ["alternate"])
        tables[2]["status"] = "withdrawn_output"
        tables[2]["delivery"]["available"] = False
        tables[2]["readers"].append(reader)
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            _task(e,5,[])

    def test_physical_charges_do_not_verify_a_reader(self):
        a = record()
        tables = self.audit([a, record(True,a)])
        cost = dict(ref=identity("charge"), generation="worker", ordinal=1, wall_ns=10, acquire_delta_ns=2,
                    reference_ns=2,isolation_ns=1,search=None)
        shared = [dict(generation="worker",calls=1,root=identity("root"),publication_ns=1)]
        e = steps()
        e[2]["counts"] = tables
        tables[1]["cost"] = [cost]
        counts = _task(e,5,shared)["counts"]
        self.assertEqual((counts["used"],counts["maintenance_ns"],counts["acquire_delta_ns"]),(0,7,2))
        tables[1]["cost"].append(cost)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            _task(e,5,shared)

    def test_rebound_requires_current_sources_and_separate_paid_consumer(self):
        first, = self.audit([record()])
        late = dict(first, operation=identity("late"), cutoff="frame", sources=["frame"])
        first.update(cutoff="first", sources=["first"])
        e = steps()
        e[0]["counts"], e[2]["counts"] = [first], [late]
        shared = [dict(generation="worker", calls=2, root=identity("root"), publication_ns=1)]
        search = dict(previous=first["operation"], status="reused", rebind=dict(status="rebound"))
        late["cost"] = [dict(ref=identity("charge"), generation="worker", ordinal=2, wall_ns=4, search=search)]
        self.assertEqual(_task(e,5,shared)["counts"]["rebound_reads"], 0)
        late["readers"] = [dict(reader="guard",port=["q","d"],event="paid",cutoff="frame",adopted=False)]
        self.assertEqual(_task(e,5,shared)["counts"]["rebound_reads"], 1)
        e[0]["segment"] = 0
        self.assertEqual(_task(e,5,shared)["counts"]["rebound"], 0)
        late["sources"] = ["first"]
        with self.assertRaisesRegex(ValueError,"borrowed"):
            _task(e,5,shared)


class ContinuationTests(unittest.TestCase):
    def test_first_difference_includes_reordered_duplicate_or_missing_source(self):
        self.assertEqual(first_difference(["a","b"], ["a","a"]), dict(index=1,expected="b",actual="a"))
        self.assertEqual(first_difference(["a","b"], ["a"]), dict(index=1,expected="b",actual=None))
        self.assertIsNone(first_difference(["b","a"],["b","a"]))

    def test_missing_reader_is_a_coverage_gap_and_reset_separates_history(self):
        e = steps()
        e[0]["ticket"] = dict(ticket(), reader=None)
        e[2]["ticket"] = ticket(False)
        e[3].update(segment=2, ticket=ticket())
        result = _task(e, 5, [])
        self.assertEqual(result["first_error"]["step"],3)
        self.assertEqual(result["rates"]["incremental_ticket_coverage"]["trials"],3)
        self.assertEqual(result["rates"]["incremental_ticket_exact"]["trials"],2)
        self.assertEqual(len(result["histories"]), 2)
        self.assertEqual(result["unresolved"][0]["age"],1)

    def test_three_windows_preserve_first_failure(self):
        rows = [dict(step=i,event=str(i),action=[3,-1,-1],segment=1,ticket=ticket(i not in (2,6,8,11,13,14)))
                for i in range(1,16)]
        task = _task(rows, 5, [])
        self.assertEqual(task["first_error"]["step"],2)
        self.assertEqual(next(iter(task["histories"].values()))["trend"], "worsening_twice")

    def test_batch_rejects_modified_denominator_first_error_and_foreign_stream(self):
        events = steps()
        events[0]["ticket"] = ticket()
        summary = dict(game="fixture",actions=4,resets=1,last_prefix=identity("prefix"))
        result = dict(summary, version=1, width=5, tasks={"58":_task(events,5,[])}, control_gain=None,
                      net_savings_ns=None)
        result["seal"] = identity(result)
        row = dict(game="fixture",receipts=summary,health=dict(incremental_effects=result))
        self.assertEqual(batch([row])["tasks"]["58"]["counts"]["ticket_checked"],1)
        bad = deepcopy(row)
        bad["health"]["construct_effects"] = {"tasks":{"44":{"physical":{"omissions":{"CountDistinct_sample_limit":1}}}}}
        with self.assertRaisesRegex(ValueError, "capture marker"):
            batch([bad])
        with self.assertRaisesRegex(ValueError,"mixed game"):
            batch([row,row])
        for name, value in (("counts",{}),("rates",{}),("first_error",dict(step=2))):
            bad = deepcopy(row)
            r = bad["health"]["incremental_effects"]
            r["tasks"]["58"][name] = value
            del r["seal"]
            r["seal"] = identity(r)
            with self.assertRaisesRegex(ValueError,"altered"):
                batch([bad])
        with self.assertRaisesRegex(ValueError,"mixed game"):
            batch([dict(row,game="foreign")])

    def test_reset_is_not_a_count_opportunity(self):
        with TemporaryDirectory() as temp:
            public = Path(temp)
            (public/"learning").mkdir()
            (public/"learning/session.json").write_text("{}")
            audit = Effects(public,5)
            e = dict(event_id="reset", before_ref=None, action=dict(id=0), completion="confirmed",
                     response_blob="blob", sequence=2)
            reply = dict(game_id="fixture", state="NOT_FINISHED",levels_completed=0,win_levels=1,
                         full_reset=True,available_actions=[1],frame=[[[1]]],action_input=dict(id=0,data={}))
            audit.check(e,None,None,None,reply,SimpleNamespace(rows=[]))
            summary = dict(game="fixture",actions=0,resets=1,last_prefix=audit.prefix)
            report = audit.finish(summary)
            self.assertEqual(audit.finish(summary), report)
            self.assertFalse(report["tasks"]["58"]["events"])
            self.assertTrue(all(v["rate"] is None for v in report["tasks"]["58"]["rates"].values()))
            with self.assertRaisesRegex(ValueError,"detached"):
                audit.check(e,None,None,None,reply,None)

    @unittest.skipUnless(os.environ.get("V22_INCREMENTAL_FIXTURE"), "requires an independently generated Julia fixture")
    def test_sealed_julia_stage_order_and_corruption(self):
        path = Path(os.environ["V22_INCREMENTAL_FIXTURE"])
        actual = verify_fixture(path)
        self.assertEqual(actual["counts"], dict(initialized=2,recomputed=3,verified_unchanged=1))
        self.assertEqual([actual["measured"][key] for key in ("exact","rebuildable","scanned_rows","rebuilt","carried")],
                         [4,4,22,5,3])
        fixture = json.loads(path.read_bytes())
        with TemporaryDirectory() as temp:
            altered = Path(temp)/"altered.json"
            for fault, message in (("cycle","rootless"),("stage","replaced fixture"),("source","digest|foreign")):
                bad = deepcopy(fixture)
                if fault == "cycle":
                    bad["proof"]["recovered"].remove("left")
                elif fault == "stage":
                    bad["calls"][2]["output"] = bad["calls"][1]["output"]
                else:
                    bad["records"]["operations/"+bad["calls"][1]["operation"]+".json"] += " "
                altered.write_bytes(raw(bad))
                with self.assertRaisesRegex(ValueError,message):
                    verify_fixture(altered)
