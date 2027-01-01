mutable struct Recorder
    store::RunStore
    client::PublicClient
    next_sequence::Int
    sent_count::Int
    limit::Union{Nothing,Int}
    ordinary_sent::Int
    ordinary_limit::Union{Nothing,Int}
    card_id::Union{Nothing,String}
    observation::Union{Nothing,PublicObservation}
    before_ref::Union{Nothing,String}
    frozen::Bool
    mutex::ReentrantLock
    sequence_by_event::Dict{String,Int}
    confirmed_refs::Vector{String}
end

function Recorder(store::RunStore, config::RunConfig)
    isempty(records(store, "commands")) || throw(ArgumentError("Existing run requires offline recovery"))
    budget = config.execution["max_public_commands"]
    limit = budget == "unlimited" ? nothing : Int(budget)
    return Recorder(store, open_client(config), 1, 0, limit, 0, get(config.execution, "max_ordinary_actions", nothing),
        nothing, nothing, nothing, false, ReentrantLock(), Dict{String,Int}(), String[])
end

"""Match every play on the original scorecard to the confirmed local command prefix."""
function check_scorecard_prefix(card,card_id,sources)
    expect(card isa AbstractDict && get(card,"card_id",nothing)==card_id,"resume_card_mismatch")
    plays = NamedTuple[]
    for s in sources
        obs = s.observation
        if obs.action["id"]==0 && (isempty(plays) || obs.full_reset===true)
            push!(plays,(;game=obs.game_id,guid=obs.guid,actions=0,resets=0,state=obs.state,level=obs.levels_completed))
            continue
        end
        expect(!isempty(plays),"resume_missing_initial_reset")
        prior = last(plays)
        reset = obs.action["id"]==0
        expect(prior.guid==obs.guid && prior.game==obs.game_id && (!reset || obs.full_reset===false),
            "resume_ambiguous_play")
        plays[end] = merge(prior,(;actions=prior.actions+1,resets=prior.resets+reset,state=obs.state,level=obs.levels_completed))
    end
    actual = [(;game=env["id"],guid=run["guid"],actions=run["actions"],resets=get(run,"resets",0),
        state=run["state"],level=run["levels_completed"]) for env in get(card,"environments",[]) for run in env["runs"]]
    expect(!isempty(plays) && actual==plays,"resume_scorecard_prefix_mismatch")
    return plays
end

function resume_recorder(store,config,sources)
    commands = records(store,"commands")
    expect(!isempty(sources),"resume_missing_confirmed_observation")
    expect(all(c->c["completion"] in ("confirmed","explicit_rejection"),commands),"resume_unknown_dispatch")
    successful = filter(c->c["completion"]=="confirmed",commands)
    opened = filter(c->c["kind"]=="open_scorecard",successful)
    expect(length(opened)==1 && !any(c->c["kind"]=="close_scorecard",successful),"resume_requires_open_card")
    card = checked_receipt(store,only(opened))
    expect(occursin(r"^[A-Za-z0-9_-]+\z",card),"resume_invalid_card_identifier")
    obs = last(sources).observation
    client = open_client(config)
    route = "/api/scorecard/"*card
    response = public_request(client,"GET",route)
    expect(response.status==200,"resume_public_session_unavailable")
    key = client.api_key
    expect(isnothing(key) || isnothing(findfirst(codeunits(key),response.body)),"resume_public_response_contains_credential")
    plays = check_scorecard_prefix(response_json(response.body),card,sources)
    previous = store_path(store,"prior-events.json")
    seqs = isfile(previous) ? prior_sequence_index(read_json(previous)) : Dict{String,Int}()
    for s in sources
        seqs[s.event["event_id"]] = s.event["sequence"]
    end
    budget = config.execution["max_public_commands"]
    rec = Recorder(store,client,length(commands)+1,count(is_action_command,successful),budget=="unlimited" ? nothing : Int(budget),
        count(c->c["kind"]=="action",successful),get(config.execution,"max_ordinary_actions",nothing),
        card,obs,last(sources).event["event_id"],false,ReentrantLock(),seqs,[s.event["event_id"] for s in sources])
    proof = (;method="GET",route,http_status=Int(response.status),response=write_blob(store,response.body),
        plays,card_id=card,guid=obs.guid,ordinary=rec.ordinary_sent,actions=rec.sent_count)
    return (;rec,proof)
