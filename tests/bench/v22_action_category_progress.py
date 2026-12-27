"""Independently match per-event category audit measurements to the frozen public prefix."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def original(path):
    require(path.resolve() == path and path.is_file(), f"Missing or redirected source {path.name}")
    return path


def digest(path):
    with original(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def match(actual, **expected):
    for key, value in expected.items():
        if key not in actual or json.dumps(actual[key], sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError(f"Changed {key} at {actual.get('event', actual.get('stage'))}")


def receipts(public, head):
    marker = head["manifest"]
    require(re.fullmatch(r"[0-9a-f]{64}", marker), "Invalid audit head digest")
    raw_head = original(public / "blobs" / marker).read_bytes()
    require(hashlib.sha256(raw_head).hexdigest() == marker, "Changed audit head")
    match(json.loads(raw_head), event=head["event"], sequence=head["sequence"])
    events = []
    for path in (public / "events").glob("*.json"):
        raw = original(path).read_bytes()
        event = json.loads(raw)
        if event["sequence"] > head["sequence"]:
            continue
        command = event["command_ref"]
        require(re.fullmatch(r"c[0-9]{9,}", command) and re.fullmatch(r"e-[0-9a-f]{16}-" + command, path.stem)
                and event["event_id"] == path.stem, f"Unbound event {path.name}")
        events.append((event, hashlib.sha256(raw).hexdigest()))
    events.sort(key=lambda pair: pair[0]["sequence"])
    require(events and events[-1][0]["event_id"] == head["event"]
            and events[-1][0]["sequence"] == head["sequence"], "Missing audited head")
    return events


def verify_case(public, progress, report, reference, *, seen=None):
    public, progress, report, reference = map(Path, (public, progress, report, reference))
    public = public.resolve()
    require(not report.samefile(reference), "The report cannot be its own reference")
    data = report.read_bytes()
    require(data == reference.read_bytes(), "Category reports differ")
    return verify_timeline(public, progress, data, seen=seen)


def verify_timeline(public, progress, data, *, seen=None, recorded_public=None):
    """Check measurements against the actual prefix. This alone supplies no old/new comparison."""
    actual = json.loads(data)
    require(actual["scope"] == "audited_public_prefix", "Unaudited category report")
    head, game = actual["through"], actual["game"]
    events = receipts(public, head)
    actions = sum(bool(event["action"]["id"]) for event, _ in events)
    observations = actual["read_only_categories"]["observations"]
    require(actions == len(observations) and actual["resets"] == len(events)-actions, "Wrong report scope")
    session_path = public / "learning/session.json"
    goals = session_path.exists() and json.loads(original(session_path).read_bytes()).get("public_goal_plan_version", 0)
    seen = set() if seen is None else seen
    checks = Counter()
    count = paid = elapsed = peak = 0
    prior = expected_lookup = None
    longest = (0, None)
    scope = dict(game=None, through=None, events=None, actions=None)

    with progress.open(encoding="utf-8") as stream:
        def step(stage, ref=None, **extra):
            nonlocal elapsed, peak
            line = stream.readline()
            require(line, f"Truncated audit before {stage} at {ref}")
            row = json.loads(line)
            if row["stage"] == "failed":
                raise ValueError(f"Failed at {row['event']} in {row['during']}: {row['error']}")
            match(row, version=1, public=str(recorded_public or public), stage=stage, event=ref,
                  checked_events=count, checked_actions=paid, **scope, **extra)
            rss = row["rss_bytes"]
            require(type(row["elapsed_ns"]) is int and row["elapsed_ns"] >= elapsed
                    and type(row["peak_rss_kib"]) is int and row["peak_rss_kib"] >= max(1, peak)
                    and (rss is None or type(rss) is int and rss > 0), f"Invalid audit measurement at {ref}")
            elapsed, peak = row["elapsed_ns"], row["peak_rss_kib"]
            return row

        step("snapshot")
        scope.update(game=game, through=head, events=len(events), actions=actions)
        step("prefix")
        last_sequence = -1
        for event, descriptor in events:
            ref, command = event["event_id"], event["command_ref"]
            require((game, ref) not in seen and event["sequence"] > last_sequence,
                    f"Repeated or unordered event {ref}")
            seen.add((game, ref))
            last_sequence = event["sequence"]
            match(event, before_ref=prior, completion="confirmed")
            require(event["version_refs"]["game"] == game, f"Wrong game at {ref}")
            start = step("reading", ref)
            action = event["action"]
            blob = event["response_blob"]
            require(re.fullmatch(r"[0-9a-f]{64}", blob) and digest(public / "blobs" / blob) == blob,
                    f"Changed public response at {ref}")
            sent = json.loads(original(public / "commands" / (command + ".json")).read_bytes())
            match(sent, command_id=command, event_id=ref, sequence=last_sequence, before_ref=prior,
                  response_blob=blob, request_sha256=event["request_sha256"], completion="confirmed")
            require(sent.get("dispatch") == event.get("dispatch")
                    and hashlib.sha256(sent["request_body"].encode()).hexdigest() == event["request_sha256"],
                    f"Changed request at {ref}")
            source = dict(event=ref, descriptor_sha256=descriptor, command=command, frames=event["frame_count"],
                          request_sha256=event["request_sha256"], response_sha256=blob)
            decision_digest = check_digest = lookup = None
            if action["id"]:
                match(observations[paid], source=prior, target=ref,
                      command=[action["id"], action.get("x", -1), action.get("y", -1)])
                paid += 1
                lookup = expected_lookup
                if lookup:
                    checks[lookup] += 1
                raw = original(public / "decisions" / (command + ".json")).read_bytes()
                decision_digest = hashlib.sha256(raw).hexdigest()
                if event.get("dispatch") is not None:
                    match(event["dispatch"], decision_sha256=decision_digest)
                if goals:
                    expected_lookup = "verified_absence" if json.loads(raw).get("policy") is None else "full_decision"
                del raw
                check_digest = digest(public / "checks" / (command + ".json"))
            else:
                expected_lookup = None
            count += 1
            row = step("event_checked", ref, before=prior, source=source, command=command, action=action,
                       sequence=last_sequence, prior_lookup=lookup, decision_sha256=decision_digest,
                       check_sha256=check_digest)
            duration = row["event_elapsed_ns"]
            require(type(duration) is int and type(start["event_elapsed_ns"]) is int
                    and 0 <= start["event_elapsed_ns"] <= duration <= elapsed
                    and duration-start["event_elapsed_ns"] == elapsed-start["elapsed_ns"],
                    f"Inconsistent per-event timer at {ref}")
            if duration > longest[0]:
                longest = duration, ref
            prior = ref
        step("cross_event_checks")
        step("categories", audit_status="audited_prefix")
        checksum = hashlib.sha256(data).hexdigest()
        step("report_written", report_sha256=checksum)
        require(not stream.read(1), "Unexpected trailing progress")
    return dict(**scope, report_sha256=checksum, prior_lookups=dict(checks), elapsed_ns=elapsed,
                peak_rss_kib=peak, longest_event=longest[1], longest_event_ns=longest[0])


def measured_run(public, directory, game, *, recorded=None):
    """Authenticate both outputs of the completed action-categories command."""
    public = Path(public).resolve(strict=True)
    directory = Path(directory).resolve(strict=True)
    require(not directory.is_relative_to(public), "Category measurements belong outside public evidence")
    output = original(directory/"action-categories.json")
    log = original(directory/"action-categories.progress.jsonl")
    # Stored paths are compared as strings only. All reads stay under the selected local copy.
    declared, out = (public, directory) if recorded is None else recorded
    cmd = json.loads(original(directory/"action-categories.command.json").read_bytes())
    argv = cmd["argv"]
    require(type(cmd["returncode"]) is int and cmd["returncode"] == 0 and cmd["start_ns"] < cmd["end_ns"]
            and Path(argv[0]).is_absolute()
            and argv[1:] == ["-B", "-u", "-m", "scripts.v14_public_validation", "action-categories",
                             "--public", str(declared), "--audit-progress", str(out/log.name), "--output", str(out/output.name)],
            "Category command is not bound to the selected attempt")
    marker = digest(log)
    result = verify_timeline(public, log, output.read_bytes(), recorded_public=declared)
    require(result["game"] == game and result["elapsed_ns"] <= cmd["end_ns"] - cmd["start_ns"]
            and marker == digest(log), "Unbound category measurement")
    return dict(result, progress_sha256=marker)


def aggregate(cases):
    seen = set()
    verified = [verify_case(*case, seen=seen) for case in cases]
    require(verified, "No category audit cases")
    return dict(cases=verified, events=len(seen), actions=sum(r["actions"] for r in verified),
                peak_rss_kib=max(r["peak_rss_kib"] for r in verified))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", nargs=4, required=True,
                        metavar=("PUBLIC", "PROGRESS", "REPORT", "REFERENCE"))
    print(json.dumps(aggregate(parser.parse_args().case), indent=2))
