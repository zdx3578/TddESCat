"""Track reads of revised numerical predictions without granting control credit."""

from collections import Counter, defaultdict


def version_port(row):
    return row["definition_version"], row["semantic_digest"], row["port"], row["phase"]


def numeric_key(row):
    if not row.get("numeric_scope") or row["window"] != "final":
        return None
    return version_port(row)


def count_readings(rows, selected, controls):
    """Partition query identifiers once. Neither a hit nor an attempt proves transfer."""
    values = Counter(rows.values())
    if values.keys() - {"supported", "refuted", "unread"}:
        raise ValueError("Unknown numerical revision outcome")
    verified = {ref for ref, outcome in rows.items() if outcome != "unread"}
    return dict(queries=len(rows), supported=values["supported"], refuted=values["refuted"],
                unread=values["unread"], selected_queries=sorted(verified & selected),
                action_inputs=sorted(verified & controls))


class NumericRevisions:
    """Only prior, still-live, independently contradicted ports can have later readers."""

    def __init__(self):
        self.live = {}
        self.records = []
        self.last = None
        self.later = {}

    def observe(self, event, definitions, changes, selected, controls, verify, digest):
        self.later = {}
        here = event["event_id"]
        if self.last != event["before_ref"]:
            self.live.clear()
        self.last = here
        parents = defaultdict(list)
        retired = set()
        for change in changes:
            retired.add((change["withdrawn"], change["parent_semantics"]))
            if (not change.get("domain_continuous") or change["withdrawn"] == change["replacement"]
                    or change["parent_semantics"] == change["replacement_semantics"]):
                continue
            for ref in change.get("refuted_queries", ()):
                if ref in definitions and numeric_key(definitions[ref]) is not None:
                    parents[ref].append(change)
        if not self.live and not parents:
            verify(set())
            return None

        later = defaultdict(dict)
        for ref, definition in definitions.items():
            key = numeric_key(definition)
            if key in self.live and self.live[key]["event"] in definition["reads"]:
                later[key][ref] = "unread"

        needed = set(parents)
        for refs in later.values():
            needed.update(refs)
        # The verifier replays values from the raw frames. Keep these extra ports
        # out of the ordinary control, joint-goal and P24/P45 evidence sets.
        checked = {}
        for port in verify(needed):
            ref = port["ref"]
            if ref not in needed:
                continue
            key = version_port(definitions[ref])
            if key[:3] != (port["version"], port["semantics"], port["port"]):
                raise ValueError("Revised numerical reader changed its port")
            if ref in checked and checked[ref] != port["status"]:
                raise ValueError("Conflicting numerical reader outcomes")
            checked[ref] = port["status"]
            if ref in later.get(key, {}):
                later[key][ref] = port["status"]

        reads = []
        for key, rows in later.items():
            origin = self.live[key]
            reads.append(dict(origin=origin["event"], definition=key[0], semantics=key[1], port=key[2], phase=key[3],
                              retired_here=key[:2] in retired, outcomes_sha256=digest(sorted(rows.items())),
                              **count_readings(rows, selected, set(controls))))
        self.live = {k: v for k, v in self.live.items() if k[:2] not in retired}
        witnessed = defaultdict(set)
        checked_lineages = set()
        for ref, candidates in parents.items():
            if checked.get(ref) != "refuted":
                continue
            old, semantics, port, phase = version_port(definitions[ref])
            for change in candidates:
                if (old, semantics) != (change["withdrawn"], change["parent_semantics"]):
                    raise ValueError("Counterexample does not belong to the withdrawn definition")
                if id(change) not in checked_lineages:
                    if change["event_ref"] != here or any(
                            digest(change[k + "_meaning"]) != change[k + "_semantics"] for k in ("parent", "replacement")):
                        raise ValueError("Numerical revision lost its original semantic lineage")
                    checked_lineages.add(id(change))
                key = change["replacement"], change["replacement_semantics"], port, phase
                witnessed[(key, old, semantics)].add(ref)
        published = []
        for (key, old, semantics), refs in witnessed.items():
            entry = dict(event=here, withdrawn=old, parent_semantics=semantics,
                         definition=key[0], semantics=key[1], port=key[2], phase=key[3],
                         refuted_count=len(refs), sample_ref=min(refs), refuted_sha256=digest(sorted(refs)))
            published.append(entry)
            if key[:2] not in retired:
                # Multiple parents can lead to the same version. Attribute subsequent
                # reads to their common publishing event, never an arbitrary parent.
                self.live[key] = {"event": here}
        if not reads and not published:
            return None
        row = dict(event=here, before=event["before_ref"], revisions=published, readings=reads)
        self.later = later
        self.records.append(row)
        return row


