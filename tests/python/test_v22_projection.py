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


class RepeatedAdmission(unittest.TestCase):
    def test_all_sources_and_missing_opportunity(self):
        from scripts.v22_projection import check_repeated_domain
        a, b, c = ([i, -1, -1] for i in range(1, 4))
        menu = [1, 2, 3]
        frame = [[1, 0, 2]]
        route = dict(commands=[a, b, c], changed=False, target=[], scores=[[0, 0, 0]]*3)
        rows = [dict(command=tuple(cmd), event=name, before=parent, menu=menu, prior=frame,
                     frames=[[[1, 7, 2]], frame])
                for cmd, name, parent in ((a, "a1", "root"), (b, "b1", "a1"), (a, "a2", "restart"))]
        proof = dict(index=3, alternative=c, sources=["a1", "a2", "b1"], query=dict(support=["a1", "a2"]))

        def run(records=rows, coverage=proof, before="new", rank=(3, 0), control=route):
            return check_repeated_domain(dict(route=control, coverage=coverage), rank, before, records, menu, frame)

        self.assertEqual(run(), dict(status="offered", index=3, sources=proof["sources"], support=["a1", "a2"]))
        with self.assertRaisesRegex(ValueError, "missing repeated coverage"):
            run(coverage=None)
        for change in (dict(query=dict(support=["a2", "a1"])), dict(alternative=b), dict(sources=["a1", "a2"])):
            with self.assertRaisesRegex(ValueError, "mismatched repeated"):
                run(coverage=dict(proof, **change))
        for kwargs, reason in (
                (dict(before="a2"), "ongoing"), (dict(rank=(3, 1)), "visited"),
                (dict(control=dict(route, changed=True)), "controlled"),
                (dict(control=dict(route, commands=[a])), "single"),
                (dict(records=[]), "empty"),
                (dict(records=[*rows[:2], dict(rows[2], before="b1")]), "insufficient"),
                (dict(records=[*rows[:2], dict(rows[2], menu=[1, 2])]), "insufficient"),
                (dict(records=[*rows[:2], dict(rows[2], prior=[[2, 0, 1]])]), "insufficient"),
                (dict(records=[*rows[:2], dict(rows[2], frames=[[[1, 9, 2]], frame])]), "different_process"),
                (dict(records=[*rows, dict(rows[1], event="c1", command=tuple(c))]), "exhausted")):
            self.assertEqual(run(**kwargs, coverage=None), dict(status=reason))
            with self.assertRaisesRegex(ValueError, "without an available"):
                run(**kwargs)
        # Withdrawing the intermediate proof makes command two the first
        # unseen one without losing either independent source for one.
        revised = dict(proof, index=2, alternative=b, sources=["a1", "a2"])
        self.assertEqual(run(rows[::2], revised)["index"], 2)
        with self.assertRaises(ValueError):
            run(rows[::2])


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


