"""Continue a frozen first-arrival question until the first hit or the upper bound."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_response_lessons as lessons
from tests.bench import v22_response_trials as trials


def captured(root, entry, key, proof, frozen, captures):
    path = root/"arms"/f"{key}.jsonl.gz"
    cmd = entry["command"]
    require(file_digest(path) == captures[path.name], "changed risk set")
    with gzip.open(path) as stream:
        rows = map(json.loads, stream)
        header = next(rows)
        require(header == dict(seal=frozen, game=entry["game"], arm=dict(id=key, command=cmd)),
                "unbound seed")
        result = [dict(action=item["sent"], response=next(rows)["response"]) for item in rows]
    require(len(result) == proof["verified"]+1 and result[-1]["action"] == cmd and
            digest(result[-1]["response"]) == proof["receipt"], "missing first reuse")
    return result


def load(args):
    root = args.study
    result = root/"results.json"
    require(file_digest(result) == args.result, "unknown reuse trial")
    paid = json.loads(result.read_bytes())
    manifest = json.loads((root/"protocol.json").read_bytes())
    frozen = root/"arms"/"frozen.json"
    end = root/"arms"/"closed.json"
    schedule = json.loads((root/"schedule.json").read_bytes())
    header = json.loads(frozen.read_bytes())
    header.pop("started_ns")
    require(header == manifest and manifest["parent"] == args.seal and paid["seal"] == file_digest(frozen)
            and paid["closed"] == file_digest(end) and digest(schedule) == manifest["schedule"]
            and not manifest["control"] and not manifest["authority"], "changed schedule or authorization")
    captures = json.loads(end.read_bytes())["captures"]
    _, runtime, seen, _, _ = lessons.recover(args)
    files = [Path(m.__file__) for m in (trials, inv, forks, lessons)]
    files.append(ROOT/"scripts"/"v21_adjacent_interventions.py")
    require(all(file_digest(p) == manifest["code"][p.name] for p in files)
            and all(manifest[k] == runtime[k] for k in ("archive", "arc_agi", "arcengine")),
            "changed review implementation")
    records, agenda, stopped = {}, [], Counter()
    for i, (e, r) in enumerate(zip(schedule["entries"], paid["reports"], strict=True)):
        require(i == r["id"] and e["parent"] == r["parent"], "crossed follow-up")
        seen.add((e["frame"], *e["command"]))
        for j, role in enumerate(e["roles"]):
            question = role["continuation"]
            if not question or question["interval"][1] < 2:
                continue
            if r["proof"]["status"] != "aligned":
                stopped["unverified"] += 1
                continue
            if r["roles"][j]["secondary"]:
                stopped["already_observed"] += 1
                continue
            rows = captured(root, e, i, r["proof"], paid["seal"], captures)
            records[i] = rows
            agenda.append(dict(id=i, role=j, game=e["game"], command=e["command"], question=question))
    require(agenda and len(agenda) == len(records), "requires one pending arrival per arm")
    meta = dict(parent=args.result, agenda=agenda, earlier=len(seen), stopped=dict(stopped),
                code=file_digest(Path(__file__)), control=False, authority=False, formal_acceptance=False)
    return records, seen, meta


def payment(prior, reply, question, step):
    frame, after = (inv.Picture(d["frame"][-1]) for d in (prior, reply))
    require(frame.shape == after.shape, "changed extent")
    mask = frame.role(question["prior"]) & after.role(question["extra"])
    paid = [frame.site(i) for i in inv.indices(mask)]
    low, high = question["interval"]
    if not paid:
        return dict(sites=[], status="pending" if step < high else "missed")
    return dict(sites=paid, on_time=low <= step <= high, exact=low == high == step,
                locations=paid == question["sites"], status="observed")


def run(args):
    rows, seen, meta = load(args)
    root = args.out
    plan = root/"plan.json"
    if args.mode == "collect":
        require(args.bundle is not None, "public bundle required")
        root.mkdir(parents=True, exist_ok=False)
        save(plan, meta)
    require(json.loads(plan.read_bytes()) == meta, "changed inquiry")
    identity = file_digest(plan)
    active = meta["agenda"]
    reports = []
    step = 1
    while active:
        step += 1
        d = root/f"step-{step}"
        if args.mode == "collect":
            d.mkdir()
        order, cuts = [], []
        for trial in active:
            i, cmd = trial["id"], trial["command"]
            prior = rows[i][-1]["response"]
            key = (inv.Picture(prior["frame"][-1]).seal, *cmd)
            if cmd[0] not in prior["available_actions"]:
                reports.append(dict(id=i, step=step, status="unavailable"))
                continue
            cuts.append(dict(id=i, first=key not in seen, key=list(key)))
            seen.add(key)
            order.append((dict(id=i, command=cmd), trial["game"], rows[i]))
        if not order:
            break
        contract = dict(study=identity, step=step, trials=cuts, prior=digest(reports))
        if args.mode == "collect":
            forks.collect_arms(d, args.bundle, contract, order)
        seal, end, proofs, replies = forks.inspect_arms(d, contract, order, len(order))
        remaining = []
        by_id = {t["id"]: t for t in active}
        for cut in cuts:
            i = cut["id"]
            proof = proofs[i]
            trial = by_id[i]
            record = dict(id=i, step=step, proof=proof, first=cut["first"], status=proof["status"],
                          frozen=seal, closed=file_digest(end))
            if proof["status"] == "aligned":
                record.update(payment(rows[i][-1]["response"], replies[i], trial["question"], step))
                rows[i].append(dict(action=trial["command"], response=replies[i]))
                if record["status"] == "pending":
                    remaining.append(trial)
            reports.append(record)
        active = remaining
    require(identity == file_digest(plan) and meta == load(args)[2], "changed evidence")
    result = dict(plan=identity, reports=reports, authority=False, formal_acceptance=False)
    dest = root/"results.json"
    if args.mode == "collect":
        save(dest, result)
    else:
        require(result == json.loads(dest.read_bytes()), "different measured arrival")
    print([(r["id"], r["step"], r["status"], r.get("first"), r.get("on_time"), r.get("locations")) for r in reports])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("collect", "inspect"))
    lessons.parent_args(cli)
    cli.add_argument("study", type=Path)
    cli.add_argument("result")
    cli.add_argument("out", type=Path)
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external evidence required")
    run(args)


if __name__ == "__main__":
    main()
