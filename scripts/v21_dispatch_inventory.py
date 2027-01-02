"""Rebuild the frozen audience and each confirmation's service and verdict rows."""

from collections import Counter
import math

from scripts.v14_effect_alternatives import source_group
from scripts.v21_scoped_claims import digest, receipt_root


def command(action):
    i = action["id"]
    if (type(i) is not int or i not in range(1, 8)
            or set(action) != ({"id", "x", "y"} if i == 6 else {"id"})
            or any(type(v) is not int or v < 0 or v >= 64 for v in action.values())):
        raise ValueError("Incomplete public command in service inventory")
    return i, action.get("x"), action.get("y")


def exclusion(p, blocked):
    for key, reason in (("control_refutation", "refuted_control"), ("preflight_gap", "missing_required_queries"),
                        ("control_request", "control_proof"), ("repair_request", "missing_repair")):
        if key in p:
            return reason
    if p["unit"] == "unscored":
        return "unscored_literal"
    if p["source"] == "circuit" and p["information"] <= 0:
        return "no_information"
    if p["question"] in blocked:
        return blocked[p["question"]]
    if "survey_gate" in p:
        return "failed_survey" if p["survey_gate"]["failed"] is not None else "missing_survey"
    raise ValueError("A blocked offer has no evidence")


def preparation_identity(proof, action):
    """Project a certified path or branch to its source-independent service question."""
    def key(bound):
        i, x, y = command(bound)
        return [i, x, y] if i == 6 else [i, -1, -1]

    goal = proof["question"]
    head = proof["action"] if "policy_sha256" in proof else proof["steps"][0]["action"]
    if command(head) != command(action):
        raise ValueError("Frontier preparation has a different command")
    omitted = goal["omission"]
    ports = None if omitted is None else [omitted["writer"], omitted["consumer"]]
    identity = ["observed_frontier_preparation", proof["source"], key(action),
                [goal["target"], key(goal["action"]), ports]]
    if "residual" in goal:
        identity.append(goal["residual"]["scope"])
    return identity


def preparation_keys(candidates):
    # The retained supplier owns its original question. Rebind the same
    # preparation to the excluded supplier only after checking its owner.
    keys = set()
    for p in candidates:
        if "frontier_preparation" not in p:
            continue
        try:
            identity = preparation_identity(p["frontier_preparation"], p["action"])
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Malformed preparation witness") from exc
        if p["source"] not in ("relation", "endpoint", "frontier") or p["question"] != digest([p["source"], identity]):
            raise ValueError("Changed preparation owner")
        keys.add((command(p["action"]), digest(["frontier", identity])))
    return keys


def check_early(arb, early):
    """Check the small receipts for inputs not present in the final proposal table."""
    goals = [{k: row[k] for k in ("goal", "operation", "continuation", "action")}
             for row in arb.get("goal_rejections", ()) if row["reason"] == "missing_qualification"]
    candidates = arb["candidates"]
    preparations = None
    for row in early:
        action, q, source, test = row["action"], row["question"], row["source"], row["evidence"]
        command(action)
        if (set(row) != {"action", "question", "source", "evidence", "reason"}
                or not isinstance(q, str) or len(q) != 64):
            raise ValueError("Malformed exclusion before arbitration")
        match source, row["reason"]:
            case "circuit", "invalid_information":
                value = float(test)
                valid = not math.isfinite(value) or value < 0
            case "program", "interface_unavailable":
                valid = (set(test) == {"ready", "qualified", "experimental"}
                         and all(type(v) is bool for v in test.values())
                         and not (test["ready"] and (test["qualified"] or test["experimental"])))
            case "public_goal", "missing_qualification":
                key = dict(test, action=action)
                valid = key in goals
                if valid:
                    goals.remove(key)
            case "relation_policy", "policy_unqualified":
                valid = test is False
            case "frontier", "duplicate_preparation":
                if preparations is None:
                    preparations = preparation_keys(candidates)
                valid = q == test and (command(action), q) in preparations
            case "control_observation", "already_bound":
                valid = any(p["ready"] and p["question"] == test for p in candidates)
            case _:
                valid = False
        if not valid:
            raise ValueError("Early exclusion does not describe the original admission failure")
    if goals:
        raise ValueError("A rejected goal was silently removed")


