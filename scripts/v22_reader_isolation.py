"""Read-only reconstruction of precommitted SDK panels and later role transfers."""
import argparse
import gzip
import json
from pathlib import Path

from scripts import v22_reader_branches as branches
from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require, digest
from scripts.v22_reader_receipts import source_binding, verified
from scripts.v22_sdk_branches import read_arm, versions
from tests.bench.v22_constructions import diagrams
from tests.bench.v22_task_cut import archive, verify


def load(root, name):
    return json.loads((root/(name+".json")).read_bytes())


def chronological(training, tests):
    require(training and tests and all(t <= u for t, u in [*training, *tests]), "missing or reversed trial")
    last, first = max(t[1] for t in training), min(t[0] for t in tests)
    require(last <= first, "test before training closure")
    return dict(train_end=last, test_start=first)


def interval(path):
    with gzip.open(path, "rb") as stream:
        begin, end = None, None
        for raw in stream:
            issued, received = json.loads(raw), json.loads(next(stream))
            require(received["received_ns"] >= issued["sent_ns"] >= (end or 0), "reordered arm")
            begin = begin or issued["sent_ns"]
            end = received["received_ns"]
        return begin, end


def deletion(panels, request, selected, *, program=None):
    """Drop the actual support, wherever duplicated. Recompute all remaining bindings."""
    program = program or branches.proposals(branches.charts(panels[selected]), request)
    example = next(((row["command"], c) for row in program for c in row["claims"]
                    if c["new_binding"] and c["value"] is not None), None)
    if example is None:
        return dict(status="no_new_binding")
    cmd, claim = example
    removed = set(claim["sources"])
    alternatives, count = [], 0
    for panel in panels:
        start = digest(panel["frame"])
        keep = [arm for arm in panel["arms"] if digest([start, arm]) not in removed]
        count += len(panel["arms"])-len(keep)
        if not keep:
            continue
        model = branches.charts(dict(frame=panel["frame"], arms=keep))
        row, = branches.proposals(model, dict(request, commands=[cmd]))
        for other in row["claims"]:
            if other["members"] == claim["members"] and other["value"] == claim["value"]:
                require(removed.isdisjoint(other["sources"]), "withdrawn support recycled")
                alternatives.append(other["chart"])
    require(count >= len(removed) > 0, "unpaid example")
    return dict(status="substitute" if alternatives else "lost", chart=claim["chart"], command=cmd,
                removed=sorted(removed), occurrences=count, members=claim["members"],
                expected=claim["value"], alternatives=alternatives)


def identity(root, stage):
    manifest, status = load(root, "manifest"), load(root, "status")
    require(status["complete"] is True and not manifest["verifier"]["dirty"] and
            stage == manifest["stage"] == status["stage"] and
            status["manifest"] == file_digest(root/"manifest.json"), "incomplete SDK stage")
    return manifest, status["summary"]


def inspect(root, game, prefix, target, schedule, confirmation, training, *, panel=None, derived=None, replies=None):
    commands = schedule["commands"]
    programs = branches.verified(root, prefix, commands, schedule["generated"], extra=panel)
    intervals, images = [], {}
    stored = load(root, "outcomes")
    require(confirmation["branches"] == len(commands) and schedule["prefix"] == digest(prefix),
            "unlisted test branch or prefix")
    for i, (cmd, meta) in enumerate(zip(commands, stored["trials"], strict=True), 1):
        name = f"trial-{i:03d}.jsonl.gz"
        file = root/name
        if derived is not None:
            # verified() has already re-read every signed request and reply in
            # order. Keep these raw answers tied to the same command list.
            arm = derived["interventions"]["arms"][i-1]
            require(cmd == arm["command"] and file_digest(file) == meta["sha256"], "different training arm")
            images[tuple(cmd)] = arm["frames"][-1]
        else:
            actual, response = read_arm(game, prefix, tuple(cmd), file, target)
            expected = actual if panel is not None else dict(command=cmd, file=name, **actual)
            require(meta == expected, "changed SDK answer")
            images[tuple(cmd)] = response["frame"][-1] if actual["status"] == "aligned" else None
        intervals.append(interval(file))
    counts = [branches.measure([p], images) for p in programs]
    observed = counts if panel is not None else counts[0]
    require(observed == stored["generated"] == confirmation["generated"], "changed generated score")
    additional = {}
    if panel is not None:
        from scripts.v22_transfer_plan import verify as verify_scope
        scope = verify_scope(root, load(root, "manifest"), schedule, stored.get("scope"), confirmation.get("scope"), images)
        if scope is not None:
            additional["scope"] = scope
    samples = load(root, "panels")
    request = load(root, "binding")
    require(set(request) == {"frame", "menu", "commands"} and all(set(x) == {"frame", "arms"} for x in samples),
            "unrequested answers in held application")
    removed = [deletion(samples, request, i, program=p) for i, p in enumerate(programs)]
    for case in removed:
        if "command" not in case:
            continue
        reply = images[tuple(case["command"])]
        if reply is None:
            case["settlement"] = "unknown"
        else:
            case["actual"] = [reply[y][x] for x, y in case["members"]]
            case["settlement"] = "supported" if all(v == case["expected"] for v in case["actual"]) else "refuted"
    timing = chronological(training, intervals)
    if replies is not None:
        require(not replies, "reused evaluation buffer")
        replies.update(images)
    return dict(timing=timing, train=[len(p["arms"]) for p in samples],
                scheduled=len(commands), tested=len(images), counted=counts, removal=removed,
                source=file_digest(root/"status.json"), program=schedule["generated"], **additional), intervals


