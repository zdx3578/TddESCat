"""Tamper cases for pre-issue binding, anti-unification, lineage and payment."""
import unittest
from copy import deepcopy

from scripts.v22_generated_methods import MethodReview, definition, method_totals


def episode():
    ledger = MethodReview()
    frame = [[0]*8 for _ in range(4)]
    commands = {2: 2, 7: 2, 16: 2, 17: 7}
    changes = {2: [(0, 0, 1)], 3: [(0, 0, 0)], 7: [(3, 0, 1)], 8: [(3, 0, 0)],
               12: [(7, 3, 1)], 13: [(7, 2, 1)], 14: [(7, 3, 0), (7, 2, 0)], 16: [(7, 2, 1)]}
    for i in range(1, 20):
        after = deepcopy(frame)
        for x, y, value in changes.get(i, ()):
            after[y][x] = value
        name, before = "evt-"+str(i), "evt-"+str(i-1)
        cmd = [commands.get(i, 1), -1, -1]
        args = (i, before, name, name, cmd, frame, [after], i != 17)
        expected = ledger.simulate(*args)
        yield args, expected
        frame = after


class MethodTests(unittest.TestCase):
    def test_binding_is_stable_across_names(self):
        self.assertEqual(definition(1), "df372a4a188ea3f7a57aca3d896a3286df0283e3c7044a41d40da1e72045d555")
        self.assertNotEqual(definition(1), definition(2))

    def test_issued_program_settles_once(self):
        rows = []
        audit = MethodReview()
        for args, (plan, receipt) in episode():
            rows.append(audit.verify(*args, plan, receipt))
        with self.assertRaises(ValueError):
            audit.verify(*args, plan, receipt)
        self.assertTrue(rows[8]["published"])
        self.assertTrue(rows[14]["unseen"])
        self.assertTrue(rows[15]["refuted"])
        self.assertTrue(rows[15]["withdrawn"])
        self.assertFalse(rows[16]["used"])
        totals = method_totals({"a": rows, "b": []})
        self.assertEqual(totals["games"]["b"]["status"], "no_opportunity")
        self.assertEqual(totals["without_largest"]["used"], 0)

    def test_corruptions_do_not_survive_replay(self):
        def mutate(index, key, change):
            audit = MethodReview()
            for i, (args, (plan, receipt)) in enumerate(episode(), 1):
                if i == index:
                    change((plan if key == "plan" else receipt))
                    with self.assertRaises(ValueError):
                        audit.verify(*args, plan, receipt)
                    return
                audit.verify(*args, plan, receipt)
            self.fail("unreached mutation")

        for i, key, change in (
            (2, "paid", lambda x: x["repairs"][0]["ports"].append(9)),
            (4, "paid", lambda x: x["uses"].clear()),
            (9, "paid", lambda x: x["publications"][0].update(generation=4)),
            (9, "paid", lambda x: x["publications"][0]["support"].pop()),
            (13, "paid", lambda x: x["repairs"][0].update(origin="literal")),
            (13, "paid", lambda x: x["repairs"][0].update(invocation="earlier")),
            (15, "plan", lambda x: x["calls"][0].update(expected=3)),
            (15, "plan", lambda x: x["calls"].clear()),
            (16, "paid", lambda x: x["withdrawn"].clear()),
            (16, "paid", lambda x: x["uses"].append(x["uses"][0])),
            (16, "paid", lambda x: x["repairs"][0].update(failure=None)),
            (17, "plan", lambda x: x.update(before="evt-17")),
        ):
            with self.subTest(step=i, field=key):
                mutate(i, key, change)


class MethodTransferTests(unittest.TestCase):
    def test_only_the_matching_population_can_be_transferred(self):
        from scripts.v22_revision_study import verified_methods
        rows = [dict(event="r1", generated_methods=dict(payments=1, used=4, proposed=5,
                supported=3, refuted=1, unknown=1)), dict(event="r2")]
        receipt = dict(protocol=57, actions=2, generated_methods=deepcopy(rows[0]["generated_methods"]))
        self.assertEqual(verified_methods(receipt, rows, rows)["used"], 4)
        for changed in (rows[:1], rows[::-1], [rows[1], rows[1]],
                        [dict(rows[0], generated_methods=dict(payments=1)), rows[1]]):
            with self.assertRaises(ValueError):
                verified_methods(receipt, changed, rows)
        with self.assertRaises(ValueError):
            verified_methods(dict(receipt, generated_methods={}), rows, rows)


