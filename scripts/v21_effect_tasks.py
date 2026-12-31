"""Independently derive public phase commitments from the confirmed prefix.

Only the verifier sees the receipt under test. No inferred role, changed
mask or result label from the producer selects the pixels checked here.
"""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json

from scripts.v14_public_prefix import continuous_history, receipt_boundary


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def phase(i):
    return dict(kind="final" if i is None else "indexed", index=i)


def points(frame):
    for x in range(len(frame[0])):
        for y in range(len(frame)):
            yield x, y


def delta(frame, after):
    return {(x, y): after[y][x] for x, y in points(frame) if after[y][x] != frame[y][x]}


def readings(frame, x, y):
    return (frame[y - 1][x] if y else -1, frame[y][x - 1] if x else -1,
            frame[y][x + 1] if x + 1 < len(frame[0]) else -1,
            frame[y + 1][x] if y + 1 < len(frame) else -1)


def project(values, ports):
    return tuple(values[p - 1] for p in ports)


def covers(cuts):
    # Four readable places. Use exhaustive subset search independent of the
    # Julia solver and its branch ordering.
    return next((p for n in range(5) for p in combinations(range(1, 5), n)
                 if all(not cut.isdisjoint(p) for cut in cuts)), None)


def reconstruct_path(path, examples):
    cuts = []
    for w in path["witnesses"]:
        selection = covers(cuts)
        require(selection is not None and list(selection) == w["selected"], "Non-minimal witness prefix")
        left, right = tuple(w["left"]), tuple(w["right"])
        a, av, _ = examples[left]
        b, bv, _ = examples[right]
        cut = {i for i in range(1, 5) if a[i - 1] != b[i - 1]}
        require(av != bv and sorted(cut) == w["cut"] and cut.isdisjoint(selection)
                and w["deletion"] == [dict(omitted=1, assignment=[av, bv])], "Invalid distinction")
        cuts.append(cut)
    ports = covers(cuts)
    require(len(examples) == path["distinct"], "Missing distinct constraints")
    if ports is None:
        require(path["status"] in ("fixed_conflict", "insufficient_reads") and not path["selected"],
                "Contradictory call marked solved")
        return []
    require(list(ports) == path["selected"] and path["status"] == "solved", "Unjustified port selection")
    groups = defaultdict(set)
    for values, answer, origins in examples.values():
        groups[project(values, ports), answer].update(origins)
    require(len({guard for guard, _ in groups}) == len(groups), "Read set fails on a negative")
    return [dict(old=path["old"], ports=list(ports), guard=list(guard), value=value, sources=sorted(origins))
            for (guard, value), origins in sorted(groups.items()) if len(origins) >= 2]


def learn(task, history, index):
    pairs = defaultdict(set)
    images = []
    for k, (_, _, frame, frames) in enumerate(history, 1):
        after = frames[-1 if index is None else index]
        images.append((frame, after))
        for (x, y), value in delta(frame, after).items():
            pairs[frame[y][x], value].add(k)
    colors = {old for (old, _), roots in pairs.items() if len(roots) >= 2}
    require([p["old"] for p in task["paths"]] == sorted(colors)
            and task["phase"] == phase(index) and task["proposed"] == len(pairs), "Incomplete learning domain")
    by_color = defaultdict(dict)
    count = 0
    for k, (frame, after) in enumerate(images, 1):
        for x, y in points(frame):
            old = frame[y][x]
            if old in colors:
                count += 4
                key = readings(frame, x, y), after[y][x]
                by_color[old].setdefault(key, ((k, x, y), set()))[1].add(k)
    rules = []
    for path in task["paths"]:
        rows = {pos: (v, a, roots) for (v, a), (pos, roots) in by_color[path["old"]].items()}
        rules.extend(reconstruct_path(path, rows))
    require(task["read_count"] == count and canonical(task["rules"]) == canonical(rules),
            "Effect rule does not reconstruct its training roots")
    return rules


def interpret(frame, rules, index):
    writes, holds, proofs = [], [], []
    count = 0
    for x, y in points(frame):
        old = frame[y][x]
        matches = [(i, r) for i, r in enumerate(rules, 1) if r["old"] == old]
        count += bool(rules) + (len(matches[0][1]["ports"]) if matches else 0)
        for i, r in matches:
            if list(project(readings(frame, x, y), r["ports"])) != r["guard"]:
                continue
            if r["value"] != old:
                writes.append([x, y, old, r["value"]])
            else:
                holds.append([x, y])
            if not proofs or proofs[-1]["proof"] != [str(i)]:
                proofs.append(dict(first=[x, y], proof=[str(i)]))
    full = len(holds) + len(writes) == len(frame) * len(frame[0])
    return dict(phase=phase(index), writes=writes, holds=[] if full else holds, conflicts=[],
                proofs=proofs, full=full, closed=True), count


