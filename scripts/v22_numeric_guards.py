"""Typed policy guard opportunities, held-out decisions and actual branch consumers."""
from collections import defaultdict
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import open_public_file, read_public_file
from scripts.v21_policy_sources import check_policy_branch, check_policy_source_result
from scripts.v22_health import identity, require
from scripts.v22_policy_snapshots import frozen_input, pending_input, verify_source
from tests.bench.v14_construction_process import checked_policy_determinacy
from tests.bench.v14_policy_evidence import activation_refs, nodes


def guard_case(body, source, reason):
    proof = body.get("determinacy", {})
    part = proof.get("partition", body.get("partition"))
    require(part and part["rows"] and {r["positive"] for r in part["rows"]} == {True, False},
            "empty or one-sided policy guard")
    history = proof.get("history")
    if history:
        require(proof["initial"]["status"] == "insufficient", "history without an atomic conflict")
    if reason == "verified":
        require(body.get("atoms") and proof["rewrite"]["status"] == "verified" and
                proof["held_assessment"]["status"] == "verified" and part["training"] and part["held"],
                "unverified or vacuous guard acquired authority")
    if reason in ("pending", "synthesis_pending"):
        pending = [proof.get(k) or {} for k in ("initial", "refined", "rewrite")]
        if any(r.get("reason") in ("timeout", "timed_out") for r in pending):
            reason = "timeout"
    # The same path can be reconsidered in multiple frozen snapshots.
    rows = [[r["steps"], r["at"], r["positive"]] for r in part["rows"]]
    return dict(kind="guard", problem=identity(rows), version=identity(body), source=source,
                partition=identity(part), snapshot=part["snapshot"], status=reason,
                eligible=part["status"] == "separate", examples=len(rows), fit=len(part["training"]),
                held=len(part["held"]), missing=len(part["missing"]), history=bool(history),
                operands=len(body.get("atoms") or {}), holdout=(proof.get("held_assessment") or {}).get("outcomes"),
                conflict=(proof.get("initial") or {}).get("status"))


def rejections(public, sequence, partial):
    # Several distinct held-out tests can complete in the same dispatch interval.
    @cache
    def queued(snapshot, cutoff):
        source = frozen_input(public, sequence, snapshot)
        return source, pending_input(public, sequence, snapshot, cutoff, source)

    folder = Path("learning/operations")
    for path in sorted((public / folder).glob("*.json")):
        with open_public_file(public, folder / path.name) as (stream, _):
            family = re.match(rb'^\{"family":"([a-z_]+)",', stream.peek(96))
            if family and family[1] not in (b"policy_sources", b"policy_determinacy"):
                continue
            raw = stream.read()
        op = json.loads(raw)
        if op.get("family") not in ("policy_sources", "policy_determinacy"):
            continue
        cutoff = op["cutoff"]
        if cutoff not in sequence and partial:
            continue
        require(cutoff in sequence and sha256(raw).hexdigest() == path.stem, "foreign guard operation")
        if op.get("status") in ("sample_limit", "omitted_size"):
            yield cutoff, dict(kind="omitted", problem=path.stem, version=path.stem, status=op["status"])
            continue
        body, reason = op["body"], op["operation"]
        partition = body.get("determinacy", body)["partition"]
        snapshot = partition["snapshot"]
        require(snapshot in sequence and sequence[snapshot] <= sequence[cutoff], "relocated policy refusal")
        if op["family"] == "policy_determinacy":
            checked_policy_determinacy(public, sequence, snapshot, body, rejected=reason)
        else:
            check_policy_source_result(public, sequence, snapshot, body, rejected=reason)
        row = guard_case(body, path.stem, reason)
        if cutoff != snapshot:
            source, proof = queued(snapshot, cutoff)
            verify_source(source, partition)
            row["submission"] = proof
        yield cutoff, row


def signed_branch(decision, check, event, prior, data):
    policy = decision.get("relation_policy")
    verdict = check.get("relation_policy_feedback")
    require(bool(policy) == bool(verdict), "missing policy payment")
    if not policy:
        return None
    scope = verdict["claim_scope"]
    task = decision["public_relation_task"]
    ref = event["event_id"]
    require(verdict["event"] == ref == scope["event"] and
            policy["definition"] == verdict["definition"] == scope["definition"] and
            task["action"] == event["action"] == scope["action"] and
            event["action"]["id"] in prior["available_actions"] and
            policy["changed_action"] is (policy["baseline_action"] != event["action"]),
            "wrong policy action, version or feedback")
    claim, outcome = scope["claim"], verdict["result"]
    obligation = task["obligation"]
    if obligation.get("public_outcome") == "advancement":
        passed = data["levels_completed"] > prior["levels_completed"] or data["state"] == "WIN"
        require(claim == ("established" if passed else "refuted"), "changed public policy advancement")
    elif obligation.get("wait"):
        passed = data["frame"][-1] == prior["frame"][-1]
        require(claim == ("established" if passed else "refuted"), "changed public wait result")
    else:
        recorded = check.get("public_relation_feedback") or {}
        feedback = (recorded.get("feedback") or {}).get("result")
        if feedback in ("established", "refuted"):
            require(claim == feedback, "changed public policy claim")
    require(claim in ("established", "refuted", "unresolved") and
            (outcome == "withdrawn") == (claim == "refuted"), "refuted policy continued")
    return dict(publication=policy["publication"], definition=policy["definition"], claim=claim, result=outcome,
                before=policy["branches"], after=verdict["branches"], changed=policy["changed_action"],
                training=identity(policy["training"]), available=policy["available_after"])


