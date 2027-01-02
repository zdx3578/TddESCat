"""Recheck fallback role consumers on one confirmed public segment."""
from collections import ChainMap, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import effect_declaration_rows, read_public_file, receipt_boundary
from scripts.v22_health import identity, require
from tests.bench.v14_computation_process import frame_identity
from tests.bench.v14_numeric_process import check_guard_witness_closure, components
from tests.bench.v21_phase_rebinding import check_guard_phases


def position_gate(decision, prior, before, sources):
    """Count consecutive admitted clicks even when no position trace was recorded."""
    domain = decision.get("operational_domain")
    if 6 not in prior["available_actions"] or prior["state"] != "NOT_FINISHED":
        return "unavailable"
    if not domain or "stamp" not in domain:
        return "no_domain"
    stamp = domain["stamp"]
    require(stamp["before"] == before and stamp["menu"] == prior["available_actions"]
            and type(stamp["locked"]) is bool, "foreign position scope")
    if stamp["locked"]:
        return "locked"
    if any(row.get("source") == "repeat_confirmation"
           for row in (decision.get("task_arbitration") or {}).get("candidates", ())):
        return "confirmation"
    require(all(type(row["admitted"]) is bool for row in domain["offers"]), "invalid position admission")
    if any(row["admitted"] and row["command"][0] == 6 for row in domain["offers"]):
        return "exact_binding"
    clicks = 0
    for ref in reversed(domain["events"]):
        if ref != before or ref not in sources:
            break
        row = sources[ref]
        clicks += row["action"]["id"] == 6
        before = row["before"]
    if clicks < 2:
        return "insufficient_clicks"
    return "eligible"


def position_result(event, decision, prior, data, status, previous, sources, counts, signals, project):
    reason = position_gate(decision, prior, event["before_ref"], sources)
    trace = decision.get("position_recovery")
    arbitration = decision.get("task_arbitration") or {}
    choice = (arbitration.get("choice") or {}).get("reason")
    if reason == "eligible":
        counts["role_position_opportunity"] += 1
        if status == "continuous":
            signals["role_position_reviewed"] = trace is not None
    if trace is None:
        require(choice != "test_position_disagreement" and
                not any(row.get("reason") == "test_position_disagreement"
                        for row in arbitration.get("candidates", ())), "unwitnessed position use")
        if reason == "eligible":
            reason = "not_requested"
        return dict(state=reason)

    # Use the same independent numerical verifier as the public receipt audit.
    from scripts.v22_receipts import position_feedback, position_recovery

    require(reason == "eligible", "position fallback blocked by " + reason)
    stamp = decision["operational_domain"]["stamp"]
    shape, digest = frame_identity(prior["frame"][-1])
    require(stamp["frame"] == digest and stamp.get("extent", shape) == shape, "foreign position image")
    verified = position_recovery(decision, event["before_ref"], prior, previous, sources, project=project)
    feedback = position_feedback(verified, prior, previous, event["action"],
                                 data["frame"][-1] if status == "continuous" else None)
    counts.update(role_position_consumed=1, role_position_scopes=verified["scopes"],
                  role_position_questions=len(verified["questions"]), role_position_reused=int(bool(verified["reused"])),
                  role_position_reused_samples=len(verified["reused"]))
    if verified["questions"]:
        counts["role_position_proposed"] += 1
    if verified["chosen"]:
        counts["role_position_chosen"] += 1
        if feedback is None:
            reason = "superseded"
        else:
            counts["role_position_issued"] += 1
            if feedback["changed"] is None:
                reason = status
            else:
                # Either response informs the question. Neither is a control success.
                reason = "changed" if feedback["changed"] else "held"
                counts["role_position_answered"] += 1
    elif verified["questions"]:
        reason = "not_selected"
    elif not verified["scopes"]:
        reason = "no_competing_samples"
    elif all(row["collapsed"] for row in trace["reviews"]):
        reason = "collapsed"
    else:
        reason = "no_strict_winner"
    return dict(verified, state=reason, feedback=feedback)