def grade(frame, relations, frames, boundary, end_count, isolated):
    previous, observations, changes = frame, [], []
    aligned = True
    for i, current in enumerate(frames):
        reason = boundary if not i else "continuous"
        if reason == "continuous":
            reason = "aligned" if list(map(len, current)) == list(map(len, previous)) else "changed_global_extent"
        aligned &= reason == "aligned"
        adjacent = len(delta(previous, current)) if reason == "aligned" else None
        changes.append(delta(frame, current) if aligned else None)
        observations.append(dict(phase=phase(i), extent=[len(current), len(current[0])],
                                 alignment=reason, adjacent=adjacent,
                                 from_before=len(changes[-1]) if aligned else None))
        previous = current
    verdicts = []
    n = len(frame) * len(frame[0])
    uncovered = set(range(len(frames)))
    for r in relations:
        idx = r["phase"]["index"]
        uncovered.discard(idx)
        i = len(frames) - 1 if idx is None else idx
        if i >= len(frames) or changes[i] is None or not r["closed"]:
            status = "missing_phase" if i >= len(frames) else "unaligned" if changes[i] is None else "incomplete"
            verdicts.append(dict(phase=r["phase"], status=status, eligible=0, committed=0, score=None))
            continue
        actual = changes[i]
        writes = {(x, y): v for x, y, _, v in r["writes"]}
        held = set(points(frame)) - writes.keys() if r["full"] else set(map(tuple, r["holds"]))
        extra = sorted(writes.keys() - actual.keys())
        wrong = sorted(k for k, v in writes.items() if k in actual and actual[k] != v)
        missing = sorted(actual.keys() & held)
        outside = sorted(actual.keys() - writes.keys() - held)
        count = len(writes) + len(held)
        status = ("contested" if r["conflicts"] else "uncommitted" if not count
                  else "refuted" if extra or wrong or missing else "supported" if r["full"] else "local_support")
        score = dict(changed=len(actual), predicted=len(writes), correct=len(writes) - len(extra) - len(wrong),
                     extra=extra, wrong=wrong, missing=missing, outside=outside, correct_holds=len(held) - len(missing))
        verdicts.append(dict(phase=r["phase"], status=status, eligible=n, committed=count, score=score))
    end = "open" if end_count is None else "supported" if end_count == len(frames) else "refuted"
    wrong = end == "refuted" or any(v["status"] in ("refuted", "missing_phase") for v in verdicts)
    complete = end == "supported" and not uncovered and all(v["status"] == "supported" for v in verdicts)
    status = ("isolated" if isolated else "boundary" if boundary != "continuous" else "refuted" if wrong
              else "supported" if complete else "undecided")
    return dict(boundary=boundary, status=status, end_status=end, observed=observations, verdicts=verdicts,
                uncovered=sorted(uncovered)), changes