end

function remaining_public_actions(rec::Recorder)
    commands = isnothing(rec.limit) ? typemax(Int) : rec.limit - rec.sent_count
    actions = isnothing(rec.ordinary_limit) ? typemax(Int) : rec.ordinary_limit - rec.ordinary_sent
    return min(commands, actions)
end

public_budget_available(rec::Recorder) = remaining_public_actions(rec) > 0

function before_session!(rec, confirmed)
    rec.next_sequence == 1 && isempty(rec.sequence_by_event) || error("Earlier evidence must precede this session")
    isempty(confirmed) && return
    refs = Dict{String,Any}[]
    for event in confirmed
        event["completion"] == "confirmed" || error("Earlier evidence must be confirmed")
        push!(refs, Dict("event_id"=>event["event_id"], "response_blob"=>event["response_blob"],
            "request_sha256"=>event["request_sha256"]))
    end
    sort!(refs; by=entry->entry["event_id"])
    rec.sequence_by_event = prior_sequence_index(refs)
    atomic_json(store_path(rec.store, "prior-events.json"), refs)
end

function prior_sequence_index(entries)
    result = Dict{String,Int}()
    for entry in entries
        reference = entry["event_id"]
        valid_id(reference) && !haskey(result, reference) || error("Invalid earlier event identity")
        all(key -> occursin(r"^[a-f0-9]{64}\z", entry[key]), ("response_blob", "request_sha256")) ||
            error("Invalid earlier event digest")
        result[reference] = 0
    end
    return result
end

function available_prediction_reads(reads, before_ref, sequence_by_event, cutoff)
    reads isa AbstractVector && all(valid_id, reads) && allunique(reads) &&
        !isnothing(before_ref) && before_ref in reads ||
        throw(ArgumentError("Learned prediction lacks a valid action-before read set"))
    check_available(reads, sequence_by_event, cutoff).available ||
        throw(ArgumentError("Prediction reads unavailable or future evidence"))
end

command_id(seq) = "c" * lpad(seq, 9, '0')
is_action_command(command) = command["kind"] in ("reset", "action")

function action_from_request(command)
    path = command["path"]
    action = Dict("id" => (path == RESET_ROUTE ? 0 : parse(Int, last(path, 1))))
    if action["id"] == 6
        body = parse_json(command["request_body"])
        for key in ("x", "y")
            expect(coord(get(body, key, nothing)), "invalid_stored_coordinates")
            action[key] = body[key]
        end
    end
    return action
end

function exploration_prediction(store, id, seq, action)
    prediction = Dict(
        "schema_version" => 1, "model_version" => nothing, "binding" => [],
        "action" => action, "guard_truth" => "unknown", "query_scope" => [],
        "predicted_values" => Dict(), "enumeration_complete" => false,
        "assumptions" => ["explicit exploration"],
        "created_before_command" => Dict("command_id" => id, "sequence" => seq))
    atomic_json(store_path(store, "predictions", id * ".json"), prediction)
    return id
end

const EFFECT_CLAIM_VIEW = "public-effect-claim-view/v1"
effect_claim_key(key) = startswith(key,"claim-")

function effect_claim_scope(values, scope, claim_count)
    return values isa AbstractDict && scope isa AbstractVector &&
        length(scope) == length(values) + claim_count && allunique(scope) &&
        all(k -> k isa AbstractString, scope) && issorted(scope) &&
        count(effect_claim_key,scope) == claim_count &&
        all(k -> !effect_claim_key(k),keys(values)) &&
        all(k -> effect_claim_key(k) || haskey(values,k),scope)
end

function prospective_effect_claim_keys(values,declarations)
    length(declarations)>EFFECT_DECLARATIONS_CHUNK_ROWS && !any(effect_claim_key,keys(values)) ||
        return nothing
    claims=String["claim-"*ref for ref in claim_references(declarations)]
    return allunique(claims) ? claims : nothing
end

