"""Independent raw measurements of the preselected public diagnostic cases.

A previous receipt is admissible only on the same build, stage, full normalized
prefix and full command. Shared physical actions are identified before sending
another request. Each caller still presents its own frozen obligations.
"""
import gzip
import json

from scripts.v22_forks import capture_arm, file_digest, read, read_arm
from scripts.v22_operational import digest, require
from scripts.v22_route_scope import inverse, measure
from tests.bench.v22_dispatch_continuations import Session
from tests.bench.v22_dispatch_paths import comparison
from tests.bench.v22_dispatch_probes import branch_key, receipts
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_public_control_measure import branch, paired
from tests.bench.v22_public_control_prior import archived


def sequence(game, history):
    """Continue a previously authenticated history using only this branch's observations."""
    start = next((i for i in range(len(history)-1, -1, -1) if "prefix" in history[i]), 0)
    token = history[start].get("prefix", digest([game])) if history else digest([game])
    for step in history[start:]:
        token = digest([token, step["action"], step["response"]])
    return token


def actions(case):
    plan = case["plan"]
    require(plan["selected"] != plan["alternative"], "not an intervention")
    return {name: dict(action=plan[name], key=branch_key(case["game"], plan["prefix"], plan[name]))
            for name in ("selected", "alternative")}


def compatible(earlier, current):
    return all(earlier[k] == current[k] for k in ("manifest", "stage", "budget", "build"))


def resolve(existing, earlier, adopt):
    if existing:
        return "shared"
    if earlier:
        return "reused"
    require(not adopt, "would require a new physical request")
    return "new"


def first_usable(prior, first, expected, status):
    """A later mismatch cannot annul the first verified deadline."""
    return bool(first and status == "aligned" and continuous(prior, first)
                and (expected is None or expected == first))


def previous(folders, source):
    wires, seals = {}, []
    for folder in folders:
        folder = folder.resolve(strict=True)
        committed = read(folder/"commit.json")
        result = read(folder/"summary.json")
        origin = committed.get("source") or committed.get("population")
        require(compatible(origin, source) and result["seal"] == file_digest(folder/"commit.json"), "unrelated source")
        seals.append(dict(seal=result["seal"], summary=file_digest(folder/"summary.json")))
        if "wires" not in result:
            for key, binding in archived(folder, committed, result, wires):
                # Earlier releases retain priority. One physical address supplies at most one receipt.
                wires.setdefault(key, binding)
            continue
        require(committed["credit"] is False and result["credit"] is False, "not a diagnostic measurement")
        for key, record in result["wires"].items():
            if record["mode"] != "new":
                continue
            file = record["file"]
            require(file == record["id"]+".jsonl.gz" and "/" not in file and key not in wires,
                    "repeated or ambiguous source wire")
            raw = folder/file
            require(record["proof"]["sha256"] == file_digest(raw), "modified earlier SDK receipt")
            with gzip.open(raw, "rb") as stream:
                require(record["stamp"] == json.loads(next(stream))["seal"], "different receipt binding")
            wires[key] = raw, record["stamp"], record["proof"]
    return wires, seals


class Forks(Session):
    def __init__(self, target, seal, previous, base, *, adopt=False):
        super().__init__(target, seal, previous, base)
        self.adopt = adopt
        self.recorded = {}
        self.shared = {}
        self.attachments = []
        self.first = {}

    def receive(self, game, history, command, *, existing=None, stamp=None, key=None):
        require(file_digest(self.path/"commit.json") == self.seal, "changed schedule")
        address = sequence(game, history)
        physical = branch_key(game, address, command)
        if existing:
            require(existing["action"] == command and existing["key"] == physical, "different opening")
            key, stamp = physical, self.seal
        mode = resolve(physical in self.shared, physical in self.wires, self.adopt)
        path = self.path/(key+".jsonl.gz")
        if mode == "new":
            require(path.name not in self.files, "repeated output address")
            self.files.add(path.name)
            if self.base:
                capture_arm(self.base, game, history, command, path, stamp)
            seal, original = stamp, None
        else:
            path, seal, original = (self.shared if mode == "shared" else self.wires)[physical]
        proof, after = read_arm(game, history, command, path, seal)
        require(original is None or original == proof, "different archived receipt")
        self.attachments.append(dict(mode=mode, slot=key, physical=physical, claim=stamp))
        self.counts[mode] += 1
        if mode != "shared":
            receipts(self.seen, proof, len(history))
            self.shared[physical] = path, seal, proof
            self.recorded[physical] = dict(mode=mode, file=path.name, id=key, game=game,
                                           prefix=address, command=command, stamp=seal, proof=proof)
            self.counts[proof["status"]] += 1
            if mode == "new":
                self.counts["prefix_commands"] += proof["verified"]
        if existing:
            self.first[physical] = after
        return proof, after

    def inspect(self, case, stream):
        prep = case["category"] == "preparation"
        plan, scope = case["plan"], case["scope"]
        active = dict(case, arms=actions(case))
        rows, observed = {}, {}
        self.attachments.clear()
        self.first.clear()
        for side in ("selected", "alternative"):
            row = branch(self, active, stream, side) if prep else self.branch(active, stream, side)
            rows[side] = row
            first = self.first[active["arms"][side]["key"]]
            before = stream[case["index"]-1]["response"]
            expected = stream[case["index"]]["response"] if side == "selected" else None
            if first_usable(before, first, expected, row["proof"]["status"]):
                observed[side] = measure(scope, plan, before["frame"][-1], first["frame"], side)
        left, right = rows["selected"], rows["alternative"]
        delta = (paired if prep else comparison)(left, right)
        reach = inverse(plan, scope, observed) if len(observed) == 2 else None
        return dict(game=case["game"], step=case["step"], prefix=plan["prefix"], issue=case["signature"],
                    selected=left, alternative=right, delta=delta, initial=observed, reach=reach,
                    role=plan["kind"], use=case["history_use"], selection=case["selection"],
                    category=case["category"], wires=list(self.attachments))