class Guards:
    def __init__(self, public):
        self.public = public
        self.uses, self.invalid = {}, {}

    def inspect(self, decision, check, event, prior, data):
        saved = signed_branch(decision, check, event, prior, data)
        if saved is not None:
            self.uses[event["event_id"]] = saved
        for row in check.get("relation_policy_invalidations") or ():
            require(row["event"] == event["event_id"], "foreign policy invalidation")
            self.invalid.setdefault((row["publication"], row["definition"]), row["event"])

    def finish(self, sequence, steps, partial):
        result = defaultdict(list)
        ordinals = {s["event"]: s for s in steps}
        partitions = {}
        for cutoff, row in rejections(self.public, sequence, partial):
            require(cutoff in ordinals, "guard attached to reset")
            if row["kind"] == "guard":
                require(row["partition"] not in partitions, "repeated guard decision")
                partitions[row["partition"]] = row["status"]
            result[cutoff].append(row)
        # An accepted synthesis can remain unselected. Retain it independently
        # of library publication, and require activation before attributing use.
        sources = {}
        for path in sorted((self.public / "learning").glob("job-*/policy-corpus.json")):
            packet = json.loads(read_public_file(self.public, path.relative_to(self.public))[0])
            for episode in packet["episodes"]:
                for node in nodes(episode["body"]):
                    layout = node.get("layout") or {}
                    if node["kind"] != "RelationTest" or layout.get("synthesis") != "cvc5":
                        continue
                    row = guard_case(layout, identity(node), "verified")
                    cut = row["snapshot"]
                    if partial and cut not in sequence:
                        continue
                    require(cut in ordinals and all(e in sequence and sequence[e] <= sequence[cut]
                            for e in packet["events"]) and set(episode["events"]) <= set(packet["events"]),
                            "guard escaped synthesis prefix")
                    if cut not in sources:
                        sources[cut] = frozen_input(self.public, sequence, cut)
                    source = sources[cut]
                    require(type(packet["cutoff"]) is int and packet["cutoff"] == source["samples"],
                            "changed policy sample count")
                    verify_source(source, layout["determinacy"]["partition"])
                    if row["partition"] in partitions:
                        require(partitions[row["partition"]] == row["version"], "conflicting policy synthesis")
                        continue
                    checked_policy_determinacy(self.public, sequence, cut, layout, training=episode["events"])
                    partitions[row["partition"]] = row["version"]
                    result[cut].append(row)
        if not any(u["before"] or u["after"] for u in self.uses.values()):
            return result
        active = activation_refs(self.public, sequence)
        invalid = dict(self.invalid)
        for ref, use in self.uses.items():
            step = ordinals[ref]
            key = use["publication"], use["definition"]
            require(key not in invalid or sequence[invalid[key]] >= sequence[ref], "withdrawn guard was reused")
            if use["claim"] == "refuted":
                invalid[key] = ref
            if not (use["before"] or use["after"]):
                continue
            policies = [p for p, _, _ in active.get(key, ()) if identity(p["training"]) == use["training"]
                        and p["available_after"] == use["available"] and sequence[use["available"]] < sequence[ref]
                        and all(sequence[e] < sequence[ref] for e in p["training"])]
            require(len(policies) == 1, "unpublished or ambiguous branch")
            tree = policies[0]["body"]["tree"]
            tests = {identity(n): n["layout"] for n in nodes(tree) if n["kind"] == "RelationTest"}
            for when, observed in (("before", step["before"]), ("after", ref)):
                for i, branch in enumerate(use[when], 1):
                    layout = tests.get(branch["guard_ref"])
                    require(layout is not None, "unknown policy guard")
                    if layout.get("synthesis") != "cvc5":
                        continue
                    answer = check_policy_branch(self.public, sequence, observed, layout, branch, key[1])
                    partition = identity(layout["determinacy"]["partition"])
                    require(partitions.get(partition) == identity(layout), "unverified branch source")
                    consumer = step if when == "before" else None
                    if when == "after" and use["result"] == "continue" and step["step"] < len(steps):
                        following = steps[step["step"]]
                        later = self.uses.get(following["event"], {})
                        if (following["before"] == ref and following["segment"] == step["segment"] and
                                (later.get("publication"), later.get("definition")) == key):
                            consumer = following
                    paid = self.uses[consumer["event"]] if consumer else None
                    result[(consumer or step)["event"]].append(dict(
                        kind="branch", problem=identity([key, branch["guard_ref"]]), version=identity(layout),
                        partition=partition, policy=key[1], slot=i, when=when, origin=ref, observed=observed,
                        outcome=answer, control=branch["control"], status=paid["claim"] if paid else "unissued",
                        changed=paid["changed"] if paid else None, guard=branch["guard_ref"]))
        return result
