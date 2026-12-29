"""Join paid phase failures to the precise deletion witness and later use.

InventionAudit has already rebuilt the programs, masks and grants. ScopedAudit
has matched dispatch and settlement. This join cannot assign action credit.
"""

from collections import Counter, defaultdict

from scripts.v21_effect_invention import digest, emitted_rows, require
from scripts.v21_scoped_claims import receipt_root
from scripts.v14_public_prefix import continuous_history


def phase_protocol(session):
    """Use the same version gate during observation and independent settlement."""
    scoped = session.get("scoped_use_version", 0)
    branches = session.get("phase_branch_version", 0)
    require(type(scoped) is int and 0 <= scoped <= 6 and type(branches) is int and 0 <= branches <= 2,
            "Unknown phase consumer protocol")
    return scoped in (5, 6) and branches > 0 and not session["frozen"]


def replay_uses(event, ticket, result):
    """Reconstruct a fixed-command audience when no new dispatch took place."""
    from scripts.v21_scoped_claims import final_programs
    record = dict(action=event["action"], before_ref=event["before_ref"], effect_invention=ticket)
    return [dict(**use, status=result["parts"][use["slot"] - 1]["status"]) for use in final_programs(record)]


def domain(image):
    program = image["program"]
    return digest([image["binding"], program["phase"], program["old"], program["value"]])


def origins(image):
    return {(r["before"], r["event"]) for r in image["sources"]}


def stamp(event, root):
    return dict(sequence=event["sequence"], event=event["event_id"], before=event["before_ref"], root=root)


