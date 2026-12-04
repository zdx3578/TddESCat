"""Recompute native alternative effect proofs and dependency impacts from fixture receipts."""

from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_effect_alternatives import surviving_effect_basis
from scripts.v14_public_validation import EffectDependencyAudit, receipt_effect_reads


def replay(data):
    audit = EffectDependencyAudit(same_receipt=True, alternative_controls=True,
                                  primary_controls=data.get("effect_read_dependencies_version") == 5)
    for row in data["rows"]:
        event, decision, check, before, after = (
            row[k] for k in ("event", "decision", "check", "before", "following"))
        measured = {}
        for q, result in zip(decision["effect_declarations"], check["effect_query_checks"], strict=True):
            (x, y, color), = q["operand"]
            raw = after[y][x]
            supported = raw == q["value"]
            status = "supported" if supported else "refuted"
            if (before[y][x] != color or raw != result["raw_value"] or result["raw_effect"] is not supported
                    or result["status"] != status or result["query_ref"] != q["query_ref"]):
                raise ValueError("An output proof differs from its visible before or after cell")
            measured[q["query_ref"]] = status
        reads = receipt_effect_reads(event, decision, check)
        if reads != row["reads"]:
            raise ValueError("The native receipt lost original or alternative proof dependencies")
        audit.check(event, decision, check, reads, measured, data["groups"])
    return audit


def main():
    original = json.loads(Path(sys.argv[1]).read_bytes())
    audit = replay(original)
    primary = original.get("effect_read_dependencies_version") == 5
    expected = {"original-base-1-both", "original-base-2-both", "use-other-other-1-both", "use-other-other-2-both"}
    count = 10 if primary else 6
    if {audit.readers[ref][0]["query"] for ref in audit.pending} != expected or audit.checked_impacts != count:
        raise AssertionError("Incorrect use-level withdrawal")
    later = [r for r in audit.adoptions if r["event"] == "use-other"]
    if len(later) != 2 or not all(r["uses_surviving_proof"] and r["outcome"] == "supported" for r in later):
        raise AssertionError("The later complete adoption lost its surviving proof")

    def replace_alternatives(row, mode):
        decision = row["decision"]
        alternatives = decision["effect_control_alternatives"]
        if mode == "omit":
            alternatives.clear()
        elif mode in ("split", "reused"):
            foreign = deepcopy(next(proof for proof in alternatives if proof["version"] == "other"))
            foreign["version"] = mode
            foreign["ports"] = [[ref.replace("other", mode)] for (ref,) in foreign["ports"]]
            alternatives.append(foreign)
        elif mode == "omit-port":
            alternatives[0]["ports"].pop()
        row["reads"] = receipt_effect_reads(row["event"], decision, row["check"])

    def miss_affected_port(row):
        row["check"]["effect_read_impacts"].pop()

    def use_refuted_proof(row):
        row["check"]["effect_read_impacts"][0]["survivor"]["basis"]["version"] = "base"

    def false_read(row):
        row["following"][3][1] = 9

    def omit_primary(row):
        row["decision"].pop("effect_control_primary")
        row["reads"] = receipt_effect_reads(row["event"], row["decision"], row["check"])

    def wrong_joint_ports(row):
        row["decision"]["effect_control_primary"]["joint_ports"].pop()

    def split_joint_confirmation(row):
        row["decision"]["adopted_proofs"][0]["control_validation"]["event"] = "other-witness"

    mutations = [
        ("original", lambda r: replace_alternatives(r, "omit"), "available complete proofs"),
        ("original", lambda r: replace_alternatives(r, "split"), "available complete proofs"),
        ("original", lambda r: replace_alternatives(r, "reused"), "available complete proofs"),
        ("original", lambda r: replace_alternatives(r, "omit-port"), "lost a required port"),
        ("reject-other-parent", miss_affected_port, "omitted a watched binding"),
        ("reject-base-parent", use_refuted_proof, "changed its surviving proof"),
        ("reject-base-parent", false_read, "visible before or after cell"),
    ]
    if primary:
        if any(r["event"] == "single-port-use" for r in audit.adoptions):
            raise AssertionError("A single port closed a previous complete use")
        restored = [r for r in audit.adoptions if r["event"] == "sole-adopted-again"]
        if (len(restored) != 2 or any(r["counterexample"] != "sole-counterexample" or r["outcome"] != "supported"
                                      or r["validation"]["event"] != "sole-restored" for r in restored)):
            raise AssertionError("A restored use lost its complete later adoption")
        mixed, = ((origin, observed) for origin, observed in audit.readers.values()
                  if origin["event"] == "mixed-use" and origin["control_lane"] == 2)
        origin, observed = mixed
        surviving, verified = surviving_effect_basis(origin, audit.feedback,
            lambda w: audit.surviving_proof(w, observed, control=True))
        if (not verified or surviving is None or surviving["event"] != "mixed-independent-support"
                or len(surviving["basis"]["queries"]) != 2):
            raise AssertionError("Independent and joint evidence lost their original port roles")

        mutations.extend([
            ("sole-use", omit_primary, "changed its required effect queries"),
            ("sole-use", wrong_joint_ports, "changed its required effect queries"),
            ("sole-counterexample", miss_affected_port, "omitted a watched binding"),
            ("original", split_joint_confirmation, "lack one frozen joint confirmation"),
        ])
        historical = deepcopy(original)
        historical.pop("effect_read_dependencies_version")
        stop = next(i for i, r in enumerate(historical["rows"]) if r["event"]["event_id"] == "sole-counterexample")
        historical["rows"] = historical["rows"][:stop + 1]
        for row in historical["rows"]:
            row["decision"].pop("effect_control_primary", None)
            row["reads"] = receipt_effect_reads(row["event"], row["decision"], row["check"])
        impacts = historical["rows"][-1]["check"]["effect_read_impacts"]
        impacts[:] = [r for r in impacts if r["query"] == "sole-use-solo-1-both"]
        legacy = replay(historical)
        if legacy.checked_impacts != 7 or any(legacy.readers[r][0]["query"] == "sole-use-solo-2-both" for r in legacy.pending):
            raise AssertionError("The legacy comparison did not reproduce the missing sibling impact")
    for event, mutate, reason in mutations:
        data = deepcopy(original)
        try:
            mutate(next(r for r in data["rows"] if r["event"]["event_id"] == event))
            replay(data)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(f"Accepted changed evidence on {event}")
    print(json.dumps(dict(checked_impacts=audit.checked_impacts, later_adoptions=len(later),
                          rejected_mutations=len(mutations), sole_basis_checked=primary), sort_keys=True))


if __name__ == "__main__":
    main()
