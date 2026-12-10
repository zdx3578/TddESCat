from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS, expand_effect_claims
from tests.bench.v14_program_process import Evidence, checked_count_read, count_method_program, key, operation_evidence


SCOPE = ["episode", "frame", "model", "visible", "before"]
LAYOUT = {"groups": [0], "distinct": [1]}
SEQUENCE = {"first": 1, "alternate": 2, "frame": 3}


def proof(kind, detail, parents=(), events=()):
    return "witness-" + semantic_digest(dict(kind=kind, parents=sorted(set(parents)), detail=detail,
                                              event_reads=list(events), scope=SCOPE))


def count_record(name, input_values, groups, purpose="observation"):
    def row(values, ref, events):
        return dict(values=values, witness=ref, sources=sorted(events), valid=True)

    def table(header, complete, rows):
        return dict(columns=header, rows=rows, scope=SCOPE, closed=True, enumerated=True,
                    domain_complete=True, witnesses_complete=True, completion_ref=complete,
                    completion_sources=["first"], completion_valid=True, role="observation")

    number = ["Integer", "before"]
    input_complete = proof("finite_domain", [name, "input"], events=["first"])
    domain_complete = proof("finite_domain", [name, "domain"], events=["first"])
    inputs = [table([number, number, number], input_complete,
                    [row(values, proof("atom", values, events=[event]), [event]) for values,event in input_values]),
              table([number], domain_complete,
                    [row([g], proof("atom", [g], events=["first"]), ["first"]) for g in groups])]
    output = []
    for domain_row in inputs[1]["rows"]:
        group = domain_row["values"]
        members = [r for r in inputs[0]["rows"] if r["values"][:1] == group]
        distinct = {r["values"][1] for r in members}
        parents = [input_complete, domain_row["witness"]]
        for value in distinct:
            parents.append(proof("distinct_member", [group, [value]],
                                 [r["witness"] for r in members if r["values"][1] == value]))
        values = group + [len(distinct)]
        sources = {ref for r in members for ref in r["sources"]} | {"first"}
        output.append(row(values, proof("distinct_count", [group, len(distinct)], parents), sources))
    sources = sorted({event for _,event in input_values} | {"first"})
    combined_complete = proof("count_distinct_complete", LAYOUT, [input_complete, domain_complete])
    update = dict(evidence_version=1, cutoff=3, purpose=purpose, omitted=[2], change=None,
                  before_snapshot=None, before_completion=None,
                  completion=dict(input=input_complete, domain=domain_complete),
                  source_sequence=[[ref, SEQUENCE[ref]] for ref in sources],
                  snapshot=semantic_digest(["count-distinct-input-v1", SCOPE, 3, purpose, LAYOUT, inputs]))
    return dict(family="relations", operation="CountDistinct", cutoff="frame",
                body=dict(backend="finite", scope=SCOPE, layout=LAYOUT, inputs=inputs, count_update=update,
                          output=table([number, ["Integer", "timeless"]], combined_complete, output), sources=sources))


def derived_count_record(record):
    result = deepcopy(record)
    body = result["body"]
    proof_difference = dict(left=[0,0,1], right=[0,0,2],
        formula=dict(kind="query",left=dict(present=True,proofs=[1]),right=dict(present=True,proofs=[2])))
    future_difference = dict(left=[0,0,1], right=[0,1,0], summary=dict(present=True,proofs=[1]),
        formula=dict(kind="legality",label=["delete",3,0],left=True,right=False))
    same_first_deletion = dict(kind="successor", label="delete_one", left=1, right=2,
                              continuation=dict(kind="output", label="delete_one", left=-1, right=0))
    certificate = dict(bound=3, states=27, labels=15, complete=True, selected="row_witnesses",
        distinction=dict(left=2,right=3,round=2,formula=same_first_deletion), candidates=[
            dict(candidate="projection_exists", status="refuted", distinction=dict(proof_difference,summary=True)),
            dict(candidate="group_support_count", status="refuted", distinction=dict(proof_difference,summary=1)),
            dict(candidate="projected_witnesses", status="refuted", distinction=future_difference),
            dict(candidate="row_witnesses", status="sufficient", distinction=None)])
    body["count_update"].update(evidence_version=2, certificate=certificate)
    body["count_method"] = dict(status="selected",state="row_witnesses",initialize="group_live_rows",
        update="change_effective_rows", changes=["insert","delete","replace_proof"], inverse=None,
        required=["proofs","input_completion","domain_completion"],
        side_inputs=["current_operand_rows","current_group_rows","current_completion_proofs"])
    return result