class MethodNamingTests(unittest.TestCase):
    def test_origin_names_are_not_search_priority(self):
        from scripts.v22_generated_methods import digest
        edits = [(2, 111), (1, 40), (1, 48), (1, 58), (2, 88), (1, 46), (1, 58), (1, 184), (2, 232),
                 (1, 164), (2, 182), (1, 246), (1, 182), (1, 145), (1, 112), (2, 184), (2, 168),
                 (2, 255), (2, 217)]

        def process(name):
            ledger = MethodReview()
            frame = [[0]*4, [1]*4]
            for i, (cmd, bits) in enumerate(edits, 1):
                cells = [int(v) for v in f"{bits:08b}"]
                after = [cells[:4], cells[4:]]
                plan, row = ledger.simulate(i, name(i-1), name(i), name(i), [cmd, -1, -1], frame, [after], True)
                yield len(plan["calls"]), sorted((r["ports"], r["origin"], r["unseen"]) for r in row["repairs"])
                frame = after

        self.assertEqual(list(process(lambda i: f"evt-{i}")), list(process(lambda i: digest([i, 1]))))


class DifferentClients(unittest.TestCase):
    def test_against_hidden_midphase_and_unissued_substitutes(self):
        def replay(tamper=False):
            ledger = MethodReview()
            frame = [[0]*4, [0]*4]
            rows = []
            for i in range(1, 14):
                cmd = [2 if i in {2, 5, 7, 11, 12, 13} else 1, -1, -1]
                before, event = "i"+str(i-1), "i"+str(i)
                decision, check = {}, {}
                after = deepcopy(frame)
                if i in (2, 3):
                    after[0][0] = int(i == 2)
                if 5 <= i <= 8:
                    after[0][1] = i % 2
                frames = [after]
                if 6 <= i <= 8:
                    selector = dict(sites=[2], prior=frame[0][1], status="known", value=1, causes=["r"])
                    decision["generated_reads"] = dict(before=before, command=cmd, rows=[selector])
                    use = dict(phase=0, id="r", members=[[1, 0]], actual=after[0][1], expected=1,
                               status="supported" if after[0][1] else "refuted")
                    check["generated_reads"] = dict(status="settled", event=event, uses=[use])
                if 10 <= i <= 12:
                    offer = dict(kind="prepare", plan=dict(holds=[[3, 1, 0]]))
                    decision["generated_route"] = dict(before=before, selected=cmd, served=True, offer=offer)
                    if i > 10:
                        frames.insert(0, [after[0], [0, 0, 0, 1]])
                    damage = [[1, 3, 1, 0, 1]] if i > 10 else []
                    check["generated_route"] = dict(event=event, selected=cmd, boundary="continuous",
                                                    damage=[] if tamper and i == 12 else damage)
                rows.append(ledger.simulate(i, before, event, event, cmd, frame, frames, True, decision, check))
                frame = after
            return rows
        cases = replay()
        self.assertTrue(cases[7][1]["publications"])
        self.assertTrue(any(x.get("cross_purpose") and x["actual"] == 0 and x["expected"] == 0
                            for x in cases[11][1]["uses"]))
        self.assertFalse(any(x["purpose"] == "protection" for x in cases[12][0]["calls"]))
        with self.assertRaises(ValueError):
            replay(True)

    def test_arbitrary_count_outputs_are_not_pixel_addresses(self):
        def stream(alter=None):
            ledger = MethodReview()
            for i in range(20, 25):
                before, event = f"p{i-1}", f"p{i}"
                cmd = [i % 2 + 1, -1, -1]
                visible = [[1]]
                proof = dict(question="anonymous" if i < 24 else "other", definition="code",
                             program=dict(roots=[5, 6, 7, 8]))
                issue = dict(before=before, command=cmd, proof=proof, edits=[[[1, 2]], [[1, 3]]],
                             plan=dict(needed=[1, 1]), seal="frozen")
                payment = dict(before=before, event=event, definition="code", seal="frozen", status="settled",
                               values=dict(totals=[0, 0, 0, i % 2]))
                if i == 23:
                    payment.update(status="partial", values=None)
                if alter and i == 22:
                    alter(payment)
                yield ledger.simulate(i, before, event, event, cmd, visible, [visible], True,
                                      dict(capability=issue), dict(capability=payment))
        runs = list(stream())
        self.assertEqual(runs[1][1]["repairs"][0]["purpose"], "aggregate")
        self.assertEqual(runs[1][1]["repairs"][0]["members"], [4])
        self.assertEqual(runs[2][1]["uses"][0]["status"], "supported")
        self.assertEqual(runs[3][1]["uses"][0]["status"], "unknown")
        self.assertEqual(runs[4][1]["uses"], [])
        for edit in (lambda r: r.update(seal="fake"), lambda r: r.update(definition="fake"),
                     lambda r: r.update(event="earlier"), lambda r: r["values"]["totals"].pop(),
                     lambda r: r["values"]["totals"].append(0), lambda r: r["values"]["totals"].__setitem__(3, 2)):
            with self.assertRaises(ValueError):
                list(stream(edit))

