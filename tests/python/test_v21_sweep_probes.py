"""A path needs distinct role positions and independently observed return trips."""
import unittest

from scripts.v21_operator_monitor import probe, reopen
from scripts.v21_response_operator import Screen
from scripts.v21_sweep_probes import measure_sweep, sweep_probes


def frame(x, color=3):
    pixels = [[0]*15 for _ in range(12)]
    for y in (4, 5):
        pixels[y][x:x+2] = [color]*2
    return pixels


def receipt(i, action, x, y, path=None):
    images = []
    if path is not None:
        for end in range(2, 9, 2):
            pixels = frame(x, 2)
            for line in pixels[2:end]:
                line[path:path+2] = [6, 6]
            images.append(pixels)
    old, new = Screen(frame(x)), Screen(frame(y))
    new.sweep = measure_sweep(old, [*images, new.pixels], new)
    return f"q{i}", (action, -1, -1), old, new


class SweepProbes(unittest.TestCase):
    def test_guarded_contact(self):
        rows = [receipt(1, 2, 5, 3), receipt(2, 3, 3, 5), receipt(3, 5, 5, 5, 9),
                receipt(4, 2, 5, 3), receipt(5, 5, 3, 3, 9)]
        offers = [dict(action=dict(id=i), source="intervention", control=False, question=f"pick{i}",
                       reason="sample_action_alternative") for i in range(1, 6)]

        def infer(history, candidates=offers):
            return sweep_probes(history, history[-1][3], candidates)

        self.assertFalse(infer(rows[:4]))
        self.assertFalse(infer(rows[:3] + [receipt(4, 5, 5, 5, 9)]))
        self.assertFalse(infer(rows[:4] + [receipt(5, 5, 3, 3, 10)]))
        self.assertFalse(infer(rows[2:]))
        self.assertFalse(infer(rows, [dict(offers[2], control=True)]))
        proposals = infer(rows)
        self.assertEqual(set(proposals), {3})
        bound = probe([], "q5", offers[2], sweeps=proposals)
        self.assertEqual(bound["version"], 3)
        move, = bound["sweeps"]
        self.assertEqual((move["track"]["area"], move["flash"], move["gap"], move["remaining"]), ((9, 2, 2, 6), 2, 5, 3))
        self.assertEqual(move["landing"]["inverse"], "q1")
        self.assertEqual([s["event"] for s in move["sources"]], ["q3", "q5"])
        arb = dict(service_vote_version=1, action_comparison_version=1)
        ordinary = dict(offers[0], operator_probe=dict(history=None))
        point = dict(offers[0], action=dict(id=6, x=3, y=2), reason="probe_visible_object", question="touch")
        current = [point, ordinary, dict(offers[2], operator_probe=bound)]
        self.assertEqual(reopen(arb, current, {"touch"}, [], True), ["pick3"])
        self.assertFalse(reopen(arb, current, {"touch"}, ["protected"], True))
        self.assertFalse(reopen(arb, current, {"touch"}, [], False))
        rows += [receipt(6, 3, 3, 5), receipt(7, 3, 5, 7)]
        self.assertEqual(infer(rows)[3][0]["remaining"], 0)
        rows.append(receipt(8, 3, 7, 9))
        self.assertIsNone(infer(rows, [offers[-1]])[5][0]["landing"])
        self.assertFalse(infer(rows + [receipt(9, 5, 9, 9)]))
        conflict = receipt(8, 3, 7, 9)
        conflict[3].pixels[2][9] = 7
        self.assertFalse(infer(rows[:-1] + [conflict]))

    def test_observed_landing_may_shorten_ordinary_delay(self):
        from copy import deepcopy
        from scripts.v21_sweep_probes import verify_reconsideration

        rows = [receipt(1, 2, 5, 3), receipt(2, 3, 3, 5), receipt(3, 5, 5, 5, 9),
                receipt(4, 2, 5, 3), receipt(5, 5, 3, 3, 9)]
        action = dict(id=3)
        choice = dict(action=action, source="intervention", control=False, question="test",
                      reason="sample_action_alternative")
        choice["operator_probe"] = probe([], "q5", choice, sweeps=sweep_probes(rows, rows[-1][3], [choice]))
        arb = dict(service_index=5, choice=choice, candidates=[choice])
        event = dict(event_id="q6", before_ref="q5", action=action)
        prior = dict(frame=[frame(3)], game_id="sample", guid="a", state="NOT_FINISHED", levels_completed=0,
                     available_actions=[2, 3, 5])
        rows[-1][2].available_actions = prior["available_actions"]
        after = dict(prior, frame=[frame(5)])
        measured = dict(trigger=5, origin=[3, 4, 2, 2, 3], observed=[5, 4, 2, 2, 3], prior=5, gap=3)
        schedule = dict(outcome="new_observation", repeats=0, eligible_at=6, earlier=None,
                        reconsideration=dict(ordinary=8, measured=[measured], question="test"))
        feedback = dict(event="q6", before="q5", action=action, probe="primitive", schedule=schedule)

        def verify(plan=schedule, response=after, selected=arb):
            check = dict(intervention_feedback=dict(feedback, schedule=plan))
            verify_reconsideration(selected, check, event, prior, response, rows)

        verify()
        for bad in (dict(schedule, eligible_at=7), dict(schedule, reconsideration=None), dict(schedule, repeats=1)):
            with self.assertRaises(ValueError):
                verify(bad)
        for bad in (dict(after, frame=[frame(4)]), dict(after, guid="b"), dict(after, levels_completed=1)):
            with self.assertRaises(ValueError):
                verify(response=bad)
        with self.assertRaises(ValueError):
            verify(selected=dict(arb, candidates=[]))
        ordinary = deepcopy(schedule)
        del ordinary["reconsideration"]
        ordinary.update(eligible_at=8)
        verify(ordinary, dict(after, frame=[frame(4)]))
        with self.assertRaises(ValueError):
            verify(ordinary)
        rows[-1] = (*rows[-1][:2], Screen(frame(5)), rows[-1][3])
        rows[-1][2].available_actions = prior["available_actions"]
        with self.assertRaises(ValueError):
            verify()
        verify(dict(ordinary, repeats=1, eligible_at=14, outcome="revisited", earlier="q4"))


