"""Paired comparisons over immutable issued paths. No predictor, package loader or SDK."""

from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import argparse
import csv
import gzip
import json
import resource
import time

from tests.bench import v21_advance_laws
from tests.bench.v21_path_audit import archive
from tests.bench.v21_path_bundle import verify
from tests.bench.v21_path_metrics import HORIZONS
from tests.bench.v21_path_records import boundary
from tests.bench.v21_unseen_protocol import (
    BATCHES, RESET, Issue, canonical, combine, development, digest, events, require, save,
)


@dataclass
class Session:
    name: str
    audit: Path
    roots: dict
    table: dict
    model: str


def read(path):
    return json.loads(path.read_bytes())


def session(tag, audit, raw):
    summary = read(audit / "summary.json")
    paid = read(audit / "resources.json")
    require(summary["complete"] and paid["summary"] == digest(audit / "summary.json"), "incomplete review")
    batches = {read(p / "sealed.json")["source"]["batch"]: p for p in raw}
    require(len(batches) == len(raw) and set(batches) == set(BATCHES), "different batch selection")
    models = {sha256(canonical(read(p / "sealed.json")["source"]["model"])).hexdigest() for p in raw}
    require(len(models) == 1, "model changed between batches")
    return Session(tag, audit, batches, summary, models.pop())


def open_session(review, batch, ordered, stack):
    folder = review.roots[batch]
    require(verify(folder, ordered) == batch, "different batch")
    ref = read(folder / "sealed.json")
    source = ref["source"]
    audit = review.audit / batch
    paid = read(review.audit / "resources.json")["series"][batch]
    require(paid["seal"] == digest(folder / "sealed.json") and paid["findings"] == digest(audit / "findings.json"),
            "review is not about these commitments")
    results = read(audit / "findings.json")
    require(results["source"] == source and source.get("advance", "baseline") == review.name,
            "different intervention")
    require(digest(audit / "starts.jsonl.gz") == results["starts"] == review.table["series"][batch]["starts"],
            "different per-start verdicts")
    starts = map(json.loads, stack.enter_context(gzip.open(audit / "starts.jsonl.gz")))
    reader = stack.enter_context((folder / "paths.tsv").open(newline=""))
    groups = groupby(csv.DictReader(reader, delimiter="\t"), key=lambda r: (r["capture"], int(r["step"])))
    return source, starts, groups


@dataclass
class Sample:
    path: str
    number: int
    command: tuple
    prior: bytes
    after: bytes
    order: bytes
    prestate: bytes
    episode: bytes
    prefix: bytes
    previous: tuple
    boundary: str | None
    pixels: bytes = b""
    result: bytes = b""
    width: int = 0
    changed: int = 0
    segment: int = 0


def receipts(file):
    """Measure collisions only *after* all variants have committed the complete tape."""
    name = file.name.removesuffix(".jsonl.gz")
    prefix = episode = b""
    previous = ()
    segment = 0
    prior = None
    records = []
    for event in events(file):
        if isinstance(event, Issue):
            cmd = event.command
            continue
        reply = combine(canonical([event.current, event.menu, event.aligned]), event.pixels)
        if cmd == RESET:
            episode = b""
            previous = ()
        else:
            prestate = combine(canonical([prior.current, prior.menu]), prior.image)
            stop = boundary(prior, event, cmd)
            records.append(Sample(name, event.step, cmd, sha256(prior.image).digest(), sha256(event.image).digest(),
                                  reply, prestate, episode, prefix, previous, stop, prior.image, event.image,
                                  prior.width, sum(a != b for a, b in zip(prior.image, event.image)), segment))
            previous = (combine(prestate, canonical(cmd)), *previous[:1]) if stop is None else ()
        segment += int(not event.aligned)
        item = combine(canonical(cmd), reply)
        prefix = combine(prefix, item)
        episode = combine(episode, item)
        prior = event
    require(len(records) == 300 and all(row.number == i for i, row in enumerate(records, 1)), "broken tape")
    return records


