"""Retrospectively compare the same two methods at every sealed opportunity.

Native generation receives each actual result only after both proposals.
The native two-way vote is separate from the full frozen ballot. Rebuild
that ballot independently by replacing just the original candidate slot.
"""
import argparse
from contextlib import nullcontext
from copy import deepcopy
import gzip
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_reads import Prefix, original  # noqa: E402
from scripts.v22_generated_routes import RouteReview, frozen_effects, paid_readings  # noqa: E402
from scripts.v22_operational import action, require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402
from tests.bench.v22_generated_prefix import compact  # noqa: E402
from tests.bench.v22_route_scope import verified_decision  # noqa: E402


def inputs(source, decisions):
    with gzip.open(source) as stream:
        [seed] = json.load(stream)
    with gzip.open(decisions) as stream:
        records = json.load(stream)
    history = seed["history"]
    authenticate(seed, len(history)-1)
    require(len(records) == len(seed["issued"]) == len(history)-1
            and all(row["boundary"] == "continuous" for row in seed["issued"]),
            "utility ablation requires a continuous prefix")
    return seed, records


def decision(seed, step, archive):
    h = seed["history"][step]
    return verified_decision(seed, dict(command=h["command"], decision_sha256=h["decision"]), archive)


def menu(record, *, handoffs=False):
    commands = [list(action(t["action"])) for t in record["candidates"]]
    route = record["generated_route"]
    require(route["version"] in ((1, 2, 3) if handoffs else (1, 2)) and commands and route["selected"] in commands,
            "not a pre-method history or no original command")
    return dict(commands=commands, remaining=record["task_arbitration"]["remaining_actions"],
                base=commands[0], version=route["version"])


