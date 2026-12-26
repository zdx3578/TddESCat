"""Audit a pre-registered exhaustive point complement on the same public prefix and fixed opponent."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from tests.bench import v21_control_limits_bounds as bounds
from tests.bench import v21_control_menu_common as common
from tests.bench import v21_control_menu_dispatch as physical
from tests.bench import v21_control_menu_pilot as sample
from tests.bench import v21_control_menu_register as registry
from tests.bench import v21_target_control_dispatch as archived
from tests.bench import v21_target_control_grade as grade
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import JOINT_SHA256, digest, eligible, identity, require, save
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import prefix_windows, verified_game
from tests.bench.v21_cross_control_freeze import native


def initial(opts):
    """Restore the optimistic denominator, without using any other strategy's extra probes."""
    base, details = registry.eligibility(opts.bounds)
    registered = read(opts.register)
    require(digest(opts.register) == opts.pin and registered["code"] == registry.drivers()
            and registered["schema"] == registry.VERSION and registered["agenda"] == JOINT_SHA256
            and registered["registration"] == registry.CHECKED, "wrong registration")
    info = identity(opts.joint)
    menus = registry.Menus()
    require(stamp(menus.schema) == stamp(registered["menu"]) and info["sdk"] == registered["runtime"]["sdk"],
            "changed ordinary command domain")
    cohort = registry.openings(opts.joint, info, details, menus)
    require(stamp(cohort) == stamp(registered["groups"]) and registered["threshold"] == (9*base["groups"]+9)//10
            and registered["deficit"] == base["optimistic"]-registered["threshold"]+1
            and (registered["lower"], registered["optimistic"], registered["denominator"]) ==
            (base["lower"], base["optimistic"], base["groups"]), "shifted cutoff or enrollment")
    sample_cost = Counter()
    for row in cohort[:registered["deficit"]]:
        sample_cost.update(sessions=row["remaining"], prefix_receipts=row["remaining"]*row["length"])
    require(sample_cost == registered["first"] and stamp(sample.estimate(opts.register, opts.physical)) ==
            stamp(read(opts.pilot)), "different pilot or initial budget")
    counts = Counter()
    for row in records(details):
        if row["status"] != "fixed":
            counts[row["status"]] += 1
            continue
        profile = row["panels"]["observed"]
        counts[profile["verdict"]] += 1
        counts.update(groups=1, tested=len(row["commands"]), allowed=profile["coverage"]["allowed"])
    require(counts["groups"] == sum(counts[k] for k in ("blocked", "measured", "exhausted", "unknown"))
            and counts["measured"] == base["lower"] and counts["measured"]+counts["unknown"] == base["optimistic"]
            and all(counts[k] == base[k] for k in ("groups", "blocked", "exhausted", "unknown", "allowed", "tested")),
            "unsubstantiated original denominator")
    return registered, details, menus, counts


def resources(folder, mode):
    log, = folder.glob("resources-menu-"+mode+"-*.jsonl")
    with log.open("rb") as stream:
        events = [json.loads(line) for line in stream]
    observed = [row for row in events if row["kind"] == "sample"]
    require(observed and events[0]["kind"] == "start" and events[-1]["kind"] == "end",
            "incomplete resource monitoring")
    values = defaultdict(list)
    for row in observed:
        for name, value in row["values"].items():
            if isinstance(value, (int, float)):
                values[name].append(value)
    ranges = {k: [min(s), max(s)] for k, s in values.items()}
    alerts = [r for r in events if r["kind"] == "alert"]
    return dict(samples=len(observed), first=observed[0]["time_ns"], last=observed[-1]["time_ns"],
                missing=sum(bool(r["missing"]) for r in observed), ranges=ranges,
                changes=Counter(c["metric"] for r in alerts for c in r.get("changes", ())),
                alerts=len(alerts), digest=digest(log))


