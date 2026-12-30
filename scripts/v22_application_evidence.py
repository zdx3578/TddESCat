"""Score exactly the sealed application, including the missing peers."""
from collections import Counter

import numpy as np

from scripts.v22_operational import digest, require
from scripts import v22_experiment_challenges as experiments
from scripts.v22_step_readings import endpoint
from scripts import v22_experiment_transport as projection
from scripts import v22_experiment_scope as scoped, v22_experiment_applications as apps

PEERS = ("original", "unchanged", "latest", "domain_last", "final")


def grid(issue, forecast, frame, data, boundary):
    """A paired diagnostic. Never replace a declined terminal forecast."""
    before = np.asarray(frame)
    edits = endpoint(forecast, before)
    signed = bool(edits or forecast["expects_empty"])
    require(all((r["final"] is not None) == signed for r in issue["rows"]), "wrong endpoint coverage")
    if not signed or boundary != "continuous":
        return dict(signed=signed, applied=None)
    initial = before.copy()
    for x, y, _, value in edits:
        initial[y, x] = value
    original = initial.ravel()
    actual = np.asarray(data["frame"][-1]).ravel()
    proposal = original.copy()
    require(actual.shape == original.shape, "different terminal grid")
    count = 0
    for p in issue["rows"]:
        sites = np.asarray(p["sites"])-1
        require(p["final"] == original[sites].tolist(), "substituted original prediction")
        use = p["application"]["use"]
        if use is not None:
            count += 1
            proposal[sites] = use["value"]
    return dict(signed=True, applied=count, changed=int(np.count_nonzero(original != proposal)),
                original=int(np.count_nonzero(original != actual)), misses=int(np.count_nonzero(proposal != actual)))


def compare(result, label, current, base):
    prefix = "application_"+label+"_"
    if base is None or current is None:
        result[prefix+("missing" if base is None else "unanswered")] += 1
        return
    result[prefix+"compared"] += 1
    result[prefix+"improved"] += int(current == 0 and base > 0)
    result[prefix+"regressed"] += int(current > 0 and base == 0)
    result[prefix+"positions"] += base-current


def challenge_counts(counts, row, paid, mode):
    trial = row["challenge"]
    observation = paid["challenge"]
    labels, separation = paid["actual"], paid["application"]["separation"]
    expected = experiments.measure(trial, labels, separation, mode)
    if paid["application"].get("status") == "withdrawn" and expected:
        expected.update(verdict="withdrawn", survivor=None, broken=None)
    require(observation == expected, "changed comparison receipt")
    if paid["application"].get("status") not in ("withdrawn", "refuted") and mode not in (
            "no_retention", "no_discovery", "shadow"):
        counts["application_precautionary_restrictions"] += sum(
            u["state"] == "usable" and any(y != u["value"] for y in labels)
            for u in row["application"].get("probes", ()))
    if not trial:
        return
    counts["application_challenge_"+trial["status"]] += 1
    if trial["status"] == "incomplete":
        return
    current = trial["cases"][0]
    values = current["values"]
    pairs = len(values)*(len(values)-1)//2
    require(trial["control"] is False and values == sorted(set(values)) and pairs == trial["pairs"] and
            not current["rows"] and not current["hidden"] and
            len(trial["programs"]) == len(current["routes"]) == len(values), "changed experimental scope")
    for y, entry, path in zip(values, trial["programs"], current["routes"], strict=True):
        program, support = entry["program"], entry["support"]
        require(program["body"]["values"] == [y] and program["body"]["restricted"] is True
                and path["row"] in support and program["input"] == path["inputs"] and
                len(path["deletions"]) == len(path["inputs"]), "unbound competing program")
    counts["application_challenge_pairs"] += pairs
    counts["application_challenge_cases"] += len(trial["cases"])
    counts["application_challenge_new_values"] += len(trial["addition"])
    counts["application_challenge_verdict_"+observation["verdict"]] += 1
    if observation["broken"] is not None:
        counts["application_challenge_broken"] += observation["broken"]
        if observation["survivor"] and values[observation["survivor"]-1] in trial["addition"]:
            counts["application_challenge_new_survived"] += 1
    use = row["application"]["use"]
    if use:
        counts["application_challenge_other_answers"] += int(len(values) > 1)
        for test in trial["tests"]:
            if use["value"] not in trial["cases"][test["case"]-1]["values"]:
                counts["application_challenge_lost_"+test["kind"]] += 1