def generate(seed, archive, target, julia, *, handoffs=False):
    args = [julia, "--startup-file=no", "--project="+str(ROOT/"julia/TddESCat"), "-O0",
            "--compiled-modules=existing", str(Path(__file__).with_suffix(".jl"))]
    if handoffs:
        args.append("handoffs")
    history = seed["history"]
    with target.open("x") as out, target.with_suffix(".stderr").open("xb") as log, subprocess.Popen(
            args, cwd=ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
        def write(task):
            proc.stdin.write(json.dumps(task)+"\n")
            proc.stdin.flush()

        def pull():
            result = proc.stdout.readline()
            require(result, "missing native output")
            out.write(result)
            out.flush()
            return json.loads(result)

        try:
            write(dict(initial=compact(history[0]["response"]), event=history[0]["event"]))
            for i, h in enumerate(history[1:], 1):
                current = decision(seed, i, archive)
                order = current["generated_route"]
                write(menu(current, handoffs=handoffs))
                check_original(pull(), order)
                write(dict(response=compact(h["response"]), event=h["event"],
                           served=order["served"], question=order["question"]))
                pull()
        finally:
            proc.stdin.close()
            require(proc.wait() == 0, "native ablation failed")


def check_original(preview, issue):
    require(preview["before"] == issue["before"] and preview["rebind"] == issue["rebind"]
            and preview["plans"] == issue["plans"] and preview["experiments"] == issue["experiments"]
            and preview["scope"] == (issue.get("offer") or {}).get("scope"),
            "control did not restore historical generation")


def emission(item):
    if not item:
        return None
    if item["kind"] == "prepare":
        goals = item["plan"]["wanted"]
        holds = item["plan"]["holds"]
    else:
        effect = item["effect"]
        require(effect["phase"] == 0, "missing phase comparison")
        goals = [[x, y, effect["value"]] for x, y in effect["members"]]
        holds = []
    return dict(kind=item["kind"], scope=item["scope"], command=item["command"], goals=goals, holds=holds)


def compare(branch, prior, event, candidates, history, auditor, *, attack=False):
    grid = np.asarray(prior["frame"][-1], dtype=np.uint8)
    candidate, baseline = branch["with"], branch["without"]
    require(candidate["generated_route"]["rested"] and not baseline["generated_route"]["rested"],
            "missing previous real use or contaminated ablation")
    for role, preview in branch.items():
        journal = deepcopy(auditor)
        journal.version = 3
        if role == "without":
            journal.opportunities.clear()
        prepared = dict(event, action=preview["action"])
        issue = preview["generated_route"]
        check = dict(read_events=issue["reads"])
        require(menu_equivalence(candidates, preview) and issue["version"] == 3,
                "altered command menu or deadline")
        journal.validate(prepared, preview, check, grid, prior["available_actions"], history)
        if attack and role == "with":
            for attr, invalid in (("opened", "future"), ("event", "future"), ("avoided", 1),
                                  ("misses", []), ("post", []), ("weights", [])):
                corrupt = deepcopy(preview)
                corrupt["generated_route"]["rested"][0][attr] = invalid
                try:
                    journal.validate(prepared, corrupt, check, grid, prior["available_actions"], history)
                except ValueError:
                    continue
                raise ValueError("accepted manufactured experimental feedback")
    new, old = (item["generated_route"] for item in (candidate, baseline))
    original, updated = emission(old["offer"]), emission(new["offer"])
    changed = updated != original
    if changed:
        require(original["scope"] in {r["scope"] for r in new["rested"]}, "withdrew an unrelated question")
    return dict(before=event["before_ref"], menu=candidates, rested=new["rested"],
                changed=changed, revised=updated, previous=original, vote_changed=new["selected"] != old["selected"],
                commands=dict(revised=new["selected"], previous=old["selected"]))


def menu_equivalence(original, record):
    return ([list(action(v["action"])) for v in record["candidates"]] == original["commands"]
            and record["task_arbitration"]["remaining_actions"] == original["remaining"])


def transplant(board, old, new):
    """Replace one supplier in its old slot. The same questions retain opportunities."""
    rows = board["candidates"]
    key, other = old["question"], new["question"]
    require(rows.count(old) == 1 and old["ready"] and new["ready"]
            and old["generated_probe"]["fresh"] == new["generated_probe"]["fresh"]
            and all(p == old or p["question"] not in (key, other) for p in rows),
            "changed old offer, eligibility or independent service")
    swapped = dict(board, candidates=[new if p == old else p for p in rows])
    for name in ("ready", "ranking_ready"):
        swapped[name] = sorted(other if q == key else q for q in board[name])
    return swapped


def competition(original, branch):
    """Restore the actual full ballot, then replace only the measured question."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
    board = original["task_arbitration"]
    require(board["service_vote_version"] == 1, "missing service opportunity contract")

    def ballot(b, priority, strict):
        eligible = [p for p in b["candidates"] if p["ready"]]
        return frozen_offer_ranking(eligible, set(b["ranking_ready"]), b["service_index"],
                                    priority=priority, compatible=True, arbitration=b, check_report=strict)[0]

    def generated(key):
        candidates = branch[key]["task_arbitration"]["candidates"]
        [proposal] = [p for p in candidates if p.get("generated_probe")]
        return proposal

    old, new = generated("without"), generated("with")
    prior = frozen_history_priority(board)
    baseline = ballot(board, prior, True)
    require(baseline == board["choice"] and baseline["action"] == original["action"], "lost historical vote")
    modified = transplant(board, old, new)
    priority = {new["question"] if q == old["question"] else q for q in prior}
    next_choice = ballot(modified, priority, False)
    return dict(offers=len(board["candidates"]), ranked=old["question"] in board["ranking_ready"],
                previous=list(action(baseline["action"])), revised=list(action(next_choice["action"])),
                previous_reason=baseline["reason"], revised_reason=next_choice["reason"])


def recover(seed, archive, target, *, attack=False):
    history = seed["history"]
    journal, samples, resolved = RouteReview(), [], []
    with target.open() as stream:
        for i, actual in enumerate(history[1:], 1):
            d = decision(seed, i, archive)
            issue = d["generated_route"]
            proposal = json.loads(next(stream))
            check_original(proposal, issue)
            event = dict(event_id=actual["event"], before_ref=history[i-1]["event"],
                         command_ref=actual["command"], action=d["action"],
                         dispatch=dict(decision_sha256=actual["decision"]))
            prior, response = history[i-1]["response"], actual["response"]
            if proposal["branch"]:
                case = compare(proposal["branch"], prior, event, menu(d), samples, journal, attack=attack)
                ballot = competition(d, proposal["branch"])
                case["isolated"] = case.pop("commands")
                case["isolated_vote_changed"] = case.pop("vote_changed")
                commands = {label: ballot[label] for label in ("revised", "previous")}
                resolved.append(dict(case, step=i, prefix=actual["prefix"], original=issue["selected"],
                                     ballot=ballot, commands=commands,
                                     vote_changed=commands["revised"] != commands["previous"]))
            elif journal.opportunities:
                frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
                prefix = Prefix(samples, frame, issue["selected"])
                unchanged = dict(d, generated_route=dict(issue, rested=[]))
                journal.rested(unchanged, frame, samples, {}, prefix, set(d["generated_reads"]["reads"]))
            result = json.loads(next(stream))
            checks = dict(generated_route=result, read_events=issue["reads"])
            row = journal.verify(event, d, checks, prior, response, "continuous", samples, i, actual["prefix"])
            require(json.loads(json.dumps(row)) == seed["issued"][i-1], "different original receipt or plan")
            windows = [np.asarray(frame, dtype=np.uint8) for frame in response["frame"]]
            journal.account(issue, paid_readings(issue, windows), actual["event"])
            samples.append(original(event, list(actual["action"]), np.asarray(prior["frame"][-1], dtype=np.uint8).ravel(),
                                    [frame.ravel() for frame in windows]))
        require(not stream.read(1), "unexpected future branch")
    return resolved

def evaluation(case, prior, answer, command, samples):
    grid = np.asarray(prior["frame"][-1], dtype=np.uint8)
    frames = np.asarray(answer["frame"], dtype=np.uint8)
    final = frames[-1]
    predicted = grid.copy()
    for effect in frozen_effects(samples, grid, command).values():
        if effect["phase"] == 0:
            for x, y in effect["members"]:
                predicted[y, x] = effect["value"]
    data = dict(progress=answer["levels_completed"]-prior["levels_completed"],
                errors=int((predicted != final).sum()))
    for label in ("revised", "previous"):
        item = case[label]
        if not item:
            data[label] = None
            continue
        outside = grid != final
        hits = 0
        for x, y, colour in item["goals"]:
            hits += int(final[y, x] == colour)
            outside[y, x] = False
        violations = [[j, x, y, colour, int(f[y, x])] for x, y, colour in item["holds"]
                      for j, f in enumerate(frames, 1) if f[y, x] != colour]
        data[label] = dict(hits=hits, members=len(item["goals"]), guard_visits=len(item["holds"])*len(frames),
                           violated=violations, attained=hits == len(item["goals"]) and not violations,
                           outside=int(outside.sum()))
    return data


def tasks(assignment):
    """A different unissued question can share one physical result, never a vote."""
    cases = assignment["opportunities"]
    if not assignment.get("probe_same_command"):
        return [t for t in cases if t["vote_changed"]]
    paired = []
    for t in cases:
        old, new = t["previous"], t["revised"]
        if not t["changed"] or t["vote_changed"] or not old or not new:
            continue
        if old["command"] != new["command"] or old["command"] == t["original"]:
            continue
        require(old["kind"] == new["kind"] == "experiment" and new["scope"] != old["scope"]
                and [r.get("redirect") for r in t["rested"] if r["scope"] == old["scope"]] == [new["scope"]],
                "unproven experiment redirection")
        paired.append(dict(t, commands=dict(probe=new["command"], issued=t["original"])))
    return paired


def physical(seed, assignment, folder, collect):
    game, history = seed["game"], seed["history"]
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(game in games, "unlisted game")
        folder.mkdir(parents=True)
        save(folder/"commit.json", assignment)
    require(assignment == read(folder/"commit.json"), "changed opportunity manifest")
    commit = file_digest(folder/"commit.json")
    used, results = set(), []
    probes = tasks(assignment)
    source = official(bundle, folder) if collect and probes else nullcontext(None)
    samples = [original(dict(event_id=now["event"], before_ref=ref["event"]), list(now["action"]),
                        np.asarray(ref["response"]["frame"][-1], dtype=np.uint8).ravel(),
                        [np.asarray(frame, dtype=np.uint8).ravel() for frame in now["response"]["frame"]])
               for ref, now in zip(history, history[1:])]
    with source as endpoint:
        for t in probes:
            index = t["step"]
            evidence, readings = {}, {}
            for label, cmd in t["commands"].items():
                wire = folder/f"{index}-{label}.jsonl.gz"
                require(file_digest(folder/"commit.json") == commit, "changed physical request")
                if endpoint:
                    capture_arm(endpoint, game, history[:index], cmd, wire, commit)
                arm, reply = read_arm(game, history[:index], cmd, wire, commit)
                for kind in ("guid", "card"):
                    identifier = (kind, arm[kind])
                    require(identifier[1] and identifier not in used, "repeated intervention")
                    used.add(identifier)
                evidence[label] = arm
                readings[label] = None
                if arm["status"] == "aligned":
                    if cmd == t["original"]:
                        require(reply == history[index]["response"], "archive was not reproduced")
                    readings[label] = evaluation(t, history[index-1]["response"], reply, cmd, samples[:index-1])
            results.append(dict(step=index, evidence=evidence, readings=readings))
    summary = dict(seal=commit, identifiers=len(used), outcomes=results)
    if collect:
        save(folder/"summary.json", summary)
    require(read(folder/"summary.json") == summary and file_digest(folder/"commit.json") == commit,
            "changed experimental responses")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("generate", "inspect", "attack", "collect", "review"))
    parser.add_argument("source", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("--julia", type=Path)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--probe-same-command", action="store_true",
                        help="test both unissued questions with a shared SDK result, separately from vote changes")
    args = parser.parse_args()
    seed, archive = inputs(args.source, args.decisions)
    if args.mode == "generate":
        require(args.julia, "missing Julia executable")
        generate(seed, archive, args.native, args.julia)
    manifest = dict(game=seed["game"], prefix=file_digest(args.source), decisions=file_digest(args.decisions),
                    native=file_digest(args.native), opportunities=recover(seed, archive, args.native,
                                                                        attack=args.mode == "attack"))
    if args.probe_same_command:
        manifest["probe_same_command"] = True
    if args.mode in ("collect", "review"):
        require(args.folder, "missing intervention directory")
        print(json.dumps(physical(seed, manifest, args.folder, args.mode == "collect"), sort_keys=True))
    else:
        print(json.dumps(manifest, sort_keys=True))
