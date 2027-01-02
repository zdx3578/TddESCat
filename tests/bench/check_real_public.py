"""Validate the published real-interface learning chain."""

import json
import re
import sys
import tomllib
from contextlib import ExitStack
from hashlib import sha256
from importlib.metadata import version
from itertools import product
from math import prod
from pathlib import Path

from tddesc_tools.isolation import (
    EnvironmentStartupError,
    environment_server,
    NativeAccessUnavailable, NativeAccessViolation, native_access_evidence, run_native_solver, validate_public_access,
)
from tddesc_tools.public_run import (
    absolute_compute_settings,
    SUPERVISOR_BLOCKED,
    public_settings,
    supervise,
)
from tddesc_tools.run import (
    append_assertion,
    expected_assertions,
    julia_command,
    read_task,
    runtime_paths,
    write_json,
)

from scripts.v14_public_prefix import expand_effect_question_lists
from tests.bench.autonomous_audit import (
    OBSERVED_CONTACT_DOMAIN,
    SiteDomain,
    audit_contact_plan,
    audit_contact_sample,
    audit_progress_plan,
    audit_progress_sample,
    require,
)
from tests.bench.check_public25 import compare_public_frames, source_manifest
from tddesc_tools.contracts import Contracts, schema_id
from tests.bench.program_audit import audit_live_goal_programs
from tests.bench.policy_audit import PolicyAudit


def offline_capture(root, task, run):
    public = run / "public"
    private = run / "private"
    bundle = task["offline_bundle"]
    catalog = bundle / "offline_public_games_manifest.json"
    games = bundle / "environment_files"
    if not catalog.is_file() or not games.is_dir():
        write_json(
            public / "supervision.json",
            {"state": "BLOCKED", "reason": "missing_official_offline_bundle"},
        )
        return SUPERVISOR_BLOCKED
    runtime = runtime_paths(root)
    original = task["agent_config"]
    text = original.read_text(encoding="utf-8")
    values = tomllib.loads(text)
    game = values["environment"]["game_id"]
    base, revision = game.split("-", 1)
    if not re.fullmatch(r"[a-z0-9]{4}", base) or not re.fullmatch(
        r"[a-f0-9]{8}", revision
    ):
        raise ValueError("Expected a versioned official game id")
    ids = read_task(root / "config/acceptance/arc_public25.toml")["game_ids"]
    original_sources = source_manifest(catalog,games,ids)
    if game not in original_sources["games"]:
        raise ValueError("Requested game is not in the original public release")
    game_dir = games / base / revision
    metadata = game_dir / "metadata.json"
    game_file = game_dir / (base + ".py")
    assert json.loads(metadata.read_bytes())["game_id"] == game
    write_json(
        public / "arc-source.json",
        {
            "environment": "official_offline_http",
            "game_id": game,
            "game_source_sha256": sha256(game_file.read_bytes()).hexdigest(),
            "metadata_sha256": sha256(metadata.read_bytes()).hexdigest(),
            "catalog_sha256": sha256(catalog.read_bytes()).hexdigest(),
            "toolkit": version("arc-agi"),
            "engine": version("arcengine"),
        },
    )
    unlimited = values["execution"]["max_public_commands"] == "unlimited"
    timeout = 90 if unlimited else 20

    def server(directory, log):
        return environment_server(
            root,
            runtime,
            task["environment_config"],
            games,
            private / directory,
            run / "grade" / log,
            startup_timeout=timeout,
        )

    with ExitStack() as stack:
        try:
            url, server_pid = stack.enter_context(server("server", "environment.log"))
        except EnvironmentStartupError as first:
            if not unlimited:
                raise
            status = {"first": {"reason": first.reason, "exit_code": first.exit_code}}
            retry_record = run / "grade/environment-startup-retry.json"
            write_json(retry_record, status)
            try:
                url, server_pid = stack.enter_context(
                    server("server-start-retry", "environment-start-retry.log")
                )
            except EnvironmentStartupError as second:
                status["retry"] = {
                    "reason": second.reason,
                    "exit_code": second.exit_code,
                }
                write_json(retry_record, status)
                raise
            status["retry"] = {"reason": "ready"}
            write_json(retry_record, status)
        agent = public / "agent.toml"
        engine = (original.parent / values["learning"]["engine"]).resolve()
        projection = re.sub(
            r"(?m)^base_url\s*=.*$", f"base_url = {json.dumps(url)}", text
        )
        projection = re.sub(
            r"(?m)^engine\s*=.*$", f"engine = {json.dumps(str(engine))}", projection
        )
        policy = (original.parent / values["learning"]["policy_file"]).resolve()
        projection = re.sub(
            r"(?m)^policy_file\s*=.*$",
            f"policy_file = {json.dumps(str(policy))}",
            projection,
        )
        projection = absolute_compute_settings(original, values, projection)
        agent.write_text(projection, encoding="utf-8")
        paths = public_settings(root, agent, tomllib.loads(projection))
        access = native_access_evidence(root,runtime,url,public,
            private_paths=(bundle,private),service_pid=server_pid)
        write_json(public/"native-access.json",access)
        validate_public_access(json.loads((public/"native-access.json").read_bytes()),
                               root=root,runtime=runtime,public=public)
        code = supervise(root,agent,public,expected_paths=paths)
    if source_manifest(catalog,games,ids) != original_sources:
        raise ValueError("Official source changed during capture")
    return code


def public_scorecard_win(public, game_id, final):
    close = {}
    for file in sorted((public / "commands").glob("*.json"), reverse=True):
        command = json.loads(file.read_bytes())
        if command["kind"] == "close_scorecard":
            close = command
            break
    digest = close.get("response_blob")
    if close.get("completion") != "confirmed" or not digest:
        return False, None
    raw = (public / "blobs" / digest).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Scorecard response digest mismatch")
    won = final.get("state") == "WIN" and any(
        entry["id"] == game_id
        and entry["completed"]
        and any(
            row["guid"] == final["guid"] and row["state"] == "WIN"
            for row in entry["runs"]
        )
        for entry in json.loads(raw).get("environments", [])
    )
    return won, digest


def prospective_history_offer(offer):
    subject=offer.get("subject")
    if (offer["source"]=="relation" and offer["reason"]=="test_history_response"
            and isinstance(subject,list) and len(subject)>=5 and isinstance(subject[4],dict)):
        history=subject[4].get("history") or {}
        if history.get("ticket"):
            return history
    return {}


def frozen_spatial_priority(arbitration, offered, ranked, history, *, check=True):
    version=arbitration.get("spatial_start_version",0)
    visual=set(arbitration.get("visual_continuations",()))
    other=set(arbitration.get("branch_continuations",()))-visual

    def starts(p):
        if p["source"]!="spatial" or p.get("control") or "visual_continuation" in p:
            return False
        subject=p.get("subject") or []
        if len(subject)<2 or subject[1] is None:
            return False
        if p["reason"]=="test_unbound_spatial_action":
            return len(subject)==3 and subject[2] is not None
        return p["reason"] in ("experiment_on_unknown_visual_effect","experiment_on_contact_relation")

    launch={p["question"] for p in offered if starts(p)} if version and not (history or visual or other) else set()
    if not (visual or launch):
        if check and arbitration.get("spatial_starts",[])!=[]:
            raise ValueError("Unexpected spatial experiment start")
        return history
    commands=[p["action"] for p in offered if p["question"] in (visual or launch)]
    retries={p["contact_retry"]["before"] for p in offered if p["question"] in (visual or launch)
             and "contact_retry" in p and version>=2}

    def explicit_control(p):
        if p["source"]=="repeat_confirmation":
            return not any(p.get("subject")==[event,"reproduce_response","sequential"] for event in retries)
        return (p.get("control",False) and
               (p["source"]!="base" or p.get("conditional_control") or "receipt_goal" in p))

    conflict=any(p["question"] in ranked and p["action"] not in commands and explicit_control(p) for p in offered)
    if conflict:
        launch.clear()
    if check and (arbitration.get("spatial_starts",[])!=sorted(launch) or not launch<=ranked):
        raise ValueError("Spatial experiment start disagrees with the ready public round")
    return history or ((visual or launch) if not other and not conflict else set())


def frozen_history_priority(arbitration):
    offered=[p for p in arbitration["candidates"] if p.get("ready",True)]
    ready=set(arbitration["ready"])
    continuing=arbitration.get("history_continuations",[])
    starting=arbitration.get("history_starts",[])
    compatible=arbitration.get("service_vote_version")==1
    ranked=set(arbitration.get("ranking_ready",ready)) if compatible else ready
    ready_continuations={p["question"] for p in offered if prospective_history_offer(p).get("continuation") is True}
    if len(set(continuing))!=len(continuing) or not set(continuing)<=ready_continuations & ready:
        raise ValueError("History continuation has no ready prospective offer")
    control=False
    if "history_starts" in arbitration:
        control=any(p["question"] in ranked and (p["control"] or p["source"]=="repeat_confirmation") for p in offered)
        opportunities=set()
        if not continuing and not control:
            for p in offered:
                history=prospective_history_offer(p)
                if (history.get("window",0)>1 or history.get("controlled_requirement")) and history.get("continuation") is False:
                    opportunities.add(p["question"])
        if starting!=sorted(opportunities) or not opportunities<=ready:
            raise ValueError("Prospective history opportunity disagrees with the ready public round")
    version=arbitration.get("spatial_start_version",0)
    if type(version) is not int or version not in (0,1,2,3,4) or bool(version)!=("spatial_starts" in arbitration):
        raise ValueError("Unknown or incomplete spatial experiment start contract")

    def service_priority(history):
        return frozen_spatial_priority(arbitration,offered,ranked,history)

    review=arbitration.get("window_history_review")
    waiting=arbitration.get("window_history_wait")
    routing=arbitration.get("window_history_routing_version",1)
    if type(routing) is not int or routing not in (1,2,3):
        raise ValueError("Unknown history diagnosis routing version")
    if review is None and waiting is None:
        if routing>=2:
            raise ValueError("History routing version has no diagnostic request")
        return service_priority(set(continuing or starting))
    if "history_starts" not in arbitration:
        raise ValueError("History diagnosis omitted its prospective opportunities")
    if review is not None and waiting is not None:
        raise ValueError("A history request both waited and changed the original action")
    request=waiting if review is None else review["request"]
    candidate=None
    if continuing:
        reason="continuing_history"
    elif control:
        reason="committed_control"
    elif not starting:
        reason="no_history_start"
    elif any(p["action"]["id"]!=request["action_id"] or
             not (h:=prospective_history_offer(p)).get("probe") or h.get("window")!=2 or h.get("controlled_requirement") or
             h.get("answer")!="unknown" or h.get("state") is not None
             for p in offered if p["question"] in starting):
        reason="incompatible_history_start"
    else:
        original,_,_=frozen_offer_ranking(offered,ranked,arbitration["service_index"],priority=set(starting),
                                         compatible=compatible,arbitration=arbitration)
        selected,_,_=frozen_offer_ranking(offered,ranked,arbitration["service_index"],
                                         compatible=compatible,arbitration=arbitration)
        priority=set()
        deferred=None
        if routing>=2 and selected["question"] in starting:
            eligible=ranked.difference(starting)
            if eligible:
                alternative,_,_=frozen_offer_ranking(offered,ranked,arbitration["service_index"],priority=eligible,
                                                    compatible=compatible,arbitration=arbitration)
                if alternative["source"]=="intervention" and alternative["action"]["id"]==request["action_id"]:
                    deferred=dict(ordinary=selected,starts=starting)
                    selected=alternative
                    priority=eligible
        candidate=selected["action"]
        if selected["source"]!="intervention":
            reason="ordinary_not_intervention"
        elif candidate==original["action"]:
            reason="same_action"
        elif waiting is not None:
            # The independent window auditor checks this against the actual predecessor chain.
            reason="previously_confirmed"
        else:
            if (original!=review["original"] or selected!=review["selected"] or selected!=arbitration["choice"]
                    or deferred!=review.get("deferred")):
                raise ValueError("History diagnosis misstated the ordinary alternative")
            return priority
    if waiting is None or waiting["reason"]!=reason or waiting["candidate"]!=candidate:
        raise ValueError("History diagnosis changed its frozen action opportunity")
    return service_priority(set(continuing or starting))


