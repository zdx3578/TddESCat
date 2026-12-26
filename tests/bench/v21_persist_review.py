"""Compare two independently frozen projections, retaining the prior three-arm error cohort."""

from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path
import argparse
import gzip
import json
import resource
import time

from tests.bench import (
    v21_advance_compare as c, v21_advance_laws, v21_persist_check, v21_persist_diagrams,
    v21_persist_past, v21_persist_roles,
)
from tests.bench.v21_path_audit import archive
from tests.bench.v21_unseen_protocol import BATCHES, development, digest, require, save


# These constants bind the evaluation cohort, never a proposed decision.
PAIRED = "8609553c4133eeefd9d4073d8524a5409fc9e5a48964748f35617e1c22295781"
ADDED = ("freeze.py", "freeze.jl", "guards.jl", "tracks.jl", "basis.jl", "cap.jl", "cap.g", "cycle.jl")
TAGS = ("state", "persistent")


def selection(folder, state):
    path = folder / "summary.json"
    require(digest(path) == PAIRED, "not the registered error cohort")
    table = c.read(path)
    require(state.model == table["models"]["state"] and
            digest(state.audit / "summary.json") == table["reviews"]["state"], "wrong prior arm")
    file = folder / "second-errors.jsonl.gz"
    require(digest(file) == table["evidence"][file.name], "changed focus list")
    with gzip.open(file) as stream:
        chosen = {}
        for row in map(json.loads, stream):
            if (row["first_order"] == row["fresh"] == "correct" and row["second"]["clock"] != "correct"
                    and row["second"]["state"] != "correct"):
                require(row["case"] not in chosen, "repeated focus")
                chosen[row["case"]] = row["second"]["state"]
    expected = table["summary"]["second"]["residual_first_correct_fresh_correct"]
    require(len(chosen) == expected, "incomplete focus")
    return chosen


def add_fields(subject, step):
    result = dict()
    if step is None:
        return result
    if step["net"] not in ("unknown", "hold"):
        for val in step["net"].split():
            x, y, old, new = map(int, val.split(","))
            i = y*subject.width+x
            require(subject.pixels[i] == old and i not in result, "wrong comparison prestate")
            result[i] = new
    return result


def second_pixels(sample, step, tag, counts):
    """Only evaluate pixel receipts conditional on the same first endpoint."""
    expected = {i: v for i, v in enumerate(sample.result) if sample.pixels[i] != v}
    issued = add_fields(sample, step)
    exact = sum(expected.get(i) == v for i, v in issued.items())
    counts.update({tag+"_asked": 1, tag+"_empty": int(not expected), tag+"_actual": len(expected),
                   tag+"_written": len(issued), tag+"_exact": exact, tag+"_missed": len(expected)-exact,
                   tag+"_false": len(issued)-exact, tag+"_unknown": int(step is None or step["after"] == "-")})


def focus_result(row, predictions, next_item, records, emit):
    outcomes = {}
    px = Counter()
    for tag, (start, path) in predictions.items():
        require(c.verdict(start, "order", 1) == "correct" and c.verdict(start, "endpoint", 1) == "correct",
                "not an exact first window")
        outcome = c.verdict(start, "endpoint", 2)
        outcomes[tag] = outcome
        records[tag+"_"+outcome] += 1
        records[tag+"_order"] += int(c.result_at(start, "order", 2))
        records[tag+"_five"] += int(c.result_at(start, "endpoint", 5))
        second_pixels(next_item, path[1] if len(path) > 1 else None, tag, px)
    require(outcomes["state"] != "correct", "wrong historical selection")
    for tag, outcome in outcomes.items():
        require(px[tag+"_unknown"] == int(outcome == "unknown"), "different abstention counts")
    records.update({name: n for name, n in px.items() if not name.endswith("_unknown")})
    records["cases"] += 1
    records[outcomes["state"]+"_to_"+outcomes["persistent"]] += 1
    emit(dict(row, outcomes=outcomes, pixels=px))