class TaskEvidence(unittest.TestCase):
    @staticmethod
    def proof():
        return dict(version=1, menu=[7, 6],
                    facts=dict(composing=False, visual=True, continuation=False, program=False, policy=False,
                               confirmation=True, common=True, primitive=True, operator=True, monitor=True,
                               slot=True, information=True, circuit=True, goal_batch=True, recursive=True, family=True),
                    blocked=dict(unlocked=0, objects=0, primitive=-17, common=0, slots=0, pulse=0, monitor=0,
                                 positions=-6, information=0, circuit=0, producer=0, discovery=0, families=0))

    def test_cursors_and_signed_rejections(self):
        from scripts.v22_projection import check_review, check_tasks

        proof = self.proof()
        context = dict(composing=False, visual=True, circuit=True)
        menu = proof["menu"]
        check_tasks(proof, menu, context, False)
        check_review(proof, dict(locked=False, changed=None), menu, context)
        for name in proof["blocked"]:
            changed = deepcopy(proof)
            changed["blocked"][name] += 1
            with self.subTest(name=name), self.assertRaises(ValueError):
                check_tasks(changed, menu, context, False)
        for key, value in (("version", True), ("menu", [6, 7]),
                           ("facts", dict(proof["facts"], circuit=False)),
                           ("facts", dict(proof["facts"], primitive=1)),
                           ("blocked", dict(proof["blocked"], positions=False))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_tasks(dict(proof, **{key: value}), menu, context, False)
        busy = deepcopy(proof)
        busy["facts"]["continuation"] = True
        busy["blocked"].update(unlocked=-3, positions=-3)
        check_review(proof, dict(locked=True, changed=busy), menu, context)
        check_review(busy, dict(locked=False, changed=proof), menu, context)
        for bad in (None, dict(locked=True, changed=None), dict(locked=True, changed=proof),
                    dict(locked=False, changed=busy), dict(locked=False, changed=proof)):
            with self.assertRaises(ValueError):
                check_review(proof, bad, menu, context)
        busy["facts"]["confirmation"] = False
        with self.assertRaises(ValueError):
            check_review(proof, dict(locked=True, changed=busy), menu, context)

    def test_adjacent_decisions_use_the_pre_supplement_ranking(self):
        from scripts.v22_projection import check_ranking, check_restriction, restriction
        rows = [[i, -1, -1, 0, 0, 0, 3, 0] for i in (1, 2, 7)]
        rows.extend([[3, -1, -1, 0, 1, 0, 3, 0], [6, 9, 11, 0, 0, 0, 3, 1]])
        menu = [1, 2, 3, 6, 7]
        check_ranking(rows, menu)
        initial = dict(indices=[1, 2], blocked=[0, 0, 5, -7, 4])
        self.assertEqual(restriction(rows, False, False), initial)
        stage = dict(locked=False, ranking=rows, tasks=dict(facts=dict(confirmation=False)))
        candidates = [dict(action=dict(id=r[0], x=r[1], y=r[2]), rank=r[6:]) for r in rows]
        late = dict(action=dict(id=6, x=1, y=3), rank=[2, 0])
        report = dict(supplements=[[6, 1, 3]])
        ticket = dict(route=dict(commands=[r[:3] for r in rows[:2]]))
        admission = dict(version=1, initial=initial, retry=None)
        decision = dict(candidates=[late, *candidates], adjacent_admission=admission, adjacent_effect=ticket)
        result = check_restriction(decision, stage, report)
        self.assertEqual((result["considered"], result["consumed"], result["supplements"]), (5, 2, 1))
        for bad in (dict(decision, candidates=candidates),
                    dict(decision, candidates=[late, *reversed(candidates)]),
                    dict(decision, adjacent_admission=None),
                    dict(decision, adjacent_admission=dict(admission, initial=dict(initial, indices=[1]))),
                    dict(decision, adjacent_effect=dict(route=dict(commands=[rows[0][:3]])))):
            with self.assertRaises(ValueError):
                check_restriction(bad, stage, report)
        ticket["operational"] = dict(attempts=[dict(failures=[dict(kind="adjacent")])])
        ticket["route"]["commands"].pop()
        with self.assertRaises(ValueError):
            check_restriction(decision, stage, report)
        admission["retry"] = dict(indices=[1], blocked=[-2]*len(rows))
        self.assertTrue(check_restriction(decision, stage, report)["restored"])
        with self.assertRaises(ValueError):
            check_restriction(decision, dict(stage, locked=True), report)
        for bad in ([], rows+rows[:1], list(reversed(rows)), [[1, -1, -1, True, 0, 1, 3]],
                    [[2, -1, -1, 1, 0, 0, 3]], [[6, 64, 3, 0, 0, 1, 1]]):
            with self.assertRaises(ValueError):
                check_ranking(bad, menu)
        for mask in range(256):
            a, b = [rows[0][:], rows[1][:]]
            a[5] = (mask >> 2) & 1
            if mask & 8:
                b.pop()
            if mask & 16:
                b[0] = 7
            b[3:6] = [(mask >> k) & 1 for k in (5, 6, 7)]
            trial = restriction([a, b], mask & 1, mask & 2)
            self.assertEqual(trial["indices"], [1] if mask else [1, 2])
            first = next((v for i, v in enumerate((-1, -2, 3, 4, 5, -6, -7, -8)) if mask & 1 << i), 0)
            self.assertEqual(trial["blocked"][1], first)

    def test_reconstruct_every_attempt(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v22_projection import ProjectionLedger

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            learn = root/"learning"
            learn.mkdir()
            (root/"agent.toml").write_text("[planning]\nautonomous=true\n")
            session = dict(controller_tasks_version=1, frozen=False, common_action_version=56,
                           primitive_probe_version=1, response_operator_version=50, operator_monitor_version=1,
                           slot_probe_version=3, information_route_version=1, goal_batch_version=1,
                           recursive_discovery_version=7, family_audit_version=1)
            (learn/"backends.json").write_text('{"circuit_query":{}}')
            proof = self.proof()
            from tests.python.test_v22_task_prefix import Prefix
            sealed = Prefix(root).seal()
            obs, event = sealed.obs, sealed.event
            value = dict(locked=False, events=[], sample=None, tasks=proof)
            last = dict(command="c", stage="spatial", generation="B", sequence=1, before="a",
                        member_projection=value)

            def check(first, decision=None):
                (learn/"session.json").write_text(json.dumps(session))
                (learn/"execution.jsonl").write_text(json.dumps(first)+"\n"+json.dumps(last)+"\n")
                return ProjectionLedger(root, False).check(event, obs, dict(subject(""), supplements=[]), obs, True,
                                                           decision=decision,
                                                           review=dict(locked=False, changed=None),
                                                           candidates=[sealed.offer])

            first = dict(last, generation="A")
            row = check(first)
            self.assertEqual(row["tasks"], proof)
            self.assertEqual(row["previous_trials"][0]["tasks"], proof)
            self.assertEqual(row["task_prefix"]["confirmation"]["subject"], sealed.offer["subject"])
            session["controller_tasks_version"] = 2
            with self.assertRaisesRegex(ValueError, "missing pre-action ranking"):
                check(first)
            value["ranking"] = [[6, 1, 1, 0, 0, 0, 3, 0], [7, -1, -1, 0, 0, 0, 3, 0]]
            admission = dict(version=1, initial=dict(indices=[1], blocked=[-2, -2]), retry=None)
            decision = dict(adjacent_admission=admission,
                            candidates=[dict(action=dict(id=6, x=1, y=1), rank=[3, 0]),
                                        dict(action=dict(id=7), rank=[3, 0])],
                            adjacent_effect=dict(route=dict(commands=[[6, 1, 1]])))
            self.assertEqual(check(first, decision)["alternatives"]["consumed"], 1)
            with self.assertRaisesRegex(ValueError, "changed adjacent admission"):
                check(first, dict(decision, adjacent_admission=dict(admission, initial=dict(indices=[1], blocked=[0, 5]))))
            session["controller_tasks_version"] = 1
            with self.assertRaisesRegex(ValueError, "downgraded public ranking"):
                check(first, decision)
            del value["ranking"]
            # Mask the confirmation and adapt the blocked reason coherently.
            # Replaying just the admission truth table would accept this.
            hidden = deepcopy(first)
            task = hidden["member_projection"]["tasks"]
            task["facts"]["confirmation"] = False
            task["blocked"]["positions"] = 0
            with self.assertRaisesRegex(ValueError, "controller fact"):
                check(hidden)
            check(first)
            from scripts.v21_dispatch_contract import UNREAD
            probe = dict(version=1, before="a", unfinished=["fit"], input="public_legal_actions_and_binding",
                         reason="unfinished_endpoint_fit", unread=list(UNREAD))

            def isolated(**kwargs):
                return ProjectionLedger(root, False).check(event, obs, {}, obs, True, **kwargs)

            self.assertEqual(isolated(isolated=probe), dict(status="isolated", abandoned=2))
            with self.assertRaises(ValueError):
                isolated(isolated=probe, review=dict(locked=False, changed=None))
            (learn/"execution.jsonl").write_text("")
            self.assertEqual(isolated(isolated=probe), dict(status="isolated", abandoned=0))
            for candidate in (None, {}, dict(probe, before="b"), dict(probe, unfinished=[]), dict(probe, unread=[])):
                with self.assertRaises(ValueError):
                    isolated(isolated=candidate)
            with self.assertRaises(ValueError):
                check(dict(first, member_projection=dict(value, tasks=None)))
            with self.assertRaises(ValueError):
                isolated(isolated=probe)
            with self.assertRaises(ValueError):
                check(dict(first, member_projection=dict(value, locked=True)))
            for key in ("controller_tasks_version", "common_action_version", "goal_batch_version"):
                old, session[key] = session[key], 0
                with self.subTest(key=key), self.assertRaises(ValueError):
                    check(first)
                session[key] = old
            (learn/"backends.json").write_text("{}")
            with self.assertRaises(ValueError):
                check(first)