def batches(opts, registered):
    """Check both native phases including any out-of-order completion of concurrent workers."""
    start = read(opts.physical/"session.json")
    require(start["seal"] == opts.pin, "different physical session")
    phases = sorted((opts.physical/"batches").iterdir(), key=lambda p: read(p/"start.json")["started_ns"])
    require(len(phases) == 2, "unexpected phases")
    last = start["started_ns"]
    runs = []
    for i, folder in enumerate(phases):
        mode = ("pilot", "extend")[i]
        begin = read(folder/"start.json")
        end = read(folder/"finish.json")
        require(begin["mode"] == mode and begin["seal"] == end["seal"] == opts.pin
                and begin["host"] == start["host"] and last <= begin["started_ns"] <= end["ended_ns"]
                and begin["jobs"] > 0 and begin["chunk"] > 0, "wrong audit order")
        previous = runs[0]["results"] if i else {}
        lower, upper = registered["lower"], registered["optimistic"]
        threshold = registered["threshold"]
        results = {}
        elapsed = begin["started_ns"]
        seen = Counter()
        for raw in records(folder/"progress.jsonl.gz"):
            require(lower < threshold <= upper and elapsed <= raw["time_ns"] <= end["ended_ns"],
                    "continued after the fixed cutoff or invalid timing")
            rank, label = raw["rank"], raw["disposition"]
            require(0 <= rank < len(registered["groups"]) and rank not in results
                    and label in [*registered["stop"], "continue"], "unregistered menu")
            require(raw["processed"] == raw["count"]-previous.get(rank, {}).get("count", 0)
                    and raw["processed"] >= 0 and (not i or label != "continue"), "duplicated physical cost")
            lower += label == "covered"
            upper -= label == "exhausted"
            require(lower == raw["lower"] and upper == raw["upper"], "unearned tightening")
            elapsed = raw["time_ns"]
            seen[label] += 1
            results[rank] = {k: v for k, v in raw.items() if k not in ("lower", "upper", "time_ns")}
        expected = range(len(results))
        require(set(results) == set(expected) and end["summaries"] == stamp(results) and end["counts"] == seen
                and end["completed"] == len(results) and end["lower"] == lower and end["upper"] == upper
                and end["intervened"] == sum(x["processed"] for x in results.values())
                and end["measured"] == sum(x["count"] for x in results.values()),
                "inconsistent progress ledger")
        require(i or len(results) == registered["deficit"], "unexplained pilot group count")
        last = end["ended_ns"]
        runs.append(dict(begin=begin, end=end, results=results, resources=resources(folder, mode)))
    final = runs[-1]
    require(final["end"]["lower"] >= registered["threshold"] or final["end"]["upper"] < registered["threshold"]
            or len(final["results"]) == len(registered["groups"]), "insufficient evidence to stop")
    actual = {f.name for f in (opts.physical/"groups").iterdir()}
    require(actual == {f"{i:04d}" for i in final["results"]}, "presented or omitted a group")
    return runs


def intervals(root, rank, registered, runs):
    """No timing overlap at a given group. Bind the pilot prefix to its continuation."""
    require(not list(root.glob("attempt-*")), "incomplete attempt")
    last = 0
    parts, workers = [], set()
    for folder in sorted(root.glob("part-*")):
        start, end = read(folder/"start.json"), read(folder/"part.json")
        pilot = rank in runs[0]["results"] and start["first"] == 0
        metadata = runs[0 if pilot else 1]
        a, b = metadata["begin"], metadata["end"]
        require(a["host"] == start["host"] and a["started_ns"] <= start["started_ns"] <= end["ended_ns"]
                <= b["ended_ns"] and last < start["started_ns"], "overlapping or misplaced branch")
        stop = registered["sample"] if pilot else registered["groups"][rank]["remaining"]
        require(start["capacity"] == min(start["first"]+a["chunk"], stop)
                and (end["end"] == start["capacity"] or end["status"] != "continue"), "short chunk")
        if pilot:
            result = metadata["results"][rank]
            require(result["count"] == end["end"] and result["disposition"] == end["status"]
                    and Counter(result["costs"]) == Counter(end["costs"]), "pilot mismatch")
        workers.add(start["pid"])
        parts.append(digest(folder/"part.json"))
        last = end["ended_ns"]
    return dict(parts=parts, workers=sorted(workers))


def parameter_space(schema, before, known):
    """A second construction from the advertised inclusive integer bounds, including every ordinary button."""
    fields = schema["point"]
    x, y = fields["x"], fields["y"]
    clicks = [(6, a, b) for b in range(y["minimum"], y["maximum"]+1)
              for a in range(x["minimum"], x["maximum"]+1)]
    require(6 in before.menu and len(clicks) == schema["count"] and stamp(clicks) == schema["digest"],
            "unverified point bounds")
    ordinary = {(k, -1, -1) for k in before.menu if 1 <= k <= 5}
    full = set(clicks) | ordinary
    require(ordinary <= set(known) <= full and len(set(known)) == len(known), "unreviewed button or alias")
    return full, [c for c in clicks if c not in known]



def verdict(complete, seen, successful, boundary, missing):
    # Including a response in a schedule is not enough to count it as a settled ordinary command.
    require(seen <= complete, "out-of-domain response")
    if successful:
        return "covered"
    if missing:
        return "unverified"
    if boundary:
        return "boundary"
    return "exhausted" if seen == complete else "continue"