class RevisionChallengeTests(unittest.TestCase):
    def test_archive_channels_are_bound_to_the_actual_public_response(self):
        from scripts.v22_revision_study import public_fields
        raw = dict(game_id="x", guid="y", frame=[[[0]], [[1]]], state="NOT_FINISHED", levels_completed=0,
                   win_levels=2, action_input={"id": 1}, available_actions=[1], full_reset=False, answer=[1])
        filtered = public_fields(raw)
        self.assertFalse(any(k in filtered for k in ("game_id", "guid", "answer")))
        self.assertEqual(filtered["frame"], raw["frame"])
        self.assertNotIn("full_reset", public_fields({k:v for k,v in raw.items() if k != "full_reset"}))

    def test_generation_withdrawal_requires_retained_disjoint_readers_and_fresh_output(self):
        from scripts.v22_revision_study import withdrawn_copy
        ledger = MethodReview()
        ledger.library.methods = {
            "a": dict(parent=None, definition="definition"),
            "b": dict(parent="a", definition="joint"),
            "c": dict(parent="b", definition="higher"),
            "d": dict(parent=None, definition="definition"),
            "other": dict(parent=None, definition="unrelated")}
        ledger.active = {str(i): dict(method=m) for i,m in enumerate(["a", "b", "c", "d", "other", None])}
        removed, proof = withdrawn_copy(ledger, "c")
        self.assertEqual(list(removed.library.methods), ["other"])
        self.assertEqual(set(removed.active), {"4", "5"})
        self.assertEqual(proof, ["a", "d"])
        self.assertEqual(len(ledger.active), 6)
        self.assertEqual(len(ledger.library.methods), 5)
        with self.assertRaises(ValueError):
            withdrawn_copy(ledger, "missing")

    def test_all_recursion_modes_keep_sources_refusals_and_resumed_application(self):
        from scripts.v22_revision_schedules import SCHEMES, review_schedules
        ledger = MethodReview()
        ledger.active["p"] = dict(definition="q", rows=[[1, 2, 3, -1]], ports=[2, 1])
        call = dict(method="m", id="p", inputs=[1, 3, 2])
        plan = dict(calls=[call, call])
        records = [dict(scheme=s, status="evaluated", value=[[1, 3], 2], resumed=[[1, 3], 2], effects=0,
                        sources=["p/0", "p/1", "p/2"], visits=6, reused=0, unbound="unknown", revoked="withdrawn",
                        ns=1, bytes=1, hits=1 if s == "apo" else 0) for s in SCHEMES]
        row = dict(id="p", method="m", width=4, ports=[2, 1], schedules=records)
        seen = set()
        self.assertEqual(review_schedules(seen, ledger, plan, [row])["schedules"], 9)
        self.assertEqual(review_schedules(seen, ledger, plan, [])["schedule_programs"], 0)
        for changed in ([], [row, row], [dict(row, schedules=records[:-1])], [dict(row, ports=[1, 2])]):
            with self.assertRaises(ValueError):
                review_schedules(set(), ledger, plan, changed)
        for key, value in (("sources", ["p/0"]), ("effects", 1), ("value", [[1, 2], 3]),
                           ("resumed", [1, [3, 2]]), ("unbound", "evaluated"), ("revoked", "unknown")):
            fake = deepcopy(row)
            fake["schedules"][4][key] = value
            with self.assertRaises(ValueError):
                review_schedules(set(), ledger, plan, [fake])

    def test_teacher_scope_requires_a_prior_independent_result(self):
        from scripts.v22_revision_links import RevisionLinks
        ledger = MethodReview()
        plan = dict(sequence=20, calls=[])
        paid = dict(event="test", uses=[], repairs=[],
                    publications=[dict(demonstrations=["pretend", "other"])])
        with self.assertRaises(ValueError):
            RevisionLinks().note(ledger, plan, paid)
        links = RevisionLinks()
        links.readers["p"] = dict(sequence=20, events=["earlier"])
        plan["calls"] = [dict(id="p", members=[1], inputs=[1], expected=1)]
        paid["uses"] = [dict(id="p", status="supported", expected=1, members=[1])]
        with self.assertRaises(ValueError):
            links.note(ledger, plan, paid)

