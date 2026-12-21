"""Inspect an already paid boundary image and bind it only to a missing tile edge."""
from scripts.v21_guide_transfer import distinct_alphabets


def advancing_repaint(event, prior, result, prediction):
    action = event["action"]
    if (action["id"] != 6 or not prediction or prediction["status"] != "forecast"
            or prior["game_id"] != result["game_id"] or prior["guid"] != result["guid"]
            or result["levels_completed"] != prior["levels_completed"]+1 or len(result["frame"]) <= 1
            or prediction["before"] != event["before_ref"]
            or tuple(prediction["command"]) != (6, action["x"], action["y"])):
        return
    parts = [p for p in prediction["parts"] if p["kind"] == "recolor"]
    if len(parts) != 1:
        return
    p, = parts
    if "precedent" in p or len(set(p["sources"])) < 2:
        return
    x, y, w, h, old = p["box"]
    color = p["color"]
    if (old == color or (x+(w-1)//2, y+(h-1)//2) != (action["x"], action["y"])):
        return
    a, b = prior["frame"][-1], result["frame"][0]
    if len(a) != len(b) or any(len(left) != len(right) for left, right in zip(a, b)):
        return
    delta = {(i, j, left, right) for j, (row, other) in enumerate(zip(a, b))
             for i, (left, right) in enumerate(zip(row, other)) if left != right}
    if delta == {(u, v, old, color) for u in range(x, x+w) for v in range(y, y+h)}:
        return dict(advance=event["event_id"], before=event["before_ref"], level=prior["levels_completed"],
                    box=tuple(p["box"]), color=color, sources=p["sources"])


def transfer_repaint(prior, seed, current, members, boxes):
    if prior is None or prior["box"][2:] != current[2:]:
        return
    required = {seed, current[-1], prior["color"]}
    if len(required) != 3:
        return
    runs = list(distinct_alphabets(boxes, required, lambda b: b not in members))
    if len(runs) == 1:
        return dict(prior, strip=runs[0])
