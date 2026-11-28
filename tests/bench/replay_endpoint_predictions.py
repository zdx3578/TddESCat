"""Recheck dispatched endpoint queries against their pre-action and response pixels."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import load, public_response, require


def exact_rectangle(frame, box, color):
    left, top, right, bottom = box
    height, width = len(frame), len(frame[0])
    if not (0 <= left <= right < width and 0 <= top <= bottom < height):
        return False
    for y in range(top, bottom + 1):
        if any(frame[y][x] != color for x in range(left, right + 1)):
            return False
        if (left and frame[y][left - 1] == color) or (right + 1 < width and frame[y][right + 1] == color):
            return False
    return not any(
        (top and frame[top - 1][x] == color) or (bottom + 1 < height and frame[bottom + 1][x] == color)
        for x in range(left, right + 1)
    )


def edge_matches(before, after, claim):
    old, new, color = claim["source"], claim["box"], claim["color"]
    require(exact_rectangle(before, old, color), "Source was not one observed rectangle")
    if not exact_rectangle(after, new, color):
        return False

    def members(box):
        left, top, right, bottom = box
        return {(x, y) for y in range(top, bottom + 1) for x in range(left, right + 1)}

    a, b = members(old), members(new)
    require(sum(x != y for x, y in zip(old, new, strict=True)) == 1 and (a < b or b < a), "Invalid moving edge")
    smaller = before if a < b else after
    return all(smaller[y][x] != color for x, y in a ^ b)


def replay(public, limit):
    previous = None
    seen = set()
    files = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[1]))
    for path in files[:limit]:
        event = load(path)
        ref = event["event_id"]
        parent = previous[0]["event_id"] if previous else None
        require(event["before_ref"] == parent and event["completion"] == "confirmed", f"Broken prefix at {ref}")
        response = public_response(public, event)
        name = event["command_ref"] + ".json"
        command = load(public / "commands" / name)
        require(command["event_id"] == ref and command["completion"] == "confirmed"
                and command["response_blob"] == event["response_blob"]
                and sha256(command["request_body"].encode()).hexdigest() == command["request_sha256"] == event["request_sha256"],
                f"Command binding differs at {ref}")
        cp = public / "checks" / name
        if event["action"]["id"] and cp.exists():
            check = load(cp)
            require(check["action"] == event["action"] and check["event_ref"] == ref, f"Feedback mismatch at {ref}")
            feedback = (check.get("public_relation_feedback") or {}).get("feedback") or {}
            trials = feedback.get("transition_checks", [])
            if trials:
                prediction = load(public / "predictions" / name)
                require(prediction["created_before_command"] == {"sequence":event["sequence"], "command_id":event["command_ref"]}
                        and set(prediction["event_reads"]) <= seen
                        and prediction["action"] == event["action"], f"Prediction provenance differs at {ref}")
                for trial in trials:
                    claim = prediction["predicted_values"].get("endpoint-" + trial["key"])
                    if not claim:
                        continue  # The prospective binding had no concrete value to test.
                    status = trial["status"]
                    phase = trial.get("phase", 0)
                    verified = False
                    if status != "unresolved":
                        require(claim.get("frame_index") == (phase - 1 if phase else None), f"Phase differs at {ref}")
                        frames = response["frame"]
                        before = previous[1]["frame"][-1]
                        after = frames[phase - 1] if phase else frames[-1]
                        if claim["kind"] == "edge_displacement":
                            holds = edge_matches(before, after, claim)
                            if phase:
                                holds &= exact_rectangle(frames[-1], claim["source"], claim["color"])
                        elif claim["kind"] == "slot_transfer":
                            holds = all(exact_rectangle(after,b,c) for b,c in zip(claim["boxes"],claim["colors"],strict=True))
                            if phase:
                                # Other unpredicted slots can affect restoration. Publish verification
                                # only for complete restoration claims, which include the whole input.
                                if len(claim["boxes"]) != claim["total"]:
                                    yield dict(event=ref,action=event["action"],claim=claim,status=status,pixels_checked=False)
                                    continue
                                holds &= all(exact_rectangle(frames[-1],box,before[box[1]][box[0]]) for box in claim["boxes"])
                        else:
                            raise ValueError(f"Unknown endpoint query at {ref}")
                        require(holds == (trial["query_status"] == "established"), f"Pixel verdict differs at {ref}")
                        verified = True
                    yield dict(event=ref,action=event["action"],claim=claim,status=status,pixels_checked=verified)
        seen.add(ref)
        previous = event, response


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("limit", type=int)
    args = parser.parse_args()
    if args.limit <= 0:
        parser.error("The receipt limit must be positive")
    for row in replay(args.public, args.limit):
        print(json.dumps(row, separators=(",", ":")))
