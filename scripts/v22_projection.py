"""Independently reconstruct the scope, prior rows and realised work of a member query."""
from collections import Counter
import json

import numpy as np

from scripts.v22_operational import match, members, require, unique_site


def checks(frame, pattern, site):
    height, width = frame.shape
    for step, (dx, dy, color) in enumerate(pattern, 1):
        x, y = site[0]+dx, site[1]+dy
        if not (0 <= x < width and 0 <= y < height) or frame[y, x] != color:
            return step
    return len(pattern)


def scopes(history, frame, version=1, *, translations=None):
    frame = np.asarray(frame, dtype=np.uint8)
    for r in history:
        r["prior"] = np.asarray(r["prior"], dtype=np.uint8)
        r["after"] = np.asarray(r["after"], dtype=np.uint8)
    selected = []
    for pattern, locations in sorted(members(history, version).items()):
        fixed = any(match(frame, pattern, loc) for loc in locations)
        site = None if fixed else unique_site(frame, pattern)
        if not fixed and site is None:
            continue
        selected.extend((pattern, loc) for loc in sorted(locations))
        if translations is not None and site is not None:
            key = pattern, site
            translations.add(key)
            selected.append(key)
    return selected


class Projections:
    def __init__(self):
        self.previous = []
        self.bindings = set()
        self.translations = set()
        self.tests = {}
        self.expected = None
        self.totals = Counter()

    def verify(self, report, history, frame, recorded):
        ids = report["events"]
        if report["stamp"]["locked"]:
            require(not recorded, "locked member jobs")
            self.totals["locked"] += 1
            return "locked"
        if not ids:
            require(not recorded, "projection without history")
            self.previous, self.bindings, self.expected = [], set(), None
            self.totals["no_history"] += 1
            return "no_history"
        require([r["event"] for r in history] == ids, "mismatched projection support")
        n, old = len(ids), len(self.previous)
        if ids[:old] != self.previous:
            self.previous, self.bindings, self.expected = [], set(), None
            self.totals["withdrawn"] += 1
            old = 0
        version = report.get("member_version", 1)
        translated = set()
        current = scopes(history, frame, version, translations=translated if report.get("translation_review") else None)
        active = set(current)
        require(len(active) == len(current), "repeated origin in query")
        retained = active & self.bindings
        extra = {k: sum(checks(r["prior"], *k) for r in history[old*int(k in retained):])
                 for k in active}
        self.tests = {k: extra[k] + (self.tests[k] if k in retained else 0) for k in active}
        summary = dict(queries=len(active)*n, executed=len(active)*n-old*len(retained),
                       prior_tests=sum(self.tests.values()), tested=sum(extra.values()),
                       bindings=len(active))
        previous = self.expected
        outcome = None
        if previous is not None:
            outcome = dict(status="reused" if previous in active else "out_of_scope",
                           avoided=old if previous in active else 0)
        self.expected = max(current, key=lambda t: len(t[0]), default=None)
        future = None
        if self.expected:
            pattern, site = self.expected
            hits = sum(int(match(r["prior"], pattern, site)) for r in history)
            future = dict(pattern=list(map(list, pattern)), origin=list(site), through=n, matched=hits)
        expected = dict(version=version, summary=summary, outcome=outcome, next=future,
                        retained=len(retained), retired=len(self.bindings-retained))
        if report.get("translation_review"):
            require(translated, "unnecessary translation scope")
            matched = reused = covered = accepted = 0
            fixed = {pattern: [] for pattern, _ in translated}
            for pattern, site in active - translated:
                if pattern in fixed:
                    fixed[pattern].append(site)
            frames = set()
            for pattern, site in translated:
                prior = (pattern, site) in self.translations
                for i, r in enumerate(history):
                    if not match(r["prior"], pattern, site):
                        continue
                    matched += 1
                    if prior and i < old:
                        reused += 1
                    elif any(match(r["prior"], pattern, loc) for loc in fixed[pattern]):
                        covered += 1
                    else:
                        frames.add(i)
                    accepted += int(unique_site(r["prior"], pattern) == site)
            expected["translations"] = dict(matched=matched, retained=reused, covered=covered, accepted=accepted,
                                            ambiguous=matched-accepted, frames=len(frames))
        self.translations = translated
        require(expected == recorded, "member cost, forecast or scope drift")
        self.totals.update(summary)
        self.totals["predictions"] += future is not None
        status = outcome["status"] if outcome else "not_forecast"
        self.totals[status] += 1
        self.previous, self.bindings = list(ids), active
        return status


class ProjectionLedger:
    def __init__(self, public, required):
        self.checker = Projections()
        self.input = {}
        self.rows = {}
        self.generation = None
        self.required = required
        with (public/"learning/execution.jsonl").open() as f:
            for r in map(json.loads, f):
                if r["stage"] == "spatial":
                    self.rows.setdefault(r["command"], []).append(r)
                    self.required |= "member_projection" in r

    def check(self, event, prior, report, reply, continuous):
        if not self.required:
            return dict(status="unmeasured")
        key = event["event_id"]
        if continuous:
            self.input[key] = dict(event=key, prior=prior["frame"][-1], after=reply["frame"][-1], frames=reply["frame"])
        if not report:
            return dict(status="isolated")
        trials = []
        stages = self.rows[event["command_ref"]]
        for r in stages:
            require(r["before"] == event["before_ref"], "projection observed after the fact")
            if r["generation"] != self.generation:
                self.generation = r["generation"]
                self.checker = Projections()
            raw = r["member_projection"]
            ids, locked, sample = raw["events"], raw["locked"], raw["sample"]
            require(len(set(ids)) == len(ids) and key not in ids, "post-action or duplicate member evidence")
            if r is stages[-1]:
                require(ids == report["events"] and locked == report["stamp"]["locked"],
                        "last projection differs from decision")
            records = [self.input[k] for k in ids]
            version = (sample or {}).get("version", 1)
            if r is stages[-1] and sample:
                require(version == report.get("member_version", 1) and
                        ("translations" in sample) == ("translation_review" in report), "misbound member projection")
            stage = dict(events=ids, stamp=dict(locked=locked), member_version=version)
            if sample and "translations" in sample:
                stage["translation_review"] = 1
            status = self.checker.verify(stage, records, prior["frame"][-1], sample)
            trials.append(dict(status=status, evidence=sample, generation=self.generation, sequence=r["sequence"]))
        return dict(**trials[-1], previous_trials=trials[:-1])