def packets(data, item):
    starts, plans = data
    row = next(starts)
    position, group = next(plans)
    require(position == (row["capture"], row["step"]) == (item.path, item.number), "misaligned starts")
    branch = list(group)
    require(len(branch) == row["length"] and branch[0]["before"] == item.prior.hex(), "changed binding")
    return row, branch


def first_error(item, label):
    return item["first"].get(label + "_error", {}).get("depth")


def verdict(row, label, n):
    error = first_error(row, label)
    missing = row["first"].get(label + "_unknown")
    if error and error <= n:
        return "wrong"
    if missing and missing <= n:
        return "unknown"
    return "correct"


def consistent(row, path, tape, i):
    for k, step in enumerate(path):
        require(int(step["depth"]) == k+1 and tuple(int(step[n]) for n in ("action", "column", "row")) ==
                tape[i+k].command, "different conditional command")
        require(k == 0 or step["before"] == path[k-1]["after"], "inserted public prestate")
    for n in HORIZONS:
        horizon = row["horizons"][str(n)]
        if horizon["why"] != "comparable":
            continue
        require(i+n <= len(tape) and not any(t.boundary for t in tape[i:i+n]), "unavailable comparison")
        expected = len(path) >= n and all(path[j]["after"] == tape[i+j].after.hex() for j in range(n))
        require(expected == horizon["endpoint"] == (verdict(row, "endpoint", n) == "correct"),
                "changed endpoint score")


def fields(value):
    return [] if not value else [s.split(",") for s in value.split("|")]


def track(key):
    x, y, dx, dy, length, old, new = map(int, key[:7])
    require(len(key) == 12 and length > 0 and abs(dx) + abs(dy) == 1 and old != new,
            "bad axis")
    return (x, y, dx, dy, length, old, new), key[7], int(key[8]), int(key[9])


def public_source(sample, number, prefix):
    value = int(number)
    require(0 < value < sample.number and prefix[value-1].boundary is None, "non-public witness")
    return value


def patch_witness(label, item, prefix, image):
    """Projected markers require the same reading on a witnessed public frame."""
    if label in ("absent", "unaligned"):
        return label
    kind, colour, support = label.split(",")
    sites = [public_source(item, row, prefix) for row in support.split(":")]
    require(kind in ("known", "unseen") and sites and sites == sorted(set(sites)), "bad patch support")
    marker = int(colour)
    require(0 <= marker < 256 and (kind != "known" or len(sites) == 1), "bad marker")
    footprint = bytes(int(c == marker) for c in range(256))
    mask = bytes(image).translate(footprint)
    require(any(mask), "absent projected marker")
    seen = False
    for i in sites:
        example = prefix[i-1]
        require(example.width == item.width, "marker resolution drift")
        seen |= (example.pixels.translate(footprint) == mask or example.result.translate(footprint) == mask)
    require(seen == (kind == "known"), "unfunded patch read")
    return kind


