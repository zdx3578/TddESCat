"""Independent checks of advisory discrepancies between two frozen outputs."""
from collections import Counter, defaultdict

from scripts.v22_health import require
from tests.bench.v14_computation_process import digest as wire_digest


def frozen(decision):
    """No reply, group or label is passed to this function."""
    adjacent = decision.get("adjacent_effect")
    if not adjacent:
        return []
    action = decision["action"]
    command = [action["id"], action.get("x", -1), action.get("y", -1)]
    before = decision["before_ref"]
    plan = adjacent["forecast"]
    require(adjacent["before"] == before and plan["command"] == command, "65 unbound endpoint")
    target = {tuple(r[1:]) for r in plan["edits"] if r[0] == 0}
    if not target:
        return [dict(task="missed_change", family=0, kind="empty_endpoint", part=None, point=None,
                     writes=0, reads=[])]
    op = decision.get("response_operator")
    if not op or op["status"] != "forecast":
        return []
    require(op["before"] == before and op["command"] == command, "65 unbound operator")
    for index, part in enumerate(op["parts"], 1):
        difference = next((w for w in part["writes"] if tuple(w) not in target), None)
        if difference is None:
            continue
        reads = set(op["sources"]) | set(op["scope"])
        if isinstance(part.get("start"), str):
            reads.add(part["start"])
        claim = dict(family=command[0], kind=part["kind"], part=index, point=difference,
                     writes=len(part["writes"]), reads=sorted(reads))
        output = [dict(claim, task="missed_change")]
        windows = ((adjacent.get("generation") or {}).get("ordered") or {}).get("windows")
        if windows:
            final = next((r[3] for phase in reversed(windows) for r in reversed(phase)
                          if r[:2] == difference[:2]), difference[2])
            if final != difference[3]:
                output.append(dict(claim, task="ordered_path"))
        return output
    return []


def write_result(profile, decision, check, event, before, after, continuous):
    """Confirm the whole named part directly from the preimage and terminal frame."""
    if not profile or profile[0]["part"] is None or not continuous:
        return None
    index = profile[0]["part"]-1
    changes = decision["response_operator"]["parts"][index]["writes"]
    verdict = check["response_operator"]
    require(verdict["event"] == event and verdict["status"] in ("refuted", "supported"),
            "65 missing operator receipt")
    a, b = before["frame"][-1], after["frame"][-1]
    require(len(changes) == len({(x, y) for x, y, _, _ in changes}) and all(
        0 <= y < len(a) and 0 <= x < len(a[y]) and a[y][x] == old != new for x, y, old, new in changes),
        "65 invalid prior colour")
    correct = sum(b[y][x] == new for x, y, _, new in changes)
    require(verdict["parts"][index]["correct"] == correct, "65 altered operator write outcome")
    return correct == len(changes)


def scope(item):
    return item["family"], item["task"], item["kind"]


def dependencies(profile, origins, model):
    """Keep exactly the live dependencies needed to replay a withdrawal."""
    refs = {r for claim in profile for r in claim["reads"]}
    refs.update(origins[r] for r in list(refs) if origins.get(r))
    for proposal in (model or {}).get("challenges", ()):
        refs.update(proposal["dependencies"])
        refs.add(proposal["id"])
    return refs


def application(view, profile, model, generator, groups, invalid):
    issued = [dict(item) for item in view["rules"]]
    result = dict(view, version=2, control=False, baseline=view["rules"], candidates=[], rules=issued)
    if view["status"] not in ("read", "untrained"):
        return result
    bootstrap = view["status"] == "untrained"
    lessons = {} if bootstrap else {scope(r): r for r in model["challenges"]}
    for claim in profile:
        if bootstrap and claim["kind"] != "empty_endpoint":
            continue
        lesson = lessons.get(scope(claim))
        task = claim["task"]
        reads = claim["reads"]
        origins = sorted({groups[r] for r in reads if groups.get(r)})
        prior = next((r for r in view["rules"] if r["task"] == task), None)
        if claim["kind"] != "empty_endpoint" and (not reads or any(not groups.get(r) for r in reads)):
            status = "unbound"
        elif not invalid.isdisjoint(reads+origins):
            status = "withdrawn"
        elif prior and prior["warn"] is True:
            status = "already_warned"
        elif not lesson or not lesson["admitted"]:
            status = "probe"
        elif lesson["id"] in invalid or not invalid.isdisjoint(lesson["dependencies"]):
            status = "revoked"
        else:
            status = "selected"
        source = lesson["id"] if lesson else None
        result["candidates"].append(dict(claim, status=status, parent=generator, origins=origins, source=source))
        if status == "selected":
            rule = dict(task=task, rule=source, warn=True)
            if prior:
                issued[view["rules"].index(prior)] = rule
            else:
                issued.append(rule)
    return result


