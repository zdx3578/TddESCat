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
