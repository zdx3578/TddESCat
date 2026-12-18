"""Replay the preparation guard at public command boundaries in a family proof."""

from hashlib import sha256

from tests.bench.autonomous_audit import (
    OBSERVED_CONTACT_DOMAIN, SiteDomain, audit_contact_plan, audit_progress_plan, audit_progress_sample,
    audit_site_facts, decode_value,
)
from tests.bench.v14_computation_process import canonical


def require(condition, detail):
    if not condition:
        raise ValueError("Contact boundary " + detail)


class ContactSurveyHistory:
    """Replay only when a family requests this domain. Never retain frame copies."""

    def __init__(self):
        self.pending = []
        self.domain = SiteDomain(OBSERVED_CONTACT_DOMAIN)

    def reset(self):
        self.pending.append(None)

    def before(self, event, decision, check, receipt, samples):
        ref = event["event_id"]
        self.pending.append((event["before_ref"], decision.get("site_surveys", ())))
        requested = any(isinstance(r.get("family"), dict) and "contact_boundary" in r["family"]
                        for r in decision.get("discovery_obligations") or ())
        if requested:
            for entry in self.pending:
                if entry is None:
                    self.domain.reset_attempt()
                    continue
                key, surveys, *transitions = entry
                if not surveys and (not transitions or not self.domain.sites and not transitions[0] and key not in samples):
                    continue
                e, raw = receipt(key)
                level = raw["levels_completed"]
                if transitions:
                    _, previous = receipt(e["before_ref"])
                    if key in samples:
                        sample = samples[key]
                        reads = {r: receipt(r)[1] for r in self.domain.reads()}
                        audit_progress_sample(sample, previous, raw, reads, site_domain=self.domain)
                        self.domain.entered(sample)
                    if previous["levels_completed"] != level:
                        self.domain.reset_level()
                    else:
                        self.domain.verify_site_transitions(key, raw, transitions[0])
                sources = {s["event"]: receipt(s["event"]) for s in surveys}
                require(all(source["sequence"] <= e["sequence"] for source, _ in sources.values()),
                        "survey read a later response")
                self.domain.observe(surveys, {r: packet for r, (_, packet) in sources.items()}, level)
            self.pending.clear()
        # Only a subsequent dispatch may read this command's feedback.
        self.pending.append((ref, check.get("site_surveys", ()), check.get("site_transitions", [])))
        return self.domain if requested else None


def read_frame(view, pixels):
    height, width = view["shape"]
    raw = bytes.fromhex(pixels[view["frame"]])
    require(len(raw) == height * width and height > 0 and width > 0 and max(raw) < 16
            and sha256(raw).hexdigest() == view["frame"], "pixel source does not match the projected view")
    return [list(raw[y::height]) for y in range(height)]


def sufficient_templates(scope):
    return bool(scope["role"]) and len(set(scope["role_reads"])) >= 2 + len(scope["orientations"])


def boundary_binding(scope, frame):
    from scripts.v14_public_validation import spatial_role_binding

    if not sufficient_templates(scope):
        return None
    return spatial_role_binding(frame, [scope["role"], *scope["orientations"]])[1]


def boundary_maintenance(scope, frame):
    return _maintained(scope, frame, boundary_binding(scope, frame))


def _maintained(scope, frame, binding):
    if binding is None:
        return None
    point = tuple(binding["point"])
    missing = not scope["sites"]
    for target, site in scope["sites"]:
        value = decode_value(frame, site["field"])
        if point == tuple(target) or value is not None and value != site["value"]:
            return False
        missing |= value is None
    return None if missing else True


def audited_motion(scope, receipt):
    from scripts.v14_public_validation import spatial_role_binding

    witness = scope["motion"]
    if witness is None or witness.get("orientation") is None or not sufficient_templates(scope):
        return
    action = scope["goal"]["goal_action"]
    event, after = receipt(witness["event"])
    _, before = receipt(event["before_ref"])
    templates = [scope["role"], *scope["orientations"]]
    origin = spatial_role_binding(before["frame"][-1], templates)[1]
    final = spatial_role_binding(after["frame"][-1], templates)[1]
    require(origin and final and type(witness["orientation"]) is int and origin["orientation"] == witness["orientation"]
            and origin["point"] != final["point"] and event["action"] == action
            and before["levels_completed"] == after["levels_completed"] and action["id"] in before["available_actions"],
            "missing original displacement")
    for frame in after["frame"]:
        visible = spatial_role_binding(frame, templates)[1]
        if visible and visible["point"] != origin["point"]:
            delta = [x-y for x, y in zip(visible["point"], origin["point"], strict=True)]
            require(delta == witness["delta"], "displacement changed")
            return
    raise ValueError("Contact boundary unobservable motion")


