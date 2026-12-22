"""Follow each level transition to its first confirmed public consumer."""

from scripts.v14_click_binding import checked_click_binding
from scripts.v14_public_prefix import receipt_boundary
from scripts.v21_scoped_claims import receipt_root, service_results
from scripts.v21_stationary_opportunities import StationaryCensus, UNBOUND


def require(ok, message):
    if not ok:
        raise ValueError("Level handoff " + message)


def spatial_read(decision, check, event, prior, response, receipt):
    from scripts.v14_public_validation import spatial_role_binding

    choice = decision["task_arbitration"]["choice"]
    if choice["source"] != "spatial" or choice["reason"] != UNBOUND:
        return None
    offer = decision.get("spatial_experiment")
    frozen = decision.get("stationary_input")
    if not frozen:
        return dict(status="unrecorded_template")
    # A new level has no local trials. Rebuild the scope from the template,
    # the *current* frame, this menu and this predecessor.
    StationaryCensus().rebuild(frozen, event, prior, receipt)
    domain = frozen["domain"]
    before = event["before_ref"]
    require(domain and domain["reads"] and domain["reads"][-1] == before
            and domain["unlocated_before"] == 0 and choice["control"] is False
            and offer and offer["destination"] is None and offer["reason"] == UNBOUND
            and offer["id"] == event["action"]["id"] == frozen["original"]["id"]
            and all(offer[k] == domain[k] for k in ("reads", "role", "unlocated_before", "probe_scope"))
            and choice["subject"] == [UNBOUND, domain["role"], domain["probe_scope"]],
            "carried an unbound action, old destination or old localization into the next level")
    templates = [domain["template"], *domain["orientations"]]
    start = spatial_role_binding(prior["frame"][-1], templates)[1]
    require(start and start["point"] == domain["role"], "missing unique role on new frame")
    result = dict(status="rebound", templates=len(templates), reads=domain["reads"],
                  origin=start["point"], permission=False, paid=None)
    if receipt_boundary(event, prior, response) != "continuous":
        return result
    bindings = [spatial_role_binding(frame, templates)[1] for frame in response["frame"]]
    final = bindings[-1]
    if not final:
        # A pose first discovered *after* dispatch cannot justify that dispatch.
        result["status"] = "landing_not_readable_with_original_template"
        return result
    first = next((b["point"] for b in bindings if b and b["point"] != start["point"]), final["point"])
    expected = dict(event=event["event_id"], after=final["point"], first_landing=first,
                    orientation_before=start["orientation"], orientation_after=final["orientation"],
                    continuable=response["state"] == "NOT_FINISHED")
    require(check.get("spatial_feedback") == expected, "wrong first spatial receipt")
    result["paid"] = expected
    return result


