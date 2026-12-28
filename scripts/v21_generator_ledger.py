"""Check the committed generator ledger directly from immutable cognitive pages."""
from collections import Counter
from functools import lru_cache
import json

from scripts.v14_public_prefix import public_blob
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v20_target_audit import require
from scripts.v21_cover_readers import publish_reader, verify_reader
from scripts.v21_cover_revisions import checked_proposal
from scripts.v21_generator_lineage import active_lineage, original, publication_order, successor, unique, verify_transfer
from scripts.v21_modifier_publication import account_execution, publish_modifier, verify_record
from tests.bench.v14_computation_process import canonical, digest


def proposal_dependencies(p):
    roots = (ref for r in p["roots"] for ref in (r["id"], r["owner"], *r["reads"], *r["groups"]))
    return list(dict.fromkeys([p["parent"], p["method"]["definition"], p["child"]["definition"], *roots]))


def logical_ledger(saved):
    result = {}
    for key, value in saved.items():
        require(type(value) is str and (key == "cursor" or key.startswith(
            ("claim/", "adopt/", "edit/", "installed/", "reader/", "fold/"))), "Unknown generator state")
        result[key] = value if key == "cursor" else json.loads(value)
    return result


def check_transition(before, after, ticket, source, event, sequence, invalid, load, groups, game):
    """Previous diagnosis only. A repeated save, RESET or frozen event passes no source."""
    if source is None:
        require(before == after and ticket is None, "Change outside an ordinary receipt transaction")
        return
    actual, expected = logical_ledger(after), logical_ledger(before)
    previous = logical_ledger(before)
    results = []
    for key in sorted(expected):
        if key == "cursor":
            continue
        claim = expected[key]
        if claim["status"] in ("comparison", "adopted") and not invalid.isdisjoint(claim["reads"]):
            claim.update(status="withdrawn", retired=event)
            row = dict(id=claim["id"], record=claim["record"], status="withdrawn")
            if key.startswith("adopt/"):
                row.update(kind="adoption")
            elif key.startswith("edit/"):
                row.update(kind="modifier")
            elif key.startswith("installed/"):
                row.update(kind="modifier_adoption")
            elif key.startswith("reader/"):
                row.update(kind="reader")
            elif key.startswith("fold/"):
                row.update(kind="reader_adoption")
            results.append(row)
    cursor = before.get("cursor")
    seen, windows = set(), set()
    ref = source
    while ref != cursor:
        require(ref and ref not in seen, "Lost generator cursor")
        seen.add(ref)
        record = load(ref)
        certificate = (record.get("discovery") or {}).get("generator") or {}
        p = certificate.get("proposal", {})
        live = certificate.get("version") == 3
        current = active_lineage(previous, invalid, load) if live else original()
        window = record["id"]
        if p.get("status") == "proposed" and record["source_sequence"] < sequence:
            key = "claim/" + p["id"]
            if key not in expected:
                require(record["game"] == game, "Generator changed game")
                stale = (p["parent"] != current["generator"]["definition"] or
                         p.get("ancestors", []) != current["claims"])
                if not stale:
                    checked_proposal(record, groups, current)
                deps = unique([*proposal_dependencies(p), *current["reads"]])
                status = ("superseded" if window in windows else "stale_parent" if stale else
                          "comparison" if invalid.isdisjoint(deps) else "withdrawn")
                receipt = dict(id=p["id"], record=ref, status=status)
                expected[key] = dict(receipt, window=window, reads=deps if status == "comparison" else [],
                                     claimed=event, sequence=sequence)
                results.append(receipt)
        transfer = certificate.get("transfer") or {}
        if (live and window not in windows and transfer.get("status") == "fewer_rows"
                and record["source_sequence"] < sequence and record["game"] == game
                and record["phase"] == "settled" and not record["frozen"] and not record["cognition"]["open"]
                and certificate["active"]["claims"] == current["claims"]):
            claim = transfer["claim"]
            key = "adopt/" + claim["id"]
            offer = load(claim["record"])
            proposal = offer["discovery"]["generator"]["proposal"]
            child = successor(current, claim, proposal, ref, transfer)
            if (key not in expected and invalid.isdisjoint(child["reads"])
                    and publication_order(current, previous, claim, offer, record, ref, event, sequence,
                                          claim["id"], child["generator"]["definition"])):
                verify_transfer(record, current, previous, groups, invalid, load)
                receipt = dict(id=claim["id"], record=ref, status="adopted")
                expected[key] = dict(receipt, reads=child["reads"], groups=child["groups"],
                                     ancestors=current["claims"], definition=child["generator"]["definition"],
                                     parent=current["generator"]["definition"], claimed=event, sequence=sequence)
                results.append(receipt)
        if (live and window not in windows and invalid.isdisjoint(current["reads"])
                and record["source_sequence"] < sequence and record["game"] == game
                and record["phase"] == "settled" and not record["frozen"] and not record["cognition"]["open"]):
            publish_modifier(expected, results, previous, current, record, ref, event, sequence, invalid)
            publish_reader(expected, results, previous, current, record, ref, event, sequence, groups, invalid)
        windows.add(window)
        ref = record["previous_record"]
    expected["cursor"] = source
    require(canonical(expected) == canonical(actual), "Committed generator differs from the independent transition")
    for key in before.keys() & after.keys():
        if key != "cursor" and logical_ledger({key: before[key]})[key] == expected[key]:
            require(before[key] == after[key], "Generator rewrote a stable claim")
    receipt = (dict(version=1, event=event, source=source, results=results, before=digest(before),
                    after=digest(after)) if before != after else None)
    require(canonical(ticket) == canonical(receipt), "Missing, forged or duplicate generator transaction")