class EffectAudit:
    def __init__(self, public=None):
        from scripts.v22_effect_completion import Grants
        self.public = public
        self.producer = None
        self.history = []
        self.effect_grants = Grants()
        self.counts = Counter()
        self.by_command = defaultdict(Counter)

    def reset(self):
        self.history.clear()
        self.effect_grants.clear()

    def completion_protocol(self, experiment):
        """Select the reader from the sealed producer, never from a claimed result."""
        from scripts.v22_phase_contract import producer_contract, supervision
        from scripts.v22_effect_completion import supplied
        if self.producer is None:
            require(self.public is not None, "Missing terminal producer")
            pin = supervision(self.public)
            producer_contract(pin)
            self.producer = pin["solver_source_sha256"], supplied(pin["implementation_commit"])
        build, version = self.producer
        require(experiment["build"] == build, "Changed terminal producer")
        return version

    def prepare(self, contract, previous, action, frozen=False):
        event, prior = previous
        frame = prior["frame"][-1]
        pixels = bytes(row[x] for x in range(len(frame[0])) for row in frame)
        command = (action["id"], action.get("x", -1), action.get("y", -1))
        scope = dict(before=event["event_id"], cutoff=event["sequence"], source=event["response_blob"],
                     command=command, extent=[len(frame), len(frame[0])], frame=sha256(pixels).hexdigest(),
                     purpose="public_phase", version=1)
        require(canonical(contract["scope"]) == canonical(scope) and action["id"] in prior["available_actions"],
                "Unbound public action")
        require(contract["seal"] == sha256(canonical({k: v for k, v in contract.items() if k != "seal"})).hexdigest(),
                "Changed commitment")
        trace = contract["trace"]
        end_count, relations = None, []
        if frozen or action["id"] == 7:
            require(trace == dict(reason="frozen_without_published_method" if frozen else "isolated"),
                    "Learned in an excluded context")
        else:
            rows = [r for r in self.history if r[0] == command]
            require(trace["sources"] == [r[1] for r in rows] and trace["gap"] in ("start", "history_boundary", "unaligned"),
                    "Not the complete confirmed prefix")
            require(trace["reason"] == ("need_repetition" if len(rows) < 2 else "observational"),
                    "Changed repeated observation requirement")
            if len(rows) >= 2:
                lengths = {len(r[-1]) for r in rows}
                end_count = lengths.pop() if len(lengths) == 1 else None
                for task, index, count in zip(trace["tasks"], range(end_count) if end_count else [None],
                                              trace["reads"], strict=True):
                    rules = learn(task, rows, index)
                    relation, reads = interpret(frame, rules, index)
                    require(count == reads, "Wrong pre-action reads")
                    relations.append(relation)
            else:
                require("tasks" not in trace, "Unwarranted training rows")
        require(canonical(contract["relations"]) == canonical(relations) and contract["end_count"] == end_count,
                "Mismatch on pre-action prediction")
        return command, relations, end_count

    def verify(self, session, decision, check, event, previous, response):
        key = "action_effect_task"
        version = session.get(key + "_version", 0)
        require(type(version) is int and version in (0, 1)
                and (key in check) == (key in decision) == bool(version), "Wrong action effect protocol")
        if not version:
            return
        contract, judgment = decision[key], check[key]
        from scripts import v22_effect_completion as completion
        base = completion.baseline(contract)
        command, relations, end = self.prepare(base, previous, event["action"], session["frozen"])
        prior = previous[1]
        frame, frames = prior["frame"][-1], response["frame"]
        experiment = decision.get("search_experiment")
        if "completion" in contract or experiment and "placements" in experiment:
            import numpy as np
            require(not session["frozen"] and experiment, "unbound final application")
            protocol = self.completion_protocol(experiment)
            completion.verify_order(decision, experiment, np.asarray(frame, dtype=np.uint8), self.effect_grants, protocol)
        if "completion" in contract:
            outcome, changes = completion.grade_use(decision, experiment, check["search_experiment"],
                                                     prior, response, event)
        else:
            outcome, changes = grade(frame, relations, frames, receipt_boundary(event, prior, response),
                                     end, command[0] == 7)
            outcome.update(seal=contract["seal"], event=event["event_id"])
        require(canonical(outcome) == canonical(judgment), "Incorrect effect settlement for " + event["event_id"])
        if experiment and (experiment.get("placements") or {}).get("version", 0) >= 5:
            completion.remember(self.effect_grants, experiment, check["search_experiment"])
        if "completion" in outcome:
            use = outcome["completion"]
            self.counts["terminal_application"] += 1
            self.counts["terminal_"+use["status"]] += 1
            if use.get("image") is not None:
                image = use["image"]
                require(image["added"] == outcome["verdicts"][0]["committed"],
                        "Protected positions counted as new writes")
                self.counts["terminal_protected"] += image["protected"]
                self.counts["terminal_protection_errors"] += image["held"]
                self.counts["terminal_external_errors"] += image["external"]
                self.counts["terminal_whole_net"] += image["net"]
            if use["delta"] is not None:
                self.counts["terminal_added"] += outcome["verdicts"][0]["committed"]
                for k, net in use["delta"].items():
                    if net is not None:
                        self.counts["terminal_vs_"+k] += net
        if continuous_history(event, prior, response):
            self.history.append((command, dict(event_id=event["event_id"], before_id=event["before_ref"]), frame, frames))
        else:
            self.reset()
        self.counts["actions"] += 1
        self.counts["end_" + outcome["end_status"]] += 1
        self.counts["no_claim"] += not any(v["committed"] for v in outcome["verdicts"])
        if command[0] == 7:
            self.counts["isolated"] += 1
            return
        label = f"ACTION{command[0]}" + (":%d:%d" % command[1:] if command[0] == 6 else "")
        counts = self.by_command[label]
        counts["confirmed"] += 1
        counts["reencounter"] += len(contract["trace"].get("sources", [])) > 0
        # Count each public phase once, including the phases with no forecast.
        scored = set()
        for v in outcome["verdicts"]:
            counts[v["status"]] += 1
            i = v["phase"]["index"]
            i = len(changes) - 1 if i is None else i
            if v["score"] is None:
                continue
            require(i not in scored, "Counted the final indexed phase twice")
            scored.add(i)
            score = v["score"]
            counts["committed"] += v["committed"]
            for k in ("predicted", "correct", "correct_holds"):
                counts[k] += score[k]
            for k in ("missing", "wrong", "extra", "outside"):
                counts[k] += len(score[k])
        for i, d in enumerate(changes):
            if d is None:
                counts["unaligned_phases"] += 1
                continue
            counts["eligible"] += len(frame) * len(frame[0])
            counts["changed"] += len(d)
            if i not in scored:
                counts["outside"] += len(d)

    def report(self):
        all_rows = self.counts.copy()
        for c in self.by_command.values():
            all_rows.update(c)
        require(all_rows["changed"] == sum(all_rows[k] for k in ("correct", "wrong", "missing", "outside"))
                and all_rows["predicted"] == sum(all_rows[k] for k in ("correct", "wrong", "extra")),
                "Lost or duplicated a change")
        return dict(total=dict(all_rows), commands=dict(self.by_command))
