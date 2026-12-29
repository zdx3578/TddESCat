"""Cross a pair of issued successor commands with both observed preparations.

The selected history already has both first-stage and successor measurements.
Replay only the two missing cells after the alternative first-stage action.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, digest, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_forks import requests  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_partial import authenticate, pairs  # noqa: E402

LABELS = ("selected", "alternative")


def linked(seed, step):
    issued = {r["pair"]: r for r in seed["issued"] if r["pair"]}
    plans = {p["step"]: p for p in seed["plans"]}
    initial, successor = plans[step], plans[step+1]
    first, second = issued[initial["id"]], issued[successor["id"]]
    require(initial["kind"] == "prepare" and initial["mode"] == "changed" and first["handoff"] == "ready"
            and initial["generated_arm"] == "selected" and successor["kind"] == "continue"
            and second["opened"] == first["event"] == successor["before"] == second["before"]
            and second["offered"] == successor[successor["generated_arm"]]
            and successor["selected"] != successor["alternative"], "unlinked or repeated continuation")
    members = {(x, y): target for x, y, _, target, _ in initial["goals"]}
    prior = {(x, y): colour for x, y, colour, *_ in successor["goals"]}
    require(members and members == prior and len(members) == len(initial["goals"]) == len(successor["goals"]),
            "different prepared members")
    return initial, successor


def outcomes(start, first, second, initial, successor):
    """Separate intermediate, final and restored goals, observing all protection frames."""
    targets = {(x, y) for x, y, *_ in initial["goals"]}
    before = start["frame"][-1]
    mid = first["frame"][-1]
    final = second["frame"][-1]

    def edits(a, b):
        return {(x, y) for y, (row, other) in enumerate(zip(a, b, strict=True))
                for x, (i, j) in enumerate(zip(row, other, strict=True)) if i != j}

    def goal(plan, frame):
        i = 3 if plan["generated_arm"] == "selected" else 4
        return sum(frame[g[1]][g[0]] == g[i] for g in plan["goals"])

    def guards(plan, reply):
        holds = plan["holds"]
        violations = [[t, x, y, v, f[y][x]] for t, f in enumerate(reply["frame"], 1)
                      for x, y, v in holds if f[y][x] != v]
        return dict(checked=len(holds)*len(reply["frame"]), violations=violations,
                    preserved=not violations if holds else None)

    first_delta, second_delta = edits(before, mid), edits(mid, final)
    net = edits(before, final)
    prepared, achieved = goal(initial, mid), goal(successor, final)
    protection = [guards(initial, first), guards(successor, second)]
    frames = [mid, *second["frame"]]
    maintained = sum(all(f[y][x] == v for f in frames) for x, y, _, v, _ in initial["goals"])
    path = [dict(preparation=goal(initial, frame), successor=goal(successor, frame),
                 net_outside=len(edits(before, frame)-targets)) for frame in [*first["frame"], *second["frame"]]]
    return dict(members=len(targets), prepared=prepared, achieved=achieved, maintained=maintained,
                final_preparation_matches=goal(initial, final), first_frames=len(first["frame"]), path=path,
                complete_sequence=prepared == achieved == len(targets) and not any(g["violations"] for g in protection),
                restored=sum(mid[y][x] != before[y][x] == final[y][x] for x, y in targets),
                changed_members=len(net & targets), protection=protection,
                outside=[len(delta-targets) for delta in (first_delta, second_delta)],
                net_outside=len(net-targets), net_changed=len(net),
                progress=second["levels_completed"]-start["levels_completed"])


def trial(source, paired, game, step, folder, *, collect, legacy=False):
    require(not (collect and legacy), "new runs require the complete path")
    proof = pairs(source, paired)
    with gzip.open(source) as raw:
        [seed] = [r for r in json.load(raw) if r["game"] == game]
    history = seed["history"]
    authenticate(seed, len(history)-1)
    initial, successor = linked(seed, step)
    root = paired/game/"generated"
    tasks = requests(history, seed["plans"], [])
    seal = file_digest(root/"scheduled.json")
    indices = {r["index"]: i for i, r in enumerate(tasks)}
    seen = {(field, arm[field]) for report in read(paired/"progress.json") for receipt in report["receipts"]
            for arm in receipt["arms"].values() for field in ("card", "guid")}
    require(len(seen) == proof["identifier_count"], "duplicate original arms")

    def prior(p, label):
        i = p["step"]
        filename = root/label/(str(indices[i])+".jsonl.gz")
        evidence, result = read_arm(game, history[:i], p[label], filename, seal)
        require(evidence["status"] == "aligned", "unmatched first-stage response")
        return evidence, result

    receipts = {key: prior(initial, key) for key in LABELS}
    branches = {}
    for key in LABELS:
        result = receipts[key][1]
        require(all(successor[arm][0] in result["available_actions"] for arm in LABELS),
                "ineligible successor")
        branches[key] = history[:step]+[dict(action=tuple(initial[key]), response=result)]
    selection = dict(game=game, prefix=initial["prefix"], original=proof["seal"], schedule=seal,
                     source=file_digest(source), first=initial["id"], second=successor["id"],
                     replies={key: digest(receipts[key][1]) for key in LABELS},
                     commands=[[initial[k], successor[j]] for k in LABELS for j in LABELS])
    commitment = folder/"commit.json"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(game in games, "unknown game")
        folder.mkdir(parents=True)
        save(commitment, selection)
    require(read(commitment) == selection, "changed follow-up assignment")
    bound = file_digest(commitment)
    rows = []
    with ExitStack() as stack:
        if collect:
            base = stack.enter_context(official(bundle, folder))
        for key in LABELS:
            for label in LABELS:
                require(file_digest(commitment) == bound and file_digest(root/"scheduled.json") == seal,
                        "changed follow-up seal")
                if key == "selected":
                    evidence, reply = prior(successor, label)
                else:
                    wire = folder/(label+".jsonl.gz")
                    cmd = successor[label]
                    if collect:
                        capture_arm(base, game, branches[key], cmd, wire, bound)
                    evidence, reply = read_arm(game, branches[key], cmd, wire, bound)
                    for field in ("card", "guid"):
                        tag = (field, evidence[field])
                        require(tag[1] and tag not in seen, "reused physical arm")
                        seen.add(tag)
                response = receipts[key][1]
                result = None
                if evidence["status"] == "aligned":
                    result = outcomes(history[step-1]["response"], response, reply, initial, successor)
                rows.append(dict(first=key, second=label, new=key == "alternative", arm=evidence, result=result))
    require(len(seen) == proof["identifier_count"]+4 and file_digest(commitment) == bound, "incomplete capture")
    summary = dict(seal=bound, original=proof["seal"], identifier_count=len(seen), rows=rows)
    if collect:
        save(folder/"summary.json", summary)
    archived = deepcopy(summary)
    if legacy:
        # The first archived run stored final target matches under
        # "maintained". Verify that historical column verbatim but report
        # actual all-frame persistence to current users.
        for item in archived["rows"]:
            metrics = item["result"]
            if metrics is not None:
                metrics["maintained"] = metrics.pop("final_preparation_matches")
                del metrics["path"], metrics["first_frames"]
    require(read(folder/"summary.json") == archived, "changed follow-up report")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["collect", "review"])
    parser.add_argument("source", type=Path)
    parser.add_argument("paired", type=Path)
    parser.add_argument("game")
    parser.add_argument("step", type=int)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--archived-endpoints", action="store_true")
    args = parser.parse_args()
    report = trial(args.source, args.paired, args.game, args.step, args.folder, collect=args.mode == "collect",
                   legacy=args.archived_endpoints)
    print(json.dumps(report, sort_keys=True))