def rolling_order(keys):
    # Preserve the command-level index of each class without expanding equal runs of outcomes.
    result = []
    for value in keys:
        if result and result[-1][0] == value:
            result[-1][1] += 1
        else:
            result.append([value, 1])
    return result


class Native:
    def __init__(self):
        self.members = {}
        self.closures = {}
        self.observed = Counter()
        self.commands = Counter()
        self.bounds = {}

    def check(self, label, size, hits):
        require(len(label) == size and 0 <= hits <= size, "partial target collapsed into a success")
        encoded = []
        for desired, actual, rival in label:
            tag = self.members.setdefault((desired, actual, rival), len(self.members))
            encoded.append(tag)
        cell = size, hits, int(all(v != w for v, _, w in label))
        slot = self.closures.setdefault(cell, len(self.closures))
        return dict(labels=encoded, preimage=slot)

    def proof(self, output, gap, roots, rows):
        # Equalizer on actual readings followed by the joint condition on a single legal command.
        member = bounds.native_members(list(self.members), gap, roots)
        closure = native(list(self.closures), gap, roots)
        cutoff = bounds.bound_native(list(self.bounds), gap, roots)
        joint = common.joint(rows, gap, roots)
        require(member["versions"] == closure["versions"] == cutoff["versions"] == joint["versions"],
                "different CAP runtimes")
        save(output, dict(members=member, closure=closure, cutoff=cutoff, joint=joint,
                          member_count=self.observed, command_count=self.commands))
        for r in rows:
            code = int(cutoff["codes"][r["cutoff"]])
            require((code == 0) == (r["status"] == "exhausted") and bool(code & 1) == (r["status"] == "covered"),
                    "native decision differs from explicit enumeration")
            passes = 0
            for i, label in enumerate(r["classes"]):
                symbol = closure["symbols"][label["preimage"]]
                codes = [member["codes"][p] for p in label["labels"]]
                complete = all(c == "5" for c in codes)
                require((symbol == "5") == complete and complete == label["hit"], "wrong complete preimage")
                if complete:
                    passes += label["uses"]
            require(passes == len(r["commands_reached"]), "lost measured intervention")
        return dict(digest=digest(output), members=len(self.members), statuses=len(self.closures),
                    controls=sum(self.commands.values()), labels=sum(self.observed.values()),
                    versions=closure["versions"], joint=joint["counts"])


class Observation:
    """A quotient by the actual target vector, retaining the full domain of each class."""

    def __init__(self, item, native):
        self.item = item
        self.native = native
        self.readings = []
        self.keys = {}
        self.commands = []
        self.order = []
        self.used = set()
        self.active = set()
        self.success = []
        self.counts = Counter()
        self.wall = []
        self.cpu = 0
        self.exception = None
        self.spots = [y*item.before.width+x for x, y, _, _ in item.target]
        self.target = bytes(b for _, _, _, b in item.target)
        self.reference = bytes(item.rival.image[i] for i in self.spots)
        require(self.spots and len(self.spots) == len(set(self.spots))
                and all(b != other for b, other in zip(self.target, self.reference, strict=True)),
                "original reference already covered a target member")

    def record(self, command, data, status, prior=None):
        require(command not in self.used and not self.exception and not self.success, "duplicate or post-stop observation")
        self.used.add(command)
        self.commands.append(command)
        if prior is None:
            self.wall.append(data["wall_ns"])
            self.cpu += data["cpu_ns"]
        if data["status"] != "ok":
            self.counts["unverified"] += 1
            self.exception = dict(command=command, error=data["status"], at=data["at"])
            require(status == "unverified", "unavailable branch misclassified")
            self.order.append(None)
            return
        reply = data["receipt"]
        if not eligible(self.item.before, command, reply):
            self.counts["boundary"] += 1
            self.exception = dict(command=command, error=bounds.disposition(self.item.before, command, reply))
            require(status == "boundary", "boundary misclassified")
            self.order.append(None)
            return
        require(data["at"] == self.item.index and reply.width == self.item.before.width
                and reply.height == self.item.before.height, "physical prefix or geometry mismatch")
        image = reply.image
        observation = bytes(image[i] for i in self.spots)
        cls = self.keys.setdefault(observation, len(self.keys))
        if cls == len(self.readings):
            reached = [k for k, (b, v) in enumerate(zip(self.target, observation, strict=True)) if b == v]
            self.active.update(reached)
            key = list(zip(self.target, observation, self.reference, strict=True))
            reading = self.native.check(key, len(self.spots), len(reached))
            self.readings.append(dict(reading, hits=reached, hit=len(reached) == len(self.target), uses=0))
        answer = self.readings[cls]
        answer["uses"] += 1
        self.order.append(cls)
        self.counts["continuous"] += 1
        if prior is not None:
            require(list(command) == prior["command"] and prior["hits"] == answer["hits"]
                    and prior["receipt"] == reply.fingerprint().hex() and prior["status"] == "continuous",
                    "changed prior response")
        complete = observation == self.target
        require(status == ("covered" if complete else "continue") and answer["hit"] == complete,
                "false target verdict")
        if complete:
            self.success.append(command)

    def finish(self, domain):
        require(sum(self.counts.values()) == len(self.used) == len(self.order) and
                self.item.baseline in self.used, "mismatched interval")
        status = verdict(domain, self.used, self.success, self.counts["boundary"], self.counts["unverified"])
        flag = (0, int(bool(self.success)), int(self.used != domain),
                int(bool(self.counts["unverified"])), int(bool(self.counts["boundary"])))
        tag = self.native.bounds.setdefault(flag, len(self.native.bounds))
        require(bounds.limits(flag) == {"exhausted": 0, "covered": 7, "boundary": 6 if flag[2] else 4,
                                      "unverified": 6, "continue": 6}[status], "incorrect menu bound")
        for label in self.readings:
            self.native.commands[label["preimage"]] += label["uses"]
            for k in label["labels"]:
                self.native.observed[k] += label["uses"]
        required = set(range(len(self.target)))
        return dict(status=status, cutoff=tag, classes=self.readings, order=rolling_order(self.order),
                    commands=stamp(self.commands), commands_reached=self.success, exception=self.exception,
                    counts=self.counts, tested=len(self.used), allowed=len(domain),
                    missing_members=sorted(required-self.active))



