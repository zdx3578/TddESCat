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


# Positions in the versioned GAP wire, in input order. These are checked
# against the archived session and public frame, never a GAP replay.
TASK_FACTS = ("composing", "visual", "continuation", "program", "policy", "confirmation",
              "common", "primitive", "operator", "monitor", "slot", "information", "circuit",
              "goal_batch", "recursive", "family")
TASK_CURSORS = {"continuation", "program", "policy"}


def task_context(public):
    import tomllib

    folder = public/"learning"
    session_file = folder/"session.json"
    if not session_file.is_file():
        return None
    session = json.loads(session_file.read_text())
    version = session.get("controller_tasks_version", 0)
    require(type(version) is int and version in (0, 1), "unsupported task admission protocol")
    if not version:
        return None
    require(session.get("frozen") is False, "frozen controller issued live tasks")
    planning = tomllib.loads((public/"agent.toml").read_text()).get("planning", {})
    engines = folder/"backends.json"
    wired = json.loads(engines.read_text()) if engines.is_file() else {}
    versions = dict(common=("common_action", 56), primitive=("primitive_probe", 1),
                    operator=("response_operator", 50), monitor=("operator_monitor", 1),
                    slot=("slot_probe", 3), information=("information_route", 1),
                    goal_batch=("goal_batch", 1), recursive=("recursive_discovery", 1),
                    family=("family_audit", 1))
    facts = dict(composing="goal" in planning, visual=planning.get("autonomous", False),
                 circuit="circuit_query" in wired)
    for k, (name, expected) in versions.items():
        v = session.get(name + "_version")
        require(type(v) is int and v >= 0, "unbound capability " + name)
        facts[k] = v >= expected if k == "recursive" else v == expected
    return facts


def check_tasks(proof, menu, context, locked=None):
    require(isinstance(proof, dict) and set(proof) == {"version", "menu", "facts", "blocked"}
            and type(proof["version"]) is int and proof["version"] == 1 and context is not None,
            "missing or unversioned task declaration")
    require(menu and proof["menu"] == menu and len(set(menu)) == len(menu) and
            all(type(x) is int and 1 <= x <= 7 for x in [*menu, *proof["menu"]]), "different task menu")
    facts, codes = proof["facts"], proof["blocked"]
    require(isinstance(facts, dict) and facts.keys() == set(TASK_FACTS)
            and all(type(v) is bool for v in facts.values()) and
            all(facts[k] == v for k, v in context.items()), "controller fact differs from session")
    f = [None, *(facts[k] for k in TASK_FACTS), 6 in menu, any(a <= 5 for a in menu)]

    def first(*guards):
        return next((i for i in guards if f[abs(i)] != (i > 0)), 0)

    busy = first(-1, -3, -4, -5)
    click = first(2, -1, 17)
    pulse = click or first(9)
    expected = dict(unlocked=busy, objects=click, primitive=first(2, -1, -17, 18, 8, 9, 10),
                    common=first(7), slots=click or first(11), pulse=pulse, monitor=pulse or first(10),
                    positions=busy or first(-6, 7, 17), information=first(12), circuit=first(13),
                    producer=first(14), discovery=first(15), families=first(15, 16))
    require(codes == expected and all(type(v) is int for v in codes.values()), "unjustified task admission")
    require(locked is None or locked is bool(busy), "task lock differs from member prefix")
    return expected


def check_review(initial, review, menu, context):
    if initial is None or initial["blocked"]["common"]:
        require(review is None, "unexpected second common control")
        return None
    require(isinstance(review, dict) and set(review) == {"locked", "changed"}
            and type(review["locked"]) is bool, "missing common task consumption")
    current = review["changed"]
    if current is None:
        require(review["locked"] is bool(initial["blocked"]["unlocked"]), "changed lock with no new cursor")
    else:
        check_tasks(current, menu, context, review["locked"])
        changed = {k for k in TASK_FACTS if initial["facts"][k] != current["facts"][k]}
        require(changed and changed <= TASK_CURSORS, "common review changed unrelated facts")
    return review


class ProjectionLedger:
    def __init__(self, public, required):
        self.checker = Projections()
        self.input = {}
        self.rows = {}
        self.generation = None
        self.public = public
        self.tasks = task_context(public)
        self.required = required or self.tasks is not None
        with (public/"learning/execution.jsonl").open() as f:
            for r in map(json.loads, f):
                if r["stage"] == "spatial":
                    self.rows.setdefault(r["command"], []).append(r)
                    self.required |= "member_projection" in r

    def check(self, event, prior, report, reply, continuous, *, review=None, isolated=None, candidates=()):
        if not self.required:
            return dict(status="unmeasured")
        key = event["event_id"]
        if continuous:
            self.input[key] = dict(event=key, prior=prior["frame"][-1], after=reply["frame"][-1], frames=reply["frame"])
        stages = self.rows.get(event["command_ref"], ())
        if (self.tasks is not None and isolated is None) or review is not None:
            require(stages, "task dispatch without a public prefix")
        menus = prior.get("available_actions")
        context = self.tasks
        provenance = {}
        if context is not None and stages:
            from scripts.v22_task_prefix import read_task_prefix, check_confirmation
            dynamic, source = read_task_prefix(self.public, event, prior)
            context = dict(context, **dynamic)
            require(context.keys() == set(TASK_FACTS), "incomplete pre-action task source")
            # All attempts on this prefix saw the same settled cursor state.
            # Only an ordinary dispatch consumes its repeat-confirmation offer.
            if isolated is None:
                check_confirmation(candidates, source)
                provenance["task_prefix"] = source
        for r in stages:
            raw = r.get("member_projection") or {}
            if self.tasks is not None or "tasks" in raw:
                require(r["before"] == event["before_ref"] and type(raw.get("locked")) is bool,
                        "task dispatched on the wrong prefix")
                check_tasks(raw.get("tasks"), menus, context, raw["locked"])
        if isolated is not None:
            from scripts.v21_dispatch_contract import check_isolated_probe
            check_isolated_probe(isolated, event["before_ref"])
            require(not report and review is None, "isolated probe consumed the ordinary controller")
            # Abandoned spatial attempts were checked above. None supplied the isolated decision.
            return dict(status="isolated", abandoned=len(stages))
        initial = (stages[-1].get("member_projection") or {}).get("tasks") if stages else None
        final = check_review(initial, review, menus, self.tasks)
        if not report:
            return dict(status="isolated", tasks=initial, review=final, **provenance) if initial else dict(status="isolated")
        require(stages, "missing projection")
        trials = []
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
            if self.tasks is not None:
                trials[-1]["tasks"] = raw["tasks"]
        if final is not None:
            trials[-1]["review"] = final
        return dict(**trials[-1], previous_trials=trials[:-1], **provenance)
