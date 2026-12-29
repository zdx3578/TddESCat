"""Reconstruct the first observer of a formerly unanswered public distinction."""
from collections import Counter, defaultdict
from itertools import combinations

from scripts.v14_public_prefix import receipt_boundary
from scripts.v21_click_domains import readings
from scripts.v21_response_operator import Screen
from scripts.v21_role_rebinding import evaluate, projection
from scripts.v21_scoped_claims import digest as question_key, receipt_root
from tests.bench.v14_computation_process import action_key, digest


def domain(obs):
    frame = obs["frame"][-1]
    return dict(game=obs["game_id"], level=obs["levels_completed"], shape=[len(frame), len(frame[0])],
                available=sorted(obs["available_actions"]))


def comparable(prior, response, event):
    if receipt_boundary(event, prior, response) != "continuous":
        return False
    shape = tuple(map(len, prior["frame"][-1]))
    return bool(response["frame"]) and all(tuple(map(len, m)) == shape for m in response["frame"])


def answer(spec, prior, response, event, alternatives):
    if not comparable(prior, response, event):
        return None
    x, y = spec["point"]
    if prior["frame"][-1][y][x] != spec["ink"]:
        raise ValueError("Reading used a different public input")
    if spec["kind"] == "role_destination":
        hits = [i for i, shape in enumerate(spec["attribute"]["targets"], 1)
                if visible(response["frame"][-1], shape)]
        return None if not hits else hits[0] if len(hits) == 1 else 0
    if spec["kind"] == "identity":
        return int(spec["attribute"] in alternatives)
    frames = response["frame"]
    if spec["kind"] == "reversal":
        i = spec["phase"]
        if i+1 >= len(frames):
            return None
        return int(frames[i][y][x] == spec["attribute"] and frames[-1][y][x] == spec["ink"])
    return frames[-1][y][x]


def omissions(prior, response, event, decision, check):
    feedback = check.get("public_relation_feedback") or {}
    claims = feedback.get("residual_questions", ())
    covered = set()
    for row in claims:
        if row["action"] != event["action"] or row["event"] != event["event_id"]:
            raise ValueError("Residual reader crossed a receipt")
        if row["window"] == "final":
            covered.update(map(tuple, row["points"]))
    result = dict(rows=[], unknown=[], reused=sorted({r["id"] for r in claims}))
    if "isolated_probe" in decision or not comparable(prior, response, event):
        result["unknown"].append("isolated" if "isolated_probe" in decision else "missing_successor")
        return result
    evidence = check["evidence"]
    action = event["action"]
    left = prior["frame"][-1]
    frames = response["frame"]
    right = frames[-1]
    seen = set()

    def propose(kind, x, y, phase, attribute, cause):
        ink = left[y][x]
        signature = kind, ink, attribute, phase
        if signature in seen:
            return
        seen.add(signature)
        spec = dict(kind=kind, point=[x, y], phase=phase, attribute=attribute, ink=ink)
        value = answer(spec, prior, response, event, evidence["alternatives"])
        rival = 1-value if kind in ("identity", "reversal") else attribute if kind == "held" else ink
        if value != rival:
            key = digest(dict(domain=domain(prior), command=action_key(action), spec=spec))
            result["rows"].append(dict(scope=key, spec=spec, answer=value, rival=rival, cause=cause))

    operator = decision.get("response_operator") or {}
    forecast = operator.get("status") == "forecast"
    writes = set()
    if forecast:
        for part in operator["parts"]:
            for x, y, old, new in part["writes"]:
                writes.add((x, y))
                if old != new and right[y][x] == old:
                    propose("held", x, y, -1, new, "promised_change_absent")
    consumed = covered | writes
    for x, y in sorted(evidence["residual"]):
        if (x, y) not in consumed and left[y][x] != right[y][x]:
            propose("change", x, y, -1, right[y][x], "no_final_reader")
    first = None
    for i, frame in enumerate(frames):
        old = frames[i-1] if i else left
        changed = sorted((x, y) for y, (a, b) in enumerate(zip(old, frame, strict=True))
                         for x, (u, v) in enumerate(zip(a, b, strict=True)) if u != v)
        if first is None and changed:
            first = changed[0]
        for x, y in changed:
            if i < len(frames)-1 and frame[y][x] != left[y][x] == right[y][x]:
                propose("reversal", x, y, i, frame[y][x], "no_joint_window")
            if forecast and (x, y) not in writes and (x, y) not in covered and right[y][x] != left[y][x]:
                propose("hold_breach", x, y, -1, right[y][x], "implicit_hold_failed")
    for name in sorted(set(evidence["alternatives"]) &
                       {"competing_support_correspondences", "ambiguous_selection_binding"}):
        point = (action["x"], action["y"]) if name == "ambiguous_selection_binding" and action["id"] == 6 else first
        if not point or not (0 <= point[0] < len(left[0]) and 0 <= point[1] < len(left)):
            result["unknown"].append("missing_role_anchor")
        else:
            propose("identity", *point, -1, name, "unresolved_role")
    if decision.get("unclaimed_version", 0) >= 2:
        from scripts.v21_role_interfaces import role_questions
        for q in role_questions(evidence, event, prior, response):
            spec = q["spec"]
            if answer(spec, prior, response, event, evidence["alternatives"]) != 0:
                raise ValueError("Missing witnessed ambiguity")
            key = digest(dict(domain=domain(prior), command=action_key(action), spec=spec))
            result["rows"].append(dict(scope=key, spec=spec, answer=0, rival=1,
                                       cause="competing_role_destinations"))
    result["rows"].sort(key=lambda r: r["scope"])
    return result