def checkpoint_protocol(run, session, manifest):
    """Check the serialized owner, independently of the supervisor's resume marker."""
    required = ("preservation_feedback_version", "method_pair_version", "generator_lineage_version",
                "recursive_discovery_version", "window_effect_reference_version")
    expected = {k: session[k] for k in required}
    expected.update(track_source_prefix=True, enforce_ordinary_closure=not session["frozen"],
                    diagnosis_version=session["self_diagnosis_version"])
    if "session_execution_version" in session or "session_digest" in run:
        version = session.get("session_execution_version")
        require(type(version) is int and version == 1, "Missing execution context protocol")
        expected["session_digest"] = digest(session)
    if "cover_reader_version" in session or "cover_reader_version" in run:
        reader = session.get("cover_reader_version")
        require(type(reader) is int and reader == 1 and session["generator_lineage_version"] == 1
                and session["recursive_discovery_version"] == 7, "Missing learned row reader protocol")
        expected["cover_reader_version"] = reader
    guard = session.get("receipt_guard_version", 0)
    require(type(guard) is int and guard in (0, 1) and
            (not guard or not session["frozen"] and expected.get("cover_reader_version") == 1)
            and ("receipt_guard_version" in run) == bool(guard), "Changed numerical receipt guard protocol")
    if guard:
        expected["receipt_guard_version"] = guard
    if "reader_derivation_version" in session or "reader_derivation_version" in run:
        derivation = session.get("reader_derivation_version")
        require(type(derivation) is int and derivation == guard, "Changed reader derivation protocol")
        expected["reader_derivation_version"] = derivation
    if "self_forecast_version" in session or "self_forecast_version" in run:
        version = session.get("self_forecast_version")
        require(type(version) is int and (version == 0 if session["frozen"] else version in (1, 2)) and
                (not version or session.get("window_carry_version") == 3 and session["generator_lineage_version"] == 1),
                "Changed self-forecast protocol")
        expected["self_forecast_version"] = version
    if "method_factor_version" in session or "method_factor_version" in run:
        factors = session.get("method_factor_version")
        require(type(factors) is int and factors in (1, 2) and session["method_pair_version"] == 1
                and session.get("cover_modifier_version") == 2, "Changed modifier attribution")
        expected["method_factor_version"] = factors
    if "cover_modifier_version" in session:
        expected["cover_modifier_version"] = session["cover_modifier_version"]
    if session.get("response_operator_version", 0) >= 44:
        require(expected.get("cover_modifier_version") == 2, "Missing modifier protocol")
    require(type(session["frozen"]) is bool and "intervention" in run and "ticket" in run
            and type(run.get("diagnosis_final")) is bool
            and all(type(run.get(k)) is type(v) and run[k] == v for k, v in expected.items()),
            "Changed checkpoint protocol or pending owner")
    tag = run.get("recovery")
    require(("recovery" in run) == ("recovery" in manifest) and tag == manifest.get("recovery"),
            "Inconsistent recovery checkpoint")
    if "recovery" in run:
        phase = manifest["changes"]["phase"]
        require(tag in ("settlement", "intervention", "reset", "maintenance")
                and run["ticket"] is None and not run["diagnosis_final"]
                and (phase in ("source_semantics", "event_fit", "cognitive_failure", "cognitive_timeout")
                     and run["intervention"] is not None if tag == "intervention"
                     else phase == "settled" and run["intervention"] is None)
                and (tag == "settlement" or "generator_revision" not in manifest),
                "Recovered work changed phase or issued a duplicate adoption")


