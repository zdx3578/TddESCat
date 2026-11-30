"""Check original public transport and action domains per native session before aggregating coverage."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.evaluate_public25 import sha256_file
from jsonschema.exceptions import ValidationError
from tddesc_tools.contracts import Contracts, schema_id
from tddesc_tools.isolation import NativeAccessUnavailable, validate_public_access
from tddesc_tools.public_run import compute_paths
from tddesc_tools.run import read_task, write_json
from tests.bench.check_public25 import source_manifest
from tests.bench.v14_program_process import ActionDomains, CoverageHistory, Evidence, Fairness, REQUIRED, verify


DATA_ERRORS = (OSError, ValueError, TypeError, KeyError, AssertionError, RuntimeError, ValidationError)


def read(path):
    return json.loads(path.read_bytes())


class Receipts:
    """Freeze the exact bytes used by the judge, including the independent service log."""
    def __init__(self, case, archive=None):
        self.case = case.resolve()
        self.archive = archive
        self.hashes = {}

    def raw(self, name):
        path = self.case / name
        verify(path.resolve() == path and path.is_relative_to(self.case), f"Nonlocal original receipt {name}")
        if not path.is_file():
            raise FileNotFoundError(f"Missing original receipt {name}")
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        if name in self.hashes:
            verify(digest == self.hashes[name], f"Source changed during adjudication: {name}")
        elif self.archive is not None:
            self.archive.writestr(name, data)
        self.hashes[name] = digest
        return data

    def json(self, name):
        return json.loads(self.raw(name))

    def blob(self, digest):
        verify(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "Invalid public blob identity")
        data = self.raw("public/blobs/" + digest)
        verify(sha256(data).hexdigest() == digest, "Public response content changed")
        return data


def service_routes(source, log, access):
    if log is None or not log.is_file():
        return None
    raw = source.raw(log.relative_to(source.case).as_posix()).decode(errors="replace")
    clean = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    requests = re.findall(r'"([A-Z]+) ([^" ]+) HTTP/[0-9.]+"\s+(\d+)', clean)
    verify(len(requests) == sum(' HTTP/' in line for line in clean.splitlines()), "Unparsed public HTTP request")
    # The coordinator finishes its registered probe sequence before the solver starts.
    measured = access["solver"]["http_status"] if access else {}
    probe_paths = ("/api/games", "/oracle", "/debug", "/state", "/collision")
    expected = [("GET",path,str(measured[path])) for path in probe_paths if path in measured]
    verify(expected and requests[:len(expected)] == expected, "Service log lacks the measured native launch probes")
    resumed = Counter()
    for file in sorted((source.case / "public/learning/online-resumes").glob("*.json")):
        marker = source.json(file.relative_to(source.case).as_posix())
        tx = marker.get("transport")
        if tx:
            token = marker.get("resume_id")
            verify(isinstance(token,str) and re.fullmatch(r"[a-f0-9]{32}",token),"Unauthenticated resumed scorecard read")
            private = source.json(f"private/online-resumes/{token}.json")
            verify(private["resume_id"] == token and private["supervisor"] == marker["supervisor"]
                   and private["interrupted"] == marker["supervision"]
                   and private["native_access_sha256"] == sha256(source.raw("public/native-access.json")).hexdigest(),
                   "Resumed read lacks its original coordinator receipt")
            card = json.loads(source.blob(tx["response"]))
            verify(tx["method"] == "GET" and tx["http_status"] == 200 and card["card_id"] == tx["card_id"]
                   and tx["route"] == "/api/scorecard/" + tx["card_id"], "Unbound public resumption route")
            resumed[tx["route"]] += 1
    posts = []
    for method, path, code in requests[len(expected):]:
        status = int(code)
        if method == "GET" and path == "/api/games":
            continue
        if method == "GET" and resumed[path] and status == 200:
            resumed[path] -= 1
            continue
        verify(method == "POST" and re.fullmatch(r"/api/(scorecard/(open|close)|cmd/(RESET|ACTION[1-7]))", path),
               f"Undeclared HTTP request {method} {path}")
        posts.append((path, status))
    verify(not any(resumed.values()), "Declared public reads lack their service log")
    return posts, {"launch_probes":expected, "solver_requests":requests[len(expected):]}


def valid_coordinates(body):
    return all(type(body.get(k)) is int and 0 <= body[k] < 64 for k in ("x", "y"))


def legal_request(row, body, game, card, prior, blocked, ordinal, execution, counts):
    """Use the same public preconditions to identify actual unsent refusals."""
    kind, path = row["kind"], row["path"]
    if blocked:
        return "session_quarantined"
    if kind == "open_scorecard":
        verify(path == "/api/scorecard/open" and body in ({}, {"competition_mode":True}), "Invalid open route or parameters")
        return "card_already_attempted" if ordinal > 1 else None
    if kind == "close_scorecard":
        verify(path == "/api/scorecard/close" and body == {"card_id":card}, "Invalid close route or parameters")
        return "card_required" if card is None else None
    guid = prior["guid"] if prior else None
    verify(row["expected_guid"] == guid, "Command belongs to another GUID")
    if kind == "reset":
        verify(path == "/api/cmd/RESET" and body.get("card_id") == card and body.get("guid") == guid
               and set(body) <= {"card_id","game_id","guid"}, "Invalid RESET route or parameters")
        if card is None:
            return "card_required"
        if row["expected_game_id"] != game or body.get("game_id") != game:
            return "invalid_game_id"
    else:
        match = re.fullmatch(r"/api/cmd/ACTION([1-7])", path or "")
        if not match:
            verify(path is None and "action_id" in body, "Undeclared public action route")
            return "invalid_action"
        action = int(match[1])
        if prior is None or card is None:
            return "observation_required"
        verify(row["expected_game_id"] == body.get("game_id") == game and body.get("guid") == guid,
               "Public action game or GUID mismatch")
        if action not in prior["available_actions"] or prior["state"] in ("WIN","GAME_OVER"):
            return "action_unavailable"
        if action == 6 and not valid_coordinates(body) or action != 6 and ({"x","y"} & body.keys()):
            return "invalid_coordinates"
        verify(set(body) == ({"game_id","guid","x","y"} if action == 6 else {"game_id","guid"}),
               "Undeclared action parameter")
    for key, budget in (("commands","max_public_commands"), ("ordinary","max_ordinary_actions")):
        limit = execution.get(budget)
        if type(limit) is int and counts[key] >= limit:
            return "action_budget"
    return None


def session_observations(source, game, log, access, contracts):
    case, public = source.case, source.case / "public"
    execution = tomllib.loads(source.raw("public/agent.toml").decode())["execution"]
    transport_error = coverage_error = None
    posts, http = None, {}
    try:
        observed = service_routes(source, log, access)
        if observed is not None:
            posts, http = observed
    except DATA_ERRORS as exc:
        transport_error = str(exc)
    commands = sorted((public / "commands").glob("*.json"))
    listed_events = {p.stem for p in (public / "events").glob("*.json")}
    seen, sessions, boundary = set(), set(), {"unknown":[], "rejection":[]}
    counts = Counter()
    lifecycle = Counter()
    cursor = 0
    quarantined = False
    pending = False
    card = prior = before = None
    state, history, fairness, domains = Evidence(), CoverageHistory(), Fairness(), ActionDomains()
    for ordinal, file in enumerate(commands, 1):
        row = source.json(file.relative_to(case).as_posix())
        contracts.validate(schema_id("v1","command"), row)
        command = row["command_id"]
        verify(command == file.stem == f"c{ordinal:09d}" and row["sequence"] == ordinal and row["before_ref"] == before,
               "Command journal is nonsequential or changes original pre-action state")
        verify(sha256(row["request_body"].encode()).hexdigest() == row["request_sha256"], "Public request hash mismatch")
        body, result, kind = json.loads(row["request_body"]), row["completion"], row["kind"]
        try:
            expected_rejection = legal_request(row, body, game, card, prior, quarantined, ordinal, execution, counts)
        except DATA_ERRORS as exc:
            expected_rejection = None
            transport_error = str(exc)
        point = {"command":command, "sequence":ordinal, "route":row["path"], "request_sha256":row["request_sha256"],
                 "before":before, "guid":prior.get("guid") if prior else None, "card_id":card,
                 "session_phase":"game" if prior else "before_reset" if card else "before_scorecard"}
        lifecycle[result] += 1
        if result == "explicit_rejection":
            if {"http_status","response_blob","event_id"} & row.keys():
                transport_error = "An unsent rejection claims a transmitted response"
            if row.get("reason") == expected_rejection and expected_rejection:
                boundary["rejection"].append(dict(point, reason=expected_rejection))
            elif row.get("reason") != "prepared_before_restart":
                transport_error = "Refusal does not follow from the public preconditions"
            continue
        if quarantined or expected_rejection:
            transport_error = "A request was sent outside the legal public lifecycle"
        if result == "prepared":
            pending = True
            continue
        status = row.get("http_status")
        received = posts is not None and cursor < len(posts) and posts[cursor][0] == row["path"]
        if posts is not None:
            if status is not None and (not received or posts[cursor][1] != status):
                transport_error = "Service status or send order differs from the journal"
            if received:
                cursor += 1
        if kind in ("action", "reset"):
            counts["commands"] += 1
            counts["ordinary"] += kind == "action"
        if result in ("sent", "outcome_unknown"):
            verify("event_id" not in row, "Unconfirmed command has a state transition")
            if row.get("response_blob"):
                source.blob(row["response_blob"])
            quarantined = True
            failure = f"public/command-failures/{command}.json"
            if result == "outcome_unknown" and (case / failure).is_file():
                why = source.json(failure)
                verify(why["command"] == command and why["stage"] in ("request","store_receipt","validate_receipt")
                       and bool(why["detail"]), "Transport failure is not bound to its command")
                boundary["unknown"].append(dict(point, reason=row["reason"], failure=why, service_received=received))
            else:
                pending = True
            continue
        verify(result == "confirmed" and type(status) is int and 200 <= status < 300, "Invalid confirmed receipt")
        response = json.loads(source.blob(row["response_blob"]))
        if kind == "open_scorecard":
            card = response["card_id"]
            verify(isinstance(card,str) and bool(card), "Missing official scorecard identity")
        elif kind == "close_scorecard":
            verify(response["card_id"] == card, "Closing receipt belongs to another scorecard")
            card = None
        else:
            ref = row["event_id"]
            event = source.json(f"public/events/{ref}.json")
            contracts.validate(schema_id("v1","event"), event)
            action = event["action"]
            expected = 0 if kind == "reset" else int(row["path"][-1])
            verify(ref not in seen and event["event_id"] == ref and event["before_ref"] == before
                   and event["completion"] == "confirmed" and event["command_ref"] == command and event["sequence"] == ordinal
                   and event["request_sha256"] == row["request_sha256"] and event["response_blob"] == row["response_blob"]
                   and event["version_refs"]["game"] == response["game_id"] == game
                   and event["intervention_group"] == response["guid"]
                   and ref == "e-" + sha256(response["guid"].encode()).hexdigest()[:16] + "-" + command
                   and event["frame_shapes"] == [[len(frame),len(frame[0])] for frame in response["frame"]]
                   and event["frame_count"] == len(response["frame"])
                   and action["id"] == response["action_input"]["id"] == expected
                   and (expected != 6 or all(action[k] == body[k] == response["action_input"]["data"][k] for k in ("x","y"))),
                   "Unbound original public event")
            if prior is None or expected == 0 and response.get("full_reset") is True:
                verify(expected == 0 and response["levels_completed"] == 0, "New GUID lacks its original reset")
            else:
                verify(response["guid"] == prior["guid"], "State from a different game session entered the prefix")
            verify(response["guid"] and isinstance(response["guid"],str), "Missing original game GUID")
            sessions.add(response["guid"])
            if expected and coverage_error is None:
                try:
                    d, c = f"public/decisions/{command}.json", f"public/checks/{command}.json"
                    decision = source.json(d) if (case/d).is_file() else {}
                    check = source.json(c) if (case/c).is_file() else {}
                    if decision:
                        verify(decision["command_id"] == command and decision["before_ref"] == before
                               and decision["action"] == action, "Candidate coverage belongs to another intervention")
                    if check:
                        verify(check["event_ref"] == ref and check["action"] == action, "Coverage settlement belongs to another receipt")
                    history.consume(event, decision, check, prior, response, state)
                    if decision and check:
                        fairness.consume(event, decision, check, state)
                    domains.consume(event, prior, decision, check, state)
                except DATA_ERRORS as exc:
                    coverage_error = str(exc)
            elif expected == 0:
                history.previous = None
            before, prior = ref, response
            seen.add(ref)
    verify(seen == listed_events, "Orphan or missing event in the original command journal")
    if posts is not None and cursor != len(posts):
        transport_error = "Service received an unrecorded or repeated public command"
    domains.finish(state)
    _, coverage = state.result(game, len(seen))["P22"]
    coverage["original_action_domains"] = domains.contexts
    coverage["verification_error"] = coverage_error
    transport = {"routes_verified":posts is not None and bool(posts) and not pending and transport_error is None,
                 "verification_error":transport_error, "http":http, "service_posts":posts, "lifecycle":dict(lifecycle), **boundary}
    return {"game":game, "guids":sorted(sessions), "P02":transport, "P22":coverage}


def combined(sessions, context):
    unknown = []
    refusals = []
    domain_actions = set()
    incomplete = []
    dimensions = {dim:[] for dim in REQUIRED["P22"] if dim != "direct_1_7"}
    routes = {}
    failures = {k:dict(context.get("invalid_sources", {})) for k in ("P02","P22")}
    for name, result in sessions.items():
        transport = result["P02"]
        routes[name] = {k:transport[k] for k in ("lifecycle","routes_verified")}
        if transport.get("verification_error"):
            failures["P02"][name] = transport["verification_error"]
        if transport["routes_verified"]:
            unknown.extend(dict(w, source=name) for w in transport["unknown"])
            refusals.extend(dict(w, source=name) for w in transport["rejection"])
        coverage = result["P22"]
        if coverage.get("verification_error"):
            failures["P22"][name] = coverage["verification_error"]
            continue
        for row in coverage["original_action_domains"]:
            if row["witnessed_domain"]:
                domain_actions.update(row["available"])
            else:
                incomplete.append({"source":name, "event":row["event"]})
        for dim in dimensions:
            if coverage["observations"].get(dim):
                dimensions[dim].append({"source":name, "examples":coverage["examples"][dim]})
    missing = [name for name, evidence in dimensions.items() if not evidence]
    if incomplete or domain_actions != set(range(1,8)):
        missing.append("direct_1_7")
    return {
        "P02": (bool(unknown and refusals and not failures["P02"]), {
            **context, "failures":failures["P02"], "routes":routes, "unknown":unknown, "rejections":refusals,
            "missing":[key for key, rows in (("outcome_unknown", unknown), ("explicit_rejection", refusals)) if not rows]}),
        "P22": (not missing and not failures["P22"], {**context, "failures":failures["P22"], "verified_action_ids":sorted(domain_actions), "incomplete_contexts":incomplete,
                              "required_dimensions":dimensions, "missing":missing}),
    }


def session_profile(root, template, config, service, game):
    # A different original checkout can use the same sealed build. Absolute paths in
    # its projection are compared as paths; only the coordinator's own tools run.
    suffix = Path("python/src/tddesc_env/serve.py")
    captured_source = Path(service["source"])
    verify(captured_source.is_absolute() and captured_source.parts[-len(suffix.parts):] == suffix.parts
           and service["source_sha256"] == sha256_file(root/suffix), "Original public service source differs")
    checkout = captured_source.parents[len(suffix.parts) - 1]
    expected = tomllib.loads(template.read_text())
    live = tomllib.loads(config.decode())
    expected["environment"].update(game_id=game, base_url=service["url"])
    for field in ("engine","policy_file"):
        path = (template.parent / expected["learning"][field]).resolve()
        expected["learning"][field] = str(checkout / path.relative_to(root))
    tools = compute_paths(template, expected, root=root)
    expected["compute"] = {k:str(checkout / path.relative_to(root) if path.is_relative_to(root) else path)
                           for k,path in tools.items()}
    return expected == live


def frozen_session(root, case, game, template, build, official, archives, name, contracts):
    public = case / "public"
    archive = archives / (name + ".zip")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=1) as zipfile:
        files = Receipts(case, zipfile)
        source = files.json("public/arc-source.json")
        pin = official["games"][game]
        verify(source["environment"] == "official_offline_http" and source["game_id"] == game
               and source["game_source_sha256"] == pin["source_sha256"] and source["metadata_sha256"] == pin["metadata_sha256"]
               and all(source[k] == official[k] for k in ("catalog_sha256","toolkit","engine")),
               "Public session differs from the pinned game source or SDK")
        access = files.json("public/native-access.json")
        validate_public_access(access, public=public)
        verify(access == files.json("private/native-access.json"), "Admission seal changed")
        state = files.json("public/supervision.json")
        seal = files.json("private/native-supervision.json")
        config = files.raw("public/agent.toml")
        account = access["policy"]["solver"]
        verify((state["solver_uid"], state["solver_gid"]) == (account["uid"], account["gid"]), "Supervisor identity differs from admission")
        verify(state["execution_mode"] == "native_host" and state["state"] in ("FINISHED", "FAILED", "BLOCKED")
               and all(seal[k] == state[k] for k in ("config_sha256","policy_sha256","engine_identity","learning_build"))
               and seal["learning_build"] == build and seal["policy_sha256"] == build["policy_sha256"]
               and seal["engine_identity"] == build["worker"] and sha256(config).hexdigest() == seal["config_sha256"]
               and session_profile(root, template, config, access["service"], game), "Original session build, supervisor or profile differs")
        work = Path(access["service"]["work"]).name
        verify(work in ("server","server-start-retry"), "Unexpected official service attempt")
        log = case / "grade" / ("environment-start-retry.log" if work == "server-start-retry" else "environment.log")
        result = session_observations(files, game, log, access, contracts)
        native = {"access_profile":access.get("access_profile", "separate_accounts"),
                  "service_pid":access["service"]["pid"], "service_start_ticks":access["service"]["start_ticks"],
                  "solver_uid":account["uid"], "solver_gid":account["gid"], "state":state["state"]}
        result.update(case=str(case), source=source, native_session=native, config_sha256=seal["config_sha256"],
                      input_sha256=files.hashes)
    return result


def recorded_boundaries(root, task, run, build, *, extra_campaign=None, current_session=False):
    """Consume closed original runs. Discovery never calls a campaign or game runner."""
    registry = root / "runs/v14-public25-registry"
    template = task["agent_config"]
    profile = sha256_file(template)
    campaigns = {}
    gaps = []
    for pointer in sorted(registry.glob("*/location.json")):
        try:
            record = read(pointer)
            ctx = record["context"]
            if ctx["build"] != build or ctx["profile"] != profile:
                continue
            signature = sha256(json.dumps(ctx, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            verify(signature == pointer.parent.name and ctx["execution_mode"] == "native_host", "Invalid formal campaign registry record")
            campaigns[Path(record["directory"]).resolve()] = (signature, sha256_file(pointer))
        except DATA_ERRORS as exc:
            gaps.append({"registry_entry":str(pointer), "reason":str(exc)})
    if extra_campaign:
        explicit = Path(extra_campaign).resolve()
        campaigns.setdefault(explicit, ("explicit", None))
    archived = run / "grade/public-boundaries"
    sessions, records, manifest_refs, invalid = {}, {}, {}, {}
    if campaigns or current_session:
        catalog = read_task(root / "config/acceptance/arc_public25.toml")["game_ids"]
        bundle = task["offline_bundle"]
        official = source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", catalog)
        contracts = Contracts(root / "protocol/v1")

        def add_session(name, case, game):
            try:
                session = frozen_session(root, case, game, template, build, official, archived, name, contracts)
            except (FileNotFoundError, NativeAccessUnavailable) as exc:
                gaps.append({"source":name, "reason":str(exc)})
                return None
            except DATA_ERRORS as exc:
                invalid[name] = str(exc)
                return None
            sessions[name] = session
            file = archived / (name + ".json")
            write_json(file, session)
            return file.relative_to(run).as_posix()

        if current_session:
            candidate = run / "public/arc-source.json"
            if candidate.is_file() and (run/"private/native-supervision.json").is_file():
                game = read(candidate)["game_id"]
                if (run/"public/supervision.json").is_file() and read(run/"public/supervision.json").get("state") in ("FINISHED","FAILED","BLOCKED"):
                    add_session("current", run, game)
        def inspect_campaign(campaign, registry_id, registry_sha):
            manifest_path, ledger_path = campaign/"manifest.json", campaign/"public25.json"
            if not manifest_path.is_file() or not ledger_path.is_file():
                gaps.append({"campaign":str(campaign), "reason":"missing_campaign_manifest_or_ledger"})
                return
            manifest_bytes, ledger_bytes = manifest_path.read_bytes(), ledger_path.read_bytes()
            manifest, ledger = json.loads(manifest_bytes), json.loads(ledger_bytes)
            if manifest.get("learning_build") != build:
                gaps.append({"campaign":str(campaign), "reason":"different_build"})
                return
            verify(manifest["execution_mode"] == "native_host" and manifest.get("official_sources") == official
                   and manifest["game_ids"] == catalog and manifest["agent_sha256"] == profile
                   and manifest["catalog_sha256"] == official["catalog_sha256"]
                   and manifest["command_budget"] == manifest["ordinary_action_budget"] == "unlimited",
                   "Campaign scope, game editions or profile disagree with this M1 registration")
            if ledger.get("stable_build") is not True or ledger.get("ending_build") != build:
                gaps.append({"campaign":str(campaign), "reason":"missing_or_different_sealed_ending_build"})
                return
            rows = {r["game_id"]:r for r in ledger["games"]}
            verify(len(rows) == len(ledger["games"]) == len(catalog) and set(rows) == set(catalog),
                   "Incomplete or duplicate original campaign game roster")
            key = sha256(manifest_bytes).hexdigest()
            label = f"{registry_id}-{key[:16]}"
            records[label] = {"directory":str(campaign), "registry_sha256":registry_sha,
                              "manifest_sha256":key, "ledger_sha256":sha256(ledger_bytes).hexdigest()}
            evidence_file = archived / label / "campaign.json"
            write_json(evidence_file, {"manifest":manifest,"ledger":ledger,"registration":records[label]})
            manifest_refs[label] = evidence_file.relative_to(run).as_posix()
            for game, row in rows.items():
                game_case = campaign/game
                receipt = game_case/"grade/campaign-result.json"
                marker = game_case/"grade/campaign-dispatch"
                if row.get("verdict") == "PENDING" or not receipt.is_file():
                    gaps.append({"campaign":label, "game":game, "reason":"unfinished_case"})
                    continue
                original = read(receipt)
                verify(marker.read_text() == manifest["commit"] and original.get("game_id") == game
                       and all(row.get(k) == v for k,v in original.items()), "Campaign result is not its originating grader receipt")
                attempt = row.get("selected_attempt") or ""
                verify(attempt in ("","transport-retry"), "Unrecognized public attempt")
                attempts = [("first",game_case)]
                if attempt:
                    verify("discarded_transport_attempt" in original, "Retry lacks the original transport attempt")
                    attempts.append((attempt,game_case/attempt))
                for tag, case in attempts:
                    name = f"{label}/{game}/{tag}"
                    if not (case/"private/native-supervision.json").is_file():
                        gaps.append({"source":name, "reason":"no_frozen_solver_session"})
                        continue
                    case_receipt = add_session(name, case, game)
                    records[label].setdefault("attempts", {})[name] = {
                        "source":case_receipt, "dispatcher_sha256":sha256_file(marker), "result_sha256":sha256_file(receipt),
                        "game_row":original.get("discarded_transport_attempt") if attempt and tag=="first" else original}
        for campaign, (registry_id, registry_sha) in campaigns.items():
            try:
                inspect_campaign(campaign, registry_id, registry_sha)
            except (FileNotFoundError, NativeAccessUnavailable) as exc:
                gaps.append({"campaign":str(campaign), "reason":str(exc)})
            except DATA_ERRORS as exc:
                invalid[str(campaign)] = str(exc)
    # One GUID must never contribute two intervention histories under different sources.
    guids = {}
    for name, session in list(sessions.items()):
        ids = {(session["game"],guid) for guid in session["guids"]}
        overlap = ids.intersection(guids)
        if overlap:
            duplicates = {guids[k] for k in overlap}
            same = len(duplicates) == 1 and sessions[next(iter(duplicates))]["input_sha256"] == session["input_sha256"]
            if not same:
                invalid[name] = "Overlapping official sessions have different frozen receipts"
            del sessions[name]
            continue
        guids.update(dict.fromkeys(ids,name))
    refs = [*manifest_refs.values()]
    for name in sessions:
        stem = "grade/public-boundaries/" + name
        refs.extend((stem+".json",stem+".zip"))
    context = {"learning_build":build, "qualified_sessions":list(sessions), "formal_campaigns":records,
               "unavailable":gaps, "invalid_sources":invalid, "scope":"per-session transport and action-domain coverage", "evidence_refs":refs}
    return combined(sessions,context)
