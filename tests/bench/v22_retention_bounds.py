"""固定已发生的命令，逐问题放宽仲裁，核算留存影响后一次首读的必要条件。

只读历史。允许每一题单独选择任意服务子序列，不能把不同题的路径相加
作为一套策略。跳过别名、基线差异、来源独立性和实际排名要求，只保留
当前输入族、最早读值、完整成员、连续段和原命令。结果是上界。
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
from scripts.v22_operational import require


@dataclass(slots=True)
class Options:
    # A port can be eligible on several histories. Do not merge their causes.
    failure: int = 0
    opportunity: int = 0
    refuted: int = 0
    empty: bool = False

    @property
    def retained(self):
        return self.failure | self.opportunity | self.refuted


def first(mask):
    return mask & -mask


def advance(state, available, correct, cause):
    """Union over issuing or skipping this one problem on all legal histories."""
    require(min(available, correct) >= 0 and not correct & ~available
            and cause in ("failure", "opportunity"), "bad retention alternatives")
    if not available:
        return []
    # Skipping *all* previous service leaves the sorted default reachable.
    cold = first(available)
    first_ports = cold | (available & state.retained)
    supported = first_ports & correct
    wrong = first_ports & ~correct
    marks = []
    if supported and not cold & correct:
        marks.append("improved")
        for previous in ("failure", "opportunity"):
            if correct & getattr(state, previous):
                marks.append("from_"+previous)
    if wrong and cold & correct:
        marks.append("regressed")
    if (state.refuted & correct or
            (state.empty or state.refuted & ~available) and cold & correct):
        marks.append("recovered")
    setattr(state, cause, getattr(state, cause) | supported)
    if wrong:
        # A mistaken first port may still have a correct rival. The first
        # rival that predicted the actual value survives, even on a loss.
        state.refuted |= first(correct)
        state.empty |= not correct
    return marks


def ink_bits(frame, command):
    """One posting per observed colour. Address zero is the actual click."""
    mask = {}
    data = np.frombuffer(frame, np.uint8)
    for v in np.unique(data):
        mask[int(v)] = int.from_bytes(np.packbits(data == v, bitorder="little"), "little") << 1
    if command[0] == 6:
        mask[frame[command[2]*64+command[1]]] |= 1
    return mask


class Intersection:
    """A candidate address must read the target on *every* earlier matching row."""
    __slots__ = ("through", "allowed", "target", "conflict", "members", "state")

    def __init__(self, area):
        self.through = 0
        self.allowed = (1 << (area+1))-1
        self.target = self.conflict = self.members = None
        self.state = Options()

    def update(self, rows, k, prior, sites, work):
        if self.members is not sites:
            self.members, self.state = sites, Options()
        for i in range(self.through, len(rows)):
            old, end, lookup = rows[i]
            if old[k-1] != prior:
                continue
            answer = end[k-1]
            if self.target is None:
                self.target = answer
            elif self.target != answer:
                self.conflict = True
            if self.allowed:
                self.allowed &= lookup.get(answer, 0)
                work["intersections"] += 1
        self.through = len(rows)
        require(self.target is not None, "empty target domain")
        return "failure" if self.conflict else "opportunity"


class Segment:
    def __init__(self, anchor):
        self.anchor = anchor
        self.groups = {}
        self.active = 0
        self.history = defaultdict(list)
        self.cells = {}
        self.work = Counter()

    def questions(self, command, prior):
        a = command[0]
        rows = self.history[a]
        for k, sites in self.groups.items():
            key = (a, k, prior[k-1])
            match = self.cells.get(key)
            if match is None:
                continue
            cause = match.update(rows, k, prior[k-1], sites, self.work)
            available = match.allowed & self.active
            yield sites, cause, available, match.state

    def commit(self, command, prior, actual, readings):
        # Split a class by the exact old/new labels. Co-edits share the old
        # colour on every historical frame, including before their first edit.
        changed = np.flatnonzero(np.frombuffer(prior, np.uint8) != np.frombuffer(actual, np.uint8))
        free = set((changed+1).tolist())
        a = command[0]
        for k in free:
            key = (a, k, prior[k-1])
            if key not in self.cells:
                self.cells[key] = Intersection(len(prior))
        if free:
            new = {}

            def split(sites):
                by = defaultdict(list)
                for p in sites:
                    by[prior[p-1], actual[p-1]].append(p)
                if len(by) == 1:
                    new[sites[0]] = sites
                else:
                    for part in by.values():
                        new[part[0]] = tuple(part)

            for k, sites in self.groups.items():
                if free.isdisjoint(sites):
                    new[k] = sites
                else:
                    free.difference_update(sites)
                    split(sites)
            if free:
                split(tuple(sorted(free)))
            self.groups = dict(sorted(new.items()))
            self.active = 1 | sum(1 << k for k in self.groups)
        self.history[a].append((prior, actual, readings))


def opportunity_counts(segment, prior, command, number, final):
    counts, cases = Counter(), []
    lookup = ink_bits(prior, command)
    for sites, cause, ports, state in segment.questions(command, prior):
        if number == 300:
            counts["no_remaining"] += 1
            continue
        counts["questions"] += 1
        counts[cause+"_questions"] += 1
        if not ports:
            counts["no_ports"] += 1
            continue
        counts["matches"] += 1
        counts["matched_ports"] += ports.bit_count()
        saved = ports & state.retained
        if saved:
            counts["can_reuse"] += 1
        fallback = first(ports)
        default = next(v for v, mask in lookup.items() if mask & fallback)
        if saved & ~lookup[default]:
            counts["different_reading"] += 1
        value = final[sites[0]-1]
        uniform = all(final[i-1] == value for i in sites)
        correct = lookup.get(value, 0) & ports if uniform else 0
        counts["mixed"] += int(not uniform)
        counts["default_right"] += int(bool(fallback & correct))
        marks = advance(state, ports, correct, cause)
        counts.update(marks)
        if "improved" in marks or "regressed" in marks:
            cases.append(dict(members=sites, trigger=cause, default=default, actual=value,
                              marks=marks, available=hex(ports), correct=hex(correct), retained=hex(saved)))
    segment.commit(command, prior, final, lookup)
    return counts, cases


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    with path.open("x") as out:
        json.dump(data, out, sort_keys=True, ensure_ascii=False, indent=2)
        out.write("\n")
    return sha(path)


def attach(rollup, counts):
    rollup["actions"] += 1
    rollup.update(counts)
    for key in ("matches", "can_reuse", "different_reading", "improved", "from_failure",
                "from_opportunity", "regressed", "recovered"):
        if counts[key]:
            rollup["actions_with_"+key] += 1


def run(folder):
    import gzip
    import subprocess
    from tests.bench.v22_observed_long import ROOT, frozen, sequence, emit

    files = frozen.archives()
    sources = ["julia/TddESCat/src/"+k+".jl" for k in ("ExperimentSearch", "ExperimentPayment",
                                                     "GeneratedReads")]
    sources += ["scripts/v22_search_experiments.py", "scripts/v22_growth_evidence.py"]
    identity = dict(sources={f: sha(ROOT/f) for f in sources}, audit=sha(Path(__file__)),
                    archives={str(k.relative_to(ROOT)): v for k, v in files.items()})
    plan = dict(identity=identity, archive=frozen.REVISION,
                reader=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                actions="fixed", availability="any_subset_per_problem", control=False,
                skip=["arbitration", "other_consumers", "original_forecast", "independence", "aliases"])
    folder.mkdir(parents=True)
    seal = write(folder/"registration.json", plan)
    total, public = Counter(), Counter()
    reports, columns = {}, defaultdict(Counter)
    frames, index = hashlib.sha256(), hashlib.sha256()

    def add(ledger, value):
        ledger.update((json.dumps(value, separators=(",", ":"), ensure_ascii=False)+"\n").encode())

    with (folder/"steps.jsonl").open("x") as out:
        for path in sorted(files):
            game = path.name.removesuffix(".jsonl.gz")
            per_game, counts = Counter(), Counter()
            windows = [Counter() for _ in range(60)]
            previous = segment = None
            with gzip.open(path) as stream:
                for query, receipt, n in sequence(map(json.loads, stream), public["comparable"], counts=counts):
                    pos = query["i"]
                    add(index, dict(i=pos, archive=str(path.relative_to(ROOT)), number=n))
                    add(frames, query)
                    add(frames, receipt)
                    before = bytes.fromhex(query["prior"])
                    if query["reset"]:
                        segment = Segment(pos)
                        per_game["segments"] += 1
                    else:
                        require(previous == before, "discontinuous held frames")
                    command = query["command"]
                    after = bytes.fromhex(receipt["windows"][-1])
                    step, cases = opportunity_counts(segment, before, command, n, after)
                    previous = after
                    emit(out, dict(i=pos, game=game, number=n, anchor=segment.anchor, command=command,
                                   counts=step, changes=cases))
                    attach(windows[(n-1)//5], step)
                    attach(columns[command[0]], step)
                    attach(per_game, step)
                    if segment.work:
                        per_game.update(segment.work)
                        segment.work.clear()
            require(counts["dispatch"] == 300 and per_game["actions"] == counts["comparable"],
                    "wrong public opportunities")
            reports[game] = dict(counts=per_game, public=counts, windows=windows)
            total.update(per_game)
            public.update(counts)
            print(game, per_game["actions"], per_game["matches"], per_game["improved"], flush=True)
    require(len(files) == len(reports) == 25 and total["actions"] == 6954 and total["segments"] == 521
            and public["dispatch"] == 7500 and public["reset"] == 96, "changed history denominator")
    require(frames.hexdigest() == "da8a432dc262d95a06ea1a3bc7f92ac0daf3f88380d9ac3a329261bb86ec5223"
            and index.hexdigest() == "310e9f9e93d2a2fbb3a6261585c35415c05c59bb7a095a9734b2340fa55b2259",
            "different long-history input")
    require(seal == sha(folder/"registration.json") and identity["audit"] == sha(Path(__file__))
            and all(sha(ROOT/k) == v for k, v in identity["sources"].items())
            and all(sha(k) == v for k, v in files.items()), "archive or review changed")
    summary = dict(registration=seal, steps=sha(folder/"steps.jsonl"), frames=frames.hexdigest(),
                   index=index.hexdigest(), public=public, totals=total, buttons=columns, games=reports)
    print(write(folder/"summary.json", summary), dict(total))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