def deflected(*, change=1, invert=False, missing=False, both=True):
    from copy import deepcopy

    def board(x, shade=3):
        pixels = [[0]*18 for _ in range(17)]
        pixels[4][x:x+3] = [shade]*3
        for base, delta in [(7, 1), (11, change)]:
            for y in (12, 13):
                for u in range(base, base+delta+2):
                    if y != 12 or u != base+delta:
                        pixels[y][u] = 7
        return pixels

    def images(x, split):
        current = board(x, 2)
        yield deepcopy(current)
        for phase in range(2, 17):
            if not split or phase <= 4:
                current[phase-1][10] = 6
            else:
                for sense, corner, start in ((-1, 7, 8), (1, 11, 6)):
                    if phase < start:
                        current[3][10+sense*(phase-4)] = 6
                    elif phase < start+8:
                        if not (missing and sense == 1 and phase == 8):
                            current[4+phase-start][corner] = 6
                    elif phase == start+8 and (sense == 1 or both):
                        for y in (12, 13):
                            for u in range(corner, corner+(3 if sense < 0 else 2+change)):
                                if current[y][u] == 7:
                                    current[y][u] = 4
            yield deepcopy(current)

    history = []
    x = 3
    for i, aid in enumerate([4, 3, 5, 4, 5, 4, 4, 4, 4, 5, 4, 5], 1):
        target = x + {4: 1, 3: -1}.get(aid, 0)
        frames = [board(x)]
        if aid == 5:
            frames.extend(images(x, x >= 8))
        frames.append(board(target))
        if invert:
            frames = [[list(r) for r in zip(*f[::-1])] for f in frames]
        a, b = Screen(frames[0]), Screen(frames[-1])
        b.sweep = measure_sweep(a, frames[1:], b)
        b.branch_frames = frames[1:]
        history.append((str(i), (aid, -1, -1), a, b))
        x = target
    return history


class ForkTest(unittest.TestCase):
    def test_shared_displacement_is_a_probe_only(self):
        offers = [dict(action=dict(id=i), source="intervention", control=False, question=f"q{i}",
                       reason="sample_action_alternative") for i in range(1, 6)]

        def proposals(rows, options=offers):
            return sweep_probes(rows, rows[-1][3], options, forks=True)

        for vertical in (False, True):
            rows = deflected(invert=vertical)
            self.assertFalse(sweep_probes(rows[:10], rows[9][3], offers))
            trial = proposals(rows[:10])
            self.assertEqual(list(trial), [4])
            s, = trial[4]
            self.assertEqual(s["gap"], 1)
            self.assertEqual(s["remaining"], 0)
            self.assertEqual(s["fork"]["target"], (12, 9) if vertical else (9, 4))
            self.assertEqual([q["count"] for q in s["fork"]["sides"]], [8, 8])
            self.assertFalse(proposals(rows[:10], offers[:3]))
            self.assertIsNone(proposals(rows[:11])[5][0]["landing"])
            self.assertFalse(proposals(rows))
        for params in (dict(change=2), dict(missing=True), dict(both=False)):
            self.assertFalse(proposals(deflected(**params)[:10]))