def relation_consumers(public, decision, event):
    """Keep each rank or frozen query that really dereferenced this certificate."""
    by_proof = defaultdict(list)
    for candidate in decision.get("candidates", ()):
        for call in candidate.get("relation_reads", ()):
            target = call.get("predicate", call)
            by_proof[target["certificate_sha256"]].append(dict(
                action=candidate["action"], definitions=target["definition_ids"], truth=call["truth"]))
    for claim in effect_declaration_rows(public, decision):
        for call in claim.get("relation_reads", ()):
            ref = call.get("certificate")
            if ref is None:
                continue
            require(claim["before_ref"] == event["before_ref"] and claim["action"] == event["action"],
                    "foreign role effect consumer")
            by_proof[ref].append(dict(query=claim["query_ref"], definition=call["definition"],
                                      truth=call["truth"], support=call["support"]))
    return by_proof


def guard_gate(cert, events):
    """A historical comparison alone cannot establish which role requested a new fit."""
    views = cert.get("incidence_views")
    if not views:
        return "no_incidence"
    operands = views[0]["operands"]
    if any(row["event"] not in events for row in operands):
        return "outside_segment"
    if "role_recall" in cert:
        return "declared"
    require(all(row["before"] == events[row["event"]]["before_ref"] for row in operands),
            "changed guard witness predecessor")
    # The fit can sort the comparison rows. Treat the most recent local
    # witness as a possible focus only, never as a recorded query.
    ids = {row["event"] for row in operands}
    latest = next((ref for ref in reversed(events) if ref in ids), None)
    recent = [row for row in operands if row["event"] == latest]
    if len(recent) != 1 or recent[0].get("grouping") or not recent[0]["support"]:
        return "unidentified_focus"
    focus = recent[0]
    action = events[latest]["action"]
    verdicts = set()
    for other, row in zip(operands, cert["comparison"], strict=True):
        command = events[other["event"]]["action"]
        if (other["event"] == latest or other["before"] == focus["before"] or other.get("grouping")
                or command["id"] != action["id"] or len(other["support"]) != len(focus["support"])):
            continue
        if command == action and sorted(other["support"]) == sorted(focus["support"]):
            return "exact_binding"
        verdicts.add(row["verdict"])
    return "possible_competition" if {"proven", "disproven"} <= verdicts else "no_competing_samples"


def role_signature(support, action):
    x, y = min(p[0] for p in support), min(p[1] for p in support)
    point = (action["x"]-x, action["y"]-y) if action["id"] == 6 else None
    return action["id"], point, sorted((i-x, j-y) for i, j, _ in support)


def guard_feedback(read, prior, data, status, action, source):
    """Track observable member responses separately from a predicate's truth."""
    support = read.pop("support")
    if not support:
        return dict(state="unbound")
    frame = prior["frame"][-1]
    require(len({(x, y) for x, y, _ in support}) == len(support) and
            all(0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color
                for x, y, color in support), "unverified rebound support")
    if role_signature(support, action) != source:
        return dict(state="different_role")
    members = {(x, y) for x, y, _ in support}
    if not any(cells == members for _, cells in components(frame)):
        return dict(state="partial_binding")
    if status != "continuous":
        return dict(state=status)
    after = data["frame"][-1]
    changed = [[x, y, color, after[y][x]] for x, y, color in support if after[y][x] != color]
    return dict(state="observed", support=identity(support), members=len(support), changed=len(changed),
                first=next(iter(changed), None))


def same_shape(frame, data):
    return bool(data["frame"]) and all(len(f) == len(frame) and all(len(r) == len(frame[0]) for r in f)
                                       for f in data["frame"])