class PhaseLineage:
    """Only direct, paid counterexamples to a strict extension of the old reads."""

    def __init__(self):
        self.links = []
        self.repairs = {}
        self.counts = Counter()
        self.reset()

    def reset(self):
        self.generated = {}
        self.failures = defaultdict(list)
        self.replacements = defaultdict(list)
        self.admissions = {}
        self.used = set()

    def produce(self, image, here):
        definition = image["definition"]
        require(definition not in self.generated, "Duplicate generated phase definition")
        program = image["program"]
        route = image["path"]["route"]
        self.counts["generated"] += 1
        # Direction and transport refinements require their own witnesses.
        if "transport_version" in program or not route.get("selected"):
            return
        sources = image["sources"]
        selected = frozenset(route["selected"])
        scope = domain(image)
        birth = dict(**here, definition=definition, question=image["path"]["question"],
                     path=image["path"]["definition"], sources=sources, ports=sorted(selected))
        self.generated[definition] = (birth, scope, selected, origins(image))
        seen = {}
        for witness in route["deletions"]:
            # The validated deletion pair agrees on all surviving reads.
            # It must contain the exact failing member and an earlier example.
            for a, b in (("left", "right"), ("right", "left")):
                i, x, y = witness[a]
                j, _, _ = witness[b]
                require(1 <= i <= len(sources) and 1 <= j <= len(sources), "Foreign phase witness")
                pair = sources[i - 1]
                ref = sources[j - 1]
                lookup = (scope, pair["before"], pair["event"], x, y)
                for old, old_ports, training, failure in self.failures.get(lookup, ()):
                    removed = witness["removed"]
                    if (not old_ports < selected or removed not in selected - old_ports
                            or (ref["before"], ref["event"]) not in training
                            or not training <= self.generated[definition][3]):
                        continue
                    key = (failure["use"], definition)
                    if key not in seen:
                        link = seen[key] = dict(parent=old, failure=failure, child=birth, witnesses=[], reuses=[])
                        self.links.append(link)
                        self.replacements[definition].append(link)
                        self.repairs.setdefault((here["root"], definition), [])
                    else:
                        link = seen[key]
                    link["witnesses"].append(dict(removed=removed, counterexample=witness[a], earlier=witness[b]))

    def repair_witnesses(self, parts):
        rows = []
        for part in parts:
            if part["admission"] is not None or not part["cells"]:
                continue
            for link in self.replacements.get(part["definition"], ()):
                for w in link["witnesses"]:
                    rows.append(dict(definition=part["definition"], parent=link["parent"]["definition"],
                                     before=link["failure"]["before"], event=link["failure"]["event"], **w))
        return sorted(rows, key=lambda r: (r["definition"], r["parent"], r["removed"],
                                           r["counterexample"], r["earlier"]))

    def record(self, event, ticket, result, uses, group, prior, response):
        if not continuous_history(event, prior, response):
            self.reset()
            return
        chosen = next((c["response"] for c in ticket["menu"]["calls"] if c["command"] == ticket["command"]), None)
        self.observe(event, receipt_root(event), chosen, result, uses, group, prior["frame"][-1], response["frame"])

    def observe(self, event, root, chosen, result, uses, group, frame, frames):
        here = stamp(event, root)
        generation = result["generation"]
        paid = {u["slot"]: u for u in uses if u["reader"] == "phase"}
        require(len(paid) == sum(u["reader"] == "phase" for u in uses), "Repeated phase audience")
        parts = chosen["trace"]["parts"] if chosen else []
        considered = set()
        for i, (part, receipt, change) in enumerate(zip(parts, result["parts"], generation["decisions"], strict=True), 1):
            definition = part["definition"]
            require(definition == receipt["definition"] == change["definition"], "Switched phase version")
            status = change["status"]
            blocked = part.get("release", {}).get("fit", {}).get("status") == "blocked"
            if definition in self.replacements:
                birth = self.generated[definition][0]
                visits = self.repairs[birth["root"], definition]
                require(birth["sequence"] < here["sequence"] and
                        (not visits or visits[-1]["sequence"] < here["sequence"]), "Repeated or premature phase call")
                visits.append(dict(**here, decision=status, receipt=receipt["status"], blocked=blocked,
                                   targets=len(part["cells"]), use=paid[i]["id"] if i in paid else None))
            if not part["cells"] or blocked:
                continue
            considered.add(i)
            use = paid.get(i)
            require(use and use["definition"] == definition and use["status"] == receipt["status"],
                    "Phase lineage without a settled consumer")
            require(use["id"] not in self.used, "Repeated phase application")
            self.used.add(use["id"])
            self.counts["paid"] += 1
            occurrence = dict(**here, use=use["id"], role=use["role"], binding=use["binding"],
                              admission=part["admission"], status=receipt["status"])
            if status == "refuted":
                self.counts["refuted"] += 1
                if definition in self.generated and receipt["wrong"]:
                    old, scope, ports, training = self.generated[definition]
                    failure = dict(**occurrence, wrong=receipt["wrong"])
                    for x, y in receipt["wrong"]:
                        self.failures[scope, here["before"], here["event"], x, y].append((old, ports, training, failure))
            elif status == "admitted":
                grant = change["admission"]
                require(grant["definition"] == definition and grant["event"] == here["event"]
                        and grant["before"] == here["before"] and grant["group"] == group,
                        "Unrelated phase admission")
                require(receipt["status"] == "supported" and part["admission"] is None and group is not None
                        and group not in grant["source_groups"] and len(set(grant["source_groups"])) >= 2
                        and definition not in self.admissions, "Unproved phase qualification")
                self.admissions[definition] = grant
                for link in self.replacements.get(definition, ()):
                    link["validation"] = dict(**occurrence, grant=grant)
            elif status == "used" and definition in self.replacements:
                grant = self.admissions.get(definition)
                require(receipt["status"] == "supported" and grant and grant["id"] == part["admission"]
                        and grant["event"] != here["event"],
                        "Missing prior phase qualification")
                # Contrast the complete admitted phase composition. A second
                # provider of the same write removes any unique contribution.
                idx = part["phase"]["index"]
                full = next(r for r in chosen["relations"] if r["phase"] == part["phase"])
                providers = [p for p in parts if p["phase"] == part["phase"] and p["admission"]]
                other = emitted_rows(frame, idx, [p for p in providers if p["definition"] != definition])
                sites = {(x, y) for x, y, _ in part["cells"]}
                writes = {tuple(w) for w in full["writes"] if tuple(w[:2]) in sites}
                added = writes - set(map(tuple, other["writes"]))
                actual = frames[-1 if idx is None else idx]
                require(all(actual[y][x] == value for x, y, _, value in writes), "Unverified later phase use")
                independent = (group is not None and group != grant["group"] and group not in grant["source_groups"]
                               and here["before"] not in (grant["event"], grant["before"])
                               and all(here["before"] not in pair for pair in self.generated[definition][3]))
                payment = dict(**occurrence, group=group, independent=independent, emitted=len(writes), phase=idx,
                               unique_phase_writes=[list(w) for w in sorted(added)])
                for link in self.replacements[definition]:
                    link["reuses"].append(payment)
        require(considered == paid.keys(), "Missing phase audience")
        for image in generation["accepted"]:
            self.produce(image, here)

    def report(self):
        events, independent, writes = set(), set(), set()
        for link in self.links:
            for reuse in link["reuses"]:
                if not reuse["emitted"]:
                    continue
                events.add(reuse["root"])
                if reuse["independent"]:
                    independent.add(reuse["root"])
                    writes.update((reuse["root"], reuse["phase"], *w) for w in reuse["unique_phase_writes"])
        outcomes = Counter()
        versions = []
        for (origin, definition), calls in self.repairs.items():
            verdicts = {row["decision"] for row in calls}
            if not calls:
                condition = "no_calls"
            elif "refuted" in verdicts or "new_obligation" in verdicts:
                condition = "refuted"
            elif "used" in verdicts:
                condition = "used"
            elif "admitted" in verdicts:
                condition = "admitted"
            elif verdicts == {"awaiting_recurrence"} and all(not row["targets"] for row in calls):
                condition = "awaiting_only"
            else:
                condition = "unqualified"
            outcomes[condition] += 1
            versions.append(dict(origin=origin, definition=definition, calls=calls, condition=condition))
        failures = {link["failure"]["root"] for link in self.links}
        applications = {link["failure"]["use"] for link in self.links}
        return dict(**self.counts, links=self.links, repairs=versions, repair_outcomes=dict(outcomes),
                    refuted_events_with_repair=len(failures), refuted_uses_with_repair=len(applications),
                    reissued_events=len(events), independent_events=len(independent), unique_phase_writes=len(writes))
