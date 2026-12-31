"""Destructive checks for the external, opportunity-preserving growth review."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_growth_report as reader
from tests.python.test_v22_growth_evidence import trial, row


def example():
    first = trial(1,fallback=None,feedback=None)
    second = trial(6,1,values=[3,4],ports=[2,1],errors=[0,1],feedback=1,fallback=4)
    rows = [first,*[row(i) for i in range(2,6)],second]
    for i,r in enumerate(rows,1):
        r.update(action=[2,-1,-1],after_prefix=f"p{i+1}")
        if q := r.get("search_experiment"):
            q.update(counts=dict(waiting=0,attempted=2,failures=1,opportunities=0,aliases=0,masked=0),
                     status="proposal",implementations=len(q["ports"]),executed=2,net=1,reference=4,prior=4)
    return rows


class GrowthReport(TestCase):
    def test_prefix_uses_only_the_previous_confirmed_visual_preparation(self):
        votes = reader.extension("growth_votes")
        with TemporaryDirectory() as base:
            public = Path(base)/"game"/"public"
            (public/"learning").mkdir(parents=True)
            (public/"learning/session.json").write_text(json.dumps(dict(
                frozen=False, paid_check_version=1, source_route_version=1, visual_preparation_version=2)))
            rounds = votes.Removals(public)
            last = dict(event_id="e1")
            observation = dict(frame=[[[1]]])
            event = dict(event_id="e2", before_ref="e1", command_ref="c2")
            desc = dict(event="e2", before="e1", command="c2")
            decision = dict(task_arbitration={})
            proof = {"event": "e1"}
            rounds.visual = proof
            with patch("scripts.v14_public_validation.checked_visual_continuations",
                       return_value=["prepared"]) as verify, patch.object(rounds.service, "consume") as consume:
                with self.assertRaises(ValueError):
                    rounds.checked_round(desc, event, decision, {}, preceding=(dict(event_id="e0"), observation))
                consume.assert_not_called()
                rounds.checked_round(desc, event, decision, {}, preceding=(last, observation))
                verify.assert_called_once_with(decision,event,last,observation,proof,required=True,
                                               frontier_experiments=True)
                consume.assert_called_once_with(event, decision, {}, rounds.evidence, {"prepared"})
                self.assertIsNone(rounds.visual)
                # Even an otherwise identical observation cannot spend the same preparation again.
                rounds.checked_round(dict(event="e3",before="e2",command="c3"),
                                     dict(event_id="e3",before_ref="e2",command_ref="c3"),decision,{},
                                     preceding=(event,observation))
                self.assertIsNone(verify.call_args.args[4])

    def test_deletion_may_change_a_command_without_serving_the_proposal(self):
        votes = reader.extension("growth_votes")
        def case(q,a):
            return dict(question=q,action={"id":a})
        actual = case("endpoint",2)
        alternative = case("other",1)
        removed = dict(source="search_experiment",removed=[2],replay=dict(choice=alternative),
                       changed_candidates=True,changed_command=True,changed_question=True,late=alternative)
        row = dict(served=False,selected=[2,-1,-1],offered=[4,-1,-1],without=[1,-1,-1],
                   changed=True,changed_question=True)
        ballot = dict(choice=actual,source_replay=dict(actual=dict(choice=actual),contrasts=[removed]))
        detail = votes.deletion(ballot,row)
        self.assertEqual(detail["stage"],"changed_unserved")
        self.assertEqual(detail["without"],row["without"])
        self.assertEqual(detail["late"],row["without"])
        self.assertEqual(detail["positions"],[2])
        self.assertNotIn("outcome",detail)
        for field,changed in dict(selected=[1,-1,-1],without=[2,-1,-1],served=True,
                                  changed=False,changed_question=False).items():
            with self.assertRaises(ValueError):
                votes.deletion(ballot,dict(row,**{field:changed}))
        with self.assertRaises(ValueError):
            votes.deletion(dict(ballot,source_replay=dict(contrasts=[removed,removed])),row)
        self.assertIn("v22_growth_votes.py",reader.reader_identity(False)["sources"])

    def test_no_sealed_proposal_requires_no_extra_file_or_replay(self):
        votes = reader.extension("growth_votes")
        with TemporaryDirectory() as base:
            data = votes.Removals(Path(base),[{"step":1,"search_experiment":{"status":"shadow"}}])
            self.assertIsNone(data.consume({"step":1},{}))
            self.assertIsNone(data.stop)

    def test_unpaid_projected_continuation_cannot_authorize_a_deletion(self):
        votes = reader.extension("growth_votes")
        with TemporaryDirectory() as base:
            public = Path(base)/"game"/"public"
            (public/"learning").mkdir(parents=True)
            (public/"learning/session.json").write_text(
                '{"paid_check_version":1,"source_route_version":1,"frozen":false}')
            row = dict(step=1,event="e",search_experiment=dict(status="proposal"))
            review = votes.Removals(public,[row])
            self.assertIsNone(review.projected(row))
            self.assertEqual(review.stop["step"],1)
            self.assertEqual(review.consume(row,{})["stage"],"unknown")

    def test_paid_round_and_hypothetical_admission_have_separate_ledgers(self):
        from hashlib import sha256
        import json
        from scripts.v22_search_experiments import probe_for

        action = {"id":6,"x":0,"y":2}
        choice = dict(problem="p",command=[6,0,2],binding="b",trigger="failure")
        probe = probe_for("before",choice)
        q = probe["question"]
        supply = lambda k: dict(question=k,action=action,ready=True)
        winner = dict(action=action,question="a")
        observed = dict(seeds=["a"],propagated=[],reopened=[],priority=[],eligible=["a"],choice=winner)
        offers = [supply("a"),dict(supply(q),search_probe=probe)]
        first = dict(service_index=1,candidates=[supply("a"),supply("left")],round=1,ready=["a","left"],
                     served=["left"],choice=dict(action=action,question="left"))
        arb = dict(service_index=2,candidates=offers,round=1,ready=["a"],served=["a"],choice=winner,
                   ranking_ready=["a"],source_replay=dict(actual=observed))
        plan = dict(status="proposal",choice=choice,seal="bound",question=q)
        paid = dict(binding="b",offered=choice["command"],problem="p",status="proposal",trigger="failure",
                    seal="bound",ranked=False,served=False)

        def run(first=first,arb=arb,paid=paid,alter=False):
            rows = []
            for i,a in enumerate([first,arb],1):
                data = dict(command_id=str(i),task_arbitration=a,action=action)
                item = dict(step=i,command=str(i),event="e"+str(i),before="before",action=[6,0,2])
                if i==2:
                    item["search_experiment"] = paid
                    data["search_experiment"] = plan
                raw = json.dumps(data).encode()
                item["decision"] = sha256(raw).hexdigest()
                (target/(str(i)+".json")).write_bytes(raw + (b" " if alter else b""))
                rows.append(item)
            return reader.round_windows(rows,Path(tmp))

        def vote(arb,offers,seeds,active,tag,**kwargs):
            self.assertEqual(active, {"a"})
            self.assertEqual(tag, "actual")
            if q not in seeds:
                return observed
            self.assertTrue(kwargs["require_new_visit"])
            return dict(observed,eligible=sorted(seeds),choice=dict(winner,question=q))

        with TemporaryDirectory() as tmp, patch("scripts.v21_permutation_routes.replay",side_effect=vote):
            target = Path(tmp)/"decisions"
            target.mkdir()
            report = run()
            counts = report["counts"]
            self.assertEqual((counts["new_round"],counts["deferred"],counts["coincident"]), (1,1,1))
            self.assertEqual((counts["hypothetical_win"],counts.get("hypothetical_change",0)),(1,0))
            self.assertEqual(counts.get("served",0),0)
            self.assertEqual(report["windows"][0]["last"],2)
            self.assertIsNone(report["trials"][0]["hypothetical"]["outcome"])
            self.assertEqual((report["unique_questions"],report["unique_problems"]), (1,1))
            self.assertEqual(report["trials"][0]["offered"], [6,0,2])
            shadow = dict(arb, service_vote_version=1, ready=["a", q], served=["a", q])
            extra = dict(paid, companion=True, served=True)
            with patch.dict(plan, companion=True, authority=False, served=True, ranked=False, changed=False,
                            changed_question=False, selected=choice["command"], without=choice["command"]):
                billed = run(arb=shadow, paid=extra)
                self.assertEqual((billed["counts"]["companion"], billed["counts"]["served"],
                                  billed["counts"]["ranked"]), (1, 1, 0))
                self.assertIsNone(billed["trials"][0]["hypothetical"]["outcome"])
                with self.assertRaises(ValueError):
                    run(arb=shadow, paid=dict(extra, companion=False))
            opened = dict(observed,seeds=sorted(["a",q]),eligible=sorted(["a",q]))
            joined = dict(arb,ready=["a",q],served=["a",q],ranking_ready=opened["eligible"],
                          source_replay=dict(actual=opened))
            with patch("scripts.v21_permutation_routes.replay",return_value=opened) as votes:
                actual = run(arb=joined,paid=dict(paid,ranked=True,served=True))
                self.assertEqual(actual["counts"]["served"],1)
                self.assertEqual(votes.call_count,1)
                self.assertIsNone(actual["trials"][0]["hypothetical"])
                waiting = run(arb=dict(joined,served=["a"]),paid=dict(paid,ranked=True))
                self.assertEqual(waiting["counts"]["ranked_unserved"],1)
            phase = dict(question="phase",source="relation",reason="test_phase_response",action=action)
            extra = dict(arb,ready=["a","phase"],served=["a","phase"],phase_companion=phase)
            self.assertEqual(run(arb=extra)["counts"]["phase_companion"],1)
            for swap in [dict(first=dict(first,served=["a","left"])),dict(arb=dict(arb,round=2)),
                         dict(arb=dict(extra,phase_companion=None)),dict(arb=dict(extra,served=["a"])),
                         dict(arb=dict(extra,phase_companion=dict(phase,action={"id":1}))),
                         dict(paid=dict(paid,served=True)),dict(alter=True),
                         dict(arb=dict(arb,ranking_ready=["a",q])),
                         dict(paid=dict(paid,offered=[6,2,0]))]:
                with self.assertRaises(ValueError):
                    run(**swap)
            with patch("scripts.v21_permutation_routes.replay",side_effect=[observed,dict(observed,eligible=["a",q],choice=None)]):
                unknown = run()
                self.assertEqual(unknown["counts"]["hypothetical_unknown"],1)
                self.assertIsNone(unknown["trials"][0]["hypothetical"]["changed"])

    def test_cluster_and_removing_a_game(self):
        self.assertIsNone(reader.interval({})["mean"])
        self.assertIsNone(reader.interval({"a":.5})["interval95"])
        x = reader.interval({"b":-1,"a":1,"c":None},repeats=500)
        self.assertEqual(x["mean"],0)
        self.assertEqual(x["missing"],["c"])
        self.assertEqual(x["without_largest"],-1)
        self.assertIsNone(x["stable_gain"])
        self.assertEqual(x,reader.interval({"a":1,"c":None,"b":-1},repeats=500))

    def test_no_forecast_is_not_an_error_or_a_success(self):
        r = reader.score({},"original")
        self.assertEqual(r["eligible"],0)
        self.assertIsNone(r["difference"])
        delta = reader.score(dict(single_answer=7,original_regressed=2,original_improved=1,
                                  original_lost_correct=1,original_added_correct=3),"original")
        self.assertEqual((delta["net"],delta["common_net"]),(1,-1))
        with self.assertRaises(ValueError):
            reader.score(dict(single_answer=1),"unchanged")

    def test_full_command_observation_and_prior_attempt_boundaries(self):
        a = dict(earlier=0,prefixes=[reader.step_of(x) for x in example()])
        a["prefixes"][1]["action"] = [6,8,9]
        b = deepcopy(a)
        self.assertEqual(reader.align(a,b)["matched"],6)
        for key, value in (("prefix","shift"),("action",[6,9,8]),("after_prefix","different")):
            c = deepcopy(a)
            c["prefixes"][1][key] = value
            paired = reader.align(c,b)
            self.assertEqual((paired["matched"],paired["stop"]),(1,key))
        self.assertEqual(reader.align(a,dict(b,earlier=1))["matched"],0)
        b["prefixes"].pop()
        self.assertEqual(reader.align(a,b)["stop"],"end")
        b["prefixes"][1]["step"] = 3
        with self.assertRaises(ValueError):
            reader.align(a,b)

    def test_control_differences_use_only_the_observable_prefix(self):
        a = reader.analyze(example(),"g","public")
        a["at"] = [dict(used=1,restricted=0,served=0,independent=0,correct=0,local_chains=0,added_ns=7)
                   for _ in a["prefixes"]]
        b = deepcopy(a)
        b["prefixes"][2]["action"] = [6,0,0]
        b["at"][0]["used"] = 0
        b["at"][-1]["local_chains"] = 1
        matched = reader.compare([a],[b])
        self.assertEqual(matched["paired_actions"],2)
        self.assertEqual(matched["estimates"]["used"]["mean"],.5)
        self.assertEqual(matched["estimates"]["local_chains"]["mean"],0)
        self.assertIsNone(matched["control_gain"])
        b["at"].pop()
        with self.assertRaisesRegex(ValueError,"paired opportunity"):
            reader.compare([a],[b])

    def test_distinct_requests_and_all_occurrences_including_a_tail(self):
        x = reader.analyze(example(),"g","public",2)
        self.assertEqual((x["selected"],x["charged"]),(6,8))
        self.assertEqual(len(x["demands"]),1)
        self.assertEqual([e["at"]["step"] for e in x["demands"][0]["history"]],[1,6])
        self.assertEqual(x["single"]["original"]["net"],1)
        self.assertEqual(x["first_port"]["original"]["net"],2)
        self.assertTrue(x["by_issued_action"][-1]["tail"])
        self.assertEqual(x["served"]["counts"]["same_problem_improved"],1)
        totals = reader.pool([x])
        self.assertEqual(totals["counts"]["local_chains"],1)
        self.assertEqual(totals["directions"],{"failure":1})
        self.assertEqual(totals["service"]["counts"]["same_problem_compared"],1)
        self.assertEqual(totals["service"]["by_previous_trigger"]["failure"]["first_value_changed"],1)
        self.assertEqual(totals["service"]["by_issued_action"]["2"]["actions"],6)
        self.assertEqual(reader.decisions(totals)["missing_directions"],["opportunity"])
        self.assertIsNone(totals["closure_rate"])
        with self.assertRaises(ValueError):
            reader.pool([x,x])
        with self.assertRaises(ValueError):
            reader.compare([x],[dict(x,game="b")])

    def test_a_problem_can_be_reused_in_both_directions_without_double_credit(self):
        rows = example()
        for q in (rows[0]["search_experiment"],rows[-1]["search_experiment"]):
            q["trigger"] = "opportunity"
            q["candidates"][0]["trigger"] = "opportunity"
        for i, fallback in ((7,3),(8,4),(9,4)):
            r = trial(i,i-1,feedback=int(fallback==4),fallback=fallback)
            r.update(action=[2,-1,-1],after_prefix=f"p{i+1}")
            r["search_experiment"].update(counts=rows[0]["search_experiment"]["counts"],status="proposal",
                                          implementations=1,executed=2,net=1,reference=4,prior=4)
            rows.append(r)
        report = reader.analyze(rows,"g","public")
        totals = reader.pool([report])
        self.assertEqual(totals["counts"]["local_chains"],1)
        self.assertEqual(totals["directions"],{"opportunity":1})
        self.assertEqual(totals["problem_directions"],{"opportunity":1,"failure":1})
        self.assertEqual([r["reuse"]["issue"]["step"] for r in report["by_problem_direction"]],[6,8])
        self.assertEqual(reader.decisions(totals)["missing_directions"],[])
        for r in rows[-2:]:
            r["search_experiment"]["changed"] = True
        reduced = reader.pool([reader.analyze(rows,"g","public")])
        self.assertEqual(reader.decisions(reduced)["missing_directions"],["failure"])

    def test_group_projection_preserves_service_windows_for_pooling(self):
        games = ["g"+str(i) for i in range(25)]
        statuses = {g:g+"stamp" for g in games}
        basis = dict(reader.analyze(example(),"g","public"),at=[],peak={})
        def case(path, seal, game):
            return dict(basis,game=game,status=statuses[game])
        with TemporaryDirectory() as d, patch.object(reader,"collection",
                return_value=(statuses,dict(actual=150,selected=150))), patch.object(reader,"group_case",case):
            totals = reader.pool(reader.group(None,dict(games=games),games,Path(d)/"reports"))
        self.assertEqual(totals["service"]["counts"]["proposals"],50)
        self.assertEqual(totals["service"]["by_previous_trigger"]["failure"]["first_value_changed"],25)
        self.assertEqual(totals["problem_directions"],{"failure":25})

    def test_bound_shadow_is_neither_proposal_nor_unserved_experiment(self):
        rows = example()[:1]
        q = rows[0]["search_experiment"]
        q.update(status="shadow", served=False, ranked=False, result="not_issued", net=None, feedback=None,
                 separation=None, retained=None, withdrawn=None, actual=[], errors=[])
        report = reader.analyze(rows,"g","public")
        counts = report["served"]["counts"]
        self.assertEqual((counts["bound"], counts["shadow"]), (1, 1))
        for name in ("proposals", "served", "independent", "not_served"):
            self.assertEqual(counts.get(name,0),0)
        for field in ("ranked","changed","changed_question","served"):
            altered = deepcopy(rows)
            altered[0]["search_experiment"][field] = True
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,"shadow"):
                reader.action_windows(altered)

    def test_initial_success_cannot_claim_a_retention_delta(self):
        rows = example()
        windows = reader.action_windows(rows)
        first, last = [r["counts"] for r in windows]
        self.assertEqual(first["same_problem_unavailable"],1)
        self.assertEqual(first["same_problem_compared"],0)
        self.assertEqual(first["without_retention_added_correct"],0)
        self.assertEqual(last["same_problem_compared"],1)
        self.assertEqual(last["first_value_changed"],1)
        self.assertEqual(last["same_problem_improved"],1)
        self.assertEqual(windows[1]["by_previous_trigger"]["failure"]["same_problem_improved"],1)
        q = rows[-1]["search_experiment"]
        q.update(fallback=3, feedback=0)
        again = reader.action_windows(rows)[-1]["counts"]
        self.assertEqual((again["same_problem_both_right"],again["first_value_changed"]), (1,0))
        for change in (dict(previous=None),dict(fallback=None,feedback=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reader.action_windows(rows[:-1]+[dict(rows[-1],search_experiment=dict(q, **change))])

    def test_origin_of_a_paid_recovery_survives_window_and_trigger_change(self):
        rows = example()
        first, last = (r["search_experiment"] for r in (rows[0],rows[-1]))
        first.update(trigger="opportunity", values=[4,3], ports=[1,2], errors=[1,0],
                     result="refuted",withdrawn="b1",retained=2,net=0)
        first["candidates"][0]["trigger"]="opportunity"
        last["previous"].update(status="retained",retired="b1",port=2)
        a, b = reader.action_windows(rows)
        self.assertEqual(a["by_trigger"]["opportunity"]["withdrawn"],1)
        self.assertEqual(b["by_trigger"]["failure"]["after_withdrawal_correct"],1)
        self.assertEqual(b["by_previous_trigger"]["opportunity"]["after_withdrawal_correct"],1)
        self.assertEqual(b["by_previous_trigger"]["opportunity"]["reused_retained_port"],1)
        self.assertEqual(b["counts"]["reproved"],0)
        last["sources"]=[]
        with self.assertRaisesRegex(ValueError,"reuse"):
            reader.action_windows(rows)

    def test_missing_or_swapped_answer_cannot_pay(self):
        for changes in (dict(errors=[0,0]),dict(actual=[]),dict(reference=3),dict(feedback=0),
                        dict(sites=[2,2],actual=[3,3]),dict(origins=["g6"])):
            rows = example()
            rows[-1]["search_experiment"].update(changes)
            with self.assertRaises(ValueError):
                reader.analyze(rows,"g","public")
        rows = example()
        rows[-1]["search_experiment"]["confirmation"]="g1"
        counts = reader.analyze(rows,"g","public")["served"]["counts"]
        self.assertEqual((counts["independent"],counts["duplicate_confirmation"]),(1,1))

    def test_member_hit_does_not_pay_a_wrong_group(self):
        rows = example()
        q = rows[0]["search_experiment"]
        q.update(actual=[3,9],sites=[1,2],errors=[1],peers=dict(original=2,unchanged=2,latest=1),
                 result="refuted",withdrawn=q["binding"],retained=None,net=1)
        result = reader.analyze(rows[:1],"g","public")
        self.assertEqual(result["served"]["paid_accuracy"],0)
        self.assertEqual(result["single"]["original"]["net"],0)
        self.assertEqual(result["single"]["original"]["counts"]["both_wrong"],1)

    def test_edited_first_step_or_five_step_record(self):
        report = reader.analyze(example(),"g","public")
        receipt = dict(growth=report["growth"],unified_search=report["search"],
                       search_experiment=report["experiments"],windows=[dict(growth=w) for w in report["windows"]])
        reader.verify_summary(report,receipt)
        for key in receipt:
            altered = deepcopy(receipt)
            if key == "windows":
                altered[key].pop()
            else:
                altered[key]["different"] = True
            with self.assertRaises(ValueError):
                reader.verify_summary(report,altered)

    def test_registration_and_comparison_must_match(self):
        launch = dict(unified_search_mode="full",search_experiment_mode="full",budget=50)
        mode = "no_failure"
        study = dict(control=mode,registration="stamp",formal=False)
        identity = dict(registration="stamp",controls={mode:"checksum"},last=100)
        record = dict(complete=True,stage="comparison",started_ns=120,ended_ns=202,manifest="hash",research=study)
        manifest = dict(stage="public50",research=study,launch=dict(launch,unified_search_mode=mode,
                                                                  search_experiment_mode=mode))
        def load(r,m):
            with patch.object(reader.chain,"read",side_effect=[("checksum",r),("hash",m)]):
                return reader.control_seal(Path("."),mode,identity,launch)
        self.assertEqual(load(record,manifest),manifest["launch"])
        for changed in (dict(started_ns=90),dict(stage="public50"),dict(complete=False),
                        dict(research=dict(study,formal=True))):
            with self.assertRaises(ValueError):
                load(dict(record,**changed),manifest)
        with self.assertRaises(ValueError):
            load(record,dict(manifest,launch=dict(manifest["launch"],budget=49)))

    def test_value_gaps_are_part_of_the_external_reader_and_preserve_unknown(self):
        totals = reader.pool([reader.analyze(example(),"g","public")])
        self.assertEqual(totals["valuation"]["states"],{"not_reviewed":1})
        self.assertIn("v22_value_continuity.py",reader.reader_identity(False)["sources"])
        with patch.object(reader,"file_digest",side_effect=lambda p:
                "0"*64 if p.name=="v22_value_continuity.py" else reader.sha256(p.read_bytes()).hexdigest()):
            with self.assertRaisesRegex(ValueError,"uncommitted growth reader"):
                reader.reader_identity(True)

    def test_reader_identity_records_both_sources_and_rejects_mutation(self):
        actual = reader.reader_identity(False)
        self.assertEqual(actual["verifier_root"], str(reader.cap.ROOT))
        self.assertEqual(actual["reader_build"], actual["verifier_build"])
        with patch.object(reader,"file_digest",return_value="0"*64):
            with self.assertRaisesRegex(ValueError,"uncommitted growth reader"):
                reader.reader_identity(True)

    def test_diagnostic_cannot_modify_source_or_claim_comparison(self):
        with TemporaryDirectory() as root:
            p = Path(root)
            options = dict(run=None,diagnostic=p,stage=None,controls=False,output=p/"altered")
            with self.assertRaises(ValueError):
                reader.run(Namespace(**options))
            self.assertFalse(options["output"].exists())
            with self.assertRaises(ValueError):
                reader.run(Namespace(**dict(options,controls=True)))


class RetentionBound(TestCase):
    """Exhaustively choose or skip one specific problem at each public step."""

    def test_free_service_agrees_with_every_subsequence(self):
        from itertools import product
        from tests.bench.v22_retention_bounds import Options, advance

        # A bit represents one distinct address. Include no fit, a mixed
        # outcome, tied correct alternatives, a new lower address and a gap.
        cases = [(0, 0), (2, 0), (2, 2), (3, 2), (5, 1), (5, 4), (7, 6), (7, 0)]
        for seq in product(cases, repeat=4):
            agenda = {(None, None)}
            state = Options()
            for i, (available, right) in enumerate(seq):
                cause = "failure" if i % 2 else "opportunity"
                next_states = set(agenda)
                cases_now = set()
                ports = [p for p in range(3) if available & (1 << p)]
                for origin, saved in agenda:
                    if not ports:
                        continue
                    ranked = list(ports)
                    if saved in ranked:
                        ranked.remove(saved)
                        ranked.insert(0, saved)
                    accurate = [p for p in ranked if right & (1 << p)]
                    first_ok = ranked[0] in accurate
                    default_ok = ports[0] in accurate
                    if origin == "refuted" and first_ok:
                        cases_now.add("recovered")
                    if first_ok and not default_ok:
                        cases_now.add("improved")
                        if origin != "refuted":
                            cases_now.add("from_"+origin)
                    if default_ok and not first_ok:
                        cases_now.add("regressed")
                    next_states.add((cause if first_ok else "refuted", next(iter(accurate), None)))
                outcome = advance(state, available, right, cause)
                self.assertEqual(set(outcome), cases_now)
                agenda = next_states
                state_keys = {("refuted", None)} if state.empty else set()
                for label in ("refuted", "failure", "opportunity"):
                    for p in range(3):
                        if getattr(state, label) & (1 << p):
                            state_keys.add((label, p))
                self.assertEqual(state_keys, agenda-{(None, None)})

    def test_different_histories_cannot_borrow_feedback(self):
        from tests.bench.v22_retention_bounds import Options, advance

        old = Options()
        self.assertEqual(advance(old, 4, 4, "failure"), [])
        self.assertEqual(set(advance(old, 5, 4, "opportunity")), {"improved", "from_failure"})
        self.assertEqual(advance(Options(), 5, 4, "opportunity"), [])
        with self.assertRaises(ValueError):
            advance(old, 1, 2, "opportunity")

    def test_click_and_non_click_sources_are_not_interchangeable(self):
        from collections import Counter
        import numpy as np
        from tests.bench.v22_retention_bounds import ink_bits, Segment, opportunity_counts
        from tests.bench.v22_retention_recheck import Audit

        frame = bytes([0, 2, 2, 1] + [0]*4092)
        click = [6, 1, 0]
        self.assertEqual(ink_bits(frame, click)[2], 1 + 4 + 8)
        self.assertEqual(ink_bits(frame, [1, -1, -1])[2], 4 + 8)
        segment = Segment(1)
        other = Audit(1, np.frombuffer(frame, np.uint8))
        counts = Counter()
        # Two cells initially have equal histories. A later edit splits
        # them. A newly visible address is not a previous authorization.
        for step, (c, values) in enumerate(((click, [2, 1, 1, 2]), ([2, -1, -1], [0, 2, 2, 1]),
                                           (click, [2, 1, 2, 0]), ([2, -1, -1], [0, 2, 2, 1]),
                                           ([6, 2, 0], [2, 2, 1, 0])), 1):
            after = bytes(values + [0]*4092)
            before = np.frombuffer(frame, np.uint8)
            measured = np.frombuffer(after, np.uint8)
            one, changes = opportunity_counts(segment, frame, c, step, after)
            two, independent = other.compute(c, before, [measured], step, counts, set(), [])
            self.assertEqual(dict(one), two)
            self.assertEqual(len(changes), len(independent))
            if step == 1:
                self.assertIn((2, 3), segment.groups.values())
            if step == 3:
                self.assertNotIn((2, 3), segment.groups.values())
            frame = after
        self.assertGreater(counts["distinct_joins"], 0)
