"""Measure unsigned experiments and signed terminal grids separately."""
from collections import Counter, defaultdict

import numpy as np
from scripts import v22_experiment_placements as placement
from scripts.v22_step_readings import endpoint
from scripts.v22_operational import digest, require


PEERS = ("original", "unchanged", "latest", "domain_last", "final")


def verify_contrasts(issue, signed, out, changes=None, width=None):
    # Recheck the whole public image, including ports already in use.
    original = defaultdict(set)
    occupied = defaultdict(set)
    if changes is not None:
        for x, y, prior, value in changes:
            original[prior, value].add(1+x+width*y)
            occupied[prior].add(1+x+width*y)
    observed = defaultdict(set)
    for row in issue["rows"]:
        if row["final"] is not None:
            observed[row["slot"]].update(row["final"])
    for i, law in enumerate(issue["programs"], 1):
        c, a, b = law["contrast"], law["prior"], law["value"]
        actual = observed[i] - {b}
        known = set(c["known"])
        require(c["inputs"] == sorted(actual) and c["known"] == sorted(known)
                and b not in known and c["unseen"] == sorted(actual-known), "altered endpoint challenge")
        old, foreign = set(c["reference"]), set(c["foreign"])
        if c["unseen"]:
            targets = set(law["targets"])
            require(c["reference"] == sorted(old) and c["foreign"] == sorted(foreign)
                    and foreign <= targets and foreign.isdisjoint(old), "invalid endpoint partition")
            if changes is not None:
                require(old == original[a, b] and foreign == (targets & occupied[a]) - old, "wrong whole endpoint image")
            state = "extension" if old and old < targets and not foreign else "challenge"
        else:
            require(not old and not foreign, "irrelevant endpoint extension")
            state = "unsigned" if not signed else "same" if not actual else "proved"
        require(c["state"] == state, "unearned endpoint replacement")
        if out is not None:
            out["placement_endpoint_"+state] += 1


def grid(issue, forecast, prior, data, boundary):
    edits = endpoint(forecast, prior) if forecast else ()
    signed = bool(edits or forecast and forecast.get("expects_empty"))
    require(all((r["final"] is not None) == signed for r in issue["rows"]), "wrong placement coverage")
    if issue["version"] >= 10:
        verify_contrasts(issue, signed, None, edits, prior.shape[1])
    if not signed or boundary != "continuous":
        return dict(signed=signed, applied=None)
    base = np.asarray(prior).copy()
    for x, y, _, v in edits:
        base[y, x] = v
    base = base.ravel()
    actual = np.asarray(data["frame"][-1]).ravel()
    require(base.shape == actual.shape, "different placement grid")
    experiment = base.copy()
    reuse = base.copy()
    qualified = base.copy()
    for p in issue["rows"]:
        indices = np.array(p["sites"])-1
        require(p["final"] == base[indices].tolist(), "changed terminal comparator")
        if p["path"] == "withdrawn":
            continue
        experiment[indices] = p["value"]
        if p["path"] == "reuse":
            reuse[indices] = p["value"]
    if issue.get("consumer"):
        for site, v, predicted in issue["consumer"]["edits"]:
            require(1 <= site <= len(base) and qualified[site-1] == v != predicted, "invalid signed placement edit")
            qualified[site-1] = predicted
    result = dict(signed=True, applied=sum(p["path"] != "withdrawn" for p in issue["rows"]),
                original=int(np.count_nonzero(actual != base)), all=int(np.count_nonzero(actual != experiment)),
                reuse=int(np.count_nonzero(actual != reuse)))
    if issue["version"] >= 2:
        result["qualified"] = int(np.count_nonzero(actual != qualified))
    return result


def compare(counts, name, ours, base):
    if base is None:
        counts[name+"missing"] += 1
        return
    key = ("both_right" if not ours else "lost") if not base else ("won" if not ours else "both_wrong")
    counts[name+key] += 1
    counts[name+"net_positions"] += base-ours


