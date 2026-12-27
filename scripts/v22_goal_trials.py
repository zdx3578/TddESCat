"""Regrade a single, sealed command and its independent public fork against every obligation."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.v14_public_prefix import read_public_file
from scripts.v22_health import checked_changes, identity, observe, rate, require
from scripts.v22_operational import action
from scripts.v22_receipts import held_targets, make_pairs


def frozen_group(ticket, frame, command):
    """Merge aliases only at the same coordinate and value. Never infer an implicit hold."""
    claims = (ticket.get("operational") or {}).get("claims", ())
    obligations, owners = {}, {}
    for claim in claims:
        require(claim["command"] == command and identity(claim["targets"]) == claim["target"]
                and claim["supplier"] not in owners, "changed or repeated issued obligation")
        terms = checked_changes(claim["targets"], frame, holds=True)
        require(any(a != b for _, _, a, b in terms), "empty issued goal")
        owners[claim["supplier"]] = claim["target"]
        for term in terms:
            require(obligations.setdefault(term[:2], term) == term, "opposed issued members")
    for x, y, old in held_targets(ticket, frame):
        require(0 <= x < frame.shape[1] and 0 <= y < frame.shape[0], "hold outside public frame")
        term = (x, y, old, old)
        require(obligations.setdefault((x, y), term) == term, "goal overwrites an explicit hold")
    windows = ticket["generation"]["ordered"]["windows"]
    process = [sorted(map(tuple, window)) for window in windows]
    targets = sorted(obligations.values())
    return dict(problem=identity(targets), targets=targets, suppliers=owners, process=process,
                obligation=identity([targets, process]), command=command)


def score_group(group, before, frames):
    """A reported process is tested separately, even when its endpoint is unchanged."""
    actual = [np.asarray(f, dtype=np.uint8) for f in frames]
    require(actual and all(f.shape == before.shape for f in actual), "unreadable group")
    final = actual[-1]
    failed, held, changed = [], 0, 0
    for x, y, old, new in group["targets"]:
        require(int(before[y, x]) == old, "wrong preimage at group settlement")
        value = int(final[y, x])
        if value != new:
            failed.append(dict(point=[x, y], expected=new, observed=value,
                               kind="hold" if old == new else "change"))
        elif old == new:
            held += 1
        else:
            changed += 1
    phase, process, actual_digest = None, None, None
    if group["process"]:
        _, phases, _ = observe(before, actual)
        readings = [sorted(window) for window in phases]
        actual_digest = identity(readings)
        expected = group["process"]
        phase = next((i for i, (left, right) in enumerate(zip(expected, readings), 1)
                      if left != right), None)
        if phase is None and len(expected) != len(readings):
            phase = min(len(expected), len(readings))+1
        process = phase is None
    return dict(endpoint=not failed, hits=changed+held, members=len(group["targets"]), held=held, changed=changed,
                first_wrong=failed[0] if failed else None, process=process, first_phase_error=phase,
                actual_process=actual_digest, hit=not failed and process is not False)


def compare_group(group, before, evidence, replies, original):
    """Only the exact original observation at a reproduced prefix can support an attribution."""
    names = ("selected", "alternative")
    require(set(evidence) == set(replies) == set(names), "missing branch result")
    for field in ("guid", "card"):
        require(evidence["selected"][field] and evidence["alternative"][field]
                and evidence["selected"][field] != evidence["alternative"][field], "reused branch environment")
    if any(evidence[k]["status"] != "aligned" for k in names):
        return dict(verdict="incomparable", reason="unaligned")
    for key in names:
        require(replies[key] and evidence[key]["receipt"] == identity(replies[key]), "crossed branch receipt")
    if original != replies["selected"]:
        return dict(verdict="incomparable", reason="original_not_reproduced")
    results = {k: score_group(group, before, replies[k]["frame"]) for k in names}
    a, b = (results[k]["hit"] for k in names)
    verdict = ("both" if b else "selected_only") if a else ("alternative_only" if b else "neither")
    return dict(verdict=verdict, arms=results)


def _sealed_group(public, row, prior, ledger, by_command):
    raw, _ = read_public_file(public, Path("decisions")/(row["command"]+".json"))
    require(sha256(raw).hexdigest() == row["decision"], "unsealed fork consumer")
    decision = json.loads(raw)
    require(decision["before_ref"] == row["before"] and decision["command_id"] == row["command"]
            and list(action(decision["action"])) == row["action"], "borrowed fork decision")
    plans = make_pairs(decision, prior, row["step"], row["prefix"])
    for p in plans:
        p.update(decision_sha256=row["decision"], command=row["command"])
    require(plans == by_command[row["command"]], "lost holds, sources or contrasts in intervention")
    ticket = decision["adjacent_effect"]
    group = frozen_group(ticket, np.asarray(prior["frame"][-1], dtype=np.uint8), row["action"])
    primary = ticket["operational"]["primary"]
    if primary is not None:
        require(any(u["event"] == row["event"] and u["primary"] and u["supplier"] == primary
                    for u in ledger.uses), "unpaid early contrast")
    return group, primary


def summarize_trials(trials):
    """One comparison per prefix/commands/demand. Only the early deletion tests distinct control."""
    seen, changed, counted = set(), set(), set()
    all_pairs, early = Counter(), Counter()
    for case in trials:
        key = identity([case["prefix"], case["command"], case["alternative"], case["obligation"]])
        require(key not in seen and case["alternative"] != case["command"], "repeated pair or same command")
        seen.add(key)
        verdict = case["verdict"]
        require(verdict in {"selected_only", "both", "alternative_only", "neither", "incomparable"},
                "unknown group outcome")
        all_pairs[verdict] += 1
        if not case["early"]:
            continue
        require(case["event"] not in counted, "more than one early deletion per issued event")
        counted.add(case["event"])
        early[verdict] += 1
        if verdict == "selected_only":
            changed.add(case["event"])
    n = sum(early.values())-early["incomparable"]
    return dict(pairs=len(seen), all_outcomes=dict(all_pairs), early=dict(early),
                unique_events=len(changed), comparable=n,
                selected_only=rate(early["selected_only"], n),
                net_gain=rate(early["selected_only"]-early["alternative_only"], n))


def review_interventions(root, public, game, ledger, report, links, observations):
    """Run inside v22_fork_review.review's on_game callback. No solver or HTTP requests."""
    from scripts.v22_forks import fixtures, read_arm
    from tests.bench.v22_object_closure import verified_handoffs

    handoffs = verified_handoffs(game, ledger, report, links, observations)
    scheduled = read_public_file(root, "scheduled.json")[0]
    items = list(fixtures(game, observations, ledger.pairs))
    require(sha256(scheduled).hexdigest() == report["seal"] and json.loads(scheduled) == items,
            "changed intervention order or target")
    by_command = {r["command"]: [] for r in ledger.rows}
    for p in ledger.pairs:
        by_command[p["command"]].append(p)
    identities = set()
    groups, results, trials = {}, {}, []
    for i, (item, arm) in enumerate(zip(items, report["arms"], strict=True)):
        j = item["index"]
        source = observations[j]
        row = ledger.rows[source["step"]-1]
        prior = observations[j-1]["response"]
        require(row["event"] == source["event"] and row["prefix"] == item["prefix"]
                and row["command"] == source["command"] and arm["index"] == i,
                "intervention crossed original event")
        if j not in groups:
            groups[j] = _sealed_group(public, row, prior, ledger, by_command)
        group, primary = groups[j]
        evidence, replies = {}, {}
        for side in ("selected", "alternative"):
            path = root/side/(str(i)+".jsonl.gz")
            require(path.resolve(strict=True).is_relative_to(root.resolve()), "external fork file")
            evidence[side], replies[side] = read_arm(game, observations[:j], item[side], path, report["seal"])
            for field in ("card", "guid"):
                tag = (field, evidence[side][field])
                require(tag[1] and tag not in identities, "reused intervention environment")
                identities.add(tag)
        require(evidence == arm["evidence"] and arm["selected_reproduced"] is
                (replies["selected"] == source["response"]), "misassigned branch result")
        verdict = compare_group(group, np.asarray(prior["frame"][-1], dtype=np.uint8), evidence, replies,
                                source["response"])
        early = any("early" in p["reasons"] and primary in p["suppliers"] for p in item["tasks"])
        if early:
            require(row["comparisons"]["early"] == item["alternative"], "different supplier ablation")
        trial = dict(step=row["step"], event=row["event"], prefix=row["prefix"], command=row["action"],
                     alternative=item["alternative"], early=early, obligation=group["obligation"],
                     process=bool(group["process"]), members=len(group["targets"]),
                     suppliers=sorted(group["suppliers"]), plans=[p["id"] for p in item["tasks"]], **verdict)
        trials.append(trial)
        if early:
            results[row["event"]] = trial
    revised = []
    for path in handoffs["paths"]:
        child = path["reuse"]
        if not (child and child["difference"] and child["role"] == "positive" and child["moved"]):
            continue
        pair = results.get(child["event"])
        verdict = (pair["verdict"] if pair and child["primary"] and child["supplier"] in pair["suppliers"]
                   else None)
        revised.append(dict(parent=path["program"], failure=path["event"], child=child["program"],
                            event=child["event"], independent_comparison=verdict))
    return dict(version=1, game=game, tasks=["27", "28", "78"], trials=trials, revisions=revised,
                excluded=len(report["excluded"]), causal_authority=False, **summarize_trials(trials))
