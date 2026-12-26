"""Compare only public interventions with their already signed control questions."""

from collections import Counter, defaultdict
from hashlib import sha256
from math import factorial, prod
from pathlib import Path
import argparse
import resource
import time

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_receipts as receipts
from tests.bench.v21_unseen_protocol import digest, require, save


def positions(group, width):
    return [x+width*y for x, y in group]


def uniform(data):
    return data[0] if all(c == data[0] for c in data) else None


def read_state(image, cells, refs, q):
    colours = [uniform([image[p] for p in group]) for group in cells]
    occupied = [i for i, value in enumerate(colours, 1) if value == q["color"]]
    present = [t for t, mask, colour in refs if all(image[p] == colour for p in mask)]
    covered = sorted(set(present).intersection(occupied))
    return dict(colours=colours, occupied=occupied, present=present, covered=covered,
                reached=None not in colours and occupied == q["targets"] == covered)


def observe(question, model, session):
    """All ordered ordinary windows plus the pre-transition first return at a boundary."""
    start, replies, stop = session["start"], session["replies"], session["stop"]
    w = start.shape[-1]
    cells = [positions(g, w) for g in model["members"]]
    refs = [(ref["site"], positions(ref["pixels"], w), ref.get("color", question["color"]))
            for ref in question["refs"]]
    before = read_state(start.frames[-1], cells, refs, question)
    require(before["occupied"] == question["start"] and before["present"] == question["targets"],
            "stale question binding")
    readings = [[before]]
    for i, result in enumerate(replies, 1):
        require(result.shape[1:] == start.shape[1:], "unknown frame extent")
        ordinary = i < len(replies) or stop == "horizon"
        images = result.frames if ordinary else result.frames[:1]
        readings.append([read_state(frame, cells, refs, question) for frame in images])
    final = readings[-1][0]
    partial = {}
    for index in question["targets"]:
        first = next((t for t, segment in enumerate(readings) if index in segment[0]["covered"]), None)
        last_miss = max((t for t, segment in enumerate(readings)
                         if any(index not in row["covered"] for row in segment)), default=-1)
        partial[str(index)] = dict(first=first, stable=last_miss+1 if last_miss < len(replies) else None)
    actual = dict(progress=replies[-1].header["levels_completed"]-start.header["levels_completed"],
                  state=replies[-1].header["state"], issued=len(replies), stop=stop,
                  goal=final["reached"], partial=partial, occupied=final["occupied"], present=final["present"],
                  first=next((t for t, segment in enumerate(readings) if segment[0]["reached"]), None))
    return readings, actual


class Posterior:
    """Diagnostic split by actual branch readings only. This instance dies with the branch."""

    def __init__(self, model):
        self.before, self.after = [], []
        self.valid, self.counts = [], []
        for op in model["operations"]:
            left, right = {}, {}
            for k, part in enumerate(op["blocks"]):
                left.update({p: (k,) for p in part["sources"]})
                right.update({p: (k,) for p in part["targets"]})
            self.valid.append(True)
            self.counts.append(int(op["alternatives"]))
            self.before.append(left)
            self.after.append(right)

    def observe(self, key, op, a, b):
        x, y = self.before[key-1], self.after[key-1]
        for i in x:
            x[i] += (a[i-1],)
            y[i] += (b[i-1],)
        sizes = Counter(x.values())
        self.valid[key-1] &= (None not in a and None not in b and sizes == Counter(y.values())
                              and all(i in x or before == b[i-1] for i, before in enumerate(a, 1)))
        count = prod(factorial(v) for v in sizes.values()) if self.valid[key-1] else 0
        original, self.counts[key-1] = self.counts[key-1], count
        require(count <= original, "physical evidence cannot create a new past matching")
        explains = all(a[i-1] == b[j-1] and b[j-1] is not None for i, j in enumerate(op["move"], 1))
        return dict(prior=str(original), remaining=str(count), matches=explains)