function effect_claim_view_prediction(prediction,values,scope,rows,decision_digest)
    view=Dict("format"=>EFFECT_CLAIM_VIEW,"decision_sha256"=>decision_digest,"count"=>rows)
    return (;prediction.before_ref,payload=merge(prediction.payload,
        Dict("predicted_values"=>values,"query_scope"=>scope,"effect_claim_view"=>view)))
end

function bind_prospective_effect_claims(prediction,declarations,claim_keys,decision_digest)
    rows=length(declarations)
    !isnothing(prediction) && rows>EFFECT_DECLARATIONS_CHUNK_ROWS && rows==length(claim_keys) ||
        error("Prospective effect claim inventory no longer matches the sealed decision")
    for (key,ref) in zip(claim_keys,claim_references(declarations))
        effect_claim_key(key) && ncodeunits(key)==ncodeunits(ref)+ncodeunits("claim-") && endswith(key,ref) ||
            error("Prospective effect claim inventory no longer matches the sealed decision")
    end
    values=prediction.payload["predicted_values"]
    if any(effect_claim_key,keys(values))
        # A later public forecast may supply its own value for a reserved key.
        # Restore the inline view with those original overwrites.
        for (key,q) in zip(claim_keys,declarations)
            get!(() -> effect_claim_prediction(q),values,key)
        end
        prediction.payload["query_scope"]=sort!(collect(keys(values)))
        return prediction
    end
    scope=sort!([claim_keys;collect(keys(values))])
    return effect_claim_view_prediction(prediction,copy(values),scope,rows,decision_digest)
end

"""Freeze the on-disk prediction alongside the decision that contains these declarations."""
function compact_effect_prediction(prediction, declarations, decision_digest;claim_keys=nothing)
    isnothing(claim_keys) || return bind_prospective_effect_claims(prediction,declarations,claim_keys,decision_digest)
    rows=length(declarations)
    (isnothing(prediction) || rows <= EFFECT_DECLARATIONS_CHUNK_ROWS) && return prediction
    values=prediction.payload["predicted_values"]
    inline=Dict{String,Any}(k=>v for (k,v) in values if !effect_claim_key(k))
    scope=prediction.payload["query_scope"]
    effect_claim_scope(inline,scope,rows) && length(values) == length(scope) || return prediction
    all(k -> haskey(values,k),scope) || return prediction
    seen=Set{String}()
    for q in declarations
        key="claim-"*q.query_ref
        (key in seen || !isequal(get(values,key,nothing),effect_claim_prediction(q))) && return prediction
        push!(seen,key)
    end
    return effect_claim_view_prediction(prediction,inline,scope,rows,decision_digest)
end

function effect_claim_view_matches(view, storage, decision_digest)
    view isa AbstractDict && !isnothing(storage) || return false
    rows=get(view,"count",nothing)
    return rows isa Integer && !(rows isa Bool) &&
        view == Dict("format"=>EFFECT_CLAIM_VIEW,"decision_sha256"=>decision_digest,"count"=>storage["count"])
end

function check_effect_claim_source(prediction, command, decision, decision_digest)
    view=prediction["effect_claim_view"]
    seal=get(command,"dispatch",nothing)
    storage=effect_declarations_storage(decision)
    effect_claim_view_matches(view,storage,decision_digest) && !isnothing(seal) &&
        get(seal,"format",nothing) == "public-action-dispatch/v1" &&
        seal["decision_sha256"] == decision_digest &&
        command["kind"] == "action" && command["prediction_ref"] == command["command_id"] == decision["command_id"] &&
        decision["before_ref"] == command["before_ref"] && decision["action"] == prediction["action"] &&
        prediction["created_before_command"] == Dict("command_id"=>command["command_id"],"sequence"=>command["sequence"]) ||
        error("Prediction effect claim view differs from its original sealed decision")
    effect_claim_scope(prediction["predicted_values"],prediction["query_scope"],storage["count"]) ||
        error("Prediction effect claim scope is incomplete")
    return storage
end

