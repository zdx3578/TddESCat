from copy import deepcopy
import unittest

from scripts.v21_pulse_probes import pulse_bounds, pulse_probes, repaint_probes, verify_pulse_probes
from scripts.v21_response_operator import Screen, forecast
from scripts.v21_response_clocks import phase_changes, trace
from scripts.v21_slot_probes import slot_reopen


class PulseProbe(unittest.TestCase):
    def test_frozen_region_and_contacts(self):
        frame = [[0] * 14 for _ in range(12)]
        for x, y in [(4, 3), (7, 6)]:
            for i in range(2):
                frame[y+i][x:x+2] = [7, 7]
        frame[3][9] = 3
        frame[-1] = [12] * 14
        mid = deepcopy(frame)
        mid[1][2] = mid[9][11] = 2
        prior = dict(frame=[frame], available_actions=[6], state="NOT_FINISHED")
        response = dict(frame=[frame, mid, frame])
        screen = Screen(frame)
        screen.phases = phase_changes(prior, response)
        screen.pulse = pulse_bounds(prior, response)
        self.assertEqual(screen.pulse, (2, 1, 11, 9))
        rows = [(f"p{i}", (6, x, 1), Screen(frame), screen) for i, x in [(1, 1), (2, 0)]]
        probes = pulse_probes(rows)
        self.assertEqual(set(probes), {(4, 3), (7, 6)})
        self.assertIsNone(forecast(rows, "p2", screen, (6, 4, 3), version=4)["phase"])
        self.assertEqual(forecast(rows, "p2", screen, (6, 4, 3), version=3)["phase"]["scope"], "distinct_contacts")
        self.assertEqual(forecast(rows, "p2", screen, (6, 0, 4), version=4)["phase"]["scope"], "distinct_contacts")
        self.assertFalse(pulse_probes(rows[:1]))
        self.assertFalse(pulse_probes(rows[:1]*2))
        self.assertFalse(pulse_probes(rows + [("c", (6, 4, 3), Screen(frame), screen)]))
        offer = dict(source="intervention", reason="probe_visible_object", control=False,
                     action=dict(id=6, x=4, y=3), pulse_probe=probes[4, 3])
        decision = dict(task_arbitration=dict(candidates=[offer]), query_batch={})
        session = dict(response_operator_version=4, frozen=False)
        verify_pulse_probes(session, decision, prior, rows)
        for mutation in (lambda p: p.pop("pulse_probe"), lambda p: p.update(control=True),
                         lambda p: p["pulse_probe"]["peers"].pop(), lambda p: p["pulse_probe"].update(sources=[]),
                         lambda p: p["action"].update(x=0)):
            edited = deepcopy(decision)
            mutation(edited["task_arbitration"]["candidates"][0])
            with self.assertRaises(ValueError):
                verify_pulse_probes(session, edited, prior, rows)

        after = deepcopy(frame)
        after[3][4:6] = after[4][4:6] = [8, 8]
        after[-1][-2:] = [11, 11]
        current = Screen(after)
        current.ticks = trace(screen, current)
        rows.append(("p3", (6, 4, 3), screen, current))
        remaining = repaint_probes(rows)
        self.assertEqual(list(remaining), [(7, 6)])
        self.assertEqual(remaining[7, 6]["transform"], dict(color=8, sources=["p3"]))
        updated = dict(offer, action=dict(id=6, x=7, y=6), question="b", pulse_probe=remaining[7, 6])
        decision["task_arbitration"]["candidates"] = [updated]
        session.update(response_operator_version=20)
        verify_pulse_probes(session, decision, dict(prior, frame=[after]), rows)
        updated["pulse_probe"]["transform"]["sources"] = ["p2"]
        with self.assertRaises(ValueError):
            verify_pulse_probes(session, decision, dict(prior, frame=[after]), rows)
        updated["pulse_probe"]["transform"]["sources"] = ["p3"]
        prediction = forecast(rows, "p3", current, (6, 7, 6), version=20)
        self.assertEqual(prediction["status"], "forecast")
        self.assertEqual(prediction["scope"], ["p1", "p2", "p3"])
        self.assertEqual(prediction["sources"], [])
        self.assertEqual([p["kind"] for p in prediction["parts"]], ["recolor", "strip"])
        self.assertEqual(prediction["parts"][0]["writes"], [(x, y, 7, 8) for x in (7, 8) for y in (6, 7)])
        self.assertEqual(prediction["parts"][1]["writes"], [(10, 11, 12, 11), (11, 11, 12, 11)])
        self.assertEqual(forecast(rows, "p3", current, (6, 7, 6), version=19)["status"], "unseen")
        self.assertEqual(forecast(rows, "p3", current, (6, 8, 7), version=20)["status"], "unseen")
        ordinary = dict(source="intervention", reason="probe_visible_object", control=False, question="a")
        arb = dict(service_vote_version=1, action_comparison_version=1)
        self.assertEqual(slot_reopen(arb, [ordinary, updated], {"a"}, [], True, repaint=True), ["b"])
        for candidate in (dict(ordinary, control=True), dict(ordinary, slot_probes=[])):
            self.assertFalse(slot_reopen(arb, [candidate, updated], {"a"}, [], True, repaint=True))
        self.assertFalse(slot_reopen(arb, [ordinary, updated], {"a"}, ["a"], True, repaint=True))
        self.assertFalse(repaint_probes(rows + [("p4", (6, 7, 6), current, current)]))
        for x, y, ink in [(4, 3, 7), (0, 0, 2)]:
            wrong = deepcopy(after)
            wrong[y][x] = ink
            self.assertFalse(repaint_probes(rows[:2] + [("p3", (6, 4, 3), screen, Screen(wrong))]))

    def test_held_out_lattice_and_palette(self):
        from scripts.v21_pulse_probes import guided_probes

        frame = [[0] * 60 for _ in range(16)]
        points = [(i, j) for i in range(3) for j in range(3) if (i, j) != (1, 1)]
        examples = ("13313131", "33111133", "11333331", "31133313")
        for board, signal in enumerate(examples):
            x, y = board * 15 + 2, 2
            for (i, j), ink in zip(points, signal):
                frame[y+4+j][x+4+i] = int(ink)
                color = 7 if board == 3 or ink == "3" else 6
                for k in range(3):
                    frame[y+4*j+k][x+4*i:x+4*i+3] = [color]*3

        def rows(image):
            blink = deepcopy(image)
            blink[1][46] = blink[13][58] = 2
            prior = dict(frame=[image], available_actions=[6], state="NOT_FINISHED")
            response = dict(frame=[blink, image])
            screen = Screen(image)
            screen.phases = phase_changes(prior, response)
            screen.pulse = pulse_bounds(prior, response)
            return [(f"e{x}", (6, x, 0), Screen(image), screen) for x in (0, 1)]

        history = rows(frame)
        self.assertEqual(len(repaint_probes(history)), 8)
        suggestions = guided_probes(history)
        self.assertEqual(set(suggestions), {(48, 7), (48, 11), (56, 7)})
        report = suggestions[48, 7]["projection"]
        self.assertEqual(report["examples"], [(2, 2), (17, 2), (32, 2)])
        self.assertEqual(report["symmetries"], [(0, 0, 0)])
        first = deepcopy(frame)
        for y in range(6, 9):
            first[y][47:50] = [6]*3
        after = history + [("e2", (6, 48, 7), history[-1][3], Screen(first))]
        self.assertEqual(set(guided_probes(after)), {(48, 11), (56, 7)})
        self.assertEqual(len(repaint_probes(after)), 7)
        for y in range(6, 9):
            first[y][47:50] = [5]*3
        self.assertFalse(guided_probes(history + [("e2", (6, 48, 7), history[-1][3], Screen(first))]))
        prior = dict(frame=[frame], available_actions=[6], state="NOT_FINISHED")
        session = dict(response_operator_version=22, frozen=False)
        offer = dict(source="intervention", reason="probe_visible_object", control=False,
                     action=dict(id=6, x=48, y=7), pulse_probe=suggestions[48, 7])
        decision = dict(task_arbitration=dict(candidates=[offer]), query_batch={})
        verify_pulse_probes(session, decision, prior, history)
        self.check_template(frame, suggestions[48, 7], prior, decision)
        report["examples"].pop()
        with self.assertRaises(ValueError):
            verify_pulse_probes(session, decision, prior, history)
        invalid = deepcopy(frame)
        invalid[6][6] = 3
        self.assertEqual(guided_probes(rows(invalid)), repaint_probes(rows(invalid)))
        missing = [[0]*32+row[32:] for row in frame]
        self.assertEqual(guided_probes(rows(missing)), repaint_probes(rows(missing)))
        flipped = deepcopy(frame)
        for x in (6, 21, 36, 51):
            for y in range(6, 9):
                flipped[y][x:x+3] = reversed(frame[y][x:x+3])
        self.assertEqual(guided_probes(rows(flipped))[48, 7]["projection"]["symmetries"], [(0, 1, 0)])
        symmetric = deepcopy(frame)
        for n in range(3):
            x = 15*n+2
            symmetric[8][x+4:x+7] = frame[6][x+4:x+7]
            for k in range(3):
                symmetric[10+k][x:x+11] = frame[2+k][x:x+11]
        self.assertEqual(guided_probes(rows(symmetric)), repaint_probes(rows(symmetric)))

    def check_template(self, frame, proposal, prior, decision):
        from scripts.v21_guide_transfer import guide_template, transfer_probes

        source = deepcopy(frame)
        for x in (7, 22, 37, 52):
            source[7][x] = 6
        for x, y in ((47, 10), (55, 6)):
            for i in range(y, y+3):
                source[i][x:x+3] = [6]*3
        visible = deepcopy(source)
        for i in range(6, 9):
            visible[i][47:50] = [6]*3
        scene = [[0]*45+row[45:] for row in frame]
        scene[7][52] = 8
        before = dict(prior, game_id="sample", guid="same", levels_completed=0, frame=[source])
        after = dict(before, frame=[visible, scene], levels_completed=1)
        cmd = dict(id=6, x=48, y=7)
        evt = dict(event_id="goal", before_ref="pre", command_ref="cmd", action=cmd)
        pulse = dict(proposal, transform=dict(color=6, sources=["b"]))
        choice = dict(action=cmd, pulse_probe=pulse)
        answer = dict(command_id="cmd", before_ref="pre", action=cmd, task_arbitration=dict(choice=choice))
        t = guide_template(evt, before, after, answer)
        self.assertEqual((t["keep"], t["fill"], t["marked"]), (3, 1, 6))
        for frames in ([scene], [source, scene]):
            self.assertIsNone(guide_template(evt, before, dict(after, frame=frames), answer))
        with self.assertRaises(ValueError):
            guide_template(evt, before, after, dict(answer, command_id="other"))
        probes = transfer_probes([t], Screen(scene))
        self.assertEqual(set(probes), {(48, 7), (48, 11), (56, 7)})
        self.assertEqual(probes[48, 7]["desired"], 8)
        self.assertFalse(transfer_probes([t, dict(t, advance="x", keep=1, fill=3)], Screen(scene)))
        applied = deepcopy(decision)
        offer = applied["task_arbitration"]["candidates"][0]
        offer["pulse_probe"] = probes[48, 7]
        session = dict(response_operator_version=25, frozen=False)
        verify_pulse_probes(session, applied, after, [], [t])
        for sources in ([], [dict(t, game="other")], [dict(t, guid="other")], [dict(t, level=1)]):
            with self.assertRaises(ValueError):
                verify_pulse_probes(session, applied, after, [], sources)
        session.update(response_operator_version=28)
        with self.assertRaises(ValueError):
            verify_pulse_probes(session, applied, after, [], [t])
        offer["pulse_probe"] = transfer_probes([t], Screen(scene), same_command=True)[48, 7]
        verify_pulse_probes(session, applied, after, [], [t])
        with self.assertRaises(ValueError):
            verify_pulse_probes(dict(session, response_operator_version=27), applied, after, [], [t])
        offer["pulse_probe"]["transfer"][0]["marker"] = 6
        with self.assertRaises(ValueError):
            verify_pulse_probes(session, applied, after, [], [t])

    def test_shared_click_keeps_original_ticket(self):
        from tests.bench.check_real_public import frozen_offer_ranking

        old = dict(source="base", action=dict(id=1), reason="uncovered", question="a", ready=True,
                   unit="public_coverage", unvisited=True, comparison_scope="a", control=False)
        cmd = dict(id=6, x=4, y=3)
        trial = dict(old, source="relation", action=cmd, question="b", reason="probe_blocked_query",
                     unit="controlled_contrast", subject=[dict(reopened=[])], comparison_scope="b")
        guide = dict(old, source="intervention", action=cmd, reason="probe_visible_object", question="outside",
                     unit="observation", pulse_probe=dict(transfer=[dict(advance="prior")], same_command=True))
        record = dict(version=1, without=dict(action=old["action"], question="a"), changed_command=True,
                      changed_question=True, also_tests=["outside"])
        row = dict(action=[6, 4, 3], question="b", science=None, goal=None)
        comparison = dict(scope="b", scopes=["b"], unit="fair_service", rows=[row], unknown=[[6, 4, 3]],
                          winner=[6, 4, 3], reason="only_in_service_domain", pulse_experiment=record)
        arb = dict(action_comparison_version=1, comparison=comparison)

        def select(q, check=False, **kwargs):
            return frozen_offer_ranking([old, trial, q, q], {"a", "b"}, 0,
                                        arbitration=dict(arb, **kwargs), check_report=check)[0]

        self.assertEqual(select(guide, True), trial)
        self.assertEqual(select(dict(guide, ready=False)), old)
        self.assertEqual(select(dict(guide, action=dict(cmd, y=4))), old)
        self.assertEqual(select(dict(guide, pulse_probe=dict(transfer=[{}]))), old)
        self.assertEqual(select(guide, coverage_start=True), old)
        self.assertEqual(select(guide, history_continuations=["history"]), old)
        for field, wrong in (("also_tests", ["b"]), ("without", dict(action=cmd, question="b"))):
            with self.assertRaises(ValueError):
                select(guide, True, comparison=dict(comparison, pulse_experiment=dict(record, **{field: wrong})))

    def test_repeated_effects_without_pulse(self):
        frame = [[0]*17 for y in range(12)] + [[9]*17]
        for x in (2, 6, 10, 14):
            for y in range(2, 5):
                frame[y][x-1:x+2] = [7]*3

        def step(rows, x, color, tick=1, extra=False):
            old = rows[-1][3] if rows else Screen(frame)
            f = deepcopy(old.pixels)
            for y in range(2, 5):
                f[y][x-1:x+2] = [color]*3
            n = f[-1].count(9)
            f[-1][n-tick:n] = [3]*tick
            if extra:
                f[6][6] = 6
            return [*rows, (f"r{len(rows)+1}", (6, x, 3), old, Screen(f))]

        def predict(rows, x, version=26):
            return forecast(rows, rows[-1][0], rows[-1][3], (6, x, 3), version=version)

        a = step([], 2, 4)
        b = step(a, 6, 4)
        c = step(b, 2, 7)
        for x, prediction in [(10, predict(b, 10)), (2, predict(c, 2))]:
            self.assertEqual(prediction["status"], "forecast")
            self.assertEqual([p["kind"] for p in prediction["parts"]], ["recolor", "strip"])
            self.assertEqual(prediction["parts"][0]["sources"], ["r1", "r2"])
            self.assertEqual(prediction["parts"][0]["writes"],
                             [(i, j, 7, 4) for i in range(x-1, x+2) for j in range(2, 5)])
        self.assertEqual(predict(b, 10)["parts"][1]["writes"], [(14, 12, 9, 3)])
        reverse = predict(c, 6)
        self.assertEqual(reverse["scope"], ["r1", "r2", "r3"])
        self.assertEqual(reverse["parts"][0]["sources"], ["r3"])
        self.assertEqual(reverse["parts"][0]["writes"], [(i, j, 4, 7) for i in range(5, 8) for j in range(2, 5)])
        multiple = step(b, 2, 5)
        again = predict(multiple, 6, 40)
        self.assertEqual(again["status"], "forecast")
        self.assertEqual(again["parts"][0]["color"], 5)
        self.assertEqual(again["parts"][0]["sources"], ["r3"])
        self.assertEqual(again["scope"], ["r1", "r2", "r3"])
        open_path = step(step(multiple, 2, 6), 6, 5)
        self.assertEqual(predict(open_path, 6, 40)["parts"][0]["color"], 6)
        self.assertEqual(predict(step(open_path, 2, 7), 10, 40)["parts"][0]["color"], 4)
        for result in (predict(multiple, 6, 39), predict(multiple, 2, 40), predict(open_path, 2, 40),
                       predict(step(multiple, 6, 7), 10, 40), predict(step(b, 2, 5, extra=True), 6, 40)):
            self.assertNotIn("recolor", [p["kind"] for p in result["parts"]])
        alternating = step(step(a, 6, 4, tick=0), 10, 4)
        proposal = predict(alternating, 14, 36)
        self.assertEqual([r["kind"] for r in proposal["parts"]], ["recolor", "clock"])
        self.assertEqual(proposal["parts"][1]["loss"], [1, 0, 1])
        self.assertEqual(proposal["scope"], ["r1", "r2", "r3"])
        self.assertNotIn("recolor", [r["kind"] for r in predict(alternating, 14, 35)["parts"]])
        for result in (predict(a, 10), predict(b, 6), predict(b, 10, 25), predict(step(a, 2, 7), 10),
                       predict(step(a, 6, 4, tick=2), 10), predict(step(a, 6, 7, tick=0), 10),
                       predict(step(a, 6, 4, tick=2), 10, 36),
                       predict(step(a, 6, 4, extra=True), 10), predict(step(a, 6, 5), 10), predict(b, 11)):
            self.assertNotIn("recolor", [p["kind"] for p in result["parts"]])


