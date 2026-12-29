"""Rebuild diagnostic consumption from the worker protocol and its actual readers."""

from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from math import isfinite


CONSUMER_READS_VERSION = 1
# The one combined producer that validated physical calls but overwrote the
# consumer_reads column while constructing its window summary.
LEGACY_COMBINED = "c29594c65600408ab04b87001bdd32e858b4666e2ac2fce457fc2fc2aed425bc"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def published_delivery(computed, producer):
    """Project an independently verified dual-protocol result to its pinned historical wire format."""
    require("followups" in computed and "consumer_reads" in computed, "Missing physical consumer replay")
    if sha256(producer).hexdigest() == LEGACY_COMBINED:
        return {key: value for key, value in computed.items() if key != "consumer_reads"}
    require(b"\nCONSUMER_READS_VERSION = 1\n" in producer, "Unknown combined review protocol")
    return dict(computed, consumer_reads_version=CONSUMER_READS_VERSION)


def audit_delivery(rows, enabled, *, outcomes=False, followups=False, public=None):
    """The caller separately checks paid inputs, worker output and routing arithmetic."""
    head = rows[0]
    require((type(head.get("review_followups_version")) is int and head["review_followups_version"] == 1
             and enabled and public is not None) if followups else "review_followups_version" not in head,
            "Changed follow-up reader protocol")
    consumers = {"reset_boundary", "owner_followup"}
    require(followups or not any(row["kind"] in consumers for row in rows), "Unversioned follow-up read")
    require((type(head.get("review_outcomes_version")) is int and head["review_outcomes_version"] == 1 and enabled)
            if outcomes else "review_outcomes_version" not in head, "Changed window outcome protocol")
    tags = {"review_request", "review_rotation", "review_admission", "review_read"}
    if not enabled:
        require("review_delivery_version" not in head and not any(r["kind"] in tags for r in rows),
                "Unversioned review delivery")
        return None
    require(type(head.get("review_delivery_version")) is int and head["review_delivery_version"] == 1,
            "Missing diagnostic delivery protocol")
    tasks, pending, active, checked, window = {}, {}, {}, {}, {}
    generation, counts, cost, readers = Counter(), Counter(), Counter(), Counter()
    used, routed = set(), set()
    physical, followed = [], set()
    queue, tickets = deque(), defaultdict(deque)
    attempts, timeline, promoted, advanced = {}, {}, {}, {}
    triggered, rotations, wall = [], 0, Counter()
    outcomes_by_window = {}
    next_read = next_receipt = None
    last = 0.
    for row in rows:
        kind, key, now = row["kind"], row.get("obligation"), row["elapsed_seconds"]
        require(type(now) in (int, float) and isfinite(now) and last <= now, "Disordered service clock")
        last = now
        require((next_read is not None) == (kind == "review_read"), "Unpaired diagnostic consumer")
        require((next_receipt is not None) == (kind == "review_admission"), "Unpaired diagnostic admission")
        if kind == "revision":
            require(tasks.pop(key) == row["previous"], "Unexpected obligation revision")
            active.pop(key, None)
            if key in queue:
                queue.remove(key)
        elif kind == "due":
            require(key not in tasks, "Repeated obligation")
            generation[key] += 1
            tasks[key] = task = row["source"]
            if task["kind"] == "window":
                window[task["manifest"]] = key
        elif kind == "review_rotation":
            require(queue and queue[0] == key and key in active and type(row["generation"]) is int
                    and row["generation"] == generation[key], "Changed periodic review order")
            queue.rotate(-1)
            rotations += 1
            source = promoted.pop(key, None)
            if outcomes and source:
                outcomes_by_window[source].update(status="queued_without_completion")
            tickets[key, generation[key]].append(source)
        elif kind == "review_request":
            number, pid, repeat = row["attempt"], row["pid"], row["repeat"]
            require(type(number) is int and number == len(attempts)+1 and type(pid) is int and pid not in pending
                    and type(row["generation"]) is int and key in tasks and generation[key] == row["generation"]
                    and type(repeat) is bool and repeat == (key in active), "Wrong reviewer request")
            proof = None
            if repeat:
                require(tickets[key, generation[key]], "Unscheduled recheck")
                proof = tickets[key, generation[key]].popleft()
            attempts[number] = dict(obligation=key, attempt=number, generation=generation[key],
                                    requested=now, repeat=repeat, source=proof)
            pending[pid] = attempts[number]
        elif kind == "worker_gap":
            sent = pending.pop(row["pid"], None)
            require(bool(sent) == bool(row["current"]), "Missing failed review attempt")
            if sent:
                require(row["current"] == [sent["obligation"], tasks.get(sent["obligation"]), sent["repeat"]]
                        or sent["generation"] != generation[sent["obligation"]], "Worker gap changed its source")
                if sent["repeat"]:
                    tickets[sent["obligation"], sent["generation"]].appendleft(sent["source"])
                    if outcomes and sent["source"]:
                        outcomes_by_window[sent["source"]].update(status="worker_gap", attempt=sent["attempt"])
                counts["lost"] += 1
        elif kind == "checked":
            sent = pending.pop(row["pid"], None)
            number = row["attempt"]
            require(sent and type(number) is int and sent["attempt"] == number and sent["obligation"] == key
                    and row["repeat"] is sent["repeat"] and row["superseded"] is (sent["generation"] != generation[key]),
                    "Unmatched reviewer completion")
            original = active.get(key)
            disposition = ("superseded" if row["superseded"] else
                           "duplicate" if original is not None and checked[original] == row["result"] else "effective")
            next_receipt = (number, key, original, disposition)
            checked[number] = row["result"]
            sent.update(completed=now, disposition=disposition)
            counts[disposition] += 1
            require(all(type(row[k]) in (float, int) and isfinite(row[k]) and row[k] >= 0
                        for k in ("cpu", "elapsed")), "Unmeasured review cost")
            cost[disposition] += row["cpu"]
            wall[disposition] += row["elapsed"]
            if (sent["source"] and not row["superseded"]
                    and tasks.get(window[sent["source"]], {}).get("manifest") == sent["source"]):
                if outcomes:
                    outcomes_by_window[sent["source"]].update(status="rechecked", attempt=number,
                                                                disposition=disposition)
                triggered.append(dict(manifest=sent["source"], obligation=key, attempt=number,
                                      disposition=disposition, moved_forward=advanced[sent["source"]]))
            if not row["superseded"] and not sent["repeat"] and not key.startswith("owners/"):
                queue.append(key)
        elif kind == "review_admission":
            number, name, previous, disposition = next_receipt
            if disposition == "effective":
                active[name] = number
                timeline[number] = attempts[number]
                timeline[number]["effective"] = now
            require(type(row["attempt"]) is int and row["attempt"] == number and row["disposition"] == disposition
                    and (row["previous"] is None or type(row["previous"]) is int)
                    and (row["current"] is None or type(row["current"]) is int)
                    and row["previous"] == previous and row["current"] == active.get(name),
                    "Changed admission or duplicate credit")
            next_receipt = None
        elif kind == "priority_recheck":
            require(queue and queue[-1] == key, "Priority lost its first check")
            queue.rotate(1)
        elif kind == "route":
            name = "settlement/"+row["event"]
            require(name in active, "Route before settlement")
            next_read = (kind, [active[name]])
        elif kind in consumers:
            from tddesc_tools.review_consumers import owner_followup, reset_boundary
            detail = row["evidence"]
            if kind == "owner_followup":
                name = "owners/"+detail["event"]
                require(name in active and type(tasks[name].get("followups")) is int
                        and tasks[name]["followups"] == 1, "Inactive owner diagnosis")
                ids = [active[name]]
                verified = owner_followup(public, tasks[name], checked[ids[0]])
            else:
                a, b = detail["reset"], detail["successor"]
                keys = ("dispatch/"+a, "dispatch/"+b)
                require(all(k in active for k in keys) and tasks[keys[1]]["previous"] == a,
                        "Displaced reset consumer")
                ids = [active[k] for k in keys]
                verified = reset_boundary(public, a, checked[ids[0]], b, checked[ids[1]])
            signature = (kind, *ids)
            require(json.dumps(verified, sort_keys=True) == json.dumps(detail, sort_keys=True)
                    and signature not in followed, "Repeated or altered physical follow-up")
            followed.add(signature)
            physical.append(dict(reader=kind, inputs=ids, evidence=verified, elapsed_seconds=now))
            next_read = kind, sorted(ids)
        elif kind in ("window", "computation_window"):
            if kind == "window":
                name = f"window/{row['start']}/{row['end']}"
            else:
                manifest = row["manifest"]
                name = window[manifest]
                require(tasks[name]["manifest"] == manifest and manifest not in routed
                        and checked[active[name]]["status"] == "verified", "Stale or duplicate inspection order")
                routed.add(manifest)
                selected = row["due_recheck"]
                if outcomes:
                    # Active first checks and a complete profile are mandatory
                    # for the independent computation-window verifier.
                    focus = {r["kind"]: r["source"] for r in row["targets"]}
                    if selected is not None:
                        reason = "already_next" if queue and queue[0] == selected else "advanced"
                        status = "closed_before_rotation"
                    else:
                        reason = "unchanged_focus" if row["previous"] == focus else "no_rotating_target"
                        status = "not_requested"
                    require(row.get("route_reason") == reason and not row["evidence"]["missing_commands"],
                            "Window recheck reason disagrees with available evidence")
                    outcomes_by_window[manifest] = dict(manifest=manifest, window=name, selected=selected,
                                                        reason=reason, status=status, attempt=None)
                    if selected in promoted:
                        outcomes_by_window[promoted[selected]]["status"] = "replaced_before_rotation"
                if selected is not None:
                    require(selected in queue, "Investigation selected an inactive recheck")
                    advanced[manifest] = queue[0] != selected
                    queue.remove(selected)
                    queue.appendleft(selected)
                    promoted[selected] = manifest
            keys = [name]+[prefix+"/"+event for event in tasks[name]["events"] for prefix in ("dispatch","settlement")]
            inputs = sorted(active[k] for k in keys if k in active)
            require(name in active and (kind == "window" or len(inputs) == len(keys)),
                    "Incomplete investigation input")
            next_read = (kind, inputs)
        elif kind == "review_read":
            reader, inputs = next_read
            first = [n for n in inputs if n not in used]
            require(row["reader"] == reader and row["inputs"] == inputs and row["first"] == first
                    and all(type(n) is int for n in row["inputs"] + row["first"]),
                    "Missing or repeated first read")
            for n in first:
                timeline[n].update(first_read=now, reader=reader)
            readers[reader] += len(first)
            used.update(first)
            next_read = None
    require(next_receipt is None and next_read is None and not pending and
            len(attempts) == rows[-1]["physical_attempts"], "Unclosed delivery ledger")
    delayed = [item["first_read"]-item["effective"] for item in timeline.values() if "first_read" in item]
    first = sorted(item["first_read"] for item in timeline.values() if "first_read" in item)
    intervals = [b-a for a,b in zip([0., *first], [*first, last])]
    extra = {}
    if followups:
        eligible = set()
        for name, number in active.items():
            result, task = checked[number], tasks[name]
            if result["status"] != "verified":
                continue
            if task["kind"] == "owners":
                eligible.add(("owner_followup", number))
            elif task["kind"] == "dispatch" and task.get("previous") and result["action"]["id"]:
                prior = active.get("dispatch/"+task["previous"])
                if prior is not None and checked[prior].get("action") == {"id": 0} and checked[prior]["status"] == "verified":
                    eligible.add(("reset_boundary", prior, number))
        require(eligible <= followed, "Missing eligible physical follow-up")
        extra["consumer_reads"] = physical
    if outcomes:
        require(routed == outcomes_by_window.keys(), "Unaccounted computation recommendation")
        for manifest, choice in outcomes_by_window.items():
            if tasks.get(choice["window"], {}).get("manifest") != manifest and choice["status"] != "rechecked":
                choice["status"] = "window_superseded"
        extra.update(followups=list(outcomes_by_window.values()),
                     outcome_counts=dict(Counter(x["status"] for x in outcomes_by_window.values())),
                     advanced_rechecks=sum(x["reason"] == "advanced" and x["status"] == "rechecked"
                                           for x in outcomes_by_window.values()))
    return dict(attempts=len(attempts), completions=len(checked), dispositions=dict(counts), **extra,
                longest_without_new_read_seconds=max(intervals),
                worker_cpu_seconds=dict(cost), first_reads=len(used), readers=dict(readers),
                unread=sorted(set(timeline)-used), currently_unread=sorted(set(active.values())-used),
                max_effective_to_read_seconds=max(delayed, default=None), diagnostic_only=True,
                rotations=rotations, worker_occupied_seconds=dict(wall), triggered=triggered,
                timeline=list(timeline.values()))
