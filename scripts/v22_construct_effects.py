"""Receipt-bound computation, construction and downstream use for V22 tasks 43–46.

The online catalogue can read TASK_RATES without importing a solver or opening a capture.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_effect_metrics import CONSTRUCT as TASK_RATES
from scripts.v22_frame_sources import ResetFrames, check_binding, hypothetical_join

from scripts.v22_health import History, identity, rate, require


def _metrics(task, counts):
    result = {}
    for name, (num, den) in TASK_RATES[task].items():
        n, d = counts.get(num, 0), counts.get(den, 0)
        require(type(n) is type(d) is int and 0 <= n <= d, "invalid " + name)
        result[name] = rate(n, d)
    return result


def _load(public, path):
    from scripts.v14_public_prefix import read_public_file

    return json.loads(read_public_file(public, path)[0])


def _tables(table):
    """Completion proof AND each row proof. Value equality alone cannot identify a consumer."""
    if not (table.get("completion_ref") and table.get("witnesses_complete") and table.get("completion_valid", True)):
        return None
    return identity({k: table[k] for k in ("scope", "columns", "role", "rows", "enumerated",
                                           "domain_complete", "closed", "completion_ref", "witnesses_complete")})


def _relations(public, positions, session, on_count=None, frames=None):
    from scripts.v14_public_prefix import open_public_file, read_public_file
    from scripts.v22_construct_replay import checked_join
    from tests.bench.v14_construction_process import checked_join_account
    from tests.bench.v14_program_process import checked_count_snapshot

    samples, consumers, deliveries, tables = [], defaultdict(list), {}, Counter()
    omitted, simulated = Counter(), []
    for path in sorted((public / "learning/operations").glob("*.json")):
        with open_public_file(public, path.relative_to(public)) as (stream, _):
            header = stream.peek(100)
            if header.startswith(b'{"family":"') and not header.startswith(b'{"family":"relations",'):
                continue
            raw = stream.read()
        rec = json.loads(raw)
        op = rec.get("operation")
        if rec.get("family") != "relations" or op not in ("CountDistinct", "Join"):
            continue
        cutoff = rec["cutoff"]
        require(cutoff in positions, "44 foreign operation cutoff " + cutoff)
        if rec.get("status") in ("sample_limit", "omitted_size"):
            omitted[op + "_" + rec["status"]] += 1
            continue
        require(path.stem == sha256(raw).hexdigest(), "44 changed operation " + path.stem)
        body = rec["body"]
        try:
            hypothetical = op == "Join" and hypothetical_join(
                body, positions, frames.entries if frames is not None else {})
            proof = frames.operand(body) if frames is not None else None
            if hypothetical:
                omitted["hypothetical_only"] += 1
            elif proof:
                check_binding(proof, body["sources"], positions[cutoff], frames.entries)
            else:
                require(all(ref in positions and positions[ref] <= positions[cutoff] for ref in body["sources"]),
                        "44 missing or future input source")
            if op == "Join":
                if "join" in body:
                    proof = checked_join(body)
                    request = proof["request"]
                    record = dict(operation=path.stem, cutoff=cutoff, **proof)
                    if hypothetical:
                        simulated.append(record)
                    else:
                        tables[cutoff, _tables(body["output"])] += 1
                        samples.append(record)
                else:
                    request = body.get("execution")
                    omitted["no_pair_proof"] += 1
                if request:
                    require(request not in deliveries, "44 repeated delivery")
                    row = dict(request=request, backend=body["backend"], cutoff=cutoff,
                               pairs=len(body["join"]["pairs"]) if "join" in body else None,
                               consumer="exact-relation-join" if "join" in body else "relation-execution")
                    if "window_review" in body.get("join", {}):
                        row["window_review"] = body["join"]["window_review"]
                    deliveries[request] = row
                if hypothetical or "join" not in body:
                    continue
            elif "count_update" in body:
                snapshot = checked_count_snapshot(body, required_version=session.get("count_dependency_version", 0))
                if on_count is not None:
                    on_count(path.stem, rec, snapshot)
            else:
                continue
            for i, table in enumerate(body["inputs"]):
                if digest := _tables(table):
                    consumers[cutoff, digest].append([path.stem, op, i+1])
            if op == "Join" and "join" in body:
                samples[-1]["table"] = _tables(body["output"])
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"44 {cutoff} {op} {path.stem}: {exc}") from exc
    accounts, generations, paid = [], set(), set()
    for path in sorted((public / "learning/compression-publication").glob("*.json")):
        published = _load(public, path.relative_to(public))
        raw = read_public_file(public, Path("learning/compression") / path.name)[0]
        if b'"exact_joins"' not in raw:
            continue
        record = json.loads(raw)
        require(identity(record) == path.stem == published["id"] and published["stored_bytes"] == len(raw),
                "44 changed physical ledger")
        actual = checked_join_account(record["exact_joins"], record["decisions"], deliveries,
                                      session.get("join_pair_version", 0))
        generation = actual["generation"]
        require(generation not in generations, "44 repeated generation")
        generations.add(generation)
        paid.update(r["request"] for r in actual["scope_deliveries"])
        if actual["totals"]["requests"] or actual["incomplete"]:
            accounts.append(dict(id=path.stem, generation=generation, **actual["totals"],
                                 open=actual["incomplete"],
                                 stage_cost={k: [v["wall_ns"], v["allocated"]] for k, v in actual["by_stage"].items()}))
    for sample in samples:
        key = sample["cutoff"], sample["table"]
        sample["accounted"] = sample["request"] in paid
        candidate = [entry for entry in consumers.get(key, []) if entry[0] != sample["operation"]]
        sample["ambiguous"] = bool(candidate and tables[key] != 1)
        sample["readers"] = [] if sample["ambiguous"] or not sample["complete"] else candidate
    ledger = dict(accounts=accounts, omissions=dict(omitted))
    if simulated:
        for record in simulated:
            record["accounted"] = record["request"] in paid
        ledger["hypothetical"] = simulated
    return samples, ledger


def _incidence(public, events, positions):
    """Published operands are anchored to their latest training receipt, not a speculative issue time."""
    from scripts.v14_public_prefix import public_blob
    from scripts.v22_construct_replay import check_concepts
    from tests.bench.v14_construction_process import bound_incidence, components
    from tests.bench.v14_numeric_process import check_guard_witness_closure

    found, definitions = [], {}
    for path in sorted((public / "publication/constructed").glob("*.json")):
        packet = _load(public, path.relative_to(public))
        cert = packet.get("certificate") or {}
        if "incidence_views" not in cert:
            continue
        require(identity(cert) == path.stem == packet["certificate_sha256"], "45 changed construction")
        check_guard_witness_closure(cert)
        sources = cert["recalled_events"]
        require(sources and set(sources) <= positions.keys(), "45 foreign training receipt")
        anchor = max(sources, key=positions.get)
        seen = set()
        for rec in cert["incidence_views"]:
            c = rec["connectivity"]
            require(c in (4, 8) and c not in seen, "45 repeated connectivity")
            seen.add(c)
            view = rec["view"]
            seeds = [i for i, row in enumerate(cert["comparison"], 1) if row["verdict"] == "proven"]
            require(view["objects"] == list(range(1, len(rec["operands"])+1))
                    and view["attributes"] == list(range(16)) and view["seeds"] == [seeds, *[[i] for i in seeds]],
                    "45 changed input ports or lost seed")
            for row, role, comparison in zip(view["rows"], rec["operands"], cert["comparison"], strict=True):
                event, before = role["event"], role["before"]
                require(event == comparison["event_ref"] and event in sources
                        and before == events[event]["before_ref"] == comparison["before_ref"]
                        and events[before]["sequence"] < events[event]["sequence"], "45 foreign source")
                frame = json.loads(public_blob(public, events[before]["response_blob"]))["frame"][-1]
                grouping = components(frame, c == 8 and "count_domain" not in role)
                require(row == bound_incidence(frame, grouping, c, role), "45 wrong original incidence " + event)
            values = check_concepts(view)
            created = []
            for candidate in cert["candidates"]:
                if candidate["connectivity"] != c or "incidence_closure" not in candidate["generators"]:
                    continue
                name = candidate["entry"]["stable_id"]
                require(any(r["intent"] == candidate["pigments"] for r in view["concepts"])
                        and (path.stem, name) not in definitions, "45 unproved closure selector")
                created.append(name)
                definitions[path.stem, name] = (c, candidate["pigments"], sources)
            found.append(dict(kind="guard", cutoff=anchor, certificate=path.stem, connectivity=c, created=created,
                              sources=sources, **values))
    return found, definitions


class Effects:
    """A fresh verifier for each attempt. The shared source audit runs before this reader."""
    def __init__(self, public, width):
        from scripts.v22_construct_replay import ContactSearch

        self.public, self.width = Path(public), width
        self.session = _load(self.public, "learning/session.json")
        self.sources = None
        self.own_sources = False
        self.actual = {}
        self.frames = ResetFrames(self.public)
        self.steps = []
        self.positions = {}
        self.search = ContactSearch(self.session)
        self.readings = {task: [] for task in TASK_RATES}
        self.confirmations, self.verified = {}, set()
        self.result = None
        self.game = None
        self.resets = 0
        self.candidates = {}
        self.guard_packets = (self.public / "publication/constructed").is_dir()

    def _receipt(self, ref):
        from scripts.v14_public_prefix import public_blob

        require(ref in self.actual, "45 future receipt")
        item = self.actual[ref]
        return item, json.loads(public_blob(self.public, item["response_blob"]))

    def _decision(self, ref):
        item = self.actual[ref]
        return _load(self.public, "decisions/" + item["command_ref"] + ".json")

    def _add(self, task, ref, item):
        require(ref in self.positions, task + " missing ordinary receipt " + ref)
        self.readings[task].append(dict(step=self.positions[ref], event=ref, **item))

    def _supports(self, event, decision, check, prior, data):
        trials = (decision.get("public_relation_task") or {}).get("transitions", ())
        if not any(t.get("support_relation") or any((q.get("variable") or [None])[0] == "pixel_color"
                                                   for q in t.get("query_refs", ())) for t in trials):
            return
        from scripts.v14_public_prefix import read_public_prediction
        from scripts.v14_public_validation import checked_support_relations, remember_support_confirmations
        from tests.bench.v14_numeric_process import checked_endpoint_windows

        ref = event["event_id"]
        earlier = self.actual.keys() - {ref}
        prediction = read_public_prediction(self.public, event["command_ref"]+".json")
        prospective = checked_support_relations(decision, prediction, event, prior, earlier, self._receipt,
                                               self.verified, self.confirmations, decision_at=self._decision)
        outcomes = checked_endpoint_windows(decision, check, prediction, event, prior, data, earlier,
                                            support_questions=True)
        windows = {r["query"]: r for r in outcomes if r["query"] in prospective}
        require(windows.keys() == prospective, "45 missing support settlement")
        remember_support_confirmations(decision, event, prior, outcomes, self.confirmations)
        plane = prior["frame"][-1]
        domain = identity([prior["game_id"], prior["guid"], prior["levels_completed"],
                           len(plane), len(plane[0]), event["action"]["id"]])
        for trial in trials:
            proof = trial.get("support_relation")
            if proof is None:
                continue
            readers = [windows[q["query_ref"]] for q in trial["query_refs"] if q["query_ref"] in windows]
            errors = [q for q in readers if q["outcome"] == "refuted"]
            valid = all(q["observable"] and q["applicable"] and q["independent"]
                        and q["outcome"] in ("established", "refuted") for q in readers)
            claim = trial["expected"]
            whole = valid and len(readers) == claim["known"] == claim["total"] > 0
            train = [q["event"] for q in proof["reads"]]
            require(type(proof["rank"]) is int and proof["rank"] == len(proof["pivots"])
                    and ref not in train, "45 malformed rational cut")
            revision = proof.get("refinement")
            confirmation = trial.get("support_validation")
            wrong = ({k: errors[0][k] for k in ("query", "predicted", "measured", "variable")} if errors else None)
            self._add("45", ref, dict(kind="support", key=trial["key"], version=trial["version"],
                                      proof=identity(proof), sources=train, phase=proof["phase"], trial=domain,
                                      rejected=sorted(q["query"] for q in errors),
                                      parent_expression=revision and revision["expression"],
                                      parent_queries=revision and revision["queries"],
                                      rank=proof["rank"], pivots=proof["pivots"], offset=proof["offset"],
                                      extent=proof["extent"], possible=proof["possible"],
                                      parent=revision and [revision["event"], revision["key"], revision["version"]],
                                      admission=confirmation and confirmation["event"],
                                      queries=[q["query"] for q in readers], wrong=wrong,
                                      first_read=({k: readers[0][k] for k in ("query", "predicted", "measured", "variable")}
                                                  if readers else None),
                                      verdict=(not errors if whole else None), total=claim["total"]))

    def _guard_reads(self, event, decision, check):
        from scripts.v14_public_prefix import effect_declaration_rows
        if not self.guard_packets:
            return
        from tests.bench.v14_construction_process import bound_incidence, components
        results = {q["query_ref"]: q for q in check["effect_query_checks"]}
        for claim in effect_declaration_rows(self.public, decision):
            for link in claim.get("relation_reads", ()):
                token = link.get("certificate"), link.get("definition")
                cert, name = token
                if not cert:
                    continue
                if cert not in self.candidates:
                    packet = _load(self.public, Path("publication/constructed") / (cert+".json"))
                    body = packet["certificate"]
                    require(identity(body) == packet["certificate_sha256"] == cert, "45 changed guard")
                    self.candidates[cert] = {c["entry"]["stable_id"]: (c["connectivity"], c["pigments"],
                                             body["recalled_events"]) for c in body["candidates"]
                                             if "incidence_closure" in c["generators"]}
                if name not in self.candidates[cert]:
                    continue
                conn, pigments, sources = self.candidates[cert][name]
                ref, query = event["event_id"], claim["query_ref"]
                require(claim["before_ref"] == event["before_ref"] and claim["action"] == event["action"]
                        and query in results and all(self.positions[k] < self.positions[ref] for k in sources),
                        "45 unissued guard or future witness")
                if link.get("support"):
                    frame = self._receipt(event["before_ref"])[1]["frame"][-1]
                    groups = components(frame, conn == 8 and "count_domain" not in link)
                    cells = bound_incidence(frame, groups, conn, link)
                    truth = ("disproven" if any(cells[p] == "0" for p in pigments) else
                             "proven" if all(cells[p] == "1" for p in pigments) else "unknown_truth")
                    require(truth == link["truth"], "45 changed concept membership")
                verdict = results[query]
                require(verdict["event"] == ref, "45 foreign guard settlement")
                self._add("45", ref, dict(kind="guard_read", certificate=token[0], definition=token[1],
                                          connectivity=conn, pigments=pigments, query=query,
                                          truth=link["truth"], result=verdict["status"]))

    def check(self, event, decision, check, prior, data, ledger):
        from scripts.v22_construct_replay import origin_readings
        from scripts.v22_operational import action

        ref = event["event_id"]
        self.game = self.game or data["game_id"]
        require(self.result is None and ref not in self.actual and event["completion"] == "confirmed"
                and self.game == data["game_id"], "construct duplicate, foreign or unconfirmed " + ref)
        self.actual[ref] = {k: event[k] for k in ("event_id", "sequence", "before_ref", "completion", "response_blob",
                                                  "action", "command_ref")}
        if self.sources is None:
            from scripts.v22_origin_routes import OriginRouteReview
            self.sources = OriginRouteReview(self.public, width=self.width)
            self.own_sources = True
        if self.own_sources:
            self.sources.check(event, decision, check)
        if not event["action"]["id"]:
            self.frames.observe(event, len(self.steps))
            self.search.clear()
            self.resets += 1
            return
        row = ledger.rows[-1]
        require(row["step"] == len(self.steps)+1 and row["event"] == check["event_ref"] == ref
                and row["before"] == decision["before_ref"] == event["before_ref"]
                and row["command"] == decision["command_id"] == event["command_ref"]
                and action(event["action"]) == tuple(row["action"])
                and event["action"] == decision["action"] == check["action"]
                and row["decision"] == event["dispatch"]["decision_sha256"], "construct foreign receipt " + ref)
        self.steps.append(dict(step=row["step"], event=ref, action=list(row["action"]), segment=row["segment"],
                               decision=row["decision"], group=self.sources.groups.get(ref), boundary=row["boundary"]))
        self.positions[ref] = row["step"]
        try:
            reading = self.sources.steps[-1]
            require(reading["event"] == ref and reading["step"] == row["step"], "43 unrelated source audit")
            record = check.get("source_independence")
            self.steps[-1]["origin_outputs"] = record["executions"] if record else None
            self.steps[-1]["domain"] = (decision.get("response_operator") or {}).get("version")
            if record and record["executions"]:
                slots, plans = origin_readings(record, reading["slots"], check["effect_query_checks"])
                self._add("43", ref, dict(slots=slots, plans=plans, requests=record["requests"], outputs=record["executions"],
                                          service_ns=record["service_ns"], setup_ns=record["setup_ns"]))
            self._supports(event, decision, check, prior, data)
            self._guard_reads(event, decision, check)
            if result := self.search.check(event, decision, check, prior, data, row):
                self._add("46", ref, result)
        except (ValueError, TypeError, KeyError, IndexError, AssertionError) as exc:
            raise ValueError(f"construct {ref}: {exc}") from exc

    def finish(self, summary):
        require(self.game == summary["game"] and len(self.steps) == summary["actions"]
                and self.resets == summary["resets"], "construct missing receipt or reset")
        if self.result is not None:
            require(self.result["last_prefix"] == summary["last_prefix"], "construct changed prefix")
            return self.result
        samples, physical = _relations(self.public, self.positions, self.session, getattr(self, "on_count", None),
                                       self.frames)
        for sample in samples:
            self._add("44", sample["cutoff"], sample)
        guards, _ = _incidence(self.public, self.actual, self.positions)
        for row in guards:
            self._add("45", row["cutoff"], row)
        tasks = {}
        for task, events in self.readings.items():
            events.sort(key=lambda r: (r["step"], identity(r)))
            tasks[task] = _task(task, events, self.steps, self.width, physical if task == "44" else None)
        self.result = dict(version=1, game=self.game, actions=len(self.steps), last_prefix=summary["last_prefix"],
                           width=self.width, steps=self.steps, tasks=tasks, control_gain=None)
        self.result["seal"] = identity(self.result)
        return self.result


def _origin(row, counts, pending):
    slots = row["slots"]
    if not slots:
        pending["missing_producer_trace"] += row["outputs"]
        return None
    plans = row["plans"]
    require(len(slots) == row["outputs"] and sum(s["declarations"] for s in slots) == row["requests"]
            and set(plans) == {s["path"] for s in slots}, "43 changed source outputs")
    for slot, s in enumerate(slots, 1):
        plan = plans[s["path"]]
        prior = s["prior"]
        require(slot == s["slot"] and s["status"] in ("separate", "overlap", "unknown")
                and s["path"] in ("base", "reuse") and (s["path"] == "reuse") == bool(prior)
                and prior == sorted(set(prior)) and all(type(k) is int and 0 < k < slot for k in prior)
                and plan["producer"] == ("reuse_verified_origins" if prior else "read_confirmation_origins")
                and plan["output"] == "source_independence"
                and bool(s["first_query"]) == bool(s["declarations"])
                and s["declarations"] + s["eligibility"] > 0, "43 missing or foreign source consumer")
        counts.update(reachable=1, reachable_correct=1, consumed=1, declarations=s["declarations"],
                      eligibility=s["eligibility"], reused=int(bool(prior)), structural_cuts=len(plan["cuts"]))
        counts[s["status"]] += 1
        if s["comparison"] == "same_witness" and prior:
            counts.update(removed_compared=1, removed_equal=1)
        elif prior:
            pending["without_removal_comparison"] += 1
    counts.update(service_ns=row["service_ns"], setup_ns=row["setup_ns"])
    return True


def _check_join(row):
    require(row["correct"] == row["expected"] and row["first"] is None
            and not any(row[k] for k in ("wrong", "missing", "extra"))
            and 0 <= row["values"] <= row["surviving"] <= row["correct"] <= row["left"]*row["right"]
            and all(0 < i <= 2 and op in ("Join", "CountDistinct") and ref != row["operation"]
                    for ref, op, i in row["readers"])
            and len(set(map(tuple, row["readers"]))) == len(row["readers"])
            and (not row["readers"] or row["complete"] and not row["ambiguous"]),
            "44 inconsistent pair proof or downstream table")


def _join(row, counts, pending):
    _check_join(row)
    counts.update({k: row[k] for k in ("expected", "correct", "wrong", "missing", "extra", "common", "values",
                                        "surviving", "withdrawn")})
    counts.update(samples=1, complete=int(row["complete"]), consumed=int(bool(row["readers"])),
                  audited=int(row["accounted"]), readers=len(row["readers"]))
    if not row["complete"]:
        pending["incomplete_sources"] += 1
    elif not row["readers"]:
        pending["ambiguous_producer" if row["ambiguous"] else "no_witnessed_consumer"] += 1
    return True


def _support(row, steps, known, counts, pending, revisions):
    step = steps[row["event"]]
    if row["kind"] == "guard":
        require(all(steps[ref]["step"] <= row["step"] for ref in row["sources"])
                and row["cutoff"] == row["event"] and row["connectivity"] in (4, 8)
                and all(s is None or 1 <= s <= row["concepts"] for s in row["seeds"]),
                "45 unbound guard seed")
        counts.update(guards=1, cells=row["cells"], unknown=row["unknown"], concepts=row["concepts"],
                      created=len(row["created"]), seeds=len(row["seeds"]), seed_hits=len(row["seeds"]))
        for definition in row["created"]:
            known[row["certificate"], definition] = row
        return True
    if row["kind"] == "guard_read":
        guard = known[row["certificate"], row["definition"]]
        require(guard["step"] < row["step"] and row["connectivity"] == guard["connectivity"],
                "45 guard used before publication")
        counts["guard_reads"] += 1
        return None
    require(row["kind"] == "support" and row["rank"] == len(row["pivots"]) and row["extent"]
            and set(row["extent"]) <= set(row["possible"]) <= set(row["sources"])
            and len(set(row["queries"])) == len(row["queries"])
            and all(steps[s]["step"] < row["step"] for s in row["sources"]), "45 foreign support factor")
    train = {steps[s]["group"] for s in row["sources"]}
    independent = step["group"] is not None and None not in train and step["group"] not in train
    counts.update(matrices=1, rank_hits=1, support_seeds=1, seeds=1, seed_hits=1,
                  issued=int(bool(row["queries"])), ports=len(row["queries"]))
    known[row["event"], row["key"], row["version"]] = row
    verdict = row["verdict"]
    if verdict is None or not independent or step["boundary"] != "continuous":
        why = ("no_issued_port" if not row["queries"] else "boundary" if step["boundary"] != "continuous" else
               "dependent_or_unknown_group" if not independent else "unknown_or_partial")
        pending[why] += 1
        return None
    require(type(verdict) is bool and verdict != bool(row["wrong"]) and len(row["queries"]) == row["total"] > 0,
            "45 conflicting paid support")
    counts.update(comparable=1, hits=int(verdict))
    if row["parent"]:
        parent = known.get(tuple(row["parent"]))
        require(parent and parent["verdict"] is False and parent["step"] < row["step"]
                and parent["event"] in row["sources"], "45 unknown parent counterexample")
        origin = steps[parent["event"]]
        if origin["segment"] != step["segment"]:
            # An old independently refuted query can remain in the fitted
            # relation. It cannot pay for a later within-segment recovery.
            require(origin["segment"] < step["segment"] and origin["boundary"] == "continuous"
                    and row.get("trial") and row["trial"] == parent.get("trial")
                    and row.get("parent_expression") == parent["proof"]
                    and row.get("parent_queries") and row["parent_queries"] == parent.get("rejected")
                    and set(row["parent_queries"]) <= set(parent["queries"])
                    and parent["wrong"].get("query") in row["parent_queries"],
                    "45 invalid historical parent")
            pending["historical_parent"] += 1
            return verdict
        admission = row["admission"]
        approved = known.get((admission, row["key"], row["version"]))
        reuse = bool(approved and parent["step"] < approved["step"] < row["step"]
                     and approved["proof"] == row["proof"] and approved["verdict"] is True
                     and steps[admission]["segment"] == step["segment"] and steps[admission]["boundary"] == "continuous"
                     and steps[admission]["group"] not in {None, step["group"], *train})
        revisions.append(dict(failure=parent["event"], parent=parent["version"], child=row["version"],
                              event=row["event"], admission=admission, reused=reuse, hit=verdict if reuse else None))
        if reuse:
            counts.update(reuses=1, reuse_hits=int(verdict))
        else:
            pending["await_independent_reuse"] += 1
    return verdict


def _search(row, step, counts, pending):
    require(step["action"][0] == 6 and row["mode"] == "all" and row["target"] == "response_operator"
            and row["checked"] == len(row["minimal"]) and len(row["first"]) == 2
            and row["enumerated"] is True and row["remaining"] is None
            and (row["reason"] == "inseparable") == (not row["minimal"])
            and row["selected"] == (row["reason"] == "consistent")
            and row["reason"] in ("inseparable", "consistent", "unbound", "contradicted"),
            "46 ambiguous search or wrong reader")
    counts.update(closed_small=1, matched=1, returned=len(row["minimal"]), verified=row["checked"],
                  solved=int(bool(row["minimal"])), selected=int(row["selected"]))
    counts[row["reason"]] += 1
    if not row["selected"]:
        if row["reason"] in ("inseparable", "unbound"):
            pending[row["reason"]] += 1
        return None
    if row["settlement"] not in ("supported", "refuted") or step["boundary"] != "continuous":
        pending[row["settlement"]] += 1
        return None
    hit = row["settlement"] == "supported"
    require(row["score"] and (not hit or not (row["score"]["extra"] or row["score"]["missed"])),
            "46 unsupported forecast credit")
    counts.update(comparable=1, hits=int(hit))
    return hit


def _task(task, events, steps, width, physical):
    counts = Counter({key: 0 for pair in TASK_RATES[task].values() for key in pair})
    pending = Counter()
    if physical is not None:
        accounts = physical["accounts"]
        require(len({r["generation"] for r in accounts}) == len(accounts)
                and len({r["id"] for r in accounts}) == len(accounts), "44 duplicate physical ledger")
        for record in accounts:
            require(record["requests"] == record["deliveries"] + record["failures"], "44 missing delivery")
            counts.update({k: record[k] for k in ("requests", "deliveries", "attempts", "failures", "repeated",
                                                  "verified_reuses", "fragments", "cache_hits", "invalidations")})
            if record["open"]:
                pending["open"] += record["open"]
    by_ref = {s["event"]: s for s in steps}
    if task == "44" and physical is not None:
        hypothetical = physical.get("hypothetical", [])
        require(physical.get("omissions", {}).get("hypothetical_only", 0) == len(hypothetical),
                "44 changed hypothetical count")
        if hypothetical:
            requests = {r["request"] for r in hypothetical}
            operations = {r["operation"] for r in hypothetical}
            require(len(requests) == len(operations) == len(hypothetical)
                    and all(r["request"] not in requests and r["operation"] not in operations for r in events),
                    "44 duplicate or credited hypothetical Join")
            for row in hypothetical:
                require(row["cutoff"] in by_ref and "readers" not in row and "event" not in row
                        and type(row["accounted"]) is bool, "44 hypothetical source or reader")
                _check_join(dict(row, readers=[]))
            counts["hypothetical_paid"] = sum(r["accounted"] for r in hypothetical)
            pending["hypothetical_only"] = len(hypothetical)
    seen, known, groups, revisions = set(), {}, defaultdict(list), []
    first, unresolved = None, []
    for row in events:
        ref = row["event"]
        require(ref in by_ref and type(row["step"]) is int and row["step"] == by_ref[ref]["step"],
                task + " foreign event " + str(ref))
        step = by_ref[ref]
        if task == "43":
            key = ref
            success = _origin(row, counts, pending)
            purpose = "source_independence"
        elif task == "44":
            key = row["request"] or row["operation"]
            success = _join(row, counts, pending)
            purpose = row["backend"]
        elif task == "45":
            purpose = row["kind"]
            key = ((row["certificate"], row["connectivity"]) if purpose == "guard" else
                   (ref, row["query"], row["definition"]) if purpose == "guard_read" else
                   (ref, row["key"], row["version"]))
            success = _support(row, by_ref, known, counts, pending, revisions)
        else:
            key = ref
            purpose = "response_operator"
            success = _search(row, step, counts, pending)
            if row.get("retry"):
                prior = known.get(row["retry"])
                require(prior and prior["settlement"] == "refuted" and prior["selected"]
                        and prior["step"] < row["step"] and prior["version"] != row["version"]
                        and by_ref[prior["event"]]["segment"] == step["segment"], "46 unrelated training retry")
                revisions.append(dict(failure=prior["event"], parent=prior["version"], child=row["version"],
                                      event=ref, admitted=False, reused=False, hit=success,
                                      reason="retested_with_counterexample"))
            known[ref] = row
        require(key not in seen, task + " duplicate use " + str(key))
        seen.add(key)
        if success is not None:
            scope = f'{step["segment"]}/{step["action"][0]}/{purpose}'
            groups[scope, row["step"]].append(success)
        if success is False:
            if first is None:
                first = dict(event=ref, step=row["step"], purpose=purpose, version=row["version"],
                             evidence=row.get("wrong") or row.get("score"))
            unresolved.append(dict(event=ref, step=row["step"], version=row["version"],
                                   age=len(steps)-row["step"]))
    if task == "44":
        require(len(set(r["operation"] for r in events)) == len(events), "44 repeated operation")
        checked = counts["audited"] + counts["hypothetical_paid"]
        require(checked <= counts["requests"], "44 accounted more than requested")
        if counts["requests"] > checked:
            pending["unsampled_or_unverified"] += counts["requests"] - checked
        if counts["samples"] > counts["audited"]:
            pending["no_physical_ledger"] += counts["samples"] - counts["audited"]
    histories = {}
    for (scope, step), votes in sorted(groups.items()):
        histories.setdefault(scope, History(width)).update(step, all(votes))
    state = "checked" if events else "unobserved"
    if task == "43":
        observed = [r["origin_outputs"] for r in steps if r["origin_outputs"] is not None]
        require(sum(observed) == sum(r["outputs"] for r in events), "43 missing outputs")
        if not events and observed:
            state = "no_requests_observed"
    if task == "44" and not events and counts["requests"]:
        state = "missing_pair_proofs"
    if task == "46" and steps and not events:
        if not any(r["action"][0] == 6 for r in steps):
            state = "no_click_opportunity"
        elif any((r["domain"] or 0) >= 49 for r in steps if r["action"][0] == 6):
            state = "no_mixed_domain_observed"
    resolved = {(r["failure"], r["parent"]) for r in revisions if r["reused"] and r["hit"]}
    unresolved = [r for r in unresolved if (r["event"], r["version"]) not in resolved]
    result = dict(counts=dict(counts), rates=_metrics(task, counts), events=events, state=state,
                  first_error=first, unresolved=unresolved, pending=dict(pending), revisions=revisions,
                  last_checked=len(steps),
                  histories={k: h.read() for k, h in histories.items()})
    if physical is not None:
        result["physical"] = physical
    return result


def _match(report, health, summary, game):
    steps = report["steps"]
    require(type(report["version"]) is int and report["version"] == 1 and report["control_gain"] is None
            and report["game"] == game == summary["game"] and report["last_prefix"] == summary["last_prefix"]
            and len(steps) == report["actions"] == summary["actions"] and report["tasks"].keys() == TASK_RATES.keys()
            and type(report["width"]) is int and report["width"] > 0, "construct mixed report or scope")
    require(len({s["event"] for s in steps}) == len(steps)
            and all(type(s["step"]) is int and s["step"] == i for i, s in enumerate(steps, 1)),
            "construct duplicate receipt")
    if "evidence" in health:
        actions = [e for e in health["evidence"]["events"] if e["action"][0]]
        for step, action in zip(steps, actions, strict=True):
            require(all(step[k] == action[k] for k in ("event", "step", "action", "decision", "boundary", "segment",
                                                      "group")), "construct replaced event or dispatch")
    if "relations" in health:
        origin = health["relations"]["origins"]["steps"]
        index = {r["event"]: r for r in report["tasks"]["43"]["events"]}
        for step, source in zip(steps, origin, strict=True):
            require(source["event"] == step["event"] and source["step"] == step["step"]
                    and source.get("decision", step["decision"]) == step["decision"], "43 changed lineage")
            row = index.get(step["event"])
            slots = source.get("slots", [])
            require(bool(slots) == bool(row), "43 missing or foreign source output")
            if row and row["plans"]:
                for proof, record in zip(row["slots"], slots, strict=True):
                    require(all(proof[k] == record[k] for k in ("slot", "status", "eligibility", "declarations",
                                                                "path", "comparison")), "43 wrong reader")
    for task, item in report["tasks"].items():
        events = sorted(item["events"], key=lambda r: (r["step"], identity(r)))
        physical = item["physical"] if task == "44" else None
        replay = _task(task, events, steps, report["width"], physical)
        require(identity(replay) == identity(item), task + " changed denominator, first error or trend")
    require(identity({k: v for k, v in report.items() if k != "seal"}) == report["seal"],
            "construct changed receipt evidence")


def batch(rows):
    totals = {task: Counter() for task in TASK_RATES}
    games, events = set(), set()
    for row in rows:
        report = row["health"]["construct_effects"]
        game = row["game"]
        require(game not in games, "construct duplicate game")
        games.add(game)
        _match(report, row["health"], row["receipts"], game)
        for step in report["steps"]:
            require(step["event"] not in events, "construct reused receipt")
            events.add(step["event"])
        for task, table in report["tasks"].items():
            totals[task].update(table["counts"])
    return dict(tasks={k: dict(counts=dict(v), rates=_metrics(k, v)) for k, v in totals.items()},
                control_gain=None)