class SharedGuideTiles(unittest.TestCase):
    def setUp(self):
        self.template = dict(advance="prior", tile=(3, 3), shape=(3, 3), pitch=(4, 4), hole=(1, 1),
                             seed=7, keep=3, fill=1, symmetries=[(0, 0, 0)])
        self.image = [[0]*21 for _ in range(13)]
        for x in range(1, 18, 4):
            for y in range(1, 10, 4):
                for j in range(y, y+3):
                    self.image[j][x:x+3] = [6 if (x, y) == (9, 5) else 8]*3
        for x, marker in ((5, 8), (13, 6)):
            for j in range(5, 8):
                self.image[j][x:x+3] = [3]*3
            self.image[6][x+1] = marker
        self.image[5][7] = self.image[6][13] = self.image[7][13] = 1

    def probes(self, *, image=None, history=(), shared=True):
        from scripts.v21_guide_transfer import transfer_probes

        return transfer_probes([self.template], Screen(image or self.image), same_command=True,
                               shared_slots=shared, history=history)

    def test_multicolour_domains_keep_unknown_and_intersect_exclusions(self):
        from scripts.v21_guide_transfer import transfer_probes

        def paint(image, point, ink, w=2):
            x, y = point
            for i in range(y, y+w):
                image[i][x:x+w] = [ink]*w

        def read(image, history=()):
            return transfer_probes([self.template], Screen(image), same_command=True,
                                   shared_slots=True, history=history, palettes=True)

        wide = [row+[0]*6 for row in self.image]
        for i, value in enumerate((8, 6, 7)):
            paint(wide, (22, 2*i+1), value)
        probes = read(wide)
        self.assertIsNone(probes[2, 2]["desired"])
        self.assertEqual(probes[2, 2]["transfer"][0]["palette"]["allowed"], [6, 7])
        self.assertEqual(probes[10, 10]["desired"], 6)
        self.assertNotIn((10, 2), probes)
        excluded = deepcopy(wide)
        excluded[6][13] = 3
        self.assertEqual(read(excluded)[10, 6]["desired"], 7)
        conflict = deepcopy(wide)
        conflict[5][13] = 1
        self.assertFalse(read(conflict))
        duplicate = deepcopy(wide)
        for row in duplicate:
            row[25:27] = row[22:24]
        self.assertFalse(read(duplicate))
        shifted = deepcopy(wide)
        paint(shifted, (1, 1), 7, w=3)
        self.assertNotIn((2, 2), read(shifted))
        self.assertIsNone(read(shifted, [("tick", (6, 2, 2), Screen(wide), Screen(shifted))])[10, 10][
            "joint_slot"]["previous"])
        paint(shifted, (1, 1), 6, w=3)
        paid = [("tick", (6, 2, 2), Screen(wide), Screen(shifted))]
        self.assertEqual(read(shifted, paid)[10, 10]["joint_slot"]["previous"]["ink"], 8)
        self.template["symmetries"].append((0, 1, 0))
        self.assertFalse(read(wide))

    def test_shared_site_selects_live_complement_and_rejects_conflicts(self):
        self.assertFalse(self.probes(shared=False))
        offers = self.probes()
        self.assertEqual(offers[2, 2]["desired"], 6)
        self.assertEqual(offers[2, 2]["transfer"][0]["contrast"], dict(slot=(9, 5), other=(13, 5), base=6))
        self.assertEqual(len(offers[10, 10]["transfer"]), 2)
        self.assertNotIn((10, 2), offers)
        self.assertIsNone(offers[2, 2]["joint_slot"]["previous"])
        bad = deepcopy(self.image)
        bad[5][13] = 1
        self.assertFalse(self.probes(image=bad))
        self.template["symmetries"].append((0, 1, 0))
        self.assertFalse(self.probes())

    def test_only_fresh_slots_and_a_measured_transition_reopen_ordinary_contrasts(self):
        old = Screen(self.image)
        paint = deepcopy(self.image)
        for y in range(1, 4):
            paint[y][1:4] = [6]*3
        history = [("paid", (6, 2, 2), old, Screen(paint))]
        probe = self.probes(image=paint, history=history)[10, 10]
        self.assertEqual(probe["joint_slot"]["previous"], dict(event_id="paid", box=(1, 1, 3, 3, 6), ink=8))
        unchanged = self.probes(history=[("miss", (6, 2, 2), old, old)])
        self.assertNotIn("joint_slot", unchanged[2, 2])
        arb = dict(service_vote_version=1, action_comparison_version=3)
        request = dict(question="b", control=False, source="intervention", reason="probe_visible_object")
        endpoint = dict(question="a", source="endpoint", reason="test_endpoint_transform", control=False,
                        unit="controlled_contrast")
        ordinary = dict(request, question="a")

        def reopen(a, test):
            return slot_reopen(arb, [a, dict(request, pulse_probe=test)], {"a"}, [], True, repaint=True)

        self.assertEqual(reopen(ordinary, unchanged[10, 10]), ["b"])
        self.assertFalse(reopen(endpoint, unchanged[10, 10]))
        self.assertEqual(reopen(endpoint, probe), ["b"])
        self.assertFalse(reopen(dict(endpoint, endpoint_repetition={}), probe))
        self.assertFalse(reopen(dict(endpoint, control=True), probe))
        paint[0][0] = 5
        self.assertIsNone(self.probes(image=paint, history=history)[10, 10]["joint_slot"]["previous"])
