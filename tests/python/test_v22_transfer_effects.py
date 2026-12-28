"""Negative controls for cross-game permissions, common prefixes and attribution."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v22_transfer_effects import (
    CatalogRoles, batch, bind, canonical, check_chain, classify_removal, contract, expand, identity,
    paired_cut, paired_event, report, role_row, sealed_roles, summarize, transfer_batch, verify_transfer,
)
from tests.bench.v22_transfer_audit import Evidence
from tests.python.test_v22_transfer_runtime import frame, prefix, query


def step(i, *, cmd=4):
    return dict(step=i, event=f"e{i}", group=f"e{i}", segment=1, prefix=f"p{i}", decision=f"d{i}",
                before=f"e{i-1}", command=f"c{i}", action=[cmd, -1, -1], valid=True)


def reading(i, a, b, *, used=True):
    row = step(i)
    truth = {(0, 1, 0, 1)}
    def source(name, hit):
        return dict(event=name+str(i), decision=name, prefix=row["prefix"], predicted=list(truth) if hit else [],
                    valid=True, correct=list(truth) if hit else [], changed=1)
    result = paired_event(row, source("cold", a), source("sealed", b), truth, used, [], {})
    result["without_prior"] = result["predictions"]["cold"]["forecast"] if used else None
    return result


def sample_file(folder, name, value):
    raw = json.dumps(value).encode()
    p = folder/name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    return sha256(raw).hexdigest()


def fixture():
    return json.loads((ROOT/"tests/fixtures/v22_transfer.json").read_bytes())


def paired_fixture(root, game, *, additive=False):
    """The native fixture supplies the movement. The small receipt envelope is synthetic."""
    f = fixture()
    cold = dict(f["packet"], arm="cold", sources=[], table=[])
    checksums = {a: sample_file(root/"sources", game+"-"+a+".json", p)
                 for a, p in (("sealed", f["packet"]), ("cold", cold))}
    sample_file(root/"sources", "seal.json", dict(packets={game: checksums}))
    audits = {}
    for arm in ("cold", "sealed"):
        public = root/arm/"captures"/game/game/"public"
        sample_file(root/arm/"checks"/game, "target.json", dict(game=game, arm=arm,
                    original=dict(selected="initial"), receipts=dict(actions=2)))
        sample_file(public, "learning/session.json", dict(frozen=False, transport_library=dict(
            version=2, target=f["packet"]["target"], arm=arm, library=checksums[arm])))
        rows, previous, current = [], None, identity([game])
        for i, name in enumerate("abc"):
            event = name if arm == "sealed" else "cold-"+name
            cmd = (4 if i else 0, -1, -1)
            visible = ["NOT_FINISHED", 0, 1, False, [1, 2, 3, 4], [frame(4+i).tolist()]]
            data = dict(zip(("state", "levels_completed", "win_levels", "full_reset", "available_actions", "frame"),
                            visible), game_id=game, guid=arm)
            blob = sha256(json.dumps(data).encode()).hexdigest()
            sample_file(public, "blobs/"+blob, data)
            marker = dict(step=i, event=event, command=cmd, prefix=current, valid=bool(i), groups=[],
                          after=identity([current, cmd, visible]))
            decision = dict(command_id="c"+str(i), before_ref=previous, action=dict(id=cmd[0]))
            check = {}
            if i == 2:
                ticket = decision["adjacent_effect"] = deepcopy(f["test"])
                proof = ticket["transport"]
                proof.update(library=checksums[arm], arm=arm, before=previous)
                if arm == "cold":
                    proof.update(items=[], extra=[], probe=None, prior=identity([]))
                    ticket["forecast"]["edits"] = []
                else:
                    if additive:
                        proof.update(extra=proof["items"][0]["changes"], prior=identity([]))
                    marker.update(groups=[dict(slot=1, providers=["game"], group_hit=True)],
                                  counts=dict(trials=1, game_queries=1, game_used=1), reasons=["bound"])
                    check = dict(adjacent_effect=dict(transport=dict(status="settled", program=proof["program"],
                        hits=len(proof["extra"]), added=len(proof["extra"]), confirmed=[True])))
                writes = [e[1:] for e in ticket["forecast"]["edits"]]
                marker.update(predicted=writes, correct=writes, changed=4)
            code = sample_file(public, "decisions/c"+str(i)+".json", decision)
            sample_file(public, "checks/c"+str(i)+".json", check)
            sample_file(public, "events/"+event+".json", dict(event_id=event, command_ref=decision["command_id"],
                response_blob=blob, action=decision["action"], completion="confirmed", before_ref=previous,
                dispatch=dict(decision_sha256=code)))
            if i:
                marker.update(response=blob, predecessor=previous, decision=code)
            rows.append(marker)
            previous, current = event, marker["after"]
        audits[arm] = rows
    return audits


class TransferEffects(unittest.TestCase):
    def test_catalog_moved_and_recoloured_requires_a_local_witness(self):
        menu = (1, 2, 3, 4)
        for x, value in ((3, 8), (7, 6)):
            with self.subTest(origin=x):
                state = CatalogRoles("cn04-new", contract())
                a = np.full((12, 12), 2, np.uint8)
                b = a.copy()
                a[4, x] = b[4, x+1] = value
                state.observe(step(1, cmd=1), a, b)
                op = state.table[0, 1]
                local, = state.previous[1]
                member = bind(local, menu, (2, -1, -1), b.tobytes(), 12, op["power"])
                item = expand(member, 12, b.tobytes())
                proof = dict(version=1, library=state.library, policy=state.policy["digest"],
                    guard=state.policy["guard"]["proof"], source="e1", start="e0", previous=[1, -1, -1],
                    program=op["proof"], ports=[0, 1], power=op["power"], items=[item], extra=item["changes"])
                ticket = dict(transport=proof, category=None, reads=["e0", "e1"],
                    forecast=dict(expects_empty=False, edits=[[0]+v for v in item["changes"]]),
                    generation=dict(programs=dict(bindings=[])))
                s = step(2, cmd=2)
                row, = state.review(s, ticket, b, menu, a)
                self.assertTrue(row["hit"])
                self.assertEqual(row["origin"], [x+1, 4])
                skipped = dict(ticket, transport=None, forecast=dict(ticket["forecast"], edits=[]))
                with self.assertRaisesRegex(ValueError, "omitted"):
                    state.review(s, skipped, b, menu, a)
                for change in (dict(source="e7"), dict(library="stale"), dict(power=3), dict(items=[])):
                    with self.assertRaises(ValueError):
                        state.review(s, dict(ticket, transport=dict(proof, **change)), b, menu, a)
                state.observe(s, b, None)
                with self.assertRaisesRegex(ValueError, "eligible"):
                    state.review(s, ticket, b, menu, a)

    def test_sealed_obligations_and_controls(self):
        f, h = fixture(), prefix().history
        actual = dict(step(2), before="b")
        audit = dict(counts=dict(trials=1, game_queries=1, game_used=1), reasons=["bound"],
                     groups=[dict(slot=1, providers=["game"], group_hit=True)])
        ticket = f["test"]
        ticket["forecast"]["quotient"]["held"] = [[0, 0]]
        after = frame(6)
        after[0, 0] = 0
        row, = sealed_roles(h, f["packet"], actual, ticket, audit, frame(5), after)
        self.assertFalse(row["hit"])
        self.assertEqual(row["error"], dict(kind="hold", site=[0, 0], expected=2, actual=0))
        for wrong in (dict(audit, groups=[]), dict(audit, groups=audit["groups"]*2), dict(audit, reasons=[])):
            with self.assertRaises(ValueError):
                sealed_roles(h, f["packet"], actual, ticket, wrong, frame(5), after)
        with self.assertRaises(ValueError):
            sealed_roles(Evidence(), f["packet"], actual, ticket, audit, frame(5), after)
        with self.assertRaises(ValueError):
            sealed_roles(h, dict(f["packet"], table=[]), actual, ticket, audit, frame(5), after)

    def test_local_veto_never_erases_a_failure(self):
        f, t = fixture(), prefix()
        first = dict(step(1), before="b", event="c")
        later = dict(step(2), before="d", event="e")
        audit = dict(counts=dict(trials=1, game_queries=1, game_used=1), reasons=["bound"],
                     groups=[dict(slot=1, providers=["game"], group_hit=False)])
        failed, = sealed_roles(t.history, f["packet"], first, f["test"], audit, frame(5), frame(4))
        t.observe(frame(5), frame(4), "b", "c", (4, -1, -1), 1)
        t.observe(frame(4), frame(5), "c", "d", (4, -1, -1), 1)
        trials = query(t)
        proof = dict(f["test"]["transport"], before="d", items=[], reasons=["unbound"], trials=trials)
        blocked = dict(counts=dict(trials=1, game_queries=1, game_used=0), reasons=["unbound"], groups=[])
        veto, = sealed_roles(t.history, f["packet"], later, dict(f["test"], transport=proof),
                             blocked, frame(5), frame(6))
        result = summarize("34", [failed, veto], [first, later], 5, "sealed_pair")
        self.assertEqual(result["first_error"]["event"], "c")
        self.assertEqual(result["revisions"][0]["state"], "local_veto")
        self.assertEqual(result["counts"]["failed"], 1)
        self.assertFalse(result["independent_reuses"])

    def test_cut_at_six_cannot_rejoin(self):
        a = [dict(command=(4, -1, -1), prefix=i, after=i+1, step=i+1, valid=True) for i in range(8)]
        for field, value, kind in (("command", (2, -1, -1), "command"), ("after", "new", "response")):
            b = deepcopy(a)
            b[5][field] = value
            cut, reason = paired_cut(a, b)
            self.assertEqual((cut, reason["step"], reason["kind"]), (5, 6, kind))
        self.assertEqual(paired_cut(a, a[:5]), (5, dict(index=5, kind="end")))
        with self.assertRaises(ValueError):
            paired_cut(a, [dict(a[0], prefix="foreign")])
        with self.assertRaises(ValueError):
            check_chain("game", a)

    def test_four_endpoint_classes_and_unconsumed_difference(self):
        values = [(True, False), (False, True), (False, False), (True, True), (False, True)]
        steps = [step(i) for i in range(1, 6)]
        events = [reading(i, a, b, used=i != 5) for i, (a, b) in enumerate(values, 1)]
        table = summarize("62", events, steps, 5, "sealed_pair")
        self.assertEqual((table["net"], table["used_net"]), (0.2, 0.0))
        self.assertEqual((table["counts"]["beneficial"], table["counts"]["unconsumed_difference"]), (1, 1))
        self.assertEqual(table["first_error"]["step"], 1)
        with self.assertRaises(ValueError):
            summarize("62", [*events[:2], *events[3:]], steps, 5, "sealed_pair")

    def test_zero_denominator_and_duplicate_receipts(self):
        value = report("g", "ordinary", 5, [step(1)], {"34": [], "62": [], "63": []}, "p", library=None)
        r = dict(game="g", health=dict(transfer_effects=value), receipts=dict(game="g", actions=1, last_prefix="p"))
        result = batch([r])
        self.assertIsNone(result["tasks"]["62"]["net"])
        self.assertIsNone(result["tasks"]["34"]["rates"]["transfer_rebinding"]["rate"])
        with self.assertRaises(ValueError):
            batch([r, r])
        for field, value in (("first_error", "invented"), ("counts", {"used": 1}), ("rates", {})):
            changed = deepcopy(r)
            changed["health"]["transfer_effects"]["tasks"]["34"][field] = value
            with self.assertRaises(ValueError):
                batch([changed])

    def test_duplicate_labels_and_deletion_lattice(self):
        p = dict(pattern=[[0, 0, 4]], axes=["radius"], alternatives=[["radius"], ["x"]], axis_agreement=1)
        self.assertEqual(canonical(p), canonical(dict(p, name="renamed", axes=["x"], alternatives=p["alternatives"][::-1])))
        for outputs, result in (("aaaa", "unchanged"), ("aaab", "redundant"), ("abbb", "joint"),
                                ("abab", "knowledge_unique"), ("aabb", "method_unique"), ("abba", "unresolved")):
            self.assertEqual(classify_removal(*outputs), result)

    def test_same_method_needs_a_fresh_question_and_group(self):
        steps = [step(i) for i in range(1, 7)]
        steps[4]["group"] = "e2"
        def issue(i, q):
            m = dict(definition="method", version="v", generated=2, available=1, supplier="slot",
                     question=q, sources="trace")
            return dict(step=i, event="e"+str(i), prior=None, providers=[], methods=[m], reference=True,
                        outputs=list("aabb"), matches=[True, True, False, False], error=None)
        events = [issue(2, "q"), issue(3, "r"), issue(4, "q"), issue(5, "s"), issue(6, "t")]
        result = summarize("63", events, steps, 5, "ordinary")
        self.assertEqual(result["counts"]["reuses"], 1)
        self.assertEqual(result["chronology"]["method"]["independent_reuse"], 6)
        self.assertEqual(result["counts"]["reuse_gain"], 1)
        self.assertEqual(result["chronology"]["method"]["first_unique"], 2)

    def test_same_paid_group_from_native_ticket(self):
        game = "target-v1"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audits = paired_fixture(root, game, additive=True)
            result = verify_transfer(root, game, audits)
            self.assertEqual(result, json.loads(json.dumps(result)))
            tasks = transfer_batch([result])["tasks"]
            self.assertEqual(tasks["34"]["counts"]["exact"], 1)
            self.assertEqual(tasks["62"]["net"], 1.0)
            self.assertEqual(tasks["63"]["counts"]["knowledge_unique_gain"], 1)
            self.assertEqual(tasks["62"]["counts"]["missing_prediction"], 1)
            for edit in (dict(groups=[]), dict(decision="foreign"), dict(predicted=[]), dict(after="changed")):
                altered = deepcopy(audits)
                altered["sealed"][-1].update(edit)
                with self.assertRaises(ValueError):
                    verify_transfer(root, game, altered)
            sample_file(root/"sources", game+"-sealed.json", dict(fixture()["packet"], sources=[]))
            with self.assertRaises(ValueError):
                verify_transfer(root, game, audits)

    def test_shared_prediction_has_no_transfer_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = "target-revision"
            audits = paired_fixture(root, game)
            result = verify_transfer(root, game, audits)
            t = result["tasks"]
            self.assertEqual(t["34"]["counts"]["exact"], 1)
            self.assertEqual(t["62"]["counts"]["sealed_only"], 1)
            self.assertEqual(t["62"]["counts"]["beneficial"], 0)
            self.assertEqual(t["63"]["counts"]["unchanged"], 1)
            bad = deepcopy(result)
            bad["tasks"]["62"]["events"][1]["roles"] = []
            with self.assertRaises(ValueError):
                transfer_batch([bad])

    def test_absence_of_edits_does_not_prove_a_hold(self):
        raw = dict(step(1), valid=True, predicted=[], correct=[], changed=0)
        row = paired_event(step(1), dict(raw, event="a"), raw, set(), False, [],
                           {"sealed": False, "cold": True})
        self.assertEqual(row["reason"], "silent_empty")
        answer = summarize("62", [row], [step(1)], 5, "sealed_pair")
        self.assertIsNone(answer["net"])

    def test_evidence_and_phase_slots_must_match(self):
        s = step(1)
        s["phase"] = dict(uses=1, signature=identity([["u", "v", 1, "used"]]),
                          adopted=[dict(definition="v", generated=None)])
        value = report("g", "ordinary", 5, [s], {"34": [], "62": [], "63": []}, "p", library=None)
        reader = dict(use="u", definition="v", slot=1, decision="used")
        health = dict(transfer_effects=value, evidence=dict(events=[dict(s)]),
                      phase_consumption=dict(events=[dict(event="e1", readers=[reader])]))
        r = dict(game="g", health=health, receipts=dict(game="g", actions=1, last_prefix="p"))
        self.assertEqual(batch([r])["tasks"]["63"]["counts"]["phase_unpaired"], 1)
        reader["slot"] = 3
        with self.assertRaisesRegex(ValueError, "phase reader"):
            batch([r])
        reader["slot"] = 1
        health["evidence"]["events"][0]["decision"] = "swapped"
        with self.assertRaisesRegex(ValueError, "foreign"):
            batch([r])

    def test_non_overlapping_window_history(self):
        rows, steps = [], []
        for i in range(1, 16):
            s = step(i)
            steps.append(s)
            bad = i % 5 < (i-1)//5+1
            rows.append(role_row(s, 1, (2, 9, [(1, 1)]), (0, 1), "v", "x", "rebound", "bound",
                                 [[0, 0, 1, 2]], [], np.array([[1 if bad else 2]])))
        result = summarize("34", rows, steps, 5, "ordinary")
        history, = result["history"].values()
        self.assertEqual(history["trend"], "worsening_twice")
        self.assertEqual(history["failures_latest_first"], [3, 2, 1])


if __name__ == "__main__":
    unittest.main()
