mutable struct InterventionClosure
    source_index::Dict{String,String}
    verdicts::Dict{String,NamedTuple}
    unfinished::Dict{String,NamedTuple}
end
InterventionClosure() = InterventionClosure(Dict(),Dict(),Dict())

struct RequiredCognitionTimeout <: Exception
    event::String
    elapsed_seconds::Float64
    limit_seconds::Float64
end

function Base.showerror(io::IO,error::RequiredCognitionTimeout)
    print(io,"Required cognition deadline reached for ",error.event," (",error.elapsed_seconds,
        " seconds measured, ",error.limit_seconds," seconds allowed)")
end

function intervention_work_status(work)
    isnothing(work.failure) && return "O"
    return get(work.failure,:reason,nothing)=="required_cognition_deadline" ? "T" : "F"
end

const RAW_INTERVENTION_SOURCES = (:base,:frontier,:experiment)
const COGNITIVE_DISPATCH_READS = ("effect_declarations","definition_refs","adopted_proofs",
    "circuit_prediction","history_prediction","state_definition","mechanism_version","public_relation_task",
    "program","policy","learned_policy","relation_policy","projection","intervention",
    "spatial_experiment","factor_role_proof","resource_constraint_proof")

function independent_action_scope(entry,closure,decision,receipt,choice,contracts)
    isempty(closure.unfinished) && return nothing
    all(w->w.stage==:event_fit && intervention_work_status(w)=="T" &&
        isempty(get(w,:required_endpoints,())),values(closure.unfinished)) || return nothing
    choice.control && return nothing
    choice.source in RAW_INTERVENTION_SOURCES && all(c->c.source in RAW_INTERVENTION_SOURCES && isempty(c.queries),contracts) ||
        return nothing
    unread(k) = let value=get(decision,k,nothing)
        isnothing(value) || value isa Union{Tuple,NamedTuple,AbstractDict,AbstractVector,AbstractString} && isempty(value)
    end
    all(unread,COGNITIVE_DISPATCH_READS) || return nothing
    before=entry.event["event_id"]
    receipt.read_events==[before] && choice.action["id"] in entry.observation.available_actions || return nothing
    return (;before,decision=receipt.decision_sha256,unfinished=sort!(collect(keys(closure.unfinished))),
        source=choice.source,action=choice.action,reads=[(;event=before,kind="public_legal_actions_and_binding")])
end

function verify_intervention_work_origin(store,work,manifest)
    roots=manifest["cognitive_progress"]["open"]
    root=roots[work.event]
    root["before"]==work.before && root["response"]==work.response &&
        root["stage"]==String(work.stage) && root["decision"]==work.ticket.decision_sha256 ||
        error("Continuation lost its original work identity")
    dispatch=parse_json(String(read_blob(store,root["dispatch"])))
    prior=read_json(store_path(store,"events",work.before * ".json"))
    dispatch["changes"]["phase"]=="dispatch" && dispatch["event"]==work.before &&
        dispatch["response"]==prior["response_blob"] && dispatch["build"]==manifest["build"] ||
        error("Continuation does not match the original frozen epoch")
    verify_cognitive_decision(store,work.ticket)
    return nothing
end

function resume_closed_source_fits!(store,entry,state,commit;except=nothing)
    closure=state.intervention_closure
    refs=filter(!=(except),collect(keys(closure.unfinished)))
    isempty(refs) && return String[]
    pointer=read_json(store_path(store,"learning","cognitive-current.json"))
    manifest=parse_json(String(read_blob(store,pointer["manifest"])))
    roots=manifest["cognitive_progress"]["open"]
    sort!(refs;by=ref->roots[ref]["sequence"])
    for ref in refs
        work=closure.unfinished[ref]
        work.stage==:event_fit || error("Cannot move a still unverified receipt into delayed event fitting")
        verify_intervention_work_origin(store,work,manifest)
        event=read_json(store_path(store,"events",ref * ".json"))
        event["before_ref"]==work.before && event["response_blob"]==work.response ||
            error("Delayed fitting moved to a different public receipt")
        try
            adjudicate_intervention!(store,state,event,work)
        catch ex
            ex isa InterruptException && rethrow()
            failure = (;owner="event_fit",error=sprint(showerror,ex))
            closure.unfinished[ref]=merge(work,(;failure))
            commit(entry,state,nothing)
            rethrow()
        end
        commit(entry,state,nothing)
    end
    return refs