function read_public_prediction(store, filename; expand_claims=true)
    raw=read(store_path(store,"predictions",filename),String)
    prediction=parse_json(raw)
    (!expand_claims || !haskey(prediction,"effect_claim_view")) && return prediction
    command=read_json(store_path(store,"commands",filename))
    get(get(command,"dispatch",Dict()),"prediction_sha256",nothing) == content_hash(codeunits(raw)) ||
        error("Frozen prediction changed")
    command["command_id"] * ".json" == filename || error("Prediction belongs to another command")
    decision_bytes=read(store_path(store,"decisions",filename))
    digest=content_hash(decision_bytes)
    decision=parse_json(String(decision_bytes))
    check_effect_claim_source(prediction,command,decision,digest)
    values=prediction["predicted_values"]
    scope=Set(prediction["query_scope"])
    for q in expand_effect_declarations!(store,decision)["effect_declarations"]
        key="claim-"*q["query_ref"]
        key in scope && !haskey(values,key) || error("Prediction effect claim scope differs from its declarations")
        values[key]=Dict{String,Any}(string(k)=>v for (k,v) in pairs(effect_claim_prediction(q,Any[])))
    end
    delete!(prediction,"effect_claim_view")
    return prediction
end

function prepare_command(rec, kind, path, body; game_id=nothing, guid=nothing, action=nothing, prediction=nothing,
        decision_sha256=nothing)
    seq = rec.next_sequence
    id = command_id(seq)
    raw = JSON.json(body)
    command = Dict{String,Any}(
        "schema_version" => 1, "command_id" => id, "sequence" => seq, "kind" => kind,
        "path" => path, "request_body" => raw, "request_sha256" => content_hash(codeunits(raw)),
        "expected_game_id" => game_id, "expected_guid" => guid, "before_ref" => rec.before_ref,
        "prediction_ref" => nothing, "completion" => "prepared")
    if !isnothing(action)
        prediction_path=store_path(rec.store,"predictions",id * ".json")
        prediction_sha256=nothing
        if isnothing(prediction)
            command["prediction_ref"] = exploration_prediction(rec.store, id, seq, action)
        else
            prediction.before_ref == rec.before_ref && prediction.payload["action"] == action ||
                throw(ArgumentError("Prediction is stale or belongs to a different action"))
            view=get(prediction.payload,"effect_claim_view",nothing)
            isnothing(view) || (!isnothing(decision_sha256) && view["decision_sha256"] == decision_sha256) ||
                error("Prediction effect claim view lacks its sealed decision")
            available_prediction_reads(get(prediction.payload, "event_reads", nothing),
                rec.before_ref, rec.sequence_by_event, seq)
            record = merge(prediction.payload,
                Dict("schema_version"=>1, "created_before_command"=>Dict("command_id"=>id, "sequence"=>seq)))
            prediction_sha256=atomic_json(prediction_path,record;digest=!isnothing(decision_sha256))
            command["prediction_ref"] = id
        end
        if !isnothing(decision_sha256)
            before=read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
            seal=Dict("format"=>"public-action-dispatch/v1","decision_sha256"=>decision_sha256,
                "prediction_sha256"=>isnothing(prediction_sha256) ? content_hash_file(prediction_path) : prediction_sha256,
                "before_response"=>before["response_blob"],"before_frame_sha256"=>frame_key(last(rec.observation.frames)))
            command["dispatch"]=seal
        end
    end
    permit_prepared!(rec,command)
    save_command(rec.store, command)
    rec.next_sequence += 1
    return command
end

function event_record(command, obs)
    event_id = "e-" * first(content_hash(codeunits(obs.guid)), 16) * "-" * command["command_id"]
    event=Dict(
        "schema_version" => 1, "event_id" => event_id, "sequence" => command["sequence"],
        "before_ref" => command["before_ref"], "command_ref" => command["command_id"],
        "action" => obs.action, "request_sha256" => command["request_sha256"],
        "response_blob" => command["response_blob"], "completion" => "confirmed",
        "frame_count" => length(obs.frames), "frame_shapes" => [collect(size(frame)) for frame in obs.frames],
        "prediction_ref" => command["prediction_ref"], "intervention_group" => obs.guid,
        "version_refs" => Dict("game" => obs.game_id, "response_parser" => "arc-public-v1",
            "interpretation" => nothing, "signature" => nothing, "library" => nothing,
            "mechanism" => nothing, "context" => nothing))
    haskey(command,"dispatch") && (event["dispatch"]=command["dispatch"])
    return event
end