class RoleHealth:
    def __init__(self, public):
        from scripts.v22_receipts import position_inputs

        self.public = public
        self.project = lru_cache(maxsize=None)(position_inputs)
        self.clear()

    def terminal_history(self, event, prior, data):
        # Motion trials belong to a game, level and frame domain. A lost
        # attempt stops all current uses. Its older comparisons are inert
        # until a same-session non-full restart is independently observed.
        before, key = event["before_ref"], event["event_id"]
        if (data["state"] != "GAME_OVER" or event["action"]["id"] not in range(1, 7)
                or receipt_boundary(event, prior, data) != "continuous" or not self.observations):
            return None
        require(event["completion"] == "confirmed" and before == self.last and key != self.root
                and key not in self.witnesses and key not in self.events and key not in self.terminal_inputs
                and self.observations[before] == compact(prior), "inconsistent terminal role prefix")
        previous = self.observations[before]["frame"][-1]
        if not same_shape(previous, data):
            return None
        # The last command also has a measured input. It may be a comparison
        # after a verified same-domain restart. Never restore its consumers,
        # position sources, or a command history through GAME_OVER.
        self.witnesses.update(self.events)
        self.terminal_inputs[key] = dict(before_ref=before, completion="confirmed", action=dict(event["action"]))
        return key, compact(data), self.root, self.witnesses, self.observations, self.terminal_inputs

    def restart_history(self, history, event, prior, data):
        end, terminal, root, witnesses, observations, terminal_inputs = history
        key = event["event_id"]
        require(event["completion"] == "confirmed" and event["action"]["id"] == 0 and event["before_ref"] == end
                and key not in (end, root) and key not in witnesses and key not in terminal_inputs
                and prior and compact(prior) == terminal,
                "inconsistent role restart")
        if (data.get("full_reset") is not False or data["state"] != "NOT_FINISHED" or not terminal["guid"]
                or any(terminal[k] != data.get(k) for k in ("game_id", "guid", "levels_completed"))
                or not same_shape(terminal["frame"][-1], data)):
            return False
        self.root, self.witnesses, self.observations = root, witnesses, observations
        self.terminal_inputs = terminal_inputs
        # A RESET can only end previous(), never serve as a comparison row.
        self.witnesses[key] = dict(before_ref=end, completion="confirmed", action=dict(event["action"]))
        self.observations[key] = compact(data)
        self.previous, self.last = 0, key
        return True

    def clear(self, *, isolated=None, terminal=None, restart=None):
        require(sum(x is not None for x in (isolated, terminal, restart)) <= 1, "conflicting role boundary")
        stopped = getattr(self, "stopped", None)
        self.stopped = self.terminal_history(*terminal) if terminal is not None else None
        # An isolated action ends consecutive command history and all current
        # consumers. Confirmed guard examples still belong to the same trial
        # domain when game, session, level and frame shape are unchanged.
        keep = restart is not None and stopped is not None and self.restart_history(stopped, *restart)
        if isolated is not None:
            event, prior, data = isolated
            key, before = event["event_id"], event["before_ref"]
            require(event["completion"] == "confirmed" and event["action"]["id"] == 7
                    and key not in self.events and key not in self.witnesses and key != self.root
                    and key not in self.terminal_inputs
                    and before == (self.last if self.last is not None else self.root),
                    "inconsistent isolated role prefix")
            frame = prior["frame"][-1]
            keep = (receipt_boundary(event, prior, data) == "continuous" and data["state"] == "NOT_FINISHED"
                    and same_shape(frame, data))
            if keep:
                self.witnesses.update(self.events)
                # check_guard_phases stops at 7 when rebuilding a sample's
                # previous commands. The barrier itself is never a sample.
                self.witnesses[key] = dict(before_ref=before, completion="confirmed", action=dict(event["action"]))
                self.observations[key] = compact(data)
                self.previous, self.last = 7, key
        if not keep:
            self.terminal_inputs = {}
            self.witnesses = {}
            self.observations = {}
            self.previous = 0
            self.root = None
            self.last = None
        self.project.cache_clear()
        self.events = {}
        self.sources = {}
        self.reads = {}

    def vectors(self, event, decision, prior, data, status, counts, signals):
        consumers = relation_consumers(self.public, decision, event)
        proofs = []
        gates = {}
        for ref, reads in consumers.items():
            require(isinstance(ref, str) and re.fullmatch(r"[a-f0-9]{64}", ref), "invalid role certificate")
            path = Path("publication/constructed") / (ref+".json")
            packet = json.loads(read_public_file(self.public, path)[0])
            cert = packet["certificate"]
            require(packet["certificate_sha256"] == identity(cert) == ref, "changed role certificate")
            gate = guard_gate(cert, self.events)
            if "role_recall" not in cert:
                gates[ref] = gate
                continue
            history = ChainMap(self.events, self.witnesses, self.terminal_inputs)
            require(all(row["event_ref"] in history and history[row["event_ref"]]["action"]["id"] in range(1, 7)
                        for row in cert["comparison"]),
                    "role proposal used a future or withdrawn source")
            check_guard_witness_closure(cert)
            checked = check_guard_phases(cert, history, self.observations.__getitem__, root=self.root)
            definitions = [row["entry"]["stable_id"] for row in cert["candidates"]]
            role = cert["incidence_views"][0]["operands"][checked["query"]-1]
            source = role_signature(role["support"], history[role["event"]]["action"])
            for read in reads:
                if "query" in read:
                    require(read["definition"] in definitions, "unknown role consumer")
                    read["response"] = guard_feedback(read, prior, data, status, event["action"], source)
                else:
                    require(read["definitions"] == definitions, "changed role alternatives")
            proofs.append(dict(checked, certificate=ref, prior_event=self.reads.get(ref), consumers=reads))
        counts.update(role_vector_proofs_read=len(consumers))
        for gate in set(gates.values()):
            counts["role_vector_"+gate] += 1
        if not proofs:
            return dict(state="no_recall", gates=gates) if consumers else dict(state="no_relation_read")
        for proof in proofs:
            self.reads[proof["certificate"]] = event["event_id"]
        queries = [r for p in proofs for r in p["consumers"] if "query" in r]
        observed = [r for r in queries if r["response"]["state"] == "observed"]
        counts.update(role_vector_opportunity=1, role_vector_consumed=1, role_vector_proofs=len(proofs),
                      role_vector_reused=int(any(p["prior_event"] is not None for p in proofs)),
                      role_vector_issued=int(bool(queries)), role_vector_observed=int(bool(observed)))
        comparable = [r for r in queries if r["truth"] != "unknown_truth"]
        if comparable and status == "continuous":
            intact = sum(r["response"]["state"] == "observed" for r in comparable)
            # A partial binding cannot be hidden behind an intact one on the same action.
            counts.update(role_vector_comparable=1, role_vector_complete=int(intact == len(comparable)),
                          role_vector_checked_slots=len(comparable), role_vector_intact_slots=intact)
            signals["role_vector_bound"] = intact == len(comparable)
        state = "ranking_only" if not queries else "observed" if observed else queries[0]["response"]["state"]
        return dict(state=state, proofs=proofs, control=False, gates=gates)

    def consume(self, event, decision, prior, data, status, counts, signals):
        self.stopped = None
        key, before = event["event_id"], event["before_ref"]
        require(key != before and key != self.root and key not in self.events and key not in self.witnesses
                and key not in self.terminal_inputs and before not in self.terminal_inputs
                and event["completion"] == "confirmed"
                and (before not in self.witnesses or self.observations[before] == compact(prior))
                and (self.last is None or self.last == before) and decision.get("action", event["action"]) == event["action"]
                and decision.get("before_ref", before) == before, "inconsistent role prefix")
        if self.root is None:
            self.root = before
            # A new level may begin with an action receipt. Its observed
            # port is real even though the preceding training rows expired.
            self.previous = (prior.get("action_input") or {}).get("id", 0)
        positions = position_result(event, decision, prior, data, status, self.previous, self.sources,
                                    counts, signals, self.project)
        vectors = self.vectors(event, decision, prior, data, status, counts, signals)
        if status == "continuous":
            if before not in self.observations:
                self.observations[before] = compact(prior)
            self.observations[key] = compact(data)
            command = dict(event["action"])
            self.sources[key] = dict(prior=self.observations[before], previous=self.previous, before=before,
                                     action=command, position=positions.get("feedback"),
                                     after=self.observations[key]["frame"][-1])
            self.events[key] = dict(before_ref=before, completion="confirmed", action=command)
            self.previous = event["action"]["id"]
            self.last = key
        return dict(vector=vectors, position=positions)


def compact(obs):
    # Hashable image content allows sharing pure component searches only.
    return dict(game_id=obs["game_id"], guid=obs.get("guid"), levels_completed=obs["levels_completed"],
                state=obs["state"], full_reset=obs.get("full_reset"), available_actions=tuple(obs["available_actions"]),
                frame=tuple(tuple(map(bytes, frame)) for frame in obs["frame"]))