def compiled_count_record(record):
    result = derived_count_record(record)
    body = result["body"]
    operand, domain = body["inputs"]
    update, method = body["count_update"], body["count_method"]
    classes = {}
    retained = []
    for row in operand["rows"]:
        group, value, _ = row["values"]
        classes.setdefault(group, {}).setdefault(value, []).append(row["witness"])
        retained.append([row["values"], row["witness"]])
    classes = sorted(([[g], sorted(([[v], sorted(refs)] for v, refs in by_value.items()), key=key)]
                      for g, by_value in classes.items()), key=key)
    update.update(evidence_version=3,
                  state_digest=semantic_digest(["count-support-state-v1", classes, sorted(retained, key=key)]))
    method.update(program=count_method_program(operand["columns"], domain["columns"], body["layout"],
                                               method["state"], method["inverse"]),
                  executed="initial" if update["change"] is None else "step")
    return result


def whole_count_record(record, operator="count"):
    result = compiled_count_record(record)
    body = result["body"]
    update = body["count_update"]
    term = f"({operator} (operand $0) (domain $0))"
    request = dict(scope=SCOPE, cutoff=3, binding=0, slots=["SceneBefore"], purpose=update["purpose"],
                   program=term, range=[None,None])
    request["ref"] = semantic_digest(list(request.values()))
    node = dict(request=request, term=term, operator=operator, range=[None,None],
                inputs=["operand", "domain"], output="count-result")
    node["ref"] = semantic_digest([request["ref"], term, node["range"], node["inputs"], node["output"]])
    body["count_query"] = node
    update.update(evidence_version=4, output_snapshot=semantic_digest(["count-distinct-output-v1", node["ref"], body["output"]]),
                  output_transition=None)
    return result


class CountUpdateEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.before = count_record("before", [([30,1,1],"first"), ([30,1,2],"first"), ([30,7,3],"first")], [30,40])
        self.after = count_record("after", [([30,1,2],"alternate"), ([30,1,4],"first")], [30,50])
        prior = self.before["body"]["count_update"]
        self.after["body"]["backend"] = "grouped_row_support"
        self.after["body"]["count_update"].update(before_snapshot=prior["snapshot"], before_completion=prior["completion"],
            change=dict(inserted=1, removed=2, replacements=1, appeared=0, disappeared=1, inspected=5))

    def audit(self, *records):
        with TemporaryDirectory() as directory:
            public = Path(directory)
            ops = public / "learning" / "operations"
            ops.mkdir(parents=True)
            for record in records:
                raw = key(record).encode()
                (ops / (sha256(raw).hexdigest() + ".json")).write_bytes(raw)
            state = Evidence()
            operation_evidence(public, state, SEQUENCE)
            return dict(state.count_updates), state.counts["I03"]["distinct_count"]

    def test_witnessed_changes_and_pending_predecessor(self):
        self.assertEqual(self.audit(self.after, self.before), ({"initialized":1, "recomputed":1}, 2))
        self.assertEqual(self.audit(self.after), ({"pending_prior_snapshot":1}, 1))

    def test_replaced_proof_must_not_count_as_a_removed_row(self):
        forged = deepcopy(self.after)
        forged["body"]["count_update"]["change"].update(removed=3, replacements=0)
        with self.assertRaisesRegex(ValueError, "proof replacement"):
            self.audit(forged, self.before)

    def test_output_alternative_and_local_cutoff_are_checked(self):
        forged = deepcopy(self.after)
        forged["body"]["output"]["rows"][0]["witness"] = proof("different", [])
        with self.assertRaisesRegex(ValueError, "proof alternative"):
            self.audit(forged, self.before)
        forged = deepcopy(self.after)
        forged["body"]["count_update"]["cutoff"] = 2
        with self.assertRaisesRegex(ValueError, "cutoff"):
            self.audit(forged, self.before)

    def test_visible_proofs_cannot_disappear_from_the_read_summary(self):
        forged = deepcopy(self.after)
        forged["body"]["sources"] = []
        forged["body"]["count_update"]["source_sequence"] = []
        with self.assertRaisesRegex(ValueError, "read sources"):
            self.audit(forged, self.before)

    def test_finite_refinement_rejects_proof_blind_summary(self):
        before, after = map(derived_count_record, (self.before, self.after))
        self.assertEqual(self.audit(before, after), ({"initialized":1,"recomputed":1},2))
        forged = deepcopy(after)
        forged["body"]["count_update"]["certificate"]["candidates"][2]["distinction"]["formula"]["label"] = ["delete",1,0]
        with self.assertRaisesRegex(ValueError, "invalid future distinction"):
            self.audit(before, forged)
        forged = deepcopy(after)
        forged["body"]["count_method"]["state"] = "group_support_count"
        with self.assertRaisesRegex(ValueError, "different method"):
            self.audit(before, forged)

    def test_compiled_method_is_bound_to_the_qualified_layout_and_row_witnesses(self):
        before, after = map(compiled_count_record, (self.before, self.after))
        self.assertEqual(self.audit(before, after), ({"initialized":1,"recomputed":1},2))
        self.assertEqual(self.audit(after), ({"pending_prior_snapshot":1},1))
        forged = deepcopy(after)
        program = forged["body"]["count_method"]["program"]
        program["step"]["body"]["args"][2]["index"] = 1
        program["ref"] = semantic_digest({k:v for k,v in program.items() if k != "ref"})
        with self.assertRaisesRegex(ValueError, "different typed support body"):
            self.audit(before, forged)
        forged = deepcopy(after)
        forged["body"]["count_method"]["executed"] = "initial"
        with self.assertRaisesRegex(ValueError, "different typed support body"):
            self.audit(before, forged)
        forged = deepcopy(after)
        forged["body"]["count_update"]["state_digest"] = before["body"]["count_update"]["state_digest"]
        with self.assertRaisesRegex(ValueError, "different set of effective row witnesses"):
            self.audit(before, forged)

    def test_actual_output_transition_requires_the_exact_typed_predecessor(self):
        before = whole_count_record(self.before)
        after = count_record("replacement", [([30,1,2],"alternate"), ([30,7,3],"first"),
                                             ([30,1,4],"first")], [30,50])
        after["body"]["backend"] = "grouped_row_support"
        old_update = before["body"]["count_update"]
        update = after["body"]["count_update"]
        update.update(before_snapshot=old_update["snapshot"], before_completion=old_update["completion"],
                      change=dict(inserted=1,removed=1,replacements=1,appeared=0,disappeared=0,inspected=6))
        after = whole_count_record(after)
        old, new = [record["body"]["output"] for record in (before, after)]
        keep_old, remove_old = (r["witness"] for r in old["rows"])
        keep_new, add_new = (r["witness"] for r in new["rows"])
        edits = dict(removed=[[[40,0], remove_old]], inserted=[[[50,0], add_new]],
                     replaced=[[[30,2], keep_old, keep_new]],
                     completion=dict(before=old["completion_ref"], after=new["completion_ref"]))
        after["body"]["count_update"]["output_transition"] = dict(operation=sha256(key(before).encode()).hexdigest(),
                                                                  before=old_update["output_snapshot"], edits=edits)
        self.assertEqual(self.audit(before, after), ({"initialized":1,"recomputed":1,"recomputed_output_transition":1},2))
        self.assertEqual(self.audit(after), ({"pending_prior_snapshot":1,"pending_output_predecessor":1},1))
        forged = deepcopy(after)
        forged["body"]["count_update"]["output_transition"]["edits"]["replaced"] = []
        with self.assertRaisesRegex(ValueError, "proof replacement"):
            self.audit(before, forged)
        forged = deepcopy(after)
        del forged["body"]["count_update"]["output_transition"]
        with self.assertRaisesRegex(ValueError, "whole typed result"):
            self.audit(before, forged)
        other = whole_count_record(self.before, operator="different_count")
        forged = deepcopy(after)
        forged["body"]["count_update"]["output_transition"].update(operation=sha256(key(other).encode()).hexdigest(),
            before=other["body"]["count_update"]["output_snapshot"])
        with self.assertRaisesRegex(ValueError, "different typed node"):
            self.audit(other, forged)

    def test_unknown_source_completeness_has_no_selected_method(self):
        missing = deepcopy(self.before)
        missing["operation"] = "CountDistinctUnresolved"
        body = missing["body"]
        del body["count_update"]
        body["inputs"][0].update(completion_ref=None, closed=False)
        body["output"].update(completion_ref=None, closed=False, rows=[])
        body["count_method"] = dict(status="unresolved",reason="missing_completion",missing=["input"],
                                    cutoff=3,purpose="observation")
        self.assertEqual(self.audit(missing), ({"unresolved":1}, 0))
        body["output"]["closed"] = True
        with self.assertRaisesRegex(ValueError, "unknown completion"):
            self.audit(missing)

    def test_operation_request_matches_only_its_original_consumer(self):
        body = deepcopy(self.before["body"])
        body["sources"] = ["frame"]
        operator = "op_count"
        term = "(op_count (input $0) (groups $0))"
        program = "(project "+term+")"
        scope = dict(scope=SCOPE,cutoff=3,binding=0,slots=["SceneBefore"],purpose="observation",program=program,range=[None])
        scope["ref"] = semantic_digest(list(scope.values()))
        inputs, output = ["source", "domain"], "count"
        node = dict(request=scope,term=term,operator=operator,range=[None,None],inputs=inputs,output=output)
        node["ref"] = semantic_digest([scope["ref"],term,node["range"],inputs,output])
        body["count_query"] = node
        link = dict(request=scope["ref"],node=node["ref"])
        operators = {operator:dict(inputs=inputs,output=output,descriptor=dict(kind="CountDistinct",layout=LAYOUT))}
        signature = dict(sorts=[dict(id=name,descriptor=dict(kind="relation",columns=table["columns"]))
                                for name,table in zip([*inputs,output],[*body["inputs"],body["output"]])])
        checked_count_read(link,body,"frame","observation",program,signature,operators,{})
        for before, purpose, root in (("other","observation",program), ("frame","prediction",program),
                                       ("frame","observation","(project (input $0))")):
            with self.assertRaisesRegex(ValueError,"original typed consumer"):
                checked_count_read(link,body,before,purpose,root,signature,operators,{})
        body["inputs"][0]["columns"] = [["Integer", "after"]]*3
        with self.assertRaisesRegex(ValueError,"original typed consumer"):
            checked_count_read(link,body,"frame","observation",program,signature,operators,{})

    def test_compact_claim_carries_the_exact_output_read(self):
        row = {field:None for field in EFFECT_CLAIM_FIELDS}
        plan = dict(definition="definition",scope="original-scope")
        read = dict(plan,operation="sealed",request="request",node="typed-node")
        row.update(query_ref="query",output_reads=[plan],output_revalidation=[],output_count_reads=[read])
        prediction = dict(predicted_values={},effect_claim_view={},query_scope=["claim-query"])
        restored = expand_effect_claims(prediction,[row])["predicted_values"]["claim-query"]
        self.assertEqual(restored["output_count_reads"], [read])
        self.assertEqual(restored["output_reads"], [plan])

    def test_old_finite_record_does_not_owe_dynamic_evidence(self):
        old = deepcopy(self.before)
        body = old["body"]
        del body["count_update"]
        for table in body["inputs"] + [body["output"]]:
            for field in set(table)-{"columns", "closed", "rows"}:
                del table[field]
            for row in table["rows"]:
                del row["witness"]
        self.assertEqual(self.audit(old), ({}, 1))