def checks(item, path, prefix, variant, funding=None):
    """Check the dependency graph of each extrapolation independently of the Julia cursor."""
    axes = [track(entry) for entry in fields(path[0]["axes"])]
    specs = fields(path[0]["clocks"])
    require(not path[0]["advances"] and not path[0]["state"], "pre-applied continuation")
    require(len(specs) == (len(axes) if len(path) > 1 else 0), "missing conditional programs")
    compiled = []
    for (key, mode, q, d), (gate, ticks, support) in zip(axes, specs):
        readings = list(map(int, ticks.split(":"))) if ticks else []
        ids = [public_source(item, x, prefix) for x in support.split(":")]
        require(ids == sorted(set(ids)) and ids and len(readings) <= 6 and readings == sorted(readings)
                and all(0 <= x <= key[4] for x in readings), "invalid frozen clock")
        compiled.append((key, gate, readings))
    stopped = [None] * len(compiled)
    expected_now = [q+d for (_, _, q, d) in axes]
    projected = bytearray(item.pixels)
    indices = {key: [(key[1]+key[3]*k)*item.width + key[0]+key[2]*k for k in range(key[4])]
               for key, _, _ in compiled}
    cursors = [0] * len(compiled)
    paid = Counter(programs=len(compiled), fitted=sum(bool(q) for _, _, q in compiled))
    for depth, step in enumerate(path[1:], 2):
        require(not step["clocks"], "program created in the future")
        if (compiled or variant == "state") and projected:
            prior = path[depth-2]["net"]
            if prior not in ("hold", "unknown"):
                for entry in prior.split():
                    x, y, a, b = map(int, entry.split(","))
                    p = y*item.width+x
                    require(projected[p] == a, "projected member preimage")
                    projected[p] = b
            require(sha256(projected).hexdigest() == step["before"], "projected frame not in the trace")
        notes = fields(step["advances"])
        require(len(notes) == len(compiled), "missing phase decision")
        targets = {ax: (q, v) for ax, name, q, v in map(track, fields(step["axes"]))}
        if variant == "state":
            require(bool(step["state"]), "missing conditional binding state")
            if step["state"] != "detached":
                label = step["state"].split("|")
                require(len(label) == 8, "invalid state reconstruction")
                paid["patch_"+patch_witness(label[7], item, prefix, projected)] += 1
                if label[2].isdigit():
                    public_source(item, label[2], prefix)
                paid["bound"] += 1
            else:
                paid["detached"] += 1
        else:
            require(not step["state"], "binding advance in clock control")
        for j, ((key, gate, table), (index, rule, phase, now, delta, event)) in enumerate(zip(compiled, notes)):
            k, q, d = int(phase), int(now), int(delta)
            require(j+1 == int(index) and gate == rule, "mismatched cursor id")
            paid[event] += 1
            if event not in ("restore", "change", "agree"):
                require(event in ("absent", "revised", "unfitted", "disconnected", "unknown_phase",
                                  "interrupted", "finished"), "unknown cursor stop")
                if stopped[j] is None:
                    stopped[j] = event
                    paid["stop_" + event] += 1
                else:
                    require(stopped[j] == event, "changed stop reason")
                    paid["already_stopped"] += 1
                continue
            require(stopped[j] is None and cursors[j] <= k <= cursors[j]+1 and
                    (gate != "always" or k == depth-1), "clock crossed a gap")
            require(expected_now[j] == q, "missed an interruption")
            if funding is not None:
                before, after = funding[key][depth-2:depth]
                paid["external_tick" if before is None else "command_tick"] += 1
                if before is not None:
                    require(k == cursors[j] + before, "unearned tick")
                if after is not None:
                    require(k+after < len(table) and q+d == table[k+after], "incorrect gated advance")
            if projected:
                actual = v21_advance_laws.frontier(projected, indices[key], *key[5:])
                require(actual == q, "phase not readable from the projected image")
            require(0 <= k < len(table) and q == table[k] and d >= 0 and
                    q+d in table[k:k+2] and key in targets and targets[key][0] == q,
                    "unfunded phase advance")
            # The production exchange reader can consume an additional tick
            # at the same binding after a newly issued member change.
            observed = targets[key][1]
            require(observed == d or (gate == "cohort" and observed >= d and q+observed in table[k:k+2]),
                    "overridden extrapolation")
            expected_now[j] = q+observed
            cursors[j] = k
    return paid


