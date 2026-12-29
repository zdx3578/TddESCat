"""Read only the committed program, construction and generator scopes relevant to the paid prefix."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from scripts.v14_public_prefix import (
    VerifiedRevisionHeader, effect_declaration_rows, public_blob, read_public_file, read_public_prediction,
)
from scripts.v21_question_readings import count_owner, partial_motion_votes
from scripts.v21_cover_revisions import checked_revision_window, revision_roots
from scripts.v21_generator_lineage import parent_from_records
from scripts.v22_growth_terms import job_report, pattern, registry
from scripts.v22_health import identity, require
from scripts.v22_joint_settlement import pending_quantity_refs
from scripts.v22_component_settlement import pending_component_refs
from scripts.v22_proof_replay import Dependencies, active_consumers
from tests.bench.v14_numeric_process import grounded_inputs, term_text, unpack_term


def published(public, name, ref):
    require(re.fullmatch("[0-9a-f]{64}", ref), "invalid publication")
    raw = read_public_file(public, "publication/"+name+ref+".json")[0]
    require(sha256(raw).hexdigest() == ref, "changed publication " + ref)
    return json.loads(raw)


def programs(public, index):
    """The logical anchor is the last training receipt. No completion or availability is backdated to it."""
    for folder in sorted((public/"learning").glob("job-*")):
        if not (folder/"program-submission.json").is_file():
            require(not any((folder/name).is_file() for name in
                            ("program-verification.json", "program-publication.json", "sequence-corpus.json")),
                    "missing sequence submission")
            continue
        relative = folder.relative_to(public)

        def load(name):
            return json.loads(read_public_file(public, relative/(name+".json"))[0])

        submission = load("program-submission")
        row = job_report(public, relative/"input", relative/"output")
        reads = row["reads"]
        require(row["job"] == folder.name and row["snapshot"] == submission["snapshot"]
                and row["intent"] == "program" and row["consumer"] == "program-semantics"
                and reads and len(set(reads)) == len(reads) and set(reads) == set(submission["evidence"])
                and set(reads) <= index.keys(), "foreign sequence corpus")
        anchor = max(reads, key=lambda e: index[e]["step"])
        result = load("assessment") if (folder/"assessment.json").is_file() else {}
        if (folder/"program-verification.json").is_file():
            seal = load("program-verification")
            require(seal["input_sha256"] == row["source"] and seal["snapshot"] == row["snapshot"]
                    and seal["verified_rounds"] == row["verified"] and seal["search_complete"] is row["terminal"],
                    "unearned sequence completion")
        else:
            require(not result.get("publication"), "unverified macro publication")
        publication = result.get("publication")
        activated = []
        if publication:
            proof = load("program-publication")
            bundle = published(public, "", publication)
            require(bundle["input_sha256"] == row["source"] == proof["input_sha256"]
                    and proof["publication"] == publication and proof["snapshot"] == submission["snapshot"],
                    "macro activated under another job")
            activated = sorted({x["definition"] for x in proof["relation_contracts"]})
            require(activated and set(activated) <= {e["stable_id"] for e in bundle["library"]}, "unknown macro")
        yield anchor, dict(row, publication=publication, released=activated, retry_of=submission.get("retry_of"),
                           key=submission["key"], assessment=result.get("result", "uncollected"))


def checked_replacement(row, event, semantics):
    """Read the same meanings checked by the raw receipt reader. A refutation always needs both trees."""
    require(row["event_ref"] == event and row["parent_semantics"] == semantics, "changed mechanism replacement")
    if type(row) is VerifiedRevisionHeader:
        require(not row["refuted_queries"] and not {"parent_meaning", "replacement_meaning"}.intersection(row)
                and all(re.fullmatch(r"[a-f0-9]{64}", row[side + "_semantics"]) for side in ("parent", "replacement")),
                "unverified mechanism revision header")
    else:
        require(identity(row["parent_meaning"]) == semantics
                and identity(row["replacement_meaning"]) == row["replacement_semantics"],
                "changed mechanism replacement")


def dependent_motions(public, event, check, queries, payments, active, prior, data):
    """Reconstruct dependent abstentions only for readers of an incomplete joint mechanism."""
    wanted = {q["query_ref"] for q in queries if q["channel"].startswith("translation-")
              and q["holds"] is not None and not active.isdisjoint(q.get("definition_reads", ()))}
    numeric = pending_quantity_refs(public, event, queries, payments, prior, data, wanted)
    missing = {count_owner(row) for row in payments.values()
               if row.get("observation_reason") == "local_receipt_incomplete"
               and row.get("joint_status") in ("refuted", "unresolved")
               and row["channel"].startswith(("translation-", "pigment-"))}
    if not missing:
        return numeric
    targets = {q["query_ref"] for q in queries if q["holds"] is not None
               and q["channel"].startswith(("translation-", "pigment-")) and count_owner(q) in missing
               and not active.isdisjoint(q.get("definition_reads", ()))}
    owners = {count_owner(q) for q in queries if q["query_ref"] in targets}
    if not owners:
        return numeric
    declarations = {q["query_ref"]: q for q in queries if q["channel"].startswith(("translation-", "pigment-"))
                    and q["window"] == "final" and q["phase"] == -1 and count_owner(q) in owners}
    prediction = read_public_prediction(public, event["command_ref"]+".json")
    mixed = pending_component_refs(public, event, check, queries, payments, prior, data, targets, prediction)
    votes = partial_motion_votes(declarations.keys(), declarations, check, prediction, event, prior, data,
                                 set(prediction["query_scope"]), set(prediction["event_reads"]))
    return numeric | mixed | frozenset(k for k, vote in votes.items() if vote == "unknown" and payments[k]["observable"])


def measured(q, paid, effects, prior, data, *, deferred=frozenset()):
    """A whole object must be identified on both sides. No endpoint agreement is inferred from its count."""
    if q["holds"] is None or q["window"] != "final" or q["phase"] != -1 or not q.get("operand"):
        return None
    family = q["channel"].split("-", 1)[0]
    if family not in ("translation", "pigment"):
        return None
    match = [e for e in effects if e["family"] == family and e["before"] == q["operand"]]
    if len(match) != 1:
        return None
    effect, = match
    before, after = [], []
    for values, response, positions in ((effect["before"], prior, before), (effect["after"], data, after)):
        frame = response["frame"][-1]
        for x, y, color in values:
            require(0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color,
                    "unpaid object member")
            positions.append((x, y, color))
        require(len(set(positions)) == len(positions) and positions, "aliased object members")
    if family == "translation":
        dx, dy = effect["values"]
        require({(x+dx, y+dy, c) for x, y, c in before} == set(after), "changed object translation")
        actual = [dx, dy]
    else:
        old, actual = effect["values"]
        require(all(c == old for _, _, c in before)
                and {(x, y, actual) for x, y, _ in before} == set(after), "changed object recoloring")
    require(paid["observable"] is True and paid["raw_value"] == paid["actual"] == actual, "changed pattern observation")
    if deferred and q["query_ref"] in deferred:
        require(paid["status"] == "unknown" and paid["independent"] is False
                and paid["joint_status"] in ("refuted", "unresolved"), "unsupported joint abstention")
        return None
    success = (actual == q["value"]) is q["holds"]
    require(paid["status"] == ("supported" if success else "refuted"), "changed pattern verdict")
    return success


def live_reader(definitions, roots, invalid):
    """An effective proof must remain available at issuance, even if its name survived in the library."""
    require(definitions and roots and invalid.isdisjoint(definitions) and invalid.isdisjoint(roots),
            "withdrawn or unsupported reader dependency")


class Patterns:
    def __init__(self, public):
        self.public = public
        self.head = self.inputs = None
        self.used, self.sources, self.objects = set(), {}, defaultdict(set)
        self.active = set()
        self.objects_by_event = {}
        self.reset_frames = set()

    def release(self, ref, events):
        if ref == self.head:
            return []
        self.head, self.active = ref, set()
        if not ref:
            return []
        doc = published(self.public, "construction-", ref)
        defs = {row["stable_id"]: row["definition"] for row in doc["entries"]}
        require(len(defs) == len(doc["entries"]), "duplicate published definition")
        types = registry(doc["signature"], defs)
        result = []
        for row in doc["evidence"]:
            # A later extension of this proof is not a new two-source generation.
            if len(row["events"]) != 2 or set(row) - {"events", "stable_id", "slot_sorts", "ports", "inputs",
                                                       "substitutions", "residual_sources"}:
                continue
            name, proof = row["stable_id"], identity(row)
            self.active.add(name)
            if proof in self.used:
                continue
            self.used.add(proof)
            d = defs[name]
            require("lib_"+identity([d["parameter_sorts"], d["result_sort"], term_text(d["body"]),
                                     d["semantic_digest"]]) == name, "foreign pattern definition")
            slots = pattern(row, d, types)
            if self.inputs is None:
                self.inputs = grounded_inputs(self.public)
            for event, port, text in zip(row["events"], row["ports"], row["inputs"], strict=True):
                term = unpack_term(text, defs)
                require(event in events and type(port) is int and port >= 0 and any(
                    port < len(values) and values[port] == term for values in self.inputs.get(event, ())),
                    "wrong original pattern port " + event)
            self.sources.setdefault(name, []).append(tuple(row["events"]))
            result.append(dict(definition=name, proof=proof, roots=row["events"], ports=row["ports"],
                               slots=slots, source=ref))
        return result

    def check(self, event, decision, check, prior, data, groups, continuous, before):
        self.objects_by_event[event["event_id"]] = {identity(e["before"]) for e in
            (check.get("evidence") or {}).get("effects", ()) if e.get("before")}
        if not self.active:
            return [], 0
        queries = list(effect_declaration_rows(self.public, decision))
        payments = {u["query_ref"]: u for u in check.get("effect_query_checks", ())}
        require(len(payments) == len(queries) == len({q["query_ref"] for q in queries})
                and payments.keys() == {q["query_ref"] for q in queries}, "missing or repeated effect payment")
        billed = set(decision.get("definition_refs", ()))
        require(billed == set(check.get("definition_refs", ())), "changed issued definition")
        effects = (check.get("evidence") or {}).get("effects", ())
        deferred = (dependent_motions(self.public, event, check, queries, payments, self.active, prior, data)
                    if continuous else frozenset())
        readers, unbound = {}, 0
        validations = {p["query_ref"]: (p.get("control_validation") or {}).get("event")
                       for p in decision.get("adopted_proofs", ()) if p["kind"] == "effect"}
        for q in queries:
            definitions = tuple(sorted(self.active.intersection(q.get("definition_reads", ()))))
            if not definitions:
                continue
            paid = payments[q["query_ref"]]
            require(q["before_ref"] == event["before_ref"] and q["action"] == event["action"]
                    and paid["event"] == event["event_id"] and all(paid[k] == q[k] for k in
                    ("definition", "definition_version", "semantic_digest", "qualification", "phase",
                     "window", "context", "channel")), "changed action, consumer version or channel")
            if q["holds"] is None:
                unbound += 1
                continue
            require(type(q["holds"]) is bool, "ambiguous effect commitment")
            key = definitions, q["definition_version"], q["semantic_digest"]
            row = readers.setdefault(key, dict(definitions=list(definitions), version=q["definition_version"],
                    semantics=q["semantic_digest"], issued=set(definitions) <= billed, parts=[], roots=set()))
            row["roots"].update(q["reads"])
            result = measured(q, paid, effects, prior, data, deferred=deferred) if continuous else None
            if q["query_ref"] in deferred:
                kind = "dependent_pigments" if q["channel"].startswith("pigment-") else "dependent_motions"
                row.setdefault(kind, []).append(q["query_ref"])
            row["parts"].append([q["query_ref"], q["port"], q["channel"], identity(q["operand"]),
                                 q["value"], q["holds"], paid["actual"], result])
        invalid = Dependencies(self.public, before).invalid if readers else set()
        for (definitions, version, semantics), row in readers.items():
            row["parts"].sort()
            for field in ("dependent_motions", "dependent_pigments"):
                if field in row:
                    row[field].sort()
            row["roots"] = sorted(row["roots"])
            required = set(row["roots"])
            for name in definitions:
                for proof in self.sources[name]:
                    required.update(proof)
            # The first action can read its RESET frame as a condition.
            # It supplies no object response and no confirmation group.
            anchors = self.reset_frames.intersection(required)
            require(event["event_id"] not in required and all(r in groups or r in anchors for r in required),
                    "foreign or self-trained pattern")
            if anchors:
                require(anchors <= set(row["roots"]) and anchors.isdisjoint(groups), "unbound reset condition")
                row["reset_reads"] = sorted(anchors)
            if row["issued"]:
                live_reader([*definitions, version], required, invalid)
            group = groups[event["event_id"]]
            src = {groups.get(e) for e in required}
            row["separate"] = group is not None and None not in src and group not in src
            row["group"] = group
            blocked = self.objects[version].union(*(self.objects_by_event[k] for k in required - anchors))
            row["new_binding"] = not anchors and not any(part[3] in blocked for part in row["parts"])
            row["approvals"] = sorted({validations[p[0]] for p in row["parts"] if validations.get(p[0])})
            self.objects[version].update(part[3] for part in row["parts"])
            negatives = {p[0] for p in row["parts"] if p[-1] is False}
            revisions = []
            for r in check.get("revisions", ()):
                if r["withdrawn"] != version:
                    continue
                checked_replacement(r, event["event_id"], semantics)
                causes = sorted(negatives.intersection(r["refuted_queries"]))
                revisions.append(dict(child=r["replacement"], semantics=r["replacement_semantics"], causes=causes,
                                      same_domain=r["domain_continuous"], restored=r["restored"]))
            row["revisions"] = revisions
        return sorted(readers.values(), key=identity), unbound


def prerequisites(*, observations, roots, permission, method):
    """Ordered blockers for this request. A satisfied condition never supplies any other one."""
    terms = (("observation", observations), ("independent_root", roots),
             ("permission", permission), ("method", method))
    return [name for name, passed in terms if passed is False]


OWNERS = dict(observation="reader", independent_root="experiment", permission="qualification", method="generator")


class GapRetry:
    """One proposal, one permission and an independent target, with at most one first retry."""
    def __init__(self, request):
        self.request = request
        self.missing = {"permission", "independent_root"}
        self.spent = False

    def update(self, request, supplied, *, retry=False, withdrawn=False):
        require(request == self.request, "unrelated blocker")
        if withdrawn:
            self.spent = True
        changed = supplied in self.missing and not self.spent
        if changed:
            self.missing.remove(supplied)
        if retry:
            require(not self.spent and not self.missing, "premature or repeated retry")
            self.spent = True
        return changed


class Gaps:
    def __init__(self, public):
        self.public, self.records, self.offers = public, {}, {}

    def check(self, step, manifest, groups, index, game):
        head = (manifest.get("self_diagnosis") or {}).get("record")
        txn = manifest.get("generator_revision")
        changes = []
        if txn:
            require(txn["event"] == step["event"], "unbound generator transaction")
            for t in txn["results"]:
                if "kind" not in t:
                    require(t["id"] in self.offers and self.offers[t["id"]][0] < step["step"],
                            "foreign or premature gap retry")
                    changes.append(dict(request=t["id"], record=t["record"], status=t["status"]))
        pending, records = {}, []
        cursor = head
        while cursor and cursor not in self.records:
            require(cursor not in pending, "cyclic gap diagnosis")
            item = pending[cursor] = json.loads(public_blob(self.public, cursor))
            cursor = item["previous_record"]
        require(not head or cursor == next(reversed(self.records), None), "detached gap diagnosis")
        for ref, rec in reversed(pending.items()):
            require(rec["game"] == game and rec["raw_cutoff"] in index and rec["source_sequence"] <= step["sequence"]
                    and index[rec["last_event"]]["step"] == rec["end_step"], "foreign gap window")
            d = rec.get("discovery") or {}
            g = d.get("generator")
            if g and rec["phase"] == "settled" and not rec["frozen"]:
                checked_revision_window(rec, groups, self.records)
                active = parent_from_records(g, self.records)
                p = g["proposal"]
                roots = revision_roots(rec, groups, active["groups"])
                ready = len(roots) == 2 and p["status"] != "insufficient_roots"
                lacks = prerequisites(observations=not rec["cognition"]["open"], roots=ready,
                                      permission=None, method=p["status"] != "no_extension")
                trial = g.get("transfer", {})
                consumers = []
                if g["version"] == 3 and (active["claims"] or trial.get("claim")):
                    consumers = active_consumers(rec, Dependencies(self.public, manifest), groups, self.records)
                request = p.get("id")
                if request:
                    require(request not in self.offers, "duplicate generator proposal")
                    self.offers[request] = step["step"], ref
                records.append(dict(record=ref, window=rec["id"], revision=rec["revision"], parent=g["parent"],
                                    roots=[r["id"] for r in roots], open=len(rec["cognition"]["open"]),
                                    status=p["status"], blocks=lacks, owners=[OWNERS[x] for x in lacks],
                                    probe=g["probe"]["status"], transfer=trial.get("status"),
                                    trial=(trial.get("claim") or {}).get("id"), consumers=consumers,
                                    request=request, child=(p.get("child") or {}).get("definition")))
            self.records[ref] = dict(discovery=dict(generator=g), id=rec["id"], game=game,
                                     source_sequence=rec["source_sequence"])
        return dict(diagnoses=records, changes=changes)