def verify_prediction(session, model, query, branch):
    """The signed images remain rooted at the original prefix, including after a failure."""
    start = session["start"]
    frames, actual = observe(query, model, session)
    canvas = bytearray(start.frames[-1])
    cells = {p for g in model["members"] for p in positions(g, start.shape[-1])}
    posterior = Posterior(model)
    evidence = []
    failures = {}
    for i, receipt in enumerate(session["replies"], 1):
        signed = branch["forecasts"][i-1]
        require(signed["command"] == receipt.command, "different dispatched command")
        command = branch["keys"][i-1]
        op = model["operations"][command-1]
        for x, y, a, b in signed["writes"]:
            offset = x+y*receipt.shape[-1]
            require(canvas[offset] == a and a != b, "invalid signed edit")
            canvas[offset] = b
        require(sha256(canvas).hexdigest() == signed["image"], "modified signed image")
        known = signed["side"] != "unknown"
        ordinary = i < actual["issued"] or actual["stop"] == "horizon"
        missed = [p for p, (v, z) in enumerate(zip(canvas, receipt.frames[0], strict=True)) if v != z]
        wrong = [p for p in missed if p in cells]
        bad = dict(member=bool(wrong), occupied=frames[i][0]["occupied"] != branch["occupied"][i],
                   reference=frames[i][0]["present"] != query["targets"], unknown=not known,
                   screen=known and bool(missed))
        for k, value in bad.items():
            if value and k not in failures:
                failures[k] = i
        loc = {}
        for attr, delta in (("member", wrong), ("screen", missed if known else [])):
            if delta:
                p = delta[0]
                loc[attr] = [p % receipt.shape[2], p//receipt.shape[2], canvas[p], receipt.frames[0][p]]
        post = None
        if ordinary:
            post = posterior.observe(command, op, frames[i-1][-1]["colours"], frames[i][-1]["colours"])
        ordered = None
        if ordinary and known and set(op["windows"]) == {1}:
            ordered = not missed and len(receipt.frames) == 1
        evidence.append(dict(number=i, sample=session["samples"][i-1], ordinary=ordinary, errors=bad,
                             member_errors=len(wrong), screen_errors=len(missed) if known else None,
                             observed=[{k: v for k, v in item.items() if k != "colours"} for item in frames[i]],
                             first=loc, ordered=ordered, posterior=post))
    complete = actual["issued"] == len(branch["keys"])
    if not complete:
        failures["missing"] = actual["issued"]+1
    sustained = []
    for role in branch["roles"]:
        if role["reason"] in ("stable", "first_then_keep"):
            observed = actual["partial"][str(role["target"])]["stable"]
            sustained.append(dict(target=role["target"], expected=role["at"], actual=observed,
                                  held=observed is not None and observed <= role["at"], complete=complete))
    return dict(actual=actual, horizon=complete, observed=evidence, first=failures, holding=sustained)


def tally(counts, outcome, baseline):
    actual = outcome["actual"]
    observations, failures = outcome["observed"], outcome["first"]
    counts["plans"] += 1
    counts["command_budget"] += len(outcome["keys"])
    counts["issued"] += actual["issued"]
    counts["all_issued"] += outcome["horizon"]
    counts["goal"] += actual["goal"]
    counts["progress"] += actual["progress"] > 0
    counts["goal_progress"] += actual["goal"] and actual["progress"] > 0
    counts["terminal"] += actual["stop"] == "terminal"
    counts["members_complete"] += "member" not in failures and outcome["horizon"]
    counts["occupancy_complete"] += "occupied" not in failures and outcome["horizon"]
    counts["members_error"] += "member" in failures
    counts["occupancy_error"] += "occupied" in failures
    counts["holding"] += len(outcome["holding"])
    counts["held"] += sum(v["held"] and v["complete"] for v in outcome["holding"])
    counts["hold_censored"] += sum(not v["complete"] for v in outcome["holding"])
    counts["hold_failed"] += sum(v["complete"] and not v["held"] for v in outcome["holding"])
    unique = {(v["target"], v["expected"]): v for v in outcome["holding"]}
    counts["unique_hold"] += len(unique)
    counts["unique_held"] += sum(v["held"] and v["complete"] for v in unique.values())
    for item in observations:
        scope = "ordinary_" if item["ordinary"] else "boundary_"
        counts[scope+"steps"] += 1
        counts[scope+"member_correct"] += item["member_errors"] == 0
        counts[scope+"occupied_correct"] += not item["errors"]["occupied"]
        counts[scope+"screen_correct"] += item["screen_errors"] == 0
        counts[scope+"unknown"] += item["screen_errors"] is None
        counts[scope+"ordered"] += item["ordered"] is True
        counts[scope+"post_conflict"] += item["posterior"] is not None and not item["posterior"]["matches"]
        post = item["posterior"]
        if post:
            counts["refined"] += int(post["prior"]) > int(post["remaining"]) > 0
            counts["retired"] += int(post["prior"]) > 0 and int(post["remaining"]) == 0
    if baseline:
        counts["paired"] += 1
        counts["historical_goal"] += baseline["goal"]
        counts["historical_progress"] += baseline["progress"] > 0
        counts["historical_issued"] += baseline["issued"]
        a, b = actual["progress"] > 0, baseline["progress"] > 0
        counts["selected_only" if a and not b else "historical_only" if b and not a else
               "both" if a else "neither"] += 1


def strata():
    return defaultdict(Counter)


def audit(args):
    started = time.perf_counter_ns()
    args.output.mkdir(parents=True)
    args.workspace.mkdir(parents=True)
    source, certificate, start, end = receipts.manifest(args)
    archives, origin = inputs.histories(args.project, args.evidence, source["origin"]["game"], args.workspace)
    require(origin == source["origin"], "source drift")
    verifier = receipts.PublicLedger(archives, args.sdk)
    jobs = list(inputs.records(args.verified/"agenda.jsonl.gz"))
    require(len(jobs) == certificate["sessions"], "incomplete agenda")
    branch_records, controls = {}, {}
    statistics = strata()
    with inputs.writer(args.output/"sessions.jsonl.gz") as emit:
        for job in jobs:
            session = verifier.session(job)
            session["id"] = job["id"]
            for label in job["labels"]:
                if label.startswith("historical."):
                    controls[job["series"], job["index"], int(label.split(".")[1])] = session
                else:
                    require(label not in branch_records, "duplicate intervention")
                    branch_records[label] = session
            emit(dict(id=job["id"], samples=session["samples"], stop=session["stop"],
                      level=session["replies"][-1].header["levels_completed"]))
            for counts in (statistics["all"], statistics[job["series"]]):
                counts["sessions"] += 1
                counts["physical_prefix"] += job["index"]
                counts["physical_actions"] += len(session["samples"])
                counts[session["stop"]] += 1
                counts["claims"] += len(job["labels"])
    coverage = verifier.finish(end)
    require(end["counts"]["initial"] == certificate["sessions"] and
            statistics["all"]["physical_prefix"] == certificate["prefix_commands"], "missing prefix")
    roots = {(row["series"], row["index"]): row for row in inputs.records(args.signed/"opportunities.jsonl.gz")
             if row["ids"]}
    primary, signed, rank_one = strata(), strata(), strata()
    unique, signatures = strata(), set()
    first, answers = {}, {}
    paired, examples = Counter(), []
    budgets = Counter()
    with inputs.writer(args.output/"paths.jsonl.gz") as emit:
        for row in inputs.records(args.signed/"control.jsonl.gz"):
            series, n, arm = row["series"], row["index"], row["arm"]
            view = roots[series, n]["views"][arm]
            question = view["goals"][row["rank"]-1]
            defined = row["support"]["alternatives"] == "1"
            for branch in row["branches"]:
                main = any(r["reason"] == "selected" for r in branch["roles"])
                session = branch_records.pop(branch["id"])
                match = controls.get((series, n, len(branch["keys"])))
                original = None
                if match:
                    _, original = observe(question, view, match)
                    original["session"] = match["id"]
                analysis = verify_prediction(session, view, question, branch)
                result = dict(id=branch["id"], keys=branch["keys"], selected=main, session=session["id"],
                              relation=question["relation"], historical=original, **analysis)
                emit(result)
                scope = "opened" if series == inputs.FIFTH else "four"
                strata_names = [scope, scope+"/"+arm, series+"/"+arm, scope+"/"+question["relation"],
                                scope+("/unique" if defined else "/ambiguous")]
                for table in [signed, *([primary] if main else []), *([rank_one] if main and row["rank"] == 1 else [])]:
                    for name in strata_names:
                        tally(table[name], result, original)
                if main:
                    actual = result["actual"]
                    key = inputs.stamp([scope, arm, row["prefix"], pixels_of(question, view)])
                    if key not in signatures:
                        signatures.add(key)
                        tally(unique[scope+"/"+arm], result, original)
                    answers[series, n, arm, row["rank"]] = (question, view, row, result)
                    first.setdefault((series, arm), [n, len(branch["keys"]), actual["stop"]])
                    first.setdefault((series, arm, "level"), None)
                    if actual["progress"] > 0 and first[series, arm, "level"] is None:
                        first[series, arm, "level"] = [n, len(branch["keys"])]
                    summary = {k: result[k] for k in ("id", "session", "relation", "horizon", "actual",
                                                      "first", "historical", "holding")}
                    summary.update(length=len(branch["keys"]), alternatives=row["support"]["alternatives"],
                                   occupancy=branch["evidence"]["occupancy"], contents=branch["evidence"]["contents"],
                                   final=branch["final"])
                    examples.append(summary)
                    budgets[actual["stop"]] += len(branch["keys"])-actual["issued"]
    require(not branch_records, "unsummarized physical branch")
    # Arm contrasts are only meaningful on identical concrete target pixels.
    contrasts = []
    for (series, n, arm, rank), (q, m, _, value) in answers.items():
        if arm != "pooled":
            continue
        other = answers.get((series, n, "exact", rank))
        if other is None or pixels_of(q, m) != pixels_of(other[0], other[1]):
            paired["no_matched_question"] += 1
            continue
        baseline = other[3]
        left = value["actual"]["progress"] > 0
        right = baseline["actual"]["progress"] > 0
        interpretation = "both" if left and right else "pooled" if left else "exact" if right else "neither"
        group = "opened" if series == inputs.FIFTH else "four"
        paired[group+"/"+interpretation] += 1
        contrasts.append(dict(series=series, index=n, rank=rank, pooled=value["id"], exact=baseline["id"],
                              width=[len(value["keys"]), len(baseline["keys"])], result=interpretation))
    summary = dict(schema=source["schema"], old_archive=source["origin"], seal=start["seal"],
                   verification=start["verified"], sdk_finish=digest(args.sdk/"finish.json"),
                   physical=statistics, coverage=coverage, unissued=budgets, primary=primary, all_plans=signed,
                   rank_one=rank_one, unique_primary=unique, starts=len(roots),
                   unique_starts=len({v["prefix"] for v in roots.values()}), first={"/".join(k): v for k, v in first.items()},
                   matches=paired, contrasts=contrasts, examples=examples,
                   files={p: digest(args.output/p) for p in ("sessions.jsonl.gz", "paths.jsonl.gz")})
    save(args.output/"summary.json", summary)
    elapsed = time.perf_counter_ns()-started
    code = [Path(__file__), Path(receipts.__file__)]
    save(args.output/"costs.json", dict(elapsed_ns=elapsed, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                       files={p.name: digest(p) for p in code}, summary=digest(args.output/"summary.json")))
    print("physical", statistics["all"], "coverage", coverage, "matched", paired, flush=True)
    for name in ("four", "opened"):
        print(name, dict(primary[name]), flush=True)


def pixels_of(q, model):
    return (q["color"], [(model["members"][v["site"]-1], v["pixels"], v.get("color", q["color"]))
                         for v in q["refs"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "signed", "verified", "sdk", "workspace", "output"):
        parser.add_argument(field, type=Path)
    audit(parser.parse_args())
