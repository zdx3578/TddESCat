"""Independently check the generated equality joins against public component readings."""

from collections import Counter

from scripts.v14_click_binding import click_partition, click_site
from tests.bench.v14_computation_process import action_key, canonical, digest, response_context


COLUMNS = ["relative", "cells", "pigment", "template", "previous", "point"]


def inputs(site, previous):
    if not site or site["kind"] != "object" or site["alternatives"]:
        return None
    return dict(site["component"], previous=previous, point=site["point"])


def observed(trace):
    if not trace or inputs(trace["selected"], None) is None:
        return None
    phases = [p["component"] for p in trace["phases"]]
    if not phases or not set(phases) <= {"held", "changed"}:
        return None
    return "changed" in phases


def method_service(subject, trace, event):
    task = subject[-1]
    if (task["before"] != event["before_ref"] or task["binding"] != trace["selected"]
            or task["expected"] is not True or task["window"] != "ordered_receipt"
            or trace["selected"]["point"] != action_key(event["action"])[1:]):
        raise ValueError("Joint method question lost its frozen role")
    actual = observed(trace)
    if actual is None:
        return "pending", "joint_role_unread"
    return "resolved", "joint_role_supported" if actual else "joint_role_refuted"


def project(row, fields):
    return [row[k] for k in fields]


def check_program(built, cases, failures):
    body = built["material"]
    fields = body["fields"]
    costs = [1 + sum(k in r["fields"] for r in failures) for k in COLUMNS]
    if (built["definition"] != digest(body) or not fields or not set(fields) <= set(COLUMNS)
            or fields != [k for k in COLUMNS if k in fields] or body["sources"] != list(cases)
            or body["reads"] != sorted({ref for ev, r in cases.items() for ref in (ev, r["before"])})
            or body["generator"] != dict(columns=COLUMNS, costs=costs, failures=failures)):
        raise ValueError("Joint reader used another generator, input or ancestor")
    occupied = set()
    for w in body["repairs"]:
        left, right = (cases[w[k]] for k in ("left", "right"))
        if (left["answer"] == right["answer"] or left["point"] == right["point"]
                or w["distinction"] != dict(kind="query", left=left["answer"], right=right["answer"])):
            raise ValueError("Joint reader requires opposite, independently observed responses")
        for item in (left, right):
            if occupied.intersection(item["groups"]):
                raise ValueError("Shared confirmation groups cannot certify separate repairs")
            occupied.update(item["groups"])
    if len(body["repairs"]) != 2 or [r["field"] for r in body["deletion"]] != fields:
        raise ValueError("Joint reader has incomplete repair or deletion evidence")
    for d in body["deletion"]:
        left, right = cases[d["left"]], cases[d["right"]]
        if left["answer"] == right["answer"] or [k for k in fields if left[k] != right[k]] != [d["field"]]:
            raise ValueError("Joint reader falsely claimed a necessary key")
    bindings = {}
    for row in cases.values():
        values = project(row, fields)
        entry = dict(key=values, answer=row["answer"])
        if bindings.setdefault(canonical(values), entry) != entry:
            raise ValueError("Joint reader combined contradictory paid answers")
    expected = dict(variables=[[0], [1]], ports=[2] * len(fields), facts=[dict(name="equal", ports=[2])])
    if body["bindings"] != list(bindings.values()) or body["query"] != expected:
        raise ValueError("Generated join differs from the public key relation")
    return body


def prediction(body, row):
    if body and row:
        key = project(row, body["fields"])
        return next((r["answer"] for r in body["bindings"] if r["key"] == key), None)
    return None


def check_influence(arb, frozen, prior, offers, body):
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    if not offers:
        if frozen["influence"] is not None:
            raise ValueError("Joint reader claimed an absent offer")
        return
    offer, = offers
    o = offer["subject"][-1]
    partition = click_partition(prior["frame"][-1])
    for p, site, answer in [(offer, o["binding"], True), (o["alternative"], o["alternative"]["site"], False)]:
        key = action_key(p["action"])
        if (key[0] != 6 or site != click_site(partition, key[1:], canonical)
                or prediction(body, inputs(site, frozen["previous"])) is not answer):
            raise ValueError("Joint experiment changed a role or predicted an unbound key")
    if (frozen["phase"] != "ordinary" or offer["source"] != "relation" or offer["control"]
            or o["binding"]["component"]["root"] == o["alternative"]["site"]["component"]["root"]
            or o["scope"] != frozen["release"] or o["definition"] != frozen["definition"]
            or o["context"] != frozen["context"] or o["before"] != frozen["before"]):
        raise ValueError("Unqualified joint experiment")
    others = [p for p in arb["candidates"] if p["ready"] and p is not offer]
    questions = {p["question"] for p in others}
    ready = set(arb["ranking_ready"]) & questions or questions
    alternative, _, _ = frozen_offer_ranking(
        others, ready, arb["service_index"], priority=frozen_history_priority(arb) & questions,
        compatible=arb.get("service_vote_version") == 1, arbitration=arb)
    from scripts.v21_source_routes import alternative as replay_alternative
    alternative = replay_alternative(arb, "joint_method", alternative)
    question = offer["question"]
    expected = dict(question=question, action=offer["action"], participating=question in arb["served"],
                    primary=question == arb["choice"]["question"], without=alternative["action"],
                    without_question=alternative["question"], changed=alternative["action"] != frozen["action"])
    if frozen["influence"] != expected:
        raise ValueError("Joint experiment changed its no-method alternative")