def conditional_counts(issue, j, p, r, law, out):
    ctx = law["context"]
    state = ctx["state"]
    current = set(ctx.get("available", []))
    required = set(ctx.get("required", []))
    successor = state == "successor"
    contact = state == "contact"
    inverse = state == "reciprocal"
    if inverse:
        require(issue["version"] >= 9 and ctx["parent"] in ("ambiguous", "conflict", "conditional_ambiguity", "missing")
                and ctx["guard"] is (p["final"] is not None) and ctx["forward"] == law["program"]["sources"]
                and len(ctx["forward"]) == len(law["targets"]) > 0
                and ctx["forward"] == sorted(set(ctx["forward"])) and set(ctx["forward"]).isdisjoint(law["targets"]),
                "unsupported reciprocal image")
        out["placement_reciprocal_"+p["path"]+"_"+r["status"]] += 1
    if contact:
        gate = law["program"]["condition"]
        prior, value = law["prior"], law["value"]
        require(issue["version"] in (6, 7, 8, 9, 10, 11) and len({prior, value, ctx["via"]}) == 3 and ctx["pivots"] and
                ctx["pivots"] == sorted(set(ctx["pivots"])) and ctx["hits"] and
                ctx["hits"] == sorted(set(ctx["hits"])) and gate["eligible"] and gate["value"] == 1 and
                set(ctx["covered"]) < set(law["targets"]) and set(p["sites"]).isdisjoint(ctx["covered"]),
                "unproved contact image")
        out["placement_contact_"+p["path"]+"_"+r["status"]] += 1
    if successor:
        hits = ctx["hits"]
        gate = law["program"]["condition"]
        require(issue["version"] in (3, 4, 5, 6, 7, 8, 9, 10, 11) and hits and ctx["period"] > 0 and
                hits == list(range(hits[0], len(issue["origins"])+1, ctx["period"])) and
                len(issue["origins"])+1-hits[-1] == ctx["period"] and gate["eligible"] and
                gate["value"] == 1 and gate["deletions"][0], "unproved arrival schedule")
        out["placement_successor_"+p["path"]+"_"+r["status"]] += 1
    timing = ctx.get("timing")
    if timing is not None:
        hits, period, age = (timing[k] for k in ("hits", "period", "age"))
        gate = law["program"]["alternative"]
        count = len(issue["origins"])
        require(issue["version"] in (5, 6, 7, 8, 9, 10, 11) and state == "consistent" and not p["use"] and
                len(hits) > 1 and period > 0 and hits == list(range(hits[0], count+1, period)) and
                0 < age == count+1-hits[-1] < period and set(hits[1:]).intersection(ctx["hits"]) and
                all(g is not None for g in issue["origins"][hits[0]-1:]) and
                gate["value"] == 0 and gate["support"] and gate["deletions"][0] and
                gate["body"]["values"][gate["body"]["domain"].index([age])] == 0,
                "unverified timing alternative")
    else:
        require("alternative" not in law["program"], "detached timing test")
    repaired = state == "repaired"
    permitted = issue["version"] < 10 or law["contrast"]["state"] != "challenge"
    require(sorted(required-current) == ctx["missing"] and
            repaired == bool(ctx["misses"]) and (repaired or successor or contact) == bool(law["program"]["condition"])
            and state in ("consistent", "distinguish", "repaired", "successor", "contact", "reciprocal")
            and (state == "distinguish") == bool(ctx["missing"]) and
            p["use"] is (p["path"] == "reuse" and not ctx["missing"] and timing is None
                             and ctx.get("guard", True) and permitted), "altered incident condition")
    out["placement_context_"+state] += 1
    if issue["complete"]:
        out["placement_context_lost_permission"] += sum(not m["admitted"][j] for m in issue["masks"])
    if p["revision"] is not None:
        require(repaired and p["revision"]["problem"] != p["problem"], "inherited suspended program")
        out["placement_revision_questions"] += 1
    if r["status"] not in ("supported", "refuted"):
        return
    if state == "distinguish" or timing is not None:
        require(type(r["alternative"]) is bool and not (r["alternative"] and r["equal"]),
                "invalid distinction trial")
        choice = "plain" if r["equal"] else "guarded" if r["alternative"] else "neither"
        prefix = "placement_timing_" if timing is not None else "placement_distinguish_"
        out[prefix+choice] += 1
    else:
        require(r["alternative"] is None, "no simultaneous alternative")
    errors = r["errors"]
    prefix = "placement_qualified_" if p["use"] else "placement_held_" if p["path"] == "reuse" else None
    if prefix:
        out[prefix+"verified"] += 1
        out[prefix+"correct"] += int(not errors["predicted"])
        out[prefix+"members"] += len(p["sites"])
        out[prefix+"all_peers_wrong"] += int(not errors["predicted"] and all(errors[k] for k in PEERS))
        for key in PEERS+("cold",):
            compare(out, prefix+key+"_", errors["predicted"], errors[key])
    if repaired:
        out["placement_repaired_"+p["path"]+"_"+r["status"]] += 1


