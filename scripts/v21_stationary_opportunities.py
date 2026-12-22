"""Rebuild deferred spatial probes from prior confirmed trials, including absent reviews."""
from collections import defaultdict

from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, frame_identity

PUBLIC = ("game_id", "guid", "state", "levels_completed", "win_levels", "available_actions", "full_reset")
UNBOUND = "test_unbound_spatial_action"


def require(ok, message):
    if not ok:
        raise ValueError("Stationary opportunity " + message)


def status(event, prior, response):
    frame = prior["frame"][-1]
    if (receipt_boundary(event, prior, response) != "continuous" or response["state"] != "NOT_FINISHED"
            or event["action"]["id"] == 7 or not response["frame"]
            or any((len(f), len(f[0])) != (len(frame), len(frame[0])) for f in response["frame"])):
        return "boundary"
    if any(prior[k] != response[k] for k in PUBLIC):
        return "public_changed"
    return "pixels_changed" if any(f != frame for f in response["frame"]) else "unchanged"


def same_neighborhood(a, origin, b, point, offsets):
    from scripts.v14_public_validation import support_color

    if (len(a), len(a[0])) != (len(b), len(b[0])):
        return False
    return all(support_color(a, origin[0]+x, origin[1]+y) == support_color(b, point[0]+x, point[1]+y)
               for x, y in offsets)


class StationaryCensus:
    def __init__(self, version=1):
        require(type(version) is int and version in (0, 1), "unknown contract")
        self.version = version
        self.trials = defaultdict(list)

    def reset(self, prior, response):
        if (prior is None or prior["state"] != "NOT_FINISHED" or response["full_reset"]
                or prior["levels_completed"] != response["levels_completed"]):
            self.trials.clear()

    def observe(self, event, prior, response, check):
        if prior["levels_completed"] != response["levels_completed"]:
            self.trials.clear()
            return
        move = check.get("spatial_feedback")
        if move and 1 <= event["action"]["id"] <= 5:
            require(move["event"] == event["event_id"], "trial from another event")
            self.trials[event["action"]["id"]].append((event["before_ref"], move))

    def rebuild(self, frozen, event, prior, receipt):
        from scripts.v14_public_validation import checked_spatial_templates, semantic_digest, spatial_role_binding

        require(frozen["before"] == event["before_ref"] and type(frozen["version"]) is int and frozen["version"] == 1
                and set(frozen) == {"version", "before", "original", "domain"}, "changed original decision")
        original = frozen["original"] or {}
        cmd = original.get("id", 0)
        before = receipt(event["before_ref"])[0]
        previous = before["action"]["id"]
        eligible = (original.get("reason") == UNBOUND and 1 <= cmd <= 5 and 1 <= previous <= 5)
        domain = frozen["domain"]
        require((domain is not None) == eligible, "missing or invented pre-decision spatial domain")
        if not eligible:
            return None
        require(set(domain) == {"template", "orientations", "reads", "role", "probe_scope", "unlocated_before"}
                and type(cmd) is int and cmd in prior["available_actions"] and type(domain["unlocated_before"]) is int
                and domain["unlocated_before"] >= 0, "invalid original command or role")
        templates = [domain["template"], *domain["orientations"]]
        sources = {ref: receipt(ref) for ref in domain["reads"]}
        require(len(sources) == len(domain["reads"]) >= 2 and
                all(p["sequence"] < event["sequence"] for p, _ in sources.values()), "late or repeated source")
        checked_spatial_templates(templates, sources)
        frame = prior["frame"][-1]
        start = spatial_role_binding(frame, templates)[1]
        context = semantic_digest([prior["levels_completed"], *frame_identity(frame),
                                   sorted(prior["available_actions"]), action_key(before["action"])])
        scope = semantic_digest([context, templates[0], templates[1:]])
        require(start and start["point"] == domain["role"] and scope == domain["probe_scope"],
                "changed current binding or prefix")
        if domain["unlocated_before"]:
            return None
        shape = templates[start["orientation"]-1]
        cells = {(x+i, y+j) for x, y, _ in shape for i in (-1, 0, 1) for j in (-1, 0, 1)}
        witnesses = {}
        for ref, move in self.trials[cmd]:
            if move["orientation_before"] != start["orientation"]:
                continue
            earlier, old = receipt(ref)
            if earlier["action"]["id"] != previous:
                continue
            a = old["frame"][-1]
            binding = spatial_role_binding(a, templates)[1]
            if not binding or binding["orientation"] != start["orientation"]:
                return None
            origin = binding["point"]
            if not same_neighborhood(a, origin, frame, start["point"], cells):
                continue
            later, after = receipt(move["event"])
            require(later["action"] == {"id": cmd} and later["before_ref"] == ref
                    and earlier["sequence"] < later["sequence"] < event["sequence"], "unpaid or future trial")
            if (not move["continuable"] or origin == start["point"] or move["after"] != origin
                    or move["first_landing"] != origin or move["orientation_after"] != start["orientation"]
                    or any(old[k] != prior[k] for k in PUBLIC) or status(later, old, after) != "unchanged"):
                return None
            row = dict(before=ref, event=move["event"], origin=origin)
            key = tuple(origin)
            if key not in witnesses or row["event"] < witnesses[key]["event"]:
                witnesses[key] = row
        if len(witnesses) < 2:
            return None
        return dict(id=cmd, previous=previous, binding=start, role=domain["template"],
                    orientations=domain["orientations"], role_reads=domain["reads"], scope=scope,
                    witnesses=sorted(witnesses.values(), key=lambda row: row["event"])[:2])

    def consume(self, decision, event, prior, response, check, receipt, *, enabled):
        expected = self.version and enabled
        require(("stationary_input" in decision) == bool(expected), "missing or invented original input")
        review = decision.get("spatial_probe_review")
        result = None
        if expected:
            frozen = decision["stationary_input"]
            basis = self.rebuild(frozen, event, prior, receipt)
            require(("spatial_probe_review" in decision) == (basis is not None) and
                    (basis is None or review["basis"] == basis), "missing or invented stationary comparison")
            if review is None:
                offer = decision.get("spatial_baseline") or decision.get("spatial_experiment")
                if offer and offer["reason"] == UNBOUND:
                    require(frozen["original"] == {k: offer[k] for k in ("id", "reason")}, "changed unbound proposal")
                if frozen["domain"]:
                    require(offer and all(offer[k] == frozen["domain"][k]
                                          for k in ("unlocated_before", "probe_scope", "role", "reads")),
                            "lost role evidence or hidden localization")
            else:
                issued = event["action"] == {"id": review["proposed"]}
                choice = decision["task_arbitration"]["choice"]
                sponsored = issued and choice["source"] == "spatial" and choice["reason"] == review["reason"]
                outcome = dict(event=event["event_id"], status=status(event, prior, response)) if issued else None
                result = dict(before=event["before_ref"], original=basis["id"], proposed=review["proposed"],
                              changed=review["changed"], issued=issued, sponsored=sponsored, receipt=outcome)
        require(("stationary_response" in check) == (result is not None) and check.get("stationary_response") == result,
                "invented an outcome or lost the true sponsor")
        if self.version:
            self.observe(event, prior, response, check)
        return result
