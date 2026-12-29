"""Rebuild an earlier precommitted SDK cut without using its verdicts."""
import json
from pathlib import Path

from scripts import v22_reader_branches as branches
from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from scripts.v22_sdk_branches import read_arm, versions
from tests.bench.v22_reader_audit import words
from tests.bench.v22_task_cut import archive, verify


def source_binding(source, consumer, stage):
    """Seal exactly the common build, leaving real stage differences intact."""
    root = Path(source).resolve(strict=True)
    out = Path(consumer).resolve(strict=True)
    require(root != out and stage in ("refine", "constructions"), "wrong derived consumer")

    def batch(path):
        identity, status = path/"manifest.json", path/"status.json"
        return (json.loads(identity.read_bytes()), json.loads(status.read_bytes()),
                file_digest(identity), file_digest(status))

    old, receipt, origin, closed = batch(root)
    new, current, target, _ = batch(out)
    require(receipt.get("complete") is True and receipt.get("stage") == old.get("stage") == "derived" and
            origin == receipt.get("manifest") and current.get("stage") == new.get("stage") == stage and
            ("complete" not in current or (current["complete"] is True and current.get("manifest") == target)),
            "unsealed stage identity")
    require(old.get("verifier", {}).get("dirty") is False and old["verifier"].get("commit") and
            old["verifier"] == new.get("verifier"), "different producer or verifier")
    common = ("source_tree", "source_sha256", "profile", "config", "runtime", "backend",
              "agent", "suite", "games", "tools")
    if stage == "refine":
        common += ("official",)
    require(all(k in new and k in old and old[k] == new[k] for k in common), "different derived build")
    # A completed status is a prerequisite on every host. Wall clocks
    # additionally constrain the order only within a single host.
    require(receipt["started_ns"] <= receipt["ended_ns"] and
            (old["machine"] != new["machine"] or receipt["ended_ns"] <= current["started_ns"]),
            "overlapping training and later testing")
    evidence = [[p.relative_to(root).as_posix(), file_digest(p)] for p in sorted(root.rglob("*"))
                if p.is_file() and p.name.endswith((".json", ".jsonl.gz"))]
    return dict(commit=old["verifier"]["commit"], producer=origin, closed=closed,
                consumer=target, stage=stage, common=digest({k: old[k] for k in common}),
                artifacts=digest(evidence), files=len(evidence))


def verified(source, *, consumer, stage):
    root = Path(source).resolve(strict=True)
    link = source_binding(root, consumer, stage)

    def read(name):
        return json.loads((root/(name+".json")).read_bytes())

    manifest = read("manifest")
    receipt = read("status")
    require(receipt["complete"] and receipt["stage"] == manifest["stage"] == "derived"
            and not manifest["verifier"]["dirty"] and receipt["manifest"] == file_digest(root/"manifest.json"),
            "unsealed derived batch")
    seal = receipt["summary"]
    for name in ("entry", "definition", "schedule"):
        require(seal[name] == file_digest(root/(name+".json")), f"changed {name}")
    entry, model, schedule = read("entry"), read("definition"), read("schedule")
    cut = verify(root/"cut")
    branch = entry["branch"]
    require(entry["sdk"] == versions() and entry["source"] == cut["source"] and entry["program"] == seal["definition"]
            and entry["cut"] == file_digest(root/"cut/seal.json"), "wrong SDK or evidence root")
    game = cut["source"]["game"]
    stream = list(archive(game, cut["source"]["prefix"]))
    prefix = stream[:branch["steps"]]
    require(digest(prefix) == branch["prefix"] and branch["first"] != stream[len(prefix)]["action"],
            "training or history prefix reused")
    meta, result = read_arm(game, prefix, tuple(branch["first"]), root/"branch.jsonl.gz", seal["entry"])
    prefix.append(dict(action=branch["first"], response=result))
    require(meta["status"] == "aligned" and meta["sha256"] == schedule["branch"]
            and digest(prefix) == schedule["prefix"] and schedule["preparation"] == seal["entry"],
            "unidentified introduction")
    frame = result["frame"][-1]
    shape, offsets = cut["train"]["shape"], cut["train"]["offsets"]
    qs = []
    used = set()
    for u, v in branch["roots"]:
        sites = [(u+x, v+y) for x, y, _ in shape]
        before = [frame[y][x] for x, y in sites]
        require(before == [c for _, _, c in shape] and not used.intersection(sites), "invalid member binding")
        used.update(sites)
        for dx, dy in offsets:
            qs.append(dict(click=[u+dx, v+dy], members=[list(t) for t in sites], before=before))
    cmds = list(dict.fromkeys((6, *q["click"]) for q in qs))
    require(qs == schedule["questions"] and [list(t) for t in cmds] == schedule["commands"]
            and schedule["roots"] == branch["roots"] and len(cmds) == seal["branches"], "incomplete test set")
    expected = [r for r in model["recipes"] if r["sufficient"]]
    forecasts = []
    for recipe, rival in zip(expected, schedule["predictions"], strict=True):
        action = {tuple(k): v for k, v in recipe["action"]}
        column = words(qs, recipe["key"])
        predicted = [action.get(k) for k in column]
        require(rival == dict(guesses=predicted, key=recipe["key"], definition=recipe["definition"]),
                "changed generated action")
        forecasts.append(dict(**rival, column=column))
    programs = branches.verified(root, prefix, cmds, schedule["generated"])
    terminals, arms, raw = {}, [], []
    for i, cmd in enumerate(cmds, 1):
        file = root/f"trial-{i:03d}.jsonl.gz"
        record, response = read_arm(game, prefix, cmd, file, seal["schedule"])
        require(record["status"] == "aligned" and record["verified"] == len(prefix), "unmatched SDK branch")
        terminals[cmd[1:]] = response["frame"][-1]
        raw.append(dict(command=list(cmd), frames=response["frame"]))
        arms.append(dict(command=list(cmd), file=file.name, **record))
    outcomes = read("outcomes")
    answers = [[terminals[tuple(q["click"])][y][x] for x, y in q["members"]] for q in qs]
    require(arms == outcomes["trials"] and answers == outcomes["answers"], "changed SDK outcomes")
    checked = branches.measure(programs, {(6, *xy): f for xy, f in terminals.items()})
    require(checked == outcomes["generated"] == seal["generated"], "changed generated branch outcomes")
    require(link == source_binding(root, consumer, stage), "derived receipt changed during reconstruction")
    return dict(binding=link, interventions=dict(frame=frame, arms=raw), commit=manifest["verifier"]["commit"],
                source=link["closed"], cut=cut,
                seal=seal["schedule"], prefix=prefix, group=len(offsets), questions=qs, answers=answers,
                forecasts=forecasts, definitions=expected, roots=branch["roots"], arms=digest(arms), game=game)
