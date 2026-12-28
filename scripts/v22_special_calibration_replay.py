"""Paired ordered replay of immutable public inputs and the optional native 218 proof.

The original decision, prediction and feedback retain their own digests.
The choice is a separate offline object. It can never enter a game report.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_check, read_public_file
from scripts.v22_health import require
from scripts.v22_special_calibration import ResponseReader, choose, verify_record
from scripts.v22_special_circuit import circuit, mixture
from scripts.v22_special_effects import summarize
from tests.bench.v14_computation_process import digest


def replay(public, evidence):
    require(evidence["kind"] == "ordered_replay", "52 missing ordered replay")
    proof = iter(evidence["rows"])
    reader = ResponseReader(public)
    groups, revisions, steps, paired = {}, {}, [], []
    prior, before, segment = None, None, 0
    census, contributions = {}, defaultdict(list)
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        ref = event["event_id"]
        require(ref not in groups, "52 repeated receipt")
        if not event["action"]["id"]:
            segment += 1
            prior, before = json.loads(public_blob(public, event["response_blob"])), event
            groups[ref] = None
            reader.reset()
            revisions.clear()
            continue
        require(event["before_ref"] == before["event_id"], "52 broken prefix")
        name = event["command_ref"]+".json"
        signed = {}
        for key in ("decision", "prediction"):
            raw = read_public_file(public, key+"s/"+name)[0]
            require(sha256(raw).hexdigest() == event["dispatch"][key+"_sha256"], "52 changed "+key)
            signed[key] = json.loads(raw)
        decision, prediction = signed["decision"], signed["prediction"]
        ticket = decision.get("circuit_prediction")
        if ticket:
            require("response_choice" not in ticket and ticket["before_ref"] == before["event_id"],
                    "52 expected an original prefix")
            job = json.loads(public_blob(public, ticket["model_ref"]))["job"]
            law = mixture(ticket)
            invalid = reader.invalid(before, "dispatch") if law is not None else set()
            expected = choose(ticket, job, reader.labels, law, groups, reader.earlier, invalid)
            native = next(proof, None)
            require(native and (native["event"], native["original"]) == (ref, ticket["digest"]),
                    "52 changed native replay order")
            verify_record(native["choice"], expected)
            frozen = {k: v for k, v in ticket.items() if k != "digest"}
            frozen.update(response_choice=native["choice"])
            frozen.update(digest=digest(frozen))
        # No before-action call above had access to the current response or its confirmation group.
        data = json.loads(public_blob(public, event["response_blob"]))
        check = read_public_check(public, name)
        group = (check.get("coverage") or {}).get("confirmation_group")
        step = len(steps)+1
        steps.append(dict(step=step, event=ref, segment=segment, action=[event["action"]["id"]],
                          group=group, states={"52": "frozen" if ticket else "legacy"}))
        if ticket:
            _, (row,) = circuit(public, event, prior, data, decision, check, prediction, groups, revisions)
            # Reconstruct the new protocol in memory only. The actual prediction
            # and original weight revisions were checked without alteration above.
            source = native["choice"]["source"]
            overlay = dict(event_reads=[*prediction["event_reads"], *([source] if source else [])])
            reader.consume(frozen, job, dict(special_circuit_duty=dict(version=2)), event, overlay,
                           dict(event=ref, response_trial=native["trial"]), groups, row, lambda: before, group)
            row.update(event=ref, step=step, original=row["forecast"], forecast=frozen["digest"])
            paired.append(row)
            if row["trial"]["loss"] is not None:
                index = row["index"]
                by_member = {s["identity"]: s["source"] for s in job["structures"]}
                delta = Counter()
                for member in ticket["members"]:
                    if member["weight_status"] == "supported":
                        probability = member["forecast"]["probabilities"][index]
                        delta[by_member[member["id"]]] += member["weight"]*(ticket["baseline"][index]-probability)
                require(math.isclose(sum(delta.values()), ticket["baseline"][index]-law[index],
                                     abs_tol=1e-12), "52 error attribution differs from mixture")
                for key, shortfall in delta.items():
                    contributions[key].append(shortfall)
                stats = census.setdefault(ticket["model_ref"], dict(
                    classes=dict(Counter(reader.labels[s["event"]] for s in job["samples"])),
                    baseline=ticket["baseline"], steps=[]))
                stats["steps"].append(step)
        reader.remember(event, prior, data)
        groups[ref], prior, before = group, data, event
    require(next(proof, None) is None, "52 orphan native trial")
    report = summarize("52", paired, steps, 5)
    n = report["counts"].get("selected_paired", 0)
    return dict(kind="offline_ordered_replay", actions=len(steps), original_control_gain=None,
                strata=len({r["problem"] for r in paired if r["gain"] is not None}), census=census,
                weighted_observed_mass_shortfall={key: math.fsum(v)/n for key, v in contributions.items()},
                **report)


if __name__ == "__main__":
    _, directory, native = sys.argv
    print(json.dumps(replay(Path(directory), json.loads(Path(native).read_bytes())), ensure_ascii=False,
                     sort_keys=True, indent=2, allow_nan=False))
