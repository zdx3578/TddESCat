"""Rebuild dated, typed support pairs without opening any follow-up outcome."""
import argparse
from collections import deque
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v22_operational import digest, require
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_response_lessons as base


def cells(frame, color):
    return [frame.site(bit) for bit in inv.indices(frame.role(color))]


def order(study, seal):
    arms = study/"arms"
    result = study/"results.json"
    require(file_digest(result) == seal, "changed immediate reuse")
    paid = json.loads(result.read_bytes())
    meta = json.loads((arms/"frozen.json").read_bytes())
    meta.pop("started_ns")
    plan = json.loads((study/"schedule.json").read_bytes())
    require(meta == json.loads((study/"protocol.json").read_bytes()) and
            paid["seal"] == file_digest(arms/"frozen.json") and paid["closed"] == file_digest(arms/"closed.json")
            and meta["schedule"] == digest(plan) and not paid["control"] and not paid["authority"],
            "unreviewed input")
    return paid, meta, plan, json.loads((arms/"closed.json").read_bytes())["captures"]


def bound_reply(root, captures, i, entry, receipt):
    path = root/"arms"/f"{i}.jsonl.gz"
    require(captures[path.name] == file_digest(path) and entry["parent"] == receipt["parent"]
            and receipt["id"] == i, "unbound second receipt")
    if receipt["proof"]["status"] != "aligned":
        return None
    with gzip.open(path) as stream:
        tail = deque(stream, maxlen=4)
    before = json.loads(tail[1])["response"]
    data = json.loads(tail[3])["response"]
    require(json.loads(tail[2])["sent"] == entry["command"] and entry["receipt"] == digest(before)
            and receipt["proof"]["receipt"] == digest(data) and before["state"] == data["state"] == "NOT_FINISHED"
            and before["levels_completed"] == data["levels_completed"] and not data["full_reset"],
            "invalid second interval")
    return before, data


def history(args):
    first, runtime, seen, older, _ = base.recover(args)
    lessons = {tuple(item["id"]): item for item in older}
    paid, meta, plan, captures = order(args.study, args.result)
    require(meta["parent"] == args.seal and all(meta[k] == runtime[k] for k in
            ("archive", "arc_agi", "arcengine")), "foreign parent")
    answers, work = {}, []
    for i, (e, proof) in enumerate(zip(plan["entries"], paid["reports"], strict=True)):
        seen.add((e["frame"], *e["command"]))
        pair = bound_reply(args.study, captures, i, e, proof)
        if not pair:
            continue
        before, answers[i] = pair
        source = first["entries"][e["parent"]]
        require(source["command"] == e["command"] and source["game"] == e["game"]
                and source["prefix"] == e["prefix"], "changed prefix")
        frame = inv.Picture(answers[i]["frame"][-1])
        for j, role in enumerate(e["roles"]):
            item = lessons[e["parent"], j]
            b, cmd = item["target"], e["command"]
            require(item["lesson"] == role["lesson"] and b == role["target"] and
                    item["rows"][-1]["after"] == before["frame"][-1] and
                    inv.Picture(before["frame"][-1]).seal == e["frame"], "swapped role")
            rows = []
            for r in [*item["rows"], dict(before=before["frame"][-1], after=answers[i]["frame"][-1],
                                          event=digest([args.result, i]), command=cmd)]:
                x, y = inv.Picture(r["before"]), inv.Picture(r["after"])
                require(x.shape == y.shape == frame.shape and r["command"] == cmd, "mixed observations")
                rows.append(dict(event=r["event"], before=cells(x, b), after=cells(y, b)))
            record = dict(id=[i, j], mark=b, command=cmd, shape=list(frame.shape), rows=rows)
            work.append(dict(record, lesson=digest(record)))
    return work, answers, seen, (paid, meta, plan, captures)


def parents(cli):
    base.parent_args(cli)
    cli.add_argument("study", type=Path)
    cli.add_argument("result")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    parents(cli)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external output required")
    work, _, _, _ = history(args)
    with args.out.open("x") as sink:
        for item in work:
            print(json.dumps(item, separators=(",", ":")), file=sink)
    print(len(work), file_digest(args.out))


if __name__ == "__main__":
    main()