class PrefixStudy:
    """Look for witnesses where no deterministic map of the stated input could agree."""

    def __init__(self):
        self.groups = defaultdict(dict)

    def add(self, case, first, second, failed):
        # Keep build identity and both full conditional commands. No result
        # byte enters any predictive key, except for the two diagnostic splits.
        query = canonical([first.path, first.command, second.command])
        now = combine(query, first.prestate)
        keys = dict(current=now, previous=combine(now, *first.previous[:1]),
                    two_previous=combine(now, *first.previous), episode=combine(query, first.episode),
                    full_prefix=combine(query, first.prefix),
                    with_first_endpoint=combine(now, first.after), with_first_order=combine(now, first.order))
        for scope, key in keys.items():
            answers = self.groups[scope].setdefault(key, {})
            answers.setdefault(second.after, []).append((case, failed))

    def summarize(self, emit):
        totals = {}
        for scope, categories in sorted(self.groups.items()):
            stats = Counter(groups=len(categories), conflicts=0, minimum_errors=0, conflicts_on_failed=0,
                            failed_participants=0, participants=0, observations=0)
            for key, results in categories.items():
                n = sum(map(len, results.values()))
                stats["observations"] += n
                if len(results) < 2:
                    continue
                links = {answer.hex(): [k for k, _ in rows] for answer, rows in results.items()}
                bad = [k for rows in results.values() for k, failed in rows if failed]
                stats.update(conflicts=1, minimum_errors=n-max(map(len, results.values())), participants=n,
                             conflicts_on_failed=int(bool(bad)), failed_participants=len(bad))
                emit(dict(summary=scope, key=key.hex(), outcomes=links, failed=bad))
            totals[scope] = stats
        return totals


def compare_segments(sets, summary):
    for horizon in HORIZONS:
        total = summary[horizon]
        total["starts"] += 1
        outcomes = {tag: row["horizons"][str(horizon)] for tag, (row, _) in sets.items()}
        require(len({o["why"] for o in outcomes.values()}) == 1, "changed inclusion")
        why = outcomes["baseline"]["why"]
        total[why] += 1
        if why != "comparable":
            continue
        for metric in ("endpoint", "order", "explicit", "final", "length"):
            previous = ""
            for tag, values in outcomes.items():
                total[tag + "_" + metric] += int(values[metric])
                if previous:
                    total[tag + "_gain_" + metric] += int(values[metric] and not outcomes[previous][metric])
                    total[tag + "_loss_" + metric] += int(not values[metric] and outcomes[previous][metric])
                previous = tag


def distinction(rows, fresh):
    root = rows["baseline"][0]
    require(first_error(root, "endpoint") == 2, "no second-step error")
    evidence = verdict(root, "order", 1)
    result = {tag: verdict(row, "endpoint", 2) for tag, (row, _) in rows.items()}
    require(result["baseline"] == "wrong" and verdict(root, "endpoint", 1) == "correct", "no common first image")
    final = {tag: result_at(row, "endpoint", 5) for tag, (row, _) in rows.items()}
    return dict(first_order=evidence, fresh=verdict(fresh, "endpoint", 1),
                second=result, endpoint_five=final,
                changes={tag: branch[1]["advances"] for tag, (_, branch) in rows.items() if tag != "baseline"},
                disposition=rows["state"][1][1]["state"] if "state" in rows else None)


def result_at(row, name, horizon):
    return bool(row["horizons"][str(horizon)][name])


def classify(values):
    trail = values["first_order"]
    fresh = values["fresh"]
    ans = Counter(cases=1)
    ans["first_" + trail] += 1
    ans["fresh_" + fresh] += 1
    ans["first_" + trail + "_fresh_" + fresh] += 1
    code = []
    recovered = False
    previous = "wrong"
    for name, status in values["second"].items():
        if name == "baseline":
            continue
        code.append(name + "_" + status)
        ans[name + "_" + status] += 1
        ans[name + "_five"] += int(values["endpoint_five"][name])
        ans[name + "_gain"] += int(status == "correct" and previous != "correct")
        ans[name + "_loss"] += int(status != "correct" and previous == "correct")
        previous = status
        recovered |= status == "correct"
    ans["paired_" + "_".join(code)] += 1
    if recovered:
        ans["restored"] += 1
        ans["restored_first_" + trail] += 1
    else:
        ans["residual"] += 1
        ans["residual_first_" + trail] += 1
        ans["residual_fresh_" + fresh] += 1
        ans["residual_first_" + trail + "_fresh_" + fresh] += 1
    return ans


