"""Connect published effect programs to the frozen mechanism actually used for a prediction."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import expand_effect_claims, public_blob
from scripts.v21_effect_rewrites import check_release, raw, read_effect_release
from scripts.v21_open_programs import require
from scripts.v21_scoped_claims import digest


EMPTY_GUARD = digest([])


def live_jobs(public, event):
    """Use the library visible at dispatch, never the terminal set of jobs."""
    before = event["before_ref"]
    path = Path("learning/cognitive-journal") / (before + "-dispatch.json")
    epoch = json.loads(public_blob(public, json.loads(raw(public, path))["manifest"]))
    require(epoch["event"] == before and epoch["changes"]["phase"] == "dispatch"
            and epoch["sequence"] < event["sequence"], "Effect application used a different epoch")
    head = ((epoch.get("knowledge_release") or {}).get("library") or {}).get("publication")
    if not head:
        return None, {}
    require(re.fullmatch(r"[0-9a-f]{64}", head), "Malformed library head")
    data = raw(public, Path("publication") / (head + ".json"))
    require(sha256(data).hexdigest() == head, "Historical effect publication changed")
    bundle = json.loads(data)
    jobs = dict(bundle.get("applied_jobs", {}))
    if "frozen_job_sha256" in bundle:
        key = bundle["frozen_job_sha256"]
        require(key not in jobs, "Duplicate publication ancestor")
        jobs[key] = head
    return head, jobs


def query_identity(rule, query):
    # The empty predicate term has a unique wire representation. A nonempty
    # alternative needs its own typed guard proof and is not inferred here.
    require(query["predicate"] == EMPTY_GUARD, "A nonempty guard needs a separate proof")
    material = [rule, query["channel"], [], query["expression"], query["semantics"]]
    return sha256(json.dumps(material, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def bound_ports(rule, binding, claims):
    by_port = defaultdict(list)
    for query, verdict in claims:
        if query_identity(rule["rule"], query) != query["definition"]:
            continue
        slot = query["port"]
        require(type(slot) is int and 1 <= slot <= len(rule["ports"]), "Unbound effect projection")
        ordinal = rule["ports"][slot-1]
        source = query.get("source_slice")
        if not source:
            continue
        effect = binding["effects"][ordinal-1]
        require(source["event"] == rule["source"] and source["before"] == binding["before_ref"]
                and source["phase"] == binding["frames"][1] and query["channel"].split("-", 1)[0] == effect["family"]
                and source["query"] == binding["qualified_queries"][ordinal-1]
                and set(rule["references"]) <= set(query["definition_reads"]), "Changed projected source or definitions")
        if effect["family"] in ("translation", "pigment", "selection", "measurement"):
            instance = effect["context"]["instance"] if effect["family"] == "measurement" else None
            key = digest([effect["family"], instance, effect["before"], effect["after"], effect["values"]])
            require(key == source["query"], "Substituted original role effect")
        require(query["query_ref"] == verdict["query_ref"] and query["definition"] == verdict["definition"]
                and query["channel"] == verdict["channel"] and query["definition_version"] == verdict["definition_version"],
                "Mismatched effect query payment")
        by_port[slot].append((query, verdict))
    return by_port


def paid_ports(rule, matches, decision, prediction, check, event, verified):
    expected = check["expected"]
    if set(matches) != set(range(1, len(rule["ports"])+1)):
        return None
    ports = []
    for slot in sorted(matches):
        rows = matches[slot]
        commands = {(q["channel"], digest(q["value"])) for q, _ in rows}
        if len(commands) != 1:
            return None
        q, _ = rows[0]
        name = q["channel"]
        if name not in expected or digest(expected[name]) != digest(q["value"]):
            return None
        require(digest(prediction["predicted_values"].get(name)) == digest(q["value"])
                and all(t["action"] == event["action"] == decision["action"]
                        and t["before_ref"] == event["before_ref"] and v["event"] == event["event_id"]
                        for t, v in rows), "Published prediction lost its command or predecessor")
        settled = check["assessments"][name]
        actual = check["actual"].get(name)
        if settled != "unknown" and "open_owner" not in q:
            require(actual is not None and settled == ("supported" if digest(actual) == digest(q["value"]) else "refuted"),
                    "Selected program status changed after observation")
        answers = []
        for term, v in rows:
            ref = term["query_ref"]
            outcome = verified.get(ref)
            require(outcome is None or outcome == v["status"], "Independent effect verdict differs")
            if outcome in ("supported", "refuted") and "open_owner" not in term:
                require(actual is not None and digest(actual) == digest(v["actual"]) and settled == outcome,
                        "Selected effect differs from verified answer")
            answers.append(dict(query=ref, semantics=term["semantics"], status=v["status"],
                                checked=outcome is not None, independent=v.get("independent") is True))
        ports.append(dict(port=slot, source_port=rule["ports"][slot-1], channel=name, expected=q["value"],
                          actual=check["actual"].get(name), result=settled, answers=answers))
    return ports if len(ports) == len(expected) and {r["channel"] for r in ports} == expected.keys() else None


def withheld_prediction(event, decision, prediction, check, version):
    # RelationTasks.relation_prediction deliberately withdraws the direct
    # spatial answers during a rebound test. The individual claim ports
    # remain testable, but none is a selected model prediction.
    task = decision.get("public_relation_task") or {}
    intent = "test_rebound_omission"
    if task.get("intent") != intent or not task.get("reads"):
        return False
    before = event["before_ref"]
    obligation = task.get("obligation") or {}
    require(prediction["model_version"] is None and prediction["guard_truth"] == "unknown"
            and prediction["enumeration_complete"] is False and prediction["binding"] == []
            and prediction["assumptions"] == [intent]
            and event["action"] == decision["action"] == task["action"] == prediction["action"]
            and decision["before_ref"] == obligation.get("before") == before
            and before in task["reads"] and task["reads"] == obligation.get("reads")
            and set(task["reads"]) <= set(prediction["event_reads"])
            and check["event_ref"] == event["event_id"],
            "Changed rebound omission or mechanism prediction")
    values = prediction["predicted_values"]
    claims = decision.get("effect_declarations", ())
    expected = dict(query_scope=prediction["query_scope"], predicted_values={}, effect_claim_view=None)
    expand_effect_claims(expected, claims)
    selected = [q for q in claims if q["definition_version"] == version]
    require(selected and prediction["query_scope"] == sorted(values) and not check["expected"].keys() & values.keys()
            and all(digest(values.get(k)) == digest(v) for k, v in expected["predicted_values"].items())
            and all(q["channel"] not in values and q["before_ref"] == before and q["action"] == event["action"]
                    for q in selected),
            "Rebound test mixed a spatial answer with its retained claims")
    return True


class ProgramApplications:
    """Resolve bulk definitions to selected calls before reading the later verdict."""

    def __init__(self, public):
        self.public = public
        self.releases = []
        self.rules = defaultdict(list)
        self.selected = []
        self.withheld = []
        self.status = Counter()
        self.seen = set()

    def register(self, folder, job):
        job_path = folder.relative_to(self.public)
        path = folder / "assessment.json"
        if not path.is_file():
            self.status["unassessed"] += 1
            return
        assessment = json.loads(raw(self.public, job_path / "assessment.json"))
        if not assessment.get("publication"):
            self.status[assessment["result"]] += 1
            return
        bundle = read_effect_release(self.public, job_path, assessment)
        version = assessment["publication"]
        ledger = check_release(bundle, job["bindings"], version)
        origin = bundle["frozen_job_sha256"]
        require(origin not in self.seen, "Double counted effect job")
        self.seen.add(origin)
        rules = ledger.pop("rules")
        scope = json.loads(raw(self.public, job_path / "input/manifest.json"))["input_scope_complete"]
        require(scope is job["scope_complete"] and (scope or not assessment["fixed_point"]),
                "Open effect scope was closed")
        self.releases.append(dict(ledger, job=folder.name, frozen=origin, eligible_rules=len(rules),
                                  scope_complete=scope, termination=assessment["termination_reason"],
                                  new_definitions=len(bundle["new_definition_ids"])))
        self.status["published"] += 1
        for rule in rules:
            rule["scope_complete"] = scope
            ref = rule["source"]
            self.rules[ref].append((origin, rule, job["bindings"]["effects-" + ref]))

    def observe(self, event, decision, prediction, check, verified, groups, *, measure=None):
        version = decision.get("mechanism_version")
        refs = decision.get("definition_refs", [])
        if not version or not refs:
            return
        require(check["definition_refs"] == refs, "Prediction version or declared program consumption changed")
        if withheld_prediction(event, decision, prediction, check, version):
            self.withheld.append(dict(event=event["event_id"], version=version, references=refs,
                                      reason="test_rebound_omission"))
            return
        require(prediction["model_version"] == version, "Prediction version or declared program consumption changed")
        claims = [(q, v) for q, v in zip(decision.get("effect_declarations", ()), check["effect_query_checks"], strict=True)
                  if q["definition_version"] == version and q["predicate"] == EMPTY_GUARD
                  and q["guard"] == "proven" and q["holds"] is True and q["window"] == "final"
                  and q["phase"] == -1 and q.get("source_slice")]
        require(len({q["query_ref"] for q, _ in claims}) == len(claims), "Duplicate selected query")
        head, available = live_jobs(self.public, event)
        numerical = {q["query_ref"]: q for q, _ in claims if q.get("numeric_scope")
                     and q["query_ref"] not in verified and q["channel"] in check["expected"]
                     and self.rules.get(q["source_slice"]["event"])}
        additional = measure(numerical) if numerical and measure is not None else {}
        require(additional.keys() <= numerical.keys(), "Unrequested program measurement")
        votes = {**verified, **additional} if additional else verified
        candidates = []
        for ref in sorted({q["source_slice"]["event"] for q, _ in claims}):
            for origin, rule, binding in self.rules.get(ref, ()):
                if (available.get(origin) != rule["publication"] or not set(rule["references"]) <= set(refs)
                        or ref not in groups or ref == event["event_id"]):
                    continue
                matches = bound_ports(rule, binding, claims)
                ports = paid_ports(rule, matches, decision, prediction, check, event, votes)
                if ports is not None:
                    candidates.append(dict(rule, ports=ports, group=groups[ref]))
        winner = candidates[0] if len(candidates) == 1 else None
        self.selected.append(dict(event=event["event_id"], command=event["command_ref"], action=event["action"],
                                  before=event["before_ref"], group=groups[event["event_id"]], version=version,
                                  choice=decision["task_arbitration"]["choice"]["source"], head=head, references=refs,
                                  measurements=sorted(additional), matches=len(candidates), application=winner))

    def report(self):
        applications = [r for r in self.selected if r["application"]]
        ports = [p for row in applications for p in row["application"]["ports"]]
        checked = [p for p in ports if all(q["checked"] and q["status"] == p["result"] for q in p["answers"])]
        return dict(jobs=dict(self.status), releases=self.releases, predictions=self.selected,
                    **(dict(withheld=self.withheld) if self.withheld else {}),
                    matched=len(applications), ambiguous=sum(r["matches"] > 1 for r in self.selected),
                    unresolved=sum(r["matches"] == 0 for r in self.selected), ports=len(ports),
                    checked=len(checked), results=dict(Counter(p["result"] for p in checked)))