def placement_drives(issue, mode, out):
    """Match equations to programs once. Each member remains on just its original bill."""
    require(placement.placement_permitted(mode, issue), "restricted placement program")
    causes = []
    for parent in issue["obstacles"]:
        if parent["status"] != "defined":
            require(not {"trigger", "slot", "masked"}.intersection(parent), "unresolved parent claimed a program")
            continue
        trigger = placement.placement_trigger(parent)
        masked = mode == "no_"+trigger
        require(trigger == parent.get("trigger") and parent.get("masked") is masked, "wrong placement cause")
        prefix = "placement_"+trigger+"_"
        out[prefix+"defined"] += 1
        out[prefix+"masked"] += int(masked)
        if "slot" not in parent:
            continue
        index = len(causes)
        require(not masked and "deferred" not in parent and type(parent["slot"]) is int and
                parent["slot"] == index+1 <= len(issue["programs"]), "unexpected placement supplier")
        law = issue["programs"][index]
        if issue["version"] >= 11:
            obligation = parent.get("obligation")
            require(("domain" in law) == bool(obligation), "missing complete placement domain")
            if obligation:
                supplied = [k for p in issue["rows"] if p["slot"] == index+1 for k in p["sites"]]
                require(law["domain"] == digest(obligation) and law["targets"] == obligation["targets"]
                        and sorted(supplied+obligation["omitted"]) == law["targets"]
                        and 0 < len(obligation["protected"]) < len(law["targets"])
                        and set(obligation["contested"]) <= set(obligation["omitted"]),
                        "altered pre-filter domain")
                out["placement_partial_images"] += 1
                out["placement_already_signed"] += len(obligation["protected"])
        require(all(law[k] == parent[k] for k in ("prior", "value", "offset", "context")) and
                len(law["targets"]) == parent["size"], "crossed placement supplier")
        causes.append(trigger)
        out[prefix+"programs"] += 1
    require(len(causes) == len(issue["programs"]), "unattributed placement")
    return causes


