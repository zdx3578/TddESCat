"""Verify every archived pre-action input and reconstruct each strict candidate.

This is a conditional replay, not a retroactive issue, payment or confirmation.
No role can gain permission from the occurrence proxies used in this audit.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from scripts.v21_effect_tasks import EffectAudit, phase
from scripts.v22_generated_reads import original, Prefix
from scripts.v22_operational import require
from scripts.v22_placement_images import solve, LIMIT
from scripts.v22_step_readings import endpoint
from tests.bench.v22_whole_history import HISTORY

PIN = "33a6263c0d21d6b27eb53534bf580366126265b2315aee69ca114d468c23b919"


def necessary(prior, samples, issue):
    action, forecast = issue["action"], issue["forecast"]
    require(action == forecast["command"] and action[0] in prior["available_actions"], "illegal dispatch")
    if action[0] == 7:
        return "isolated", []
    initial = np.asarray(prior["frame"][-1], dtype=np.uint8)
    changes = endpoint(forecast, initial)
    if not changes:
        return "empty", []
    same = [s for s in samples if s.command == action]
    if len({len(s.windows) for s in same}) < 2:
        return "fixed_or_new", []
    if any(not s.words for s in same):
        return "missing_group", []
    origins = [s.event if s.words else None for s in samples]
    end = {1+x+y*initial.shape[1]: b for x, y, _, b in changes}
    result = solve(Prefix(samples, initial, None), action, range(len(samples)), [LIMIT], contextual=True,
                   groups=origins, timing=True, contacts=True, indexed=True, invert=True, ordered=True, endpoint=end)
    if result is None:
        return "incomplete", []
    claims = []
    for fit in result["fits"]:
        if fit["status"] != "defined":
            continue
        a, b = fit["prior"], fit["value"]
        held = {1+x+initial.shape[1]*y for x, y, u, v in changes if (u, v) == (a, b)}
        targets = set(fit["targets"])
        if not held or not held < targets:
            continue
        added = targets-held
        occupied = {i for i in added for s in samples if s.command[0] == action[0] and i in s.edits
                    and s.prior[i-1] == a}
        claims.append(dict(prior=a, value=b, held=sorted(held), targets=sorted(targets), added=sorted(added),
                           foreign=sorted(added.intersection(end)), occupied=sorted(occupied)))
    return ("candidate" if claims else "no_strict_fit"), claims


def previous_ports(samples, frame, command, site):
    """Fixed addresses that already explain every eligible observation at this site."""
    pre = Prefix(samples, np.asarray(frame, dtype=np.uint8), None)
    shared = {role[0] for role, _ in pre.groups()}
    rows = [s for s in samples if s.command[0] == command[0] and s.prior[site-1] == pre.current[site-1]]
    require(rows, "occupied target has no prior evidence")
    for sample in rows:
        shared = {j for j in shared if sample.prior[j-1] == sample.windows[-1][site-1]}
    return dict(site=site, observations=len(rows), matches=len(shared),
                values=sorted({int(pre.current[j-1]) for j in shared}))


def trace(source, rows, counts, found):
    history, audit, previous = [], EffectAudit(), None
    n = sequence = 0
    clock = -1
    with gzip.open(source) as stream:
        for raw in stream:
            order = json.loads(raw)
            if order["kind"] == "window":
                require(order["number"] == n, "wrong public window")
                continue
            reset = order["kind"] == "reset"
            n += not reset
            sequence += 1
            require((reset or order["kind"] == "dispatch") and order["number"] == n, "wrong event order")
            if not reset:
                record = json.loads(next(rows))
                before, prior = previous
                require(record["before"] == before["event_id"] and record["authority"] is False and
                        record["issue"] == sha256(raw.rstrip(b"\n")).hexdigest(), "detached original issue")
                command = order["value"]["action"]
                reason, claims = necessary(prior, history, order["value"])
                require(claims == record["claims"], "changed strict target or historical assignment")
                if claims:
                    for claim in claims:
                        claim["alternatives"] = [previous_ports(history, prior["frame"][-1], command, j)
                                                 for j in claim["occupied"]]
                    action = dict(id=command[0])
                    if command[0] == 6:
                        action.update(x=command[1], y=command[2])
                    _, relations, end = audit.prepare(record["base"], previous, action)
                    blank = dict(phase=phase(None), writes=[], holds=[], conflicts=[], proofs=[], full=False, closed=True)
                    reason = "blank" if end is None and relations == [blank] else "prior_obligations"
                else:
                    require(record["base"] is None, "unexpected historical learner")
                require(reason == record["reason"], "changed eligibility")
                counts[reason] += 1
                counts["actions"] += 1

            # No new frame has participated in the eligibility decision.
            raw_reply = next(stream)
            reply, paid = json.loads(raw_reply), json.loads(next(stream))
            data = reply["value"]
            require(reply["kind"] == "receipt" and paid["kind"] == "settlement"
                    and reply["number"] == paid["number"] == n
                    and clock < order["time_ns"] < reply["time_ns"] < paid["time_ns"], "crossed archive")
            clock = paid["time_ns"]
            seal = sha256(raw_reply.rstrip(b"\n")).hexdigest()
            event = dict(event_id=seal, sequence=sequence, response_blob=seal)
            if not reset:
                require(data["action_input"] == dict(id=command[0], data=dict(x=command[1], y=command[2])
                                                     if command[0] == 6 else {}), "crossed command")
                event["before_ref"] = before["event_id"]
                continuous = (command[0] != 7 and not data["full_reset"] and data["state"] == prior["state"]
                              == "NOT_FINISHED" and data["levels_completed"] == prior["levels_completed"])
                require(continuous is paid["value"]["continuous"], "changed boundary")
                initial = np.asarray(prior["frame"][-1], dtype=np.uint8).ravel()
                frames = np.asarray(data["frame"], dtype=np.uint8).reshape(-1, len(initial))
                for claim in claims:
                    truth = set((np.flatnonzero((initial == claim["prior"]) & (frames[-1] == claim["value"]))+1).tolist())
                    found.append(dict(source=source.name, number=n, issue=record["issue"], reason=reason, **claim,
                                      exact=truth == set(claim["targets"]), correct=len(truth.intersection(claim["added"])),
                                      authority=False))
            if reset or not continuous:
                history.clear()
                audit.reset()
            else:
                counts["continuous"] += 1
                history.append(original(event, command, initial, frames))
                src = dict(event_id=seal, before_id=before["event_id"])
                audit.history.append((tuple(command), src, prior["frame"][-1], data["frame"]))
            previous = event, data
        require(n == 300, "incomplete action batch")


def replay(path):
    sources = sorted(HISTORY.glob("*.jsonl.gz"))
    require(len(sources) == 25 and sha256(b"".join(sha256(p.read_bytes()).digest() for p in sources)).hexdigest() == PIN,
            "unrecognized public signatures")
    counts, found = Counter(), []
    with path.open("rb") as rows:
        for source in sources:
            trace(source, rows, counts, found)
        require(next(rows, None) is None and counts["actions"] == 7500 and counts["continuous"] == 6954,
                "changed public coverage")
    return dict(archive=PIN, replay=sha256(path.read_bytes()).hexdigest(), counts=counts, claims=found, authority=False)


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), ensure_ascii=False, sort_keys=True))