def bind_known(opts, refs, indices):
    """Re-open the precise original official sessions supporting these menu entries."""
    archived.gate(opts.stage/"frozen", opts.stage/"queries", opts.stage/"verified.json", bounds.PROOF)
    history = verify(opts.old, grade.OLD, opts.joint)
    schedules = archived.group(opts.stage/"frozen")
    outcomes = {}
    chosen = defaultdict(set)
    for game, step in indices:
        chosen[game].add(step)
    for game in history["games"]:
        if game not in chosen:
            continue
        frames, work = open_game(opts.old, history, opts.joint, game)
        items = [row[0] for row in work]
        prior = archived.plan_for(schedules[game], frames, items)
        extra = grade.collect(opts.stage/"sdk", game, bounds.PROOF, frames, prior)[0] if prior else {}
        root = opts.old/"games"/game
        pointer = read(root/"complete.json")
        attempt = pointer["attempt"]
        require(attempt.startswith("attempt-") and Path(attempt).name == attempt, "bad physical source")

        def retrieve(item, signed, replies, plan_id):
            if item.step not in chosen[game]:
                return
            key = game, item.step
            row = refs[key]
            available = {**replies, **extra.get(item.step, {})}
            require(item.comparable and plan_id == row["plan"] and replies[item.action]["receipt"] == item.receipt
                    and replies[item.baseline]["receipt"] == item.rival
                    and row["prefix"] == frames[item.index-1].chain and key not in outcomes
                    and len(available) == len(row["commands"]) == len(replies)+len(extra.get(item.step, {})),
                    "changed original comparison")
            outcomes[key] = available

        report = verified_game(root/attempt, game, grade.OLD, frames, work, retrieve)
        require(pointer == report, "changed historical branch")
    require(outcomes.keys() == indices.keys(), "missing original branch")
    return outcomes