def counts(q):
    h = q["placements"]
    issue, bill, whole = h["issue"], h["payments"], h["grid"]
    out = Counter(placement_commands=1, placement_rows=len(bill), placement_work=issue["spent"],
                  placement_mask_work=issue["mask_cost"], placement_programs=len(issue["programs"]),
                  placement_deletions=len(issue["masks"]), placement_completed=int(issue["complete"]))
    if issue["version"] >= 2:
        projection = placement.images.conditions.forecast_edits(
            q["before"], q["selected"], whole["signed"], issue["rows"])
        require(projection == issue["consumer"], "unsealed placement forecast")
        if projection:
            out["placement_forecast_"+projection["state"]] += 1
            out["placement_forecast_positions"] += len(projection["edits"])
    out["placement_"+issue["state"]] += 1
    require(issue["control"] is False and issue["version"] in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11) and len(issue["rows"]) == len(bill)
            and len(issue["origins"])+1 == len(h["reads"]) and h["reads"][-1] == q["before"],
            "detached placement evidence")
    if issue["version"] >= 10:
        verify_contrasts(issue, whole["signed"], out)
    drives = placement_drives(issue, q["mode"], out) if issue["version"] >= 8 else None
    for label, value in issue["cost"].items():
        out["placement_"+label] += value
    for obstacle in issue["obstacles"]:
        if "continuation" in obstacle:
            path = obstacle["continuation"]
            out["placement_successor_from_"+path["parent"]] += 1
            out["placement_successor_result_"+path["state"]] += 1
        if "contact" in obstacle:
            question = obstacle["contact"]
            require(issue["version"] in (6, 7, 8, 9, 10, 11) and question["related"] > 0 and
                    0 <= question["verified"] <= question["tried"] and
                    question["state"] in ("defined", "unresolved", "ambiguous"), "invalid incidence search")
            out["placement_contact_from_"+question["parent"]] += 1
            out["placement_contact_result_"+question["state"]] += 1
        if "deferred" in obstacle:
            choice = obstacle["deferred"]
            require(issue["version"] in (6, 7, 8, 9, 10, 11) and choice["reason"] == "same_endpoint" and choice["sites"] and
                    ((obstacle["context"]["state"] == "reciprocal" and obstacle["context"]["guard"] and
                      issue["version"] >= 9) or (obstacle["contact"]["state"] == "defined" and
                                               not obstacle["context"]["covered"])),
                    "unjustified deferral")
            out["placement_"+obstacle["context"]["state"]+"_deferred"] += 1
        out["placement_equations"] += 1
        out["placement_equation_"+obstacle["status"]] += 1
        out["placement_proposed_offsets"] += obstacle["initial"]
        out["placement_matched_offsets"] += obstacle["matched"]
    used = set(q.get("sites", ()))
    for previous in ("predictions", "recursive"):
        if previous in q:
            for row in q[previous]["issue"]["rows"]:
                used.update(row["sites"])
    delta = Counter()
    scored = set()
    slots = [i for i, law in enumerate(issue["programs"], 1) if "timing" in law.get("context", {})]
    if slots:
        out["placement_timing_programs"] += len(slots)
    contacts = [i for i, law in enumerate(issue["programs"], 1)
                if law.get("context", {}).get("state") == "contact"]
    for m in issue["masks"]:
        effects = m.get("contacts", [])
        require([c["slot"] for c in effects] == contacts, "missing or extra contact mask")
        for effect in effects:
            same, other = effect["retained"], effect["alternative"]
            require((same is None and other is None) or (type(same) is bool and type(other) is bool),
                    "invalid contact mask")
            if issue["complete"]:
                label = "undefined" if same is None else "retained" if same else "alternative" if other else "lost"
                out["placement_contact_mask_"+label] += 1
        contrasts = m.get("contrast", [])
        require([c["slot"] for c in contrasts] == slots and
                all(c["retained"] is None or type(c["retained"]) is bool for c in contrasts),
                "missing or extra timing mask")
        if issue["complete"]:
            for c in contrasts:
                key = {None: "changed", True: "retained", False: "removed"}[c["retained"]]
                out["placement_timing_mask_"+key] += 1
        require(len(m["answers"]) == len(bill), "incomplete withdrawal")
    if bill and issue["complete"]:
        require([m["origin"] for m in issue["masks"]] ==
                list(dict.fromkeys(x for x in issue["origins"] if x is not None)), "omitted origin")
    for j, (p, r) in enumerate(zip(issue["rows"], bill, strict=True)):
        law = issue["programs"][p["slot"]-1]
        raw = {k: v for k, v in p.items() if k != "binding"}
        proof = {k: v for k, v in law.items() if k != "digest"}
        key = digest([h["reads"][0], q["selected"], p["prior"], p["value"], p["offset"]])
        if law.get("context", {}).get("state") == "successor":
            key = placement.images.successor.identity(key, law["context"])
        elif law.get("context", {}).get("state") == "reciprocal":
            key = digest([key, "reciprocal"])
        elif law.get("context", {}).get("state") == "contact":
            key = digest([key, "contact", law["context"]["via"]])
        elif law["program"].get("condition"):
            key = digest([key, law["context"]["required"]])
        sites, ys = p["sites"], r["actual"]
        require(1 <= p["slot"] <= len(issue["programs"]) and key == p["problem"] == law["problem"] and
                law["digest"] == digest([q["before"], q["selected"], issue["origins"], proof])
                and r["binding"] == p["binding"] == digest([law["digest"], raw])
                and p["cold"] == p["value"] == law["value"] and p["offset"] == law["offset"]
                and sites == sorted(set(sites)) and sites and set(sites) <= set(law["targets"])
                and (not p["role"] or set(sites) <= set(p["role"])) and used.isdisjoint(sites)
                and r["group"] == q["confirmation"] and (p["final"] is not None) == whole["signed"]
                and len(ys) == (len(sites) if q["boundary"] == "continuous" else 0),
                "altered placement or duplicated member")
        used.update(sites)
        if issue["version"] >= 2:
            conditional_counts(issue, j, p, r, law, out)
        if drives is not None:
            drive = "placement_"+drives[p["slot"]-1]+"_"
            out[drive+"rows"] += 1
            out[drive+p["path"]+"_"+r["status"]] += 1
            out[drive+"members"] += len(sites)
            if p["use"]:
                out[drive+"use_"+r["status"]] += 1
        prefix = "placement_"+p["path"]+"_"
        out[prefix+"questions"] += 1
        out[prefix+r["status"]] += 1
        out[prefix+"members"] += len(sites)
        out[prefix+"new_sites"] += int(not p["role"])
        out[prefix+"moved_into_existing_role"] += int(bool(p["role"]))
        if issue["complete"]:
            out[prefix+"lost_after_removal"] += sum(m["answers"][j] != p["value"] for m in issue["masks"])
        if not ys:
            require(r["errors"] is None and r["equal"] is None, "placement crossed boundary")
            continue
        def error(v):
            if isinstance(v, list):
                return sum(x != y for x, y in zip(v, ys, strict=True))
            return None if v is None else sum(v != y for y in ys)
        errors = dict(predicted=error(p["value"]), original=error(p["reference"]), unchanged=error(p["prior"]),
                      latest=error(p["latest"]), domain_last=error(p["domain_last"]), final=error(p["final"]),
                      cold=error(p["cold"]))
        require(r["errors"] == errors, "wrong placement score")
        miss = errors["predicted"]
        if p["path"] != "withdrawn" and errors["final"] is not None:
            parts = ["all"]
            if p["path"] == "reuse":
                parts.append("reuse")
            if p.get("use"):
                parts.append("qualified")
            for part in parts:
                delta[part] += errors["final"]-miss
                scored.add(part)
        if r["status"] not in ("supported", "refuted"):
            continue
        require(r["group"] is not None and r["group"] not in issue["origins"] and
                r["separation"] == "separate" and q["mode"] != "shadow" and
                (r["status"] == "supported") == r["equal"] and (not r["equal"] or not miss),
                "unconfirmed placement gain")
        out[prefix+"verified"] += 1
        if drives is not None:
            out[drive+"verified"] += 1
            if p["use"]:
                compare(out, drive+"use_final_", miss, errors["final"])
                compare(out, drive+"use_cold_", miss, errors["cold"])
        out[prefix+"correct"] += int(not miss)
        out[prefix+"all_peers_wrong"] += int(not miss and all(errors[k] for k in PEERS))
        out[prefix+"verified_members"] += len(sites)
        out[prefix+"misses"] += miss
        for k in PEERS+("cold",):
            compare(out, prefix+k+"_", miss, errors[k])
    if whole["applied"] is not None:
        require(whole["applied"] == sum(p["path"] != "withdrawn" for p in issue["rows"]),
                "missing placement grid")
        for part in ("all", "reuse", "qualified") if issue["version"] >= 2 else ("all", "reuse"):
            require(whole["original"]-whole[part] == delta[part], "changed placement grid")
            if part in scored:
                compare(out, "placement_grid_"+part+"_", whole[part], whole["original"])
    return out


