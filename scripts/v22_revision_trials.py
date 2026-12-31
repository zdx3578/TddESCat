"""Rebuild revision ballots, endpoint commitments and independent receipts."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256

import numpy as np

from scripts import v22_motion_revisions as motion
from scripts.v22_motion_relations import relation_revision
from scripts.v22_operational import action, digest, require

REASON = "test_revision_alternatives"
KEY = "revision/use/"
PAID = {"distinguished", "refuted", "supported"}


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    src = "julia/TddESCat/src/"
    tags = {src+"RevisionTrials.jl": b"function proposal(",
            src+"RevisionReceipts.jl": b"function observe_prediction(",
            src+"ExperimentSearch.jl": b"T.RevisionTrials.proposal(",
            src+"OnlineDriver.jl": b"TddESCat.RevisionTrials.ballot(",
            src+"ExperimentPayment.jl": b"T.RevisionTrials.retain!(",
            src+"ActionAgenda.jl": b"without_source(:revision_experiment)",
            src+"QuestionContracts.jl": b":revision_measured",
            "scripts/v22_search_experiments.py": b"revision_trials.propose("}
    bridge = {src+"MotionDomains.jl": b"const BRIDGE_VERSION=2",
              src+"MotionPrograms.jl": b"recovery=bridge_evidence(",
              src+"RevisionReceipts.jl": b"observed.recovery.version==M.BRIDGE_VERSION",
              "scripts/v22_motion_revisions.py": b"def bridge_evidence(",
              "scripts/v22_search_experiments.py": b"bridge_version=self.revision_protocol"}
    relations = {src+"MotionRevisions.jl": b'include("MotionRelations.jl")',
                 src+"MotionRelations.jl": b"function relation_revision(",
                 src+"RevisionReceipts.jl": b"relation=M.relation_revision(",
                 "scripts/v22_motion_relations.py": b"def relation_revision(",
                 "scripts/v22_search_experiments.py": b"member_relations=self.revision_protocol"}
    coords = {src+"MotionParts.jl": b'include("PartCoordinates.jl")',
              src+"PartCoordinates.jl": b"function part_refinement(",
              src+"MotionEvidence.jl": b"parts,positions",
              src+"RevisionReceipts.jl": b"row.coupling.refined",
              src+"RevisionTrials.jl": b"function freeze_parts(",
              "scripts/v22_revision_trials.py": b"\ndef settle_parts(",
              "scripts/v22_part_coordinates.py": b"def refine(",
              "scripts/v22_motion_revisions.py": b"relative.refine(",
              "scripts/v22_search_experiments.py": b"refine_parts=self.revision_protocol"}
    chooser = {src+"MotionPrograms.jl": b"trial=refine_guard_trial(",
               src+"GuardChoices.jl": b"function guard_choices(",
               src+"RevisionReceipts.jl": b"trial.choice.branches[",
               "scripts/v22_motion_revisions.py": b"trial = guards.refine_trial(",
               "scripts/v22_guard_choices.py": b"def choices(",
               "scripts/v22_revision_trials.py": b'result["residual"] = residual',
               "scripts/v22_search_experiments.py": b"rank_guards=self.revision_protocol"}
    files = snapshot(commit, tags.keys() | bridge.keys() | relations.keys() | coords.keys() | chooser.keys())
    evidence = [tag in files.get(key, b"") for key, tag in tags.items()]
    require(all(evidence) or not any(evidence), "partial revision consumer")
    support = [tag in files.get(key, b"") for key, tag in bridge.items()]
    require(all(support) or not any(support), "partial bridge consumer")
    links = [tag in files.get(key, b"") for key, tag in relations.items()]
    require(not any(links) or (all(links) and all(support) and all(evidence)), "partial relation consumer")
    extra = [tag in files.get(key, b"") for key, tag in coords.items()]
    require(not any(extra) or (all(extra) and all(links)), "partial part coordinates consumer")
    ranking = [tag in files.get(key, b"") for key, tag in chooser.items()]
    require(not any(ranking) or (all(ranking) and all(extra)), "partial guard chooser")
    if all(ranking):
        return 5
    if all(extra):
        return 4
    if all(links):
        return 3
    if not all(evidence):
        return 0
    return 2 if all(support) else 1


def endpoints(frame, forecast):
    edits = {}
    height, width = frame.shape
    for t, x, y, old, new in forecast:
        p = y*width+x+1
        require(t == 0 and 0 <= x < width and 0 <= y < height and frame[y, x] == old and old != new
                and 0 <= new < 256 and p not in edits, "invalid or repeated revision write")
        edits[p] = new
    return edits


def live(record, invalid):
    return (record["grant"] not in invalid and not set(record["required"]).intersection(invalid)
            and any(not set(path).intersection(invalid) for path in record["paths"]))


def bind(ledger, plan, groups, frame, candidate, command, role, invalid):
    if candidate is None:
        return None
    sources = candidate["sources"]
    paths = candidate["proof_paths"]
    require(candidate["id"] and candidate["kind"] and candidate["binding"] and sources and
            tuple(candidate.get("command", command)) == tuple(command) and len(sources) == len(set(sources))
            and paths and all(paths) and set(sources) == set().union(*paths) <= set(plan["reads"][1:]),
            "unbound revision source")
    endpoints(frame, candidate["forecast"])
    origins = [groups.get(e) for e in sources]
    prefix = groups.get(plan["before"])
    if prefix in invalid:
        return None
    pending = prefix is None or None in origins
    subject = "composition" if role == "prediction" else candidate["id"]
    problem = candidate.get("problem", digest([plan["anchor"], subject, command]))
    if not problem or candidate["binding"] in invalid or problem in invalid:
        return None
    if role == "trial":
        if candidate["id"] in invalid or pending or any(e in invalid for e in origins):
            return None
    else:
        witnesses = candidate["witnesses"]
        require(witnesses and witnesses[0]["id"] == candidate["id"] and
                all(w["id"] and w["ref"] and w["sources"] in paths for w in witnesses) and
                all(any(w["sources"] == p for w in witnesses) for p in paths), "missing revision witness")
        require(all(all(w.get("refs", [])) for w in witnesses), "empty revision certificate")
        models = {w["id"] for w in witnesses if w["id"] not in invalid and w["ref"] not in invalid
                  and not set(w.get("refs", ())).intersection(invalid)
                  and all(e not in invalid and groups.get(e) not in invalid for e in w["sources"])}
        if not models:
            return None
    key = KEY+digest([plan["anchor"], role, subject, command])
    old = ledger.get(key)
    parent, stage = None, "observation" if pending else "new"
    prior = digest([list(frame.shape), sha256(frame.tobytes(order="F")).hexdigest()])
    prediction = digest(candidate["forecast"])
    if (not pending and old and live(old, invalid) and (role == "trial" or any(
            p[0] in models and not set(p).intersection(invalid) for p in old["paths"]))
            and all(old["event"] in path for path in paths) and
            not (plan["mode"] == "no_failure" and old["status"] == "refuted")):
        parent = old["grant"]
        if old["status"] == "refuted":
            stage = "revised"
            if role == "prediction" and (old["prior"], old["prediction"]) == (prior, prediction):
                if old["event"] == plan["before"]:
                    return None
                stage = "retested"
        else:
            stage = "followup" if old["status"] == "distinguished" else "reused"
    return dict(candidate, command=list(command), problem=problem, origins=origins, prefix=prefix, role=role,
                key=key, stage=stage, parent=parent, prior=prior, prediction=prediction)


def freeze_parts(full, candidate, trial, invalid):
    # An independent witness can only describe its own dependency path.
    checks = []
    roots = dict(zip(candidate["sources"], candidate["origins"], strict=True))
    for w in candidate["witnesses"]:
        if "decomposition" not in w or (trial and trial["id"] == w["id"] and
                                        tuple(trial["command"]) == tuple(candidate["command"])):
            continue
        model, = [m for m in full["models"] if m["id"] == w["id"]]
        for h in (model["coupling"] or {}).get("hypotheses", []):
            if tuple(h["command"]) != tuple(candidate["command"]) or "refinement" not in h:
                continue
            r = h["refinement"]
            region = w["decomposition"]
            require(list(model["seed"]["colors"]) == list(region["colors"]), "different member order")
            if (not set(r["events"]) <= set(w["sources"]) or
                    {w["id"], w["ref"], *w["refs"], r["ref"], r["source"]}.intersection(invalid) or
                    any(s in invalid or roots[s] is None or roots[s] in invalid for s in w["sources"])):
                continue
            seal = digest([candidate["binding"], w["id"], w["ref"], region["seal"], r["ref"]])
            if seal not in invalid:
                checks.append(dict(id=w["id"], ref=w["ref"], call=h, seal=seal))
    return dict(candidate, member_checks=checks) if checks else candidate


def settle_parts(use, diagnosis):
    records = []
    for check in use["member_checks"]:
        key = (check["id"], check["ref"])
        path, = [p for p in diagnosis["paths"] if (p["id"], p["ref"]) == key]
        witness, = [w for w in use["witnesses"] if (w["id"], w["ref"]) == key]
        h = check["call"]
        meta = h["refinement"]
        require(tuple(h["command"]) == tuple(use["command"]) and set(meta["events"]) <= set(witness["sources"])
                and check["seal"] == digest([use["binding"], *key, path["seal"], meta["ref"]])
                and all(row["id"] != key[0] for row in records), "detached part check")
        call = dict(h, parts=None if h["parts"] is None else tuple(map(tuple, h["parts"])))
        outcome = motion.component_outcome(dict(hypotheses=[call], unconditional=False),
                                           tuple(use["command"]), path["parts"])
        records.append(dict(id=key[0], ref=key[1], seal=check["seal"], refined=outcome["refined"]))
    return records


def propose(review, ledger, plan, samples, frame, commands, route, groups, invalid=()):
    mode = plan["mode"]
    remaining = plan["protection"]["remaining"]
    offer = route["offer"]
    if (mode in ("shadow", "no_discovery", "no_retention") or remaining <= 1 or not samples or
            (route["rebind"] or {}).get("status") == "withdrawn" or offer and offer["kind"] in ("prepare", "continue")
            or set(plan["reads"]).intersection(invalid)):
        return None
    require(review.events == [s.event for s in samples[:len(review.events)]], "moved revision history")
    for sample in samples[len(review.events):]:
        review.observe(sample.event, tuple(sample.command),
                       sample.prior.reshape(frame.shape), sample.windows[-1].reshape(frame.shape))
    full = review.plan(plan["anchor"], plan["before"], frame, commands, groups, invalid,
                       mode=mode, remaining=remaining, protected=False)
    require(full["version"] == 2 and full["control"] is False, "invalid movement contract")
    trial = model = None
    if full["trial"]:
        x = full["trial"]
        require(tuple(x["command"]) in commands and x["guaranteed"] > 0, "unavailable revision proposal")
        trial = bind(ledger, plan, groups, frame, x, x["command"], "trial", invalid)
        if trial:
            row, = [r for r in full["models"] if r["id"] == trial["id"]]
            call, = [p for p in row["predictions"] if tuple(p["command"]) == tuple(trial["command"])]
            evidence = row["evidence"]
            require(row["state"] == "ready" and evidence and evidence["ref"] and evidence["ref"] not in invalid,
                    "lost revision model")
            trial["evidence"] = evidence["ref"]
            model = dict(row, predictions=[{k: v for k, v in call.items() if k != "composition"}])
    seen = {tuple(s.command) for s in samples}
    predictions = []
    for command in commands:
        if command not in seen:
            continue
        x = motion.commitment(full, command)
        candidate = bind(ledger, plan, groups, frame, x, command, "prediction", invalid)
        if candidate is not None:
            predictions.append(freeze_parts(full, candidate, trial, invalid))
    if trial is None and not predictions:
        return None
    return dict(version=2, seal=digest(full), trial=trial, model=model, predictions=predictions)


def probe_for(before, trial):
    identity = ["revision_experiment", trial["problem"], trial["command"]]
    return dict(before=before, question=digest(["effect_discrimination", identity]),
                command=trial["command"], problem=trial["problem"], binding=trial["binding"])


def admission(arb, before, selected, preview):
    offers = [(i, p) for i, p in enumerate(arb["candidates"], 1) if "revision_probe" in p]
    cuts = [r for r in (arb.get("source_replay") or {}).get("contrasts", []) if r["source"] == "revision_experiment"]
    trial = preview and preview["trial"]
    require(len(offers) == len(cuts) == int(trial is not None), "missing or unreported revision proposal")
    if preview is None:
        return None
    admission = model = None
    if trial is not None:
        i, p = offers[0]
        cut, = cuts
        probe = probe_for(before, trial)
        q = probe["question"]
        other = cut["replay"]["choice"]
        without = list(action(other["action"]))
        changed = selected != without
        changed_question = other["question"] != arb["choice"]["question"]
        ranked, served = q in arb["ranking_ready"], q in arb["served"]
        companion = (not ranked and arb.get("service_vote_version") == 1 and not changed and not changed_question
                     and selected == trial["command"] and arb["choice"]["question"] != q)
        require(p["revision_probe"] == probe and p["question"] == q and p["ready"] is True and p["control"] is False
                and p["source"] == "effect_discrimination" and p["reason"] == REASON and p["subject"] == [trial["problem"]]
                and list(action(p["action"])) == trial["command"] and cut["removed"] == [i]
                and cut["changed_command"] is changed and cut["changed_question"] is changed_question
                and (served and not ranked) == companion and (not companion or "control_use" not in p)
                and (not served or selected == trial["command"] and q in arb["ready"]), "unbound revision vote")
        admission = dict(question=q, ranked=ranked, served=served, without=without, changed=changed,
                         changed_question=changed_question, companion=companion)
        if served:
            model = preview["model"]
    matches = [c for c in preview["predictions"] if c["command"] == selected]
    require(len(matches) <= 1, "duplicate selected commitment")
    if not trial and not matches:
        return None
    return dict(version=preview["version"], seal=preview["seal"], trial=trial, admission=admission,
                model=model, prediction=matches[0] if matches else None)


def separation(order, event, call, groups):
    require(event not in order["reads"] and set(call["sources"]) <= set(order["reads"]) and
            order["before"] in order["reads"] and groups.get(order["before"]) == call["prefix"] and
            [groups.get(e) for e in call["sources"]] == call["origins"] and call["prior"] == order["protection"]["image"],
            "stale revision basis")
    root = groups.get(event)
    overlap = root is not None and any(groups.get(e) == root for e in order["reads"])
    origins = set(call["origins"]) | {call["prefix"]}
    status = "overlap" if overlap else "unknown" if root is None or None in origins else "separate"
    return dict(group=root, roots=len(origins-{None}), separation=status)


def motion_slice(model):
    """Restore coordinates lost by JSON without changing the signed record."""
    call, = model["predictions"]
    if isinstance(call["command"], tuple):
        return model
    seed = dict(model["seed"])
    for field in ("offsets", "marker"):
        seed[field] = list(map(tuple, seed[field]))
    prediction = dict(call, command=tuple(call["command"]), nominal=tuple(call["nominal"]),
                      step=tuple(call["step"]) if call["step"] is not None else None)
    coupling = model["coupling"]
    if coupling is not None:
        hypotheses = []
        for h in coupling["hypotheses"]:
            parts = h["parts"]
            hypotheses.append(dict(h, parts=None if parts is None else tuple(map(tuple, parts))))
        coupling = dict(coupling, hypotheses=hypotheses)
    return dict(model, seed=seed, coupling=coupling, predictions=[prediction])


def compare_alternatives(trial, call, row):
    """Recover only eligible answers, retaining all abstentions."""
    kind = trial["kind"]
    require(kind == call["purpose"] and trial["guaranteed"] == call["guaranteed"] > 0, "changed revision question")
    step = row.get("actual")
    domain = ("unbound" if step is None else
              "motion_changed" if kind == "assignment" and step != call["nominal"] else
              "stationary" if kind == "displacement" and step == motion.ZERO else "measured")
    if kind == "assignment":
        methods = call["assignment"]["permits"]
        fields = {"identity": "rigid", "repeat": "repeat", "transport": "cross"}
        require(set(methods) <= fields.keys(), "unsupported assignment")
        known = list(range(1, len(methods)+1))
        unknown = 0
        matched = [i for i in known if domain == "measured" and row[fields[methods[i-1]]] is True]
    else:
        require(kind in {"moves", "displacement"}, "unknown revision question")
        choices = call["guard" if kind == "moves" else "motion"]["alternatives"]
        known = [i for i, q in enumerate(choices, 1) if q["answer"] is not None]
        unknown = len(choices) - len(known)
        def survives(i):
            answer = choices[i-1]["answer"]
            return ((step != motion.ZERO) == (answer == 2) if kind == "moves"
                    else tuple(call["motion"]["steps"][answer-1]) == step)
        matched = [i for i in known if domain == "measured" and survives(i)]
    classes = trial["guaranteed"]+1
    require(classes <= len(known), "missing active classes")
    result = dict(domain=domain, known=known, unknown=unknown, classes=classes, matched=None,
                  excluded=None, excluded_classes=None)
    if domain == "measured":
        excluded, distinct = len(known)-len(matched), classes-int(bool(matched))
        require(excluded >= distinct >= trial["guaranteed"], "guaranteed exclusions not met")
        result.update(matched=matched, excluded=excluded, excluded_classes=distinct)
        if "choice" in trial:
            require(kind == "moves", "different guard purpose")
            bound = trial["choice"]
            residual = bound["branches"][int(step != motion.ZERO)]
            require(tuple(residual) <= tuple(bound["worst"]) <= tuple(bound["initial"]), "invalid guard bound")
            result["residual"] = residual
    return result


def measure(order, event, boundary, data, groups, prior, *, bridge_version=2, member_relations=None):
    if member_relations is None:
        member_relations = bridge_version == 2
    require(type(member_relations) is bool and (not member_relations or bridge_version == 2), "mixed revision contracts")
    revision = order["revision"]
    frames = [np.asarray(f, dtype=np.uint8) for f in data["frame"]]
    if boundary == "continuous":
        prior = np.asarray(prior, dtype=np.uint8).reshape(frames[-1].shape)
        require(order["protection"]["image"] == digest([list(prior.shape), sha256(prior.tobytes(order="F")).hexdigest()]),
                "wrong revision prefix")
    require(revision["version"] == 2 and order["authority"] is False and frames, "invalid revision response")
    selected = order["selected"]
    trial = prediction = None
    use, issued = revision["trial"], revision["admission"]
    if use is not None:
        origin = separation(order, event, use, groups)
        served = issued["served"]
        require(issued["question"] == probe_for(order["before"], use)["question"] and
                served == (revision["model"] is not None) and
                (not served or (issued["ranked"] or issued["companion"]) and
                 selected == use["command"] and revision["model"]["id"] == use["id"]
                 and revision["model"]["evidence"]["ref"] == use["evidence"]), "unserved revision")
        status = "unknown" if served else "not_issued"
        observation = None
        if served and boundary == "continuous":
            subset = dict(version=2, control=False, models=[motion_slice(revision["model"])])
            measured = motion.measure(subset, tuple(selected), prior, frames, bridge_version=bridge_version)
            row, = measured["details"]
            require(row["id"] == use["id"], "detached revision result")
            actual, failed = row.get("actual"), row.get("failed")
            comparison = compare_alternatives(use, subset["models"][0]["predictions"][0], row)
            observation = dict(seal=digest(measured), status=row["status"], failed=failed, actual=actual,
                               comparison=comparison,
                               group=row.get("group"), bridges=len(measured["bridges"]))
            if "recovery" in measured:
                observation["recovery"] = measured["recovery"]
            model = revision["model"]
            if member_relations and model["seed"]["kind"] == "union":
                relation = relation_revision(model["seed"]["colors"], model["id"], model["evidence"]["ref"],
                                             event, selected, prior, frames[-1])
                if relation is not None:
                    observation["relation"] = relation
                if "refined" in (row.get("coupling") or {}):
                    observation["refined"] = row["coupling"]["refined"]
            if origin["separation"] == "separate":
                status = ("refuted" if failed is not None else "unknown" if comparison["domain"] != "measured"
                          else "distinguished" if comparison["matched"] else "refuted")
        trial = dict(event=event, selected=selected, binding=use["binding"], problem=use["problem"],
                     question=issued["question"], served=served, **origin, status=status, observation=observation)
    use = revision["prediction"]
    if use is not None:
        require(use["command"] == selected, "different selected command")
        origin = separation(order, event, use, groups)
        status, correct = "unknown", None
        missed, wrong, extra = [], [], []
        if boundary == "continuous":
            expected = endpoints(prior, use["forecast"])
            actual = {i+1: int(frames[-1].flat[i]) for i in np.flatnonzero(prior != frames[-1]).tolist()}
            missed = sorted(actual.keys()-expected.keys())
            wrong = sorted(k for k in actual.keys() & expected.keys() if actual[k] != expected[k])
            extra = sorted(expected.keys()-actual.keys())
            correct = not (missed or wrong or extra)
            if origin["separation"] == "separate":
                status = "supported" if correct else "refuted"
        prediction = dict(event=event, selected=selected, binding=use["binding"], problem=use["problem"], **origin,
                          status=status, correct=correct, missed=missed, wrong=wrong, extra=extra)
        if boundary == "continuous" and any("decomposition" in w for w in use["witnesses"]):
            from scripts.v22_motion_composition import diagnosis
            prediction["diagnosis"] = diagnosis(use, prior, frames[-1])
            if member_relations:
                if "member_checks" in use:
                    prediction["member_checks"] = settle_parts(use, prediction["diagnosis"])
                records = []
                for w in use["witnesses"]:
                    if "decomposition" in w:
                        relation = relation_revision(w["decomposition"]["colors"], w["id"], w["ref"],
                                                     event, selected, prior, frames[-1])
                        if relation is not None:
                            records.append(relation)
                if records:
                    prediction["relations"] = records
    return dict(event=event, selected=selected, seal=revision["seal"], trial=trial, prediction=prediction,
                authority=False)


def dependencies(order, use, result):
    grant = KEY+digest([use["role"], use["binding"], result["event"]])
    required = [order["seal"], order["before"], use["prefix"], use["binding"], use["problem"],
                result["event"], result["group"]]
    if use["parent"] is not None:
        required.append(use["parent"])
    origins = dict(zip(use["sources"], use["origins"], strict=True))
    if use["role"] == "prediction":
        paths = [list(dict.fromkeys([w["id"], w["ref"], *w.get("refs", []), *w["sources"],
                                     *(origins[e] for e in w["sources"])]))
                 for w in use["witnesses"]]
    else:
        required.extend([use["id"], use["evidence"]])
        paths = [list(dict.fromkeys([*path, *(origins[e] for e in path)])) for path in use["proof_paths"]]
    return dict(grant=grant, required=list(dict.fromkeys(required)), paths=paths)


def retain(ledger, order, paid, invalid=()):
    if paid["boundary"] != "continuous":
        ledger.clear()
        return
    if "revision" not in order:
        return
    result = paid["revision"]
    require(result["authority"] is False and result["event"] == paid["event"] and
            result["selected"] == paid["selected"] and result["seal"] == order["revision"]["seal"],
            "unbound revision receipt")
    for role in ("trial", "prediction"):
        row = result[role]
        if row is None or row["status"] not in PAID:
            continue
        use = order["revision"][role]
        prev = ledger.get(use["key"])
        require(row["event"] == paid["event"] and row["selected"] == use["command"] == paid["selected"]
                and row["binding"] == use["binding"] and row["problem"] == use["problem"]
                and row["separation"] == "separate" and paid["event"] not in use["sources"] and row.get("served", True)
                and use["stage"] != "observation" and use["prefix"] is not None and None not in use["origins"]
                and row["group"] is not None and row["group"] != use["prefix"] and row["group"] not in use["origins"]
                and row["roots"] == len(set(use["origins"]) | {use["prefix"]})
                and (not prev or prev["event"] != paid["event"])
                and (not use["parent"] or prev and prev["grant"] == use["parent"] and live(prev, invalid)),
                "duplicate revision or expired parent")
        deps = dependencies(order, use, row)
        require(live(deps, invalid), "withdrawn revision evidence")
        ledger[use["key"]] = dict(deps, event=paid["event"], status=row["status"], prior=use["prior"],
                                  prediction=use["prediction"], stage=use["stage"])


def companion(revision, arb):
    issued = revision["admission"]
    require(issued["companion"] is True and issued["ranked"] is False and issued["served"] is True
            and issued["question"] not in arb["ranking_ready"] and issued["question"] in arb["served"]
            and arb["choice"]["question"] != issued["question"] and arb.get("service_vote_version") == 1
            and issued["changed"] is False and issued["changed_question"] is False
            and list(action(arb["choice"]["action"])) == issued["without"] == revision["trial"]["command"],
            "unbound passive revision")
    return True


def verify_service(decision, contract, event, check):
    order, payment = decision["search_experiment"], check["search_experiment"]
    revision = order["revision"]
    probe = probe_for(event["before_ref"], revision["trial"])
    issued, row = revision["admission"], payment["revision"]["trial"]
    require(issued["served"] is True and row["served"] is True and
            (issued["ranked"] is True and not issued["companion"] or companion(revision, decision["task_arbitration"]))
            and order["authority"] is False and payment["revision"]["authority"] is False
            and contract["source"] == "effect_discrimination" and contract["reason"] == REASON
            and contract["subject"] == [probe["problem"]] and contract["queries"] == []
            and contract["before_ref"] == order["before"] == payment["before"] == event["before_ref"]
            and contract["question"] == issued["question"] == row["question"] == probe["question"]
            and contract["revision_probe"] == probe and order["seal"] == payment["seal"]
            and revision["seal"] == payment["revision"]["seal"] and row["binding"] == probe["binding"]
            and row["problem"] == probe["problem"] and row["event"] == payment["event"] == event["event_id"]
            and contract["action"] == decision["action"] == event["action"]
            and list(action(event["action"])) == order["selected"] == row["selected"] == probe["command"],
            "invalid revision service")
    return (("resolved", "revision_measured") if row["status"] in ("distinguished", "refuted")
            else ("pending", "revision_unread"))


def counts(item):
    order, payment = item["issue"], item["payment"]
    out = Counter()
    issued = order["admission"]
    if issued:
        out["revision_proposed"] += 1
        for field in ("ranked", "served", "changed", "changed_question", "companion"):
            out["revision_"+field] += int(issued[field])
    used = False
    for role in ("trial", "prediction"):
        row = payment[role]
        if row is not None:
            prefix = "revision_"+role+"_"
            out[prefix+row["status"]] += 1
            out[prefix+order[role]["stage"]+"_"+row["status"]] += 1
            if row["status"] in PAID:
                used = True
                if role == "trial":
                    comparison = row["observation"]["comparison"]
                    out["revision_scope_"+comparison["domain"]] += 1
                    if comparison["domain"] == "measured":
                        out["revision_excluded_classes"] += comparison["excluded_classes"]
                        out["revision_excluded_candidates"] += comparison["excluded"]
                        out["revision_abstentions"] += comparison["unknown"]
                        out["revision_none_survived"] += int(not comparison["matched"])
                else:
                    for field in ("missed", "wrong", "extra"):
                        out[prefix+field] += len(row[field])
    out["revision_independent_receipts"] += used
    return out