def scope_counts(counts, diagram, row, paid, mode):
    claim = row["scope"]
    result = paid["scope"]
    if not claim:
        require(result is None, "unsealed scope result")
        return
    require(diagram and diagram["status"] == "reconstructed" and paid["application"]["separation"] != "separate",
            "scope is not a distinct terminal request")
    counts["application_scope_"+claim["status"]] += 1
    if claim["status"] not in ("tested", "outside"):
        require(result is None, "paid a blocked subproblem")
        return
    require(result and not claim["control"] and not result["credit"] and
            result == scoped.measure(claim, paid["actual"], result["separation"], mode),
            "altered scoped test or duplicated credit")
    if result["separation"] == "separate":
        require(paid["group"] and paid["group"] not in diagram["origins"] and
                paid["application"]["separation"] == "unknown" and all(
                    row["origins"][i-1] for i in claim["exact"]), "dependent projection")
    counts["application_scope_outcome_"+result["verdict"]] += 1
    if claim["status"] == "outside":
        require(len(claim["values"]) > 1 and claim["constant"] in claim["values"],
                "no distinguishing question")
        counts["application_scope_extension_addresses"] += sum(v != claim["constant"] for _, v in claim["copies"])
    else:
        for value, term in zip(claim["values"], claim["programs"], strict=True):
            body = term["program"]["body"]
            require(body["restricted"] and len(body["domain"]) == 1 and body["values"] == [value] and term["support"]
                    and set(term["support"]) <= set(claim["exact"]), "unbounded scoped commitment")


def transport_counts(counts, trial, p, r):
    claim, result = p["transport"], r["transport"]
    if not claim:
        require(result is None, "unexpected transport receipt")
        return
    path = claim["path"]
    counts["application_transport_"+path] += 1
    counts["application_transport_work"] += claim["spent"]
    if "routes" not in claim:
        require(result is None and path in ("unassigned", "unread", "incomplete"), "unsupported transport")
        return
    detail = trial["recursive"]["issue"]
    roles = claim["routes"]
    values = sorted({x["proof"]["value"] for x in roles if x["proof"]["status"] == "defined"})
    active = [x for x in roles if x["usable"]]
    require(not detail["definitions"][p["index"]-1]["exact"] and not p["application"]["use"]
            and claim["control"] is False and trial["selected"][0] == 6
            and all(list(c) != list(trial["selected"]) and c[0] == 6 for c in claim["commands"])
            and len(claim["commands"]) == len(p["sources"]) and all(p["origins"])
            and [x["role"] for x in roles] == ["owner", "closure"]
            and [x["origin"] for x in claim["deletions"]] == list(dict.fromkeys(p["origins"]))
            and values == claim["values"] and claim["value"] == (values[0] if len(values) == 1 else None)
            and all(not x["proof"]["eligible"] and x["without"] == roles[1-j]["proof"]["value"]
                    for j, x in enumerate(roles)), "changed command quotient")
    separation = r["application"]["separation"]
    if detail["basis"]:
        require(detail["basis"]["status"] == "reconstructed", "incomplete role basis")
        if trial["boundary"] == "continuous" and r["group"] is not None and separation != "overlap":
            separation = "separate"
    expected = projection.measure(claim, r["actual"], separation, trial["mode"])
    require(result == expected or result == dict(expected, status="withdrawn"), "changed transport observation")
    counts["application_transport_result_"+result["status"]] += 1
    if path not in ("trial", "reuse"):
        return
    require(len(values) == 1 and (path == "reuse") == bool(active), "no unique role")
    name = "transport_"+path
    counts["application_"+name+"_obligations"] += len(claim["deletions"])
    counts["application_"+name+"_alternatives"] += int(all(x["without"] == values[0] for x in roles))
    if result["status"] not in ("supported", "refuted"):
        return
    require(result["separation"] == "separate" and r["group"] is not None and
            r["group"] not in p["origins"], "dependent transport receipt")
    counts["application_"+name+"_verified"] += 1
    counts["application_"+name+"_correct"] += int(not result["misses"])
    counts["application_"+name+"_positions"] += len(r["actual"])
    counts["application_"+name+"_errors"] += result["misses"]
    for k in PEERS:
        compare(counts, name+"_"+k, result["misses"], r["errors"][k])
    counts["application_"+name+"_all_peers_wrong"] += int(
        not result["misses"] and all(r["errors"][k] for k in PEERS))


