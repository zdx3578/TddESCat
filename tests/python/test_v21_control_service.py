"""Finite public arrays and bookkeeping only. No original or simulated game outcomes."""
import copy
import unittest

from scripts.v14_control_qualification import checked_control_ranking, retire_object_controls
from scripts.v19_action_coverage import control_opportunities
from scripts.v19_control_lineages import control_report, control_step
from scripts.v21_control_service import MEASURE, REVISIT
from tests.bench.v14_computation_process import canonical, digest, response_context


def packet(x, tone=4):
    frame = [[0]*8 for _ in range(6)]
    frame[1][x] = 1
    frame[4][4] = tone
    return dict(game_id="g", guid="s", levels_completed=0, available_actions=[1, 2],
                state="NOT_FINISHED", full_reset=False, frame=[frame])


def service_fixture(revisit=False, *, frozen=None):
    action = dict(id=2)
    records = {}
    for ref, before, seq, key, x in [("left", "old", 1, 1, 0), ("move", "left", 2, 2, 1),
                                     ("start", "move", 3, 1, 2), ("grant", "next", 6, 2, 3),
                                     ("encounter", "grant", 7, 1, 2)]:
        records[ref] = (dict(event_id=ref, before_ref=before, action=dict(id=key), sequence=seq,
                             completion="confirmed"), packet(x))
    before, reason = ("encounter", REVISIT) if revisit else ("start", MEASURE)
    prior = records[before][1]
    context = dict(game_id="g", guid="s", previous=[1, -1, -1], scene=response_context(prior), history=None)
    field = dict(box=dict(x=4, y=4, width=1, height=1), background=0, scale=1)
    signal = dict(width=1, height=1, mask=1, pigment=4)
    target = dict(binding=dict(point=[2, 1], orientation=1), role=[[0, 0, 1]], orientations=[],
                  destination=[3, 1], orientation=None, signal=dict(field=field, expected=dict(signal, mask="1")))
    d = dict(owner="spatial", action=action, context=context, target=target, ports=[])
    scope = digest(d)
    subject = [reason, [3, 1]]
    origin = dict(id=2, reason=reason, role=[2, 1], destination=[3, 1], frontier=[3, 1],
                  reads=["left", "move"], expected=signal)
    marker = dict(version=1, origin=origin, definition=d, witness="grant" if revisit else "move")
    claim = dict(mode="adopt" if revisit else "validate", scope=scope, grant="permission" if revisit else None)
    p = dict(action=action, subject=subject, source="spatial", reason=reason, control=revisit, ready=True,
             question=canonical(["spatial", [subject, scope]]), spatial_service=marker, control_use=claim)
    reads = sorted({"left", "move", marker["witness"]})
    permission = "permission"
    if frozen is not None:
        p, reads = frozen["choice"], frozen["reads"]
        permission = p["control_use"]["grant"]
    registry = {}
    if revisit:
        registry[scope] = dict(grant=dict(id=permission, event="grant", sequence=6), definition=copy.deepcopy(d),
                               withdrawn=False, verified=True, control_training=["left", "move"])
    event = dict(event_id="answer", before_ref=before, completion="confirmed", action=action,
                 sequence=records[before][0]["sequence"]+1)
    arbitration = dict(candidates=[p], choice=p, ready=[p["question"]], retired_controls=[])
    return dict(decision=dict(task_arbitration=arbitration), check=dict(action=action), prediction=dict(event_reads=reads),
                event=event, prior=prior, receipt=records.__getitem__, registry=registry)


class SpatialService(unittest.TestCase):
    def test_displacement_is_only_validation_until_exact_grant(self):
        for active in (False, True):
            material = service_fixture(active)
            ranking = checked_control_ranking(**material)
            self.assertEqual(len(ranking["available"]), int(active))
            self.assertEqual(ranking["selected"]["control_use"]["mode"], "adopt" if active else "validate")

    def test_incomplete_or_different_source_rejected(self):
        def unsupported_phase(response):
            response["frame"].insert(0, packet(5)["frame"][0])

        for damage in (lambda f: f["receipt"]("move")[0].update(sequence=4),
                       lambda f: f["receipt"]("move")[0].update(completion="pending"),
                       lambda f: f["receipt"]("left")[0].update(sequence=2),
                       lambda f: f["receipt"]("left")[0].update(action=dict(id=7)),
                       lambda f: f["receipt"]("move")[0].update(action=dict(id=1)),
                       lambda f: f["receipt"]("move")[1].update(guid="other"),
                       lambda f: unsupported_phase(f["receipt"]("move")[1]),
                       lambda f: f["receipt"]("move")[1].update(**packet(1, 2)),
                       lambda f: f["receipt"]("left")[1]["frame"][0][1].__setitem__(1, 2),
                       lambda f: f["prediction"]["event_reads"].remove("left"),
                       lambda f: f["decision"]["task_arbitration"]["candidates"].append(
                           f["decision"]["task_arbitration"]["choice"])):
            fixture = service_fixture()
            damage(fixture)
            with self.assertRaises(ValueError):
                checked_control_ranking(**fixture)

    def test_grant_and_all_preconditions_rechecked_before_dispatch(self):
        for damage in (lambda f: f["prior"].update(guid="other"),
                       lambda f: f["prior"].update(**packet(3)),
                       lambda f: f["receipt"]("encounter")[0].update(action=dict(id=2)),
                       lambda f: next(iter(f["registry"].values())).update(withdrawn=True),
                       lambda f: next(iter(f["registry"].values())).update(control_training=["left"]),
                       lambda f: f["prediction"]["event_reads"].remove("grant"),
                       lambda f: f["decision"]["task_arbitration"]["choice"]["spatial_service"].update(witness="move"),
                       lambda f: f["decision"]["task_arbitration"]["choice"]["control_use"].update(grant="unknown"),
                       lambda f: f["decision"]["task_arbitration"]["choice"].pop("spatial_service")):
            fixture = service_fixture(True)
            damage(fixture)
            with self.assertRaises(ValueError):
                checked_control_ranking(**fixture)


