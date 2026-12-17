"""Reconstruct source isolation and selected target experiments from a native run."""
import argparse
from collections import Counter
import hashlib
import json
import re
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path, digest=None):
    data = path.read_bytes()
    if digest is not None:
        require(hashlib.sha256(data).hexdigest() == digest, "Changed dispatch or observation")
    return json.loads(data)


def context(obs):
    frame = obs["frame"][-1]
    pixels = bytes(pixel for column in zip(*frame, strict=True) for pixel in column)
    key = [obs["levels_completed"], [len(frame), len(frame[0])],
           hashlib.sha256(pixels).hexdigest(), sorted(obs["available_actions"])]
    return hashlib.sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()


def source_policies(learning, training, boundary, *, only_policies=False, initial=None):
    """Bind each available scope to the last verified publication for that scope."""
    sources = load(learning / "source-policies.json")
    published, jobs, releases = {}, set(), []
    require(sources, "No source trajectory")
    for row in sources:
        require({row["origin"], row["available_after"]} <= training and row["actions"] > 0,
                "Unknown source endpoints")
        if "job" in row:
            name = row["job"]
            require(re.fullmatch(r"job-[0-9]{6,}", name) and name not in jobs, "Invalid source job")
            jobs.add(name)
        if row["result"] != "published":
            require(not row.get("publication"), "Unverified source publication")
            continue
        job = learning / row["job"]
        result = load(job / "assessment.json")
        data = load(job / "policy-publication.json")
        corpus = load(job / "policy-corpus.json")
        events = set(corpus["events"])
        manifest = load(job / "input/manifest.json", data["input_sha256"])
        require(manifest["job_id"] == row["job"] and result["kind"] == "policy"
                and result["result"] == "published" and result["status"]["code"] in (0, 10)
                and data["snapshot"] == manifest["evidence_snapshot_id"] == "policy-" + result["key"]
                and data["input_sha256"] == result["status"]["frozen_search"]["manifest"]
                and data["publication"] == result["publication"] == row["publication"]
                and data["available_after"] == row["available_after"]
                and len(corpus["episodes"]) == row["episodes"] > 0 and data["policies"]
                and events <= training, "Inconsistent source job or publication")
        releases.append(data["publication"])
        for policy in data["policies"]:
            body = policy["body"]
            require(policy["publication"] == releases[-1] and policy["available_after"] == row["available_after"]
                    and policy["model"] == corpus["model"] and policy["definition"] in body["definitions"]
                    and policy["training"] and set(policy["training"]) <= events,
                    "Source policy is not supported by its training corpus")
            published[body["scope"]] = policy
    if only_policies:
        require(releases and initial == releases[-1]
                and jobs == {p.name for p in learning.glob("job-*") if p.is_dir()},
                "Policy-only evaluation includes unrelated work or has no verified publication")
    if releases:
        require(boundary["publication"] == releases[-1], "Source release changed before target")
    return published


