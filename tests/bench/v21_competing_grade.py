"""Independent readback of all physical sessions. No SDK import or policy repair."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import resource
import time

from tests.bench import v21_competing_dispatch as dispatch
from tests.bench import v21_competing_freeze as freeze
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_receipts as receipts
from tests.bench import v21_control_cap_score as score
from tests.bench import v21_control_cap_sdk as adapter
from tests.bench.v21_unseen_protocol import digest, require, save


def header(args):
    start = inputs.read(args.sdk/"start.json")
    end = inputs.read(args.sdk/"finish.json")
    proof = dispatch.gate(args.signed, args.frozen, args.verified, args.checked, start["verified"])
    require(start["protocol"] == freeze.PROTOCOL and start["mode"] == "offline"
            and start["engine"] == digest(Path(adapter.__file__))
            and start["helper"] == digest(args.project/"scripts/v21_adjacent_interventions.py")
            and start["program"] == digest(Path(dispatch.__file__))
            and start["scoring"] == dispatch.METRICS and start["counts"] == proof["counts"]
            and start["agenda"] == proof["files"]["agenda.jsonl.gz"]
            and start["seal"] == proof["seal"] and start["origin"] == proof["origin"], "changed SDK registration")
    require(end["start"] == digest(args.sdk/"start.json")
            and end["ledger"] == digest(args.sdk/"actual.jsonl.gz"), "wrong SDK receipts")
    return proof, end


class Ledger(receipts.PublicLedger):
    last = None

    def read(self, job, role, index, cmd):
        sample, pos = super().read(job, role, index, cmd)
        self.last = sample
        return sample, pos


def context(model):
    width = model["extent"][1]
    question = model["question"]
    cells = [score.positions(group, width) for group in model["members"]]
    refs = [(ref["site"], score.positions(ref["pixels"], width), ref.get("color", question["color"]))
            for ref in question["refs"]]
    return cells, refs, question


def follow(node, state, question):
    if state["present"] != question["targets"]:
        return None
    choices = [branch["next"] for branch in node["children"] if branch["reading"]["values"] == state["colours"]]
    require(len(choices) < 2, "nondeterministic observation guard")
    return choices[0] if choices else None


class Commands:
    """Re-derive which command was lawful from the preceding SDK sample alone."""

    def __init__(self, job, model, ledger):
        self.job, self.model, self.ledger = job, model, ledger
        self.traversed = []

    def __len__(self):
        return self.job["budget"]

    def __getitem__(self, index):
        return self.traversed[index]

    def __iter__(self):
        node = self.model["selected"]
        data = context(self.model)
        while node["kind"] == "read":
            self.traversed.append(self.model["bindings"][node["key"]-1])
            yield self.traversed[-1]
            observed = score.read_state(self.ledger.last.frames[-1], *data)
            node = follow(node, observed, data[-1])
            if node is None:
                return
        for key in node.get("keys", ()):
            self.traversed.append(self.model["bindings"][key-1])
            yield self.traversed[-1]


def grade_path(model, session, node=None):
    cells, refs, question = context(model)
    replies = session["replies"]
    initial = session["start"]
    require(sha256(initial.frames[-1]).hexdigest() == model["reference"], "changed physical starting frame")
    source = score.read_state(initial.frames[-1], cells, refs, question)
    require(source["occupied"] == question["start"] and source["present"] == question["targets"],
            "wrong goal or starting state")
    trace = [[source]]
    rows = []
    probes = idx = 0
    active = node is not None
    for t, response in enumerate(replies, 1):
        require(response.shape[1:] == initial.shape[1:], "changed frame shape")
        ordinary = t < len(replies) or session["stop"] == "horizon"
        prediction = None
        if active:
            require(node and node["kind"] != "unresolved", "unlicensed continuation")
            if node["kind"] == "read":
                probes += 1
                key = node["key"]
                prediction = node["prediction"]
            else:
                key = node["keys"][idx]
                prediction = node["steps"][idx]
                idx += 1
            require(model["bindings"][key-1] == response.command, "policy changed during execution")
        states = []
        for j, frame in enumerate(response.frames, 1):
            if not ordinary and j > 1:
                rows.append(dict(step=t, window=j, phase="boundary_later"))
                continue
            state = score.read_state(frame, cells, refs, question)
            states.append(state)
            if prediction is None:
                continue
            phase = "ordinary" if ordinary and j == response.shape[0] else "intermediate" if ordinary else "boundary_first"
            errors = [p for group, value in zip(cells, prediction["values"], strict=True)
                      for p in group if frame[p] != value]
            known = prediction["side"] != "unknown"
            rows.append(dict(step=t, window=j, phase=phase, member=len(errors),
                             first_pixel=min(errors) if errors else None,
                             occupied=state["occupied"] == prediction["occupied"],
                             references=state["present"] == question["targets"],
                             known=known, screen=known and sha256(frame).hexdigest() == prediction["screen"],
                             common=prediction["common"], certain=prediction["certain"],
                             covered=state["covered"]))
        trace.append(states)
        if active and node["kind"] == "read":
            node = follow(node, states[-1], question)
            rows[-1]["guard"] = "mismatch" if node is None else "matched"
    goal = trace[-1][-1]["reached"]
    progress = replies[-1].header["levels_completed"] - initial.header["levels_completed"]
    finish = "historical"
    hold = None
    if active:
        if node is None:
            finish = "mismatch"
        elif node["kind"] == "unresolved":
            finish = "no_suffix"
        elif node["kind"] == "read" or idx < len(node["keys"]):
            finish = "interrupted"
        else:
            finish = "completed"
        if node and node.get("stable"):
            anchor = node["stable"]["site"]
            at = probes+node["stable"]["at"]
            last = max((i for i, states in enumerate(trace) if any(anchor not in s["covered"] for s in states)),
                       default=-1)
            hold = dict(site=anchor, at=at, last_miss=last,
                        verified=finish == "completed" and last < at <= len(replies))
    result = dict(issued=len(replies), progress=progress, goal=goal, stop=session["stop"],
                  probes=probes, finish=finish, hold=hold)
    return result, rows


def count_path(data, windows, budget):
    completed = data["finish"] == "completed"
    progress = data["progress"] > 0
    counts = Counter(plans=1, budget=budget, issued=data["issued"], goal=int(data["goal"]),
                     progress=int(progress), strict=int(completed and progress and data["goal"]),
                     goal_without_progress=int(data["goal"] and not progress),
                     progress_without_goal=int(progress and not data["goal"]), probes=data["probes"])
    counts[data["finish"]] += 1
    counts["stop_"+data["stop"]] += 1
    if data["hold"]:
        counts.update(hold=1, verified_hold=int(data["hold"]["verified"]))
    evaluated = []
    for row in windows:
        phase = row["phase"]
        counts[phase] += 1
        if phase == "boundary_later":
            continue
        counts[phase+"_member"] += row["member"] == 0
        counts[phase+"_occupied"] += row["occupied"]
        counts[phase+"_screen"] += row["screen"]
        counts[phase+"_unknown"] += not row["known"]
        counts[phase+"_guaranteed"] += row["common"]
        counts[phase+"_common_correct"] += row["common"] and row["occupied"]
        counts[phase+"_certain"] += row["certain"]
        counts[phase+"_certain_correct"] += row["certain"] and row["member"] == 0
        if "guard" in row:
            counts["guard_"+row["guard"]] += 1
        if phase != "intermediate":
            evaluated.append(row)
    require(len(evaluated) == data["issued"], "missing endpoint")
    counts.update(full_member=int(completed and all(not r["member"] for r in evaluated)),
                  full_occupied=int(completed and all(r["occupied"] for r in evaluated)),
                  full_screen=int(completed and all(r["screen"] for r in evaluated)))
    return counts


def compare(counters, a, b, first, second):
    counters["common"] += 1
    counters["same_commands"] += first == second
    counters["same_first"] += first[0] == second[0]
    counters["shorter_issued"] += len(first) > len(second)
    counters["longer_issued"] += len(first) < len(second)
    x, y = a["progress"] > 0, b["progress"] > 0
    counters["both" if x and y else "new_only" if y else "old_only" if x else "neither"] += 1


def grade(args):
    start = time.perf_counter_ns()
    proof, end = header(args)
    args.output.mkdir(parents=True)
    args.workspace.mkdir(parents=True)
    files, origin = inputs.histories(args.project, args.evidence, proof["origin"]["game"], args.workspace)
    require(origin == proof["origin"], "changed public captures")
    jobs, policies = dispatch.tables(args.frozen, proof)
    opportunities = {(r["series"], r["index"]): r for r in inputs.records(args.frozen/"opportunities.jsonl.gz")
                     if r.get("plan")}
    ledger = Ledger(files, args.sdk)
    groups = defaultdict(dict)
    totals = Counter()
    missing = set()
    with inputs.writer(args.output/"sessions.jsonl.gz") as write:
        for i, job in enumerate(jobs, 1):
            model = policies[job["contract"]]
            adaptive = job["commands"] is None
            cmd = Commands(job, model, ledger) if adaptive else job["commands"]
            require(len(cmd) == job["budget"], "changed maximum length")
            session = ledger.session(dict(job, commands=cmd))
            key = job["series"], job["index"]
            require(opportunities[key]["contract"] == job["contract"], "swapped controlled prefix")
            for label in job["labels"]:
                require(label not in groups[key], "duplicate label")
                groups[key][label] = (job, session)
            for row in job["skipped"]:
                missing.add((*key, row["width"], row["reason"]))
            totals.update(sessions=1, issued=len(session["replies"]), budget=job["budget"], adaptive=int(adaptive))
            for group, enabled in (("any", True), ("guarded", adaptive),
                                   ("policy", any(not k.startswith("historical.") for k in job["labels"])),
                                   ("history", any(k.startswith("historical.") for k in job["labels"]))):
                if enabled:
                    totals[group+"_sessions"] += 1
                    totals[group+"_budget"] += job["budget"]
                    totals[group+"_issued"] += len(session["replies"])
                    totals[group+"_stop_"+session["stop"]] += 1
            write(dict(id=job["id"], labels=job["labels"], samples=session["samples"], stop=session["stop"]))
            if i % 500 == 0:
                print(i, dict(ledger.counts), flush=True)
    comparisons = ledger.finish(end)
    require(not comparisons["divergent_returns"] and set(groups) == set(opportunities), "incomplete or split prefix")
    metrics = defaultdict(Counter)
    pairs = defaultdict(Counter)
    distinct = defaultdict(set)
    with inputs.writer(args.output/"paths.jsonl.gz") as write:
        for key, table in groups.items():
            question = opportunities[key]
            model = policies[question["contract"]]
            cohort = key[0]
            label = "repeated" if question["repeated"] else "prior"
            outcomes = {}
            for arm, node in (("previous", model["incumbent"]), ("preferred", model["incumbent"]),
                              ("uniform", model["uniform"]), ("feedback", model["selected"])):
                if arm == "previous" and not question["previous"] or node["kind"] == "unresolved":
                    require(arm not in table, "spurious historical or uniform claim")
                    continue
                job, session = table[arm]
                data, rows = grade_path(model, session, node)
                result = count_path(data, rows, job["budget"])
                seq = [sample.command for sample in session["replies"]]
                outcomes[arm] = data, seq
                control = table.get(f'historical.{job["budget"]}')
                baseline = None
                if control:
                    baseline = grade_path(model, control[1])[0]
                    a, b = data["progress"] > 0, baseline["progress"] > 0
                    result["paired"] += 1
                    result["both" if a and b else "policy_only" if a else "history_only" if b else "neither"] += 1
                else:
                    result["missing"] += 1
                for view in ("all", label, model["status"]):
                    tag = f"{cohort}.{view}.{arm}"
                    metrics[tag].update(result)
                    distinct[tag].add((model["reference"], inputs.stamp(model["question"]), inputs.stamp(seq)))
                write(dict(series=cohort, index=key[1], prefix=question["prefix"], previous=question["previous"],
                           repeated=question["repeated"], contract=question["contract"], arm=arm,
                           status=model["status"], session=job["id"], budget=job["budget"], commands=seq,
                           actual=data, windows=rows, historical=baseline))
            for name in ("previous", "preferred", "uniform"):
                if name not in outcomes or "feedback" not in outcomes:
                    continue
                a, first = outcomes[name]
                b, second = outcomes["feedback"]
                for view in ("all", label, model["status"]):
                    compare(pairs[f"{cohort}.{view}.{name}.feedback"], a, b, first, second)
    for tag, states in distinct.items():
        metrics[tag]["distinct_frame_question_executed"] = len(states)
    save(args.output/"summary.json", dict(protocol=freeze.PROTOCOL, source=digest(Path(__file__)),
                                         checked=digest(args.checked), ledger=end["ledger"],
                                         files={f: digest(args.output/f) for f in ("paths.jsonl.gz", "sessions.jsonl.gz")},
                                         physical=totals, usage=end["counts"], observed=comparisons, metrics=metrics,
                                         pairs=pairs, missing=Counter(x[-1] for x in missing)))
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(digest(args.output/"summary.json"), totals, comparisons, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "signed", "frozen", "verified", "checked", "sdk", "workspace", "output"):
        parser.add_argument(field, type=Path)
    grade(parser.parse_args())
