"""Reconstruct each public control decision from bytes, independent of the live guard."""

from collections import Counter
from hashlib import sha256

from tests.bench import v21_competing_grade as prior
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_control_cap_score import read_state, uniform
from tests.bench.v21_unseen_protocol import require


def exchanges(cells, excluded, width, before, after, real, nominal):
    """Rebuild reverse exchanges in the residual pixel set using row-major offsets."""
    changes = {}
    for p, (x, y) in enumerate(zip(before, after, strict=True)):
        if p not in excluded and x != y:
            changes.setdefault((x, y), set()).add(p)
    used = set()
    answer = []
    for domain, source, target in zip(cells, real, nominal, strict=True):
        if source == target:
            continue
        points = changes.get((source, target), set())
        origin = min(domain)
        candidates = []
        for anchor in points:
            # No wrap from the end of one row to the start of the next.
            delta = anchor % width-origin % width
            if any(not 0 <= v % width+delta < width for v in domain):
                continue
            values = [anchor+v-origin for v in domain]
            if points.issuperset(values):
                candidates.append(values)
        if len(candidates) != 1 or used.intersection(candidates[0]):
            return []
        answer.append(candidates[0])
        used.update(candidates[0])
    return answer


class Commands:
    """The independent ledger consumes one command, then the exact preceding decision record."""

    def __init__(self, job, model, tables, ledger):
        self.job, self.model, self.tables, self.ledger = job, model, tables, ledger
        self.cells, self.refs, self.question = prior.context(model)
        self.color = self.question["color"]
        self.zone = {p for group in self.cells for p in group}
        self.excluded = self.zone | {p for _, mask, _ in self.refs for p in mask}
        self.width = model["extent"][1]
        self.node = model["selected"]
        self.probes = 0
        self.tail = 0
        self.added = []
        self.inventory = None
        self.traversed = []
        self.windows = []
        self.decisions = []
        self.stop = None

    def __len__(self):
        return self.job["budget"]

    def __getitem__(self, item):
        return self.traversed[item]

    def mask(self, frame):
        return {p for p, x in enumerate(frame) if x == self.color and p not in self.zone}

    def initialize(self, sample):
        self.last = sample.frames[-1]
        require(sha256(self.last).hexdigest() == self.model["reference"], "different initial pixels")
        self.ambient = self.mask(self.last)
        initial = read_state(self.last, self.cells, self.refs, self.question)
        require(None not in initial["colours"] and initial["occupied"] == self.question["start"]
                and initial["present"] == self.question["targets"], "incorrect projected start")
        self.trace = [[initial]]

    def balanced(self, frame, values):
        if not self.added:
            return None
        inventory = values+[uniform([frame[p] for p in group]) for group in self.added]
        return None not in inventory and Counter(inventory) == self.inventory

    def score(self, frame, prediction, number, phase):
        state = read_state(frame, self.cells, self.refs, self.question)
        errors = [p for group, value in zip(self.cells, prediction["values"], strict=True)
                  for p in group if frame[p] != value]
        known = prediction["side"] != "unknown"
        row = dict(step=len(self.traversed), window=number, phase=phase, member=len(errors),
                   first_pixel=min(errors) if errors else None,
                   occupied=state["occupied"] == prediction["occupied"],
                   references=state["present"] == self.question["targets"],
                   known=known, screen=known and sha256(frame).hexdigest() == prediction["screen"],
                   common=prediction["common"], certain=prediction["certain"], covered=state["covered"],
                   uniform=None not in state["colours"], exterior=self.mask(frame) == self.ambient,
                   balanced=self.balanced(frame, state["colours"]))
        self.windows.append(row)
        return state, row

    def choose(self, frame, states, rows):
        here = self.node
        reading = states[-1]
        values, pose = reading["colours"], reading["occupied"]
        detail = rows[-1]
        detail["guard"] = "matched" if prior.follow(here, reading, self.question) is not None else "mismatch"
        if any(not r["uniform"] or not r["exterior"] or not r["references"]
               or state["occupied"] != pose for state, r in zip(states, rows, strict=True)):
            return None, None, "scope"
        proof = self.tables[stamp(here)]
        branches = here["children"]
        candidates = [j for j, x in enumerate(branches) if x["reading"]["occupied"] == pose]
        for member in proof["minimal"][0]:
            candidates = [j for j in candidates if branches[j]["reading"]["values"][member-1] == values[member-1]]
        compatible = [j for j in candidates if all(
            branches[j]["reading"]["values"][i-1] == values[i-1] for i in proof["varied"])]
        if len(compatible) != 1:
            return None, None, "incompatible"
        j = compatible[0]
        quotient = set(proof["classes"][k] for k in candidates)
        labels = set(proof["labels"][k] for k in candidates)
        require(len(quotient) == 1 and labels == {proof["factor"][proof["classes"][j]-1]},
                "ambiguous licensed control")
        future = branches[j]["next"]
        signed = branches[j]["reading"]["values"]
        errors = [i for i, (a, b) in enumerate(zip(signed, values, strict=True), 1) if a != b]
        detail.update(row=j+1, quotient=proof["classes"][j], control=proof["labels"][j],
                      possible=len(candidates), retained_roles=len(proof["minimal"][0]),
                      incompatible_members=errors, live=proof["required"][j])
        if not errors:
            return future, j+1, "exact"
        if (not future.get("keys") or future["kind"] != "tail" or len(rows) != 1 or
                proof["required"][j] is None or set(errors).intersection(proof["required"][j])):
            return None, j+1, "live_or_unresolved"
        self.added = exchanges(self.cells, self.excluded, self.width, self.last, frame, values, signed)
        if not self.added:
            return None, j+1, "no_unique_exchange"
        self.inventory = Counter(self.trace[-1][-1]["colours"] + [self.last[g[0]] for g in self.added])
        detail["balanced"] = self.balanced(frame, values)
        if not detail["balanced"]:
            return None, j+1, "inventory"
        return future, j+1, "outside_protected_support"

    def consume(self, sample, ended):
        require(list(sample.shape[1:]) == self.model["extent"], "changed frame shape")
        read = self.node["kind"] == "read"
        nominal = self.node["prediction"] if read else self.node["steps"][self.tail]
        frames = sample.frames[:1] if ended else sample.frames
        collected = [self.score(frame, nominal, j, "boundary_first" if ended else
                                "ordinary" if j == len(frames) else "intermediate")
                     for j, frame in enumerate(frames, 1)]
        states, rows = zip(*collected, strict=True)
        step = len(self.traversed)
        row = None
        if read:
            self.probes += 1
            nxt, row, reason = self.choose(frames[-1], states, rows)
            rows[-1]["eligibility"] = reason
            if nxt is None:
                self.stop = decision = "read_stop"
            elif nxt["kind"] == "unresolved":
                self.stop = decision = "no_suffix"
            else:
                self.node = nxt
                decision = "projected" if self.added else "matched"
        else:
            self.tail += 1
            valid = all(r["uniform"] and r["references"] and r["exterior"]
                        and r["balanced"] is not False and r["occupied"] for r in rows)
            if not valid:
                self.stop = decision = "trajectory_stop"
            else:
                decision = "trajectory"
        self.trace.append(states)
        self.last = frames[-1]
        event = dict(job=self.job["id"], step=step, decision=decision, row=row,
                     extensions=[[[p % self.width, p//self.width] for p in g] for g in self.added])
        if ended:
            for j in range(2, sample.shape[0]+1):
                self.windows.append(dict(step=step, window=j, phase="boundary_later"))
        else:
            self.ledger.next("decision", event)
            self.decisions.append(event)

    def __iter__(self):
        self.initialize(self.ledger.last)
        while not self.stop:
            if self.node["kind"] == "read":
                k = self.node["key"]
            elif self.tail < len(self.node["keys"]):
                k = self.node["keys"][self.tail]
            else:
                return
            self.traversed.append(self.model["bindings"][k-1])
            require(len(self.traversed) <= len(self), "exceeded conditional budget")
            yield self.traversed[-1]
            self.consume(self.ledger.last, False)

    def complete(self, session):
        replies = session["replies"]
        require(replies and len(replies) == len(self.traversed), "missing action in intervention")
        if session["stop"] != "horizon":
            self.consume(replies[-1], True)
        require(len(self.trace) == 1+len(replies), "unclassified receipt")
        finish = self.stop or ("completed" if self.node["kind"] == "tail" and
                               len(self.node["keys"]) == self.tail else "interrupted")
        hold = None
        if self.node.get("stable"):
            point = self.node["stable"]
            at = self.probes+point["at"]
            failed = max((j for j, states in enumerate(self.trace) if
                          any(point["site"] not in s["covered"] for s in states)), default=-1)
            hold = dict(site=point["site"], at=at, last_miss=failed,
                        verified=finish == "completed" and failed < at <= len(replies))
        progress = replies[-1].header["levels_completed"]-session["start"].header["levels_completed"]
        actual = dict(issued=len(replies), progress=progress, goal=self.trace[-1][-1]["reached"],
                      stop=session["stop"], probes=self.probes, finish=finish, hold=hold)
        return actual, self.windows, self.decisions
