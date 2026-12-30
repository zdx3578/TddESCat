"""Rebuild the signed public transaction from original evidence, without GAP or planner calls."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import read_public_file
from scripts.v21_action_category import ACTION_OPERATIONS, ACTION_PROTOCOL
from scripts.v22_operational import digest, require


def revision_sources(decision, *, expected=None):
    """Bind co-served repair motives separately from transition ownership."""
    primary = (decision.get("public_relation_task") or {}).get("intent")
    served = decision.get("task_arbitration", {}).get("served", ())
    rows, seen = [], set()
    for c in decision.get("question_contracts", ()):
        marked = "revision_input" in c
        needs = (c.get("source") == "relation" and c.get("reason") == "revise_failed_trace"
                 and primary != "revise_failed_trace")
        if expected is not None:
            require(marked == (expected and needs), "missing or unsolicited repair source")
        if not marked:
            continue
        subject, source, question = c.get("subject"), c["revision_input"], c.get("question")
        require(needs and question in served and question not in seen and c.get("queries") == []
                and c.get("model") is None and isinstance(subject, list) and len(subject) == 5
                and subject[0] == c["reason"] and subject[2:4] == [[], []]
                and c.get("before_ref") == decision.get("before_ref") and c.get("action") == decision.get("action")
                and isinstance(source, str) and source and source != c["before_ref"]
                and isinstance(subject[4], dict) and subject[4].get("event") == source
                and subject[4].get("attribution") == "unresolved", "detached companion repair")
        seen.add(question)
        rows.append((question, source))
    return rows


def rights(decision):
    """Recover every witness in issuer order, including unchosen ranked grants."""
    witnesses = []
    if "member_observer" in decision:
        records = decision["member_observer"]["methods"]
        witnesses.append(dict(kind=1, scope=None, version=digest(records), count=0))
    arb = decision["task_arbitration"]
    considered = set(arb.get("ranking_ready", arb.get("ready", ()))) | set(arb.get("served", ()))
    pairs = set()
    for proposal in arb.get("candidates", ()):
        if not proposal["ready"] or proposal["question"] not in considered:
            continue
        use = proposal.get("control_use")
        if use and use["mode"] == "adopt":
            pairs.add((use["scope"], use["grant"]))
        recheck = proposal.get("control_recheck")
        if recheck:
            pairs.add((recheck["scope"], recheck["grant"]))
    witnesses.extend(dict(kind=2, scope=s, version=g, count=0) for s, g in sorted(pairs))
    proof = (decision.get("adjacent_effect") or {}).get("operational")
    if proof:
        scope = proof["scope"]
        version = digest([scope["events"], scope["roots"]])
        require(scope["version"] == version, "incorrect response scope")
        witnesses.append(dict(kind=3, scope=None, version=version, count=proof["stamp"]["trials"]))
    transfer = (decision.get("adjacent_effect") or {}).get("transport") or {}
    if transfer.get("version") == 2:
        version = digest([transfer["active"], transfer["archived"]])
        witnesses.append(dict(kind=4, scope=None, version=version, count=0))
    generated = decision.get("generated_route")
    if generated is not None:
        reads = generated["reads"]
        require(reads == sorted(set(reads)) and generated["scope"] == digest(reads),
                "incorrect generated source scope")
        if reads:
            witnesses.append(dict(kind=5, scope=None, version=generated["scope"], count=0))
    for question, source in revision_sources(decision):
        version = digest(["revision_input", question, source])
        witnesses.append(dict(kind=5, scope=None, version=version, count=0))
    return witnesses


class AuthorityAudit:
    def __init__(self, public):
        self.public = Path(public)
        session = self.read("learning", "session")
        contract = session.get("native_action_category") or {}
        previous = "unified_search_version" not in session and contract.get("protocol") == 23
        version, operations = (23, ACTION_OPERATIONS[:76]) if previous else (ACTION_PROTOCOL, ACTION_OPERATIONS)
        require(contract.get("protocol") == version and contract.get("operations") == operations and
                "authority" in ACTION_OPERATIONS and session.get("frozen") is False,
                "undeclared native command authority")
        self.previous = None
        self.sent = self.ordinary = self.sequence = 0
        self.session = None
        self.opened = set()
        self.totals = Counter()

    def read(self, folder, key):
        return json.loads(read_public_file(self.public, Path(folder)/(str(key)+".json"))[0])

    def screening(self, slot):
        raw = read_public_file(self.public, Path("learning/authority/screened")/(slot+".json"))[0]
        return json.loads(raw), sha256(raw).hexdigest()

    def check_screening(self, issue, decision):
        prior = decision.get("withdrawn_before_dispatch", ()) if decision else ()
        if not prior:
            require("screened" not in issue, "unbound preliminary screening")
            return
        slot = issue["slot"]
        grants, address = self.screening(slot)
        require(issue.get("screened") == address and grants["version"] == 1
                and grants["slot"] == slot and len(grants["grants"]) == len(prior),
                "missing or changed screened grants")
        seen = set()
        authorized = {(r["scope"], r["version"]) for r in issue["witnesses"] if r["kind"] == 2}
        for g, bound in zip(grants["grants"], prior, strict=True):
            key = g["scope"], g["grant"]
            boot = self.read("learning/authority/sessions", g["session"])
            require(g["before"] == issue["before"] and g["grant"] != g["current"]
                    and bound == dict(before=g["before"], scope=g["scope"], grant=g["grant"])
                    and boot["session"] == g["session"] and boot["version"] == 1
                    and boot["sequence"] < g["sequence"] and boot["reply"][1] <= int(slot[1:])
                    and (g["session"] != issue["session"] or g["sequence"] < issue["freeze"])
                    and key not in seen and key not in authorized, "reused or unbound rejected grant")
            seen.add(key)
        self.totals["screened"] += len(seen)

    def check(self, event, decision, prior):
        action, slot, seq = event["action"], event["command_ref"], event["sequence"]
        code = [action["id"], action.get("x", -1), action.get("y", -1)]
        require(slot == f"c{seq:09d}" and event["completion"] == "confirmed", "wrong receipt identity")
        if self.previous is None:
            require(code == [0, -1, -1] and event["before_ref"] is None and decision is None and prior is None,
                    "missing initial RESET")
            self.previous = event
            self.sent = 1
            return
        require(seq > self.previous["sequence"] and event["before_ref"] == self.previous["event_id"],
                "detached authorization prefix")
        c = self.read("commands", slot)
        seal = c.get("dispatch", {})
        issue = self.read("learning/authority/issued", slot)
        session = issue["session"]
        if self.session != session:
            require(type(session) is int and session > 0 and session not in self.opened,
                    "re-entered a stale authority session")
            boot = self.read("learning/authority/sessions", session)
            require(boot["version"] == 1 and boot["session"] == session and
                    boot["reply"] == [1, seq, self.sent, self.ordinary] and
                    boot["before"] == event["before_ref"] and boot["prior"] == self.previous["response_blob"] and
                    0 <= boot["withdrawals"] <= issue["revision"], "different restored prefix")
            self.sequence = boot["sequence"]
            self.opened.add(session)
            self.session = session
        require(c["completion"] == "confirmed" and c["event_id"] == event["event_id"] and
                c["sequence"] == seq and c["command_id"] == slot and c["before_ref"] == event["before_ref"] and
                c["response_blob"] == event["response_blob"] and
                c["request_sha256"] == event["request_sha256"] == sha256(c["request_body"].encode()).hexdigest() and
                issue["slot"] == slot and issue["request"] == c["request_sha256"] and
                issue["version"] == 1 and issue["before"] == event["before_ref"] and
                issue["before_response"] == self.previous["response_blob"] and
                issue["command"] == code and type(issue["remaining"]) is int and issue["remaining"] > 0 and
                0 < self.sequence < issue["freeze"] < issue["review"] < issue["issue"],
                "invalid native issuance")
        if code[0] == 0:
            require(decision is None and c["kind"] == "reset" and c["path"] == "/api/cmd/RESET" and
                    not seal and issue["decision_sha256"] is None and issue["prediction_sha256"] is None and
                    not issue["witnesses"] and issue["revision"] == 0, "reset inherited action authority")
        else:
            request = json.loads(c["request_body"])
            require(c["kind"] == "action" and c["path"] == "/api/cmd/ACTION"+str(code[0]) and
                    request.get("x", -1) == code[1] and request.get("y", -1) == code[2] and
                    code[0] in prior["available_actions"] and decision["action"] == action and
                    decision["command_id"] == slot and decision["before_ref"] == event["before_ref"] and
                    seal == event["dispatch"] and seal["before_response"] == self.previous["response_blob"] and
                    seal["decision_sha256"] == issue["decision_sha256"] and
                    seal["prediction_sha256"] == issue["prediction_sha256"] == read_public_file(
                        self.public, Path("predictions")/(slot+".json"), digest=True)[0] and
                    issue["witnesses"] == rights(decision) and
                    issue["revision"] == len(decision.get("unsent_revisions", ())) and
                    issue["remaining"] == decision["task_arbitration"].get("remaining_actions", issue["remaining"]),
                    "permission detached from original decision or forecast")
            self.ordinary += 1
        self.check_screening(issue, decision)
        self.sent += 1
        closed = self.read("learning/authority/closed", slot)
        require(closed["version"] == 1 and closed["slot"] == slot and
                closed["event"] == event["event_id"] and closed["response"] == event["response_blob"] and
                closed["reply"] == [1, seq+1, self.sent, self.ordinary], "misattributed native receipt")
        if "issued" in closed:
            recovery = self.read("learning/authority/sessions", closed["session"])
            require(closed["issued"] == session and closed["session"] not in self.opened and
                    recovery["version"] == 1 and recovery["session"] == closed["session"] and
                    recovery["before"] == closed["event"] and recovery["prior"] == closed["response"] and
                    recovery["sequence"] == closed["sequence"] > 0 and recovery["reply"] == closed["reply"],
                    "invalid recovery of confirmed tail")
            self.totals["recovered"] += 1
            self.sequence = issue["issue"]
        else:
            require(closed["session"] == session and closed["sequence"] > issue["issue"],
                    "misordered native closure")
            self.sequence = closed["sequence"]
        self.totals.update(confirmed=1, actions=int(code[0] != 0), resets=int(code[0] == 0),
                           checks=len(issue["witnesses"]), withdrawn=issue["revision"])
        self.previous = event

    def summary(self):
        return dict(self.totals, sessions=len(self.opened))
