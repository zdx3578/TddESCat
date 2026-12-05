"""Recompute native alternative effect proofs and dependency impacts from fixture receipts."""

from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_effect_alternatives import surviving_effect_basis
from scripts.v14_public_validation import EffectDependencyAudit, independently_read_port, receipt_effect_reads


def replay(data):
    version = data.get("effect_read_dependencies_version", 0)
    audit = EffectDependencyAudit(same_receipt=True, alternative_controls=True,
                                  primary_controls=version >= 5, preserve_alternative_joint_ports=version >= 6,
                                  include_planned_control=version >= 7, joint_control_receipt=version >= 7)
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


def replay_complete_choices(data, *, match_adopted_choices=False):
    audit = EffectDependencyAudit(track_choices=True, same_receipt=True, alternative_controls=True,
                                  primary_controls=True, complete_choices=True,
                                  match_adopted_choices=match_adopted_choices)
    pending = {}
    for trace in data["traces"]:
        event, decision, check = (trace[k] for k in ("event", "decision", "check"))
        prior, response = trace["before"], trace["following"]
        declarations = {q["query_ref"]: q for q in decision["effect_declarations"]}
        measured = {}
        for row in check["effect_query_checks"]:
            q = declarations[row["query_ref"]]
            if independently_read_port(q, row, prior["frame"][-1], response["frame"][-1]) is None:
                raise ValueError("The choice receipt lost an original pigment observation")
            measured[q["query_ref"]] = row["status"]
        reads = receipt_effect_reads(event, decision, check)
        if reads != trace["reads"]:
            raise ValueError("The choice receipt lost the adopted dependencies")
        audit.check(event, decision, check, reads, measured, data["groups"], prior=prior, history=data["history"])
        pending[event["event_id"]] = set(audit.awaiting_choices)
    return audit, pending


def check_complete_choices(data):
    audit, pending = replay_complete_choices(data)
    refuted = pending["counterexample-to-second-output"]
    if (len(refuted) != 2 or pending["only-one-output"] != refuted or pending["later-complete-use"]
            or len(audit.choices) != 2 or {c["impact"] for c in audit.choices} != refuted):
        raise AssertionError("A partial control use completed joint choice rechecks")
    if not all(c["event"] == "later-complete-use" and len(c["complete_basis"]) == 2 and c["basis_verified"]
               and c["comparable_adoptions"][0]["uses_candidate_basis"] for c in audit.choices):
        raise AssertionError("The complete rechecked proof did not reach actual adoption")
    if sum(c["comparable_adoptions"][0]["changed_output"] for c in audit.choices) != 1:
        raise AssertionError("The complete replacement changed the wrong predicted outputs")

    switched, switch_pending = replay_complete_choices(dict(data, traces=[*data["traces"][:-1], data["switched_trace"]]))
    if (switch_pending["later-different-action"] or len(switched.choices) != 2
            or any(not c["changed_action"] or c["actual"] != {"id": 2} or c["complete_basis"] is not None
                   or not c["blockers"] or not all(c["rechecked_queries"]) for c in switched.choices)):
        raise AssertionError("The changed action lost the complete original query recheck")

    def final(decision):
        return decision["effect_choice_rechecks"][0]["use"]

    mutations = [
        (lambda d: d["effect_choice_rechecks"].clear(), "omitted an affected candidate"),
        (lambda d: final(d)["impacts"].pop(), "changed the complete original use"),
        (lambda d: final(d)["required"].reverse(), "changed the complete original use"),
        (lambda d: final(d)["original"].pop(), "omitted a necessary output"),
        (lambda d: final(d)["basis"].pop(), "omitted a necessary output"),
        (lambda d: final(d)["basis"][1].update(definition_version="another-version"), "different control versions"),
        (lambda d: final(d)["basis"].reverse(), "changed its bound query"),
    ]
    for mutate, reason in mutations:
        changed = deepcopy(data)
        mutate(changed["traces"][-1]["decision"])
        try:
            replay_complete_choices(changed)
        except ValueError as error:
            if reason in str(error):
                continue
            raise
        raise AssertionError(reason)

    changed = deepcopy(data)
    trace = changed["traces"][-1]
    trace["decision"]["adopted_proofs"].pop()
    trace["decision"]["effect_control_primary"] = None
    trace["reads"] = receipt_effect_reads(trace["event"], trace["decision"], trace["check"])
    actual, _ = replay_complete_choices(changed)
    if not actual.choices or any(p["uses_candidate_basis"] for c in actual.choices for p in c["comparable_adoptions"]):
        raise AssertionError("A single adopted output was credited as the complete proof")
    return dict(unresolved_after_partial=len(refuted), completed_choices=len(audit.choices),
                changed_action_choices=len(switched.choices), rejected_mutations=len(mutations))


