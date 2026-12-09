"""Independently replay the native guard-method property fixture."""

from copy import deepcopy
from pathlib import Path
import sys

from scripts.v14_public_validation import checked_guard_method_uses, output_observation_proofs
from tests.bench.v14_numeric_process import construction_publication, guard_method_packet, load, verify_construction_methods


def main(directory):
    record = construction_publication(directory)
    definitions = {e["stable_id"]: e["definition"] for e in record["entries"]}

    def read_guard(ref):
        return guard_method_packet(directory, ref)

    fixture = load(directory / "guard-method-fixture.json")
    verify_construction_methods(record, definitions, read_guard=read_guard,
                                receipt=lambda ref: (fixture["sources"][ref], fixture["sources"][ref]))
    frozen = output_observation_proofs(directory, evidence=record["evidence"], methods=record["methods"])
    read = fixture["read"]
    before, action = fixture["before"], dict(id=1)
    query = dict(query_ref="ordinary-effect", before_ref=before, action=action, reads=read["method_reads"],
                 relation_reads=[read])
    prediction = dict(event_reads=query["reads"], predicted_values={"claim-ordinary-effect": query})
    decision = dict(effect_declarations=[query])
    event = dict(event_id="ordinary-receipt", before_ref=before, action=action)
    check = dict(effect_query_checks=[dict(query_ref=query["query_ref"], status="supported")])
    earlier = set(query["reads"])
    rows = checked_guard_method_uses(decision,check,prediction,event,fixture["prior"],earlier,frozen,read_guard)
    assert len(rows) == 1 and rows[0]["truth"] == "proven" and rows[0]["methods"] == read["methods"]
    damaged = deepcopy(decision)
    del damaged["effect_declarations"][0]["relation_reads"][0]["methods"]
    try:
        checked_guard_method_uses(damaged,check,prediction,event,fixture["prior"],earlier,frozen,read_guard)
    except ValueError as exc:
        assert "changed its frozen applied method" in str(exc)
    else:
        raise AssertionError("Missing frozen method marker passed independent replay")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
