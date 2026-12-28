"""Publication proofs, frozen read-backs and counterexamples for task 38."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_health import identity
from scripts.v22_rewrite_effects import (
    Effects, Publications, _report, _requests, batch, compare_interface, read_port,
)
from tests.bench.v14_numeric_process import partition_readers


def write(root, path, data):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")))


def put(root, value, template="blobs/{}"):
    key = identity(value)
    write(root, template.format(key), value)
    return key


def install(root, packet):
    for p in packet["packets"]:
        key = put(root, p["response"])
        event = dict(p["event"], response_blob=key)
        write(root, f'events/{event["event_id"]}.json', event)
    return put(root, packet["publication"], "publication/construction-{}.json")


def case():
    samples = [dict(event=name, command={"id": 1}, previous_action=0, rows=[[i]], expected=[c],
                    interface_rows=[[i, 0, 1]]) for i, (name, c) in enumerate(zip("aabc", [2, 3, 2, 3]))]
    memberships = [1, 2, 1, 2]
    residuals = [s["expected"] for s in samples]
    graph = dict(events=[1, 2, 3, 4], classes=[5, 6], output=7, reader=8,
                 edges=[[1, 5], [2, 6], [3, 5], [4, 6], [5, 7], [6, 7], [7, 8]])
    reader = partition_readers(samples, memberships, residuals)
    return dict(rewrite=dict(version=2, graph=graph, reader=reader), memberships=memberships,
                samples=samples, residuals=residuals)


def renamed(record):
    new = deepcopy(record)
    graph = new["rewrite"]["graph"]
    swap = {5: 6, 6: 5}
    graph["classes"] = [swap.get(i, i) for i in graph["classes"]]
    graph["edges"] = sorted([[swap.get(i, i) for i in pair] for pair in graph["edges"]])
    return new


class RewriteEffects(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.public = Path(folder.name)

    def test_all_ports_of_one_source_and_only_affected_versions(self):
        data = case()
        cuts = compare_interface(**data)
        self.assertEqual(cuts, [dict(source="a", changed=[[1, 1], [2, 1]]),
                               dict(source="b", changed=[[1, 1]]), dict(source="c", changed=[[2, 1]])])
        self.assertEqual(compare_interface(**renamed(data)), cuts)
        for change in ("same_value_source", "external", "withdrawal", "member", "edge", "purpose", "type"):
            bad = deepcopy(data)
            reader = bad["rewrite"]["reader"]
            if change == "same_value_source":
                reader["rows"][0]["event"], reader["rows"][2]["event"] = "b", "a"
            elif change == "external":
                reader["rows"].pop()
            elif change == "withdrawal":
                reader["after_withdrawal"][0] = 0
            elif change == "member":
                reader["rows"][0]["member"] = 2
            elif change == "edge":
                bad["rewrite"]["graph"]["edges"].pop()
            elif change == "type":
                bad["memberships"][0] = True
            else:
                reader["control"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare_interface(**bad)
            self.assertEqual(compare_interface(**data), cuts)

    @unittest.skipUnless(os.environ.get("TDDE_PARTITION_READERS"), "requires native v18 fixture")
    def test_native_readers(self):
        data = json.loads(Path(os.environ["TDDE_PARTITION_READERS"]).read_bytes())
        self.assertEqual(compare_interface(**data), [
            dict(source="a", changed=[[1, 0]]), dict(source="b", changed=[[2, 1]]),
            dict(source="d", changed=[[2, 1]])])

    @unittest.skipUnless(os.environ.get("TDDE_REWRITE_EFFECTS"), "requires native v22 fixture")
    def test_native_replay(self):
        packet = json.loads(Path(os.environ["TDDE_REWRITE_EFFECTS"]).read_bytes())
        previous = {r["event"]["event_id"]: r["event"]["sequence"] for r in packet["packets"][:8]}
        originals = {p["event"]["event_id"]: (p["event"], p["response"]) for p in packet["packets"]}
        catalog = Publications(self.public)
        publication = install(self.public, packet)
        catalog.load(publication, previous)
        version, = catalog.active
        self.assertEqual(len(catalog.versions[version]["cuts"]), 4)
        other = deepcopy(packet)
        partition = other["publication"]["evidence"][0]["typed_evidence"]["input_partition"]
        graph = partition["rewrite"]["graph"]
        mapping = dict(zip(graph["classes"], reversed(graph["classes"]), strict=True))
        graph["classes"].reverse()
        graph["edges"] = sorted([[mapping.get(i, i) for i in edge] for edge in graph["edges"]])
        catalog.load(install(self.public, other), previous)
        self.assertEqual(list(catalog.versions), [version])
        self.assertEqual(len(catalog.releases), 2)
        for flaw in ("port", "withdrawal", "type", "swapped", "missing", "unseen"):
            changed = deepcopy(packet)
            source = changed["publication"]["evidence"][0]
            partition = source["typed_evidence"]["input_partition"]
            reader = partition["rewrite"]["reader"]
            before = previous.copy()
            if flaw == "port":
                source["ports"][1] = 2
            elif flaw == "withdrawal":
                reader["after_withdrawal"][-1] += 1
            elif flaw == "type":
                source["slot_sorts"][0] = ["SceneAfter"]
            elif flaw == "swapped":
                a, b = reader["rows"][:2]
                self.assertEqual(a["output"], b["output"])
                a["event"], b["event"] = b["event"], a["event"]
            elif flaw == "missing":
                partition["rewrite"]["graph"]["events"].pop()
            else:
                before.pop("rewrite-2")
            with self.subTest(flaw=flaw), self.assertRaisesRegex(ValueError, "38"):
                Publications(self.public).load(install(self.public, changed), before)
        # Restore from the original release after rejecting the damaged copies.
        restored = Publications(self.public)
        restored.load(publication, previous)
        replies = []

        def receipt(ref):
            return originals[ref]

        for use in packet["uses"]:
            event, after = receipt(use["event"])
            _, prior = receipt(event["before_ref"])
            claims, checks, frozen = use["claims"], use["checks"], use["frozen"]
            decision = dict(effect_declarations=claims)
            check = dict(effect_query_checks=checks)
            prediction = dict(predicted_values=frozen, query_scope=list(frozen), event_reads=list(previous))
            args = [restored, decision, check, prediction, event, prior, after, receipt, set(), previous]
            reading, = _requests(*args)
            self.assertEqual(len(reading["aliases"]), 3)
            replies.append((reading["state"], reading["member"], reading["expected"], reading["observed"]))
            reversed_rows = dict(effect_declarations=list(reversed(claims)))
            self.assertEqual(list(_requests(restored, reversed_rows, *args[2:])), [reading])
            with self.assertRaisesRegex(ValueError, "withdrawn source"):
                list(_requests(*args[:-2], {"rewrite-2"}, previous))
            with self.assertRaisesRegex(ValueError, "missing declared producer"):
                list(_requests(restored, dict(effect_declarations=[]), *args[2:]))
            for change, expected in (("consumer", "missing_reader"), ("frozen", "unissued"),
                                     ("settlement", "missing_settlement")):
                d, c, p = deepcopy((decision, check, prediction))
                if change == "consumer":
                    for q in d["effect_declarations"]:
                        q["output_reads"] = []
                elif change == "frozen":
                    p["query_scope"] = []
                else:
                    c["effect_query_checks"] = []
                result, = _requests(restored, d, c, p, *args[4:])
                self.assertEqual(result["state"], expected)
            for change in ("phase", "command", "output", "source", "typed_read", "value"):
                q, x = deepcopy((claims[0], checks[0]))
                if change == "phase":
                    q["phase"] = 0
                elif change == "command":
                    q["action"]["id"] = 2
                elif change == "output":
                    q["output_reads"][0]["scope"] = "foreign"
                elif change == "source":
                    q["reads"][0] = "foreign"
                elif change == "typed_read":
                    x["typed_observation"]["port"] += 1
                else:
                    x["raw_value"][0] += 1
                with self.subTest(change=change), self.assertRaises(ValueError):
                    read_port(restored, version, q, frozen["claim-"+q["query_ref"]], x,
                              event, prior, after, receipt)
        self.assertEqual(replies, [("supported", 2, [11, 0], [11, 0]), ("refuted", 2, [10, 0], [9, 0]),
                                   ("supported", 1, [10, 0], [10, 0])])

    def test_unobserved_session_and_reset_remain_unknown(self):
        from types import SimpleNamespace
        write(self.public, "learning/session.json", {})
        monitor = Effects(self.public, 5)
        reset = dict(event_id="e0", command_ref="c0", action=dict(id=0), response_blob="r0",
                     before_ref=None, sequence=2, completion="confirmed")
        data = dict(game_id="test")
        monitor.check(reset, None, None, None, data, None)
        dispatch = dict(decision_sha256=identity("decision"))
        event = dict(event_id="e1", command_ref="c1", action=dict(id=1), response_blob="r1",
                     before_ref="e0", sequence=3, completion="confirmed", dispatch=dispatch)
        row = dict(step=1, event="e1", command="c1", action=[1, -1, -1], before="e0", segment=1,
                   decision=dispatch["decision_sha256"], boundary="continuous")
        monitor.check(event, {}, dict(event_ref="e1"), data, data, SimpleNamespace(rows=[row]))
        summary = dict(game="test", actions=1, resets=1, last_prefix="last",
                       commitments=sha256(bytes.fromhex(row["decision"])).hexdigest())
        output = monitor.finish(summary)
        self.assertEqual(output["tasks"]["38"]["pending"], {"unobserved": 1})
        self.assertTrue(all(r["rate"] is None for r in output["tasks"]["38"]["rates"].values()))
        self.assertEqual(batch([dict(game="test", receipts=summary, health=dict(rewrite_effects=output))])
                         ["tasks"]["38"]["counts"]["actions"], 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            monitor.check(event, {}, {}, data, data, None)

    def scenario(self, actions=9):
        """Protocol counterexample. Its fake ledger never enters the native or public populations."""
        events = []
        for i in range(actions+1):
            row = dict(event=f"e{i}", command=f"c{i}", sequence=i+1, step=i, segment=1,
                       action=[int(i > 0), -1, -1], response=f"r{i}", observed=True,
                       before=f"e{i-1}" if i else None, boundary="continuous" if i else "reset",
                       readers=[], checkpoint=f"checkpoint{i}")
            if i:
                row.update(group=row["event"], decision=identity(i), dispatch=f"dispatch{i}", session=1 + (i > 6),
                           publication=("B" if i > 5 else "A" if i > 4 else None),
                           settled_publication=("B" if i >= 5 else "A" if i >= 4 else None))
            events.append(row)
        versions = {}
        keys = []
        for i, definition in enumerate(("parent", "child")):
            key = identity([definition, "question", "p"+str(i)])
            keys.append(key)
            names = ["e1", "e2", "e3", "e5" if i else "e4"]
            sources = [dict(event=n, before=events[int(n[1:])]["before"], binding="operand", expected=[9, 0],
                            previous={"parent": [10, 0]} if n == "e5" else None) for n in names]
            versions[key] = dict(definition=definition, proof="p"+str(i), question="question",
                                 state="preserved", parents=["parent"] if i else [], sources=sources,
                                 cuts=[dict(source=n, changed=[[1+j%2, 1]]) for j, n in enumerate(names)])
        releases = dict(A=keys[:1], B=sorted(keys))
        for i in range(5, actions+1):
            v = keys[int(i != 5)]
            hit = i not in (5, 9)
            reader = dict(version=v, slot=1, issuer="version", binding="operand", member=1 if i==5 else 2, query=f"query{i}",
                          state="supported" if hit else "refuted", reader=f"reader{i}", aliases=[],
                          admission="e6" if i >= 7 else None, scope=f"scope{i}",
                          training=[s["event"] for s in versions[v]["sources"]],
                          expected=[10, 0], observed=[10, 0] if hit else [9, 0])
            events[i]["readers"].append(reader)
        summary = dict(game="trial", actions=actions, resets=1, last_prefix="prefix",
                       commitments=sha256(b"".join(bytes.fromhex(row["decision"]) for row in events[1:])).hexdigest())
        return events, versions, releases, 5, summary

    def test_admission_reuse_restart_reopening_and_unknowns(self):
        events, versions, releases, width, summary = self.scenario()
        info = _report(events, versions, releases, width, summary)
        ledger = info["tasks"]["38"]
        self.assertEqual(ledger["first_error"]["event"], "e5")
        self.assertEqual(ledger["counts"]["requests"], 5)
        self.assertEqual(ledger["counts"]["restart_reads"], 1)
        self.assertEqual([p["event"] for p in ledger["unresolved"]], ["e5", "e9"])
        revision, = ledger["revisions"]
        self.assertEqual(revision["state"], "reopened")
        self.assertEqual([r["event"] for r in revision["reuses"]], ["e7", "e8", "e9"])
        approved = _report(*self.scenario(6))["tasks"]["38"]
        self.assertEqual(approved["counts"]["revision_reuses"], 0)
        self.assertEqual(approved["revisions"][0]["state"], "awaiting_admission")
        repaired = _report(*self.scenario(7))["tasks"]["38"]
        self.assertEqual(repaired["counts"]["repaired"], 1)
        self.assertEqual(repaired["unresolved"], [])
        events[7]["group"] = "e6"
        events[8]["readers"] = []
        events[9]["readers"][0].update(state="missing_settlement")
        masked = _report(events, versions, releases, width, summary)["tasks"]["38"]
        self.assertEqual(masked["counts"]["repeated_group"], 1)
        self.assertEqual(masked["counts"]["available_without_request"], 1)
        self.assertEqual(masked["pending"], {"missing_settlement": 1})
        self.assertEqual(masked["counts"]["revision_reuses"], 0)
        self.assertEqual(masked["first_error"]["event"], "e5")

    def test_boundary_and_an_unrelated_success_cannot_close_the_failure(self):
        args = self.scenario(7)
        events = args[0]
        events[7]["readers"][0]["member"] = 1
        task = _report(*args)["tasks"]["38"]
        self.assertEqual(task["counts"]["repaired"], 0)
        self.assertEqual(task["unresolved"][0]["event"], "e5")
        events[6]["boundary"] = "level_boundary"
        events[7]["segment"] = 2
        task = _report(*args)["tasks"]["38"]
        self.assertEqual(task["pending"], {"truncated_boundary": 1, "different_segment": 1})
        self.assertEqual(task["counts"]["requests"], 1)
        self.assertEqual(task["counts"]["repaired"], 0)
        self.assertEqual(task["unresolved"][0]["event"], "e5")

    def test_comparable_windows_and_unknown_censoring(self):
        args = self.scenario(20)
        events = args[0]
        for i, row in enumerate(events[6:], 1):
            failed = i in (5, 9, 10, 13, 14, 15)
            row["readers"][0].update(state="refuted" if failed else "supported", admission=None,
                                     observed=[9 if failed else 10, 0])
        task = _report(*args)["tasks"]["38"]
        recent = next(w for w in task["windows"].values() if w["last"] == 20)
        self.assertEqual(recent["trend"], "worsening_twice")
        self.assertEqual(recent["failures_latest_first"], [3, 2, 1])
        self.assertEqual(task["counts"]["revision_reuses"], 0)
        events[-1]["group"] = None
        events[-2]["group"] = "e2"
        result = _report(*args)["tasks"]["38"]
        self.assertEqual(result["pending"]["unknown_group"], 1)
        self.assertEqual(result["counts"]["training_group"], 1)
        self.assertEqual(result["counts"]["settled"], 14)

    def test_batch_rebuilds_counts_lineage_and_first_error(self):
        args = self.scenario()
        output = json.loads(json.dumps(_report(*args)))
        original = dict(game="trial", receipts=args[-1], health=dict(rewrite_effects=output,
                        evidence=dict(width=5, events=deepcopy(args[0]))))
        aggregate = batch([original])
        self.assertEqual(aggregate["tasks"]["38"]["counts"], output["tasks"]["38"]["counts"])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            batch([original, original])
        for edit in ("step", "root", "denominator", "credit", "first", "revision", "withdrawn", "admission",
                     "duplicate", "foreign", "cuts", "verdict", "missing", "prefix", "commitments"):
            row = deepcopy(original)
            report = row["health"]["rewrite_effects"]
            item = report["tasks"]["38"]
            events = item["events"]
            if edit == "step":
                events[5]["step"] += 1
            elif edit == "root":
                events[5]["response"] = "elsewhere"
            elif edit == "denominator":
                item["counts"]["requests"] += 1
            elif edit == "credit":
                report["control_gain"] = 1
            elif edit == "first":
                item["first_error"]["event"] = "e9"
            elif edit == "revision":
                item["revisions"][0]["state"] = "reused"
            elif edit == "withdrawn":
                events[7]["withdrawn"] = {events[7]["readers"][0]["version"]: ["e5"]}
            elif edit == "admission":
                events[7]["readers"][0]["admission"] = "e4"
            elif edit == "duplicate":
                events[7]["readers"] *= 2
            elif edit == "foreign":
                events[7]["readers"][0]["version"] = "other"
            elif edit == "cuts":
                next(iter(report["versions"].values()))["cuts"][0]["changed"][0][1] += 1
            elif edit == "verdict":
                events[5]["readers"][0]["state"] = "supported"
            elif edit == "missing":
                events.pop()
            elif edit == "prefix":
                report["last_prefix"] = "other"
            else:
                row["receipts"]["commitments"] = "other"
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                batch([row])