def contact(screen, spec):
    return list(readings(screen, (6, *spec["point"])))


def partition_read(rows, current):
    solutions = []
    for n in range(1, 5):
        for key in combinations(range(1, 5), n):
            if any(set(k) <= set(key) for k, _ in solutions):
                continue
            table = {}
            for r in rows:
                slot = tuple(r["readings"][k] for k in key)
                if table.setdefault(slot, r["answer"]) != r["answer"]:
                    break
            else:
                solutions.append((list(key), table.get(tuple(current[k] for k in key))))
    predictions = {p for _, p in solutions}
    if len(predictions) != 1 or None in predictions:
        return None
    return sorted(k for k, _ in solutions), predictions.pop()


def visible(frame, cells):
    from scripts.v14_public_validation import has_public_component
    return has_public_component(frame, set(map(tuple, cells)))


def reader(rows, screen, before):
    rows = sorted(rows, key=lambda row: (row["sequence"], row["id"]))
    source = rows[0]
    spec = source["spec"]
    current = contact(screen, spec)
    if current[0] != spec["ink"]:
        return None
    if spec["kind"] == "role_destination":
        origins = spec["attribute"]["origins"]
        if (not visible(screen.pixels, origins[0]) or
                any(visible(screen.pixels, s) for s in origins[1:] + spec["attribute"]["targets"])):
            return None
    target, keys, mode = source["answer"], [], "repeat"
    if any(r["answer"] != target for r in rows):
        proof = partition_read(rows, current)
        if not proof:
            return None
        keys, target = proof
        mode = "before_partition"
    elif len({r["group"] for r in rows} - {None}) > 1:
        mode = "subsequent"
    return dict(before=before, action=source["action"], scope=source["scope"], spec=spec, answer=target,
                rival=source["rival"] if target == source["answer"] else source["answer"], mode=mode, keys=keys,
                current=current, facts=[r["id"] for r in rows], events=[r["event"] for r in rows],
                groups=[r["group"] for r in rows], first_sequence=source["sequence"])