class LaterReads(unittest.TestCase):
    def test_wake_uses_old_images_only_and_earns_no_early_correction(self):
        def case(same=False, version=2, interrupt=False, tamper=False):
            ledger, audit = MethodReview(version=version), MethodReview(version=version)
            before = [[0, 0, 0, 0, 0]]
            b = [[0, 0, 0, 0, 0 if same else 2]]
            c = [[1, 0, 0, 0, 0 if same else 2]]
            frame = before
            log = []
            for i, after in enumerate((b, c, before, before), 20):
                args = (i, f"g{i-1}", f"g{i}", f"g{i}", [1, -1, -1], frame, [after], i!=22 or not interrupt)
                q, r = ledger.simulate(*args)
                if i == 22 and tamper:
                    q["wakes"][0]["positions"] = [4]
                log.append((q, r, audit.verify(*args, q, r)))
                frame = after
            return log
        raw = case()
        self.assertEqual(raw[1][1]["obstructions"][0]["members"], [1])
        self.assertEqual(raw[2][0]["wakes"][0]["positions"], [5])
        self.assertEqual(raw[2][0]["wakes"][0]["projection"], [[0],[2]])
        self.assertFalse(raw[2][1]["uses"])
        self.assertEqual(raw[3][1]["uses"][0]["status"], "supported")
        self.assertEqual(raw[3][2]["resumed_outputs"], 1)
        self.assertEqual(case(True)[2][1]["reopened"][0]["status"], "indistinguishable")
        self.assertEqual(case(interrupt=True)[2][1]["reopened"][0]["status"], "discontinuity")
        self.assertNotIn("wakes", case(version=1)[2][0])
        with self.assertRaises(ValueError):
            case(tamper=True)

class IndependentEvidence(unittest.TestCase):
    def test_only_verified_representatives_are_counted(self):
        ledger = MethodReview()
        examples = []
        for args, (plan, receipt) in episode():
            ledger.verify(*args, plan, receipt)
            item = ledger.evidence
            self.assertEqual(item["event"], args[2])
            self.assertEqual(item["before"], args[1])
            for category in ("conflicts", "repairs", "publications", "uses", "withdrawn", "reopened", "obstructions"):
                self.assertEqual(sum(e["count"] for e in item[category]), len(receipt[category]))
                self.assertFalse(any("members" in e for e in item[category]))
            examples.append(item)
        self.assertTrue(any(r["changed"] and r["masked"] == "indistinguishable"
                            for e in examples for r in e["repairs"]))
        self.assertTrue(any(r["first"] and r["method"] for e in examples for r in e["uses"]))
        self.assertTrue(any(r["refutation"] and r["old_expected"] is not None
                            for e in examples for r in e["repairs"]))
        self.assertTrue(any(e["publications"] for e in examples))

    def test_late_distinction_requires_a_joint_cover_when_no_single_read_suffices(self):
        from scripts.v22_revision_gaps import discriminate
        r = dict(rows=[[1, 1]] * 3, target=[0, 0, 1], ports=[])
        frames = [b"011", b"101", b"111"]
        self.assertEqual(discriminate(frames, r), [1, 2])
        frames[-1] = b"110"
        self.assertEqual(discriminate(frames, r), [3])
        frames[1] = frames[-1]
        self.assertFalse(discriminate(frames, r))