def application_counts(trial):
    outcome = Counter()
    detail = trial.get("recursive")
    if not detail or "grid" not in detail:
        return outcome
    h, bill, whole = detail["issue"], detail["payments"], detail["grid"]
    require(h["control"] is False and h["rows"] and len(h["rows"]) == len(bill), "unpriced finite use")
    outcome.update(application_commands=1, application_requests=len(h["requests"]),
                   application_masks=len(h["masks"]), application_elapsed_ns=h["cost"]["elapsed_ns"],
                   application_allocated=h["cost"]["allocated"], application_compile_ns=h["cost"]["compile_ns"])
    charged = set(trial.get("sites", ()))
    if "predictions" in trial:
        for row in trial["predictions"]["issue"]["rows"]:
            charged.update(row["sites"])
    questions = set()
    count = difference = changed = 0
    for p, r in zip(h["rows"], bill, strict=True):
        request = h["requests"][p["index"]-1]
        raw = {k: v for k, v in p.items() if k != "binding"}
        a, b = p["application"], r["application"]
        sites, labels = p["sites"], r["actual"]
        require(p["binding"] == r["binding"] == digest([trial["before"], trial["selected"], request, raw])
                and r["group"] == trial["confirmation"] and a["control"] is False and p["problem"] not in questions
                and (p["final"] is not None) == whole["signed"] and sites and sorted(set(sites)) == sites
                and charged.isdisjoint(sites) and len(labels) == (len(sites) if trial["boundary"] == "continuous" else 0),
                "missing or duplicated finite use")
        questions.add(p["problem"])
        charged.update(sites)
        answer = a["use"]
        outcome["application_questions"] += 1
        outcome["application_sites"] += len(sites)
        outcome["application_"+a["path"]] += 1
        outcome["application_paid_"+b["status"]] += 1
        outcome["application_visibility_"+str(b["separation"])] += 1
        outcome["application_revisits"] += int(a["revisit"] is not None)
        outcome["application_cold_"+request["cold"]["status"]] += 1
        outcome["application_candidates"] += int(bool(a["values"]))
        outcome["application_revoked"] += sum(t["state"] == "conflict" for t in a["probes"])
        if answer is not None:
            count += 1
            kind = answer["program"]["kind"]
            require(answer["sources"] == [p["sources"][j-1] for j in answer["support"]]
                    and answer["sources"] and answer["identity"] == digest(answer["program"]),
                    "changed finite use identity")
            outcome["application_program_"+kind] += 1
            outcome["application_used_members"] += len(sites)
            outcome["application_explicit"] += int(p["explicit"])
        if "transport" in p:
            transport_counts(outcome, trial, p, r)
        if "scope" in p:
            scope_counts(outcome, h["basis"], p, r, trial["mode"])
        if "challenge" in p:
            challenge_counts(outcome, p, r, trial["mode"])
        if not labels:
            require(b["misses"] is None and b["cold"] is None and r["errors"] is None, "outcome across reset")
            continue
        def misses(v):
            return None if v is None else sum(v != x for x in labels)
        errors = dict(original=misses(p["reference"]), unchanged=misses(p["prior"]),
                      latest=misses(p["latest"]), domain_last=misses(request["answers"][-1]),
                      final=None if p["final"] is None else sum(x != y for x, y in zip(labels, p["final"], strict=True)))
        current = misses(answer["value"]) if answer else None
        require(current == b["misses"] and b["cold"] == misses(a["cold"]) and
                all(r["errors"][k] == v for k, v in errors.items()), "changed finite gain")
        for name, wrong in errors.items():
            compare(outcome, name, current, wrong)
        compare(outcome, "cold", current, b["cold"])
        kinds = ["relation", "factor", "expression"]
        if "products" in h:
            kinds.append("product")
            extra = h["products"][p["index"]-1]
            if extra:
                outcome["application_product_"+extra["status"]] += 1
        relation, factor = a["families"][:2]
        require([e["kind"] for e in a["families"]] == kinds and
                a["shared"] == sorted(set(relation["rows"]).intersection(factor["rows"])), "false independent support")
        if len(factor["image"]) == 1 and factor["image"] == relation["image"]:
            outcome["application_two_families"] += 1
            outcome["application_shared"] += int(bool(a["shared"]))
        if a["revisit"] is not None and len(factor["image"]) == 1:
            value = misses(factor["image"][0])
            compare(outcome, "recomputed_final", value, errors["final"])
            compare(outcome, "recomputed_original", value, errors["original"])
        if current is None:
            continue
        if errors["final"] is not None:
            difference += errors["final"]-current
            changed += sum(x != answer["value"] for x in p["final"])
        outcome["application_answered"] += 1
        outcome["application_correct"] += int(current == 0)
        outcome["application_errors"] += current
        outcome["application_mixed"] += int(len(set(labels)) > 1)
        other = next(f["retained"] for f in a["families"] if f["kind"] == kind)
        outcome["application_without_family_same"] += int(answer["value"] == other)
        if b["status"] in ("supported", "refuted"):
            require(b["separation"] == "separate" and (b["status"] == "supported") == (current == 0)
                    and trial["mode"] != "shadow", "unsupported finite permission")
            outcome["application_confirmed"] += 1
            for name, wrong in errors.items():
                compare(outcome, "confirmed_"+name, current, wrong)
            compare(outcome, "confirmed_cold", current, b["cold"])
    outcome["application_used"] += count
    if whole["applied"] is not None:
        require(whole["applied"] == count and whole["original"]-whole["misses"] == difference
                and whole["changed"] == changed, "wrong terminal substitution")
        if count:
            compare(outcome, "grid", whole["misses"], whole["original"])
            outcome["application_grid_changed"] += int(bool(changed))
        for name in ("trial", "reuse"):
            # These sites have been proven disjoint. Substitute the
            # precommitted answers in a separate copy of the signed grid.
            jobs = [r["errors"]["final"]-r["transport"]["misses"] for p, r in zip(h["rows"], bill, strict=True)
                    if (p.get("transport") or {}).get("path") == name]
            if jobs:
                errors = whole["original"]-sum(jobs)
                require(errors >= 0, "impossible transport gain")
                compare(outcome, "transport_"+name+"_grid", errors, whole["original"])
    return outcome


