"""Certify a native resume which finished interrupted work and only closed the card.

No next action exists in this case. Its evidence stays separate from the
ordinary resumption witnesses consumed by P46.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v14_public_windows import original_launch_identity


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(root, path):
    return json.loads(read_public_file(root, path)[0])


def terminal_reason(execution, public_count, ordinary, state):
    """An initial reset consumes public budget, but no ordinary action."""
    cap = execution["max_public_commands"]
    limit = execution.get("max_ordinary_actions")
    if cap != "unlimited":
        require(type(cap) is int and public_count <= cap, "Exceeded the original public budget")
    if limit is not None:
        require(type(limit) is int and ordinary <= limit, "Exceeded the original ordinary budget")
    if ordinary == limit:
        return "ordinary_limit"
    if public_count == cap:
        return "public_limit"
    return "terminal_observation" if state in ("WIN", "GAME_OVER") else None


def settlement_launch(public, head, token, watermark, marker):
    """A partial live window, an older restart or an unsealed origin cannot qualify."""
    if not head or not (public / "public-run.json").is_file():
        return None
    launch = read(public, "supervision.json")
    if (launch.get("launch_mode") != "online_resume" or launch.get("resume_id") != token
            or launch.get("state") != "FINISHED" or launch.get("code") != 0
            or read(public, "learning/cognitive-current.json")["manifest"] != head
            or read(public, "public-run.json").get("resumed") != watermark
            or original_launch_identity(public, launch) != "verified"):
        return None
    require(marker["schema_version"] == 1 and marker["supervisor"] == launch["supervisor_pid"] and
            launch["interrupted_supervision"] == marker["supervision"] and
            marker["supervision"]["supervisor_pid"] != launch["supervisor_pid"],
            "The original native supervisor did not hand off this settlement")
    return launch


def settled_counts(progress, ordinary):
    """F can represent an unfinished failure or a final verdict. Subtract only open roots."""
    counts, roots = progress["counts"], progress["open"]
    waiting = Counter(work["status"] for work in roots.values())
    require(set(waiting) <= {"T", "O", "F"} and set(counts) == set("NLRTOF") and
            all(type(value) is int and value >= 0 for value in counts.values()) and
            counts["N"] == ordinary == sum(counts[k] for k in "LRTOF") and
            all(counts[k] == waiting[k] for k in "TO") and counts["F"] >= waiting["F"],
            "Recovery changed the number of ordinary actions or lost an open root")
    return Counter({k: counts[k] - waiting[k] for k in "LRF"})


def settlement_step(previous, current, ordinary):
    """Only carried work and once-only verdicts are allowed at this fixed cutoff."""
    old, new = previous["open"], current["open"]
    closed = {r["event"]: r for r in current["closed"]}
    require(len(closed) == len(current["closed"]) and new.keys() <= old.keys() and
            closed.keys() == old.keys() - new.keys(), "Recovery duplicated, introduced or silently lost work")
    for ref, work in new.items():
        require(all(work[k] == old[ref][k] for k in ("before", "sequence", "response", "dispatch", "decision")),
                "A pending intervention changed its frozen input during recovery")
    for ref, verdict in closed.items():
        require(verdict["verdict"] in ("L", "R", "F") and verdict["dispatch"] == old[ref]["dispatch"],
                "A restored verdict used a different dispatch")
    require(settled_counts(previous, ordinary) + Counter(r["verdict"] for r in closed.values()) ==
            settled_counts(current, ordinary), "Recovered verdicts disagree with the change in settled totals")
    return closed


def checked_chain(public, head, restored, original, cut, build, ordinary):
    """Walk committed parents through the resume marker down to the interrupted state."""
    child = child_ref = None
    seen, evidence = set(), {}
    found = False
    cursor = head
    while True:
        require(cursor and cursor not in seen, "The interrupted checkpoint is not an ancestor of the final head")
        seen.add(cursor)
        epoch = json.loads(public_blob(public, cursor))
        progress = epoch["cognitive_progress"]
        require(epoch["build"] == build and epoch["event"] == cut["event_id"] == progress["confirmed"] and
                epoch["sequence"] == cut["sequence"] and epoch["response"] == cut["response_blob"] and
                epoch["changes"]["phase"] != "dispatch", "Recovery crossed a build, receipt or dispatch boundary")
        if cursor in (head, restored):
            source = epoch["source_watermarks"]
            require(epoch["changes"]["phase"] == "settled" and not progress["open"] and
                    progress["completed"] == source["completed"] == source["confirmed"] == epoch["event"],
                    "Settled resume still has unfinished cognitive or source work")
        if child is not None:
            for ref, row in settlement_step(progress, child, ordinary).items():
                journal = Path("learning/cognitive-journal") / (ref + "-adjudication.json")
                require(found and ref not in evidence and read(public, journal)["manifest"] == child_ref,
                        "The final audit did not consume the restored verdict at its original publication")
                evidence[ref] = dict(event=ref, verdict=row["verdict"], proof=row["proof"], manifest=child_ref)
        found |= cursor == restored
        if cursor == original:
            require(found and evidence.keys() == progress["open"].keys(),
                    "Recovered publications do not account for the interruption")
            return evidence
        child, child_ref, cursor = progress, cursor, epoch["parent"]


def checked_close(public, before, receipt, plays):
    """Verify the complete command suffix and both card observations, including RESETs."""
    paths = sorted((public / "commands").glob("*.json"))
    cut, last = before[-1]
    prefix = {event["command_ref"]: event for event, _ in before}
    require(len(prefix) == len(before) and len(paths) == cut["sequence"] + 1,
            "A close-only recovery contains other public commands")
    for seq, path in enumerate(paths, 1):
        command = read(public, path.relative_to(public))
        key = command["command_id"]
        require(path.stem == key == f"c{seq:09d}" and command["sequence"] == seq,
                "Recovery lost the original command sequence")
        if seq == len(paths):
            break
        if command["completion"] == "explicit_rejection":
            continue
        require(command["completion"] == "confirmed", "Unresolved transport before a close-only recovery")
        if command["kind"] == "open_scorecard":
            continue
        event = prefix.pop(key, None)
        require(event is not None and event["event_id"] == command["event_id"] and
                command["response_blob"] == event["response_blob"] and
                command["kind"] == ("action" if event["action"]["id"] else "reset"),
                "Recovery lost a confirmed action or reset")
    proof = receipt["transport"]
    require(not prefix and proof["guid"] == last["guid"] and command["command_id"] == receipt["command"] and
            command["kind"] == "close_scorecard" and command["completion"] == "confirmed" and
            command["before_ref"] == cut["event_id"] and command["path"] == "/api/scorecard/close" and
            command["http_status"] == 200 and sha256(command["request_body"].encode()).hexdigest() ==
            command["request_sha256"] and json.loads(command["request_body"]) == {"card_id": proof["card_id"]},
            "The sole resumed command did not close the original scorecard")
    final = json.loads(public_blob(public, command["response_blob"]))
    actual = [dict(game=env["id"], guid=r["guid"], actions=r["actions"], resets=r.get("resets", 0),
                   state=r["state"], level=r["levels_completed"]) for env in final["environments"] for r in env["runs"]]
    require(final["card_id"] == proof["card_id"] and actual == plays, "Public plays changed between GET and CLOSE")
    return command["response_blob"]


def checked_settlement(public, head, launch, receipt, native, before, earlier, restored, continued, plays):
    """Called after the regular private-prefix, GET, work-origin and pending checks."""
    cut, last = before[-1]
    ordinary = receipt["transport"]["ordinary"]
    execution = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())["execution"]
    reason = terminal_reason(execution, len(before), ordinary, last["state"])
    if not reason or not continued:
        return None
    build = earlier["build"]
    require(native["last_command"] == cut["command_ref"] and native["last_completion"] == "confirmed" and
            len(native["confirmed_before"]) == len(before) and not receipt["reprocessed"] and
            native["config_sha256"] == native["interrupted"]["config_sha256"] ==
            build["config"] == launch["config_sha256"] and build["build"] == launch["learning_build"] and
            build["engine"] == launch["engine_identity"] and build["policy"] == launch["policy_sha256"] and
            continued == receipt["continued_interventions"] and
            set(continued) == earlier["cognitive_progress"]["open"].keys(),
            "The original build, interrupted command or outstanding work changed")
    recovery = read(public, "learning/cognitive-recovery.json")
    require(recovery["watermark"] == recovery["source_completed"] == cut["event_id"] and
            recovery["continued_interventions"] == continued and recovery["reprocessed"] == [] and
            recovery["awaiting_receipt"] is False and recovery["ordinary_actions"] == ordinary and
            recovery["pending_questions"] == receipt["pending"], "Recovery replaced its original pending questions")
    close = checked_close(public, before, receipt, plays)
    evidence = checked_chain(public, head, receipt["cognitive_manifest"], native["cognitive_before"], cut, build, ordinary)
    if any(r["verdict"] not in ("L", "R") for r in evidence.values()):
        return None
    return dict(resume_id=receipt["resume_id"], implementation_commit=launch["implementation_commit"], reason=reason,
                watermark=cut["event_id"], close_command=receipt["command"], pending=receipt["pending"],
                original_manifest=native["cognitive_before"], manifest=receipt["cognitive_manifest"], final_manifest=head,
                score_before=receipt["transport"]["response"], score_after=close,
                additional_actions=0, additional_resets=0, ordinary=ordinary,
                counts_before=earlier["cognitive_progress"]["counts"], counts_restored=restored["cognitive_progress"]["counts"],
                continued_interventions=continued, adjudications=[evidence[r] for r in continued])