function decode_receipt(command, bytes)
    if is_action_command(command)
        return validate_response(bytes, command["expected_game_id"], command["expected_guid"],
            action_from_request(command))
    end
    data = response_json(bytes)
    expect(data isa Dict, "invalid_scorecard_response")
    if command["kind"] == "open_scorecard"
        expect(nonempty_string(get(data, "card_id", nothing)), "missing_card_id")
        return data["card_id"]
    end
    return nothing
end

function finalize_receipt(store, command, value)
    event = value isa PublicObservation ? commit_event(store, event_record(command, value)) : nothing
    if !isnothing(event)
        command["event_id"] = event["event_id"]
    end
    command["completion"] = "confirmed"
    save_command(store, command)
    return event
end

function command_failure(error)
    detail = Dict{String,Any}("exception"=>string(typeof(error)))
    if error isa HTTP.TimeoutError
        detail["operation"] = error.operation
        detail["timeout_ns"] = error.timeout_ns
        detail["elapsed_ns"] = error.elapsed_ns
    elseif error isa Union{HTTP.ConnectError,HTTP.DNSError,HTTP.TLSHandshakeError,HTTP.TLSTransportError}
        detail["cause"] = command_failure(error.cause)
    elseif error isa Base.IOError
        detail["code"] = error.code
    end
    return detail
end

function transact!(rec::Recorder, command; rejection=nothing, hook=(_...) -> nothing)
    store = rec.store
    if !isnothing(rejection)
        command["completion"] = "explicit_rejection"
        command["reason"] = rejection
        save_command(store, command)
        return command
    end
    play_issue!(command)
    command["completion"] = "sent"
    save_command(store, command)
    is_action_command(command) && (rec.sent_count += 1)
    command["kind"] == "action" && (rec.ordinary_sent += 1)
    hook(:sent, command)
    stage = "request"
    try
        response = public_request(rec.client, "POST", command["path"], command["request_body"])
        stage = "store_receipt"
        command["http_status"] = Int(response.status)
        key = rec.client.api_key
        if !isnothing(key) && !isnothing(findfirst(codeunits(key), response.body))
            command["withheld_response_sha256"] = content_hash(response.body)
        else
            command["response_blob"] = write_blob(store, response.body)
        end
        save_command(store, command)
        hook(:receipt, command)
        stage = "validate_receipt"
        value = checked_receipt(store, command)
        event = finalize_receipt(store, command, value)
        hook(:confirmed, command)
        if value isa PublicObservation
            rec.observation = value
            rec.before_ref = event["event_id"]
            rec.sequence_by_event[rec.before_ref] = event["sequence"]
            push!(rec.confirmed_refs,rec.before_ref)
        elseif command["kind"] == "open_scorecard"
            rec.card_id = value
        elseif command["kind"] == "close_scorecard"
            rec.card_id = nothing
        end
    catch error
        error isa InterruptException && rethrow()
        rec.frozen = true
        if command["completion"] == "confirmed"
            rethrow()
        end
        command["completion"] = "outcome_unknown"
        command["reason"] = error isa ProtocolError ? error.reason : "transport_or_storage"
        save_command(store, command)
        atomic_json(store_path(store,"command-failures",command["command_id"] * ".json"),
            (;command=command["command_id"],stage,detail=command_failure(error)))
    end
    close_authority!(rec,command)
    play_confirm!(command)
    return command
end

function open_scorecard!(rec::Recorder; hook=(_...) -> nothing)
    lock(rec.mutex) do
        body = Dict{String,Any}()
        rec.client.environment["competition_mode"] && (body["competition_mode"] = true)
        rejection = rec.frozen ? "session_quarantined" : rec.next_sequence > 1 ? "card_already_attempted" : nothing
        return transact!(rec, prepare_command(rec, "open_scorecard", SCORECARD_OPEN, body); rejection, hook)
    end
end

