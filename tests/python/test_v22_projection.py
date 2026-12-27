from copy import deepcopy
import unittest

from scripts.v22_projection import Projections


def trial(name):
    return dict(event=name, prior=[[2, 0, 3]], after=[[4, 0, 2]])


def scope(size, *, reused=False):
    retained = int(reused)
    return dict(version=1, summary=dict(queries=size, executed=size-retained, prior_tests=2*size,
                                        tested=2*(size-retained), bindings=1),
                retained=retained, retired=0, next=dict(pattern=[[0, 0, 2], [2, 0, 3]], origin=[0, 0],
                                                        through=size, matched=size),
                outcome=dict(status="reused", avoided=1) if reused else None)


def subject(events, locked=False):
    return dict(stamp=dict(locked=locked), events=list(events))


class ProjectionProof(unittest.TestCase):
    def test_held_out_forecast(self):
        initial = [[2, 0, 3]]
        s = Projections()
        self.assertEqual(s.verify(subject(""), [], initial, None), "no_history")
        self.assertEqual(s.verify(subject("a"), [trial("a")], initial, scope(1)), "not_forecast")
        self.assertEqual(s.verify(subject("a", True), [trial("a")], initial, None), "locked")
        new = [trial("a"), trial("b")]
        self.assertEqual(s.verify(subject("ab"), new, initial, scope(2, reused=True)), "reused")
        self.assertEqual(s.verify(subject("b"), [new[1]], initial, scope(1)), "not_forecast")
        self.assertEqual(s.totals["withdrawn"], 1)
        invisible = dict(version=1, summary=dict(queries=0, executed=0, prior_tests=0, tested=0, bindings=0),
                         retained=0, retired=1, next=None, outcome=dict(status="out_of_scope", avoided=0))
        ambiguous = [[5, 2, 0, 3, 2, 0, 3]]
        self.assertEqual(s.verify(subject("b"), [new[1]], ambiguous, invisible), "out_of_scope")

    def test_translated_visibility_and_retained_ambiguity(self):
        first = [[2, 0, 3, 8, 8, 8]]
        ambiguous = [[2, 0, 3, 2, 0, 3]]
        target = [[8, 8, 8, 2, 0, 3]]
        rows = [dict(event="a", prior=first, after=[[4, 0, 2, 8, 8, 8]]),
                dict(event="b", prior=ambiguous, after=ambiguous),
                dict(event="c", prior=target, after=[[8, 8, 8, 4, 0, 3]])]
        report = dict(subject("abc"), translation_review=1)
        sample = dict(version=1, retained=0, retired=0, outcome=None,
                      summary=dict(queries=6, executed=6, prior_tests=10, tested=10, bindings=2),
                      next=dict(pattern=[[0, 0, 2], [2, 0, 3]], origin=[0, 0], through=3, matched=2),
                      translations=dict(matched=2, retained=0, covered=1, accepted=1, ambiguous=1, frames=1))
        checker = Projections()
        self.assertEqual(checker.verify(report, rows, target, sample), "not_forecast")
        reuse = deepcopy(sample)
        reuse.update(retained=2, outcome=dict(status="reused", avoided=3))
        reuse["summary"].update(executed=0, tested=0)
        reuse["translations"].update(retained=2, covered=0, frames=0)
        self.assertEqual(checker.verify(report, rows, target, reuse), "reused")
        for key in sample["translations"]:
            with self.subTest(key=key):
                forged = deepcopy(sample)
                forged["translations"][key] += 1
                with self.assertRaises(ValueError):
                    Projections().verify(report, rows, target, forged)
        with self.assertRaises(ValueError):
            Projections().verify(subject("abc"), rows, target, sample)
        with self.assertRaises(ValueError):
            Projections().verify(report, rows, ambiguous, sample)

    def test_changed_query_invalidation(self):
        for field, key, value in (("summary", "executed", 0), ("summary", "prior_tests", 9),
                                  ("next", "pattern", []), ("next", "matched", 0),
                                  ("outcome", "status", "unmeasured"), ("outcome", "avoided", 2)):
            s = Projections()
            initial = [[2, 0, 3]]
            s.verify(subject("a"), [trial("a")], initial, scope(1))
            sample = deepcopy(scope(2, reused=True))
            sample[field][key] = value
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                s.verify(subject("ab"), [trial("a"), trial("b")], initial, sample)

    def test_reopened_slot_and_restart(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v22_projection import ProjectionLedger

        def stage(n, generation, sample):
            value = dict(locked=False, events=["a"], sample=sample)
            return dict(command="c", stage="spatial", generation=generation, sequence=n, before="a",
                        member_projection=value)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"learning").mkdir()
            first = scope(1)
            repeated = scope(1, reused=True)
            runs = [stage(7, "A", first), stage(13, "A", repeated), stage(1, "B", first)]
            (root/"learning/execution.jsonl").write_text("".join(json.dumps(x)+"\n" for x in runs))
            obs = dict(frame=[[[2, 0, 3]]])
            result = dict(frame=[[[4, 0, 2]]])
            event = dict(command_ref="c", event_id="b", before_ref="a")
            ledger = ProjectionLedger(root, True)
            ledger.input["a"] = trial("a")
            answer = ledger.check(event, obs, subject("a"), result, True)
            self.assertEqual(answer["status"], "not_forecast")
            self.assertEqual([q["status"] for q in answer["previous_trials"]], ["not_forecast", "reused"])
            with self.assertRaises(ValueError):
                ledger.check(event, obs, subject("ab"), result, True)
