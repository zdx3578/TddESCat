"""Reconstruct prospective whole questions and both observations from public history.

The archive is a fixed competitor. An award to a different command has
no counterfactual receipt. No chronology here measures causal control.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from
import sys

import numpy as np

from scripts import v22_recursive_trials as audit
from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, require
from tests.bench.v22_whole_history import HISTORY, SUMMARY, MENU, rows


def history():
    prefix = bytearray()
    check = sha256()
    for game, path in enumerate(sorted(HISTORY.glob("*.jsonl.gz")), 1):
        for record in rows(path, game, prefix):
            check.update(record)
            _, tick, button, x, y, _, n = unpack_from("<7i", record)
            _, _, segment, menu = unpack_from("<4i", prefix, len(prefix)-16)
            frames = np.frombuffer(record, dtype=np.uint8, offset=28).reshape(n, 4096)
            yield (game, segment), tick, menu, (button, x, y), frames
    require(check.hexdigest() == SUMMARY and sha256(prefix).hexdigest() == MENU, "mutated inputs")


def replay(stream, *, version=2):
    ledger, groups, known, samples = {}, {}, set(), []
    counts = Counter()
    sample_uses = {}
    previous = None
    for batch, tick, menu, command, frames in history():
        before, event = f"{batch[0]}/{tick-1}", f"{batch[0]}/{tick}"
        if batch != previous:
            ledger, groups, known, samples = {}, {}, set(), []
            previous, anchor = batch, before
        else:
            require(samples[-1].event == before and np.array_equal(samples[-1].windows[-1], frames[0]),
                    "nonadjacent prefix")
        raw = json.loads(next(stream))
        require(raw["event"] == event, "wrong event")
        counts["events"] += 1
        commands = [c for c in sorted(known) if menu >> c[0] & 1]
        plan = dict(before=before, anchor=anchor, mode="full", reads=[anchor]+[s.event for s in samples],
                    protection=dict(remaining=301-tick))
        trial = audit.propose(ledger, plan, samples, frames[0], commands, None, groups, version=version)
        require(digest(raw["trial"]) == digest(trial), f"{event} unverified use")
        observation = original(dict(event_id=event, before_ref=before), list(command), frames[0], frames[1:])
        known.add(command)
        groups[event] = event if observation.words else None
        samples.append(observation)
        if trial is None:
            require(raw["result"] is raw["paid"] is None, "unrequested service")
            continue
        counts["offers"] += 1
        if version == 2:
            entries = trial["proof"]["substitutions"]
            counts["proposed_exchanges"] += len(entries)
            counts["available_exchanges"] += sum(item["active"] for item in entries)
            counts["incorporated"] += bool(trial["substituted_position"])
        counts["column_"+str(trial["column"])] += 1
        counts["stage_"+trial["stage"]] += 1
        result = raw["result"]
        selected = list(action(result["ar"]["choice"]["action"]))
        issued = audit.admission(result["ar"], dict(plan, whole_trial=trial), selected)
        require(issued == result["admission"] and selected == result["selected"]
                and issued["without"] == list(command), "altered removal")
        contracts = [c for c in result["contracts"] if "whole_probe" in c]
        require(len(contracts) == int(issued["served"]) and
                (not contracts or contracts[0]["whole_probe"] == audit.probe_for(before, trial)), "wrong assignment")
        counts["changed_command"] += issued["changed"]
        counts["changed_question"] += issued["changed_question"]
        counts["ranked"] += issued["ranked"]
        if selected != list(command):
            require(raw["paid"] is None, "invented receipt")
            counts["unobserved"] += 1
            continue
        body = dict(before=before, selected=selected, reads=plan["reads"], whole_trial=trial, whole_admission=issued)
        order = dict(body, seal=digest(body))
        require(digest(order) == digest(raw["paid"]["order"]), "altered seal")
        measured = audit.measure(order, event, "continuous", {"frame": frames[1:]}, groups, frames[0])
        payment = dict(event=event, selected=selected, whole_trial=measured)
        require(digest(payment) == digest(raw["paid"]["receipt"]), "altered payment")
        audit.retain(ledger, order, dict(payment, boundary="continuous"))
        counts["served"] += issued["served"]
        counts[measured["status"]] += 1
        for check in measured.get("substitutions", []):
            key = "exchange_"+check["status"]+"_"+measured["status"]
            counts[key] += 1
            if check["position"] == trial["substituted_position"]:
                counts["used_"+key] += 1
            item = next(p for p in trial["proof"]["substitutions"] if p["position"] == check["position"])
            sample_uses.setdefault(key, dict(event=event, sources=trial["sources"], command=selected,
                                             paths=trial["paths"], observed=measured["supports"],
                                             exchange=item, receipt=check))
        if measured["gain"] is not None:
            counts["external"] += 1
            counts["abstracted"] += measured["actual"] == trial["abstracted"]
            counts["compact"] += measured["actual"] == trial["predicted"]
            counts["expanded"] += measured["actual"] == [*map(bool, trial["proof"]["outputs"]),
                                                         bool(set.intersection(*map(set, trial["proof"]["outputs"])))]
            counts["net"] += measured["gain"]
            counts[trial["stage"]+"_"+measured["status"]] += 1
            counts["independent_column_"+str(trial["column"])] += 1
            key = str(trial["column"])+"_"+trial["stage"]+"_"+measured["status"]
            sample_uses.setdefault(key, dict(event=event, sources=trial["sources"], command=selected,
                                             paths=trial["paths"], observed=measured["supports"], edits=trial["edits"]))
        if counts["events"] % 100 == 0:
            print("reviewed", counts["events"], flush=True, file=sys.stderr)
    require(not stream.read(1) and counts["events"] == 6954 and counts["expanded"] == counts["compact"]
            and counts["net"] == counts["compact"]-counts["abstracted"], "incomplete or altered service")
    return dict(counts=counts, examples=sample_uses, authority=False)


def compare_versions(old, new):
    """Supplementary check after each version's independent replay.

    Exclude repeated frame/command pairs even across segments of the
    continuous archive. This is still a development sample.
    """
    seen, counts, first = {}, Counter(), {}
    for (batch, tick, _, command, frames), left, right in zip(history(), old, new, strict=True):
        previous, current = json.loads(left), json.loads(right)
        event = f"{batch[0]}/{tick}"
        require(previous["event"] == current["event"] == event, "mispaired prefixes")
        key = (batch[0], command, sha256(frames[0].tobytes()).digest())
        repeated = seen.setdefault(key, event) != event
        counts["inputs"] += 1
        counts["repeats"] += repeated
        a, b = previous["trial"], current["trial"]
        if not a or not b:
            require(a is b is None, "changed offers")
            continue
        require(a["version"] == 1 and b["version"] == 2, "wrong version pair")
        check = ("command", "stage", "paths", "column", "sources", "predicted", "abstracted")
        require(all(a[k] == b[k] for k in check), "changed question or answer")
        require(previous["result"]["selected"] == current["result"]["selected"], "changed action")
        counts["offers"] += 1
        if not previous["paid"] or not current["paid"]:
            require(previous["paid"] is current["paid"] is None, "changed settlement")
            continue
        origin = previous["paid"]["receipt"]["whole_trial"]
        answer = current["paid"]["receipt"]["whole_trial"]
        require(all(origin[k] == answer[k] for k in ("served", "status", "actual", "gain", "supports")),
                "changed original receipt")
        if answer["served"]:
            name = ("repeat_" if repeated else "first_") + answer["status"]
            counts[name] += 1
            if b["substituted_position"]:
                name = "used_" + b["stage"] + "_" + name
                counts[name] += 1
                first.setdefault(name, dict(event=event, prior=seen[key], sources=b["sources"]))
    return dict(counts=counts, examples=first)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--version", type=int, choices=(1, 2), default=2)
    parser.add_argument("--compare-v1", type=Path)
    args = parser.parse_args()
    with args.path.open("rb") as source:
        report = replay(source, version=args.version)
        if args.compare_v1:
            require(args.version == 2, "supply version two as primary input")
            with args.compare_v1.open("rb") as baseline:
                source.seek(0)
                report["paired"] = compare_versions(baseline, source)
        print(json.dumps(report, indent=2, sort_keys=True))