def check_adopted_choices(data):
    def replay(trace):
        return replay_complete_choices(dict(data, traces=[*data["traces"], trace]), match_adopted_choices=True)

    def substituted_unused_ports(trace):
        decision = trace["decision"]
        scopes = {p["channel"] for p in decision["adopted_proofs"]}
        chosen = decision["adopted_proofs"][0]["definition_version"]
        different = [q["query_ref"] for q in decision["effect_declarations"] if
                     q["channel"] in scopes and q["definition_version"] == chosen and q["semantics"] == "total"]
        if len(different) != len(scopes):
            raise AssertionError("Expected an unused declaration for every adopted output")
        trace["decision"]["effect_choice_rechecks"][0]["adopted_queries"] = different

    results = {}
    for trace in data["planned"]:
        audit, pending = replay(trace)
        event = trace["event"]["event_id"]
        proofs = trace["decision"]["adopted_proofs"]
        consumer = proofs[0]["consumer"]
        rank_has_basis = consumer == "public_goal"
        refs = {p["query_ref"] for p in proofs}
        if (pending[event] or len(audit.choices) != 2 or len(audit.adoptions) != 2
                or any(a["event"] != event or a["outcome"] != "supported" for a in audit.adoptions)
                or any(c["event"] != event or c["source"] != consumer
                    or bool(c["complete_basis"]) != rank_has_basis or not c["adopted_basis"]["verified"]
                    or set(c["adopted_basis"]["queries"]) != refs
                    or not any(p["uses_adopted_basis"] and p["uses_candidate_basis"] == rank_has_basis
                               for p in c["comparable_adoptions"])
                    for c in audit.choices)):
            raise AssertionError("The selected complete use was not traced through the confirmed decision")
        mutations = (
            lambda r: r["decision"]["effect_choice_rechecks"][0].pop("adopted_queries"),
            lambda r: r["decision"]["effect_choice_rechecks"][0]["adopted_queries"].pop(),
            substituted_unused_ports,
        )
        for mutate in mutations:
            altered = deepcopy(trace)
            mutate(altered)
            try:
                replay(altered)
            except ValueError as error:
                if "changed the actually adopted outputs" in str(error):
                    continue
                raise
            raise AssertionError("Accepted altered adopted outputs")
        results[consumer] = dict(completed=len(audit.choices), adopted=len(audit.adoptions),
                                 rejected_mutations=len(mutations))
    broad, pending = replay(data["broad_trace"])
    if broad.choices or pending["wider-control"] != pending["counterexample-to-second-output"]:
        raise AssertionError("A different collection of outputs closed the original joint use")
    switched, pending = replay(data["switched_trace"])
    if pending["later-different-action"] or len(switched.choices) != 2 or any(
            c["adopted_basis"] is not None or not c["changed_action"] for c in switched.choices):
        raise AssertionError("A different confirmed command supplied the old command's adopted outputs")
    return results


