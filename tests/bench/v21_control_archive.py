"""Bind each signed choice to its original opportunity, including unused and isolated commands."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from tests.bench.v21_control_protocol import (
    RESET, Forecast, Receipt, canonical, checked_edits, documents, eligible, legal, require,
    target_hits, validate_reply,
)


@dataclass(frozen=True)
class Frame:
    command: tuple
    reply: Receipt
    chain: str
    ordinary: int
    isolated: int


@dataclass(frozen=True)
class Proposal:
    selected: tuple | None
    reason: str
    forecasts: dict
    changed_target: bool


@dataclass(frozen=True)
class Opportunity:
    capture: str
    step: int
    index: int
    before: Receipt
    action: tuple
    baseline: tuple
    commands: tuple
    target: tuple
    held: int
    local: int
    first: int
    old: Forecast
    receipt: Receipt
    rival: Receipt | None

    @property
    def comparable(self):
        return bool(self.target and eligible(self.before, self.action, self.receipt) and
                    eligible(self.before, self.baseline, self.rival))

    def bind(self, row):
        require(row["capture"] == self.capture and type(row["step"]) is int and row["step"] == self.step,
                "wrong opportunity")
        require(row["input"] == sha256(self.before.image).hexdigest(), "wrong input frame")
        require(legal(row["action"], self.before) == self.action and
                legal(row["baseline"], self.before) == self.baseline, "moved old action or baseline")
        require(tuple(legal(c, self.before) for c in row["commands"]) == self.commands,
                "changed original candidates")
        require(checked_edits(row["target"], self.before) == self.target, "changed original target")
        require(isinstance(row["reason"], str) and row["reason"].strip(), "missing proposal reason")
        selected = None if row["selected"] is None else legal(row["selected"], self.before)
        if selected is not None:
            require(selected in self.commands and selected[0] != 7, "invalid selected command")
        changed = checked_edits(row.get("selected_target", row["target"]), self.before) != self.target
        fields = row["forecasts"]
        require(isinstance(fields, list), "missing candidate list")
        if not self.target:
            require(not fields and selected is None, "unregistered new proposal")
            return Proposal(None, row["reason"], {}, changed)
        require(tuple(legal(p["command"], self.before) for p in fields) == self.commands,
                "missing, reordered or duplicate forecast")
        sources = {str(i) for i in range(self.first, self.step)}
        predictions = {c: Forecast.parse(p, self.before, sources)
                       for c, p in zip(self.commands, fields, strict=True)}
        return Proposal(selected, row["reason"], predictions, changed)

    def branches(self, signed, mode):
        """Only aliases at the very same opportunity share a physical session."""
        require(mode in ("selected", "replay-all"), "unregistered branch mode")
        if not self.target:
            return {}
        known = (("old", self.action), ("baseline", self.baseline), ("new", signed.selected))
        branches = {}
        for command in self.commands:
            if command[0] == 7:
                continue
            roles = [name for name, bound in known if bound == command]
            if roles or mode == "replay-all":
                branches[command] = roles or ["alternative"]
        require(any("old" in roles for roles in branches.values()) and
                any("baseline" in roles for roles in branches.values()), "missing archived arm")
        return branches


def baseline_receipt(records, step, index, before, action, baseline, target, old):
    signed = next(records)
    reply = next(records)
    require(signed["kind"] == "commit" and reply["kind"] == "intervention" and
            signed["time_ns"] < reply["time_ns"], "missing archived intervention commitment")
    for row in (signed, reply):
        require(row["step"] == step and tuple(row["action"]) == action and tuple(row["baseline"]) == baseline
                and row["target_count"] == len(target), "wrong intervention")
    require(reply["prefix_receipts"] == index and checked_edits(signed["targets"], before) == target,
            "old control prefix or goal mismatch")
    rival = Receipt.archived(dict(reply["header"], frame=reply["frame"]), baseline, before)
    validate_reply(rival, baseline)
    hits = []
    for c, end, key in ((action, old, "selected_hits"), (baseline, rival, "baseline_hits")):
        n = len(target_hits(target, end)) if eligible(before, c, end) else None
        require(reply[key] == n, "wrong archived target hits")
        hits.append(n)
    status = "boundary"
    if None not in hits:
        status = {(True, True): "both", (False, True): "baseline_only",
                  (True, False): "selected_only", (False, False): "neither"}[tuple(n == len(target) for n in hits)]
    require(reply["status"] == status, "wrong intervention result")
    return rival


def dispatch(capture, number, index, prior, state, value, first, paired):
    route = value["route"]
    action = legal(value["action"], prior)
    baseline = legal(route["baseline"], prior)
    commands = tuple(legal(c, prior) for c in route["commands"])
    require(action in commands and baseline in commands and len(set(commands)) == len(commands),
            "missing or duplicated historical candidate")
    target = checked_edits(route["target"], prior)
    require(bool(target) == route["changed"] == (action != baseline), "old target drift")
    forecast = value["forecast"]
    require(tuple(forecast["command"]) == action, "unbound old forecast")
    edits = frozenset(checked_edits((e for e in forecast["edits"] if e[0] == 0), prior))
    require(set(target) <= edits and len(edits) == forecast["predicted"], "old goal outside commitment")
    status = "write" if edits else "hold" if forecast["expects_empty"] else "unknown"
    prediction = Forecast(status, edits, frozenset())
    rival = None
    if target:
        require(action[0] != 7 and baseline[0] != 7, "isolated control")
        rival = baseline_receipt(paired, number, index, prior, action, baseline, target, state)
    return Opportunity(capture, number, index, prior, action, baseline, commands, target,
                       route["unchanged_targets"], route["local_unchanged_targets"], first,
                       prediction, state, rival)


def load_game(joint, name, budget):
    path = name + ".jsonl.gz"
    paired = documents(joint / "paired" / path)
    opening = next(paired)
    prior_match = next(paired)
    require(opening["kind"] == "start" and opening["game"] == name and prior_match["kind"] == "selected"
            and prior_match["mismatch"] is None, "no archived comparison")
    frames, opportunities = [], []
    prior = None
    chain = bytes()
    first = ordinary = isolated = 0
    stream = documents(joint / "live" / path)
    for issue in stream:
        if issue["kind"] == "window":
            continue
        n = len(opportunities)
        opening_now = prior is None or prior.state[0] == "GAME_OVER"
        command = RESET if opening_now else legal(issue["value"]["action"], prior)
        if not opening_now:
            n += 1
        require(issue["kind"] == ("reset" if opening_now else "dispatch") and issue["number"] == n,
                "crossed issue")
        raw = next(stream)
        done = next(stream)
        require(raw["kind"] == "receipt" and done["kind"] == "settlement" and
                n == raw["number"] == done["number"] and issue["time_ns"] < raw["time_ns"], "crossed receipt")
        reply = Receipt.archived(raw["value"], command, prior)
        validate_reply(reply, command)
        if not opening_now:
            require(bool(done["value"]["continuous"]) == eligible(prior, command, reply), "bad old boundary")
            opportunities.append(dispatch(name, n, len(frames), prior, reply, issue["value"], first, paired))
        if prior is None or prior.state[1] != reply.state[1]:
            first = n
        chain = sha256(chain + canonical(command) + reply.fingerprint()).digest()
        ordinary += 1 <= command[0] <= 6
        isolated += command[0] == 7
        frames.append(Frame(command, reply, chain.hex(), ordinary, isolated))
        prior = reply
    require(len(opportunities) == budget and len(frames) == prior_match["matched"] == prior_match["expected"]
            and next(paired, None) is None and sum(bool(o.target) for o in opportunities) == opening["count"],
            "missing archived opportunity")
    return frames, opportunities


def planned_cost(frames, item, count):
    previous = frames[item.index - 1]
    return Counter(sessions=count, prefix_receipts=count * item.index,
                   ordinary=count * (previous.ordinary + 1), isolated=count * previous.isolated,
                   resets=count * (item.index - previous.ordinary - previous.isolated),
                   interventions=count)