def read_state(graph, blob, *, session=None, manifest=None):
    d = DispatchGraph(graph, blob)
    run = d.named(d.named(d.root)["run"])
    if session is not None:
        checkpoint_protocol(run, session, manifest)
    require(run["recursive_discovery_version"] == 7 and type(run["diagnosis_final"]) is bool
            and type(run["enforce_ordinary_closure"]) is bool, "Inconsistent generator contract")
    state = d.named(run["state"])
    ledger = d.mapping(state["generator"])
    deps = d.struct(state["knowledge"], "OnlineKnowledge", 25)[22]
    invalid = d.node(d.node(deps, "dependency_index")[2], "set")[2]
    require(all(type(v) is str for v in invalid), "Invalid generator withdrawals")
    return ledger, set(invalid), run["enforce_ordinary_closure"] and not run["diagnosis_final"]


def projection_modifier(prior, withdrawn, load):
    """Select the actual available parent even if the original input needed no lookup."""
    from scripts.v21_modifier_publication import state

    parent = active_lineage(prior, withdrawn, load)
    if parent["generator"]["definition"] == original()["generator"]["definition"]:
        eligible = state(parent, prior, withdrawn)
        if eligible["active"]["claims"] and withdrawn.isdisjoint(eligible["reads"]):
            return eligible["active"]
    return None


def check_projection(plan, epoch, ledger, invalid, load):
    from scripts.v21_operator_projection import replay_modifiers, representative

    require(epoch and plan["epoch"] == epoch, "Operator projection read a different dispatch epoch")

    def bind(withdrawn):
        return projection_modifier(prior, withdrawn, load)

    active = None
    rows = [r["columns"] for r in plan["call"]["answer"]["requirements"]]
    at = representative(rows, plan["version"])
    if plan["version"] == 2:
        require("representative" in plan and canonical(plan["representative"]) == canonical(at),
                "Incorrect projection representative in dispatch")
    if at and any(k.startswith("installed/") for k in ledger):
        prior = logical_ledger(ledger)
        active = bind(invalid)
    require(canonical(plan["active"]) == canonical(active), "Projection without its adopted, live modifier")
    if plan["call"]["mode"] != "modified":
        return None
    require(active, "Modified projection without installation")
    # Use precisely the page visible before dispatch. Re-run selection so
    # that an independent alternative may still win after a withdrawal.
    claims = active["claims"]
    last = bind(invalid | {claims[-1]})
    root = bind(invalid | {claims[0]})
    require((not last or claims[-1] not in last["claims"]) and
            (not root or set(claims).isdisjoint(root["claims"])), "Revoked lineage still selected")
    return replay_modifiers(plan, last, root)


