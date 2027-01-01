"""Rebuild public lessons and independent pre-action questions from a sealed parent."""
import argparse
from collections import deque
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import require, digest
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_site_controls as controls


def source_rows(paths, source, needed):
    rows, blocked = {}, set()
    for n, folder in paths:
        data = folder/"native.jsonl.gz"
        seal = source["inputs"][str(n)][data.name]
        require(file_digest(data) == seal, "changed pre-trial source")
        with gzip.open(data) as st:
            stream = map(json.loads, st)
            frame = key = None
            for step in stream:
                if step["op"] == "start":
                    frame = step["frame"]
                    key = inv.Picture(frame).seal
                    continue
                require(key and step["op"] == "issue", "missing trial source")
                close = next(stream)
                command = step["command"]
                blocked.add((key, *command))
                require(close["op"] == "close", "unpaid trial source")
                event = close["event"]
                if event in needed:
                    require(event not in rows and close["continuous"] and inv.legal(command),
                            "cross-boundary, duplicate or illegal teaching")
                    rows[event] = dict(event=event, before=frame, after=close["frame"], command=command)
                frame = close["frame"]
                key = inv.Picture(frame).seal
        require(file_digest(data) == seal, "source changed while reading")
    require(set(rows) == needed and len(blocked) == source["seen"], "missing past evidence")
    return rows, blocked


def last_step(folder, captures, i, entry, report):
    proof = report["proof"]
    path = folder/"arms"/f"{i}.jsonl.gz"
    require(report["id"] == i and file_digest(path) == captures[path.name], "changed teaching arm")
    if proof["status"] != "aligned":
        return None
    with gzip.open(path) as stream:
        end = deque(stream, maxlen=4)
    before = json.loads(end[1])["response"]["frame"][-1]
    reply = json.loads(end[3])["response"]
    cmd = entry["command"]
    require(json.loads(end[2])["sent"] == cmd and digest(reply) == proof["receipt"]
            and inv.Picture(before).seal == entry["frame"] and proof["verified"] == entry["index"]
            and reply["state"] == "NOT_FINISHED" and not reply["full_reset"], "unmatched receipt")
    return dict(event=digest([captures[path.name], proof["receipt"]]), before=before,
                after=reply["frame"][-1], command=cmd), reply


def timeline(folder, i, e, role, history):
    # Additional work is necessary only when the original two output
    # values were not enough. No test result after this prefix is read.
    a, b = role["prior"], role["target"]
    new = history[-1]
    if not any(x == a and y not in (a, b) for u, v in zip(new["before"], new["after"], strict=True)
               for x, y in zip(u, v, strict=True)):
        return []
    full, prev = [], None
    with gzip.open(folder/"arms"/f"{i}.jsonl.gz") as stream:
        records = map(json.loads, stream)
        header = next(records)
        require(header["game"] == e["game"] and header["arm"]["id"] == i, "wrong process")
        for j, message in enumerate(records):
            c = message["sent"]
            after = next(records)["response"]
            if (not prev or not inv.legal(c) or prev["state"] != after["state"]
                    or after["state"] != "NOT_FINISHED" or after["full_reset"]
                    or prev["levels_completed"] != after["levels_completed"]):
                full.clear()
            else:
                full.append(dict(event=digest([header["seal"], i, j]), command=c,
                                 before=prev["frame"][-1], after=after["frame"][-1]))
            prev = after
    selected = [r for r in full if r["command"] == e["command"]]
    for r, t in zip(selected, history, strict=True):
        r["event"] = t["event"]
        require(r == t, "changed or discontinuous response history")
    return full


def recover(args):
    report, entries, meta, _, _ = controls.inputs(args.parent, args.seal)
    source = json.loads((args.parent/"discovery.json").read_bytes())
    captures = json.loads((args.parent/"arms"/"closed.json").read_bytes())["captures"]
    require(not report["authority"] and not report["formal_acceptance"], "incorrect purpose")
    needed = {ev for e in entries for role in e["roles"] for ev in role["teachers"]}
    rows, blocked = source_rows([(300, args.long_run), (50, args.short_run)], source, needed)
    blocked.update((e["frame"], *e["command"]) for e in entries)
    lessons, replies = [], {}
    for i, (e, r) in enumerate(zip(entries, report["reports"], strict=True)):
        end = last_step(args.parent, captures, i, e, r)
        if end is None:
            continue
        new, replies[i] = end
        for j, role in enumerate(e["roles"]):
            history = [rows[t] for t in role["teachers"]] + [new]
            require(all(z["command"] == e["command"] == role["command"] for z in history),
                    "mixed teaching commands")
            full = timeline(args.parent, i, e, role, history)
            lesson = dict(id=[i, j], prior=role["prior"], target=role["target"], rows=history, history=full)
            lessons.append(dict(lesson, lesson=digest(lesson)))
    return source, meta, blocked, lessons, replies


def parent_args(cli):
    for key in ("parent", "long_run", "short_run"):
        cli.add_argument(key, type=Path)
    cli.add_argument("seal")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    parent_args(cli)
    cli.add_argument("file", type=Path)
    args = cli.parse_args()
    require(not args.file.resolve().is_relative_to(ROOT), "lessons must be external")
    _, _, blocked, items, _ = recover(args)
    with args.file.open("x") as stream:
        for item in items:
            print(json.dumps(item, separators=(",", ":")), file=stream)
    print(len(items), len(blocked), file_digest(args.file))


if __name__ == "__main__":
    main()