def signed_steps(tape, i, paths, stats, cache, account):
    old, new = (paths[tag][1] for tag in TAGS)
    root = old[0]
    require(all(k == "clocks" or new[0][k] == v for k, v in root.items()), "root model drift")
    item = tape[i]
    funding = {}
    if root["clocks"]:
        axes = [(key, mode, q, d, int(spec[10]), int(spec[11])) for spec in c.fields(root["axes"])
                for key, mode, q, d in [c.track(spec)]]
        stats["laws"].update(v21_advance_laws.audit_axes(tape, item, c.fields(root["clocks"]),
                                                         min(5, len(tape)-i), axes, cache, funding))
    for tag, (_, steps) in paths.items():
        stats[tag].update(c.checks(item, steps, tape, "state", funding))
    findings = v21_persist_check.verify_conditions(account, tape, i, old, new)
    stats["conditions"].update(findings)
    return findings


def details(case, paths, focus, findings):
    changes = {}
    for n in c.HORIZONS:
        a, b = (paths[tag][0]["horizons"][str(n)] for tag in TAGS)
        if a["why"] == b["why"] == "comparable":
            changes[n] = {k: int(b[k])-int(a[k]) for k in ("endpoint", "order", "length", "final", "explicit")
                          if a[k] != b[k]}
    if not focus and not any(changes.values()) and not any(findings[k] for k in
                                                          ("contact_issued", "track_issued", "extended")):
        return None
    branch = paths["persistent"][1]
    stops = [[entry.split(",")[:2] for entry in step["conditions"].split("|") if entry] for step in branch[1:]]
    return dict(case=case, focus=focus, changes={n: delta for n, delta in changes.items() if delta},
                cycles=branch[0]["cycles"], stops=stops,
                first={tag: row["first"] for tag, (row, _) in paths.items()})


def game(streams, file, batch, cohort, account, emit, focus_emit):
    tape = c.receipts(file)
    paired = {tag: [c.packets(data, row) for row in tape] for tag, data in streams.items()}
    horizons = defaultdict(Counter)
    details_by_root = defaultdict(Counter)
    readings = defaultdict(Counter)
    focus, pixels = Counter(), Counter()
    cache = {}
    for i, subject in enumerate(tape):
        case = f"{batch}/{subject.path}/{subject.number}"
        paths = {tag: paired[tag][i] for tag in TAGS}
        try:
            for row, steps in paths.values():
                c.consistent(row, steps, tape, i)
            findings = signed_steps(tape, i, paths, readings, cache, account)
        except (ValueError, KeyError, IndexError) as exc:
            raise ValueError(case+" "+str(exc)) from exc
        c.compare_segments({"baseline": paths["state"], "persistent": paths["persistent"]}, horizons)
        base = paths["state"][0]
        if base["horizons"]["2"]["why"] == "comparable" and c.verdict(base, "endpoint", 1) == "correct":
            for tag, (_, steps) in paths.items():
                second_pixels(tape[i+1], steps[1] if len(steps) > 1 else None, tag, pixels)
        for n in c.HORIZONS:
            mode = paths["state"][0]["horizons"][str(n)]["why"]
            counter = details_by_root[f"h{n}_action{subject.command[0]}"]
            counter[mode] += 1
            if mode == "comparable":
                for tag, (row, _) in paths.items():
                    counter[tag] += int(c.result_at(row, "endpoint", n))
        selected = case in cohort
        line = details(case, paths, selected, findings)
        if line:
            emit(line)
        if selected:
            require(base["horizons"]["5"]["why"] == "comparable"
                    and c.verdict(paired["state"][i+1][0], "endpoint", 1) == "correct"
                    and c.verdict(base, "endpoint", 2) == cohort.pop(case), "unmatched historical error")
            focus_result(line, paths, tape[i+1], focus, focus_emit)
    return dict(horizons={n: {k.replace("baseline_", "state_"): v for k, v in counts.items()}
                          for n, counts in horizons.items()}, commands=details_by_root, clocks=readings,
                focus=focus, pixels=pixels)


