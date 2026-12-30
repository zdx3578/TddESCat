"""用故意错序、断链和偷换回答破坏跨阶段收据。"""

from copy import deepcopy
from unittest import TestCase

from scripts.v22_operational import digest
from scripts.v22_paid_chain import aggregate_clients, payment_evidence, inspect_rows


def chain_fixture(raw=None, *, correction=False):
    rows = []
    for i in range(1, 6 if correction else 5):
        ref, before = f"e{i}", f"e{i-1}"
        cmd = [1, -1, -1]
        event = dict(event_id=ref, before_ref=before, sequence=i, action=dict(id=1))
        amount = [0, int(i == 3), int(i == 4)]
        calls = [dict(id=f"{k}-{i}", reader=k, status="supported") for k in ("joint", "relative")]
        uses = [dict(use=call["id"], status="supported") for call in calls]
        change = i == 3
        effect = digest([[1], 0, 0, 1])
        part = dict(id=effect, status="known", sites=[1], prior=0, value=1,
                    projection=dict(value=1), causes=["reader"] if i > 1 else [])
        read = dict(seal=f"read-{i}", before=before, command=cmd, rows=[part], extent=[1, 1], phases=[])
        result = dict(event=ref, source=read["seal"], status="settled", uses=[dict(id="reader", phase=0, expected=1, actual=1, members=[[0,0]])])
        plan = dict(before=before, command=cmd, seal=f"finite-{i}", edits=[[[1, 1]], []],
                    proof=dict(definition="d", question="q", program=dict(roots=[1,2,3])), plan=dict(needed=[1,1]))
        cap = dict(seal=plan["seal"], definition="d", before=before, event=ref, status="settled",
                   values=dict(totals=amount), uses=calls)
        turn = dict(event=ref, selected=cmd, before=before, served=change, changed=change,
                    without=[2,-1,-1], kind="experiment" if change else None)
        proposal = dict(effect=dict(id=effect, phase=0, members=[[0,0]], prior=0, value=1), kind="experiment",
                        proof="s", scope="scope", command=cmd, plan=None)
        route = dict(turn, offer=proposal if change else None, question="q3")
        methods = dict(version=2, before=before, command=cmd, clients=aggregate_clients(read, route, plan), seal=f"method-{i}", reads=[],
                       calls=[])
        pay = dict(seal=methods["seal"], group=f"group-{i}", event=ref, repairs=[], uses=[], publications=[])
        if i == 1:
            pay["publications"] = [dict(id="method", status="published", generation=1, parent=None, support=["e0"])]
        if i == 3:
            pay["repairs"] = [dict(id="program", purpose="aggregate", method="method", generation=1,
                                     events=["e2","e3"], members=[2], scope="s", ports=[1], new_role=True)]
        if i == 4:
            call = dict(id="program", method="method", generation=1, purpose="aggregate", members=[2], expected=0)
            methods["calls"] = [call]
            methods["reads"] = ["e2", "e3"]
            pay["uses"] = [dict(call, status="supported", actual=0)]
        if correction and i == 3:
            pay["repairs"][0].update(definition="d1", origin="generated", program=["slot", 1])
        if correction and i == 4:
            call.update(expected=1, inputs=[1, 4])
            pay["uses"][0].update(expected=1, status="refuted")
            pay["withdrawn"] = [dict(cause="refutation", id="program", members=[2], closed=True)]
            failure = dict(program=["slot", 1], ports=[1], parent="d1", expected=1, event="e4")
            pay["repairs"] = [dict(id="local", origin="correction", method=None, parent="method", generation=0,
                                   purpose="aggregate", scope="s2", ports=[1, 3], members=[2], events=["e2", "e3", "e4"],
                                   groups=["group-2", "group-3", "group-4"], failure=failure, new_role=False)]
        if i == 5:
            call = dict(id="local", method=None, generation=0, purpose="aggregate", members=[2],
                        inputs=[1, 4, 8], expected=0)
            methods["calls"] = [call]
            pay["uses"] = [dict(call, actual=0, status="supported")]
        decision = dict(generated_methods=methods, generated_reads=read, generated_route=route, capability=plan)
        check = dict(generated_methods=pay, generated_reads=result, generated_route=dict(turn, question="q3"),
                     capability=cap, scoped_settlement=dict(applications=uses))
        row = dict(step=i, event=ref, before=before, action=cmd, prefix=f"p{i}", command=f"cmd{i}", decision=f"d{i}",
                   boundary="continuous", generated_route=turn, generated_methods={},
                   generated_reads=dict(seal=read["seal"], event=ref, before=before),
                   capability=dict(definition="d", uses=calls, outcomes=amount, status="settled", changed=True))
        if raw is not None:
            raw[i] = (event, decision, check)
        row["paid_chain"] = payment_evidence(event, decision, check, row)
        rows.append(row)
    return rows


