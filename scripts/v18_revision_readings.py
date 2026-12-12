"""Track reads of revised numerical predictions without granting control credit."""

from collections import Counter, defaultdict


def version_port(row):
    return row["definition_version"], row["semantic_digest"], row["port"], row["phase"]


def numeric_key(row):
    if not row.get("numeric_scope") or row["window"] != "final":
        return None
    return version_port(row)


def scalar_expression(row):
    """Typed outputs can also expose a numeric scope, without a scalar program."""
    expression = row.get("expression")
    return isinstance(expression, dict) and set(expression) == {"code", "ports", "guard"}


def scalar_ports(definitions):
    ports = defaultdict(set)
    for q in definitions.values():
        if numeric_key(q) is not None and scalar_expression(q):
            ports[version_port(q)[:2]].add(q["port"])
    return ports


def numeric_columns(meaning, digest):
    """mechanism_meaning omits non-numeric output slots, preserving numeric order."""
    if not isinstance(meaning, dict) or "numeric" not in meaning:
        return None
    return tuple(frozenset(digest(expression) for expression in column) for column in meaning["numeric"])


def port_members(columns, ports, port):
    """Return a single proven column. Gaps may hide unbound numeric or non-numeric slots."""
    if columns is None or port not in ports:
        return None
    if len(ports) > len(columns):
        raise ValueError("More scalar outputs than published numerical columns")
    first = sum(p < port for p in ports)
    last = min(port - 1, first + len(columns) - len(ports))
    return columns[first] if first == last else None


def expression_category(expression, current, parents):
    if expression is None or current is None:
        return "undetermined"
    if expression not in current:
        raise ValueError("Numerical reader is absent from the replacement port")
    if not parents or None in parents:
        return "undetermined"
    present = {expression in parent for parent in parents}
    if len(present) != 1:
        return "undetermined"
    return "retained" if True in present else "added"


def count_readings(rows, selected, controls):
    """Partition query identifiers once. Neither a hit nor an attempt proves transfer."""
    values = Counter(rows.values())
    if values.keys() - {"supported", "refuted", "unread"}:
        raise ValueError("Unknown numerical revision outcome")
    verified = {ref for ref, outcome in rows.items() if outcome != "unread"}
    return dict(queries=len(rows), supported=values["supported"], refuted=values["refuted"],
                unread=values["unread"], selected_queries=sorted(verified & selected),
                action_inputs=sorted(verified & controls))


def scalar_refutations(readings, definitions, digest):
    """Separate program syntax from its uses. A repeated declaration gives no new observation."""
    programs = defaultdict(list)
    for refs in readings.values():
        for ref, status in refs.items():
            q = definitions[ref]
            if status == "refuted" and scalar_expression(q):
                programs[digest(q["expression"])].append(ref)
    result = []
    for code, refs in sorted(programs.items()):
        # Same syntax on two operands or mechanisms is not evidence of
        # semantic identity. Keep all original reader scopes distinct.
        uses = {(*version_port(definitions[r]), definitions[r]["channel"], definitions[r]["numeric_scope"])
                for r in refs}
        sample = min(refs)
        result.append(dict(syntax=code, expression=definitions[sample]["expression"],
                           sample=sample, queries=len(refs), uses=len(uses), refs_sha256=digest(sorted(refs))))
    return result


class NumericRevisions:
    """Only prior, still-live, independently contradicted ports can have later readers."""

    def __init__(self):
        self.live = {}
        self.records = []
        self.last = None
        self.later = {}

    def observe(self, event, definitions, changes, selected, controls, verify, digest, *, confirmation_group=None):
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

        ports = scalar_ports(definitions)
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
            current = port_members(origin["columns"], ports[key[:2]], key[2])
            buckets = {name: {} for name in ("added", "retained", "undetermined")}
            for ref, status in rows.items():
                q = definitions[ref]
                expression = digest(q["expression"]) if scalar_expression(q) else None
                buckets[expression_category(expression, current, origin["parents"])][ref] = status
            expressions = {name: count_readings(group, selected, set(controls)) for name, group in buckets.items()}
            reads.append(dict(origin=origin["event"], definition=key[0], semantics=key[1], port=key[2], phase=key[3],
                              retired_here=key[:2] in retired, outcomes_sha256=digest(sorted(rows.items())),
                              expressions=expressions, **count_readings(rows, selected, set(controls))))
        self.live = {k: v for k, v in self.live.items() if k[:2] not in retired}
        witnessed = defaultdict(set)
        checked_lineages = {}
        replacements = {}
        ancestors = defaultdict(set)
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
                    parent, replacement = change["parent_meaning"], change["replacement_meaning"]
                    comparable = (isinstance(parent, dict) and isinstance(replacement, dict) and
                                  parent.get("effect") is not None and parent["effect"] == replacement.get("effect"))
                    checked_lineages[id(change)] = (numeric_columns(parent, digest) if comparable else None,
                                                    numeric_columns(replacement, digest))
                key = change["replacement"], change["replacement_semantics"], port, phase
                old_columns, replacements[key] = checked_lineages[id(change)]
                parent_set = port_members(old_columns, ports[old, semantics], port)
                if (parent_set is not None and scalar_expression(definitions[ref])
                        and digest(definitions[ref]["expression"]) not in parent_set):
                    raise ValueError("Numerical counterexample is absent from its parent port")
                ancestors[key].add(parent_set)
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
                self.live[key] = dict(event=here, columns=replacements[key], parents=ancestors[key])
        if not reads and not published:
            return None
        row = dict(event=here, before=event["before_ref"], revisions=published, readings=reads)
        if failures := scalar_refutations(later, definitions, digest):
            row["refuted_programs"] = failures
            row["confirmation_group"] = confirmation_group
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
        required = {ref for ref, q in definitions.items() if q.get("holds") is not None}
        if (event["before_ref"] != c["before_ref"] or event["action"] != c["action"] or
                prediction["predicted_values"].get("question-" + label) != c or
                any(q["before_ref"] != event["before_ref"] or q["action"] != event["action"]
                    for q in definitions.values()) or required != set(c["queries"]) or
                {definitions[r]["definition"] for r in required} != chosen):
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


