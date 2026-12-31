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


def replay(stream):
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
        trial = audit.propose(ledger, plan, samples, frames[0], commands, None, groups)
        require(digest(raw["trial"]) == digest(trial), f"{event} unverified use")
        observation = original(dict(event_id=event, before_ref=before), list(command), frames[0], frames[1:])
        known.add(command)
        groups[event] = event if observation.words else None
        samples.append(observation)
        if trial is None:
            require(raw["result"] is raw["paid"] is None, "unrequested service")
            continue
        counts["offers"] += 1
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


if __name__ == "__main__":
    with Path(sys.argv[1]).open("rb") as source:
        print(json.dumps(replay(source), indent=2, sort_keys=True))
