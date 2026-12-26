"""Reopen all signed plans and independently pair each with its physical SDK branch."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import resource
import statistics
import time

import numpy as np

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_plans as plans
from tests.bench import v21_control_cap_receipts as receipts
from tests.bench import v21_control_cap_score as score
from tests.bench import v21_control_cap_sdk as engine
from tests.bench import v21_inverse_review as inverse
from tests.bench import v21_shared_controls as review
from tests.bench import v21_shared_dispatch as dispatch
from tests.bench.v21_unseen_protocol import digest, require, save


def manifest(args):
    start = inputs.read(args.sdk/"start.json")
    end = inputs.read(args.sdk/"finish.json")
    verified = review.gate(args.signed, args.verified, start["verified"])
    require(start["mode"] == "offline" and start["protocol"] == review.PROTOCOL and
            start["program"] == digest(Path(dispatch.__file__)) and start["engine"] == digest(Path(engine.__file__))
            and start["helper"] == digest(args.project/"scripts/v21_adjacent_interventions.py") and
            start["seal"] == verified["seal"] and start["agenda"] == verified["files"]["agenda.jsonl.gz"]
            and start["scoring"] == dispatch.METRICS and start["counts"] == verified["counts"] and
            start["origin"] == verified["origin"], "changed physical review")
    require(end["start"] == digest(args.sdk/"start.json") and end["ledger"] == digest(args.sdk/"actual.jsonl.gz"),
            "changed physical receipts")
    return verified, end


def physical(args, files, end, emit):
    ledger = receipts.PublicLedger(files, args.sdk)
    by_label, physical_count, agendas = {}, Counter(), defaultdict(list)
    for job in inputs.records(args.verified/"agenda.jsonl.gz"):
        session = ledger.session(job)
        session["id"] = job["id"]
        cut = job["series"], job["index"]
        agendas[cut].append(job)
        for label in job["labels"]:
            key = (*cut, label)
            require(key not in by_label, "repeated scheduled label")
            by_label[key] = session
        control = any(s.startswith("historical.") for s in job["labels"])
        plan = any(s in review.MODES for s in job["labels"])
        for flag, group in ((control, "control"), (plan, "plan"), (True, "all")):
            if flag:
                physical_count[group+"_sessions"] += 1
                physical_count[group+"_proposed"] += len(job["commands"])
                physical_count[group+"_issued"] += len(session["replies"])
                physical_count[group+"_"+session["stop"]] += 1
        emit(dict(id=job["id"], labels=job["labels"], samples=session["samples"], stop=session["stop"]))
    compared = ledger.finish(end)
    require(not compared.get("divergent_returns"), "nonidentical responses to a shared real path")
    return by_label, agendas, dict(physical_count, **compared)


def operation_model(plan):
    slots = {tuple(site): i for i, site in enumerate(plan["sites"], 1)}
    result = []
    for rule, move in zip(plan["rules"], plan["moves"], strict=True):
        active = [slots[tuple(site)] for site in rule["sites"]]
        blocks = [{key: [active[j-1] for j in block[key]] for key in ("sources", "targets")}
                  for block in rule["blocks"]]
        result.append(dict(blocks=blocks, move=move, alternatives=rule["alternatives"]))
    return dict(operations=result, members=plan["members"])


def evaluate(plan, session, claim=None):
    """A held membership is observed from all frames, never from a hidden identity."""
    q = plan["question"]
    start, replies, stop = session["start"], session["replies"], session["stop"]
    _, height, width = start.shape
    cells = [score.positions(group, width) for group in plan["members"]]
    refs = [(r["site"], score.positions(r["pixels"], width), r.get("color", q["color"])) for r in q["refs"]]
    initial = score.read_state(start.frames[-1], cells, refs, q)
    require(initial["occupied"] == q["start"] and initial["present"] == q["targets"], "stale goal")
    readings = [[initial]]
    windows = []
    if claim:
        model = operation_model(plan)
        alternatives = score.Posterior(model)
        freezes = list(review.restore(plan))
        require([sha256(image.tobytes()).hexdigest() for image in freezes] == claim["readout"] and
                len(freezes) == len(claim["commands"]) == len(plan["path"]), "changed signed prediction")
    active = np.array([i for group in cells for i in group])
    for i, reply in enumerate(replies, 1):
        require(reply.shape[1:] == (height, width), "unknown extent")
        ordinary = i < len(replies) or stop == "horizon"
        terminal = len(reply.frames)-1 if ordinary else 0
        step = []
        previous = readings[-1][-1]
        for j, data in enumerate(reply.frames):
            if not ordinary and j:
                windows.append(dict(step=i, window=j+1, phase="boundary_later"))
                continue
            state = score.read_state(data, cells, refs, q)
            step.append(state)
            if not claim:
                continue
            fixed = plan["steps"][i-1]
            require(reply.command == fixed["command"] == claim["commands"][i-1], "wrong physical click")
            errors = np.frombuffer(data, dtype=np.uint8) != freezes[i-1].ravel()
            role_error = int(errors[active].sum())
            screen_error = int(errors.sum())
            phase = "ordinary" if ordinary and j == terminal else "intermediate" if ordinary else "boundary_first"
            bad = int(np.argmax(errors)) if screen_error else None
            wrong = dict(cell=[bad % width, bad//width], expected=int(freezes[i-1].flat[bad]),
                         observed=data[bad]) if bad is not None else None
            row = dict(step=i, window=j+1, phase=phase, member=role_error, outside=screen_error-role_error,
                       known=fixed["side"] != "unknown", occupied=state["occupied"] == plan["trace"][i-1],
                       goals=state["covered"], references=state["present"] == q["targets"], first=wrong)
            if phase == "ordinary":
                key = plan["path"][i-1]
                row["revision"] = alternatives.observe(key, model["operations"][key-1], previous["colours"],
                                                       state["colours"])
            windows.append(row)
        readings.append(step)
    goal = readings[-1][-1]["reached"]
    first = next((i for i, states in enumerate(readings) if states[-1]["reached"]), None)
    observed = {}
    for target in q["targets"]:
        arrived = next((i for i, states in enumerate(readings) if target in states[-1]["covered"]), None)
        last_miss = max((i for i, states in enumerate(readings)
                         if any(target not in s["covered"] for s in states)), default=-1)
        observed[str(target)] = dict(first=arrived, stable=last_miss+1 if last_miss < len(replies) else None)
    stable = plan["purpose"]["stable"]
    hold = None
    if stable:
        bit = observed[str(stable["site"])]["stable"]
        hold = dict(site=stable["site"], planned=stable["at"], actual=bit,
                    verified=bit is not None and bit <= stable["at"] and len(replies) == len(plan["path"]))
    delta = replies[-1].header["levels_completed"]-start.header["levels_completed"]
    facts = dict(session=session["id"], issued=len(replies), stop=stop, progress=delta,
                 goal=goal, first=first, partial=observed, hold=hold)
    return facts, windows


def plan_totals(facts, budget, windows):
    complete = facts["issued"] == budget
    endpoint = [row for row in windows if row["phase"] in ("ordinary", "boundary_first")]
    require(len(endpoint) == facts["issued"], "missing scored window")
    result = Counter(plans=1, budget=budget, issued=facts["issued"], full=int(complete), goal=int(facts["goal"]),
                     progress=int(facts["progress"] > 0), goal_progress=int(facts["goal"] and facts["progress"] > 0),
                     goal_without_progress=int(facts["goal"] and not facts["progress"]),
                     progress_without_goal=int(not facts["goal"] and facts["progress"] > 0),
                     strict=int(complete and facts["goal"] and facts["progress"] > 0),
                     terminal=int(facts["stop"] == "terminal"))
    if facts["hold"]:
        result.update(hold=1, verified_hold=int(facts["hold"]["verified"]),
                      hold_full=int(complete), hold_unissued=int(facts["hold"]["planned"] > facts["issued"]))
    result.update(full_member=int(complete and all(not r["member"] for r in endpoint)),
                  full_occupied=int(complete and all(r["occupied"] for r in endpoint)),
                  full_screen=int(complete and all(r["known"] and not r["member"] and not r["outside"]
                                                   for r in endpoint)))
    for r in windows:
        key = r["phase"]
        result[key] += 1
        if key == "boundary_later":
            continue
        result[key+"_member"] += r["member"] == 0
        result[key+"_occupied"] += r["occupied"]
        result[key+"_unknown"] += not r["known"]
        result[key+"_screen"] += r["known"] and not r["member"] and not r["outside"]
        if "revision" in r:
            rev = r["revision"]
            result["narrowed"] += int(rev["prior"]) > int(rev["remaining"]) > 0
            result["retired"] += rev["remaining"] == "0"
            result["chosen_conflict"] += not rev["matches"]
    return result


def target_id(plan):
    q = plan["question"]
    return inputs.stamp([q["color"], [plan["members"][j-1] for j in q["targets"]], [
        (ref.get("color", q["color"]), ref["pixels"]) for ref in q["refs"]]])


def compare(total, old, new):
    total["cuts"] += 1
    if not old or not new:
        total["absent" if not old and not new else "lost" if not new else "added"] += 1
        if not old and new:
            total["added_progress"] += new["progress"] > 0
        return
    total["both"] += 1
    total["same_first"] += old["first"] == new["first"]
    total["same_command_path"] += old["session"] == new["session"]
    total["same_members"] += old["members"] == new["members"]
    if old["target"] != new["target"]:
        total["different_target"] += 1
        return
    total["same_target"] += 1
    total["incumbent_steps"] += old["length"]
    total["candidate_steps"] += new["length"]
    total["shorter"] += new["length"] < old["length"]
    total["longer"] += new["length"] > old["length"]
    total["equal_length"] += new["length"] == old["length"]
    a, b = old["progress"] > 0, new["progress"] > 0
    total["joint" if a and b else "old_only" if a else "new_only" if b else "neither"] += 1


def check_layers(plan, expected, native, seen, costs, limit):
    k = expected["diagram"]
    row = native[k]
    q = plan["question"]
    index = inputs.stamp([plan["moves"], q["targets"], len(q["start"])])
    if index not in seen:
        g = plans.graph(operation_model(plan), q)
        body = inverse.wire(g)
        require(body == row["request"].encode() and sha256(body).hexdigest() == k, "different finite dynamics")
        version, joint, layers, projection = inverse.projections(g, row["reply"])
        result = row["result"]
        require(version == [result["versions"][p] for p in inverse.PACKAGES] and
                projection == result["projection"] and joint == result["joint"] and layers == result["layers"] and
                k == result["input_sha256"] and sha256(row["reply"].encode()).hexdigest() == result["output_sha256"],
                "incorrect native result")
        verified = inverse.check_distances(g, result)
        require(verified["equalizers"] == projection["equalizers"], "wrong native query count")
        costs.update(physical=1, expected_equalizers=verified["equalizers"], pullbacks=len(g["subsets"])-1,
                     layer_input=len(body), layer_output=len(row["reply"].encode()))
        costs.update({key: v for key, v in verified.items() if key != "elapsed_ns"})
        seen[index] = k, g, result
    actual = review.inverse_evidence(plan, seen, argparse.Namespace(limit=limit), None, None, costs)
    require(actual == expected, "changed inverse policy")


def old_agenda(folder):
    archived = set()
    anchors = set()
    for row in inputs.records(folder/"preflight/agenda.jsonl.gz"):
        anchors.add(row["prefix"])
        archived.add((row["prefix"], inputs.stamp(row["commands"])))
    return anchors, archived


def timings(ns):
    return dict(count=len(ns), total_ns=sum(ns), median_ns=statistics.median(ns),
                p95_ns=sorted(ns)[(95*len(ns)-1)//100], peak_ns=max(ns))


def grade(args):
    started = time.perf_counter_ns()
    args.workspace.mkdir(parents=True)
    args.output.mkdir(parents=True)
    proof, end = manifest(args)
    files, origin = inputs.histories(args.project, args.evidence, proof["origin"]["game"], args.workspace)
    require(origin == proof["origin"], "changed historical inputs")
    with inputs.writer(args.output/"sessions.jsonl.gz") as emit:
        sessions, agendas, totals = physical(args, files, end, emit)
    require(totals["all_sessions"] == proof["counts"]["sessions"] and
            totals["all_proposed"] == proof["counts"]["branches"], "physical cost drift")
    old, matched = old_agenda(args.cap)
    costs = Counter()
    native_rules = review.check_diagrams(args.signed, review.seal(args.signed),
                                         args.cap/"versions/v21_local_run.toml", costs)
    native = {item["key"]: item for item in inputs.records(args.verified/"native.jsonl.gz")}
    views = {}
    timing = defaultdict(list)
    metrics = defaultdict(Counter)
    pairs = defaultdict(Counter)
    unique = defaultdict(set)
    claims = inputs.records(args.verified/"claims.jsonl.gz")
    with inputs.writer(args.output/"paths.jsonl.gz") as emit:
        for i, group in enumerate(inputs.SERIES, 1):
            tape = list(inputs.tape(files[group]))
            history = {}
            before = None
            frozen = inputs.records(args.signed/f"offers-{i}.jsonl.gz")
            proposals = {}
            for (meta, event), offer in zip(tape, frozen, strict=True):
                index = meta["index"]
                state = np.frombuffer(event.image, dtype=np.uint8).reshape(event.height, event.width)
                if meta["consecutive"]:
                    history[str(index)] = (meta["command"], before, state)
                else:
                    history.clear()
                before = state
                require(offer["key"] == meta["command"] and offer["image"] == meta["image"] and
                        offer["index"] == index and offer["observations"] == len(history) and
                        [r["mode"] for r in offer["arms"]] == (list(review.MODES) if history else []),
                        "missing opportunity")
                outcomes = {}
                for arm in offer["arms"]:
                    mode = arm["mode"]
                    tag = group+"."+mode
                    timing[tag].append(arm["elapsed_ns"])
                    metrics[tag]["queries"] += 1
                    if arm["binding_review"]:
                        review_row = arm["binding_review"]
                        metrics[tag].update(certified=review_row["accepted"], coordinates=review_row["coordinates"],
                                            rejected=len(review_row["rejected"]))
                    plan = review.verify_arm(arm, meta, state, history, native_rules, costs)
                    if plan is None:
                        metrics[tag][arm["status"]] += 1
                        continue
                    claim = next(claims)
                    path = [s["command"] for s in plan["steps"]]
                    require((group, index, mode, meta["prefix"], path, inputs.stamp(plan)) ==
                            tuple(claim[k] for k in ("series", "index", "mode", "prefix", "commands", "plan")),
                            "missing or rearranged frozen control")
                    proposals.setdefault(index, {})[mode] = path
                    check_layers(plan, claim["inverse"], native, views, costs, proof["limit"])
                    actual = sessions[group, index, mode]
                    facts, windows = evaluate(plan, actual, claim)
                    length = len(path)
                    targets = target_id(plan)
                    members = inputs.stamp(plan["members"])
                    outcomes[mode] = dict(target=targets, first=path[0], members=members, length=length,
                                          progress=facts["progress"], session=facts["session"])
                    controls = {}
                    for width in {1, length}:
                        contrast = sessions.get((group, index, f"historical.{width}"))
                        controls[str(width)] = None if not contrast else evaluate(plan, contrast)[0]
                    baseline = controls[str(length)]
                    first = controls["1"]
                    same_old = (meta["prefix"], inputs.stamp(path)) in matched
                    anchored = meta["prefix"] in old
                    common = bool(plan.get("shared_bindings"))
                    total = plan_totals(facts, length, windows)
                    total["first_control"] = int(bool(first))
                    total["first_same"] = int(bool(first) and
                                              sessions[group, index, "historical.1"]["replies"][0].command == path[0])
                    if baseline:
                        incumbent = baseline["progress"] > 0
                        candidate = facts["progress"] > 0
                        total["paired"] += 1
                        total["historical_goal"] += baseline["goal"]
                        total["historical_progress"] += incumbent
                        total["historical_issued"] += baseline["issued"]
                        total["both" if candidate and incumbent else "candidate_only" if candidate else
                              "historical_only" if incumbent else "neither"] += 1
                    else:
                        total["no_control"] += 1
                    total["ambiguous"] += plan["answer"]["status"] != "yes"
                    total["use_shared_first"] += int("binding" in arm["probe"])
                    for sub in (tag, tag+(".shared" if common else ".unpooled"),
                                tag+(".different" if anchored and not same_old else ".same" if same_old else ".new")):
                        metrics[sub].update(total)
                        unique[sub].add((meta["image"], targets, inputs.stamp(path)))
                    emit(dict(series=group, index=index, mode=mode, plan=claim["plan"], target=targets, members=members,
                              length=length, shared=common, chosen=arm["kind"], anchored=anchored,
                              same_old_commands=same_old, outcome=facts, windows=windows, controls=controls))
                if offer["arms"]:
                    for a, b in (("exact", "representative"), ("representative", "observed"), ("exact", "observed")):
                        compare(pairs[f"{group}.{a}.{b}"], outcomes.get(a), outcomes.get(b))
            regenerated = list(review.schedule(group, tape, proposals))
            actual = [row for (series, _), rows in agendas.items() if series == group for row in rows]
            require(regenerated == actual, "changed intervention panel")
            print(group, "audited", len(proposals), len(actual), flush=True)
    require(next(claims, None) is None and costs["logical"] == proof["counts"]["plans"] and
            {v[0] for v in views.values()} == set(native) and
            costs == Counter({k: v for k, v in proof["cost"].items() if k != "native_ns"}),
            "incomplete independent reconstruction")
    for name, rows in unique.items():
        metrics[name]["distinct_frame_target_commands"] = len(rows)
    scripts = [Path(__file__), Path(receipts.__file__), Path(score.__file__)]
    summary = dict(protocol=review.PROTOCOL, seal=proof["seal"], verified=digest(args.verified/"verified.json"),
                   ledger=end["ledger"], usage=end["counts"], physical=totals, checks=costs,
                   metrics=metrics, pairs=pairs, timing={k: timings(rows) for k, rows in timing.items()},
                   code={f.name: digest(f) for f in scripts},
                   files={name: digest(args.output/name) for name in ("sessions.jsonl.gz", "paths.jsonl.gz")})
    save(args.output/"summary.json", summary)
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-started,
                                           max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(digest(args.output/"summary.json"), totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "cap", "signed", "verified", "sdk", "workspace", "output"):
        parser.add_argument(field, type=Path)
    grade(parser.parse_args())