def value_key(value):
    if isinstance(value, list):
        return tuple(map(value_key, value))
    if isinstance(value, dict):
        return frozenset((k, value_key(v)) for k, v in value.items())
    return value


def query_disagreement(queries):
    """Maximize the worst-case exclusions over channels, as in MechanismPrediction.jl.

    An abstention conflicting with another answer also invalidates that definition.
    Equal declarations count once, regardless of the number of query references.
    """
    domains = defaultdict(dict)
    for q in queries:
        claims = domains[q["channel"]]
        answer = q["holds"], value_key(q["value"])
        if claims.setdefault(q["definition"], answer) != answer:
            claims[q["definition"]] = None
    scores = {}
    conflicts = 0
    for channel, claims in domains.items():
        yes, no = Counter(), Counter()
        for answer in claims.values():
            if answer is None:
                conflicts += 1
            elif answer[0] is True:
                yes[answer[1]] += 1
            elif answer[0] is False:
                no[answer[1]] += 1
            elif answer[0] is not None:
                raise ValueError("Invalid truth value in a numerical comparison")
        # The unseen outcome rejects all positive assertions. A match
        # restores its positive assertions and rejects its negative ones.
        outcomes = yes.keys() | no.keys() | {None}
        scores[channel] = sum(yes.values()) + min(no[v] - yes[v] for v in outcomes)
    best = max(scores.values(), default=0)
    return dict(separation=best, conflicting_definitions=conflicts,
                strongest_channels=sorted(c for c, score in scores.items() if score and score == best))


def score_ablation(definitions, requests, revised, votes):
    """Hold the dispatched command fixed. Separate scores from observed reads."""
    def profile(refs):
        asked = requests & refs
        observed = {ref: votes[ref] for ref in asked if votes.get(ref) in ("supported", "refuted")}
        supported = sum(v == "supported" for v in observed.values())
        pairs = opposed_readings(observed, {r: definitions[r]["channel"] for r in observed})
        return dict(declarations=len(refs), queries=len(asked), supported=supported,
                    refuted=len(observed) - supported, unread=len(asked) - len(observed), opposing_pairs=pairs,
                    **query_disagreement(definitions[r] for r in refs))

    # Retain abstentions while collapsing definitions. Only the signed
    # requests of the served contract may contribute observed outcomes.
    all_refs = set(definitions)
    return dict(full=profile(all_refs), revision_only=profile(all_refs & revised),
                without_revision=profile(all_refs - revised))


def checked_services(later, definitions, experiments, verified, arbitration, *, votes=None):
    readings = {ref: status for entries in later.values() for ref, status in entries.items()}
    signed = dict(votes or {})
    for ref, status in readings.items():
        if status == "unread":
            continue
        if signed.setdefault(ref, status) != status:
            raise ValueError("Numerical question and revision disagree on a signed reading")
    result = []
    for question, (selected, requests) in experiments.items():
        refs = requests & readings.keys()
        if not refs:
            continue
        outcomes = {ref: readings[ref] for ref in refs}
        channels = {ref: definitions[ref]["channel"] for ref in refs}
        pairs = opposed_readings(outcomes, channels)
        ablation = score_ablation(definitions, requests, set(readings), signed)
        action = definitions[min(refs)]["action"]
        matching = [p for p in arbitration["candidates"] if p["question"] == question and p["action"] == action]
        if not matching or any(p["separation"] != ablation["full"]["separation"] or
                               p["unit"] != "excluded_models" for p in matching):
            raise ValueError("Recomputed full-question separation differs from the frozen offer")
        if ablation["full"]["opposing_pairs"] and verified.get(question) != ("resolved", "distinguished_predictions"):
            raise ValueError("An opposing pair lacks an independently settled experiment")
        ranking = rank_dependency(arbitration, question, action=action, ablation=ablation)
        result.append(dict(question=question, selected=selected, requested=len(outcomes),
                           checked=sum(v != "unread" for v in outcomes.values()), opposing_pairs=pairs,
                           outcome=list(verified[question]) if question in verified else None,
                           ablation=ablation, ranking=ranking))
    return result


def rank_dependency(arbitration, question, *, action=None, ablation=None):
    """Compute two sensitivities of a single frozen decision.

    Vary just the served command's score with its ticket and domain fixed.
    Separately remove the entire question, which may rotate the service domain.
    Neither comparison supplies a receipt for any other command.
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
    result = dict(status="only_ready_question", original=before)
    if ablation is not None:
        score = ablation["without_revision"]["separation"]
        modified = [dict(p, separation=score) if p["question"] == question and p["action"] == action else p
                    for p in offers]
        reranked = rank(modified, ready, False)
        result["score_only"] = dict(original_separation=ablation["full"]["separation"],
                                    without_revision_separation=score, rank=reranked,
                                    scope_changed=before["scope"] != reranked["scope"],
                                    command_changed=before["action"] != reranked["action"],
                                    leader_changed=before["leader"] != reranked["leader"])
    if len(ready) == 1:
        return result
    after = rank([p for p in offers if p["question"] != question], ready - {question}, False)
    result.update(status="compared", without_question=after, scope_changed=before["scope"] != after["scope"],
                  command_changed=before["action"] != after["action"], leader_changed=before["leader"] != after["leader"])
    return result
