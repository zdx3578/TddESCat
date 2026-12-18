"""Verify frozen whole-set translations on two independent public sessions."""
from collections import Counter
from math import gcd
from pathlib import Path
import sys

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_validation import (
    independent_support_condition_ports, semantic_digest, transition_condition_scene,
)
from scripts.v21_role_scale import scaled_syntax
from tests.bench.v14_residual_process import frames, read, rows, verify


def binding(frame, action):
    scene = transition_condition_scene(frame, action)
    if action["id"] != 6:
        return scene, str(action["id"])
    (x0, y0), forms, _ = scene
    (entry,) = (g for g in forms if (x0, y0) in g[1])
    _, cells, (x, y, *_), shape = entry
    unit = 0
    for u, v in cells:
        for dx, dy in ((0, 1), (1, 0)):
            if (u-dx, v-dy) in cells:
                continue
            n = 1
            while (u+n*dx, v+n*dy) in cells:
                n += 1
            unit = gcd(unit, n)
    if len({((u-x)//unit, (v-y)//unit) for u, v in cells}) * unit**2 != len(cells):
        unit = 1
    factor = gcd(unit, x0-x, y0-y)
    return scene, semantic_digest([6, shape, [[(x0-x)//factor, (y0-y)//factor], unit//factor]])


def comparable(prior, after):
    a, b = prior["frame"][-1], after["frame"][-1]
    return (prior["state"] == "NOT_FINISHED" and prior["guid"] == after["guid"]
            and prior["levels_completed"] == after["levels_completed"] and not after.get("full_reset")
            and len(a) == len(b) and all(len(x) == len(y) for x, y in zip(a, b, strict=True)))


def evaluate(syntax, frame, action, scene, profile):
    keys = ("input_color", "query_color", "selectors", "operation", "total")
    parts = [dict(zip(keys, p, strict=True)) for p in syntax[1]]
    definition = dict(rule_type="JointSupportTransform", rule=dict(parts=parts))
    ports = list(independent_support_condition_ports(definition, frame, scene))
    if not ports:
        return None
    x0, y0 = scene[0]
    values = rows(frame, action, syntax, profile)
    claim = [[[x+x0, y+y0, pos, c] for x, y, pos, c in part] for part in values]
    verify([(i, x, y, c) for i, part in enumerate(claim, 1) for x, y, _, c in part]
           == [(i, p[1], p[2], v) for (_, i, p), v in ports], "Set binding disagrees with public cells")
    return semantic_digest(values), claim


def agrees(claim, after):
    return all(after["frame"][-1][y][x] == c for part in claim for x, y, _, c in part)


def audit(source, target, capture):
    game = read(source / "arc-source.json")["game_id"]
    verify(source.resolve() != target.resolve() and read(target / "arc-source.json")["game_id"] == game
           and capture["game"] == game and capture["scope"] == "offline_set_translation", "Invalid game scope")
    definitions, trained, sessions = {}, set(), set()
    for row in capture["sources"]:
        event = read(source / "events" / (row["event"] + ".json"))
        before, after = frames(source, event)
        action = event["action"]
        scene, profile = binding(before["frame"][-1], action)
        syntax, key = row["syntax"], row["key"]
        trigger = [before["levels_completed"], action["id"], profile]
        verify(comparable(before, after) and row["event"] == event["event_id"] and action["id"] in range(1, 7)
               and trigger == row["trigger"] and syntax[0] == "joint"
               and syntax[1][0][2][0]["kind"] == "group_translation"
               and key == semantic_digest([trigger, 0, "support-expression", syntax]), "Changed source")
        signature, claim = evaluate(syntax, before["frame"][-1], action, scene, profile)
        verify(row["signature"] == signature and agrees(claim, after), "Invalid training set")
        definitions[key] = trigger, syntax
        trained.add((key, signature))
        sessions.add(before["guid"])
    expected = []
    stats = Counter()
    previous = None
    for path in sorted((target / "events").glob("*.json")):
        event = read(path)
        action, ref = event["action"], event["event_id"]
        check_command_binding(target, event, game)
        verify(path.stem == ref and event["before_ref"] == previous, "Broken target prefix")
        if action["id"] in range(1, 7):
            before = public_response(target, read(target / "events" / (previous + ".json")))
            verify(before["guid"] not in sessions, "Training session reused")
            scene, profile = binding(before["frame"][-1], action)
            for key, (trigger, syntax) in sorted(definitions.items()):
                if trigger != [before["levels_completed"], action["id"], profile]:
                    continue
                evaluation = evaluate(syntax, before["frame"][-1], action, scene, profile)
                mapping = None
                if evaluation is None and action["id"] in range(1, 6):
                    mapping = scaled_syntax(syntax[1], scene, before["frame"][-1], semantic_digest)
                    if mapping:
                        evaluation = evaluate(mapping["syntax"], before["frame"][-1], action, scene, profile)
                        stats["rebound"] += 1
                if evaluation is None:
                    stats["unbound"] += 1
                    continue
                signature, claim = evaluation
                after = public_response(target, event)
                status = "unknown" if not comparable(before, after) else (
                    "established" if agrees(claim, after) else "refuted")
                stats[status] += 1
                if (key, signature) not in trained:
                    stats["new_binding_" + status] += 1
                expected.append(dict(key=key, signature=signature, before=previous, event=ref,
                                     action=action, mapping=mapping, claim=claim, status=status))
        previous = ref
    verify(capture["predictions"] == expected, "Missing, spurious or misclassified prediction")
    return dict(definitions=len(definitions), **stats)


if __name__ == "__main__":
    print(audit(Path(sys.argv[1]), Path(sys.argv[2]), read(Path(sys.argv[3]))))