def measure(opts, rank, question, expected, prior, meta, menu, runs, proof):
    root = opts.physical/"groups"/f"{rank:04d}"
    frames, item, windows = physical.seek(opts.joint, meta["ordinary_actions"], question)
    require(question["identity"] == stamp(expected) and windows == prefix_windows(frames),
            "unmatched public branch identity")
    known = [tuple(c) for c in question["known"]]
    domain, commands = parameter_space(meta["menu"], item.before, known)
    require(commands == registry.remaining(question, menu.contacts)
            and domain == menu.space(tuple(item.before.menu), item.before.width, item.before.height)
            and set(known) == set(prior), "changed ordinary command complement")
    current = Observation(item, proof)
    for c, reference in zip(known, expected["commands"], strict=True):
        current.record(c, prior[c], "continue", reference)
    trace = intervals(root, rank, meta, runs)
    count, state, cost = physical.check_parts(root, opts.pin, question, frames, item, windows, commands,
                                              observe=current.record)
    branch = runs[-1]["results"][rank]
    require(branch["count"] == count == cost["sessions"] and branch["disposition"] == state
            and Counter(branch["costs"]) == cost, "different physical commitments")
    result = current.finish(domain)
    wall = sorted(current.wall)
    require(len(wall) == count > 0, "missing call timings")
    timing = dict(cpu_ns=current.cpu, wall_ns=sum(wall), median_ns=wall[(count-1)//2],
                  p95_ns=wall[(95*count-1)//100], maximum_ns=wall[-1])
    require(result["status"] == state and current.commands == known+commands[:count], "inconsistent exhaustion")
    return dict(result, timing=timing, rank=rank, identity=question["identity"], prior=len(known),
                game=item.capture, step=item.step,
                prefix=question["prefix"], domain=stamp(sorted(domain)), calls=cost, **trace)


def audit(opts):
    registered, path, menu, counts = initial(opts)
    stages = batches(opts, registered)
    attempted = len(stages[-1]["results"])
    selected = registered["groups"][:attempted]
    indices = {(r["game"], r["step"]): i for i, r in enumerate(selected)}
    require(len(indices) == len(selected), "repeated menu")
    refs = {(r["game"], r["step"]): r for r in records(path) if (r["game"], r["step"]) in indices}
    archived_replies = bind_known(opts, refs, indices)
    meta = dict(registered, ordinary_actions=identity(opts.joint)["ordinary_actions"])
    status, observed, costs = Counter(), Counter(), Counter()
    games = defaultdict(Counter)
    proof = Native()
    opts.output.mkdir(parents=True)
    findings = opts.output/"groups.jsonl.gz"
    rows = []
    with writer(findings) as emit:
        for rank, question in enumerate(selected):
            key = question["game"], question["step"]
            result = measure(opts, rank, question, refs[key], archived_replies[key], meta, menu, stages, proof)
            rows.append(result)
            emit(result)
            state = result["status"]
            status[state] += 1
            group = Counter(groups=1, known=result["prior"], offered=result["allowed"], tested=result["tested"],
                            extra=result["calls"]["sessions"], classes=len(result["classes"]),
                            wall_ns=result["timing"]["wall_ns"], cpu_ns=result["timing"]["cpu_ns"],
                            continuous=result["counts"]["continuous"], parts=len(result["parts"]),
                            missing_member=int(state == "exhausted" and bool(result["missing_members"])),
                            no_common_action=int(state == "exhausted" and not result["missing_members"]))
            observed.update(group)
            games[key[0]].update(group)
            costs.update(result["calls"])
            print(rank, state, result["tested"], result["allowed"], flush=True)
    require(observed["extra"] == costs["sessions"] == sum(s["end"]["intervened"] for s in stages)
            and observed["tested"] == observed["extra"]+observed["known"]
            and status == stages[-1]["end"]["counts"], "different physical totals")
    comparison = proof.proof(opts.output/"cap.json", opts.gap, opts.roots, rows)
    lower = registered["lower"]+status["covered"]
    upper = registered["optimistic"]-status["exhausted"]
    unresolved = counts["unknown"]-status["covered"]-status["exhausted"]
    require(lower+unresolved == upper and lower == stages[-1]["end"]["lower"] and upper == stages[-1]["end"]["upper"]
            and counts["blocked"]+counts["exhausted"]+status["exhausted"]+upper == counts["groups"],
            "unearned strict upper bound")
    verdict = "below_cutoff" if upper < registered["threshold"] else (
        "at_least_cutoff" if lower >= registered["threshold"] else "unresolved")
    result = dict(enrollment=opts.pin, pilot=digest(opts.pilot), source=digest(Path(__file__)), initial=counts,
                  phases=[dict(begin=a["begin"], end=a["end"], resources=a["resources"]) for a in stages],
                  changes=status, groups=observed,
                  games=games, costs=costs, proof=comparison, findings=digest(findings), threshold=registered["threshold"],
                  lower=lower, upper=upper, unresolved=unresolved, denominator=counts["groups"], verdict=verdict)
    save(opts.output/"audit.json", result)
    print(digest(opts.output/"audit.json"), verdict, lower, upper, status, observed, costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "bounds", "stage", "old", "register", "pilot", "physical", "output", "gap"):
        parser.add_argument(key, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--pin", required=True)
    audit(parser.parse_args())
