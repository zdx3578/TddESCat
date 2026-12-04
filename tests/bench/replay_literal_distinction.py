"""Replay a native literal-count decision and enumerate weighted kernel cases."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

from scripts.v14_public_validation import checked_bound_effect_responses, checked_scientific_questions
from tddesc_tools.contracts import Contracts, schema_id
from tests.bench.check_real_public import frozen_public_experiment
from tests.bench.v14_computation_process import digest


def replay(packet):
    dispatch, before, event = (packet[k] for k in ("dispatch", "before", "event"))
    arbitration = dispatch["task_arbitration"]
    checked_scientific_questions(arbitration, event, before, cutoff=3)
    contracts = {c["question"]: c for c in dispatch["question_contracts"]}
    outcomes = checked_bound_effect_responses(arbitration["scientific_questions"], contracts,
                                              packet["settled"], event, before, packet["response"])
    outcome, verified = outcomes[arbitration["choice"]["scientific_question"]]
    assert verified and outcome == ("resolved", "bound_effects_distinguished")
    assert frozen_public_experiment(dispatch, event, before, {"action": event["action"]})
    return arbitration["choice"]["separation"]


def reject_mutations(packet):
    def rejected(edit, message):
        variant = deepcopy(packet)
        arbitration = variant["dispatch"]["task_arbitration"]
        edit(arbitration, variant["settled"])
        try:
            replay(variant)
        except ValueError as error:
            if message in str(error):
                return
            raise
        raise AssertionError(f"Accepted mutation of {message}")

    def forge_mass(arb, _):
        key = arb["choice"]["scientific_question"]
        counted = arb["literal_comparisons"][key]
        counted["values"]["literals"][0]["negative"]["joint"] = ["4", "1"]
        for proposal in [*arb["candidates"], arb["choice"]]:
            if proposal.get("scientific_question") == key:
                proposal["literal_count"]["proof"] = digest(counted)

    def forge_scope(arb, _):
        key = arb["choice"]["scientific_question"]
        arb["literal_comparisons"][key]["computation"]["scope"]["evidence_cutoff"] = "after"

    def forge_compile(arb, _):
        key = arb["choice"]["scientific_question"]
        arb["literal_comparisons"][key]["computation"]["compiled"][0]["scope"]["input_digest"] = "0"*64

    def forge_read(arb, settled):
        measured = settled["scientific_responses"][arb["choice"]["scientific_question"]]["literal_count"]
        measured["truth"] = not measured["truth"]

    rejected(forge_mass, "unique frozen hypotheses")
    rejected(forge_scope, "native computation receipt")
    rejected(forge_compile, "compiled a different frozen formula")
    rejected(forge_read, "measured response")
    return 4


def check_kernel(kernel):
    schemas = Contracts(Path("protocol"))
    request_schema, result_schema = (schema_id("compute/v2", k) for k in ("request", "result"))
    pin = subprocess.check_output([kernel, "--identity"], text=True).strip()
    with subprocess.Popen([kernel], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker:
        request_id = 0

        def request(operation, payload, status="completed"):
            nonlocal request_id
            request_id += 1
            packet = dict(protocol="compute/v2", request_id=request_id, operation=operation, snapshot="literal-test",
                          backend_pin=pin, config_digest="1"*64, input_digest=digest(payload),
                          evidence_cutoff="before", payload=payload)
            schemas.validate(request_schema, packet)
            worker.stdin.write(json.dumps(packet) + "\n")
            worker.stdin.flush()
            result = json.loads(worker.stdout.readline())
            schemas.validate(result_schema, result)
            assert result["execution_status"] == status, result
            return result["value"]

        def cube(*literals):
            return dict(op="cube", literals=[list(p) for p in literals])

        def pair(value):
            return [str(value.numerator), str(value.denominator)]

        layout = dict(order=[2,0,3,1],style="balanced")
        domain = dict(op="or", args=[cube((0,False)), cube((1,True)), cube((1,True))])
        target = dict(op="or", args=[cube((0,True),(2,False)), cube((0,False),(2,True))])
        value = request("compile_bool", dict(layout=layout, formula=domain))
        target = request("compile_bool", dict(layout=layout, formula=target))
        bits = [3,1,0,2]
        vectors = [(Fraction(1,10**350),1),(0,2**200),(Fraction(2,3),Fraction(1,3)),(1,1)]
        weighted = [[i, [pair(Fraction(w)) for w in row]] for i, row in enumerate(vectors)]
        for semiring, labels in (("natural_count", []), ("rational_sum_product", weighted),
                                 ("rational_sum_product", [*weighted[:3], [3,[["-1","1"],["1","1"]]]])):
            args = dict(value=value, target=target, semiring=semiring, bits=bits, weights=labels)
            actual = request("count_literals", args)
            weight = {i:[Fraction(int(n),int(d)) for n,d in row] for i,row in labels}
            worlds = [(v, (v[0]!=v[2]), product_weight(weight,v))
                      for v in product((False,True), repeat=4) if not v[0] or v[1]]

            def independent(bit=None, polarity=None):
                selected = [(keep, w) for v, keep, w in worlds if bit is None or v[bit] == polarity]
                total = sum((w for _, w in selected), Fraction(0))
                joint = sum((w for keep, w in selected if keep), Fraction(0))
                return dict(total=pair(total), joint=pair(joint), conditional=pair(joint/total) if total else None)

            expected = dict(semiring=semiring, unconditional=independent(),
                            literals=[dict(bit=i, negative=independent(i, False), positive=independent(i, True))
                                      for i in bits])
            assert actual == expected
        request("count_literals", dict(args, bits=[4]), status="invalid_input")
        request("count_literals", dict(args, weights=[*weighted, weighted[0]]), status="invalid_input")
        request("release", dict(value=target))
        request("release", dict(value=value))
        worker.stdin.close()
        assert worker.wait(timeout=5)==0
    return 3


def product_weight(weights, point):
    result = Fraction(1)
    for i, active in enumerate(point):
        if i in weights:
            result *= weights[i][active]
    return result


if __name__ == "__main__":
    fixture = json.loads(Path(sys.argv[2]).read_text())
    print(json.dumps(dict(selection_score=replay(fixture), mutations_rejected=reject_mutations(fixture),
                          weight_cases=check_kernel(sys.argv[1]))))
