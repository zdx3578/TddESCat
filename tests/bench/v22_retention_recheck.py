"""Recheck historical upper bounds using complete sampled colour traces.

Replay the issued command only. Keep the reachable previous decisions as
explicit (reason, address) pairs. Never read the first audit's candidate
sets as input to either the replay or the original-consumer comparison.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_generated_routes import frozen_effects
from scripts.v22_operational import require, legal

NAMES = ("matches", "can_reuse", "different_reading", "improved", "from_failure",
         "from_opportunity", "regressed", "recovered")


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def raster(encoded):
    result = np.frombuffer(bytes.fromhex(encoded), np.uint8)
    require(result.size == 4096 and result.max() < 16, "changed colour space")
    return result


def schedule(saved, options, actual, trigger, number):
    """Explicit finite histories, keeping one shortest witness per last state."""
    changes = {}
    states = dict(saved)
    default = next(iter(options))
    direct = options[default] == actual
    right = next((p for p, v in options.items() if v == actual), None)
    for (previous, port), path in saved.items():
        selected = port if port in options else default
        correct = options[selected] == actual
        if correct and not direct:
            changes.setdefault("improved", path)
            if previous in ("opportunity", "failure"):
                changes.setdefault("from_"+previous, path)
        if correct and previous == "refuted":
            changes.setdefault("recovered", path)
        if direct and not correct:
            changes.setdefault("regressed", path)
        after = (trigger, selected) if correct else ("refuted", right)
        if after not in states or len(states[after]) > len(path)+1:
            states[after] = path+(number,)
    return states, changes


def inputs(rows, command, frame, old, representatives, register):
    """Independent forward join on the actual historical inputs at each address."""
    a = command[0]
    if not rows or not len(representatives):
        return
    before = np.asarray([s.prior[representatives] for s in rows])
    after = np.asarray([s.windows[-1][representatives] for s in rows])
    same = before == frame[representatives]
    domains = np.flatnonzero((same & (before != after)).any(axis=0))
    if not len(domains):
        return
    keys = (representatives+1).tolist()
    now = frame[representatives].tolist()
    if a == 6:
        keys.insert(0, 0)
        now.insert(0, int(frame[64*command[2]+command[1]]))
        clicked = np.array([s.prior[64*s.command[2]+s.command[1]] for s in rows], np.uint8)
        table = np.column_stack((clicked, before))
    else:
        table = before
    solutions = {}
    for j in domains:
        selected = np.flatnonzero(same[:, j])
        target = after[selected, j]
        signature = (selected.tobytes(), target.tobytes())
        if signature not in solutions:
            # Test the newest row first and project only the surviving columns.
            viable = np.flatnonzero(table[selected[-1]] == target[-1])
            if len(viable) and len(selected) > 1:
                good = table[np.ix_(selected[:-1], viable)] == target[:-1, None]
                viable = viable[good.all(axis=0)]
            solutions[signature] = {keys[i]: now[i] for i in viable}
            register["distinct_joins"] += 1
        k = representatives[j]
        sites = tuple((np.flatnonzero(old == old[k])+1).tolist())
        cause = "failure" if target.min() != target.max() else "opportunity"
        yield sites, cause, solutions[signature]


def mask(items):
    return hex(sum(1 << n for n in items))


class Audit:
    def __init__(self, anchor, initial):
        self.anchor = anchor
        self.codes = initial.astype(np.int64)
        self.touched = np.zeros(len(initial), bool)
        self.samples = []
        self.buttons = defaultdict(list)
        self.possible = {}
        self.restricted = {}

    def compute(self, cmd, old, frames, n, totals, focus, examples):
        observations, changes = Counter(), []
        active = np.flatnonzero(self.touched)
        _, idx = np.unique(self.codes[active], return_index=True)
        leaders = active[np.sort(idx)]
        prepared = list(inputs(self.buttons[cmd[0]], cmd, old, self.codes, leaders, totals))
        relevant = {sites[0] for sites, _, _ in prepared if (self.anchor, cmd[0], sites) in focus}
        baseline = {}
        if relevant:
            offers = frozen_effects(self.samples, old.reshape(64, 64), cmd, focus=relevant)
            for effect in offers.values():
                if effect["phase"] == 0:
                    x, y = effect["members"][0]
                    baseline[1+x+64*y] = effect["value"]
            totals["consumer_checks"] += 1
        for sites, cause, options in prepared:
            if n == 300:
                observations["no_remaining"] += 1
                continue
            observations["questions"] += 1
            observations[cause+"_questions"] += 1
            if not options:
                observations["no_ports"] += 1
                continue
            k = sites[0]
            colour = int(old[k-1])
            key = cmd[0], sites, colour
            histories = self.possible.setdefault(key, {(None, None): ()})
            saved = {p for _, p in histories if p in options}
            default = next(iter(options.values()))
            current = {int(frames[-1][p-1]) for p in sites}
            observed = next(iter(current)) if len(current) == 1 else None
            observations["matches"] += 1
            observations["matched_ports"] += len(options)
            observations["mixed"] += int(observed is None)
            observations["default_right"] += int(default == observed)
            if saved:
                observations["can_reuse"] += 1
            if any(options[p] != default for p in saved):
                observations["different_reading"] += 1
            self.possible[key], marks = schedule(histories, options, observed, cause, n)
            observations.update(marks.keys())
            if "improved" in marks or "regressed" in marks:
                changes.append(dict(members=list(sites), trigger=cause, default=default, actual=observed,
                                    marks=sorted(marks), available=mask(options), retained=mask(saved),
                                    correct=mask(p for p, v in options.items() if v == observed)))
            if k in relevant:
                reference = baseline.get(k, colour)
                if set(options.values()) == {reference}:
                    continue
                admitted = self.restricted.setdefault(key, {(None, None): ()})
                self.restricted[key], known = schedule(admitted, options, observed, cause, n)
                for origin in ("from_opportunity", "from_failure"):
                    if origin in marks:
                        totals[origin+"_tested"] += 1
                        if origin not in known:
                            totals[origin+"_no_earlier_offer"] += 1
                        elif reference == observed:
                            totals[origin+"_original_already_correct"] += 1
                    if origin in known and reference != observed:
                        require(origin in marks, "removal added a history")
                        examples.append(dict(direction=origin, prior=colour, members=list(sites),
                                             schedule=list(known[origin]) + [n], command=cmd, answer=observed,
                                             ordinary=reference, without_retention=default))
        ref = "r"+str(n)
        event = dict(before_ref=self.samples[-1].event if self.samples else "a"+str(self.anchor), event_id=ref)
        sample = original(event, cmd, old, frames)
        self.samples.append(sample)
        self.buttons[cmd[0]].append(sample)
        # Two touched sites have equal net-edit histories iff their entire
        # colour sequence at command boundaries is equal.
        self.touched |= old != frames[-1]
        self.codes = np.unique(16*self.codes + frames[-1], return_inverse=True)[1]
        return dict(observations), changes


def provenance(review, source, info):
    root = Path(__file__).resolve().parents[2]
    baseline = source/"registration.json"
    require(digest(baseline) == "5d5cee567742270560f2545dfde6be8945afce159a5f539c30bdaac6f1a96ef4",
            "different frozen long review")
    known, plan = json.loads(baseline.read_bytes()), json.loads((review/"registration.json").read_bytes())
    files = plan["identity"]
    permitted = {"julia/TddESCat/src/"+s+".jl" for s in ("ExperimentSearch", "ExperimentPayment",
                                                          "GeneratedReads")}
    permitted.update(("scripts/v22_search_experiments.py", "scripts/v22_growth_evidence.py"))
    require(known["source"]["source"] == plan["archive"] and known["source"]["counts"] == info["public"]
            and files["archives"] == known["source"]["archives"] and set(files["sources"]) == permitted
            and plan["actions"] == "fixed" and plan["availability"] == "any_subset_per_problem"
            and plan["control"] is False, "changed registration")
    require(all(known["inputs"][k+".jsonl"] == info[k] for k in ("index", "frames")) and
            all(digest(source/k) == v for k, v in known["inputs"].items()) and
            all(digest(root/f) == v for f, v in (files["sources"] | files["archives"]).items())
            and files["audit"] == digest(Path(__file__).with_name("v22_retention_bounds.py")),
            "different source or audit")
    return json.loads((source/"boundaries.json").read_bytes())


def check(review, source, seal, output):
    summary = review/"summary.json"
    require(not output.exists() and digest(summary) == seal, "wrong retention audit")
    info = json.loads(summary.read_bytes())
    require(digest(review/"steps.jsonl") == info["steps"] and
            digest(review/"registration.json") == info["registration"] and
            len(info["games"]) == 25, "changed retention material")
    boundaries = provenance(review, source, info)
    games = {k: dict(public=v["counts"], counts=Counter(), windows=[Counter() for _ in range(60)])
             for k, v in boundaries.items()}
    by_button = defaultdict(Counter)
    # Narrow only the optional original-consumer comparison. All rows and
    # all histories are examined in the independent forward reconstruction.
    focus = set()
    with (review/"steps.jsonl").open() as raw:
        for step in map(json.loads, raw):
            for c in step["changes"]:
                focus.add((step["anchor"], step["command"][0], tuple(c["members"])))
    totals, actual, cases, examples = Counter(), Counter(), Counter(), []
    previous = audit = last = None
    with (review/"steps.jsonl").open() as reports, (source/"index.jsonl").open() as index, \
            (source/"frames.jsonl").open() as frames:
        for i, (rec, position) in enumerate(zip(map(json.loads, reports), map(json.loads, index),
                                                strict=True), 1):
            a, b = json.loads(next(frames)), json.loads(next(frames))
            game = Path(position["archive"]).name.removesuffix(".jsonl.gz")
            n, cmd = position["number"], a["command"]
            old = raster(a["prior"])
            require(rec["i"] == a["i"] == b["i"] == position["i"] == i and
                    legal(cmd, old.reshape(64, 64), a["menu"]) and
                    (rec["command"], rec["number"], rec["game"]) == (cmd, n, game), "different command")
            if a["reset"]:
                audit = Audit(i, old)
                actual["segments"] += 1
                games[game]["counts"]["segments"] += 1
            else:
                require(last == game and np.array_equal(previous, old), "crossed segment")
            require(rec["anchor"] == audit.anchor, "changed reset point")
            images = [raster(v) for v in b["windows"]]
            links = []
            evidence, changes = audit.compute(cmd, old, images, n, totals, focus, links)
            for item in rec["changes"]:
                item["marks"].sort()
            require(evidence == rec["counts"] and changes == rec["changes"], f"altered alternatives at {i}")
            previous, last = images[-1], game
            delta = dict(evidence, actions=1)
            delta.update({"actions_with_"+key: 1 for key in NAMES if evidence.get(key)})
            actual.update(delta)
            games[game]["counts"].update(delta)
            games[game]["windows"][(n-1)//5].update(delta)
            by_button[str(cmd[0])].update(delta)
            examples.extend(dict(item, game=game, i=i, number=n) for item in links)
            cases.update(link["direction"] for link in links)
            if links:
                cases["actions"] += 1
                for key in {item["direction"] for item in links}:
                    cases["actions_"+key] += 1
        require(not frames.readline(), "extra issued rows")
    # Incremental intersections are a work counter specific to the first
    # algorithm. Verify its sum only. This algorithm uses independent joins.
    recorded = info["games"]
    work = sum(group["counts"].pop("intersections", 0) for group in recorded.values())
    require(work == info["totals"]["intersections"] and games == recorded and by_button == info["buttons"],
            "changed window or command rollup")
    require(dict(actual) == {k: v for k, v in info["totals"].items() if k != "intersections"}
            and digest(summary) == seal and digest(review/"steps.jsonl") == info["steps"], "changed rollup")
    for direction in ("from_opportunity", "from_failure"):
        require(totals[direction+"_tested"] == actual[direction] ==
                totals[direction+"_no_earlier_offer"] + totals[direction+"_original_already_correct"]
                + cases[direction], "unexplained loss of an upper-bound witness")
    with output.open("x") as out:
        json.dump(dict(summary=seal, recheck=digest(Path(__file__)), work=totals, observed=actual,
                       conditional_ceiling=cases, examples=examples, online=False), out,
                  sort_keys=True, indent=2)
        out.write("\n")
    print(digest(output), totals, cases)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("seal")
    parser.add_argument("output", type=Path)
    check(**vars(parser.parse_args()))