class PlacementHistory:
    def __init__(self):
        self.history = {}
        self.openings = {}

    def record(self, q, location, tally, remember):
        h = q["placements"]
        issue = h["issue"]
        require(location["event"] == q["event"] and location["before"] == q["before"],
                "crossed placement command")
        tally.update(counts(q))
        for p, r in zip(issue["rows"], h["payments"], strict=True):
            key = p["problem"]
            old = self.history.get(key)
            require(p["previous"] == (digest(old) if old else None), "changed relative authority")
            prior = None
            if issue["version"] >= 10:
                stored = old["rivals"] if p["path"] == "reuse" and old else []
                require(issue["programs"][p["slot"]-1]["contrast"]["known"] == stored,
                        "detached replacement authority")
            if p["path"] == "reuse":
                require(old and old["authorized"] and old["event"] in h["reads"] and
                        old["binding"] == p["ancestor"] and old["offset"] == p["offset"],
                        "unconfirmed relative reuse")
                i = h["reads"].index(old["event"])
                require(old["support"] == digest(h["reads"][:i]) and old["group"] == issue["origins"][i-1],
                        "detached relative history")
                proof = issue["programs"][p["slot"]-1]["program"]
                identity = [old["offset"], old["body"]]
                if issue["version"] >= 2:
                    identity.append(old["test"])
                    require(bool(old["test"]) == bool(proof["condition"]), "wrong repaired permission")
                    if old["test"]:
                        law = issue["programs"][p["slot"]-1]
                        guard = old["test"]["body"]
                        ctx = law["context"]
                        if ctx["state"] == "contact":
                            require(old["test"]["via"] == ctx["via"], "changed pivot")
                            query = [int(bool(ctx["pivots"]))]
                        elif ctx["state"] == "successor":
                            query = [len(issue["origins"])+1-ctx["hits"][-1]]
                            require(query[0] == old["test"]["period"] == ctx["period"] and
                                    old["test"]["shape"] == ctx["shape"], "changed arrival domain")
                        else:
                            query = [1]*len(old["test"]["required"])
                            require(old["test"]["required"] == ctx["required"], "altered conditions")
                        require(guard["values"][guard["domain"].index(query)] == 1, "invalid condition")
                require(p["execution"] == dict(program=digest(identity),
                        reads=len(proof["sources"]), value=old["value"]) and old["value"] == p["value"] and
                        old["body"]["values"][old["body"]["domain"].index([1])] == old["value"]+1,
                        "missing previous-program execution")
                prior = self.openings[old["binding"]]
            elif p["path"] != "withdrawn":
                require(p["execution"] is None and p["ancestor"] is None, "unearned placement grant")
            now = dict(location, binding=p["binding"], command=q["selected"], sites=p["sites"],
                       offset=p["offset"], group=r["group"], status=r["status"], errors=r["errors"])
            if issue["version"] >= 2:
                now.update(use=p["use"], revision=p["revision"], alternative=r["alternative"])
                if issue["version"] >= 8:
                    now["trigger"] = placement.placement_trigger(issue["programs"][p["slot"]-1])
                if p["revision"]:
                    earlier = self.history.get(p["revision"]["problem"])
                    require(earlier and not earlier["authorized"] and
                            {k: earlier[k] for k in p["revision"]} == p["revision"], "missing suspended parent")
                    if p["use"] and r["status"] == "supported":
                        remember("placement_conditional_reuse", dict(prior=prior, current=now))
                if r["alternative"] is not None:
                    remember("placement_distinction", dict(prior=prior, current=now))
            if r["status"] == "supported":
                self.openings[p["binding"]] = now
                if all(r["errors"][k] for k in PEERS):
                    remember("placement_"+p["path"]+"_over_peers", dict(prior=prior, current=now))
            if r["equal"] is False and prior and r["status"] != "withdrawn":
                remember("placement_restriction", dict(prior=prior, current=now))
        if q["boundary"] == "continuous":
            order = dict(reads=h["reads"], mode=q["mode"], placements=issue)
            placement.retain(self.history, order, h["payments"], q["event"])