function reset!(rec::Recorder, game_id; hook=(_...) -> nothing)
    lock(rec.mutex) do
        obs = rec.observation
        guid = isnothing(obs) ? nothing : obs.guid
        body = Dict{String,Any}("game_id" => game_id, "card_id" => rec.card_id)
        isnothing(guid) || (body["guid"] = guid)
        reason = if rec.frozen
            "session_quarantined"
        elseif isnothing(rec.card_id)
            "card_required"
        elseif !valid_id(game_id) || (!isnothing(obs) && game_id != obs.game_id)
            "invalid_game_id"
        elseif !public_budget_available(rec)
            "action_budget"
        else
            nothing
        end
        action = isnothing(reason) ? Dict("id" => 0) : nothing
        cmd = prepare_command(rec, "reset", RESET_ROUTE, body;
            game_id=game_id isa String ? game_id : nothing, guid, action)
        return transact!(rec, cmd; rejection=reason, hook)
    end
end

function submit_action!(rec::Recorder, id; x=nothing, y=nothing, prediction=nothing, decision_sha256=nothing, hook=(_...) -> nothing)
    lock(rec.mutex) do
        obs = rec.observation
        known_id = strict_integer(id) && 1 <= id <= 7
        path = known_id ? "/api/cmd/ACTION$id" : nothing
        game_id = isnothing(obs) ? nothing : obs.game_id
        guid = isnothing(obs) ? nothing : obs.guid
        body = Dict{String,Any}("game_id" => game_id, "guid" => guid)
        if id === 6 || !isnothing(x) || !isnothing(y)
            body["x"], body["y"] = x, y
        end
        known_id || (body["action_id"] = id)
        reason = if rec.frozen
            "session_quarantined"
        elseif !known_id
            "invalid_action"
        elseif isnothing(obs) || isnothing(rec.card_id)
            "observation_required"
        elseif id ∉ obs.available_actions || obs.state in ("WIN", "GAME_OVER")
            "action_unavailable"
        elseif id == 6 ? !(coord(x) && coord(y)) : !(isnothing(x) && isnothing(y))
            "invalid_coordinates"
        elseif !public_budget_available(rec)
            "action_budget"
        else
            nothing
        end
        action = if !isnothing(reason)
            nothing
        elseif id == 6
            Dict("id" => Int(id), "x" => Int(x), "y" => Int(y))
        else
            Dict("id" => Int(id))
        end
        cmd = prepare_command(rec, "action", path, body; game_id, guid, action, prediction, decision_sha256)
        return transact!(rec, cmd; rejection=reason, hook)
    end
end

function close_scorecard!(rec::Recorder)
    lock(rec.mutex) do
        body = Dict("card_id" => rec.card_id)
        reason = rec.frozen ? "session_quarantined" : isnothing(rec.card_id) ? "card_required" : nothing
        cmd = prepare_command(rec, "close_scorecard", SCORECARD_CLOSE, body)
        return transact!(rec, cmd; rejection=reason)
    end
end

function check_frozen_prediction(store, command, action, sequence_by_event; predecessor=nothing)
    id = command["command_id"]
    command["prediction_ref"] == id || error("Missing frozen prediction")
    seal=get(command,"dispatch",nothing)
    raw=read(store_path(store,"predictions",id * ".json"))
    digest=isnothing(seal) ? nothing : content_hash(raw)
    prediction=parse_json(String(raw))
    prediction["action"] == action && prediction["created_before_command"] ==
        Dict("command_id" => id, "sequence" => command["sequence"]) ||
        error("Frozen prediction does not match command")
    if haskey(prediction, "event_reads")
        available_prediction_reads(prediction["event_reads"], command["before_ref"],
            sequence_by_event, command["sequence"])
    end
    effect_view=haskey(prediction,"effect_claim_view")
    if isnothing(seal)
        effect_view && error("Prediction effect claim view lacks its sealed decision")
        return
    end
    if isnothing(predecessor)
        before=read_json(store_path(store,"events",command["before_ref"] * ".json"))
        request=read_json(store_path(store,"commands",before["command_ref"] * ".json"))
        predecessor=(;event=before,observation=checked_receipt(store,request))
    end
    path=store_path(store,"decisions",id * ".json")
    decision_bytes=effect_view || has_effect_question_storage(path) ? read(path) : nothing
    decision_digest=isnothing(decision_bytes) ? content_hash_file(path) : content_hash(decision_bytes)
    predecessor.event["event_id"]==command["before_ref"] && seal==Dict("format"=>"public-action-dispatch/v1",
        "decision_sha256"=>decision_digest,
        "prediction_sha256"=>digest,"before_response"=>predecessor.event["response_blob"],
        "before_frame_sha256"=>frame_key(last(predecessor.observation.frames))) ||
        error("Frozen public dispatch changed its decision, prediction or preceding frame")
    if !isnothing(decision_bytes)
        decision=parse_json(String(decision_bytes))
        effect_view && check_effect_claim_source(prediction,command,decision,decision_digest)
        check_decision_blobs(store,decision)
    end
