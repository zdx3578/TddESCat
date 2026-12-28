"""Task 38. Rebuild published partitions, then follow their actual signed output readers.

The verifier never supplies a prediction or an alternative action to the solver. A
publication may survive many checkpoints. Its proof is checked once, while each
new request has its own preimage, support, consumer and public observation.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v22_health import History, identity, rate, require


TASK_RATES = {"38": {
    "rewrite_fidelity": ("preserved", "comparable"),
    "rewrite_withdrawal": ("cuts_preserved", "cuts"),
    "rewrite_consumption": ("consumed", "requests"),
    "rewrite_coverage": ("settled", "consumed"),
    "rewrite_effect": ("hits", "requests"),
    "rewrite_accuracy": ("hits", "settled"),
    "rewrite_revision": ("repaired", "revision_reuses"),
}}


def rates(counts):
    result = {}
    for name, (numerator, denominator) in TASK_RATES["38"].items():
        hits, trials = counts[numerator], counts[denominator]
        require(type(hits) is type(trials) is int and 0 <= hits <= trials, "38 population " + name)
        result[name] = rate(hits, trials)
    return result


def compare_interface(rewrite, memberships, samples, residuals):
    """Compare a source deletion at *all* its ports, even for repeated events.

    Unaffected classes are invariant by incidence. Keep one delta per distinct
    (event, class), avoiding a complete support table per simulated deletion.
    """
    from tests.bench.v14_numeric_process import checked_partition_interface, partition_readers

    require(rewrite.get("version") == 2, "38 missing source-aware reader")
    require(len(samples) == len(memberships) == len(residuals) and
            all(type(i) is int and i > 0 for i in memberships), "38 missing external member")
    expected = partition_readers(samples, memberships, residuals)
    reader = rewrite["reader"]
    require(reader["purpose"] == expected["purpose"] and reader["control"] is False,
            "38 changed reader purpose")
    require(len(reader["rows"]) == len(reader["after_withdrawal"]) == len(samples),
            "38 missing external reference")
    require(len(reader["classes"]) == len(expected["classes"]), "38 missing correction class")
    roots = defaultdict(set)
    for slot, (original, actual) in enumerate(zip(expected["rows"], reader["rows"], strict=True), 1):
        source, member = original["event"], original["member"]
        require(identity(original) == identity(actual), f"38 member {slot} source {source} or output")
        roots[source].add(member)
    for i, (original, actual) in enumerate(zip(expected["classes"], reader["classes"], strict=True), 1):
        require(identity(original) == identity(actual), f"38 class {i} support or correction")
    cuts = {}
    for i, row in enumerate(reader["rows"]):
        source, member = row["event"], row["member"]
        count = len(expected["classes"][member - 1]["sources"]) - 1
        left = reader["after_withdrawal"][i]
        require(type(left) is int and count == left, f"38 withdrawal {source} at member {i+1}")
        cuts.setdefault(source, {})[member] = count
    checked_partition_interface(rewrite, memberships, samples=samples, residuals=residuals)
    return [dict(source=source, changed=[[m, cuts[source][m]] for m in sorted(roots[source])])
            for source in sorted(roots)]


def _case(proof, cache):
    """Evaluate original before columns and baseline, independently of the rewritten graph."""
    from scripts.v14_public_validation import open_effect_registry, QUANTITY_OUTPUT_ATOMS
    from tests.bench.v16_relation_evidence import guard_operand_rows

    expression, partition = proof["structure"], proof["input_partition"]
    ops, defs = open_effect_registry(expression, cache)
    body = defs[expression["definition"]["stable_id"]]["body"]
    rows = {}
    for arg in body["args"]:
        symbol = arg["operator"]
        name = symbol if symbol in defs else ops[symbol]["descriptor"]["layout"]["name"]
        values = guard_operand_rows(arg, [None], ops, defs, cache["selected_relation_tables"])
        require(len(values) == 1, "38 ambiguous input " + name)
        rows[name] = next(iter(values))
    simple = partition["version"] == 1
    attributes = [partition["attribute"]] if simple else partition["attributes"]
    key = [rows[a.get("atom", a.get("definition", a.get("relation")))][a["column"]] for a in attributes]
    matches = [(i, c) for i, c in enumerate(partition["cases"], 1)
               if key == ([c["value"]] if simple else c["values"])]
    require(len(matches) == 1, "38 unseen or duplicated input class")
    member, case = matches[0]
    parent = partition.get("baseline") or proof.get("prediction_parent", {}).get("definition")
    family = expression["family"]
    if parent:
        baseline = rows[parent]
    elif family in QUANTITY_OUTPUT_ATOMS:
        baseline = rows[QUANTITY_OUTPUT_ATOMS[family]]
    else:
        x, y, u, v, color = rows["open-role-pair"]
        baseline = (color,) if family == "pigment" else (u-x, v-y)
    correction = case["residual"]
    if family == "pigment":
        output = [baseline[0] if correction[0] is None else correction[0]]
    else:
        output = [a+b for a, b in zip(baseline, correction, strict=True)]
    return member, output


def _source_case(proof, sample):
    from scripts.v14_public_validation import QUANTITY_OUTPUT_ATOMS, role_pair_order

    expression = proof["structure"]
    binding = QUANTITY_OUTPUT_ATOMS.get(expression["family"], "open-role-pair")
    tables = {binding: set(map(tuple, sample["rows"]))}
    if sample["previous_action"] is not None:
        tables["before-public-action"] = {(sample["previous_action"],)}
    if sample.get("interface_rows"):
        tables["interface-component-count"] = set(map(tuple, sample["interface_rows"]))
    if "before-role-order" in expression.get("input_atoms", ()):
        tables["before-role-order"] = {role_pair_order(sample["rows"][0])}
    member, output = _case(proof, dict(selected_relation_tables=tables))
    require(identity(output) == identity(sample["expected"]), "38 source output " + sample["event"])
    return member


def _verify(public, entry, proofs, source, earlier):
    """Recheck base, single-parent and joint constructions against their original packets."""
    from tests.bench.v14_numeric_process import term_text, verified_typed_source

    proof, ref = source["typed_evidence"], source["stable_id"]
    partition = proof.get("input_partition") or {}
    d = entry["definition"]
    require(entry == proof["structure"]["definition"] and ref == "lib_" + identity([
        d["parameter_sorts"], d["result_sort"], term_text(d["body"]), d["semantic_digest"]]),
        "38 changed external definition " + ref)
    samples, events = proof["samples"], source["events"]
    require(len(events) == len(set(events)) and [s["event"] for s in samples] == events,
            "38 repeated or missing construction event")
    require(source["inputs"] == [term_text(d["body"], ["$0"])] * len(events)
            and source["substitutions"] == [["$0"]] * len(events)
            and source["slot_sorts"] == [["SceneBefore"]] * len(events)
            and identity(source["ports"]) == identity([1] * len(events)), "38 changed source port or type")
    for sample in samples:
        require(sample["event"] in earlier and sample["before"] in earlier
                and sample["cutoff"] == earlier[sample["event"]], "38 foreign or future source " + sample["event"])
    rewrite = partition.get("rewrite")
    cuts = []
    if rewrite and rewrite.get("version") == 2:
        members = [_source_case(proof, sample) for sample in samples]
        residuals = [partition["cases"][m-1]["residual"] for m in members]
        cuts = compare_interface(rewrite, members, samples, residuals)
    # This also runs verified_residual_partition, checking the program and
    # minimality witnesses from the original measured input and output rows.
    verified_typed_source(public, proof, events, ref, output_proofs=proofs)
    parents = list(proof.get("prediction_parents", {}).get("definitions", ()))
    if parent := proof.get("prediction_parent"):
        parents.append(parent["definition"])
    changed = {r["event"]: {parent["definition"]: r["rows"][0]}
               for r in (parent or {}).get("changed", ())}
    for reading in proof.get("prediction_parents", {}).get("readings", ()):
        changed[reading["event"]] = dict(zip(parents, reading["rows"], strict=True))
    witnesses = [dict(event=s["event"], before=s["before"], binding=identity(s["operand"]),
                      expected=s["expected"], previous=changed.get(s["event"])) for s in samples]
    return dict(definition=ref, proof=proof["evidence_ref"], question=proof["question"],
                family=proof["structure"]["family"], parents=parents, sources=witnesses,
                cuts=cuts, state="preserved" if cuts else "legacy_without_reader")


def _version(proof):
    return identity([proof["structure"]["definition"]["stable_id"], proof["question"], proof["evidence_ref"]])


class Publications:
    """One loaded generation, with compact evidence shared across successor manifests."""

    def __init__(self, public):
        self.public = public
        self.versions, self.releases, self.checked = {}, {}, {}
        self.active, self.by_definition = {}, defaultdict(list)
        self.current = self.proofs = None

    def load(self, key, earlier):
        from scripts.v14_public_prefix import read_public_file
        from scripts.v14_public_validation import output_observation_proofs

        if self.current == key:
            return
        self.current = key
        self.proofs = None
        self.active, self.by_definition = {}, defaultdict(list)
        if key is None:
            return
        require(re.fullmatch("[0-9a-f]{64}", key), "38 malformed publication")
        raw = read_public_file(self.public, f"publication/construction-{key}.json")[0]
        require(sha256(raw).hexdigest() == key, "38 changed publication " + key)
        document = json.loads(raw)
        entries = {e["stable_id"]: e for e in document["entries"]}
        require(len(entries) == len(document["entries"]), "38 duplicate definition")
        proofs = output_observation_proofs(self.public, evidence=document["evidence"],
                                            methods=document.get("methods", ()))
        for row in document["evidence"]:
            proof = row.get("typed_evidence")
            if not proof or ("input_partition" not in proof and proof.get("version") not in (2, 3)):
                continue
            ref, version = row["stable_id"], _version(proof)
            require(ref in entries and entries[ref] == proof["structure"]["definition"]
                    and all(entries.get(dep["stable_id"]) == dep for dep in proof["structure"]["library"]),
                    "38 unpublished definition " + ref)
            # A fresh catalog can re-publish the same derivation. Do not create
            # another comparison, but reject conflicting semantics at that key.
            fingerprint = identity(row)
            if fingerprint not in self.checked:
                try:
                    result = _verify(self.public, entries[ref], proofs, row, earlier)
                    require(self.versions.setdefault(version, result) == result, "38 ambiguous partition " + version)
                    self.checked[fingerprint] = version
                except (KeyError, IndexError, TypeError, ValueError, OSError) as err:
                    raise ValueError(f"38 {ref} {version}: {err}") from err
            if version not in self.active:
                for parent in self.versions[version]["parents"]:
                    require(proofs(parent)["structure"]["definition"] == entries[parent],
                            "38 missing published parent " + parent)
                self.proofs = proofs
                self.active[version] = proof
                self.by_definition[ref].append(version)
        self.releases[key] = sorted(self.active)


def read_port(catalog, version, query, frozen, outcome, event, prior, data, receipt, *, scope=None, memo=None):
    """Read a paid prediction or a native test port. Neither is a control attribution."""
    from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS, VERDICT_INPUTS
    from scripts.v14_public_validation import (
        QUANTITY_OUTPUT_ATOMS, read_output_observation_port, semantic_digest, typed_output_read_scopes,
    )
    from scripts.v21_numeric_history import history_version, numeric_predecessor

    proof = catalog.active[version]
    entry = catalog.versions[version]
    ref, origin = query["query_ref"], query["qualification_origin"]
    expression = proof["structure"]
    require(query["action"] == event["action"] and query["before_ref"] == event["before_ref"]
            and query["phase"] == -1 and query["window"] == "final"
            and identity(dict(definition_version=query["definition_version"],
                              obligation=dict(definition=query["definition"], port=query["port"]),
                              binding=query["operand"], before_ref=event["before_ref"], action=event["action"],
                              context=query["context"], window=query["window"], phase=query["phase"])) == ref,
            "38 changed command, slot or phase " + ref)
    require(all(query["expression"].get(k) == v for k, v in expression.items())
            and all(query[k] == frozen[k] for k in (*EFFECT_CLAIM_FIELDS, "output_reads", "qualification_origin"))
            and version == identity([entry["definition"], origin["question"], origin["evidence"]]),
            "38 changed frozen definition or read " + ref)
    training = query["reads"][:origin["read_count"]]
    require(type(origin["read_count"]) is int and origin["read_count"] == len(set(training)) == len(training)
            and semantic_digest(training) == origin["read_sha256"]
            and {s[k] for s in proof["samples"] for k in ("before", "event")} <= set(training),
            "38 changed training roots " + ref)
    family = expression["family"]
    previous = prior["action_input"]["id"]
    if family in QUANTITY_OUTPUT_ATOMS and scope and history_version(scope):
        previous = numeric_predecessor(event, receipt)
    probe = dict(definition=entry["definition"], evidence=entry["proof"], origin=entry["question"],
                 family=family, operand=query["operand"], reads=query["reads"], expected=query["value"],
                 cell=None, numeric_scope=scope)
    # The memo is created per dispatch. Alias credentials and settlements
    # remain separate even when the expensive before/after comparison is shared.
    if memo is None:
        memo = {}
    key = identity([version, previous, probe])
    if key not in memo:
        cache = dict(previous_action=previous)
        observed, _ = read_output_observation_port(probe, event, prior, data, catalog.proofs, receipt, cache, True)
        member, predicted = _case(proof, cache)
        memo[key] = observed, member, predicted, typed_output_read_scopes(query, prior, cache)
    observed, member, predicted, scopes = memo[key]
    require(predicted == (query["value"] if family == "translation" else [query["value"]])
            and query["output_reads"] == scopes,
            "38 wrong external output or read scope " + ref)
    detail = dict(member=member, expected=query["value"], observed=observed,
                  scope=query["output_reads"][0]["scope"])
    if outcome is None:
        return dict(detail, state="missing_settlement")
    require(outcome["event"] == event["event_id"] and all(outcome[k] == query[k] for k in
            (*VERDICT_INPUTS, "window", "phase")), "38 foreign receipt " + ref)
    if observed is None or outcome["status"] not in ("supported", "refuted"):
        return dict(detail, state="unread")
    verdict = "supported" if identity(observed) == identity(query["value"]) else "refuted"
    actual = dict(interface=entry["definition"], operand=query["operand"], value=observed, model=query["open_owner"],
                  port=query["port"], query=ref, status=verdict)
    require(outcome["observable"] is True and identity(outcome["raw_value"]) == identity(observed)
            and outcome["status"] == outcome["agreement"] == verdict
            and outcome["raw_effect"] is (verdict == "supported")
            and identity(outcome.get("typed_observation")) == identity(actual), "38 wrong measured receipt " + ref)
    return dict(detail, state=verdict)


def _root(query):
    expression = query.get("expression")
    if isinstance(expression, dict) and expression.get("kind") == "typed_before_rows":
        return expression["definition"]["stable_id"]
    return None


def _claims(catalog, decision, check, prediction, event, prior, data, receipt, invalid, earlier):
    from scripts.v21_scoped_claims import dispatch_uses

    declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
    answers = {q["query_ref"]: q for q in check.get("effect_query_checks", ())}
    require(len(declarations) == len(decision.get("effect_declarations", ()))
            and len(answers) == len(check.get("effect_query_checks", ())), "38 duplicate query or receipt")
    # The frozen plan determines the population, not the eventually successful checks.
    values = prediction["predicted_values"]
    for name, claim in values.items():
        if name.startswith("claim-") and _root(claim) in catalog.by_definition:
            require(name[6:] in declarations and _root(declarations[name[6:]]) == _root(claim),
                    "38 missing declared producer " + name)
    scoped = decision.get("scoped_use_version", 0)
    edges = {}
    if scoped:
        supplied = decision["scoped_uses"]["constructed"]
        required = dispatch_uses(decision, publication=catalog.proofs)["constructed"]
        require(supplied == required, "38 changed scoped readers")
        edges = {(e["query"], e["definition"]): e["id"] for e in supplied if e["purpose"] == "prediction"}
    memo = {}
    for ref, query in sorted(declarations.items()):
        definition = _root(query)
        reads = query.get("output_reads")
        if reads and reads[0]["definition"] in catalog.by_definition:
            require(reads[0]["definition"] == definition, "38 substituted declaration " + ref)
        if definition not in catalog.by_definition:
            continue
        origin = query.get("qualification_origin")
        choices = catalog.by_definition[definition]
        if not origin:
            require(len(choices) == 1, "38 ambiguous unqualified source " + ref)
            version = choices[0]
        else:
            version = identity([definition, origin["question"], origin["evidence"]])
            if version not in catalog.active:
                # A stable definition can also have a non-partition proof.
                other = catalog.proofs(definition, origin["evidence"], origin["question"])
                require(not other.get("input_partition"), "38 missing partition evidence " + ref)
                continue
        binding = identity(query["operand"])
        request = dict(version=version, query=ref, slot=query["port"], binding=binding,
                       issuer=query["definition_version"])
        if query["holds"] is not True or query["guard"] != "proven":
            yield dict(request, state="not_authorized")
            continue
        if catalog.versions[version]["state"] != "preserved":
            yield dict(request, state="legacy_without_reader")
            continue
        if not origin or not query.get("output_reads"):
            yield dict(request, state="missing_reader")
            continue
        frozen = values.get("claim-" + ref)
        if not frozen or "claim-" + ref not in prediction["query_scope"]:
            yield dict(request, state="unissued")
            continue
        require(set(query["reads"]) <= set(prediction["event_reads"]) & earlier.keys(),
                "38 missing or foreign reader source " + ref)
        require(not invalid.intersection([definition, *query["reads"], *query["definition_reads"]]),
                "38 withdrawn source read " + ref)
        edge = edges.get((ref, definition))
        require(not scoped or edge, "38 missing signed prediction edge " + ref)
        scope = values["numeric-scope-" + query["numeric_scope"]] if query.get("numeric_scope") else None
        detail = read_port(catalog, version, query, frozen, answers.get(ref), event, prior, data, receipt,
                           scope=scope, memo=memo)
        validations = [r["control_validation"]["event"] for r in decision.get("adopted_proofs", ())
                       if r.get("query_ref") == ref and r.get("control_validation")]
        require(len(validations) <= 1 and set(validations) <= earlier.keys(), "38 invalid admission " + ref)
        yield dict(request, **detail, reader=edge or "claim-" + ref,
                   admission=next(iter(validations), None), training=query["reads"][:origin["read_count"]])


def _requests(*args):
    """Different predicates and total/sufficient aliases read a single physical output."""
    physical = defaultdict(list)
    for claim in _claims(*args):
        key = tuple(claim[k] for k in ("version", "issuer", "slot", "binding"))
        physical[key].append(claim)
    for key, rows in sorted(physical.items()):
        candidates = [r for r in rows if r["state"] != "not_authorized"] or rows
        representative = candidates[0]
        fields = ("state", "member", "expected", "observed", "scope")
        require(all(all(r.get(k) == representative.get(k) for k in fields) for r in candidates),
                "38 contradictory aliases " + representative["query"])
        approved = {r["admission"] for r in candidates if r.get("admission")}
        require(len(approved) <= 1, "38 ambiguous admission")
        if approved:
            representative = next(r for r in candidates if r.get("admission"))
        yield dict(representative, aliases=[dict(query=r["query"], reader=r.get("reader"), state=r["state"])
                                            for r in rows if r is not representative])


class Effects:
    def __init__(self, public, width):
        from scripts.v14_public_prefix import read_public_file
        self.public, self.width = Path(public), width
        self.session = json.loads(read_public_file(self.public, "learning/session.json")[0])
        self.catalog = Publications(self.public)
        self.events, self.earlier = [], {}
        self.last = self.game = None
        self.segment = self.step = 0

    def receipt(self, ref):
        from scripts.v14_public_prefix import public_blob, read_public_file
        require(ref in self.earlier, "38 source outside this attempt")
        packet = json.loads(read_public_file(self.public, f"events/{ref}.json")[0])
        require(packet["event_id"] == ref and packet["sequence"] == self.earlier[ref], "38 changed source event")
        return packet, json.loads(public_blob(self.public, packet["response_blob"]))

    def check(self, event, decision, check, prior, data, ledger):
        from scripts.v14_public_prefix import expand_public_decision, read_public_file, read_public_prediction
        from scripts.v22_evidence_effects import checkpoint
        from scripts.v22_operational import action
        from scripts.v22_proof_replay import Dependencies

        ref, command = event["event_id"], event["command_ref"]
        require(ref not in self.earlier and event["completion"] == "confirmed", "38 duplicate or unconfirmed " + ref)
        if self.last is None:
            self.game = data["game_id"]
        else:
            require(self.last["event_id"] == event["before_ref"] and self.last["sequence"]+1 == event["sequence"]
                    and self.game == data["game_id"], "38 foreign predecessor " + ref)
        enabled = self.session.get("knowledge_release_version") == 1
        row = dict(event=ref, command=command, before=event["before_ref"], action=list(action(event["action"])),
                   response=event["response_blob"], sequence=event["sequence"], observed=enabled, readers=[])
        if not row["action"][0]:
            self.segment += 1
            row.update(step=self.step, segment=self.segment, boundary="reset")
        else:
            self.step += 1
            anchor = ledger.rows[-1]
            row.update(step=self.step, segment=self.segment, boundary=anchor["boundary"],
                       decision=event["dispatch"]["decision_sha256"],
                       group=(check.get("source_independence") or {}).get("group"))
            require(all(anchor[k] == row[k] for k in ("event", "command", "before", "decision", "step", "segment"))
                    and row["action"] == list(anchor["action"]) and check["event_ref"] == ref,
                    "38 foreign receipt " + ref)
            if enabled:
                if self.session.get("paid_check_version") == 1:
                    issued = json.loads(read_public_file(self.public, f"learning/authority/issued/{command}.json")[0])
                    require(issued["slot"] == command and issued["command"] == row["action"]
                            and issued["before"] == row["before"] and issued["decision_sha256"] == row["decision"],
                            "38 unsigned session " + ref)
                    row["session"] = issued["session"]
                row["dispatch"], manifest = checkpoint(self.public, self.last, "dispatch")
                key = manifest["knowledge_release"]["library"].get("construction")
                row["publication"] = key
                self.catalog.load(key, self.earlier)
                for edge in decision.get("scoped_uses", {}).get("constructed", ()):
                    version = identity([edge["definition"], edge["question"], edge["proof"]])
                    require(version not in self.catalog.versions or version in self.catalog.active,
                            "38 reader after removal " + ref)
                if self.catalog.active:
                    expanded = expand_public_decision(self.public, decision)
                    prediction = read_public_prediction(self.public, command + ".json")
                    invalid = Dependencies(self.public, manifest).invalid
                    if invalid:
                        withdrawn = {}
                        for version, proof in self.catalog.active.items():
                            entry = proof["structure"]["definition"]
                            inputs = {s[k] for s in proof["samples"] for k in ("before", "event")}
                            cuts = invalid.intersection(inputs | {entry["stable_id"], *entry["definition"]["dependencies"]})
                            if cuts:
                                withdrawn[version] = sorted(cuts)
                        if withdrawn:
                            row["withdrawn"] = withdrawn
                    row["readers"] = list(_requests(self.catalog, expanded, check, prediction, event, prior,
                                                    data, self.receipt, invalid, self.earlier))
            if anchor["boundary"] != "continuous":
                self.segment += 1
        self.earlier[ref] = event["sequence"]
        if enabled:
            row["checkpoint"], manifest = checkpoint(self.public, event, "settled")
            key = manifest["knowledge_release"]["library"].get("construction")
            row["settled_publication"] = key
            self.catalog.load(key, self.earlier)
        self.events.append(row)
        self.last = {k: event[k] for k in ("event_id", "sequence", "response_blob")}

    def finish(self, summary):
        require(summary["game"] == self.game and summary["actions"] == self.step, "38 wrong attempt")
        return _report(self.events, self.catalog.versions, self.catalog.releases, self.width, summary)


def _as_row(value):
    return value if isinstance(value, list) else [value]


def _check_sources(version, data, earlier):
    require(version == identity([data[k] for k in ("definition", "question", "proof")]),
            "38 foreign version")
    sources = data["sources"]
    events = {s["event"] for s in sources}
    require(events and len(events) == len(sources) and events <= earlier.keys() and
            all(s["before"] == earlier[s["event"]]["before"] for s in sources), "38 changed source set")
    cuts = data["cuts"]
    if data["state"] == "legacy_without_reader":
        require(not cuts, "38 unversioned withdrawals")
        return
    require(data["state"] == "preserved" and [cut["source"] for cut in cuts] == sorted(events),
            "38 missing withdrawal root")
    support = Counter()
    for cut in cuts:
        members = [m for m, _ in cut["changed"]]
        require(members and len(set(members)) == len(members), "38 duplicate or missing withdrawn member")
        support.update(members)
    require(len(support) >= 2 and sorted(support) == list(range(1, len(support)+1))
            and all(type(n) is int and n == support[m]-1 for cut in cuts for m, n in cut["changed"]),
            "38 changed withdrawal result")


def _problem(row, reader, entry):
    return dict(step=row["step"], event=row["event"], segment=row["segment"], action=row["action"],
                query=reader["query"], slot=reader["slot"], binding=reader["binding"],
                version=reader["version"], definition=entry["definition"],
                expected=reader["expected"], observed=reader["observed"], member=reader["member"])


def _summarize(events, versions, releases, width):
    """Derive counts, signals and revision evidence again at batch close, from immutable rows."""
    c = Counter({key: 0 for pair in TASK_RATES["38"].values() for key in pair})
    histories, earlier, failures, revisions = {}, {}, {}, []
    pending, first, statuses, measured = Counter(), None, [], []
    seen, seen_releases, groups, commands = set(), set(), set(), set()
    steps = segment = 0
    last = None
    sessions = {}

    def publish(key):
        if key is None:
            return []
        active = releases[key]
        if key in seen_releases:
            return active
        require(active == sorted(set(active)), "38 repeated publication entry")
        seen_releases.add(key)
        for v in active:
            if v in seen:
                continue
            data = versions[v]
            _check_sources(v, data, earlier)
            seen.add(v)
            if data["state"] != "preserved":
                pending["legacy_without_reader"] += 1
                continue
            c.update(comparable=1, preserved=1, cuts=len(data["cuts"]), cuts_preserved=len(data["cuts"]))
            for source in data["sources"]:
                if not source["previous"]:
                    continue
                for problem in failures.get(source["event"], ()):
                    if (problem["definition"] in data["parents"] and problem["binding"] == source["binding"]
                            and problem["segment"] == segment
                            and _as_row(problem["expected"]) == source["previous"].get(problem["definition"])
                            and _as_row(problem["observed"]) == source["expected"]):
                        cut = next(c for c in data["cuts"] if c["source"] == source["event"])
                        member, = [m for m, _ in cut["changed"]]
                        revisions.append(dict(parent=problem["version"], failure=problem["event"],
                                              query=problem["query"], slot=problem["slot"], action=problem["action"],
                                              segment=segment, child=v, member=member, state="awaiting_admission", reuses=[]))
        return active

    for row in events:
        ref, action = row["event"], row["action"]
        pending_before = pending.copy()
        require(ref not in earlier and row["command"] not in commands and
                (not earlier or row["before"] == last and row["sequence"] == earlier[last]["sequence"]+1),
                "38 duplicate or disconnected event " + ref)
        commands.add(row["command"])
        last = ref
        if not action[0]:
            segment += 1
            require(row["boundary"] == "reset" and not row["readers"] and not row.get("publication"),
                    "38 ordinary use on reset")
        else:
            steps += 1
            require(earlier and row["boundary"] != "reset", "38 missing initial RESET")
        require((row["step"], row["segment"]) == (steps, segment), "38 foreign step " + ref)
        active = publish(row.get("publication"))
        for version, removed in row.get("withdrawn", {}).items():
            require(version in active and removed == sorted(set(removed)) and removed, "38 invalid revoked proof")
            c["withdrawn_versions_at_dispatch"] += 1
        if action[0]:
            if not row["observed"]:
                require(not active and not row["readers"], "38 missing dispatch snapshot")
                pending["unobserved"] += 1
            elif active:
                c["active_actions"] += 1
                c["library_actions"] += 1
                if not row["readers"]:
                    c["available_without_request"] += 1
            else:
                c["no_partition"] += 1
                c["library_actions"] += int(row["publication"] is not None)
        answers = defaultdict(list)
        queries, ports = set(), set()
        for r in row["readers"]:
            v, state = r["version"], r["state"]
            port = (v, r["issuer"], r["slot"], r["binding"])
            require(v in active and r["query"] not in queries and port not in ports,
                    "38 repeated or retired reader " + ref)
            aliases = [a["query"] for a in r["aliases"]]
            require(len(aliases) == len(set(aliases)) and not (set(aliases) & (queries | {r["query"]})),
                    "38 duplicate alias " + ref)
            queries.update([r["query"], *aliases])
            ports.add(port)
            c["aliases"] += len(aliases)
            if state in ("not_authorized", "legacy_without_reader"):
                c[state] += 1
                continue
            require(v not in row.get("withdrawn", {}) or state in ("unissued", "missing_reader"),
                    "38 withdrawn version reused " + ref)
            require(versions[v]["state"] == "preserved", "38 unsupported read")
            if row["boundary"] != "continuous":
                pending["truncated_boundary"] += 1
                continue
            group = row.get("group")
            sources = versions[v]["sources"]
            roots = {s["event"] for s in sources}
            forbidden = {earlier[e].get("group") for e in roots}
            if any(earlier[e]["segment"] != segment for e in roots):
                pending["different_segment"] += 1
                continue
            if group is None or None in forbidden:
                pending["unknown_group"] += 1
                continue
            if group in forbidden or row["before"] in {s["before"] for s in sources}:
                c["training_group"] += 1
                continue
            group_key = (segment, group, port)
            if group_key in groups:
                c["repeated_group"] += 1
                continue
            groups.add(group_key)
            c["requests"] += 1
            if state in ("missing_reader", "unissued"):
                pending[state] += 1
                require(not r.get("reader"), "38 reader on unissued prediction")
                continue
            require(r["reader"] and roots <= set(r["training"]) <= earlier.keys()
                    and state in ("missing_settlement", "unread", "supported", "refuted"),
                    "38 foreign training or reader " + ref)
            if any(earlier[e].get("group") == group for e in r["training"]):
                c["training_group"] += 1
                c["requests"] -= 1
                continue
            c["consumed"] += 1
            if state in ("missing_settlement", "unread"):
                pending[state] += 1
                continue
            hit = identity(r["expected"]) == identity(r["observed"])
            require(r["observed"] is not None and hit == (state == "supported"), "38 changed verdict " + ref)
            c.update(settled=1, hits=int(hit))
            if session := row.get("session"):
                if sessions.get((segment, v), session) != session:
                    c.update(restart_reads=1, restart_hits=int(hit))
                sessions[segment, v] = session
            scope = identity([segment, action[0], v, r["slot"], r["member"]])
            answers[scope].append(hit)
            if not hit:
                problem = _problem(row, r, versions[v])
                failures.setdefault(ref, []).append(problem)
                first = first or problem
            for revision in revisions:
                if (revision["child"] != v or revision["segment"] != segment
                        or revision["slot"] != r["slot"] or revision["action"] != action
                        or revision["member"] != r["member"]):
                    continue
                admission = r["admission"]
                if not admission:
                    if revision["state"] == "reused" and not hit:
                        revision["state"] = "reopened"
                    continue
                require(admission in earlier, "38 missing revision admission")
                approved = earlier[admission]
                require(approved["segment"] == segment and approved["group"] not in forbidden | {None, group}
                        and approved["action"] == action
                        and any(a["version"] == v and a["slot"] == r["slot"] and a["state"] == "supported"
                                and a["member"] == r["member"]
                                for a in approved["readers"]), "38 revision without independent admission")
                revision["state"] = "reused" if hit else "reopened"
                revision["reuses"].append(dict(event=ref, query=r["query"], admission=admission, hit=hit))
                c.update(revision_reuses=1, repaired=int(hit))
        for scope, hits in answers.items():
            signal = histories.setdefault(scope, History(width)).update(steps, all(hits))
            if signal["event"] != "ok" or signal["trend"] == "worsening_twice":
                statuses.append(dict(step=steps, event=ref, scope=scope, signal=signal))
        earlier[ref] = row
        publish(row.get("settled_publication"))
        state = ("reset" if not action[0] else "unobserved" if not row["observed"] else
                 "no_partition" if not active else "not_requested" if not row["readers"] else
                 "settled" if answers else "not_settled")
        measured.append(dict(row, state=state, pending=dict(pending-pending_before)))
        if action[0] and row["boundary"] != "continuous":
            segment += 1
    require(seen == versions.keys() and seen_releases == releases.keys(), "38 orphan proof or publication")
    c.update(actions=steps, releases=len(releases), versions=len(versions), failures=c["settled"]-c["hits"])
    repaired = {(r["failure"], r["query"]) for r in revisions if r["state"] == "reused"}
    unresolved = [p for rows in failures.values() for p in rows if (p["event"], p["query"]) not in repaired]
    return dict(counts=dict(c), rates=rates(c), events=measured, first_error=first, pending=dict(pending),
                unresolved=unresolved, revisions=revisions, signals=statuses,
                windows={k: h.read() for k, h in histories.items()})


def _report(events, versions, releases, width, summary):
    require(type(width) is int and width > 0, "38 invalid width")
    task = _summarize(events, versions, releases, width)
    actions = task["counts"]["actions"]
    require(actions == summary["actions"] and len(events)-actions == summary["resets"], "38 event denominator")
    commitments = sha256()
    for e in events:
        if e["action"][0]:
            commitments.update(bytes.fromhex(e["decision"]))
    require(commitments.hexdigest() == summary["commitments"], "38 foreign decision ledger")
    return dict(version=1, game=summary["game"], actions=actions, last_prefix=summary["last_prefix"],
                width=width, versions=versions, releases=releases, tasks={"38": task},
                source_digest=identity([summary["game"], summary["last_prefix"], versions, releases, task["events"]]),
                control_gain=None)


def batch(rows):
    games, roots = set(), set()
    c = Counter({key: 0 for pair in TASK_RATES["38"].values() for key in pair})
    for row in rows:
        health, summary, game = row["health"], row["receipts"], row["game"]
        require(game not in games and game == summary["game"], "38 duplicate or foreign game")
        games.add(game)
        result = health["rewrite_effects"]
        events = result["tasks"]["38"]["events"]
        if "evidence" in health:
            anchors = health["evidence"]["events"]
            require(health["evidence"]["width"] == result["width"], "38 changed window")
            require(len(events) == len(anchors), "38 incomplete evidence ledger")
            for event, anchor in zip(events, anchors, strict=True):
                fields = ("step", "event", "segment", "before", "action", "command", "response", "sequence", "boundary")
                if event["action"][0]:
                    fields += ("group", "decision")
                    if "session" in event:
                        fields += ("session",)
                if event["observed"]:
                    fields += ("checkpoint", "dispatch") if event["action"][0] else ("checkpoint",)
                require(all(event[k] == anchor[k] for k in fields), "38 detached event " + event["event"])
        for event in events:
            require(event["event"] not in roots, "38 repeated public event")
            roots.add(event["event"])
        expected = _report(events, result["versions"], result["releases"], result["width"], summary)
        require(identity(expected) == identity(result), "38 changed first error, sources or denominator")
        c.update(expected["tasks"]["38"]["counts"])
    return dict(tasks={"38": dict(counts=dict(c), rates=rates(c))}, control_gain=None)