def scientific_vote(row):
    return row.get("operational_vote", row.get("scientific_question", row["question"]))


def offer_merit(row):
    return row["information"] if row["unit"] == "nats" else row["separation"] if row["unit"] == "excluded_models" else 0


def offer_choice_rank(row):
    return offer_merit(row), "scientific_question" in row and row["source"] == "relation"


def planning_service(group, choice, ready):
    def select(source):
        if choice["source"] == source and "planning_service" in choice:
            return choice
        options = [p for p in group if p["source"] == source and "planning_service" in p and p["question"] in ready]
        if source == "program":
            ordinary = [p for p in options if p["reason"] != "test_program_numeric_step"]
            return max(ordinary or options, key=lambda p: (p["planning_service"]["repair"], offer_merit(p),
                       p["planning_service"]["step"] > 1, -p["planning_service"]["forecast_length"]), default=None)
        return max((p for p in options if not (p["planning_service"]["linked"] or p["planning_service"]["binding"])),
                   key=offer_merit, default=None)

    receipt_goal = "receipt_goal" in choice
    linked_goal = choice["source"] == "public_goal" and choice.get("planning_service", {}).get("linked")
    program = None
    if not receipt_goal and not linked_goal:
        program = select("program")
        if program is None:
            program = max((p for p in group if p["source"] == "program" and "planning_service" in p
                           and p["reason"] == "test_program_numeric_step"),
                          key=lambda p: p["planning_service"]["step"], default=None)
    goal = None if receipt_goal else select("public_goal")
    admitted = {p["question"] for p in group if p["source"] == "public_goal"
                and p.get("planning_service", {}).get("binding")}
    admitted.update(p["question"] for p in (program, goal) if p is not None)
    return admitted


