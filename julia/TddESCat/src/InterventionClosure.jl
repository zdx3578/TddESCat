mutable struct InterventionClosure
    source_index::Dict{String,String}
    verdicts::Dict{String,NamedTuple}
end
InterventionClosure() = InterventionClosure(Dict(),Dict())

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
    end
    return sort!(required)
end

function adjudicate_intervention!(store,state,event,work)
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
    grounding = read_json(store_path(store,"grounding",ref * ".json"))
    source = grounding["source_semantics"]
    signature = minimum_pattern_identity(event["action"],source)
    readable = any(w->w["alignment"]=="aligned",source["windows"]) || source["public_before"]!=source["public_after"]
    pattern = state.knowledge.observations[ref].pattern
    !isnothing(pattern) && pattern.event==source["event"]==ref ||
        error("Source relation was not retained in the original observation owner")
    prior = get(closure.source_index,signature,nothing)
    learned = !work.frozen && readable && isnothing(prior)
    control = confirmed_control_outputs(check,decision)
    verdict = !isempty(control) ? "R" : learned ? "L" : "F"
    proof = (;event=ref,stage="event_fit",verdict,necessary_complete=true,
        source=(;signature,readable,learned,prior,consumer="receipt_pixel_query"),
        control,roots,frozen=work.frozen,decision=work.ticket.decision_sha256,
        check=write_blob(store,check_bytes))
    digest = write_blob(store,codeunits(JSON.json(proof)))
    closure.verdicts[ref] = (;verdict,proof=digest)
    learned && (closure.source_index[signature]=ref)
    return proof
end