class ApplicationHistory:
    """Follow grants across five-step boundaries. A prefix match confers no right."""

    def __init__(self):
        self.bindings = {}
        self.last = {}
        self.restricted = {}
        self.paid = set()
        self.projections = {}

    def record_transport(self, q, p, r, now, counts, remember, keep):
        m = r.get("transport")
        if not m or m["status"] == "withdrawn":
            return
        t = p["transport"]
        claim = q["recursive"]["issue"]
        answers = claim["requests"][p["index"]-1]["answers"]
        confirmed = m["status"] in ("supported", "refuted")
        if confirmed:
            pair = (r["group"], p["problem"])
            require(pair not in self.paid, "duplicated projected role")
            self.paid.add(pair)
        for route in t["routes"]:
            old = self.projections.get(projection.lookup(p, route))
            require((digest(old) if old else None) == route["previous"], "unbound role history")
            if not route["usable"]:
                continue
            require(old and old["authorized"] and old["binding"] == route["ancestor"]
                    and old["event"] in p["sources"] and old["value"] == route["proof"]["value"],
                    "unconfirmed command transport")
            i = p["sources"].index(old["event"])
            require(p["origins"][i] == old["group"] and i+1 in route["proof"]["support"]
                    and old["command"] == t["commands"][i] and old["value"] == answers[i]
                    and i >= old["checked"] and
                    old["support"] == digest([p["sources"][:old["checked"]], answers[:old["checked"]]]),
                    "altered transport source")
        if t["path"] in ("trial", "reuse"):
            witness = dict(now, path=t["path"], status=m["status"], value=t["value"], errors=r["errors"],
                           misses=m["misses"], command=q["selected"], control=False,
                           parents=[x["ancestor"] for x in t["routes"] if x["usable"]])
            remember("application_transport_"+t["path"], witness)
        if keep and q["boundary"] == "continuous":
            projection.retain(self.projections, p, r, answers, q["event"], q["selected"])

    def record_trial(self, q, p, r, key, now, counts, remember, keep):
        """A winner is a source for a future call. Only a prior use has a score."""
        a, m = p["application"], r["application"]
        arm, use, group = a["experiment"], a["use"], r["group"]
        measured = m["status"] in ("supported", "refuted")
        scope = r["scope"]
        if arm:
            prev = self.bindings.get(a["ancestors"][-1]) if a["ancestors"] else None
            require(arm in ("scope", "challenge") and keep and a["path"] == "reuse" and prev
                    and prev["key"] == key and prev["event"] in p["sources"] and prev["identity"] == use["identity"]
                    and prev["installed"].get("experiment") == arm and prev["installed"].get("guard") == a["guard"]
                    and a["cold"] is None,
                    "trial not bound to a prior tested key")
            counts["application_trial_reused"] += 1
            counts["application_trial_missing_at_dispatch"] += int(a["cold"] is None)
            scoped = (scope and p["scope"]["status"] == "tested" and scope["separation"] == "separate"
                      and scope["verdict"] in ("supported", "neither", "mixed"))
            if measured or scoped:
                require(group and prev["group"] != group and group not in p["origins"] and
                        (group, key) not in self.paid and r["actual"], "dependent single-key reuse")
                if not measured:
                    self.paid.add((group, key))
                counts["application_trial_reuse_checked"] += 1
                counts["application_trial_reuse_correct"] += int(m["misses"] == 0)
                for k in PEERS:
                    compare(counts, "trial_"+k, m["misses"], r["errors"][k])
                compare(counts, "trial_cold", m["misses"], m["cold"])
                remember("application_trial_reuse", dict(first=prev["installed"], use=now, errors=r["errors"],
                                                         misses=m["misses"], cold=m["cold"]))
        if measured or not keep or m["status"] == "withdrawn" or q["boundary"] != "continuous":
            return
        grant = apps.next_grant(p, r, q["event"])
        if not grant:
            return
        if not arm:
            require((group, key) not in self.paid, "duplicate single-key trial")
            self.paid.add((group, key))
        identity = digest(grant["program"])
        installed = dict(now, experiment=grant["experiment"], identity=identity, status="tested", guard=grant["guard"])
        self.bindings[p["binding"]] = dict(installed=installed, event=q["event"], key=key, group=group,
                                            identity=identity, strong=False, loss=None)
        counts["application_trial_installed"] += 1
        remember("application_trial_installed", installed)

    def record(self, q, location, counts, remember):
        detail = q["recursive"]
        if "grid" not in detail:
            return
        require(q["event"] == location["event"] and q["before"] == location["before"], "crossed terminal application")
        counts.update(application_counts(q))
        for p, r in zip(detail["issue"]["rows"], detail["payments"], strict=True):
            key = p["problem"], tuple(q["selected"])
            a, m = p["application"], r["application"]
            use, group = a["use"], r["group"]
            keep = q["mode"] not in ("no_retention", "shadow", "no_discovery")
            previous = self.last.get(key) if keep else None
            require(a["revisit"] == previous and (not previous or previous in p["sources"]),
                    "detached previous application")
            if keep and q["boundary"] == "continuous" and m["status"] != "withdrawn":
                self.last[key] = q["event"]
            now = dict(location, binding=p["binding"], problem=p["problem"], sites=p["sites"],
                       path=a["path"], status=m["status"], group=group, identity=use and use["identity"])
            if "transport" in p:
                self.record_transport(q, p, r, now, counts, remember, keep)
            if "experiment" in a:
                counts["application_trial_diverged"] += sum(t["state"] == "diverged" for t in a["probes"])
                counts["application_trial_deferred"] += int(bool(p["domains"] and p["domains"]["status"] == "incomplete"))
                if a["experiment"]:
                    now.update(experiment=a["experiment"], guard=a["guard"])
                self.record_trial(q, p, r, key, now, counts, remember, keep)
            remember("application_"+a["path"], now)
            if m["status"] not in ("supported", "refuted"):
                continue
            require(group is not None and (group, key) not in self.paid and group not in p["origins"],
                    "duplicate or dependent application")
            self.paid.add((group, key))
            previous_proof = None
            if a["path"] == "reuse":
                previous_proof = self.bindings.get(a["ancestors"][-1]) if a["ancestors"] else None
                require(previous_proof and previous_proof["key"] == key and previous_proof["group"] != group
                        and previous_proof["identity"] == now["identity"] and previous_proof["event"] in p["sources"],
                        "unconfirmed finite reuse")
                counts["application_repeat_confirmed"] += 1
            if not keep:
                continue
            if m["status"] == "refuted":
                self.restricted[key] = now
                remember("application_loss", now)
                continue
            strong = all(r["errors"][k] is not None and r["errors"][k] > 0 for k in PEERS)
            if strong:
                counts["application_strong"] += 1
                remember("application_strong", dict(now, cold=m["cold"], errors=r["errors"]))
                counts["application_strong_cold_"+("missing" if m["cold"] is None else
                       "equal" if not m["cold"] else "different")] += 1
            if previous_proof:
                if previous_proof["loss"] is not None:
                    counts["application_restored"] += 1
                    remember("application_restored", dict(loss=previous_proof["loss"],
                             reproof=previous_proof["installed"], reuse=now, strong=strong, cold=m["cold"]))
                    self.restricted.pop(key, None)
                if previous_proof["strong"] and strong:
                    counts["application_repeated_strong"] += 1
                    remember("application_repeated_strong", dict(prior=previous_proof["installed"], use=now))
            loss = self.restricted.get(key) if a["path"] == "reproof" else None
            if loss and loss["identity"] == now["identity"]:
                loss = None
            self.bindings[p["binding"]] = dict(installed=now, event=q["event"], key=key, group=group,
                                                 identity=now["identity"], strong=strong, loss=loss)