def public_action_key(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def scientific_comparison_domain(record, cases):
    return dict(before_ref=record["before_ref"], context=record["context"], census=sorted(cases),
                history=record["request"]["premise"].get("history"))


def compatible_readers(certs):
    def readers(cert):
        return {(r["reader"], r["family"], r["phase"], r["window"], r["required"]) for r in cert["readers"]}
    reference = readers(certs[0])
    return all(readers(c) == reference for c in certs)


def joint_survivor_graph(outputs, choices, *, max_states=4096, max_edges=65536, max_reads=1048576):
    """Recompute each compatible subset by intersection of the reader's inverted index."""
    if not outputs:
        raise ValueError("Missing joint model census")
    groups = {frozenset(range(1, len(outputs)+1)): 1}
    layers = []
    edges = reads = 0
    for col, alphabet in enumerate(choices):
        if not alphabet:
            raise ValueError("Missing joint reader domain")
        edges += len(alphabet) * len(groups)
        reads += len(alphabet) * sum(map(len, groups))
        if edges > max_edges or reads > max_reads:
            return None
        index = {}
        for i, row in enumerate(outputs, 1):
            index.setdefault(row["values"][col], set()).add(i)
        free = index.get(None, set())
        next_counts, ids, matrix = {}, {}, []
        for current, paths in groups.items():
            arcs = []
            for value in alphabet:
                members = current.intersection(free).union(current.intersection(index.get(value, ())))
                if not members:
                    arcs.append(0)
                    continue
                arcs.append(ids.setdefault(members, len(ids)+1))
                if len(ids) > max_states:
                    return None
                next_counts[members] = next_counts.get(members, 0) + paths
            matrix.append(arcs)
        if not next_counts:
            raise ValueError("Reader domain excludes all declared models")
        layers.append(matrix)
        groups = next_counts
    return dict(version=1, layers=layers, terminals=[sorted(members) for members in groups],
                paths_hex=format(sum(groups.values()), "x"), edges=edges, reads=reads)


def checked_joint_distinction(records, original, *, compact=False):
    from tests.bench.v14_computation_process import digest, literal_prediction_cases, literal_reader

    census = sorted(literal_prediction_cases(original))
    domain = dict(scientific_comparison_domain(original, census), cutoff=original["cutoff"])
    by_reader = {}
    for record in records:
        if compact and scientific_comparison_domain(record, literal_prediction_cases(record)) != scientific_comparison_domain(original, census):
            raise ValueError("Joint distinction mixed histories, model identities or observation contexts")
        if record["action"] != original["action"] or record["cutoff"] != domain["cutoff"]:
            raise ValueError("Joint distinction mixed actions or evidence cutoffs")
        request = record["request"]
        for model in request["hypotheses"]:
            for port in model["ports"]:
                if "reader" in port:
                    reader = literal_reader(port)
                    by_reader[reader] = dict(reader=reader, family=port["family"], channel=port["channel"],
                                             phase=request["phase"], window=request["window"], required=False)
    cases = [literal_prediction_cases(r) for r in records]
    readers = sorted({ref for case in cases for ports in case.values() for ref in ports} & set(by_reader))
    if not readers:
        return None
    outputs = []
    for model in census:
        values = []
        for ref in readers:
            seen = {digest(case[model][ref]["value"]) for case in cases if ref in case[model]}
            values.append("inconsistent" if len(seen) > 1 else next(iter(seen), None))
        outputs.append(dict(model=model, values=values))
    certificate = dict(domain=domain, action=original["action"], readers=[by_reader[r] for r in readers],
                       questions=sorted({digest(r) for r in records}), outputs=outputs, unit="excluded_models")
    choices = [sorted({o["values"][i] for o in outputs} - {None}) or [None] for i in range(len(readers))]
    if any("inconsistent" in o["values"] for o in outputs) or prod(map(len, choices)) > 4096:
        failure = "inconsistent_prediction" if any("inconsistent" in o["values"] for o in outputs) else "branch_limit"
        if compact and failure == "branch_limit":
            graph = joint_survivor_graph(outputs, choices)
            if graph is not None:
                conditional = len(census) - max(map(len, graph["terminals"]))
                return dict(certificate, status="compared", branches=[], survivor_graph=graph,
                            guaranteed=0, conditional=conditional, unread_models=census)
        return dict(certificate, status=failure, branches=[], guaranteed=None, conditional=None)
    branches = []
    # Julia advances the first reading index first. Each row still uses the declared reader order.
    for reversed_values in product(*reversed(choices)):
        values = list(reversed(reversed_values))
        members = [o["model"] for o in outputs if all(v is None or v == x for v, x in zip(o["values"], values))]
        if members:
            branches.append(dict(values=values, members=members))
    conditional = len(census) - max(len(b["members"]) for b in branches)
    return dict(certificate, status="compared", branches=branches, unread_models=census, conditional=conditional, guaranteed=0)


def checked_projected_inputs(proof, enabled, menus, transitions, root):
    """Rebuild visible labels and the retained joint bindings per legal command."""
    from scripts.v14_public_validation import semantic_digest

    inputs = proof["projected_inputs"]
    views = {v["id"]: v for v in inputs["views"]}
    bindings = {(r["state"], tuple(r["action"])): r for r in inputs["bindings"]}
    if (views.keys() != enabled.keys() or len(views) != len(inputs["views"])
            or bindings.keys() != transitions.keys() or len(bindings) != len(inputs["bindings"])
            or not root or not set(inputs["frontier"]) <= enabled.keys()):
        raise ValueError("Inconsistent projected input census")
    for state, view in views.items():
        label = semantic_digest({k: view[k] for k in ("frame", "shape", "actions")})
        if menus[state] != [label] or state in root and menus[state] != menus[1]:
            raise ValueError("Policy selected a hidden interpretation as an observation")
        for aid, x, y in enabled[state]:
            if aid not in view["actions"] or not (0 <= x < 64 and 0 <= y < 64 if aid == 6 else x == y == -1):
                raise ValueError("Policy command escaped its public menu")
    for key, row in bindings.items():
        def binding(entry):
            return entry["rule"], semantic_digest(entry["expected"])

        retained = {binding(e) for e in row["edges"]}
        candidates = {binding(c) for c in row["candidates"]}
        denied = {c["rule"] for c in row["refuted"]}
        transition = transitions[key]
        scope = {k for k in candidates if k[0] not in denied}
        if row.get("binding") is not None:
            if (key[0] not in root or len(row["edges"]) != 1
                    or row["edges"][0]["rule"] != row["binding"] or not retained <= scope):
                raise ValueError("Unwitnessed interpretation in a joint root")
            scope = retained
        if (not retained <= scope or not denied <= {rule for rule, _ in candidates}
                or set(transition["successors"]) != {e["target"] for e in row["edges"]}
                or transition["complete"] and (not retained or row["unresolved"] or retained != scope)
                or any(proof["versions"].get(c["rule"]) != c["mechanism"]
                       for c in row["candidates"] if binding(c) in retained)):
            raise ValueError("Closed projection dropped a candidate, read or successor")
    if any(enabled[s] != enabled[1] for s in root):
        raise ValueError("Joint roots changed the available commands")
    for action in enabled[1]:
        canonical = bindings.get((1, action), {})
        union = set()
        for state in root:
            observed = bindings.get((state, action), {})
            if any(canonical.get(k) != observed.get(k)
                   for k in ("candidates", "unresolved", "refuted", "receipts", "partition")):
                raise ValueError("A root changed its original candidates")
            union.update(semantic_digest(e) for e in observed.get("edges", ()))
        if union != {semantic_digest(e) for e in canonical.get("edges", ())}:
            raise ValueError("Joint roots do not cover their original alternatives")


def checked_projection_prefix(inputs, enabled, transitions, root, goal, *, prefix_version=None, remaining=None,
                              prepare_comparison=False):
    """Recover earliest concrete distances, including edges in open scopes.

    Interpretation roots are aliases of concrete state 1. They do not
    consume a command. A goal reached at the horizon needs no more expansion.
    """
    if prefix_version is not None:
        if type(prefix_version) is not int or prefix_version not in (0, 1):
            raise ValueError("Unsupported projection prefix contract")
        if prefix_version and (type(remaining) is not int or not 1 < remaining <= 2**63-1):
            raise ValueError("Missing budget for projected preparation")
        bounded = bool(prefix_version and remaining != 2**63-1)
        if bounded != ("prefix" in inputs):
            raise ValueError("Projection prefix differs from the session budget contract")
    if "prefix" not in inputs:
        return
    prefix = inputs["prefix"]
    if (not isinstance(prefix, dict) or set(prefix) != {"version", "remaining", "reserved", "depth", "boundary", "terminal"}
            or any(type(prefix[k]) is not int for k in ("version", "remaining", "reserved", "depth"))
            or prefix["version"] != 1 or prefix["reserved"] != 1
            or not 1 < prefix["remaining"] < 2**63-1 or prefix["depth"] != prefix["remaining"]-1
            or remaining is not None and prefix["remaining"] != remaining
            or any(not isinstance(prefix[k], list) or any(type(i) is not int for i in prefix[k])
                   for k in ("boundary", "terminal"))):
        raise ValueError("Projected prefix changed the remaining actions or consumer reserve")
    # Contrast probes retarget the already checked graph to a nonterminal
    # belief. Its original terminal set determines where expansion stopped.
    terminal = set(prefix["terminal"])
    if (sorted(terminal) != prefix["terminal"] or not terminal <= enabled.keys()
            or not prepare_comparison and terminal != goal):
        raise ValueError("Projected prefix changed its terminal states")
    distance = dict.fromkeys({1, *root}, 0)
    pending = list(distance)
    for state in pending:
        for action in enabled[state]:
            for child in transitions.get((state, action), {}).get("successors", ()):
                if child not in distance:
                    distance[child] = distance[state]+1
                    pending.append(child)
    depth = prefix["depth"]
    boundary = {state for state, steps in distance.items() if steps == depth and state not in terminal}
    if (distance.keys() != enabled.keys() or max(distance.values()) > depth
            or sorted(boundary) != prefix["boundary"] or not boundary <= set(inputs["frontier"])
            or any(enabled[s] for s in boundary | terminal) or terminal.intersection(inputs["frontier"])):
        raise ValueError("Projected horizon dropped an open branch or expanded beyond the dispatch budget")


def projection_guarantees(proof, *, prepare_comparison=False, workload=None, prefix_version=None, remaining=None):
    enabled = {row["state"]: set(map(tuple, row["actions"])) for row in proof["enabled"]}
    menus = {row["state"]: row["labels"] for row in proof["observations"]}
    transitions = {(row["state"], tuple(row["action"])): row for row in proof["transitions"]}
    states, goal, root = set(proof["states"]), set(proof["goal"]), frozenset(proof["belief"])
    if (set(enabled) != states or set(menus) != states or not root <= states or not goal <= states
            or len(enabled) != len(proof["enabled"]) or len(menus) != len(proof["observations"])
            or len(transitions) != len(proof["transitions"])):
        raise ValueError("Projected action consequences changed their finite domain")
    for (state, action), row in transitions.items():
        if (state not in states or action not in enabled[state] or not set(row["successors"]) <= states
                or not set(row["reads"]) <= proof["versions"].keys()):
            raise ValueError("Projected successor or read escaped the frozen domain")

    if "projected_inputs" in proof:
        checked_projected_inputs(proof, enabled, menus, transitions, root)
    checked_projection_prefix(proof.get("projected_inputs", {}), enabled, transitions, root, goal,
                              prefix_version=prefix_version, remaining=remaining, prepare_comparison=prepare_comparison)

    def successors(belief, action):
        branches, reads = {}, set()
        if not all(action in enabled[s] for s in belief):
            return None, reads
        for state in belief:
            row = transitions.get((state, action))
            if (row is None or row["domain"] != "proven" or not row["complete"] or row["failed"]
                    or not row["successors"] or any(not menus[s] for s in row["successors"])):
                return None, reads
            reads.update(row["reads"])
            for destination in row["successors"]:
                for label in menus[destination]:
                    branches.setdefault(label, set()).add(destination)
        return {k: frozenset(v) for k, v in branches.items()}, reads

    pending, seen, graph, ranks = [root], {root}, {}, {}
    missing = bool(proof.get("projected_inputs", {}).get("frontier"))
    interrupted, work = False, 0
    # The projection is built over finite concrete states. Ranks are least
    # fixed-point layers over observation beliefs, with no early root exit.
    for belief in pending:
        reached = belief == goal if prepare_comparison else belief <= goal
        if reached:
            ranks[belief] = 0
        if reached and belief != root:
            continue
        common = set.intersection(*(enabled[s] for s in belief))
        complete = []
        for action in sorted(common, key=lambda a: repr(a)):
            if work == proof["max_work"]:
                interrupted = True
                break
            work += 1
            branches, _reads = successors(belief, action)
            if not branches:
                missing = True
                continue
            if prepare_comparison and any(successors([s], action)[0].keys() != branches.keys() for s in belief):
                continue
            complete.append(branches)
            for key in sorted(branches):
                child = branches[key]
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
        graph[belief] = complete
    while True:
        new = {belief: min(1 + max(ranks[child] for child in branches.values()) for branches in alternatives
                           if branches and all(child in ranks for child in branches.values()))
               for belief, alternatives in graph.items() if belief not in ranks
               and any(branches and all(child in ranks for child in branches.values()) for branches in alternatives)}
        if not new:
            break
        ranks.update(new)
    if workload is not None:
        # Count only the graph actually reconstructed before the work cut.
        # This does not charge verifier work as solver CPU or memory.
        workload.update(states=len(states), roots=len(root), beliefs=len(seen), explored=len(graph),
                        common_commands_examined=work, ranked_beliefs=len(ranks),
                        visible_branches=sum(len(split) for choices in graph.values() for split in choices),
                        complete_choices=sum(len(choices) for choices in graph.values()),
                        missing=missing, interrupted=interrupted, root_rank=ranks.get(root))
    return successors, ranks, missing, interrupted


def checked_root_consequence(root, arbitration, cache):
    scope = root["domain"]
    ref = scope["projection"]
    proof = arbitration["planning_proofs"][ref]
    if sha256(json.dumps(proof, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest() != ref:
        raise ValueError("Frozen root comparison changed its projection")
    if scope["belief"] != proof["belief"] or scope["goal"] != proof["goal"]:
        raise ValueError("Root consequence changed its premise or target")
    if ref not in cache:
        cache[ref] = projection_guarantees(proof)
    successors, ranks, missing, interrupted = cache[ref]
    branches, reads = successors(frozenset(scope["belief"]), tuple(root["action"]))
    rows = [dict(label=k, belief=sorted(v, key=str), guaranteed=ranks.get(v)) for k, v in sorted((branches or {}).items())]
    cost = 1 + max(row["guaranteed"] for row in rows) if rows and all(r["guaranteed"] is not None for r in rows) else None
    if cost is not None:
        status = "guaranteed_bound" if missing or interrupted else "minimal_guarantee"
    elif rows:
        status = "work_limit" if interrupted else "incomplete" if missing else "no_policy_in_scope"
    else:
        status = root["status"]
        if status not in ("action_unavailable", "unknown_successor_scope", "unknown_observation"):
            raise ValueError("Unread successors acquired a root control guarantee")
    if (root["guaranteed"] != cost or root["branches"] != rows or root["status"] != status
            or any(proof["versions"].get(k) != v for k, v in root["reads"].items())
            or cost is not None and not reads <= root["reads"].keys()):
        raise ValueError("Root action has a different guaranteed consequence")
    return root


def checked_opportunities(offers, groups, ready, arbitration):
    from scripts.v14_public_validation import minimal_distinction_cover

    before = arbitration["comparison_before"]
    remaining = arbitration["remaining_actions"]
    if type(remaining) is not int or remaining < 1:
        raise ValueError("Invalid remaining action budget")
    duties, cache = {}, {}
    preparing, direct = set(), set()
    history = set(arbitration["history_continuations"])
    branches = set(arbitration["branch_continuations"])
    for p in offers:
        q = p["question"]
        if q not in ready:
            continue
        if "receipt_goal" in p:
            duties["0:receipt:" + q] = {q}
        elif "goal_continuation" in p:
            duties["1:goal:" + q] = {q}
        elif q in history:
            duties["2:history:" + q] = {q}
        elif q in branches:
            label = "3:branch:" + q
            duties[label] = {q}
            visual = p.get("visual_continuation")
            if visual and visual["next"]["prepares"] and not p["control"]:
                preparing.add(label)
            else:
                direct.add(label)
        if "root_consequence" not in p:
            continue
        root = checked_root_consequence(p["root_consequence"], arbitration, cache)
        a = p["action"]
        if (root["domain"]["before_ref"] != before or root["domain"]["goal_ref"] != p["subject"][0]
                or root["action"] != [a["id"], a.get("x", -1), a.get("y", -1)]):
            raise ValueError("A continuation changed its goal, predecessor or command")
        if p["control"] and root["guaranteed"] is not None and root["guaranteed"] < remaining:
            duties.setdefault("4:policy:" + root["domain"]["goal_ref"], set()).add(q)
    if not duties:
        return None
    labels = sorted(duties)
    missing = {}
    for i, leader in enumerate(offers, 1):
        if leader["question"] not in ready:
            continue
        a = leader["action"]
        group = groups[a["id"], a.get("x", -1), a.get("y", -1)]
        tickets = planning_service(group, leader, ready)
        served = {p["question"] for p in group if p["question"] in ready and
                  ("receipt_goal" not in p and p["question"] not in history or p["question"] == leader["question"]) and
                  ("planning_service" not in p or p["question"] in tickets)}
        missing[i] = {j for j, d in enumerate(labels, 1) if served.isdisjoint(duties[d])}
    eligible = [i for i, omitted in missing.items() if not omitted]
    conflict = None
    if not eligible:
        conflict = minimal_distinction_cover(missing.values(), missing.keys())
        if arbitration.get("revision_service_version") in (3, 4):
            tiers = [{d for d in labels if d.startswith(str(i) + ":")} for i in range(5)]
            tiers.insert(4, tiers[3] - (preparing - direct))
            losses = {i: [len(t & {labels[j-1] for j in lost}) for t in tiers] for i, lost in missing.items()}
            best = min(losses.values())
            return dict(duties=labels, eligible=[i for i in missing if losses[i] == best],
                        conflict=conflict, unserved_by_priority=best)
        eligible = list(missing)
        for j in range(1, len(labels) + 1):
            eligible = [i for i in eligible if j not in missing[i]] or eligible
    return dict(duties=labels, eligible=eligible, conflict=conflict)


def checked_comparison_rows(groups, leaders, ready, arbitration):
    from tests.bench.v14_computation_process import literal_prediction_cases

    registry = arbitration.get("scientific_questions", {})
    domains = {k: scientific_comparison_domain(r, cases) for k, r in registry.items()
               if (cases := literal_prediction_cases(r)) and len(cases) >= 2}
    rows, cache = [], {}
    for key in sorted(leaders):
        lead = leaders[key]
        original = lead.get("scientific_question")
        science = None
        if original in domains:
            ids = sorted({p["scientific_question"] for p in groups[key] if p["question"] in ready
                          and p.get("scientific_question") in domains and domains[p["scientific_question"]] == domains[original]})
            science = checked_joint_distinction([registry[k] for k in ids], registry[original],
                                                compact=arbitration.get("joint_distinction_version") in (1, 2))
        goal = lead.get("root_consequence")
        if goal is not None:
            if tuple(goal["action"]) != key or goal["domain"]["goal_ref"] != lead["subject"][0]:
                raise ValueError("Projected action was compared against another goal")
            goal = checked_root_consequence(goal, arbitration, cache)
        row = dict(action=list(key), question=lead["question"], science=science, goal=goal)
        if arbitration["action_comparison_version"] == 3:
            tickets = planning_service(groups[key], lead, ready)
            consequences, roots = [], []
            for p in groups[key]:
                if "root_consequence" not in p:
                    continue
                root = checked_root_consequence(p["root_consequence"], arbitration, cache)
                if (tuple(root["action"]) != key or root["domain"]["goal_ref"] != p["subject"][0]
                        or root["domain"]["before_ref"] != arbitration["comparison_before"]):
                    raise ValueError("Accompanying preparation lost its command or source")
                served = p["question"] in ready and p["question"] in tickets
                consequences.append(dict(question=p["question"], root_consequence=root, serviceable=served))
                if served and root not in roots:
                    roots.append(root)
            row.update(consequences=consequences, goal=roots[0] if len(roots) == 1 else None)
        rows.append(row)
    return rows


def joint_read_bound(cert):
    if cert is None:
        return None
    if cert["status"] != "compared":
        return dict(status=cert["status"])
    census = cert["domain"]["census"]
    n = len(census)
    if not n:
        return dict(status="empty_census")
    graph = cert.get("survivor_graph")
    sizes = [len(m) for m in graph["terminals"]] if graph else [len(b["members"]) for b in cert["branches"]]
    if n != len(set(census)) or not sizes or min(sizes) < 1 or max(sizes) > n:
        raise ValueError("Invalid joint alternative set")
    unread = not all(c["required"] for c in cert["readers"])
    worst = max(sizes + [len(cert["unread_models"])])
    if (cert["unread_models"] != (census if unread else []) or cert["guaranteed"] != n-worst or
            cert["conditional"] != n-max(sizes)):
        raise ValueError("Incorrect readable or guaranteed reduction")
    return dict(status="compared", population=n, worst=worst, guaranteed=n-worst, readable=max(sizes),
                unread=unread, worst_pairs_upper=worst*(worst-1)//2, bits_log2=[n, worst], additional_commands=1)


def comparison_scores(rows, scores, *, tradeoffs=False, compact=False, finite_route=False):
    goals = [r["goal"] for r in rows]
    science = [r["science"] for r in rows]
    comparable_goals = all(g is not None and g["guaranteed"] is not None and g["domain"] == goals[0]["domain"] for g in goals)
    comparable_science = all(s is not None and s["status"] == "compared" and s["domain"] == science[0]["domain"] for s in science)
    if finite_route:
        from fractions import Fraction
        if comparable_goals:
            return "guaranteed_actions", [-g["guaranteed"] for g in goals]
        if any(g is not None for g in goals):
            return "fair_service", [0] * len(rows)
        if comparable_science:
            bounds = [joint_read_bound(s) for s in science]
            if any(r["guaranteed"] for r in bounds):
                return "worst_remaining_fraction", [-Fraction(r["worst"], r["population"]) for r in bounds]
    if tradeoffs and comparable_goals and comparable_science:
        pairs = [(g["guaranteed"], s["guaranteed"]) for g, s in zip(goals, science, strict=True)]
        frontier = [int(not any(b != a and b[0] <= a[0] and b[1] >= a[1] for b in pairs)) for a in pairs]
        return "goal_and_guaranteed_exclusions", frontier
    if comparable_goals:
        return "guaranteed_actions", [-g["guaranteed"] for g in goals]
    if comparable_science:
        if any(s["guaranteed"] > 0 for s in science):
            return "guaranteed_exclusions", [s["guaranteed"] for s in science]

        def readable(s):
            return {(r["family"], r["window"], r["phase"]) for r in s["readers"]}

        if compatible_readers(science) if compact else all(readable(s) == readable(science[0]) for s in science):
            return "conditional_exclusions", [s["conditional"] for s in science]
    return "fair_service", [0] * len(rows) if any(r["goal"] or r["science"] for r in rows) else scores


def checked_preserving_choice(rows, order, counts, leaders, offers, ready, arbitration):
    requests = arbitration.get("preservation_requests")
    if not requests:
        return None
    first = order[0]
    baseline = rows[first]
    root = baseline["goal"]
    if (root is None or root["guaranteed"] is None or root["guaranteed"] >= arbitration["remaining_actions"]
            or any(r["science"] is not None or not r["goal"] or r["goal"]["domain"] != root["domain"]
                   or r["goal"]["guaranteed"] is None for r in rows)):
        return None
    tied = []
    for i in order:
        row = rows[i]
        key = tuple(row["action"])
        p = leaders[key]
        if (row["goal"]["guaranteed"] == root["guaranteed"] and counts[key] == counts[tuple(baseline["action"])]
                and p["source"] == "public_goal" and p["control"] and p.get("root_consequence") == row["goal"]):
            tied.append(row)
    require_comparison = arbitration.get("preservation_feedback_version") == 1
    if (require_comparison and len(tied) < 2) or baseline not in tied:
        return None
    live = {p["question"]: p for p in offers if p["question"] in ready and p["control"]
            and (p.get("control_use") or {}).get("mode") == "adopt"}
    for request in requests:
        if request["goal"] != root["domain"]["goal_ref"]:
            continue
        needs = request["requirements"]
        if not all(r["question"] in live and live[r["question"]]["action"] == r["action"]
                   and all(live[r["question"]]["control_use"][k] == r[k] for k in ("scope", "grant")) for r in needs):
            continue
        proof = arbitration["planning_proofs"][root["domain"]["projection"]]
        menus = {v["id"]: set(v["actions"]) for v in proof["projected_inputs"]["views"]}
        readings = []
        for row in tied:
            states = sorted({s for b in row["goal"]["branches"] for s in b["belief"]})
            if not states:
                raise ValueError("A guaranteed preparation omitted all successor states")
            common = set.intersection(*(menus[s] for s in states))
            missing = [i for i, r in enumerate(needs, 1) if r["action"]["id"] not in common]
            readings.append(dict(action=row["action"], states=states, missing=missing))
        preserved = [r["action"] for r in readings if not r["missing"]]
        if require_comparison and not preserved:
            continue
        return dict(id=request["id"], window=request["window"], baseline=baseline["action"],
                    winner=preserved[0] if preserved else baseline["action"], readings=readings, predicted=bool(preserved))
    return None


def experiment_dispatch_cost(p):
    """Cost of a new attempt, not a claim about the future response.

    EffectPreparationAudit independently reconstructs the sources and the
    complete route from the public prefix. A continuation already has a
    service obligation, so never count it as another initial opportunity.
    """
    cap = p.get("capability")
    if cap is None or cap["previous"] is not None:
        return None
    if (p["source"] != "public_goal" or p["control"] is not False or p["ready"] is not True
            or p["contrast"] is not True or p["unit"] != "controlled_contrast"
            or p.get("planning_service") != dict(linked=False, binding=False)):
        raise ValueError("Experimental deadline has no eligible planning ticket")
    goal = cap["goal"]
    if "route" in cap:
        route = cap["route"]
        if (p["reason"] != "route_observed_effect" or route["confirmed"] or not route["steps"]
                or cap.get("live") is None or "chain" in goal):
            raise ValueError("Experimental deadline lost its initial route")
        first = route["steps"][0]
        rank = first["rank"]
        if (type(rank) is not int or not 0 < rank < 2**63-1
                or tuple(first["action"]) != public_action_key(p["action"])):
            raise ValueError("Experimental deadline lost its guaranteed route bound or command")
        return "route", rank + 1
    if p["reason"] != "prepare_observed_effect" or goal["condition"]["producer"] != p["action"]:
        raise ValueError("Experimental deadline changed its producer")
    if "chain" not in goal:
        return "pair", 2
    if goal["confirmed"] or goal["stage"] != 0 or len(goal["chain"]) < 2:
        raise ValueError("An experimental chain cannot restart after a confirmed prefix")
    return "chain", len(goal["chain"]) + 1


def experiment_rotation(rows, coverage, remaining, index):
    """Give each command one place regardless of aliases and ticket count."""
    by_command = {}
    for row in rows:
        if row["admitted"] and row["required"] == remaining:
            by_command.setdefault(row["action"], set()).add(row["question"])
    due = sorted(by_command)
    if not due or not coverage:
        return due, None, None, None
    rotation = index // 2
    if index % 2 == 0:
        return due, "coverage", rotation, None
    action = due[rotation % len(due)]
    choices = sorted(by_command[action])
    question = choices[(rotation // len(due)) % len(choices)]
    return due, "experiment", rotation, (action, question)


def checked_experiment_deadlines(offers, ready, selection, index, arbitration, *, protected, cover):
    remaining = arbitration["remaining_actions"]
    if type(index) is not int or index < 0 or type(remaining) is not int or not 0 < remaining <= 2**63-1:
        raise ValueError("Missing confirmed service index or remaining dispatch budget")
    rows = []
    for p in offers:
        cost = experiment_dispatch_cost(p)
        if cost is None:
            continue
        kind, required = cost
        if required > remaining:
            raise ValueError("Initial experimental ticket exceeds its remaining budget")
        rows.append(dict(question=p["question"], action=public_action_key(p["action"]), kind=kind, required=required,
                         ranked=p["question"] in ready, admitted=p["question"] in selection and not protected))
    if not rows:
        return None
    coverage = sorted({public_action_key(p["action"]) for p in offers
                       if cover and p["question"] in selection and p["unvisited"] and p["unit"] == "public_coverage"})
    due, turn, rotation, selected = experiment_rotation(rows, coverage, remaining, index)
    return dict(remaining=remaining, coverage=coverage, due=due, turn=turn, rotation=rotation, rows=rows, selected=selected)


def experiment_deadline_report(schedule, group, choice, ready):
    tickets = planning_service(group, choice, ready)
    rows = []
    for row in schedule["rows"]:
        key, question = row["action"], row["question"]
        if not row["ranked"]:
            reason = "not_ranked"
        elif not row["admitted"]:
            reason = "protected"
        elif row["required"] < schedule["remaining"]:
            reason = "slack"
        elif not schedule["turn"]:
            reason = "ordinary"
        elif schedule["turn"] == "coverage":
            reason = "coverage_turn"
        elif key != schedule["selected"][0]:
            reason = "other_command"
        elif question != schedule["selected"][1]:
            reason = "other_ticket"
        else:
            reason = "experiment_turn"
        service = "not_served"
        if key == public_action_key(choice["action"]) and question in tickets:
            service = "leader" if question == choice["question"] else "accompanying"
        rows.append(dict(question=question, action=list(key), kind=row["kind"], required=row["required"],
                         reason=reason, service=service))
    return dict(remaining=schedule["remaining"], coverage=list(map(list, schedule["coverage"])),
                due=list(map(list, schedule["due"])), turn=schedule["turn"], rotation=schedule["rotation"], rows=rows)


def frozen_offer_ranking(offers, ready, index, *, priority=(), compatible=False, arbitration=None, check_report=False,
                         prefer_permutation=True, trace=None):
    groups = {}
    for p in offers:
        action = p["action"]
        key = (action["id"], action.get("x", -1), action.get("y", -1))
        groups.setdefault(key, []).append(p)
    protected = arbitration and arbitration.get("action_comparison_version") == 3
    constraints = checked_opportunities(offers, groups, ready, arbitration) if protected else None
    admissible = [offers[i-1] for i in constraints["eligible"]] if constraints else offers
    selection = set(priority) & ready or ready
    if not any(p["question"] in selection for p in admissible):
        selection = ready
    coverage = {p["comparison_scope"] for p in offers if p["question"] in selection
                and p["unvisited"] and p["unit"] == "public_coverage"} if arbitration and arbitration.get("coverage_start") and not constraints else set()
    version = (arbitration or {}).get("experiment_deadline_version", 0)
    if (type(version) is not int or version not in (0, 1)
            or version and not (compatible and protected and arbitration.get("coverage_service_version") == 1)):
        raise ValueError("Unsupported experimental deadline arbitration contract")
    schedule = checked_experiment_deadlines(offers, ready, selection, index, arbitration,
                                           protected=bool(constraints), cover=bool(coverage)) if version else None
    start = schedule and schedule["selected"]
    if not constraints and not coverage and not start and not (schedule and schedule["due"]):
        from scripts.v21_projection import prefer_unseen
        admissible, selection = prefer_unseen(admissible, selection, ready, arbitration or {})
    routing = (arbitration or {}).get("control_routing")
    mode = None
    if routing is not None and not constraints and not coverage and not (schedule and schedule["due"]):
        active = [p for p in admissible if p["question"] in selection]
        if not any(p["source"] == "repeat_confirmation" or p["control"] and "control_use" not in p for p in active):
            for purpose, test in (("qualified", lambda p: p["control"] and p["control_use"]["mode"] == "adopt"),
                                  ("control_conflict", lambda p: "policy_conflict_probe" in p),
                                  ("local_recheck", lambda p: "control_recheck" in p)):
                front = [p for p in active if test(p)]
                if front:
                    admissible, mode = front, purpose
                    break
    if start:
        admissible = [p for p in admissible if (public_action_key(p["action"]), p["question"]) == start]
        coverage = set()
    experiment = None
    shared_guides = {}
    if not constraints and mode is None and not start and not coverage and not (schedule and schedule["due"]):
        from scripts.v21_projection import project_exploration
        admissible, selection = project_exploration(admissible, selection, ready, arbitration or {})
        active = [p for p in admissible if p["question"] in selection]
        fresh_visual = active and all(
            p["source"] == "spatial" and not p["control"] and "visual_continuation" not in p
            and p["reason"] in {"experiment_on_unknown_visual_effect", "experiment_on_contact_relation"}
            and len(p["subject"]) >= 2 and p["subject"][1] is not None and "contact_retry" not in p for p in active)
        eligible_round = [p for p in admissible if p["question"] in ready] if fresh_visual else active
        if not any(p["control"] or p["source"] == "repeat_confirmation" for p in eligible_round):
            reopened = [p for p in eligible_round if p["source"] == "relation" and p["reason"] == "probe_blocked_query"
                        and p["subject"][-1].get("reopened")]
            if reopened:
                if fresh_visual:
                    selection = ready
                admissible = reopened
            elif not ((arbitration or {}).get("branch_continuations")
                      or (arbitration or {}).get("history_continuations")):
                tests = [p for p in eligible_round if "operational_probe" in p]
                if tests:
                    front = max(p["operational_probe"]["priority"] for p in tests)
                    tests = [p for p in tests if p["operational_probe"]["priority"] == front]
                    experiment = "operational_probe", "operational_experiment"
                else:
                    tests = [p for p in eligible_round if "common_probe" in p]
                    if tests:
                        experiment = "common_probe", "common_experiment"
                    else:
                        tests = [p for p in eligible_round if "endpoint_repetition" in p
                                 or (p.get("generated_probe") or {}).get("fresh") is True]
                if not tests and prefer_permutation:
                    tests = [p for p in eligible_round if "permutation_probe" in p]
                    if tests:
                        experiment = "permutation_probe", "permutation_experiment"
                if not tests:
                    tests = [p for p in eligible_round if "slot_probes" in p]
                    if tests:
                        experiment = "slot_probes", "slot_experiment"
                    else:
                        tests = [p for p in eligible_round if "pulse_probe" in p]
                        if not tests:
                            for q in offers:
                                probe = q.get("pulse_probe") or {}
                                if (q["source"] == "intervention" and q["reason"] == "probe_visible_object"
                                        and not q["control"] and q.get("ready") is True and isinstance(probe, dict)
                                        and probe.get("same_command") is True and probe.get("transfer")):
                                    shared_guides.setdefault(public_action_key(q["action"]), set()).add(q["question"])
                            tests = [p for p in eligible_round if shared_guides and not p["control"]
                                     and p["unit"] == "controlled_contrast" and p["action"]["id"] == 6
                                     and (p["source"], p["reason"]) in {("relation", "probe_blocked_query"),
                                                                       ("endpoint", "test_endpoint_transform")}
                                     and public_action_key(p["action"]) in shared_guides]
                        if tests:
                            experiment = "pulse_probe", "pulse_experiment"
                trial = ((arbitration or {}).get("comparison") or {}).get("operator_experiment")
                if not tests and trial is not None:
                    tests = [p for p in eligible_round if "operator_probe" in p and p["question"] in trial["reopened"]]
                    if tests:
                        experiment = "operator_probe", "operator_experiment"
                if tests:
                    if fresh_visual:
                        selection = ready
                    admissible = tests
    from scripts.v21_scope_rotation import service_order
    scopes = service_order((p for p in admissible if p["question"] in selection and
                            (not coverage or p["unvisited"] and p["unit"] == "public_coverage")), arbitration)
    if not scopes:
        raise ValueError("No available comparison domain")
    scope = scopes[index % len(scopes)]
    leaders, counts = {}, {}
    admitted = {id(p) for p in admissible}
    for key, group in groups.items():
        eligible = [p for p in group if id(p) in admitted and p["question"] in selection and p["comparison_scope"] == scope
                    and (not coverage or p["unvisited"] and p["unit"] == "public_coverage")]
        if not eligible:
            continue
        lead = max(eligible, key=offer_choice_rank)
        candidates = planning_service(group, lead, ready) if compatible else None
        leaders[key] = lead
        counts[key] = len({scientific_vote(p) for p in group if p["question"] in selection and
                           (candidates is None or "planning_service" not in p or p["question"] in candidates)})
    keys = sorted(leaders)
    scores = [offer_merit(leaders[k]) for k in keys]
    comparison = arbitration and arbitration.get("action_comparison_version") in (1, 2, 3)
    if comparison:
        rows = checked_comparison_rows(groups, leaders, ready, arbitration)
        unit, scores = comparison_scores(rows, scores, tradeoffs=arbitration["action_comparison_version"] >= 2,
                                         finite_route=arbitration.get("joint_distinction_version") == 2,
                                         compact=arbitration.get("joint_distinction_version") in (1, 2))
    order = sorted(range(len(keys)), key=lambda i: (-scores[i], -counts[keys[i]], keys[i]))
    if check_report and arbitration and "native_agenda" in arbitration:
        from scripts.v22_agenda import verify_agenda
        verify_agenda(arbitration["native_agenda"], groups, leaders, selection, ready, keys, scores, counts, order)
    review = checked_preserving_choice(rows, order, counts, leaders, offers, ready, arbitration) if protected else None
    winner = tuple(review["winner"]) if review else keys[order[0]]
    motion = form = placement = None
    if (comparison and not review and not constraints and not start and not coverage
            and not (schedule and schedule["due"]) and unit == "fair_service"
            and ("motion_probe" in leaders[winner] or "form_probe" in leaders[winner]
                 or "placement_probe" in leaders[winner])):
        from scripts.v21_motion_frontier import frontier_choice
        tied = [keys[i] for i in order if scores[i] == scores[order[0]] and counts[keys[i]] == counts[winner]]
        motion = frontier_choice(leaders, tied)
        if motion:
            winner = motion[0]
        elif not arbitration.get("branch_continuations") and not arbitration.get("history_continuations"):
            from scripts.v21_form_probes import form_choice
            form = form_choice(leaders, tied)
            if form:
                winner = form[0]
            else:
                from scripts.v21_placement_probes import placement_choice
                placement = placement_choice(leaders, tied)
                if placement:
                    winner = placement[0]
    if comparison and check_report:
        reason = ("unvisited_landing" if motion else "matched_form" if form else
                  "placement_frontier" if placement else
                  "preserve_legal_commands" if winner != keys[order[0]] else
                  "only_in_service_domain" if len(order) == 1 else
                  "comparison_value" if scores[order[0]] != scores[order[1]] else
                  "distinct_service" if counts[winner] != counts[keys[order[1]]] else "action_key")
        expected = dict(scope=scope, scopes=scopes, unit=unit, rows=rows,
                        unknown=[r["action"] for r in rows if r["goal"] is None and r["science"] is None],
                        winner=list(winner), reason=reason)
        if arbitration.get("joint_distinction_version") == 2:
            best = max(scores)
            expected["finite_route"] = dict(bounds=[joint_read_bound(r["science"]) for r in rows],
                                            tied=[r["action"] for r, score in zip(rows, scores) if score == best])
        if protected:
            expected.update(opportunities=constraints)
        if schedule:
            expected.update(deadline=experiment_deadline_report(schedule, groups[winner], leaders[winner], ready))
            if json.dumps(arbitration["comparison"].get("deadline"), sort_keys=True) != json.dumps(expected["deadline"], sort_keys=True):
                raise ValueError("Experimental deadline differs from the frozen starts or the selected planning ticket")
        if review:
            expected.update(preservation=review)
        if motion:
            expected["motion_experiment"] = motion[1]
        if form:
            expected["form_experiment"] = form[1]
        if placement:
            expected["placement_experiment"] = placement[1]
        if experiment:
            annotation, report = experiment
            previous = ready
            reopened = annotation == "operator_probe" or (
                annotation in ("slot_probes", "pulse_probe") and "reopened" in arbitration["comparison"].get(report, {}))
            if reopened:
                from scripts.v21_operator_monitor import reopen
                from scripts.v21_slot_probes import slot_reopen
                rebuild = reopen if annotation == "operator_probe" else slot_reopen
                admitted = arbitration["comparison"][report]["reopened"]
                previous = ready - set(admitted)
                flags = {"repaint": True} if annotation == "pulse_probe" else {}
                if (not admitted or admitted != rebuild(arbitration, offers, previous, priority, True, **flags)
                        or not set(admitted) <= ready):
                    raise ValueError("Invalid operator service exception")
            alternative, _, _ = frozen_offer_ranking(
                [{k: v for k, v in p.items() if k != annotation} for p in offers], previous, index,
                priority=priority, compatible=compatible, arbitration=arbitration)
            selected = leaders[winner]
            expected[report] = dict(
                version=1, without={k: alternative[k] for k in ("action", "question")},
                changed_command=alternative["action"] != selected["action"],
                changed_question=alternative["question"] != selected["question"])
            if annotation == "pulse_probe" and shared_guides:
                if reopened:
                    raise ValueError("A shared click may not reopen an inactive question")
                expected[report]["also_tests"] = sorted(shared_guides[winner])
            if reopened:
                expected[report]["reopened"] = admitted
        if arbitration.get("comparison") != expected:
            raise ValueError("Joint action report differs from the original offers")
    if routing is not None and check_report:
        selected = leaders[winner]
        alternative = selected
        if mode is not None:
            alternative, _, _ = frozen_offer_ranking(
                offers, ready, index, priority=priority, compatible=compatible,
                arbitration=dict(arbitration, control_routing=None))
        expected = dict(version=1, mode=mode, without={k: alternative[k] for k in ("question", "action", "control")},
                        changed_command=selected["action"] != alternative["action"],
                        changed_question=selected["question"] != alternative["question"])
        if json.dumps(routing, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError("Control priority changed its frozen alternative or selected command")
    if trace is not None:
        trace["deadline"] = experiment_deadline_report(schedule, groups[winner], leaders[winner], ready) if schedule else None
    return leaders[winner], scope, counts


def frozen_public_experiment(decision, descriptor, before, check, *, exploration_only=True):
    arbitration = decision.get("task_arbitration")
    if not arbitration:
        return None
    action = descriptor["action"]
    choice, candidates = arbitration["choice"], arbitration["candidates"]
    if (exploration_only and choice.get("control")) or choice["action"] != action or choice not in candidates:
        return None
    ready, served = set(arbitration["ready"]), set(arbitration["served"])
    offered_questions = {p["question"] for p in candidates}
    companion = arbitration.get("phase_companion")
    readers = set()
    if companion is not None:
        from scripts.v14_public_validation import checked_phase_companion
        contracts = {c["question"]: c for c in decision["question_contracts"]}
        try:
            checked_phase_companion(arbitration, contracts, descriptor, None, required=True)
        except (ValueError, KeyError):
            return None
        readers.add(companion["question"])
        offered_questions.update(readers)
    if "shared_role_controls" in arbitration:
        roles = {p["question"] for p in candidates if p["ready"] and p["action"] == action and
                 "role_binding_probe" in p and p.get("control_use", {}).get("mode") == "adopt"}
        if sorted(roles) != arbitration["shared_role_controls"]:
            return None
        readers.update(roles)
    if not readers <= served:
        return None
    if len(ready) != len(arbitration["ready"]) or not ready <= offered_questions or ready & set(arbitration["blocked"]):
        return None
    if not all(isinstance(q, str) and len(q) == 64 and all(c in "0123456789abcdef" for c in q)
               for q in offered_questions):
        return None
    eligible = [p for p in candidates if p["question"] in ready and p.get("ready",True)]
    ids = {p["question"] for p in eligible if p["action"] == action} | readers
    if not (choice["question"] in served <= ids and descriptor["completion"] == "confirmed"
            and action["id"] in before["available_actions"] and action == check["action"]):
        return None
    if exploration_only and choice["source"] == "base" and choice["reason"] != "uncovered":
        return None
    by_action = {}
    for p in eligible:
        offered = p["action"]
        if offered["id"] not in before["available_actions"]:
            return None
        if offered["id"] == 6 and any(type(offered.get(k)) is not int or not 0 <= offered[k] < 64 for k in ("x", "y")):
            return None
        key = (offered["id"], offered.get("x", -1), offered.get("y", -1))
        by_action.setdefault(key, []).append(p)

    index = arbitration.get("service_index")
    key = (action["id"], action.get("x", -1), action.get("y", -1))
    if index is not None:
        from tests.bench.v14_computation_process import digest as typed_digest
        try:
            priority=frozen_history_priority(arbitration)
            compatible = arbitration.get("service_vote_version") == 1
            ranked = set(arbitration["ranking_ready"]) if compatible else ready
            if not ranked or not ranked <= ready:
                return None
            offers = [p for p in candidates if p.get("ready", True)] if compatible else eligible
            winner, scope, _ = frozen_offer_ranking(offers, ranked, index, priority=priority, compatible=compatible,
                                                    arbitration=arbitration, check_report=True)
        except (ValueError, KeyError):
            return None
        for p in eligible:
            if "comparison_domain" in p:
                domain=p["comparison_domain"]
                if domain["unit"]!=p["unit"] or typed_digest(domain)!=p["comparison_scope"]:
                    return None
        selection = ranked if arbitration.get("action_comparison_version") == 3 else set(priority) & ranked or ranked
        if (choice["comparison_scope"] != scope or winner["action"] != action or choice["question"] not in selection
                or (compatible or arbitration.get("scientific_questions")) and winner != choice):
            return None
    else:
        def rank(group):
            merit = max((p["separation"], p["control"], p["contrast"] or p.get("unvisited", False),
                         p.get("information", 0.0)) for p in group)
            return merit, len({p["question"] for p in group})
        if key != max(sorted(by_action), key=lambda k: rank(by_action[k])):
            return None
    return {"event": descriptor["event_id"], "command": descriptor["command_ref"], "action": action,
            "source": choice["source"], "round": arbitration["round"], "question": choice["question"],
            "served": sorted(served)}


def autonomous_report(root, run):
    public = run / "public"
    config = tomllib.loads((public / "agent.toml").read_text(encoding="utf-8"))
    cold = (
        config.get("planning", {}).get("autonomous") is True
        and "goal" not in config["planning"]
        and "prior_evidence" not in config.get("learning", {})
        and not config["execution"].get("frozen_evaluation", False)
        and not (public / "prior-events.json").exists()
    )
    runtime = runtime_paths(root)
    script = root / "scripts/run.jl"
    replay = run_native_solver(root,runtime,julia_command(root,runtime,script,"--replay",str(public)),
                               public,capture_output=True,text=True)
    (run/"grade/autonomous-replay.log").write_text(replay.stdout+replay.stderr)
    if replay.returncode:
        return {"passed": False, "cold_start": cold, "replay_exit": replay.returncode}
    ledger = json.loads((public / "replay.json").read_bytes())
    ordered = ledger["applied_events"]
    game_id = config["environment"]["game_id"]
    receipts = {}
    through_level = 0
    progress = []
    decisions = []
    structural_consumption = []
    contact_samples = {}
    contact_control = []
    audited_actions = []
    relation_tasks = []
    policy_audit = PolicyAudit(public)
    bootstrap_actions = []
    exploration_actions = []
    audit_errors = []
    parents = {}
    site_domain = SiteDomain()
    domain_by_receipt = {}
    survey_cache = {}
    for event in ordered:
        ref = event["event_id"]
        receipt = json.loads((public / "blobs" / event["response_blob"]).read_bytes())
        descriptor = json.loads((public / "events" / f"{ref}.json").read_bytes())
        command = descriptor["command_ref"]
        position = receipt["levels_completed"]
        before = through_level
        parents[ref] = descriptor["before_ref"]
        if receipt["action_input"]["id"] != 0:
            try:
                before_receipt = receipts[parents[ref]]
                check = json.loads((public / "checks" / f"{command}.json").read_bytes())
                decision = json.loads(
                    (public / "decisions" / f"{command}.json").read_bytes()
                )
                if not audited_actions and "site_transitions" in check:
                    site_domain = SiteDomain(OBSERVED_CONTACT_DOMAIN)
                site_domain.observe(
                    decision["site_surveys"], receipts, before, frame_cache=survey_cache
                )
                domain_by_receipt[parents[ref]] = (
                    site_domain.remaining(),
                    site_domain.reads(),
                )
                prediction = json.loads(
                    (public / "predictions" / f"{command}.json").read_bytes()
                )
                require(
                    check["event_ref"] == ref
                    and decision["before_ref"] == parents[ref]
                    and descriptor["action"]
                    == prediction["action"]
                    == decision["action"]
                    == check["action"]
                    and descriptor["action"]["id"] == receipt["action_input"]["id"]
                    and descriptor["action"]["id"]
                    in before_receipt["available_actions"],
                    "action_witness",
                )
                experiment = prediction.get("spatial_experiment")
                reads = set(check["read_events"])
                require(
                    reads <= receipts.keys() and parents[ref] in reads,
                    "action_read_scope",
                )
                require(
                    experiment == decision.get("spatial_experiment"), "frozen_selection"
                )
                trained = []
                if experiment:
                    sources = set(experiment["reads"])
                    require(sources <= reads, "unrecorded_spatial_reads")
                    require(
                        experiment["id"] == decision["action"]["id"],
                        "substituted_action",
                    )
                    trained = sorted(
                        read
                        for read in sources
                        if receipts[read]["action_input"]["id"] != 0
                    )
                    require(trained, "empty_spatial_training")
                    decisions.append(
                        {"event": ref, "level": before + 1, "reads": trained}
                    )
                    if plan := experiment.get("contact"):
                        require(
                            plan["point"] == experiment["frontier"],
                            "control_frontier",
                        )
                        executing = experiment["executes_contact"]
                        if executing:
                            require(
                                plan["point"] == experiment["destination"],
                                "control_landing",
                            )
                        judgment, contrasted = audit_contact_plan(
                            plan,
                            contact_samples,
                            reads,
                            receipts,
                            executing=executing,
                            before=before_receipt,
                        )
                        domain, domain_reads = domain_by_receipt[plan["selected_at"]]
                        progress_judgment = audit_progress_plan(
                            plan,
                            contact_samples,
                            reads,
                            receipts,
                            executing=executing,
                            before=before_receipt,
                            action=decision["action"]["id"],
                            domain=domain,
                            domain_reads=domain_reads,
                            domain_version=site_domain.version,
                            unified_cognition=config.get("learning", {}).get("unified_cognition_version"),
                            settlement=check.get("progress_settlement"),
                            sample=check.get("contact_feedback"),
                            result=receipt, event=ref, prefix=parents[ref],
                        )
                        if executing:
                            reported = check.get("contact_feedback")
                            if reported:
                                require(
                                    reported["point"] == plan["point"]
                                    and reported["site"] == plan["site"]
                                    and reported["context"] == plan["context"]
                                    and reported["facts"] == plan["progress"]["facts"],
                                    "substituted_contact",
                                )
                            contact_control.append(
                                {
                                    "event": ref,
                                    "level": before + 1,
                                    "judgment": judgment,
                                    "progress_judgment": progress_judgment,
                                    "progress_model": plan["progress"]["model"],
                                    "progress_training": plan["progress"][
                                        "sample_events"
                                    ],
                                    "contrasted": contrasted,
                                    "training": plan["conditions"]["sample_events"],
                                    "outcome": (
                                        check.get("contact_feedback") or {}
                                    ).get("outcome"),
                                }
                            )
                elif not decisions and decision["reason"] == "uncovered":
                    bootstrap_actions.append(ref)
                elif not (check["definition_refs"] and prediction["model_version"]):
                    ranking = expand_effect_question_lists(public, decision)
                    explored = frozen_public_experiment(ranking, descriptor, before_receipt, check)
                    require(explored is not None, "unaccounted_action_selection")
                    exploration_actions.append(explored)
                else:
                    if (check.get("program") or {}).get("goal", {}).get(
                        "contract"
                    ) == "establishes_contact_precondition":
                        trained = sorted(
                            read
                            for read in prediction["event_reads"]
                            if receipts[read]["action_input"]["id"] != 0
                        )
                        require(trained, "missing_contact_producer_training")
                        decisions.append(
                            {"event": ref, "level": before + 1, "reads": trained}
                        )
                if sample := check.get("contact_feedback"):
                    audit_contact_sample(
                        sample, ref, before_receipt, receipt, receipts, parents
                    )
                    audit_progress_sample(
                        sample,
                        before_receipt,
                        receipt,
                        receipts,
                        site_domain=site_domain,
                    )
                    contact_samples[ref] = sample
                    site_domain.entered(sample)
                if task := decision.get("relation_task"):
                    goal, producer, feedback = (
                        task["goal"],
                        task["producer"],
                        check["task_feedback"],
                    )
                    plan = experiment["contact"]
                    require(
                        goal["before"] == parents[ref]
                        and goal["scope"] == site_domain.version
                        and goal["model"] == plan["progress"]["model"]
                        and goal["rules"] == plan["progress"]["rules"]
                        and plan["progress"]["judgment"] == "progress"
                        and producer["target"] == plan["point"]
                        and producer["guard"] == plan["conditions"]["rules"]
                        and producer["advancement"] == goal["rules"]
                        and set(goal["examples"]) <= receipts.keys()
                        and (set(goal["reads"]) | set(producer["read_events"]))
                        <= set(task["reads"])
                        <= reads
                        and feedback["event"] == ref
                        and feedback["observed"]["advanced"] == (position > before)
                        and task["recheck"] == experiment["executes_contact"],
                        "unproved_relation_task",
                    )
                    if feedback["outcome"] == "established":
                        require(
                            task["recheck"]
                            and sample
                            and sample["action"] == producer["action"]
                            and sample["outcome"] == "progress"
                            and position > before,
                            "unproved_task_goal",
                        )
                    relation_tasks.append(
                        dict(
                            event=ref,
                            level=before + 1,
                            model=goal["model"],
                            relation=goal["relation"],
                            producer=producer,
                            requirements=task["requirements"],
                            outcome=feedback["outcome"],
                        )
                    )
                policy_audit.verify(
                    decision.get("learned_policy"),
                    check.get("learned_policy_feedback"),
                    ref,
                    before_receipt,
                    receipt,
                    receipts,
                    site_domain.remaining(),
                    reads,
                )
                if (
                    check["definition_refs"]
                    and check["assessments"]
                    and set(check["assessments"].values()) == {"supported"}
                ):
                    structural_consumption.append(
                        {"event": ref, "definitions": check["definition_refs"]}
                    )
                audited_actions.append(ref)
                if position != before:
                    site_domain.reset_level()
                    policy_audit.refuted.clear()
                elif site_domain.version == OBSERVED_CONTACT_DOMAIN:
                    site_domain.verify_site_transitions(
                        ref, receipt, check["site_transitions"]
                    )
                site_domain.observe(
                    check["site_surveys"],
                    {**receipts, ref: receipt},
                    position,
                    frame_cache=survey_cache,
                )
            except (OSError, KeyError, TypeError, ValueError) as error:
                audit_errors.append({"event": ref, "error": str(error)})
        else:
            site_domain.reset_attempt()
            policy_audit.pending = None
        if position != before:
            progress.append(
                {"completed": position, "event": ref, "sha256": event["response_blob"]}
            )
            through_level = position
        receipts[ref] = receipt
        domain_by_receipt[ref] = (site_domain.remaining(), site_domain.reads())
    final = receipts.get(ledger["through_event"], {})
    target = final.get("win_levels", 0)
    first = next(iter(receipts.values()), {})
    cold &= (
        first.get("action_input", {}).get("id") == 0
        and first.get("levels_completed") == 0
        and {row["win_levels"] for row in receipts.values()} == {target}
    )
    official_completion, scorecard_digest = public_scorecard_win(public, game_id, final)
    single_session = {(row["game_id"], row["guid"]) for row in receipts.values()} == {
        (game_id, final.get("guid"))
    }
    access = json.loads((public/"native-access.json").read_bytes())
    strict_public = validate_public_access(access,root=root,runtime=runtime,public=public)
    learned_progress = {}
    for row in contact_control:
        if (
            row["progress_model"]
            and row["progress_judgment"] == row["outcome"] == "progress"
        ):
            learned_progress.setdefault(row["progress_model"], set()).add(row["level"])
    progress_transfer = any(len(levels) > 1 for levels in learned_progress.values())
    actual_win = (
        cold
        and strict_public
        and single_session
        and official_completion
        and target > 0
        and final.get("levels_completed") == target
    )
    contact_semantics = (
        not audit_errors
        and progress_transfer
        and {row["event"] for row in progress}
        == {row["event"] for row in contact_control if row["outcome"] == "progress"}
        and all(
            contact_samples.get(row["event"], {}).get("outcome") == "progress"
            for row in progress
        )
        and any(
            row["contrasted"]
            and row["judgment"] == "admitted"
            and row["outcome"] == "progress"
            for row in contact_control
        )
        and [row["completed"] for row in progress] == list(range(1, target + 1))
        and {row["level"] for row in decisions} == set(range(1, target + 1))
    )
    return {
        "passed": actual_win,
        "contact_semantics": contact_semantics,
        "cold_start": cold,
        "single_session": single_session,
        "state": final.get("state"),
        "progress": progress,
        "levels_completed": through_level,
        "win_levels": target,
        "events": len(ordered),
        "frames": sum(row["frame_count"] for row in ordered),
        "learned_decisions": decisions,
        "audited_actions": len(audited_actions),
        "bootstrap_actions": bootstrap_actions,
        "public_exploration": exploration_actions,
        "relation_tasks": relation_tasks,
        "learned_policy_uses": policy_audit.uses,
        "audit_errors": audit_errors,
        "contact_samples": list(contact_samples.values()),
        "contact_control": contact_control,
        "progress_transfer": progress_transfer,
        "strict_public_api": strict_public,
        "structural_consumption": structural_consumption,
        "scorecard_sha256": scorecard_digest,
        "scorecard_win": official_completion,
        "replay_exit": replay.returncode,
    }


def verify_autonomous_capture(root, run, code):
    public = run / "public"
    identifier = "autonomous_public_win"
    report = autonomous_report(root, run)
    report["solver_exit"] = code
    passed = code == 0 and report["passed"]
    report["passed"] = passed
    append_assertion(
        run,
        identifier,
        passed,
        ["public/autonomous-verification.json", "grade/autonomous-replay.log"],
        None if passed else "missing_verified_public_game_win",
    )
    agent = tomllib.loads((public / "agent.toml").read_text())
    if agent.get("planning", {}).get("relation_goals", False):
        tasks = report.get("relation_tasks", [])
        achieved = [row for row in tasks if row["outcome"] == "established"]
        solved = any(
            any(
                earlier["level"] == complete["level"]
                and earlier["model"] == complete["model"]
                and earlier["producer"]["target"] == complete["producer"]["target"]
                and earlier["outcome"] == "continue"
                and any(value == "missing" for _, value in earlier["requirements"])
                for earlier in tasks[: tasks.index(complete)]
            )
            for complete in achieved
        )
        learned_task = solved and not report.get("audit_errors")
        append_assertion(
            run,
            "autonomous_learned_task",
            learned_task,
            ["public/autonomous-verification.json"],
            None if learned_task else "missing_learned_goal_and_precondition_chain",
        )
        passed &= learned_task
    if agent["learning"].get("sequences", False):
        program = audit_live_goal_programs(public)
        report["program_control"] = program
        goal_program = (
            bool(program["uses"])
            and program["ordinary_choice_changed"]
            and program["cross_level"]
            and not program["errors"]
        )
        append_assertion(
            run,
            "autonomous_goal_program",
            goal_program,
            ["public/autonomous-verification.json"],
            None
            if goal_program
            else "missing_verified_in_session_program_choice_and_transfer",
        )
        passed &= goal_program
        if agent.get("planning", {}).get("relation_goals", False):
            policy_ok = any(
                row["status"] == "stopped"
                for row in report.get("learned_policy_uses", [])
            ) and not report.get("audit_errors")
            append_assertion(
                run,
                "autonomous_learned_policy",
                policy_ok,
                ["public/autonomous-verification.json"],
                None if policy_ok else "missing_published_policy_actually_consumed",
            )
            passed &= policy_ok
    report["passed"] = passed
    write_json(public / "autonomous-verification.json", report)
    return int(not passed)


def audit_original_frame_prefix(root, run):
    public = run/"public"
    runtime = runtime_paths(root)
    command = julia_command(root,runtime,root/"scripts/run.jl","--replay",str(public))
    replay = run_native_solver(root,runtime,command,public,capture_output=True,text=True)
    (run/"grade/frame-replay.log").write_text(replay.stdout+replay.stderr)
    if replay.returncode:
        raise ValueError("The native replay of the official session failed")
    report=json.loads((public/"replay.json").read_bytes())
    contracts=Contracts(root/"protocol/v1")
    commands={}
    for path in (public/"commands").glob("*.json"):
        row=json.loads(path.read_bytes())
        contracts.validate(schema_id("v1","command"),row)
        if row["completion"]=="confirmed" and row["kind"] in ("action","reset"):
            if row["event_id"] in commands:
                raise ValueError("Two public interventions share an event")
            commands[row["event_id"]]=row
    events=sorted((json.loads(p.read_bytes()) for p in (public/"events").glob("*.json")),key=lambda r:r["sequence"])
    if len(events)!=len(commands) or len(events)!=len(report["applied_events"]):
        raise ValueError("Official journal, confirmed interventions and replay coverage differ")
    source=json.loads((public/"arc-source.json").read_bytes())
    previous=prior_id=level=None
    grouped={"reset":[],"multi_frame":[],"level_boundary":[]}
    inspected=[]
    for event,step in zip(events,report["applied_events"],strict=True):
        contracts.validate(schema_id("v1","event"),event)
        ref=event["event_id"]
        tx=commands[ref]
        raw=(public/"blobs"/event["response_blob"]).read_bytes()
        response=json.loads(raw)
        if not (step["event_id"]==ref and event["before_ref"]==prior_id
                and event["command_ref"]==tx["command_id"] and event["sequence"]==tx["sequence"]
                and step["response_blob"]==tx["response_blob"]==event["response_blob"]==sha256(raw).hexdigest()
                and event["request_sha256"]==tx["request_sha256"]==sha256(tx["request_body"].encode()).hexdigest()
                and event["version_refs"]["game"]==response["game_id"]==source["game_id"]
                and 200<=tx["http_status"]<300 and response["action_input"]["id"]==event["action"]["id"]):
            raise ValueError("Official public event binding changed")
        previous=compare_public_frames(step,event,response,previous)
        if tx["kind"]=="reset" and tx["path"]=="/api/cmd/RESET":
            grouped["reset"].append(ref)
        if len(response["frame"])>1:
            grouped["multi_frame"].append(ref)
        if level is not None and response["levels_completed"]!=level:
            grouped["level_boundary"].append(ref)
        level=response["levels_completed"]
        inspected.append({"event":ref,"command":tx["command_id"],"response":event["response_blob"],
                          "frames":len(response["frame"])})
        prior_id=ref
    if not inspected or report["through_event"]!=prior_id:
        raise ValueError("Native replay lacks a confirmed official prefix")
    missing=[branch for branch,refs in grouped.items() if not refs]
    write_json(run/"grade/P01.json",{"events":inspected,"observed":grouped,"uncovered":missing})
    append_assertion(run,"P01",None if missing else True,
                     ["public/arc-source.json","public/native-access.json","public/replay.json","grade/P01.json"],
                     "unobserved_original_public_branches:"+",".join(missing) if missing else None,
                     uncovered=bool(missing))
    return bool(missing)


def main(config, run):
    root = Path.cwd()
    task = read_task(config)
    public = run / "public"
    autonomous = task["kind"] == "autonomous_offline"
    offline = task["kind"] in ("arc_offline","v14_public_process") or autonomous
    # The M1 process checker grades its remaining obligations from their own sources.
    expected = ("P01", "public_learning_loop") if task["kind"] == "v14_public_process" else expected_assertions(task)
    if not offline:
        reason = "remote_service_source_and_access_boundary_not_observed"
        write_json(public/"real-source-coverage.json",{"reason":reason})
        for identifier in expected:
            append_assertion(run,identifier,None,["public/real-source-coverage.json"],reason,uncovered=True)
        return 4
    try:
        code = offline_capture(root,task,run)
    except (NativeAccessUnavailable,NativeAccessViolation) as exc:
        blocked = isinstance(exc,NativeAccessUnavailable)
        reason = str(exc)
        write_json(run/"grade/native-access-failure.json",{"reason":reason,"kind":type(exc).__name__})
        for identifier in expected:
            append_assertion(run,identifier,None if blocked else False,["grade/native-access-failure.json"],reason)
        return 3 if blocked else 1
    status = json.loads((public / "supervision.json").read_bytes())
    identifier = "autonomous_public_win" if autonomous else "public_learning_loop"
    if code == SUPERVISOR_BLOCKED:
        for name in expected:
            append_assertion(run,name,None,["public/supervision.json"],status["reason"])
        return code
    if autonomous and (public / "agent.toml").is_file():
        return verify_autonomous_capture(root, run, code)
    if code:
        append_assertion(
            run,
            identifier,
            False,
            ["public/supervision.json"],
            f"public_capture_exit:{code}",
        )
        return 1
    frame_gap = audit_original_frame_prefix(root,run)
    events = {
        row["event_id"]: row
        for path in (public / "events").glob("*.json")
        if (row := json.loads(path.read_bytes()))["completion"] == "confirmed"
    }
    checks = [
        json.loads(path.read_bytes()) for path in (public / "checks").glob("*.json")
    ]
    publications = json.loads((public / "public-run.json").read_bytes())["learned"][
        "publications"
    ]
    for digest in publications:
        path = public / "publication" / f"{digest}.json"
        artifact = json.loads(path.read_bytes())
        definitions = set(artifact["new_definition_ids"])
        sources = {o["event_ref"] for o in artifact["origins"]}
        if not definitions or not sources or not sources <= events.keys():
            continue
        last_source = max(events[ref]["sequence"] for ref in sources)
        for checked in sorted(
            checks, key=lambda row: events[row["event_ref"]]["sequence"]
        ):
            support = checked["assessments"]
            used = definitions.intersection(checked["definition_refs"])
            if (
                last_source < events[checked["event_ref"]]["sequence"]
                and used
                and support
                and set(support.values()) == {"supported"}
            ):
                consumed = events[checked["event_ref"]]
                command = json.loads(
                    (
                        public / "commands" / (consumed["command_ref"] + ".json")
                    ).read_bytes()
                )
                prediction = (
                    public / "predictions" / (command["prediction_ref"] + ".json")
                )
                assert prediction.is_file() and command["completion"] == "confirmed"
                assert (
                    sha256(
                        (public / "blobs" / consumed["response_blob"]).read_bytes()
                    ).hexdigest()
                    == consumed["response_blob"]
                )
                audited = {
                    occ
                    for call in artifact["calls"]
                    if call["definition_ref"] in used
                    for occ in call["source_occurrences"]
                }
                used_sources = {
                    row["event_ref"]
                    for row in artifact["origins"]
                    if row["occurrence_id"] in audited
                }
                assert used_sources and used_sources <= sources
                summary = {
                    "definition_refs": sorted(used),
                    "source_events": sorted(used_sources),
                    "consumption_event": checked["event_ref"],
                    "command_ref": command["command_id"],
                    "action": checked["action"],
                    "confirmed_response_sha256": consumed["response_blob"],
                    "assessments": support,
                    "publication": digest,
                    "recorded_events": len(events),
                    "supported_predictions": sum(
                        bool(row["assessments"])
                        and set(row["assessments"].values()) == {"supported"}
                        for row in checks
                    ),
                    "refuted_predictions": sum(
                        "refuted" in row["assessments"].values() for row in checks
                    ),
                }
                write_json(public / "verified-chain.json", summary)
                append_assertion(
                    run,
                    identifier,
                    True,
                    [
                        "public/verified-chain.json",
                        path.relative_to(run).as_posix(),
                        prediction.relative_to(run).as_posix(),
                        *(
                            ["public/arc-source.json", "public/native-access.json"]
                            if offline
                            else []
                        ),
                    ],
                )
                return 4 if frame_gap else 0
    append_assertion(
        run,
        identifier,
        None,
        ["public/public-run.json","public/native-access.json","public/arc-source.json"],
        "no_real_discovery_to_confirmed_consumption_chain", uncovered=True,
    )
    return 4


if __name__ == "__main__":
    raise SystemExit(main(*(Path(arg) for arg in sys.argv[1:])))