def verify_step(before, event, decision, check, source, training, local, withdrawn, *, published=None):
    action, ref = event["action"], event["event_id"]
    d, result = decision["target_revalidation"], check["target_revalidation"]
    require(type(decision["frozen_relation_version"]) is int and decision["frozen_relation_version"] == 1
            and decision["command_id"] == event["command_ref"] and decision["before_ref"] == event["before_ref"]
            and event["before_ref"] in local and ref not in local and ref not in training
            and d["source"] == source and d["context"] == context(before)
            and d["withdrawn"] == sorted(withdrawn) and result["event"] == ref
            and action == d["action"] == d["choice"]["action"] == decision["action"] == check["action"]
            and action["id"] in before["available_actions"], "Target dispatch or source boundary changed")
    candidate, active = d["candidate"], d["activated"]
    policy = decision.get("relation_policy")
    feedback = check.get("relation_policy_feedback")
    require(type(active) is bool and active == (policy is not None) == (feedback is not None)
            and feedback == result["feedback"], "A prediction cannot settle an unexecuted policy")
    require(all(offer["control"] is False and candidate and offer["action"] == candidate["action"]
                for offer in d["offers"]), "A source policy acquired control")
    selected = d["choice"]["source"] == "relation_policy"
    if selected:
        require(active and d["choice"]["control"] is False and any(
            o["question"] == d["choice"]["question"] for o in d["offers"]), "Unqualified source selection")
    if candidate:
        require(candidate["kind"] == "target_revalidation" and candidate["scope"] == "hypothesis"
                and candidate["policy_scope"] not in withdrawn and candidate["context"] == d["context"]
                and set(candidate["reads"]) <= local and local.isdisjoint(training)
                and candidate["action"]["id"] in before["available_actions"]
                and candidate["action"]["id"] not in (0, 7), "Invalid local policy binding")
        if published is not None:
            origin = published.get(candidate["policy_scope"])
            require(origin and all(origin[k] == candidate[k] for k in ("publication", "definition"))
                    and (not active or all(origin[k] == policy[k] for k in ("training", "available_after"))),
                    "Target proposal does not match a frozen policy")
    next_withdrawn = set(withdrawn)
    for row in check["relation_policy_invalidations"]:
        require(row["event"] == ref and row["expected_from"] in training, "Unrelated source conflict")
        if published is not None:
            origin = published.get(row["scope"])
            require(origin and all(origin[k] == row[k] for k in ("publication", "definition"))
                    and row["expected_from"] in origin["training"], "Conflict concerns a different source policy")
        next_withdrawn.add(row["scope"])
    counts = Counter(ordinary=1, candidates=int(bool(candidate)), dispatched=int(active), primary=int(selected))
    if active:
        task = decision["public_relation_task"]
        require(candidate and d["offers"] and policy["purpose"] == task["obligation"]["purpose"] == candidate
                and policy["definition"] == candidate["definition"] == feedback["definition"]
                and policy["publication"] == candidate["publication"]
                and policy["training"] and set(policy["training"]) <= training
                and policy["available_after"] in training and policy["baseline_action"] == d["baseline"]
                and policy["changed_action"] is (action != d["baseline"])
                and task["action"] == action == candidate["action"] == feedback["claim_scope"]["action"]
                and feedback["event"] == ref == feedback["claim_scope"]["event"],
                "Changed policy evidence or command")
        refuted = feedback["claim_scope"]["claim"] == "refuted"
        require(refuted == (feedback["result"] == "withdrawn"), "Refuted policy was retained")
        if refuted:
            next_withdrawn.add(candidate["policy_scope"])
        counts.update(changed_primary=int(selected and policy["changed_action"]), refuted=int(refuted))
    require(result["withdrawn"] == sorted(next_withdrawn), "Target withdrawal history changed")
    return next_withdrawn, counts


def audit(root):
    learning = root / "learning"
    session = load(learning / "session.json")
    require(session["frozen"] is True and session["frozen_relation_version"] == 1, "Not a frozen target run")
    boundary = load(learning / "evaluation-boundary.json")
    source = boundary["knowledge_sha256"]
    run = load(root / "public-run.json")
    learned = run["learned"]
    require(source and source == learned["frozen_before"] == learned["frozen_after"], "Changed source knowledge")
    prior_rows = load(root / "prior-events.json")
    training = {row["event_id"] for row in prior_rows}
    require(training and len(training) == len(prior_rows), "Missing or duplicated source evidence")
    published = source_policies(learning, training, boundary,
                                only_policies=session.get("prior_relation_policies_only", False),
                                initial=run["prior_publication"])
    local, withdrawn, counts = set(), set(), Counter()
    prior = before = None
    for row in sorted((load(p) for p in (root / "events").glob("*.json")), key=lambda e: e["sequence"]):
        ref = row["event_id"]
        require(row["completion"] == "confirmed" and row["before_ref"] == prior and ref not in training | local,
                "Broken target receipt chain")
        blob = row["response_blob"]
        after = load(root / "blobs" / blob, blob)
        action = row["action"]
        reply = after["action_input"]
        require(reply["id"] == action["id"] and (reply["id"] != 6 or all(
            action[k] == reply["data"][k] for k in ("x", "y"))), "Changed action parameters")
        if action["id"] != 0:
            name = row["command_ref"] + ".json"
            decision = load(root / "decisions" / name, row["dispatch"]["decision_sha256"])
            check = load(root / "checks" / name)
            withdrawn, step = verify_step(before, row, decision, check, source, training, local, withdrawn,
                                          published=published)
            counts.update(step)
        local.add(ref)
        prior, before = ref, after
    require(counts["ordinary"] > 0, "No target interventions")
    return dict(source=source, source_events=len(training), source_scopes=len(published),
                target_events=len(local), withdrawn=sorted(withdrawn),
                **counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    print(json.dumps(audit(parser.parse_args().public), sort_keys=True))