end

function minimum_pattern_identity(action,source)
    windows = [Dict(k=>w[k] for k in ("alignment","before_size","after_size","edits"))
        for w in source["windows"]]
    return semantic_hash((;action,boundary=source["boundary"],windows,
        before=source["public_before"],after=source["public_after"]))
end

function check_receipt_contracts(check,decision,event)
    declarations = Dict(q["query_ref"]=>q for q in get(decision,"effect_declarations",()))
    checks = check["effect_query_checks"]
    Set(keys(declarations))==Set(q["query_ref"] for q in checks) && length(checks)==length(declarations) ||
        error("Some frozen effect declarations did not reach the receipt evaluator")
    for row in checks
        declaration = declarations[row["query_ref"]]
        row["event"]==event["event_id"] && row["definition_version"]==declaration["definition_version"] &&
            row["status"] in ("supported","refuted","unknown","inapplicable") ||
            error("Effect feedback does not belong to its frozen declaration")
    end
    settlement = check["question_settlement"]
    contracts = Dict(c["question"]=>c for c in decision["question_contracts"])
    questions = settlement["questions"]
    settlement["event"]==event["event_id"] &&
        Set(keys(contracts))==Set(q["question"] for q in questions) && length(contracts)==length(questions) ||
        error("Some frozen questions did not reach the original service owner")
    for row in questions
        contract = contracts[row["question"]]
        row["event"]==event["event_id"] && row["before_ref"]==event["before_ref"] &&
            row["action"]==event["action"] && row["queries"]==contract["queries"] &&
            row["status"] in ("resolved","pending") ||
            error("Question feedback does not belong to its frozen declaration")
    end
    return (;effects=sort!(collect(keys(declarations))),questions=sort!(collect(keys(contracts))),
        pending=sort!([q["question"] for q in questions if q["status"]=="pending"]))
end

function record_ingestion_failure!(store,event,ticket,ex)
    current=store_path(store,"learning","cognitive-current.json")
    isfile(current) || return
    dispatch=read_json(current)["manifest"]
    manifest=parse_json(String(read_blob(store,dispatch)))
    manifest["event"]==event["before_ref"] && manifest["changes"]["phase"]=="dispatch" ||
        error("An ingestion failure must preserve the original dispatch")
    failure=(;event=event["event_id"],before=event["before_ref"],response=event["response_blob"],
        dispatch,decision=ticket.decision_sha256,owner="ingestion",error=sprint(showerror,ex))
    target=store_path(store,"learning","cognitive-journal",event["event_id"]*"-ingestion-failure.json")
    if !isfile(target)
        atomic_json(target,failure)
    end
    return nothing
end

function confirmed_control_outputs(check,decision)
    proofs = get(decision,"adopted_proofs",())
    isempty(proofs) && return String[]
    arbitration = get(get(decision,"task_arbitration",Dict()),"choice",Dict())
    isempty(arbitration) && return String[]
    arbitration["control"]===true || return String[]
    relation = get(check,"public_relation_feedback",nothing)
    feedback = isnothing(relation) ? nothing : get(relation,"feedback",nothing)
    endpoints = isnothing(feedback) ? () : get(feedback,"transition_checks",())
    supported = Set(row["query_ref"] for row in check["effect_query_checks"] if row["status"]=="supported")
    for endpoint in endpoints, row in get(endpoint,"queries",())
        row["status"]=="established" && row["agreement"]=="established" && row["observable"]===true &&
            push!(supported,row["query_ref"])
    end
    required = String[p["query_ref"] for p in proofs]
    allunique(required) && all(in(supported),required) || return String[]
    program = get(check,"program",nothing)
    if arbitration["source"]=="program"
        !isnothing(program) && get(program,"feedback",nothing) in ("advance","completed") || return String[]
    elseif arbitration["source"]=="public_goal"
        goal=get(something(get(check,"policy",nothing),Dict()),"public_goal_feedback",nothing)
        !isnothing(goal) && goal["query_status"] in ("preparation_observed","public_goal_observed") || return String[]
    end
    return sort!(required)
