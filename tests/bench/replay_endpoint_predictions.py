"""Recheck dispatched endpoint queries against their pre-action and response pixels."""

import argparse
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, load, public_response, require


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


def check_endpoint_pixels(before, frames, claim, check):
    """Return whether the dispatched query could be independently judged from pixels."""
    if check["status"] == "unresolved":
        return False
    index = claim.get("frame_index")
    phase = check.get("phase", 0)
    require(0 <= phase < len(frames) and index == (phase - 1 if phase else None), "Frame stage differs")
    after = frames[-1] if index is None else frames[index]
    if claim["kind"] == "edge_displacement":
        supported = edge_matches(before, after, claim)
        if index is not None:
            supported &= exact_rectangle(frames[-1], claim["source"], claim["color"])
    elif claim["kind"] in {"support_transform","joint_support"}:
        parts = claim.get("claims",[claim])
        domain, feasible = set(), {}
        supported = True
        for part in parts:
            require(part["kind"]=="support_transform","Unknown member of joint support")
            cells=part["cells"]
            points={(x,y) for x,y,_,_ in cells}
            require(len(cells)==part["total"]==part["known"]==len(points),"Invalid support domain")
            domain.update(points)
            for x,y,positive,color in cells:
                require(0<=y<len(before) and 0<=x<len(before[y]) and before[y][x]==part["source_color"] and
                        positive in (0,1) and 0<=color<=15,"Support differs from public input domain")
                allowed={color} if positive else set(range(16))-{color}
                feasible[x,y]=feasible.get((x,y),set(range(16))) & allowed
                supported &= after[y][x] in allowed
        require(all(feasible.values()) and len(domain)==claim["known"]==claim["total"],
                "Joint writes lack one assignment on the declared public domain")
        if index is not None:
            if any(before[y][x]!=frames[-1][y][x] for x,y in domain):
                supported=False
            elif before!=frames[-1]:
                return False
    elif claim["kind"] == "slot_transfer":
        boxes, colors = claim["boxes"], claim["colors"]
        require(len(boxes) == len(colors) == claim["known"] <= claim["total"], "Slot domain differs")
        if index is not None and len(boxes) != claim["total"]:
            return False  # Unforecast slots can affect the restoration check.
        supported = all(exact_rectangle(after, box, color) for box, color in zip(boxes, colors, strict=True))
        if index is not None:
            supported &= all(exact_rectangle(frames[-1], b, before[b[1]][b[0]]) for b in boxes)
    else:
        raise ValueError(f"Unknown endpoint query: {claim['kind']}")
    require(supported == (check["query_status"] == "established"), "Independent pixel evaluation differs")
    return True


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
        check_command_binding(public, event, response["game_id"])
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
                    verified = check_endpoint_pixels(previous[1]["frame"][-1], response["frame"], claim, trial)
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