def compare_game(streams, file, batch, study, emit):
    tape = receipts(file)
    identifying = {tag: [packets(pair, row) for row in tape] for tag, pair in streams.items()}
    scores = defaultdict(Counter)
    issues = Counter()
    roles = defaultdict(Counter)
    clocks = defaultdict(Counter)
    commands = defaultdict(Counter)
    cache = {}
    for i, sample in enumerate(tape):
        sets = {tag: rows[i] for tag, rows in identifying.items()}
        for tag, (row, path) in sets.items():
            consistent(row, path, tape, i)
            require(all(path[0][k] == val for k, val in sets["baseline"][1][0].items()), "changed root")
        source = sets["clock"][1][0]
        require(all((rows[1][0]["axes"], rows[1][0]["clocks"]) == (source["axes"], source["clocks"])
                    for tag, rows in sets.items() if tag != "baseline"), "phase programs changed")
        funding = {}
        if source["clocks"]:
            axes = [(axis, mode, q, d, int(entry[10]), int(entry[11]))
                    for entry in fields(source["axes"]) for axis, mode, q, d in [track(entry)]]
            depth = min(5, len(tape)-i)
            clocks["laws"].update(v21_advance_laws.audit_axes(
                tape, sample, fields(source["clocks"]), depth, axes, cache, funding))
        for tag, (_, path) in sets.items():
            if tag != "baseline":
                clocks[tag].update(checks(sample, path, tape, tag, funding))
        compare_segments(sets, scores)
        baseline = sets["baseline"][0]
        reason = baseline["horizons"]["5"]["why"]
        first = commands["first_" + str(sample.command[0])]
        first.update(["starts", reason])
        if reason != "comparable":
            continue
        group = "parameter" if any(v.command[0] == 6 for v in tape[i:i+5]) else "unparameterized"
        commands[group].update(["starts", reason])
        for role in (first, commands[group]):
            for tag, (row, branch) in sets.items():
                role[tag + "_endpoint"] += int(result_at(row, "endpoint", 5))
                role[tag + "_order"] += int(result_at(row, "order", 5))
            role["old_second_error"] += int(first_error(baseline, "endpoint") == 2)
        case = f"{batch}/{sample.path}/{sample.number}"
        wrong_second = first_error(baseline, "endpoint") == 2
        study.add(case, sample, tape[i+1], wrong_second)
        if not wrong_second:
            continue
        answer = distinction(sets, identifying["baseline"][i+1][0])
        original = baseline["first"]["endpoint_error"]
        root_modes = sorted(set(track(entry)[1] for entry in fields(sets["clock"][1][0]["axes"])))
        emit(dict(case=case, first_command=sample.command, second_command=tape[i+1].command,
                  original=original, modes=root_modes, **answer))
        stats = classify(answer)
        issues.update(stats)
        roles[",".join(root_modes) or "none"].update(stats)
    return dict(horizons=scores, second=issues, roles=roles, clocks=clocks, commands=commands)


def merge(groups):
    combined = dict(horizons=defaultdict(Counter), second=Counter(), roles=defaultdict(Counter),
                    clocks=defaultdict(Counter), commands=defaultdict(Counter))
    for block in groups:
        combined["second"].update(block["second"])
        for metric in ("horizons", "roles", "clocks", "commands"):
            for role, counts in block[metric].items():
                combined[metric][role].update(counts)
    return combined


