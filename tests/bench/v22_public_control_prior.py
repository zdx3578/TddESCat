"""Read only the issuing archive's own wires, with exact labels and linked prefixes."""
from collections import deque
import gzip
import json
import re

from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from scripts.v22_receipts import observation
from tests.bench.v22_dispatch_probes import branch_key


def filename(folder, key):
    require(re.fullmatch("[0-9a-f]{64}", key), "invalid receipt id")
    return folder/(key+".jsonl.gz")


def consumer(game, prefix, action, first, caller):
    return branch_key(game, digest([prefix, action, first]), caller)


def last(wire):
    """Only to locate the next action. read_arm later authenticates every request."""
    path, stamp, proof = wire
    require(proof["status"] == "aligned" and proof["sha256"] == file_digest(path), "unusable first receipt")
    with gzip.open(path, "rb") as stream:
        request, answer, _, _ = deque(stream, maxlen=4)
    data = observation(json.loads(json.loads(answer)["body"]))
    require(json.loads(request)["seal"] == stamp and digest(data) == proof["receipt"], "unbound later action")
    return data


def openings(folder, draft, result):
    require(not draft["original_credit"], "archived receipt claimed control")
    for arm, proof in zip(draft["arms"], result["proofs"], strict=True):
        key = arm["key"]
        require(key == branch_key(arm["game"], arm["prefix"], arm["action"]), "wrong address")
        if not arm["prior"]:
            yield key, (filename(folder, key), result["seal"], proof)


def callers(folder, draft, result, known):
    require(draft["authority"] == "diagnostic_only", "wrong preparation scope")
    for arm, receipt in zip(draft["series"], result["evidence"], strict=True):
        require(arm["key"] == receipt["key"], "different preparation")
        if arm["prior"] or not receipt["second"]:
            continue
        key = branch_key(arm["game"], arm["prefix"], arm["command"])
        if key not in known:
            continue
        require(known[key][2] == arm["evidence"], "counterpart of different preparation")
        ref = consumer(arm["game"], arm["prefix"], arm["command"], last(known[key]), arm["caller"])
        yield ref, (filename(folder, arm["key"]), result["seal"], receipt["second"])


def continuations(folder, draft, result, known):
    require(not draft["controls"] and not draft["original_credit"], "wrong continuation scope")
    for case, pair in zip(draft["jobs"], result["pairs"], strict=True):
        game, origin = case["game"], case["question"]["prefix"]
        require(case["step"] == pair["step"] and pair["game"] == game, "unrelated continuation")
        for side in ("selected", "alternative"):
            receipt = pair[side]
            command = receipt["opening"]
            first = known.get(branch_key(game, origin, command))
            if not first or receipt["status"] != "complete":
                continue
            require(first[2] == receipt["proof"], "changed physical opening")
            prior = digest([origin, command, last(first)])
            for i, visit in enumerate(receipt["trace"], 1):
                key = digest([game, origin, side, i])
                path = folder/(key+".json")
                require(file_digest(path) == visit["forecast"] and read(path)["source"] == result["seal"],
                        "different prior reading")
                wire = filename(folder, key), visit["forecast"], visit["certificate"]
                yield branch_key(game, prior, visit["action"]), wire
                prior = digest([prior, visit["action"], last(wire)])


def archived(folder, draft, result, known):
    if draft.get("authority") == "dispatch_probe":
        return openings(folder, draft, result)
    if draft.get("rule") == "all_direct_preparations_same_caller_if_legal":
        return callers(folder, draft, result, known)
    if draft.get("rule") == "first_paid_same_members_else_same_command_else_none":
        return continuations(folder, draft, result, known)
    raise ValueError("unsupported legacy schedule")