def check_publications(public, order, ordinary, groups, game, frozen, *, projections=None):
    # Read only pages on the path to generator and invalidation owners. Bound
    # blob reuse to a single verification and drop the cache before returning.
    @lru_cache(maxsize=32)
    def blob(ref):
        return public_blob(public, ref)

    def load(ref):
        return json.loads(blob(ref))

    session = json.loads((public / "learning/session.json").read_bytes())
    require(session["frozen"] is frozen, "Different generator session")
    closed = set()
    head = previous = None
    prior_invalid = set()
    pending = dict(projections or {})
    replays = {}
    ledger = {}
    commits = claims = retired = probes = 0
    transfers = adoptions = active_calls = descendants = 0
    inherited = False
    modifiers = Counter()
    readers = Counter()
    for ref in sorted(order, key=order.get, reverse=True):
        m = load(ref)
        require(m["parent"] == previous, "Detached generator epoch")
        current, invalid, live = read_state(m["graph"], blob, session=session, manifest=m)
        progress = m.get("cognitive_progress") or {}
        event = m["event"]
        if m["changes"]["phase"] == "dispatch" and event in pending:
            replay = check_projection(pending.pop(event), previous, ledger, prior_invalid, load)
            if replay is not None:
                replays[event] = replay
        latest = [r["event"] for r in progress.get("closed", ())]
        require(len(latest) == len(set(latest)) and closed.isdisjoint(latest), "Repeated action settlement")
        closed.update(latest)
        if m.get("recovery") == "settlement":
            require(event in ordinary and event in latest, "Unpaid recovery settlement")
        if m.get("recovery") == "reset":
            require(event not in ordinary, "Ordinary action relabeled as reset")
        eligible = (live and not frozen and event in ordinary and m["changes"]["phase"] == "settled"
                    and not progress["open"] and event in latest)
        ticket = m.get("generator_revision")
        check_transition(ledger, current, ticket, head if eligible else None,
                         event, m["sequence"], invalid, load, groups, game)
        if ticket is not None:
            require("generator" in m["changes"]["writers"], "Unannounced generator update")
            commits += 1
            for row in ticket["results"]:
                if row.get("kind") in {"modifier", "modifier_adoption"}:
                    modifiers[row["status"]] += 1
                elif row.get("kind") in {"reader", "reader_adoption"}:
                    readers["commit_" + row["status"]] += 1
                else:
                    claims += int(row["status"] == "comparison")
                    retired += int(row["status"] == "withdrawn")
                    adoptions += int(row["status"] == "adopted")
        new_head = (m.get("self_diagnosis") or {}).get("record")
        require(head is None or new_head is not None, "Lost committed diagnosis head")
        if new_head is not None and new_head != head:
            record = load(new_head)
            require(record["previous_record"] == head, "Broken generator diagnosis chain")
            discovery = record.get("discovery") or {}
            certificate = discovery.get("generator") or {}
            eligible_reader = certificate.get("version") == 3 and session.get("cover_reader_version", 0) == 1
            require(("reader_revision" in discovery) == eligible_reader, "Lost or unexpected typed reader")
            if certificate.get("version") == 3:
                inherited = True
                prior = logical_ledger(current)
                parent = active_lineage(prior, invalid, load)
                verify_transfer(record, parent, prior, groups, invalid, load)
                if eligible_reader:
                    verified = verify_reader(record, parent, prior, groups, invalid)
                    required = session.get("reader_derivation_version", 0) == 1 and verified["status"] == "proposed"
                    require(required == ("derivation" in verified), "Missing or unexpected fold derivation")
                    readers["window_" + verified["status"]] += 1
                    calls = verified.get("calls", [])
                    readers["calls"] += len(calls)
                    if calls:
                        proof = prior["fold/" + verified["claim"]]
                        sources = {digest(m): m for m in discovery["sources"]}
                        for call in calls:
                            m = sources[call["id"]]
                            used = {groups.get(ref) for ref in (m["event"], *m["reads"])}
                            independent = None not in used and used.isdisjoint(proof["groups"])
                            readers["independent_calls" if independent else "prior_or_unknown_calls"] += 1
                if "modifier" in discovery:
                    require(session.get("method_factor_version", 0) == discovery.get("factors", {}).get("version", 0),
                            "Modifier opportunity protocol changed in diagnosis")
                    verify_record(record, parent, prior, invalid, totals=modifiers)
                    account_execution(modifiers, discovery)
                transfers += int(certificate["transfer"]["status"] == "fewer_rows")
                if parent["claims"]:
                    descendants += int(certificate["proposal"]["status"] == "proposed")
                    for tasks in (discovery, discovery.get("menu", {})):
                        for call in tasks.get("methods", []):
                            if execution := call["audit"].get("execution"):
                                require(canonical(execution["generator"]) == canonical(parent["generator"]),
                                        "Primary ignored a committed parent")
                                active_calls += 1
            probe = certificate.get("probe", {})
            if probe.get("status") == "compared":
                claim = probe["claim"]
                actual = logical_ledger(current).get("claim/" + claim["id"])
                require(actual and canonical(actual) == canonical(claim) and actual["status"] == "comparison"
                        and invalid.isdisjoint(actual["reads"]), "Probe without a live committed version")
                probes += 1
        previous, ledger, head, prior_invalid = ref, current, new_head, invalid
    require(not pending, "Projection outside the verified dispatch chain")
    result = dict(checkpoints=len(order), transactions=commits, comparisons=claims, withdrawals=retired, probes=probes)
    if modifiers:
        result["modifier"] = dict(modifiers)
    if readers:
        result["readers"] = dict(readers)
    if projections:
        result["projection_calls"] = len(projections)
        result["projection_modifications"] = sum(p["call"]["mode"] == "modified" for p in projections.values())
    if replays:
        result["projection_replays"] = replays
    if inherited:
        result.update(reduced_transfers=transfers, adoptions=adoptions, active_calls=active_calls, descendants=descendants)
    return result