def direct_experiments(decision, prediction, event, definitions):
    """Bind actual action consumers, including experiments served alongside the winner."""
    arbitration = decision.get("task_arbitration") or {}
    selected = (arbitration.get("choice") or {}).get("question")
    served = set(arbitration.get("served", ()))
    targets = {}
    for c in decision.get("question_contracts", ()):
        if c["source"] != "effect_discrimination" or c["reason"] != "distinguish_effect_definitions":
            continue
        label = c["question"]
        if label not in served:
            continue
        chosen = set(c["subject"])
        required = {ref for ref, q in definitions.items() if q["definition"] in chosen and q.get("holds") is not None}
        if (event["before_ref"] != c["before_ref"] or event["action"] != c["action"] or
                prediction["predicted_values"].get("question-" + label) != c or
                required != set(c["queries"]) or {definitions[r]["definition"] for r in required} != chosen):
            raise ValueError("Definition experiment changed its pre-dispatch forecasts")
        targets[label] = (label == selected, required)
    return targets


def opposed_readings(outcomes, channels):
    """Return one pair of opposite signed results per common public observable."""
    by_channel = defaultdict(dict)
    for ref in sorted(outcomes):
        status = outcomes[ref]
        if status in ("supported", "refuted"):
            by_channel[channels[ref]].setdefault(status, ref)
    return [dict(channel=name, **pair) for name, pair in sorted(by_channel.items()) if len(pair) == 2]


def checked_services(later, definitions, experiments, verified, arbitration):
    readings = {ref: status for entries in later.values() for ref, status in entries.items()}
    result = []
    for question, (selected, requests) in experiments.items():
        refs = requests & readings.keys()
        if not refs:
            continue
        outcomes = {ref: readings[ref] for ref in refs}
        channels = {ref: definitions[ref]["channel"] for ref in refs}
        pairs = opposed_readings(outcomes, channels)
        if pairs and verified.get(question) != ("resolved", "distinguished_predictions"):
            raise ValueError("An opposing pair lacks an independently settled experiment")
        result.append(dict(question=question, selected=selected, requested=len(outcomes),
                           checked=sum(v != "unread" for v in outcomes.values()), opposing_pairs=pairs,
                           outcome=list(verified[question]) if question in verified else None,
                           ranking=rank_dependency(arbitration, question)))
    return result


def rank_dependency(arbitration, question):
    """Remove one service request from the frozen rank, never a possible observation.

    This tests the whole question's contribution. A domain rotation can
    change the winner without showing a changed score in the original domain.
    """
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    if arbitration.get("action_comparison_version") != 3 or arbitration.get("service_vote_version") != 1:
        return None
    offers = [p for p in arbitration["candidates"] if p["ready"]]
    matching = [p for p in offers if p["question"] == question]
    if not matching or any(p["source"] != "effect_discrimination" or p["reason"] != "distinguish_effect_definitions"
                           or p["control"] or "planning_service" in p for p in matching):
        return None
    ready = set(arbitration["ranking_ready"])
    if question not in ready:
        return dict(status="outside_ranking")
    priority = frozen_history_priority(arbitration)
    index = arbitration["service_index"]

    def rank(candidates, eligible, check):
        choice, scope, counts = frozen_offer_ranking(candidates, eligible, index, priority=priority,
                                                    compatible=True, arbitration=arbitration, check_report=check)
        if check and choice != arbitration["choice"]:
            raise ValueError("Revision reader ranking differs from the actual arbitration")
        action = choice["action"]
        winner = action["id"], action.get("x", -1), action.get("y", -1)
        return dict(action=action, leader=choice["question"], scope=scope,
                    votes=counts[winner], compared_commands=len(counts))

    before = rank(offers, ready, True)
    if len(ready) == 1:
        return dict(status="only_ready_question", original=before)
    after = rank([p for p in offers if p["question"] != question], ready - {question}, False)
    return dict(status="compared", original=before, without_question=after,
                scope_changed=before["scope"] != after["scope"], command_changed=before["action"] != after["action"],
                leader_changed=before["leader"] != after["leader"])
