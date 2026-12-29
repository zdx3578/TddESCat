"""Seal one generated method, then offer only the pure rule to fresh histories."""
from copy import deepcopy
import gzip
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from scripts.v22_revision_binding import learn
from tests.bench.v22_ordered_panel import Trial, data
from tests.bench.v22_ordered_reaudit import inventory
from tests.bench.v22_unpaid_questions import ARCHIVE, PANEL


ORIGIN = "ar25-e3c63847"
PARENT = "knowledge-source/d8e4cb812faf307d42188039a3c9a201da17c007d98d0f739f9a2c8c56a13cde"
CHOSEN = ["ka59-9f096b4a", "tr87-cd924810", "m0r0-dadda488", "lf52-271a04aa"]


def schedule(step, game, previous, available):
    options = sorted(set(available).intersection(range(1, 6)))
    waiting = [n for n in options if not previous or n != previous[0]]
    if not waiting:
        return
    return min(([n, -1, -1] for n in waiting), key=lambda command: digest([PARENT, game, step, command]))


def select(source, panel):
    from hashlib import sha256
    data = inventory(source, panel)
    require(file_digest(source/"summary.json") == ARCHIVE and file_digest(panel/"report.json") == PANEL,
            "changed designated archive")
    eligible = []
    for game in data["games"]:
        if game == ORIGIN:
            continue
        with gzip.open(source/(game+".json.gz")) as stream:
            options = json.load(stream)[0]["response"]["available_actions"]
        if len(set(options).intersection(range(1, 6))) >= 2:
            eligible.append(game)
    chosen = sorted(eligible, key=lambda g: sha256((PARENT+"/"+g).encode()).hexdigest())[:4]
    require(chosen == CHOSEN, "tampered cohort")
    return chosen


def reconstitute(submit, source, panel):
    machine = Trial(submit, set())
    target = None
    events = {}
    trail = []
    with gzip.open(source/(ORIGIN+".json.gz")) as contents, gzip.open(panel/(ORIGIN+".jsonl.gz")) as trace:
        for r in json.load(contents):
            seq, event, command = r["sequence"], r["event"], r["command"]
            require(seq <= 20, "examined later source observation")
            events[event] = seq
            if not command[0]:
                machine.start(seq, event, data(ORIGIN, "sealed", r["response"]))
                continue
            issued = machine.issue(seq, command)
            require(issued == json.loads(next(trace))["issue"], "changed sealed teacher preissue")
            settled = machine.pay(event, r["group"], data(ORIGIN, "sealed", r["response"]))
            require(settled == json.loads(next(trace))["closed"], "changed teaching payment")
            trail.append([event, issued["plan"]["seal"], digest(settled)])
            if seq == 20:
                target, = [p for p in settled["paid"]["publications"] if p["id"] == PARENT]
                break
    require(target and len(trail) == 18 and target["status"] == "published", "late or missing source")
    root = deepcopy(machine.state.live.library.methods[PARENT])
    proof, = root["proofs"]
    a, b = proof["examples"]
    require(root["parent"] is None and root["generation"] == 1 and proof["at"] == 41 and
            {a["purpose"], b["purpose"]} == {"aggregate", "terminal"} and
            set(a["verified_roots"]).isdisjoint(b["verified_roots"]) and
            learn(a, b) == root["discovery"] == target["discovery"], "unpaid or nonportable rule")
    frozen = submit(dict(op="seal", method=PARENT))
    require(frozen["method"] == PARENT and frozen["claim"] == target["claim"] and
            frozen["definition"] == target["definition"] and frozen["evidence"] == sorted(proof["roots"]) and
            frozen["discovery"] == root["discovery"], "different extraction")
    # Only proof terms enter the blank library. In particular the old reader's
    # dictionary, dispatch record and active members are absent.
    fields = ("scope", "purpose", "proven_at", "verified_roots", "verified_event", "rows",
              "target", "query", "actual", "ports", "failure")
    proof["examples"] = tuple({key: e[key] for key in fields} for e in (a, b))
    machine.close()
    return dict(identity=frozen, sources=trail, source=ORIGIN, through=20, registered=PARENT,
                teachers=[dict(purpose=t["purpose"], scope=t["scope"], event=t["verified_event"],
                               at=t["proven_at"]//2, roots=t["verified_roots"], rows=t["rows"], target=t["target"],
                               query=t["query"], verdict=t["actual"], ports=t["ports"]) for t in (a, b)]), root, {
                                   key: events[key] for key in proof["roots"]}



def plant(ledger, root):
    """Only the checked declaration crosses the boundary, before the first issue."""
    require(not ledger.active and not ledger.library.methods and ledger.previous is None and
            ledger.sequence == -1 and not ledger.library.pending and not ledger.library.delayed.gaps
            and not ledger.library.delayed.history, "already populated")
    require(root["parent"] is None and root["generation"] == 1 and len(root["proofs"]) == 1
            and root["proofs"][0]["at"] == 41 and root["proofs"][0]["roots"], "unbound source")
    ledger.library.methods[PARENT] = deepcopy(root)
