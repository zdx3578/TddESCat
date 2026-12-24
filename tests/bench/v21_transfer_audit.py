"""Verify public transfer ledgers and recompute eligible interventions without an SDK."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reference_issue(references, length):
    """Compare full public trajectories, including reset. A failed baseline cannot lose a goal."""
    first, *others = references
    if any(test != first for test in others):
        return "reference_unstable"
    status, trace = first
    if status != "reached":
        return "reference_" + status
    if len(trace) != length + 1:
        return "reference_ended_early"
    return None


def settle_chain(chain, references, probes, screens):
    """Each probe consists of a committed variant and two independently collected traces."""
    require(len(references) == 3, "missing reference")
    blocked = reference_issue(references, len(chain))
    status, trace = references[0]
    stable = all(test == references[0] for test in references) and status in ("reached", "below")
    counts = Counter(chains=1, fresh_attempts=len(references),
                     fresh_reached=sum(test[0] == "reached" for test in references),
                     stable_success=int(stable and status == "reached"),
                     stable_below=int(stable and status == "below"), eligible_chains=int(not blocked))
    steps = [] if blocked else [dict(position=position, action=action, replacements=Counter())
                                for position, action in enumerate(chain, 1)]
    families, excluded = defaultdict(Counter), Counter()
    seen = set()
    for variant, first, second in probes:
        position, alternate, family = (variant[name] for name in ("position", "substitute", "family"))
        key = position, tuple(alternate) if alternate is not None else None
        require(1 <= position <= len(chain) and key not in seen, "invalid or duplicate intervention")
        seen.add(key)
        purpose = "delete" if alternate is None else "replace"
        counts["attempted_" + purpose] += 1
        category = first[0] if first == second else "unstable"
        reason = blocked
        if not reason and category not in ("below", "reached"):
            reason = "variant_" + category
        if not reason and first[1][:position] != trace[:position]:
            reason = "variant_prefix_mismatch"
        if reason:
            counts["excluded_" + purpose] += 1
            excluded[reason] += 1
            if not blocked:
                steps[position-1]["excluded_" + purpose] = True
            continue
        counts[purpose] += 1
        counts[purpose + "_" + category] += 1
        families[family][category] += 1
        record = steps[position-1]
        if alternate is None:
            record["delete"] = category
        else:
            record["replacements"][category] += 1
            if category == "reached":
                identical = screens[first[1][position]] == screens[trace[position]]
                counts["successful_same_frames" if identical else "successful_other_frames"] += 1
                record.setdefault("successful", []).append(dict(action=alternate, same_frames=identical))
    for record in steps:
        retained = record["replacements"]
        if retained["reached"]:
            counts["positions_with_substitute"] += 1
        elif retained and not record.get("excluded_replace"):
            counts["positions_all_tested_below"] += 1
    counts["fresh_single_irreducible"] = int(not blocked and counts["delete_below"] == len(chain))
    return dict(counts=counts, families=families, steps=steps, statuses=[test[0] for test in references],
                stable=stable, exclusion=blocked, excluded=excluded)


def index_receipt(row, headers, screens):
    """Recreate the public fingerprint. Compare frames independently of the action echo."""
    frames = row["frame"]
    shape = [len(frames), len(frames[0]), len(frames[0][0])]
    require(all(len(frame) == shape[1] and all(len(line) == shape[2] for line in frame)
                for frame in frames), "ragged frame")
    pixels = b"".join(bytes(line) for frame in frames for line in frame)
    header = row["header"]
    prefix = json.dumps([header, shape], sort_keys=True, separators=(",", ":")).encode()
    require(sha256(prefix + pixels).hexdigest() == row["sha256"], "receipt digest")
    index = row["index"]
    require(index == len(headers), "nonsequential receipt")
    headers[index] = header
    screens[index] = (shape, sha256(pixels).digest())


def verify_run(chain, commit, result, headers, reference):
    """Check the actual ordered prefix, exposed menu, echo and first public goal arrival."""
    variant = commit["variant"]
    commands = chain["actions"]
    target = chain["target"]
    common = commit["prefix_receipts"]
    require(commit["serial"] == result["serial"] and commit["game"] == chain["game"]
            and commit["level"] == target and result["time_ns"] >= commit["time_ns"], "trial identity")
    if isinstance(variant, dict):
        position, alternate = variant["position"], variant["substitute"]
        require(common == position and 1 <= position <= len(commands), "invalid intervention position")
        action = commands[position-1]
        require(alternate != action, "unchanged intervention")
        if alternate is None:
            family = "delete"
        elif alternate[0] == 6:
            near = action[0] == 6 and sum(abs(left-right) for left, right in zip(action, alternate)) == 1
            family = "neighbor_click" if near else "historical_click"
        else:
            family = "undo" if alternate[0] == 7 else "discrete"
        require(variant["family"] == family, "intervention family")
        commands = commands[:position-1] + ([] if alternate is None else [alternate]) + commands[position:]
    else:
        require(common == 0, "unexpected reference prefix")
    require(commands == commit["actions"], "changed suffix")
    trace, status = result["receipt_indices"], result["status"]
    require(all(index in headers for index in trace) and len(trace) <= len(commands)+1, "trace length")
    if status in ("below", "reached"):
        require(trace and result["matched"] == common and trace[:common] == reference[:common], "prefix mismatch")
        require(headers[trace[0]]["action_input"]["id"] == 0, "missing initial reset")
        for position, index in enumerate(trace[1:]):
            action, column, row = commands[position]
            before = headers[trace[position]]
            require(before["state"] == "NOT_FINISHED" and before["levels_completed"] < target and
                    (not position or not before["full_reset"]) and action in before["available_actions"],
                    "invalid public prefix")
            data = dict(x=column, y=row) if action == 6 else {}
            require(headers[index]["action_input"] == dict(id=action, data=data), "wrong action echo")
        final = headers[trace[-1]]
        require(result["peak"] == max(headers[index]["levels_completed"] for index in trace), "public peak")
        if status == "below":
            require(len(trace) == len(commands)+1 and final["levels_completed"] < target and
                    final["state"] == "NOT_FINISHED" and (not commands or not final["full_reset"]),
                    "incomplete negative trial")
        else:
            require(len(trace) > 1 and final["levels_completed"] >= target, "missing advance")
    return status, trace


def audit(directory):
    report = json.loads((directory / "summary.json").read_bytes())
    ledger = directory / "transfers.jsonl.gz"
    digest = sha256(ledger.read_bytes()).hexdigest()
    require(digest == report["transfers_sha256"], "transfer log changed")
    headers, screens, totals, families, excluded = {}, {}, Counter(), defaultdict(Counter), Counter()
    marks, comparison, trial_digest = {}, Counter(), sha256()
    chain = pending = None
    sessions = 0
    results = []
    with gzip.open(ledger) as stream:
        for event in map(json.loads, stream):
            kind = event["kind"]
            if kind == "chain":
                require(chain is None and len(event["actions"]) == event["length"], "invalid chain")
                chain, references, probes, half, trials = event, [], [], None, []
            elif kind == "commit":
                sessions += 1
                require(chain and pending is None and event["serial"] == sessions, "commit order")
                pending = event
            elif kind == "receipt":
                require(pending, "uncommitted receipt")
                index_receipt(event, headers, screens)
                marks[event["index"]] = event["sha256"]
            elif kind == "outcome":
                require(pending, "uncommitted outcome")
                trial = verify_run(chain, pending, event, headers, references[0][1] if references else [])
                trials.append((pending, event))
                variant, pending = pending["variant"], None
                if isinstance(variant, str):
                    require(half is None and variant == ("fresh", "repeat", "closing")[len(references)],
                            "reference order")
                    references.append(trial)
                else:
                    require(len(references) == 2, "misplaced variant")
                    if half is None:
                        half = (variant, trial)
                    else:
                        require(half[0] == variant, "unmatched repeats")
                        probes.append((*half, trial))
                        half = None
            elif kind == "result":
                require(chain and pending is None and half is None, "incomplete chain")
                saved = report["results"][len(results)]
                require(saved == {key: value for key, value in event.items() if key not in ("kind", "time_ns")}
                        and all(chain[key] == saved[key] for key in ("game", "step", "target", "length")),
                        "chain summary mismatch")
                checked = settle_chain(chain["actions"], references, probes, screens)
                require(saved["statuses"] == checked["statuses"], "wrong reference outcomes")
                # Keep every reference run, and probes only on qualified references.
                # Session numbers, local receipt indices and clock readings can differ.
                for commit, outcome in trials:
                    if checked["exclusion"] and isinstance(commit["variant"], dict):
                        continue
                    records = [marks[index] for index in outcome["receipt_indices"]]
                    observation = [commit["game"], commit["level"], commit["variant"], commit["actions"],
                                   outcome["status"], outcome["peak"], outcome["matched"], records]
                    trial_digest.update(json.dumps(observation, sort_keys=True, separators=(",", ":")).encode())
                    trial_digest.update(b"\n")
                    comparison.update(sessions=1, receipts=len(records))
                totals.update(checked["counts"])
                excluded.update(checked["excluded"])
                for family, counts in checked["families"].items():
                    families[family].update(counts)
                results.append(dict(game=chain["game"], target=chain["target"], step=chain["step"],
                                    start_level=headers[references[0][1][0]]["levels_completed"]
                                    if references[0][1] else None,
                                    exclusion=checked["exclusion"], counts=checked["counts"]))
                chain = None
            else:
                raise ValueError("unknown ledger event")
    require(chain is pending is None and len(results) == len(report["results"])
            and sessions == report["costs"]["sessions"]
            == 3*len(results) + 2*(totals["attempted_delete"] + totals["attempted_replace"]),
            "incomplete ledger")
    return dict(transfers_sha256=digest, sessions=sessions, unique_receipts=len(headers), counts=totals,
                reference_and_probes=dict(**comparison, sha256=trial_digest.hexdigest()),
                families=families, excluded=excluded, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.directory), indent=2, sort_keys=True))