class PaidChain(TestCase):
    def test_later_method_call_requires_all_four_original_receipts(self):
        rows = chain_fixture()
        result = inspect_rows(rows)
        self.assertEqual(result["counts"]["method_closure"], 1)
        self.assertEqual(result["example"]["repair"]["events"], ["e2", "e3"])
        self.assertTrue(all(result["destructive"].values()))
        for key in ("capability", "generated_reads", "generated_route", "generated_methods", "action", "before"):
            modified = deepcopy(rows)
            modified[2][key] = None
            self.assertRaises(ValueError, inspect_rows, modified)
        self.assertRaises(ValueError, inspect_rows, rows[:-1]+rows[1:2])

    def test_continue_uses_the_remaining_guards_in_the_paid_aggregate(self):
        from scripts.v22_method_clients import clients, client_seal

        raw = {}
        rows = chain_fixture(raw)
        event, decision, check = raw[4]
        route = decision["generated_route"]
        read, plan = decision["generated_reads"], decision["capability"]
        read["extent"] = [2, 3]
        guard = dict(holds=[[0, 0, 0], [1, 1, 3]], protected=[[1, 1, 3]])
        route.update(served=True, offer=dict(kind="continue", plan=guard))
        picture = [[0, 2, 3], [1, 3, 4]]

        def original_clients():
            return client_seal(*clients(decision, read["before"], read["command"], picture))

        seal = original_clients()
        decision["generated_methods"]["clients"] = seal
        self.assertEqual(payment_evidence(event, decision, check, rows[3])["clients"], seal)
        for replacement in ([], guard["holds"], [[0, 1, 3]], [[1, 1, 4]]):
            changed = deepcopy(decision)
            changed["generated_route"]["offer"]["plan"]["protected"] = replacement
            with self.assertRaisesRegex(ValueError, "independent aggregate"):
                payment_evidence(event, changed, check, rows[3])
        # A malformed coordinate can flatten to a real protected site.
        guard["protected"] = [[4, 0, 3]]
        with self.assertRaises(ValueError):
            aggregate_clients(read, route, plan)
        guard["protected"] = [[1, 1, 3]]
        route["offer"]["kind"] = "prepare"
        self.assertEqual(aggregate_clients(read, route, plan), original_clients())
        self.assertNotEqual(aggregate_clients(read, route, plan), seal)
        route["offer"]["kind"] = "continue"
        route["served"] = False
        ignored = aggregate_clients(read, route, plan)
        self.assertEqual(ignored, original_clients())
        route["served"] = True
        del guard["protected"]
        self.assertEqual(aggregate_clients(read, route, plan), ignored)

    def test_missing_proof_is_not_a_measured_zero(self):
        rows = chain_fixture()
        self.assertEqual(inspect_rows(rows[:-1])["status"], "no_later_use")
        for item in rows:
            item.pop("paid_chain")
        self.assertEqual(inspect_rows(rows)["status"], "unverified")

    def test_raw_link_ablation_rechecks_paid_decision_and_both_callers(self):
        from scripts.v22_paid_challenge import challenge
        raw = {}
        rows = chain_fixture(raw)
        witness = inspect_rows(rows)["example"]
        result = challenge(rows, witness, raw)
        for key in ("counterfactual_command", "directed_member", "paid_role", "projection", "relative",
                    "joint", "client_profile", "publication", "repair", "later_call", "later_total",
                    "training_group", "all_routes"):
            self.assertIn(result["probes"][key]["status"], ("lost", "rejected"))
        self.assertEqual(inspect_rows(rows)["example"], witness)
        self.assertFalse(result["authority"])
        changed = deepcopy(raw)
        changed[3][2]["generated_route"]["served"] = False
        self.assertRaises(ValueError, challenge, rows, witness, changed)

    def test_later_changed_route_cannot_replace_the_origin_silently(self):
        from scripts.v22_paid_challenge import challenge
        raw = {}
        rows = chain_fixture(raw)
        event, decision, check = raw[4]
        decision["generated_route"] = deepcopy(raw[3][1]["generated_route"])
        check["generated_route"] = deepcopy(raw[3][2]["generated_route"])
        check["generated_route"].update(event="e4", before="e3")
        decision["generated_route"].update(event="e4", before="e3")
        rows[3]["generated_route"].update(served=True, changed=True, kind="experiment")
        rows[3]["paid_chain"] = payment_evidence(event, decision, check, rows[3])
        result = challenge(rows, inspect_rows(rows)["example"], raw)
        self.assertEqual(result["probes"]["projection"], dict(status="substitute", source="e4", joined_at="later"))
        self.assertEqual(result["probes"]["all_routes"]["status"], "lost")

    def test_local_correction_needs_withdrawal_and_later_independent_row(self):
        from scripts.v22_paid_challenge import challenge
        raw = {}
        rows = chain_fixture(raw, correction=True)
        path = inspect_rows(rows)["example"]
        observed = challenge(rows, path, raw)["correction"]
        self.assertEqual(observed["status"], "used")
        self.assertTrue(observed["closed"] and observed["old_input_recovered"])
        self.assertEqual(observed["step"], 5)
        self.assertIsNone(observed["generated_by"])
        self.assertEqual(observed["generation"], 0)
        self.assertEqual(challenge(rows[:4], path, {i:v for i,v in raw.items() if i<5})["correction"]["status"],
                         "pending")
        raw[4][2]["generated_methods"]["withdrawn"].clear()
        self.assertEqual(challenge(rows, path, raw)["correction"]["status"], "no_linked_withdrawal")

    def test_earlier_published_support_is_a_real_substitute(self):
        from scripts.v22_paid_challenge import challenge
        raw = {}
        rows = chain_fixture(raw)
        event, decision, check = raw[2]
        check["generated_methods"]["publications"] = [dict(id="method", status="published", generation=1,
                                                           parent=None, support=["e1"])]
        rows[1]["paid_chain"] = payment_evidence(event, decision, check, rows[1])
        path = inspect_rows(rows)["example"]
        self.assertEqual(path["teacher"]["step"], 2)
        result = challenge(rows, path, raw)
        self.assertEqual(result["probes"]["publication"]["status"], "substitute")
        self.assertEqual(result["probes"]["publication"]["teacher"], 1)