class ReencounterAccounting(unittest.TestCase):
    def setUp(self):
        self.issued = dict(issued="permission", question="original", grant=None, status="supported", verified=True,
                           controlled=False, outside=True, conflict=False, selected=True, owner="spatial",
                           group="a", scope="x", action=dict(id=1), withdrawn=None, ports={})
        self.use = dict(self.issued, issued=None, question="chosen", grant="permission", grant_event="issue",
                        group="b", controlled=True)
        self.issue = dict(event="issue", control_evidence=dict(roles=[], controls=[self.issued], withdrawals=[]))
        self.grants = {"permission": dict(step=1, group="a", scope="x")}

    def step(self, ref, *, selected=False, ready=True, paid=False):
        proposal = dict(action=dict(id=1), question="chosen", source="spatial", control=True, ready=ready,
                        control_use=dict(scope="x", mode="adopt", grant="permission"))
        decision = dict(task_arbitration=dict(choice=proposal if selected else dict(question="other"),
                        candidates=[proposal, dict(proposal, question="alias")]))
        ranking = dict(available=[dict(question="chosen", grant="permission")] if ready else [])
        evidence = control_step(dict(event_id=ref, action=dict(id=1)), decision, {}, {}, [], ranking=ranking)
        if paid:
            evidence["controls"].append(dict(self.use, selected=selected, controlled=selected))
        return dict(event=ref, control_evidence=evidence)

    def test_aliases_and_passive_settlement_cannot_create_an_adoption(self):
        self.assertEqual(control_report([self.issue])["grants_without_reencounter"], 1)
        rows = [self.issue, self.step("busy", ready=False), self.step("defer"), self.step("read", paid=True),
                self.step("use", selected=True, paid=True)]
        result = control_report(rows)
        self.assertEqual((result["active_reencounters"], result["ready_reencounters"], result["confirmed_reencounters"],
                          result["selected_adoptions"], result["independently_supported"]), (4, 3, 2, 1, 1))
        self.assertEqual(result["grants_without_reencounter"], 0)
        self.assertEqual(result["eligible_reencounters"], 3)
        self.assertTrue(all(o["questions"] == ["chosen", "alias"] for o in result["opportunities"]))
        offers = [dict(o, step=i) for i, o in enumerate(result["opportunities"], 2)]
        inactive = dict(step=6, scope="x", grant=None, selected=False, ready=False)
        counts = control_opportunities([*offers, offers[-1], inactive], self.grants, result)
        self.assertEqual((counts["revisits"], counts["ready_grants"], counts["selections"],
                          counts["inactive_scope_matches"]), (4, 3, 1, 1))

    def test_independent_recheck_and_readable_result_required(self):
        row = self.step("use", selected=True, paid=True)
        outcome = row["control_evidence"]["controls"][0]
        opportunity = row["control_evidence"]["opportunities"][0]
        opportunity["eligible_questions"] = ["alias"]
        self.assertEqual(control_report([self.issue, row])["independently_supported"], 0)
        opportunity["eligible_questions"] = ["chosen"]
        outcome["status"] = "unread"
        self.assertEqual(control_report([self.issue, row])["unread_adoptions"], 1)
        outcome.update(status="refuted", withdrawn="permission")
        report = control_report([self.issue, row])
        self.assertEqual(report["independently_refuted"], 1)
        self.assertEqual(report["independently_supported"], 0)

    def test_retained_path_and_last_retirement(self):
        owner = dict(grant=dict(id="permission"), withdrawn=False, object_paths=[{"r1"}, {"r2"}])
        def withdraw(ref):
            return retire_object_controls({"x": owner}, dict(revisions=[dict(withdrawals=[dict(consumer=ref)])]))
        self.assertEqual(withdraw("r1"), [])
        self.assertFalse(owner["withdrawn"])
        retirement = withdraw("r2")
        self.assertTrue(owner["withdrawn"])
        self.assertEqual(withdraw("r2"), [])
        row = self.step("loss", selected=True, paid=True)
        row["control_evidence"]["object_retirements"] = retirement
        report = control_report([self.issue, row])
        self.assertEqual(report["withdrawals"][0]["lost"], ["r2"])
        with self.assertRaises(ValueError):
            control_report([self.issue, row, self.step("after")])
        self.grants["permission"]["retired_step"] = 2
        with self.assertRaises(ValueError):
            control_opportunities([dict(step=3, grant="permission", scope="x")], self.grants, None)

    def test_missing_permission_or_settlement_cannot_count(self):
        for rows in ([self.step("before")], [self.issue, self.step("unpaid", selected=True)],
                     [self.issue, self.step("once"), self.step("once")],
                     [self.issue, self.step("blocked", selected=True, ready=False, paid=True)]):
            with self.assertRaises(ValueError):
                control_report(rows)