def batch_result(args, sessions, batch, study, emit):
    games = {}
    with ExitStack() as stack:
        streams = {}
        original = model = None
        for s in sessions:
            source, starts, group = open_session(s, batch, args.ordered, stack)
            folder = s.roots[batch]
            identity = source["archives"], digest(folder / "frozen.tsv"), digest(folder / "programs.tsv")
            if original is None:
                original = identity
                model = source["model"]
            additions = set()
            if s.name != "baseline":
                additions.update(("v21_advance_freeze.py", "v21_advance_freeze.jl", "v21_advance_clock.jl"))
            if s.name == "state":
                additions.add("v21_advance_state.jl")
            code = {f: digest(Path(__file__).with_name(f)) for f in additions}
            require(source["model"] == {**model, **code}, "unannounced predictor change")
            require(identity == original, "changed inputs or root programs")
            streams[s.name] = starts, group
        for name, identity in sorted(original[0].items()):
            file = development(args.experiment, batch) / name
            require(digest(file) == identity, "capture drift")
            label = name.removesuffix(".jsonl.gz")
            games[label] = compare_game(streams, file, batch, study, emit)
            print(batch, label, flush=True)
        for starts, groups in streams.values():
            require(next(starts, None) is None and next(groups, None) is None, "trailing results")
    combined = merge(games.values())
    strata = combined["commands"]
    by_root = sum((r for k, r in strata.items() if k.startswith("first_")), Counter())
    by_parameter = strata["parameter"] + strata["unparameterized"]
    require(by_root["starts"] == combined["horizons"][5]["starts"] and
            all(by_root[k] == v for k, v in by_parameter.items() if k != "starts") and
            by_parameter["starts"] == combined["horizons"][5]["comparable"], "command strata differ")
    for s in sessions:
        for n in HORIZONS:
            expected = s.table["series"][batch]["summary"]["totals"][str(n)]
            result = combined["horizons"][n]
            require(result["starts"] == expected["starts"] and result["comparable"] == expected["comparable"]
                    and all(result[s.name + "_" + metric] == expected[metric + "_all"]
                            for metric in ("endpoint", "order", "length", "explicit"))
                    and result[s.name + "_final"] == expected["final_exact"], "review total disagreement")
    expected = sessions[0].table["series"][batch]["summary"]["totals"]["5"]["endpoint_first_error_2"]
    require(combined["second"]["cases"] == expected, "lost second errors")
    return combined, games


def run(args):
    start = time.perf_counter_ns()
    folder = args.output
    sessions = []
    for name in ("baseline", "clock", "state"):
        paths = getattr(args, name)
        if paths:
            sessions.append(session(name, paths[0], paths[1:]))
    folder.mkdir(parents=True, exist_ok=False)
    study = PrefixStudy()
    series = {}
    issues = folder / "second-errors.jsonl.gz"
    conflicts = folder / "conflicts.jsonl.gz"
    with archive(issues) as emit:
        for batch in BATCHES:
            series[batch], games = batch_result(args, sessions, batch, study, emit)
            with archive(folder / (batch + ".jsonl.gz")) as game_emit:
                for capture, result in games.items():
                    game_emit(dict(capture=capture, **result))
    with archive(conflicts) as emit:
        collisions = study.summarize(emit)
    summary = merge(series.values())
    require(all(g["observations"] == summary["horizons"][5]["comparable"] for g in collisions.values()),
            "prefix study denominator")
    assets = {f.name: digest(f) for f in sorted(folder.iterdir())}
    result = dict(series=series, summary=summary, collisions=collisions, evidence=assets,
                  models={s.name: s.model for s in sessions},
                  reviews={s.name: digest(s.audit / "summary.json") for s in sessions})
    save(folder / "summary.json", result)
    save(folder / "resources.json", dict(elapsed_ns=time.perf_counter_ns()-start, code=digest(Path(__file__)),
         laws=digest(Path(v21_advance_laws.__file__)),
         maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, summary=digest(folder / "summary.json")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("experiment", "ordered", "output"):
        parser.add_argument(name, type=Path)
    for name in ("baseline", "clock", "state"):
        parser.add_argument("--" + name, nargs=5, type=Path, required=name != "state",
                            metavar=("AUDIT", "FIRST", "SECOND", "THIRD", "JOINT"))
    run(parser.parse_args())
