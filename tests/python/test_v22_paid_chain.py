"""用故意错序、断链和偷换回答破坏跨阶段收据。"""

from copy import deepcopy
from unittest import TestCase

from scripts.v22_operational import digest
from scripts.v22_paid_chain import aggregate_clients, payment_evidence, inspect_rows


def chain_fixture():
    rows = []
    for i in (1, 2, 3, 4):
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
        decision = dict(generated_methods=methods, generated_reads=read, generated_route=route, capability=plan)
        check = dict(generated_methods=pay, generated_reads=result, generated_route=dict(turn, question="q3"),
                     capability=cap, scoped_settlement=dict(applications=uses))
        row = dict(step=i, event=ref, before=before, action=cmd, prefix=f"p{i}", command=f"cmd{i}", decision=f"d{i}",
                   boundary="continuous", generated_route=turn, generated_methods={},
                   generated_reads=dict(seal=read["seal"], event=ref, before=before),
                   capability=dict(definition="d", uses=calls, outcomes=amount, status="settled", changed=True))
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

    def test_missing_proof_is_not_a_measured_zero(self):
        rows = chain_fixture()
        self.assertEqual(inspect_rows(rows[:-1])["status"], "no_later_use")
        for item in rows:
            item.pop("paid_chain")
        self.assertEqual(inspect_rows(rows)["status"], "unverified")