end

function record_minimum_pattern!(store,state,event,work)
    ref=event["event_id"]
    source=read_json(store_path(store,"grounding",ref * ".json"))["source_semantics"]
    signature=minimum_pattern_identity(event["action"],source)
    readable=any(w->w["alignment"]=="aligned",source["windows"]) || source["public_before"]!=source["public_after"]
    pattern=state.knowledge.observations[ref].pattern
    !isnothing(pattern) && pattern.event==source["event"]==ref ||
        error("Source relation was not retained in the original observation owner")
    index=state.intervention_closure.source_index
    prior=get(index,signature,nothing)
    learned=!work.frozen && readable && isnothing(prior)
    learned && (index[signature]=ref)
    return (;signature,readable,learned,prior,consumer="receipt_pixel_query")
end

function required_endpoint_repairs(check,decision)
    active = Set{String}(p["query_ref"] for p in get(decision,"adopted_proofs",()))
    choice = get(get(decision,"task_arbitration",Dict()),"choice",Dict())
    for contract in decision["question_contracts"]
        contract["question"]==get(choice,"question",nothing) &&
            contract["source"] in ("endpoint","public_goal") && union!(active,contract["queries"])
    end
    relation=get(check,"public_relation_feedback",nothing)
    feedback=isnothing(relation) ? nothing : get(relation,"feedback",nothing)
    endpoints=isnothing(feedback) ? () : get(feedback,"transition_checks",())
    return sort!([r["key"] for r in endpoints if haskey(r,"revision") &&
        any(in(active),r["revision"]["refuted_queries"]) &&
        r["revision"]["parent_meaning"]["rule_type"] in ("EdgeDisplacement","EdgeExpression")])
end

function adjudicate_intervention!(store,state,event,work;advance=()->nothing)
    ref = event["event_id"]
    closure = state.intervention_closure
    !haskey(closure.verdicts,ref) || error("The intervention was already adjudicated")
    command = event["command_ref"] * ".json"
    check_bytes = read(store_path(store,"checks",command))
    check = parse_json(String(copy(check_bytes)))
    decision = read_json(store_path(store,"decisions",command))
    check["event_ref"]==ref && check["action"]==event["action"] ||
        error("Receipt fit belongs to a different intervention")
    roots = check_receipt_contracts(check,decision,event)
    endpoints = work.frozen ? String[] : required_endpoint_repairs(check,decision)
    endpoints==work.required_endpoints && allunique(endpoints) ||
        error("The scope of required endpoint fitting differs from the receipt")
    repairs=[fit_revised_endpoint!(state.relations.transitions,key,ref,advance) for key in endpoints]
    control = confirmed_control_outputs(check,decision)
    learned = work.source.learned || any(r->r.status=="finite_scope_evaluated",repairs)
    verdict = !isempty(control) ? "R" : learned ? "L" : "F"
    proof = (;event=ref,stage="event_fit",verdict,necessary_complete=true,
        work.source,
        control,roots,repairs,frozen=work.frozen,decision=work.ticket.decision_sha256,
        check=write_blob(store,check_bytes))
    digest = write_blob(store,codeunits(JSON.json(proof)))
    closure.verdicts[ref] = (;verdict,proof=digest)
    delete!(closure.unfinished,ref)
    return proof
end