def review(readers, derived, constructions, refine, *, replies=None):
    earliest, readers_report = identity(readers, "readers")
    teacher, derived_report = identity(derived, "derived")
    _, construction_report = identity(constructions, "constructions")
    _, refined_report = identity(refine, "refine")
    require(all(earliest[k] == teacher[k] for k in ("verifier", "source_sha256", "source_tree", "runtime",
            "profile", "config", "backend", "official", "tools", "games")), "different reader source")
    receipts = verified(derived, consumer=refine, stage="refine")
    linked = source_binding(derived, constructions, "constructions")
    require(linked["artifacts"] == receipts["binding"]["artifacts"], "different derived cut")
    maps = load(constructions, "maps")
    require(digest(maps["squares"]) == digest(diagrams(receipts)) and construction_report["source"] == receipts["source"] and
            all(maps["source"][k] == receipts[k] for k in ("commit", "arms", "source", "seal")) and
            maps["source"].get("binding", linked) == construction_report.get("binding", linked) == linked,
            "wrong construction square")
    game = receipts["game"]
    cut = verify(readers/"cut")
    require(cut == receipts["cut"], "different reader training interventions")
    entry, tests = load(readers, "entry"), load(readers, "schedule")
    require(entry["sdk"] == versions() and entry["source"] == cut["source"] and entry["branch"] == cut["unseen"] and
            entry["cut"] == file_digest(readers/"cut/seal.json") and
            readers_report["definition"] == entry["program"] == file_digest(readers/"definition.json") and
            readers_report["entry"] == file_digest(readers/"entry.json") == tests["preparation"] and
            readers_report["schedule"] == file_digest(readers/"schedule.json"), "changed reader preparation")
    source = next(archive(game, entry["source"]["prefix"]))
    cmd = entry["branch"]["first"]
    intro = readers/"branch.jsonl.gz"
    opened, reply = read_arm(game, [source], tuple(cmd), intro, tests["preparation"])
    require(opened == load(readers, "intro") and tests["branch"] == opened["sha256"], "different reader launch")
    first = [source, dict(action=cmd, response=reply)]
    original, _ = inspect(readers, game, first, readers_report["schedule"], tests, readers_report, [interval(intro)])
    second, previous = inspect(derived, game, receipts["prefix"], receipts["seal"], load(derived, "schedule"),
                               derived_report, [interval(derived/"branch.jsonl.gz")], derived=receipts)
    origin = load(refine, "source")
    start = load(refine, "start")
    require(start["inputs"] == origin == refined_report["source"] and start["prefix"] == digest(receipts["prefix"])
            and all(origin[k] == receipts[k] for k in ("commit", "arms", "source", "seal")) and
            origin["interventions"] == digest(receipts["interventions"]) and
            origin.get("binding", receipts["binding"]) == receipts["binding"] and
            file_digest(refine/"start.json") == refined_report["entry"], "later training leaked")
    attempts, request = load(refine, "attempts"), load(refine, "plan")
    require(attempts == refined_report["reproduced"] and request["seal"] == refined_report["entry"] and
            request["admission"] == file_digest(refine/"attempts.json") and
            file_digest(refine/"plan.json") == refined_report["plan"], "unsealed refinement")
    admissions, later = [], None
    for label in ("old", "new"):
        path, candidate = refine/(label+".jsonl.gz"), start[label]
        meta, result = read_arm(game, receipts["prefix"], tuple(candidate["command"]), path, request["seal"])
        actual = [result["frame"][-1][y][x] for x, y in candidate["members"]]
        require(meta == attempts[label]["record"] and meta["status"] == "aligned" and
                actual == attempts[label]["actual"] == receipts["answers"][candidate["index"]],
                "different repeated branch")
        admissions.append(interval(path))
        if label == "new":
            later = [*receipts["prefix"], dict(action=candidate["command"], response=result)]
    third, _ = inspect(refine, game, later, refined_report["plan"], request, refined_report,
                       admissions, panel=receipts["interventions"], replies=replies)
    return dict(commit=teacher["verifier"]["commit"], derived_inputs=linked["artifacts"],
                readers=original, derived=second, refine=third, admissions=chronological(previous, admissions),
                construction_source=linked["closed"], authority=False, ordinary_credit=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for stage in ("readers", "derived", "constructions", "refine", "output"):
        parser.add_argument("--"+stage, type=Path, required=True)
    args = parser.parse_args()
    report = review(args.readers, args.derived, args.constructions, args.refine)
    with args.output.open("x") as stream:
        json.dump(report, stream, sort_keys=True, ensure_ascii=False, indent=2)
    print(json.dumps({k: dict(tested=report[k]["tested"], deletion=[r["status"] for r in report[k]["removal"]])
                      for k in ("readers", "derived", "refine")}))