def check_scoped_alternatives(data):
    audit = replay(data)
    if audit.checked_impacts != 3 or audit.unverified_impacts or audit.pending or audit.awaiting_adoption:
        raise AssertionError("The valid alternative did not preserve the complete control use")
    if (len(audit.adoptions) != 3 or any(r["event"] != "mixed-complete-adopted"
            or r["counterexample"] != "mixed-original-counterexample" or r["outcome"] != "supported"
            or not r["uses_surviving_proof"] for r in audit.adoptions)):
        raise AssertionError("Control adoption was credited without its original joint proof")
    confirmations = {r["survivor"]["event"] for r in audit.adoptions}
    if confirmations != {"mixed-complete-use", "mixed-independent-refresh"}:
        raise AssertionError("The preserved basis lost its independent confirmation")

    def substitute_marginals(basis):
        basis.update(version="mixed-marginal", joint=False, joint_ports=[])
        basis["ports"] = [[ref.replace("mixed-valid", "mixed-marginal") for ref in port] for port in basis["ports"]]

    mutations = [
        lambda basis: basis.update(joint_ports=[1]),
        lambda basis: basis.update(joint_ports=[1, 2, 3]),
        substitute_marginals,
    ]
    for mutate in mutations:
        changed = deepcopy(data)
        row = next(r for r in changed["rows"] if r["event"]["event_id"] == "mixed-complete-use")
        mutate(row["decision"]["effect_control_alternatives"][0])
        row["reads"] = receipt_effect_reads(row["event"], row["decision"], row["check"])
        try:
            replay(changed)
        except ValueError as error:
            if "available complete proofs" in str(error):
                continue
            raise
        raise AssertionError("Accepted a changed joint proof obligation")
    return dict(checked_impacts=audit.checked_impacts, later_adoptions=len(audit.adoptions),
                rejected_mutations=len(mutations), active_confirmation_sources=sorted(confirmations))


def check_planned_alternatives(data):
    result = {}
    for session in data["sessions"]:
        consumer = session["consumer"]
        audit = replay(session)
        adoptions = audit.adoptions
        if (audit.checked_impacts != 6 or audit.unverified_impacts or len(audit.pending) != 4
                or len(adoptions) != 2 or any(r["event"] != "planned-use-again"
                    or r["counterexample"] != "refute-original" or r["outcome"] != "supported"
                    or not r["uses_surviving_proof"] or r["survivor"]["basis"]["version"] != "other"
                    for r in adoptions)):
            raise AssertionError("A planned effect use lost its complete replacement or later adoption")
        mutations = (
            lambda alternatives: alternatives.clear(),
            lambda alternatives: alternatives.pop(),
            lambda alternatives: alternatives[-1].update(joint_ports=[1]),
        )
        for mutate in mutations:
            changed = deepcopy(session)
            row = next(r for r in changed["rows"] if r["event"]["event_id"] == "planned-use")
            mutate(row["decision"]["effect_control_alternatives"])
            row["reads"] = receipt_effect_reads(row["event"], row["decision"], row["check"])
            try:
                replay(changed)
            except ValueError as error:
                if "available complete proofs" in str(error):
                    continue
                raise
            raise AssertionError("Accepted an altered replacement for a planned effect use")
        result[consumer] = dict(checked_impacts=audit.checked_impacts, later_adoptions=len(adoptions),
                                rejected_mutations=len(mutations))
    return result


def main():
    original = json.loads(Path(sys.argv[1]).read_bytes())
    if "planned" in original:
        print(json.dumps(check_adopted_choices(original), sort_keys=True))
        return
    if "sessions" in original:
        print(json.dumps(check_planned_alternatives(original), sort_keys=True))
        return
    if "traces" in original:
        print(json.dumps(check_complete_choices(original), sort_keys=True))
        return
    if original.get("effect_read_dependencies_version") == 6:
        print(json.dumps(check_scoped_alternatives(original), sort_keys=True))
        return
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