class JointMethodAudit:
    def __init__(self):
        self.epochs = {}
        self.counts = Counter()

    def verify(self, session, decision, check, event, prior, prior_action, groups, *, raw_dispatch=False):
        version = session.get("joint_role_method_version", 0)
        menu = tuple(sorted(prior["available_actions"]))
        previous = action_key(prior_action)
        required = bool(version and not raw_dispatch and not session["frozen"]
                        and 6 in menu and len(menu) > 1 and previous[0] != 7)
        arb = decision.get("task_arbitration") or {}
        offers = [p for p in arb.get("candidates", ()) if p["reason"] == "test_joint_role_method"]
        if (type(version) is not int or version not in (0, 1) or required != ("joint_role_method" in decision)
                or required != ("joint_role_method" in check) or offers and not required):
            raise ValueError("Joint role method escaped its original dispatch contract")
        if not required:
            return
        f, r = decision["joint_role_method"], check["joint_role_method"]
        ref, before = event["event_id"], event["before_ref"]
        trace = check.get("click_binding")
        site = trace and trace["selected"]
        actual = observed(trace)
        row = inputs(site, previous)
        if f["withdrawal"]:
            if f["withdrawal"]["reason"] != "lost_ancestor":
                raise ValueError("Unknown joint method retirement")
            self.epochs.pop(menu, None)
        epoch = self.epochs.setdefault(menu, dict(cases={}, phase="induction", failures=[], holdout=[]))
        body = epoch.get("body")
        definition = body and digest(body)
        phase = epoch["phase"]
        expected = prediction(body, row)
        compare = dict(original=None, order=None, reuse=None, generated=expected) if row and body else None
        if (f["version"] != 1 or f["menu"] != list(menu) or f["before"] != before or f["previous"] != previous
                or f["site"] != site or f["action"] != event["action"] or f["context"] != response_context(prior)
                or f["phase"] != phase or f["definition"] != definition or f["expected"] is not expected
                or f["compare"] != compare or f["release"] != epoch.get("release")
                or r["event"] != ref or r["phase"] != phase or r["definition"] != definition):
            raise ValueError("Joint method changed a frozen prediction or its phase")
        check_influence(arb, f, prior, offers, body)
        self.counts["offered"] += len(offers)
        self.counts["changed_command"] += int(bool(offers and f["influence"]["changed"]))
        cases = epoch["cases"]
        origins = {groups.get(before), groups.get(ref)}
        used = {g for r0 in cases.values() for g in r0["groups"]}
        failed = expected is not None and expected is not actual and actual is not None
        if actual is not None and r["actual"] is not actual:
            raise ValueError("Joint answer disagrees with the ordered component trace")
        if not site:
            status = "not_dispatched"
        elif actual is None:
            status = "unread"
        elif r["status"] == "withdrawn" and r["withdrawal"]["reason"] == "lost_ancestor":
            self.epochs.pop(menu)
            status = "withdrawn"
        elif None in origins:
            if failed:
                self.epochs.pop(menu)
            status = "missing_origin"
        elif failed or not body:
            if failed:
                epoch["failures"].append(dict(definition=definition, event=ref, fields=body["fields"]))
                if r["withdrawal"] != dict(definition=definition, release=epoch.get("release"), reason="refuted"):
                    raise ValueError("Contradicted joint method retained its release")
                epoch.update(phase="induction", release=None, body=None, holdout=[])
            cases[ref] = dict(row, before=before, groups=origins, answer=actual)
            generation = r.get("generation")
            if generation and generation["status"] == "generated":
                epoch.update(body=check_program(generation, cases, epoch["failures"]), phase="selection")
            status = "refuted" if failed else generation["status"] if generation else "unseparated"
        elif expected is None:
            status = "new_key"
        elif origins & used:
            status = "shared_ancestor"
        elif phase == "ordinary":
            status = "supported"
        else:
            cases[ref] = dict(row, before=before, groups=origins, answer=actual)
            if phase == "selection":
                epoch.update(phase="holdout", selection=ref)
                status = "selected"
            else:
                opposite = next((ev for ev in epoch["holdout"] if cases[ev]["answer"] != actual
                                 and cases[ev]["point"] != row["point"]), None)
                epoch["holdout"].append(ref)
                status = "needs_opposite_holdout"
                if opposite:
                    witness = [opposite, ref]
                    reads = sorted({item for ev, fact in cases.items() for item in (ev, fact["before"])})
                    origin = dict(kind="joint_role_method", definition=definition,
                                  selection=epoch["selection"], witness=witness)
                    release = "joint-role/" + digest(dict(menu=list(menu), origin=origin, reads=reads))
                    if (r["new_solution"] is not True or r["lost"] is not False or r["witness"] != witness
                            or r["reads"] != reads or r["release"] != release):
                        raise ValueError("Joint method lacks opposite, independent held-out answers")
                    epoch.update(phase="ordinary", release=release)
                    status = "certified"
        if status != r["status"]:
            raise ValueError("Joint method status disagrees with public receipts")
        self.counts[status] += 1