def total(blocks):
    out = dict(horizons=defaultdict(Counter), commands=defaultdict(Counter), clocks=defaultdict(Counter),
               focus=Counter(), pixels=Counter())
    for block in blocks:
        for name in ("focus", "pixels"):
            out[name].update(block[name])
        for name in ("horizons", "commands", "clocks"):
            for key, values in block[name].items():
                out[name][key].update(values)
    return out


def origins(old, new):
    files = {"v21_persist_"+name for name in ADDED}
    added = {k: digest(Path(__file__).with_name(k)) for k in sorted(files)}
    expect = dict(old, model={**old["model"], **added}, advance="persistent")
    require(new == expect, "unannounced data or code change")


def batch_result(args, sessions, batch, cohort, emit, focus_emit):
    with ExitStack() as stack:
        streams = {}
        originals = []
        account = v21_persist_diagrams.Account()
        games = {}
        for s in sessions:
            source, starts, packets = c.open_session(s, batch, args.ordered, stack)
            originals.append(source)
            streams[s.name] = starts, packets
        origins(*originals)
        for name, sign in sorted(originals[0]["archives"].items()):
            file = development(args.experiment, batch) / name
            require(digest(file) == sign, "receipt drift")
            capture = name.removesuffix(".jsonl.gz")
            games[capture] = game(streams, file, batch, cohort, account, emit, focus_emit)
            print(batch, capture, flush=True)
        for starts, packets in streams.values():
            require(next(starts, None) is None and next(packets, None) is None, "trailing paths")
    stats = account.reconcile(sessions[-1].roots[batch])
    merged = total(games.values())
    for s in sessions:
        for h, result in merged["horizons"].items():
            ref = s.table["series"][batch]["summary"]["totals"][str(h)]
            require(all(ref[k] == result[k] for k in ("starts", "comparable")) and
                    all(result[s.name+"_"+metric] == ref[metric+"_all"]
                        for metric in ("endpoint", "order", "length", "explicit")) and
                    result[s.name+"_final"] == ref["final_exact"], "incorrect totals")
    return merged, games, stats


def run(args):
    started = time.perf_counter_ns()
    sessions = [c.session(tag, getattr(args, tag)[0], getattr(args, tag)[1:]) for tag in TAGS]
    cohort = selection(args.paired, sessions[0])
    folder = args.output
    folder.mkdir(parents=True, exist_ok=False)
    series, native, timing = {}, {}, {}
    with archive(folder/"decisions.jsonl.gz") as emit, archive(folder/"focus.jsonl.gz") as focus:
        for batch in BATCHES:
            series[batch], games, native[batch] = batch_result(args, sessions, batch, cohort, emit, focus)
            timing[batch] = native[batch].pop("wait_ns")
            with archive(folder/(batch+".jsonl.gz")) as save_game:
                for capture, result in games.items():
                    save_game(dict(capture=capture, **result))
    require(not cohort, "dropped focus cases")
    summary = total(series.values())
    costs = {k: sum((Counter(v[k]) for v in native.values()), Counter())
             for k in ("logical", "physical", "events")}
    evidence = {p.name: digest(p) for p in folder.iterdir()}
    save(folder/"summary.json", dict(cohort=PAIRED, summary=summary, series=series, native=native, total=costs,
                                     models={s.name: s.model for s in sessions},
                                     reviews={s.name: digest(s.audit/"summary.json") for s in sessions},
                                     evidence=evidence))
    code = [Path(__file__), *(Path(m.__file__) for m in (c, v21_advance_laws, v21_persist_check,
            v21_persist_diagrams, v21_persist_roles, v21_persist_past))]
    save(folder/"resources.json", dict(summary=digest(folder/"summary.json"),
                                       elapsed_ns=time.perf_counter_ns()-started, cap_wait_ns=timing,
                                       code={p.name: digest(p) for p in code},
                                       maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("experiment", "ordered", "paired", "output"):
        parser.add_argument(name, type=Path)
    for label in TAGS:
        parser.add_argument("--"+label, required=True, type=Path, nargs=5,
                            metavar=("AUDIT", "FIRST", "SECOND", "THIRD", "JOINT"))
    run(parser.parse_args())