end

function checked_receipt(store, command)
    haskey(command, "withheld_response_sha256") && throw(ProtocolError("credential_in_response"))
    haskey(command, "response_blob") || throw(ProtocolError("no_durable_receipt"))
    bytes = read_blob(store, command["response_blob"])
    200 <= get(command, "http_status", 0) < 300 || throw(ProtocolError("http_status"))
    return decode_receipt(command, bytes)
end

function recover_run(store; read_only=false)
    earlier = store_path(store, "prior-events.json")
    sequence_by_event = isfile(earlier) ? prior_sequence_index(read_json(earlier)) : Dict{String,Int}()
    existing = records(store, "events")
    by_command = Dict(event["command_ref"] => event for event in existing)
    length(by_command) == length(existing) || error("Duplicate event for a command")
    replayable = NamedTuple[]
    previous = nothing
    session=store_path(store,"learning","session.json")
    require_dispatch=isfile(session) && get(read_json(session),"raw_action_dispatch_version",nothing)==1
    commands = sort!(records(store, "commands"); by=command -> command["sequence"])
    for (seq, command) in enumerate(commands)
        command["sequence"] == seq && command["command_id"] == command_id(seq) ||
            error("Nonsequential command log")
        content_hash(codeunits(command["request_body"])) == command["request_sha256"] ||
            error("Request body digest mismatch")
        id = command["command_id"]
        event = pop!(by_command, id, nothing)
        result = command["completion"]
        read_only && result in ("sent","prepared") && error("Prior evidence must be recovered before use")
        if !isnothing(event) || result == "confirmed"
            result in ("sent", "confirmed") || error("Event links to unsuccessful command")
            value = checked_receipt(store, command)
            if value isa PublicObservation
                require_dispatch && value.action["id"]!=0 && !haskey(command,"dispatch") &&
                    error("Ordinary confirmation lost its formal dispatch evidence")
                check_frozen_prediction(store,command,value.action,sequence_by_event;
                    predecessor=isempty(replayable) ? nothing : last(replayable))
                expected = event_record(command, value)
                event == expected || error("Stored event does not match its request and response")
                event["before_ref"] == previous || error("Event chain mismatch")
                if result == "confirmed"
                    get(command, "event_id", nothing) == event["event_id"] || error("Event reference mismatch")
                else
                    finalize_receipt(store, command, value)
                end
                push!(replayable, (event=event, observation=value))
                previous = event["event_id"]
                sequence_by_event[previous] = event["sequence"]
            else
                isnothing(event) || error("Scorecard request has an event")
                result == "sent" && finalize_receipt(store, command, value)
            end
        elseif result == "sent"
            value, failure = try
                checked_receipt(store, command), nothing
            catch error
                error isa InterruptException && rethrow()
                nothing, error isa ProtocolError ? error.reason : "receipt_unreadable"
            end
            if !isnothing(failure)
                command["completion"] = "outcome_unknown"
                command["reason"] = failure
                save_command(store, command)
            else
                if value isa PublicObservation
                    require_dispatch && value.action["id"]!=0 && !haskey(command,"dispatch") &&
                        error("Ordinary confirmation lost its formal dispatch evidence")
                    check_frozen_prediction(store,command,value.action,sequence_by_event;
                        predecessor=isempty(replayable) ? nothing : last(replayable))
                    command["before_ref"] == previous || error("Recovered event chain mismatch")
                end
                event = finalize_receipt(store, command, value)
                if !isnothing(event)
                    push!(replayable, (event=event, observation=value))
                    previous = event["event_id"]
                    sequence_by_event[previous] = event["sequence"]
                end
            end
        elseif result == "prepared"
            command["completion"] = "explicit_rejection"
            command["reason"] = "prepared_before_restart"
            save_command(store, command)
        elseif result == "outcome_unknown"
            # Unknown outcomes with a receipt remain auditable without interpreting
            # an error body as a confirmed game transition.
            haskey(command, "response_blob") && read_blob(store, command["response_blob"])
        elseif result != "explicit_rejection"
            error("Invalid command completion")
        end
    end
    isempty(by_command) || error("Event references missing command")
    index = join((JSON.json(Dict("event_id" => e.event["event_id"],
        "event_file" => "events/" * e.event["event_id"] * ".json")) * "\n" for e in replayable))
    read_only || atomic_write(store_path(store, "events.jsonl"), index)
    return replayable