def boundary_settlement(scope, view, frame, row, before, training, receipts):
    """A missing model prediction can only leave a boundary unresolved."""
    binding = boundary_binding(scope, frame)
    valid = _maintained(scope, frame, binding)
    require(row["maintain"] is valid, "maintenance changed")
    action = scope["goal"]["goal_action"]["id"]
    plan = row["plan"]
    if not valid:
        expected = valid
    elif action not in view["actions"]:
        expected = False
    elif (not view["history"] or scope["motion"] is None or scope["field"] is None
          or scope["model"] != scope["goal"]["preparation"]["model"]):
        expected = None
    elif scope["motion"].get("orientation") != 1 or binding["orientation"] != 1:
        expected = None
    else:
        here = binding["point"]
        point = [x+d for x, d in zip(here, scope["motion"]["delta"], strict=True)]
        if point not in scope["goal"]["preparation"]["targets"]:
            expected = False
        elif plan is None:
            expected = None
        else:
            reads = set(row["reads"])
            progress = plan["progress"]
            facts = progress["facts"]
            require(plan["selected_at"] == before and plan["field"] == scope["field"] and plan["point"] == point
                    and progress["action"] == action and progress["model"] == scope["model"]
                    and facts["previous_action"] == view["history"][-1] and facts["remaining"] == scope["sites"]
                    and facts["domain_version"] == scope["domain"] and facts["domain_reads"] == scope["domain_reads"]
                    and reads <= receipts.keys() and scope["motion"]["event"] in reads, "unbound consumer")
            physical = dict(frame=[frame], levels_completed=scope["goal"]["level"])
            admitted, _ = audit_contact_plan(plan, training, reads, receipts, executing=True, before=physical)
            outcome = audit_progress_plan(plan, training, reads, receipts, executing=False, before=physical,
                                          action=action, unified_cognition=1)
            require(admitted == "admitted" and outcome in ("enter_only", "progress"), "unproved consumer")
            return outcome == "progress"
    require(plan is None and not row["reads"], "extra consumer on an unread or ineligible state")
    return expected


def checked_contact_boundary(proof, search, event, receipt, samples, site_domain):
    from scripts.v14_public_validation import checked_spatial_templates

    inputs = proof["projected_inputs"]
    evidence = inputs["contact_boundary"]
    before = evidence["before"]
    scope = evidence["scope"]
    goal = scope["goal"]
    require(before == event["before_ref"] and search["family"]["contact_boundary"] == canonical(scope)
            and scope["phase"] == "command_boundary" and type(scope["version"]) is int and scope["version"] == 1
            and scope["domain"] == OBSERVED_CONTACT_DOMAIN and goal["preparation"]["kind"] == "admissible_contact",
            "wrong purpose, phase or proof")
    previous, prior = receipt(before)
    expected = canonical([goal["level"], goal["source_level"], sorted(prior["available_actions"]),
                          goal["goal_action"], goal["preparation"], sorted(goal["reads"])])
    require(goal["relation"] == "public_advancement" and goal["outcome_query"] == "level_increased_or_win"
            and expected == goal["definition"] == search["goal"] and goal["level"] == prior["levels_completed"]
            and goal["source_level"] == goal["level"] and goal["goal_action"]["id"] in prior["available_actions"]
            and goal["preparation"]["targets"] == [p for p, _ in scope["sites"]], "changed learned goal")
    sources = {ref: receipt(ref) for ref in scope["sources"]}
    require(all(e["sequence"] <= previous["sequence"] for e, _ in sources.values())
            and set(goal["reads"] + scope["role_reads"] + scope["domain_reads"]) <= sources.keys()
            and (scope["motion"] is None or scope["motion"]["event"] in sources), "missing or future source")
    if sufficient_templates(scope):
        checked_spatial_templates([scope["role"], *scope["orientations"]],
                                  {ref: sources[ref] for ref in scope["role_reads"]})
    audited_motion(scope, receipt)
    training = {r: sample for r, sample in samples.items() if receipt(r)[0]["sequence"] <= previous["sequence"]}
    receipts = dict.fromkeys(training)
    receipts[before] = prior
    receipts.update({ref: raw for ref, (_, raw) in sources.items()})
    require(site_domain is not None and site_domain.field == scope["field"] and site_domain.role == scope["role"],
            "field or role differs from the original surveys")
    audit_site_facts(dict(remaining=scope["sites"], domain_version=scope["domain"], domain_reads=scope["domain_reads"]),
                     receipts, goal["level"], role=scope["role"], domain=site_domain.remaining(),
                     domain_reads=site_domain.reads(), domain_version=site_domain.version)
    rows = evidence["rows"]
    views = inputs["views"]
    enabled = {r["state"]: r["actions"] for r in proof["enabled"]}
    require(len(views) == len(rows) and [v["id"] for v in views] == list(range(1, len(rows)+1))
            and set(evidence["pixels"]) == {v["frame"] for v in views}, "lost a state or its visible frame")
    goals = []
    for view, row in zip(views, rows, strict=True):
        frame = read_frame(view, evidence["pixels"])
        if view["id"] in proof["belief"]:
            require(frame == prior["frame"][-1], "changed the real root")
        for ref in row["reads"]:
            source, raw = receipt(ref)
            require(source["sequence"] <= previous["sequence"], "consumer read a later receipt")
            receipts[ref] = raw
        done = boundary_settlement(scope, view, frame, row, before, training, receipts)
        require(row["settled"] is done, "changed settlement")
        if done:
            goals.append(view["id"])
        if not row["maintain"] or done:
            require(not enabled[view["id"]], "continued after a denied or settled state")
        if row["maintain"] is None or done is None:
            require(view["id"] in inputs["frontier"], "closed a missing maintenance read")
    require(sorted(proof["goal"]) == goals, "terminal set omitted or invented a consumer")