def assessment(base, used, actual, event, supported):
    group = base["group"]
    trials = []
    for claim in used["candidates"]:
        task = claim["task"]
        valid = (group == event and group not in used["excluded"] and group not in claim["origins"]
                 and event not in claim["reads"] and task in actual
                 and claim["status"] in ("probe", "selected", "revoked"))
        support = None
        if valid:
            require(claim["part"] is None or type(supported) is bool, "65 missing write verification")
            support = actual[task] and (claim["part"] is None or supported)
        trials.append(dict(candidate=claim, support=support))
    return dict(base, version=2, trials=trials)


def publication(model, samples, game, invalid):
    cases = defaultdict(list)
    for sample in samples:
        for trial in sample["assessment"]["trials"]:
            claim, support = trial["candidate"], trial["support"]
            refs = sorted(set(claim["reads"]+claim["origins"]))
            if support is None or claim["parent"] != model["generator"] or not invalid.isdisjoint(refs):
                continue
            event, group = sample["event"], sample["group"]
            require(group == event and type(support) is bool, "65 no independent source")
            cases[scope(claim)].append([event, group, support, claim["point"], refs])
    challenges = []
    for (family, task, kind), values in sorted(cases.items()):
        require(len(values) == len({r[1] for r in values}), "65 duplicate diagnostic trial")
        digest = wire_digest([2, game, model["window"], model["segment"], model["level"], model["generator"],
                              family, task, kind, values])
        positive = sum(r[2] for r in values)
        negative = len(values)-positive
        challenges.append(dict(id=digest, family=family, task=task, kind=kind,
                               events=[r[0] for r in values], dependencies=sorted({s for r in values for s in r[4]}),
                               positive=positive, negative=negative, admitted=positive > negative))
    return dict(model, version=2, challenges=challenges)


class Comparison:
    def __init__(self):
        self.old, self.delta = defaultdict(Counter), defaultdict(Counter)
        self.uses = []

    def add(self, step, result, model):
        view = step["used"]
        task, failed = result["task"], result["failed"]
        base = next((r["warn"] for r in view["baseline"] if r["task"] == task), None)
        self.old[task].update(opportunities=1, answers=int(base is not None), correct=int(base is failed),
                              failures=int(failed), alarms=int(base is True), true_alarm=int(base is True and failed),
                              false_alarm=int(base is True and not failed), missed=int(base is not True and failed))
        trial = next((t for t in step["assessment"]["trials"] if t["candidate"]["task"] == task), None)
        if trial is None:
            return
        c = trial["candidate"]
        new = c["status"] == "selected"
        n = self.delta[task]
        n["candidate_"+c["status"]] += 1
        if trial["support"] is not None:
            n.update(probed=1, supported=int(trial["support"]))
        if not new:
            return
        lesson, = [r for r in model["challenges"] if r["id"] == c["source"]]
        independent = trial["support"] is not None
        require(base is not True and result["outcome"] in ("hit", "false_alarm")
                and step["event"] not in lesson["events"], "65 invalid incremental warning")
        n.update(selected=1, hit=int(failed), false_alarm=int(not failed), independent=int(independent),
                 verified=int(trial["support"] is True), unverified=int(not independent))
        self.uses.append(dict(event=step["event"], step=step["step"], task=task, kind=c["kind"],
                              parents=lesson["events"], rule=c["source"], point=c["point"], baseline=base,
                              outcome=result["outcome"], supported=trial["support"]))

    def report(self):
        return dict(baseline={k: dict(v) for k, v in self.old.items()}, changes={k: dict(v) for k, v in self.delta.items()},
                    uses=self.uses, control_gain=None)