def first_reader(boundary, decision, check, event, prior, response, receipt, uses, *, verified=None):
    ref, before = event["event_id"], event["before_ref"]
    require(boundary["event"] == before == decision["before_ref"]
            and boundary["level"] == prior["levels_completed"] and prior["state"] == "NOT_FINISHED"
            and boundary["menu"] == sorted(prior["available_actions"])
            and prior["game_id"] == response["game_id"] and prior["guid"] == response["guid"]
            and decision["action"] == event["action"] and event["action"]["id"] in boundary["menu"],
            "stale predecessor, menu or action")
    ballot = decision.get("task_arbitration")
    if not ballot or not uses:
        return dict(event=ref, sequence=event["sequence"], action=event["action"], status="no_service_contract")
    choice = ballot["choice"]
    primary = choice["question"]
    candidates = ballot["candidates"]
    # The level is part of the metered scene. Its paid reverse trial must
    # precede adoption within *that* scene. A transferable shape alone has
    # neither a current move nor a payment on the first new-level decision.
    require(not any(c.get("return_receipt") or c.get("metered_offer") for c in (*candidates, choice))
            and "motion_application" not in check.get("scoped_settlement", {}),
            "post-boundary motion carries an old paid trial")
    require(choice["action"] == event["action"] and primary in ballot["served"]
            and any(all(c[k] == choice[k] for k in ("question", "action", "source", "reason", "control"))
                    for c in candidates), "no eligible sponsor for first command")
    answered = check["question_settlement"]["questions"]
    controls = check.get("control_qualifications", ())
    if not controls and check.get("control_qualification"):
        controls = [check["control_qualification"]]
    by_reader = {c["question"]: c for c in controls}
    require(len(by_reader) == len(controls), "duplicated validation")
    services = service_results(uses["services"], answered, by_reader, check.get("control_components", ()), ref)
    settled = check["scoped_settlement"]
    require(receipt_root(event) == settled["root"] and services == settled["services"]
            and sorted(ballot["served"]) == sorted(s["reader"] for s in services),
            "first receipt lost a reader, purpose or source")
    own, = (a for a in answered if a["question"] == primary)
    require(own["source"] == choice["source"] and own["event"] == ref, "misattributed answer")
    if verified is not None and primary in verified:
        require(tuple(verified[primary]) == (own["status"], own["reason"]), "changed first answer")
    click = None
    if event["action"]["id"] == 6 and "click_binding_domain" in decision:
        grid = {}
        trace = checked_click_binding(decision, check, event, prior, response, required=True, grid_report=grid)
        click = dict(point=trace["selected"]["point"], kind=trace["selected"]["kind"],
                     partition=trace["partition"], grid=grid.get("evidence"))
    spatial = spatial_read(decision, check, event, prior, response, receipt)
    operator = decision.get("response_operator")
    if operator:
        require(operator["before"] == before, "old operator origin")
        if operator["status"] == "unseen":
            require(not operator["sources"] and not operator["parts"], "unseen operator acquired old movement")
    return dict(event=ref, sequence=event["sequence"], status="observed", root=settled["root"],
                action=event["action"], source=choice["source"], reason=choice["reason"], reader=primary,
                answer=own["status"], outcome=own["reason"], independently_checked=verified is not None and primary in verified,
                candidates=len(candidates), control_candidates=sum(c["control"] for c in candidates),
                primary_control=choice["control"], readers=len(services), adopted_proofs=len(decision["adopted_proofs"]),
                control_receipts=[{k: r.get(k) for k in ("question", "status", "grant", "admitted", "participation")}
                                  for r in controls],
                operator=operator and dict(status=operator["status"], reads=operator["sources"]),
                click=click, spatial=spatial)


class LevelHandoffs:
    def __init__(self):
        self.rows = []
        self.pending = None

    def observe(self, event, prior, response, receipt, *, decision=None, check=None, uses=None, verified=None):
        if self.pending is not None:
            row = self.pending
            require(event["sequence"] > row["sequence"] and event["before_ref"] == row["event"],
                    "skipped first successor")
            if event["action"]["id"] == 0:
                row["status"] = "reset_before_service"
            else:
                row["consumer"] = first_reader(row, decision, check, event, prior, response, receipt, uses,
                                               verified=verified)
                row["status"] = row["consumer"]["status"]
            self.pending = None
        if receipt_boundary(event, prior, response) == "level_boundary":
            terminal = response["state"] != "NOT_FINISHED"
            row = dict(event=event["event_id"], sequence=event["sequence"], before=event["before_ref"],
                       old_level=prior["levels_completed"], level=response["levels_completed"],
                       old_menu=sorted(prior["available_actions"]), menu=sorted(response["available_actions"]),
                       status="terminal" if terminal else "awaiting_first_command", consumer=None)
            self.rows.append(row)
            if not terminal:
                self.pending = row

    def report(self):
        return dict(boundaries=len(self.rows), paid=sum(r["status"] == "observed" for r in self.rows),
                    waiting=sum(r["status"] == "awaiting_first_command" for r in self.rows), rows=self.rows)