end

"""Store each original frame once while every observation retains its own event and ordered phase."""
function shared_public_frame!(store,frame)
    bytes=vec(permutedims(frame))
    sha=content_hash(bytes)
    id=semantic_hash([size(frame),sha])
    path=store_path(store,"learning","public-frames",id*".json")
    if isfile(path)
        artifact=read_json(path)
        Tuple(artifact["dimensions"])==size(frame) && artifact["owner"]["sha256"]==sha ||
            error("Public frame identity differs from the current raw receipt")
    else
        artifact=(;dimensions=size(frame),owner=write_cognitive_owner(store,bytes))
        atomic_json(path,artifact)
    end
    return id
end

function recover_public_frame(store,id)
    occursin(r"^[0-9a-f]{64}$",id) || error("Invalid public frame reference")
    record=read_json(store_path(store,"learning","public-frames",id*".json"))
    dimensions=Tuple(record["dimensions"])
    bytes=read_cognitive_owner(store,record["owner"])
    length(dimensions)==2 && all(>(0),dimensions) && prod(dimensions)==length(bytes) &&
        semantic_hash([dimensions,content_hash(bytes)])==id || error("Incomplete original frame content")
    return permutedims(reshape(bytes,reverse(dimensions)))
end

function frame_difference(before, after)
    if size(before) != size(after)
        return Dict("before_shape" => collect(size(before)), "after_shape" => collect(size(after)))
    end
    return [(x=x - 1, y=y - 1, before=Int(before[y, x]), after=Int(after[y, x]))
        for y in axes(before, 1) for x in axes(before, 2) if before[y, x] != after[y, x]]
end

function replay_run!(store)
    events = recover_run(store)
    path = store_path(store, "replay.json")
    report = isfile(path) ? read_json(path) : Dict{String,Any}("schema_version" => 1,
        "applied_events" => Any[], "through_event" => nothing)
    applied = report["applied_events"]
    count = length(applied)
    count <= length(events) || error("Replay cursor exceeds event log")
    for i in eachindex(applied)
        applied[i]["event_id"] == events[i].event["event_id"] &&
            applied[i]["response_blob"] == events[i].event["response_blob"] ||
            error("Replay cursor history mismatch")
    end
    cursor = isempty(applied) ? nothing : last(applied)["event_id"]
    report["through_event"] == cursor || error("Replay cursor mismatch")
    previous = count == 0 ? nothing : last(events[count].observation.frames)
    for entry in @view events[count + 1:end]
        event, observation = entry.event, entry.observation
        transitions = Any[]
        grounding_path=store_path(store,"grounding",event["event_id"]*".json")
        info=isfile(grounding_path) ? get(read_json(grounding_path),"frames",()) : ()
        stored=[row isa AbstractDict ? get(row,"shared_frame",nothing) : nothing for row in info]
        shared=any(!isnothing,stored)
        shared && length(stored)!=length(observation.frames) && error("Shared public frame sequence is incomplete")
        for (stage,frame) in enumerate(observation.frames)
            if shared && !isnothing(stored[stage])
                recover_public_frame(store,stored[stage])==frame || error("Restored public frame differs from the SDK receipt")
            end
            if !isnothing(previous)
                push!(transitions, frame_difference(previous, frame))
            end
            previous = frame
        end
        push!(applied, Dict("event_id" => event["event_id"], "response_blob" => event["response_blob"],
            "frame_count" => length(observation.frames), "transitions" => transitions))
        report["through_event"] = event["event_id"]
    end
    number_applied = length(applied) - count
    (number_applied > 0 || !isfile(path)) && atomic_json(path, report)
    return (applied=number_applied, total=length(applied), through_event=report["through_event"])
end