def checked_inventory(decision, event, prior, *, isolated):
    arb = decision["task_arbitration"]
    if "operational_domain" in decision:
        from scripts.v22_operational import supplier_inventory
        from scripts.v22_commitment import removed_suppliers
        supplier_inventory(arb, decision["operational_domain"],
                           removed=removed_suppliers(decision.get("adjacent_effect")))
    supplied = decision["dispatch_inventory"]
    early = supplied["early"]
    check_early(arb, early)
    before, action = event["before_ref"], event["action"]
    offers = arb["candidates"]
    selected = arb["choice"]
    ready = set(arb["ready"])
    ranked = set(arb.get("ranking_ready") or ready)
    served = set(arb["served"])
    menu = set(prior["available_actions"])
    bindings = decision["question_contracts"]
    if (selected["action"] != action or selected["question"] not in served & ranked
            or decision["command_id"] != event["command_ref"] or decision["before_ref"] != before
            or decision["action"] != action or not selected["ready"] or command(action)[0] not in menu
            or len(bindings) != len(served) or len(arb["served"]) != len(served)
            or any(c["action"] != action or c["before_ref"] != before for c in bindings)
            or {c["question"] for c in bindings} != served):
        raise ValueError("Service is detached from the paid command or its audience")
    primary = offers.index(selected) + 1
    decisions, domain, readers = [], [], set()
    for i, p in enumerate(offers, 1):
        q = p["question"]
        domain.append([p["source"], q, p["action"], p["reason"], p["ready"]])
        if type(p["ready"]) is not bool or (command(p["action"])[0] not in menu and p["ready"] and q in ranked):
            raise ValueError("Unavailable command entered the service round")
        if not p["ready"]:
            reason = exclusion(p, arb.get("endpoint_blocked", {}))
        elif q in served and p["action"] == action:
            readers.add(q)
            reason = "selected" if i == primary else "shared_vote" if q in ranked else "companion"
        else:
            reason = "lost_ranking" if q in ranked else "deferred_round"
        decisions.append(reason)
    phase = arb.get("phase_companion")
    companion = None
    if phase:
        companion = phase["question"]
        if companion in readers or companion in arb.get("ranking_ready", ()) or phase["action"] != action:
            raise ValueError("Phase observation changed the public vote")
        readers.add(companion)
    expected = dict(before=before, mode="isolated" if isolated else "ordinary", primary=primary, early=early,
                    root=digest([before, domain, companion, early]), decisions=decisions, companion=companion)
    if readers != served or digest(expected) != digest(supplied):
        raise ValueError("Changed service reason, offer order, complete command or reader")
    return expected


class DispatchLedger:
    def __init__(self, *, repeated_input_version=0, public=None):
        from scripts.v21_projection import RepeatedInputs

        if type(repeated_input_version) is not int or repeated_input_version not in (0, 1):
            raise ValueError("Unknown public input comparison contract")
        self.repeated = RepeatedInputs() if repeated_input_version else None
        self.public = public
        self.rows = []
        self.resets = []
        self.events = set()
        self.commands = set()
        self.last = None
        self.sequence = 0

    def _next(self, event):
        token = receipt_root(event)
        ref = event["event_id"]
        if (ref in self.events or event["command_ref"] in self.commands or event["before_ref"] != self.last
                or type(event["sequence"]) is not int or event["sequence"] <= self.sequence):
            raise ValueError("Duplicate or discontinuous receipt in dispatch inventory")
        self.last = ref
        self.sequence = event["sequence"]
        self.events.add(ref)
        self.commands.add(event["command_ref"])
        return token

    def reset(self, event):
        if event["action"] != {"id": 0} or "dispatch" in event:
            raise ValueError("RESET cannot serve an ordinary question")
        self.resets.append(dict(event=event["event_id"], command=event["command_ref"], root=self._next(event)))
        if self.repeated is not None:
            self.repeated.append(event)

    def observe(self, decision, event, prior, check, groups, verified, *, isolated, response=None):
        arb = decision["task_arbitration"]
        if self.repeated is not None and not isolated:
            self.repeated.check(arb, event["before_ref"], prior["levels_completed"], self.public)
        elif "repeated_inputs" in arb or "passive_history" in arb:
            raise ValueError("Unregistered input comparison")
        offer = checked_inventory(decision, event, prior, isolated=isolated)
        audience = {r["question"]: r for r in decision["question_contracts"]}
        ref = event["event_id"]
        paid = check["question_settlement"]
        services = []
        if paid["event"] != ref or len(paid["questions"]) != len(audience):
            raise ValueError("Lost reader in paid command")
        for r in paid["questions"]:
            q = r["question"]
            c = audience.pop(q, None)
            if (not c or r["event"] != ref or r["before_ref"] != event["before_ref"]
                    or r["action"] != event["action"] or r["source"] != c["source"]
                    or q in verified and tuple(verified[q]) != (r["status"], r["reason"])):
                raise ValueError("Repeated, foreign or unverified service result")
            services.append(dict(question=q, source=r["source"], status=r["status"],
                                 reason=r["reason"], verified=q in verified))
        primary = decision["task_arbitration"]["choice"]["question"]
        root = receipt_root(event)
        if check["scoped_settlement"]["root"] != root:
            raise ValueError("Service ledger disagrees with scoped evidence")
        self.rows.append(dict(event=ref, before=event["before_ref"], root=self._next(event),
                              command=event["command_ref"], action=event["action"], group=source_group(groups, ref),
                              inventory=offer["root"], decisions=Counter(offer["decisions"]), mode=offer["mode"],
                              exclusions=Counter(r["reason"] for r in offer["early"]), primary=primary, services=services))

        if self.repeated is not None:
            self.repeated.append(event, response)

    def report(self, verdicts):
        if [r["event"] for r in self.rows] != [r["event"] for r in verdicts]:
            raise ValueError("Window verdicts do not exactly cover paid service roots")
        windows = []
        for index in range(0, len(self.rows), 5):
            part = self.rows[index:index+5]
            judgments = verdicts[index:index+5]
            windows.append(dict(first=index + 1, last=index + len(part), tail=len(part) < 5,
                                roots=[r["root"] for r in part], verdicts=[r["verdict"] for r in judgments],
                                services=sum(len(r["services"]) for r in part),
                                unknown=sum(not x["verified"] for r in part for x in r["services"])))
        return dict(rows=self.rows, resets=self.resets, windows=windows, modes=Counter(r["mode"] for r in self.rows),
                    multiple=sum(len(r["services"]) > 1 for r in self.rows),
                    confirmed_groups=len({r["group"] for r in self.rows if r["group"] is not None}),
                    missing_group=sum(r["group"] is None for r in self.rows))