class ObservationAudit:
    def __init__(self):
        self.facts = defaultdict(dict)
        self.index = defaultdict(set)
        self.stats = Counter()
        from scripts.v21_member_concepts import MemberAudit
        from scripts.v21_role_frontiers import FrontierAudit
        self.members = MemberAudit()
        self.frontiers = FrontierAudit()

    def pending(self, prior, before, *, rebind=False, command=None, deliveries=None):
        screen = Screen(prior["frame"][-1])
        choices = {}

        def order(p):
            return p["mode"] != "repeat", len(p["facts"]), p["first_sequence"], p["scope"]

        scopes = self.index.get(digest(domain(prior)), ())
        for scope in scopes:
            proposal = reader(self.facts[scope].values(), screen, before)
            if not proposal:
                continue
            if deliveries is not None and proposal["action"] == command:
                deliveries.append(proposal)
            key = tuple(action_key(proposal["action"])), proposal["mode"] != "repeat"
            if key not in choices or order(proposal) < order(choices[key]):
                choices[key] = proposal
        if deliveries is not None:
            # The ranking is unchanged. The winning repeat already has a
            # question contract. Dispatch the rest once per distinct scope.
            winner = choices.get((tuple(action_key(command)), False))
            deliveries[:] = sorted((p for p in deliveries if p is not winner), key=order)
        if rebind:
            for proposal in (*choices.values(), *(deliveries or ())):
                if proposal["mode"] == "repeat" and proposal["spec"]["kind"] == "role_destination":
                    proposal["role_rebinding"] = projection(self.facts, scopes, proposal)
        return [choices[k] for k in sorted(choices)]

    def settle(self, prior, response, event, decision, check, consumed):
        group = check["coverage"]["confirmation_group"]
        missed = omissions(prior, response, event, decision, check)
        answers = []
        for question, probe in consumed:
            actual = answer(probe["spec"], prior, response, event, check["evidence"]["alternatives"])
            state = "unknown" if actual is None else "supported" if actual == probe["answer"] else "refuted"
            rival = probe["answer"] if actual == probe["rival"] else probe["rival"]
            outside = group is not None and None not in probe["groups"] and group not in probe["groups"]
            answers.append(dict(question=question, scope=probe["scope"], spec=probe["spec"], rival=rival,
                                answer=actual, expected=probe["answer"], status=state, mode=probe["mode"],
                                groups=probe["groups"], event=event["event_id"], outside=outside))
            if "role_rebinding" in probe:
                answers[-1]["role_sources"] = probe["facts"]
                plan = probe["role_rebinding"]
                if plan:
                    result = evaluate(plan, actual, group, outside)
                    answers[-1]["role_rebinding"] = result
                    self.stats["projection_" + result["status"]] += 1
                    if result["independent"]:
                        self.stats["independent_projection_" + result["status"]] += 1
            self.stats["actual_read"] += 1
            if outside and actual is not None:
                self.stats["outside_" + state] += 1
        root = receipt_root(event)
        fresh = set()
        screen = Screen(prior["frame"][-1])
        for row in answers + missed["rows"]:
            if row["answer"] is None:
                continue
            scope = row["scope"]
            key = "observation-fact/" + digest([scope, root])
            if key in fresh:
                continue
            fresh.add(key)
            self.facts[scope][key] = dict(row, id=key, readings=contact(screen, row["spec"]), group=group,
                                         action=event["action"], sequence=event["sequence"], event=event["event_id"])
            if 1 <= event["action"]["id"] <= 6:
                self.index[digest(domain(prior))].add(scope)
        self.stats.update(r["cause"] for r in missed["rows"])
        self.stats.update(missed["unknown"])
        self.stats["prior_readers"] += len(missed["reused"])
        return dict(missed=missed, answers=answers, fresh=sorted(fresh))

    def verify(self, session, decision, prediction, check, event, prior, response):
        version = session.get("unclaimed_version", 0)
        offers = (decision.get("task_arbitration") or {}).get("candidates", ())
        contracts = decision.get("question_contracts", ())
        if (type(version) is not int or version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9)
                or type(decision.get("unclaimed_version", 0)) is not int
                or decision.get("unclaimed_version", 0) != version):
            raise ValueError("Invalid observation protocol")
        service = session.get("observation_service_version", 0)
        if (type(service) is not int or service not in (0, 1)
                or type(decision.get("observation_service_version", 0)) is not int
                or decision.get("observation_service_version", 0) != service
                or service and version < 4):
            raise ValueError("Invalid observation service protocol")
        if version < 9 and ("frontier_forecast" in decision or "role_frontiers" in check
                            or "frontier_forecast" in (prediction or {}).get("predicted_values", {})):
            raise ValueError("Unversioned frontier forecast")
        if version < 5 and ("member_forecast" in decision or "member_concepts" in check
                            or "member_forecast" in (prediction or {}).get("predicted_values", {})):
            raise ValueError("Unversioned member forecast")
        if not version:
            if ("unclaimed" in check or "observation_forecast" in decision
                    or any("observation_probe" in c for c in [*offers, *contracts])):
                raise ValueError("Unversioned observation")
            return
        if session["frozen"] or event["completion"] != "confirmed":
            raise ValueError("Unconfirmed or frozen observation")
        selected = []
        dispatch = dict(command=event["action"], deliveries=selected) if service else {}
        pending = [] if "isolated_probe" in decision else self.pending(
            prior, event["before_ref"], rebind=version >= 4, **dispatch)
        expected = {question_key(["effect_discrimination", ["unclaimed", p["scope"], p["facts"]]]): p
                    for p in pending if p["mode"] == "repeat"}
        if not service:
            selected = [p for p in pending if p["mode"] != "repeat" and p["action"] == event["action"]]
        evidence = (prediction or {}).get("predicted_values", {})
        actual = set()
        for offer in offers:
            if "observation_probe" not in offer and offer["reason"] != "test_unclaimed_observation":
                continue
            probe = expected.get(offer["question"])
            if (not probe or offer["question"] in actual or offer.get("observation_probe") != probe
                    or offer["action"] != probe["action"] or offer["source"] != "effect_discrimination"
                    or offer["reason"] != "test_unclaimed_observation" or offer["subject"] != [probe["scope"]]):
                raise ValueError("Changed first observation offer")
            actual.add(offer["question"])
        if actual != expected.keys():
            raise ValueError("Missing first observation offer")
        arb = decision.get("task_arbitration") or {}
        sharing = version >= 3 and "isolated_probe" not in decision
        if ("observation_companions" in arb) != sharing:
            raise ValueError("Unregistered companion observation protocol")
        consumed = []
        for contract in contracts:
            q = contract["question"]
            if q not in expected and "observation_probe" not in contract:
                continue
            if (q not in expected or contract.get("observation_probe") != expected[q]
                    or contract["action"] != event["action"] or expected[q]["action"] != event["action"]
                    or contract["queries"] or evidence.get("question-" + q) != contract):
                raise ValueError("Unbound first observation contract")
            consumed.append((q, expected[q]))
        for record in (decision, evidence):
            if ("observation_forecast" in record) != bool(selected) or (
                    selected and digest(record["observation_forecast"]) != digest(selected if service else selected[0])):
                raise ValueError("Changed subsequent observation forecast")
        if sharing:
            same = {q for q, p in expected.items() if p["action"] == event["action"]}
            paid = [q for q, _ in consumed]
            companions = sorted(same - set(arb["ranking_ready"]))
            if (sorted(paid) != sorted(same) or companions != arb["observation_companions"]
                    or arb["choice"]["question"] in companions or not same.issubset(arb["ready"])
                    or not same.issubset(arb["served"]) or any(
                        p["question"] in same and (not p["ready"] or p["control"] or "control_use" in p)
                        for p in offers)):
                raise ValueError("Same command lost a companion or changed its voting rights")
            self.stats["companion_reads"] += len(companions)
            self.stats["ranked_reads"] += len(same) - len(companions)
            self.stats["passive_reads"] += len(selected)
        consumed.extend((None, p) for p in selected)
        reads = set((prediction or {}).get("event_reads", ()))
        if any((set(p["events"]) | set((p.get("role_rebinding") or {}).get("events", ()))) - reads
               for _, p in consumed):
            raise ValueError("Incomplete observation proof")
        expected_record = self.settle(prior, response, event, decision, check, consumed)
        if digest(expected_record) != digest(check.get("unclaimed")):
            raise ValueError("Changed or missing public observation or answer")
        if version >= 5:
            self.members.revise = version >= 6
            self.members.reuse = version >= 7
            self.members.verify(decision, prediction, check, event, prior, response)
        if version >= 9:
            self.frontiers.verify(decision, prediction, check, event, prior, response)
        self.stats["offers"] += len(expected)
