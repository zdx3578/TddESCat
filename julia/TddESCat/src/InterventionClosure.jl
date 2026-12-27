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
    completed_slices::Int
    timing_scope::String
end

struct RequiredCognitionSlice <: Exception end

struct RequiredEndpointFitFailure <: Exception
    scope::String
    exception::String
    message::String
end

Base.showerror(io::IO, ex::RequiredEndpointFitFailure) = print(io, "Endpoint condition ",ex.scope,": ",ex.message)

function Base.showerror(io::IO,error::RequiredCognitionTimeout)
    print(io,"Required cognition deadline reached for ",error.event," (",error.elapsed_seconds,
        " seconds measured, ",error.limit_seconds," seconds allowed)")
end

required_timeout_failure(ex::RequiredCognitionTimeout) =
    (;owner="event_fit",ex.timing_scope,ex.elapsed_seconds,
        ex.limit_seconds,ex.completed_slices,reason="required_cognition_deadline")

function required_endpoint_optimizer(event,limit;timing_scope="required_endpoint_optimization",slice_limit=nothing)
    isnothing(limit) && isnothing(slice_limit) && return run->run()
    elapsed_ns=UInt64(0)
    completed_slices=0
    function optimize(run)
        elapsed_seconds=elapsed_ns/1e9
        !isnothing(limit) && elapsed_seconds>=limit &&
            throw(RequiredCognitionTimeout(event,elapsed_seconds,Float64(limit),completed_slices,timing_scope))
        completed_slices==slice_limit && throw(RequiredCognitionSlice())
        started=time_ns()
        result=run()
        elapsed_ns+=time_ns()-started
        completed_slices+=1
        return result
    end
    return optimize
end

function record_intervention_failure(work,failure)
    updated=merge(work,(;failure))
    get(failure,:reason,nothing)=="required_cognition_deadline" || return updated
    first=get(work,:first_timeout,failure)
    if failure.timing_scope=="required_endpoint_optimization"
        return merge(updated,(first_timeout=first,endpoint_timeout=get(work,:endpoint_timeout,failure)))
    end
    return merge(updated,(first_timeout=first,))
end

function intervention_work_status(work)
    isnothing(work.failure) && return "O"
    return get(work.failure,:reason,nothing)=="required_cognition_deadline" ? "T" : "F"
end

# A scheduler slice or a failed endpoint cannot authorize another ordinary action.
# O can be a partially resumed real timeout, whose original timing remains durable.
function timed_dispatch_exception(failure,prior,status)
    status in ("T","O") || return false
    original=status=="T" ? failure : prior
    isnothing(original) && return false
    response_field(original,:reason,nothing)=="required_cognition_deadline" &&
        response_field(original,:owner,nothing)=="event_fit" || return false
    elapsed=response_field(original,:elapsed_seconds,nothing)
    limit=response_field(original,:limit_seconds,nothing)
    return elapsed isa Real && !(elapsed isa Bool) && limit isa Real && !(limit isa Bool) &&
        isfinite(elapsed) && isfinite(limit) && elapsed>=limit>0
end

timed_dispatch_exception(work) = timed_dispatch_exception(work.failure,get(work,:endpoint_timeout,nothing),
    intervention_work_status(work))

const ISOLATED_READER_OUTPUTS=("binding_method","context_coverage","joint_role_method","family_proofs",
    "scalar_work","scalar_supplement","count_settlement","discovery_offers","discovery_obligations",
    "query_batch","receipt_dimensions","response_operator","operator_judgment","primitive_menu",
    "goal_producers","window_history_request","window_construction_request","window_preservation")
const RAW_INTERVENTION_SOURCES = (:base,:frontier,:experiment)
const COGNITIVE_DISPATCH_READS = ("effect_declarations","definition_refs","adopted_proofs",
    "circuit_prediction","history_prediction","state_definition","mechanism_version","public_relation_task",
    "program","policy","learned_policy","relation_policy","projection","intervention",
    "spatial_experiment","factor_role_proof","resource_constraint_proof","effect_control_primary",
    "effect_control_alternatives","effect_choice_context","effect_choice_rechecks")

function isolated_endpoint_fits(memory,scopes)
    isolated=TransitionMemory()
    for key in scopes
        isolated.candidates[key]=deepcopy(memory.candidates[key])
        key in memory.condition_queue && push!(isolated.condition_queue,key)
    end
    return isolated
end

function isolated_endpoint_optimizer(optimize,scope)
    return run->optimize() do
        try
            run()
        catch ex
            ex isa Union{ArgumentError,AssertionError,BoundsError,DomainError,ErrorException,InexactError,
                MethodError,OverflowError,TypeError} || rethrow()
            throw(RequiredEndpointFitFailure(scope,string(typeof(ex)),sprint(showerror,ex)))
        end
    end
end

function required_other_fits_complete(work)
    fit=get(work,:fit,(;))
    return length(get(fit,:continuations,()))==length(get(work,:continued_open,())) &&
        length(get(fit,:required_open,()))==length(get(work,:completed_open_repairs,())) &&
        length(get(fit,:required_recovered_programs,()))==length(get(work,:completed_recovered_programs,())) &&
        (isnothing(get(fit,:required_program,nothing)) || !isnothing(get(work,:completed_program_condition,nothing)))
end

function record_endpoint_fit_failure(store,state,event,work,ex::RequiredEndpointFitFailure)
    scopes=work.required_endpoints
    generic=(;owner="event_fit",error=sprint(showerror,ex))
    event["event_id"]==work.event && ex.scope in scopes && hasproperty(work,:endpoint_fit_memory) &&
        Set(keys(work.endpoint_fit_memory.candidates))==Set(scopes) && required_other_fits_complete(work) ||
        return merge(work,(failure=generic,))
    command=event["command_ref"]*".json"
    check=store_path(store,"checks",command)
    content_hash_file(check)==work.fit.check || error("Endpoint fitting failure lost its original receipt")
    decision=read_json(store_path(store,"decisions",command))
    trials=decision["public_relation_task"]["transitions"]
    withdrawals=NamedTuple[]
    for scope in scopes
        trial=only(t for t in trials if t["key"]==scope)
        context=only(unique(q["context"] for q in trial["query_refs"]))
        signature=trial["signature"]
        live=get(state.relations.transitions.candidates,scope,nothing)
        !isnothing(live) && endpoint_scope_excluded(live,(signature,context)) || return merge(work,(failure=generic,))
        push!(withdrawals,(;scope,signature,context,ticket=trial["version"]))
    end
    evidence=get(work,:endpoint_failure,(;scope=ex.scope,check=work.fit.check,withdrawals,
        exception=ex.exception,error=ex.message))
    failure=(;owner="event_fit",reason="isolated_endpoint_failure",scope=ex.scope,
        exception=ex.exception,error=ex.message)
    return merge(work,(;failure,endpoint_failure=evidence))
end

function endpoint_failure_evidence(work)
    status=intervention_work_status(work)
    status=="O" || status=="F" && get(work.failure,:reason,nothing)=="isolated_endpoint_failure" || return nothing
    return get(work,:endpoint_failure,nothing)
end

function cognitive_click_binding(observation,action;groups=nothing)
    action["id"]==6 || return nothing
    x,y=action["x"],action["y"]
    frame=last(observation.frames)
    checkbounds(Bool,frame,y+1,x+1) || return nothing
    isnothing(groups) && (groups=public_components(frame))
    support=findfirst(g->any(c->c[1]==x && c[2]==y,g),groups)
    isnothing(support) && return nothing
    return (;point=(x,y),support=groups[support],shape=size(frame),game=observation.game_id,
        observation.guid,level=observation.levels_completed)
end

function independent_of_endpoint_fit(work,action,binding=nothing)
    work.stage==:event_fit && required_other_fits_complete(work) || return false
    status=intervention_work_status(work)
    if isnothing(endpoint_failure_evidence(work))
        status!="F" || return false
        elapsed=get(work,:endpoint_timeout,status=="T" ? work.failure : nothing)
        !isnothing(elapsed) && get(elapsed,:timing_scope,"required_endpoint_optimization")=="required_endpoint_optimization" ||
            return false
    end
    scopes=get(work,:required_endpoints,())
    isempty(scopes) && return true
    isolated=get(work,:endpoint_fit_memory,nothing)
    !isnothing(isolated) && Set(scopes)==Set(keys(isolated.candidates)) || return false
    action["id"]!=work.ticket.item.action["id"] && return true
    source=get(work,:timeout_binding,nothing)
    !isnothing(source) && !isnothing(binding) &&
        (source.shape,source.game,source.guid,source.level)==(binding.shape,binding.game,binding.guid,binding.level) ||
        return false
    return source.point!=binding.point && isdisjoint(effect_points(source.support),effect_points(binding.support))
end

function independent_action_scope(entry,closure,decision,receipt,choice,contracts)
    isempty(closure.unfinished) && return nothing
    choice.control && return nothing
    choice.source in RAW_INTERVENTION_SOURCES && all(c->c.source in RAW_INTERVENTION_SOURCES && isempty(c.queries),contracts) ||
        return nothing
    unread(k) = let value=get(decision,k,nothing)
        isnothing(value) || value isa Union{Tuple,NamedTuple,AbstractDict,AbstractVector,AbstractString} && isempty(value)
    end
    all(unread,COGNITIVE_DISPATCH_READS) || return nothing
    any(k->haskey(decision,k),ISOLATED_READER_OUTPUTS) && return nothing
    before=entry.event["event_id"]
    receipt.read_events==[before] && choice.action["id"] in entry.observation.available_actions || return nothing
    binding=cognitive_click_binding(entry.observation,choice.action)
    choice.action["id"]==6 && isnothing(binding) && return nothing
    all(w->independent_of_endpoint_fit(w,choice.action,binding),values(closure.unfinished)) || return nothing
    refs=sort!(collect(keys(closure.unfinished)))
    isolated=map(refs) do ref
        work=closure.unfinished[ref]
        row=(;event=ref,writes=get(work,:required_endpoints,String[]))
        failure=endpoint_failure_evidence(work)
        return isnothing(failure) ? merge(row,(endpoint_timeout=get(work,:endpoint_timeout,work.failure),)) :
            merge(row,(endpoint_failure=failure,))
    end
    return (;before,decision=receipt.decision_sha256,unfinished=refs,
        source=choice.source,action=choice.action,reads=[(;event=before,kind="public_legal_actions_and_binding")],
        binding,isolated)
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
    verify_cognitive_decision(store,work.ticket;verify_storage=true)
    if hasproperty(work,:fit)
        receipt = read_json(store_path(store,"events",work.event * ".json"))
        path = store_path(store,"checks",receipt["command_ref"] * ".json")
        content_hash_file(path)==work.fit.check || error("Public check differs from its frozen cognitive work")
    end
    return nothing
end

function resume_closed_source_fits!(store,entry,state,commit;except=nothing,limit=nothing,interleave=false)
    closure=state.intervention_closure
    refs=filter(!=(except),collect(keys(closure.unfinished)))
    completed=String[]
    isempty(refs) && return completed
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
        function remember(change)
            work=merge(work,change)
            closure.unfinished[ref]=work
        end
        advance()=commit(entry,state,ref==entry.event["event_id"] ? work : nothing)
        if !isnothing(work.failure)
            work=merge(work,(;failure=nothing))
            closure.unfinished[ref]=work
            advance()
        end
        isolated=hasproperty(work,:endpoint_fit_memory)
        optimize=required_endpoint_optimizer(ref,isolated ? limit : nothing;
            slice_limit=isolated && interleave ? 1 : nothing)
        try
            adjudicate_intervention!(store,state,event,work;advance,remember,optimize)
        catch ex
            ex isa InterruptException && rethrow()
            ex isa RequiredCognitionSlice && continue
            if ex isa RequiredEndpointFitFailure
                work=record_endpoint_fit_failure(store,state,event,work,ex)
                closure.unfinished[ref]=work
                advance()
                interleave && work.frozen && !isnothing(endpoint_failure_evidence(work)) && continue
                rethrow()
            end
            timed=ex isa RequiredCognitionTimeout
            failure = timed ? required_timeout_failure(ex) : (;owner="event_fit",error=sprint(showerror,ex))
            work=record_intervention_failure(work,failure)
            closure.unfinished[ref]=work
            advance()
            timed && continue
            rethrow()
        end
        commit(entry,state,nothing)
        push!(completed,ref)
    end
    return completed
end

function minimum_pattern_identity(action,source)
    windows = [Dict(k=>w[k] for k in ("alignment","before_size","after_size","edits"))
        for w in source["windows"]]
    return semantic_hash((;action,boundary=source["boundary"],windows,
        before=source["public_before"],after=source["public_after"]))
end

function check_receipt_contracts(checks,claims,settlement,contracts,event;compact=false,scientific_questions=())
    declarations = Dict{String,String}()
    for claim in claims
        ref = response_field(claim,:query_ref)
        haskey(declarations,ref) && error("Duplicate frozen effect declaration")
        declarations[ref] = response_field(claim,:definition_version)
    end
    seen = Set{String}()
    for row in checks
        ref = response_field(row,:query_ref)
        version = get(declarations,ref,nothing)
        !isnothing(version) && ref ∉ seen && response_field(row,:event)==event["event_id"] &&
            response_field(row,:definition_version)==version &&
            string(response_field(row,:status)) in ("supported","refuted","unknown","inapplicable") ||
            error("Effect feedback does not belong to its frozen declaration")
        push!(seen,ref)
    end
    length(seen)==length(declarations) || error("Some frozen effect declarations did not reach the receipt evaluator")
    by_question = Dict(response_field(c,:question)=>c for c in contracts)
    questions = response_field(settlement,:questions)
    response_field(settlement,:event)==event["event_id"] &&
        Set(keys(by_question))==Set(response_field(q,:question) for q in questions) &&
        length(questions)==length(by_question)==length(contracts) ||
        error("Some frozen questions did not reach the original service owner")
    scientific=response_field(settlement,:scientific_responses,Dict())
    length(scientific)==length(scientific_questions) && all(id->haskey(scientific,id),scientific_questions) ||
        error("Required work lost a frozen scientific response")
    for answer in values(scientific)
        response_field(answer,:event)==event["event_id"] && response_field(answer,:response_blob)==event["response_blob"] ||
            error("A frozen scientific question was answered by a different receipt")
    end
    for row in questions
        contract = by_question[response_field(row,:question)]
        response_field(row,:event)==event["event_id"] && response_field(row,:before_ref)==event["before_ref"] &&
            response_field(row,:action)==event["action"] && response_field(row,:queries)==response_field(contract,:queries) &&
            string(response_field(row,:status)) in ("resolved","pending") ||
            error("Question feedback does not belong to its frozen declaration")
        key=response_field(contract,:scientific_question)
        response_field(row,:scientific_question)==key || error("Question feedback changed its scientific scope")
        if haskey(scientific,key)
            answer=scientific[key]
            all(k->string(response_field(row,k))==string(response_field(answer,k)),(:status,:reason)) ||
                error("Question feedback disagrees with the original scientific response")
        end
    end
    ids = sort!(collect(seen))
    effects = compact ? (;count=length(ids),sha256=content_hash(join(ids,'\n'))) : ids
    return (;effects,questions=sort!(collect(keys(by_question))),
        pending=sort!([response_field(q,:question) for q in questions if string(response_field(q,:status))=="pending"]))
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

function confirmed_control_outputs(check,proofs,choice,endpoints)
    response_field(choice,:control)===true || return String[]
    qualification=get(check,"control_qualification",nothing)
    if haskey(check,"control_qualifications")
        matches=[q for q in check["control_qualifications"] if response_field(q,:question)==response_field(choice,:question) &&
            string(response_field(q,:participation))=="dispatch"]
        isempty(matches) || (qualification=only(matches))
    end
    if !isnothing(qualification)
        grant=response_field(qualification,:grant)
        !isnothing(grant) && response_field(qualification,:question)==response_field(choice,:question) &&
            string(response_field(qualification,:status))=="supported" || return String[]
        ports=response_field(qualification,:ports)
        return sort!(unique(String[response_field(qualification,:scope);
            [response_field(p,:query) for p in ports]]))
    end
    isempty(proofs) && return String[]
    required = String[response_field(p,:query_ref) for p in proofs]
    allunique(required) || return String[]
    remaining = Set(required)
    for row in check["effect_query_checks"]
        string(response_field(row,:status))=="supported" && delete!(remaining,response_field(row,:query_ref))
    end
    for endpoint in endpoints, row in response_field(endpoint,:queries,())
        string(response_field(row,:status))=="established" && string(response_field(row,:agreement))=="established" &&
            response_field(row,:observable)===true && delete!(remaining,response_field(row,:query_ref))
    end
    isempty(remaining) || return String[]
    program = get(check,"program",nothing)
    if string(response_field(choice,:source))=="program"
        !isnothing(program) && get(program,"feedback",nothing) in ("advance","completed") || return String[]
        interface=get(program,"interface_read",nothing)
        if !isnothing(interface) && response_field(interface,:confirmation_contract)==1
            get(program,"purpose",nothing)=="execute_program" && response_field(interface,:qualified)===true &&
                !isnothing(response_field(interface,:confirmation)) || return String[]
        end
    elseif string(response_field(choice,:source))=="public_goal"
        goal=get(something(get(check,"policy",nothing),Dict()),"public_goal_feedback",nothing)
        !isnothing(goal) && string(response_field(goal,:query_status)) in ("preparation_observed","public_goal_observed") ||
            return String[]
    end
    receipt_goal=response_field(choice,:receipt_goal,nothing)
    if !isnothing(receipt_goal)
        policy=something(get(check,"policy",nothing),Dict())
        projection=something(get(check,"projection",nothing),(;))
        response_digest(get(policy,"receipt_goal",nothing))==response_digest(receipt_goal) &&
            get(policy,"feedback",nothing) in ("supported","achieved") &&
            response_field(projection,:contract,nothing)==response_field(receipt_goal,:contract) &&
            response_field(projection,:version,nothing)==response_field(receipt_goal,:version) &&
            response_field(projection,:matching,false)===true || return String[]
    end
    return sort!(required)
end

"""Record a verified change returned by the owner of an ordinary query."""
function record_learning_change!(changes,event,consumer,query,scope,previous,current,evidence)
    isnothing(changes) && return
    before,after=response_digest(previous),response_digest(current)
    before!=after && !isnothing(query) && !isnothing(scope) ||
        error("Learning evidence requires a changed query in its original scope")
    push!(changes,(;event,consumer,query=response_digest(query),scope=response_digest(scope),
        before,after,evidence=response_digest(evidence)))
    return
end

function receipt_learning_effects(changes,control)
    # Disjoint 1-based indices into the signed ledger. A new writer must
    # demonstrate a change of prediction, admissibility or usable scope
    # before it can earn revision credit.
    sources=Int[]
    protocols=Int[]
    observations=Int[]
    revisions=Int[]
    for (i,r) in pairs(changes)
        if r.consumer=="receipt_pixel_query"
            push!(sources,i)
        elseif r.consumer in ("continuing_history_protocol","ordered_process_test")
            push!(protocols,i)
        elseif r.consumer in ("control_qualification","typed_effect_control","program_interface_view",
                "projected_state_abstraction","projected_successor","candidate_evaluation",
                "frozen_effect_queries","transition_trials","frontier_response_matrix","motion_role_binding",
                "circuit_design_members","published_effect_projection","published_output_projection",
                "joint_prediction_with_observations")
            push!(revisions,i)
        else
            push!(observations,i)
        end
    end
    # Only outputs adopted before dispatch can populate control. This excludes
    # a qualification issued for the first time by the present confirmation.
    primary=!isempty(revisions) ? "revision" : !isempty(control) ? "reuse" :
        !isempty(observations) ? "observation" : !isempty(protocols) ? "protocol" :
        !isempty(sources) ? "source" : "unresolved"
    return (;primary,sources,protocols,observations,revisions,reused=control)
end

function receipt_learning_ledger(changes,event;frozen,control=String[],classify=false)
    frozen && !isempty(changes) && error("A frozen receipt cannot publish learning")
    ref=event["event_id"]
    identity(r)=(r.consumer,r.query,r.scope)
    all(r->r.event==ref && r.before!=r.after,changes) && allunique(identity.(changes)) ||
        error("Receipt learning reused a prior action, unchanged query or duplicated an owner")
    event["before_ref"] isa String && event["sequence"]>0 &&
        event["completion"]=="confirmed" && event["action"]["id"]>0 ||
        error("Receipt learning requires an original ordinary confirmation")
    ledger=(;version=classify ? 2 : 1,event=ref,before=event["before_ref"],cutoff=event["sequence"],action=event["action"],
        response=event["response_blob"],changes=sort!(changes;by=identity))
    return classify ? merge(ledger,(effects=receipt_learning_effects(ledger.changes,control),)) : ledger
end

function receipt_source_learning!(changes,source,event)
    source.learned || return
    signature=source.signature
    record_learning_change!(changes,event,source.consumer,signature,signature,:unobserved,(:observed,signature),source)
end

function history_protocol_learning!(changes,prediction,feedback,event;version)
    (isnothing(changes) || isnothing(prediction) || isnothing(feedback)) && return
    selected=response_field(prediction,:prospective_dispatch)
    isnothing(selected) && return
    ticket=response_field(selected,:ticket)
    frozen=only(t for t in response_field(prediction,:future_tests,()) if response_field(t,:id)==ticket)
    if isnothing(response_field(frozen,:probe)) && isnothing(response_field(frozen,:controlled_requirement))
        return
    end
    test=only(t for t in feedback.future_tests if t.ticket==ticket)
    protocol=only(p for p in feedback.protocols if p.ticket==ticket)
    last(test.events)==event["event_id"] || return
    evidence=(;test.ticket,protocol=protocol.ref,test.source,test.start,test.events,test.status)
    scope=(test.model_ref,test.column,test.prefix)
    if test.status in ("matched","mismatched") && protocol.status=="completed"
        record_learning_change!(changes,event["event_id"],"response_history_task",test.ticket,scope,:unobserved,
            (test.status,protocol.ref),evidence)
    elseif version>=2 && test.status=="continuation" && protocol.status=="continuation"
        length(test.events)<length(response_field(frozen,:steps)) || error("History protocol continuation lost its next action")
        record_learning_change!(changes,event["event_id"],"continuing_history_protocol",test.ticket,scope,
            test.events[1:end-1],test.events,evidence)
    end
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

function required_endpoint_repairs(transitions,endpoints,proofs,choice,contracts,event)
    active = Set{String}(response_field(p,:query_ref) for p in proofs)
    for contract in contracts
        response_field(contract,:question)==response_field(choice,:question) &&
            string(response_field(contract,:source)) in ("endpoint","public_goal") &&
            union!(active,response_field(contract,:queries))
    end
    result = Set{String}()
    for row in endpoints
        rejected = String[response_field(q,:query_ref) for q in response_field(row,:queries,())
            if response_field(q,:query_ref) in active && response_field(q,:event)==event &&
                string(response_field(q,:window))!="recovery" && response_field(q,:observable)===true &&
                response_field(q,:independent)===true && string(response_field(q,:applicability))=="applicable" &&
                string(response_field(q,:agreement))=="refuted"]
        isempty(rejected) && continue
        key=response_field(row,:key)
        isnothing(transitions) && error("A confirmed endpoint refutation lacks its condition owner")
        candidate=transitions.candidates[key]
        owns_endpoint_condition(candidate.rule) || continue
        condition=candidate.condition.rows
        witness=isnothing(condition) ? nothing : get(condition,event,nothing)
        !isnothing(witness) && witness.outcome.truth==:refuted && witness.ticket==response_field(row,:version) &&
            all(in(witness.queries),rejected) || error("A required endpoint refutation did not reach its condition owner")
        push!(result,key)
    end
    return sort!(collect(result))
end

function required_open_effect_repairs(knowledge,forecasts,checks,proofs,choice,contracts,event)
    active=Set{String}(response_field(p,:query_ref) for p in proofs)
    for contract in contracts
        response_field(contract,:question)==response_field(choice,:question) || continue
        reason=response_field(contract,:reason)
        if reason in ("test_constructed_effect_output","validate_typed_effect_control")
            union!(active,response_field(contract,:queries))
        elseif reason=="test_residual_omission"
            queries=response_field(contract,:queries)
            union!(active,(r.query_ref for r in checks if r.query_ref in queries &&
                get(r,:observation_reason,nothing)==:residual_omission_observation))
        end
    end
    refuted=Dict(q.query_ref=>q for q in checks if q.query_ref in active && q.event==event &&
        q.status==:refuted && q.applicability==:applicable && q.observable && q.raw_effect===false)
    duties=NamedTuple[]
    for group in forecasts
        rule=group.choice.model
        claims=filter(q->haskey(refuted,q.query_ref) && !isnothing(rule.effects[q.port].output_relation),group.claims)
        for parent in unique(getproperty.(claims,:definition_version))
            members=sort!(filter(q->q.definition_version==parent,claims);by=q->q.query_ref)
            all(q->get(q,:open_owner,rule.id)==rule.id,members) || error("A frozen open query changed its condition owner")
            queries=[(;q.query_ref,q.definition,q.qualification) for q in members]
            prior=Dict(q.query_ref=>refuted[q.query_ref].prior_evidence for q in members)
            slot=open_condition_slot(knowledge,rule.id)
            isnothing(slot) && error("The used open output has no scientific owner")
            domain=open_condition_domain(first(slot)[last(slot)])
            domain.version==parent || error("The open counterexample changed its original model")
            bindings=[(;q.query_ref,q.channel,q.port,q.value,q.semantics,q.window,q.phase,
                before=q.before_ref,q.action,binding=semantic_hash(q.operand))
                for q in members if !isnothing(get(q,:before_ref,nothing)) && !isnothing(get(q,:action,nothing))]
            push!(duties,(;rule,parent,domain,queries,prior,group.choice.fragments,bindings))
        end
    end
    return sort!(duties;by=d->d.parent)
end

function adopted_program_counterexamples(checks,proofs,choice,event)
    choice.source==:program && choice.control || return NamedTuple[]
    measured=Set(q.query_ref for q in checks if q.event==event && q.status==:refuted &&
        q.applicability==:applicable && q.observable && q.raw_effect===false)
    return sort!([(;p.query_ref,p.channel) for p in proofs if p.kind==:effect &&
        p.consumer==:program && p.question==choice.question && p.query_ref in measured];by=p->p.query_ref)
end

function finish_required_program_condition!(store,state,duty,work,limits;advance,optimize,remember)
    (;root,cursor,judgment,original,application,state_history)=duty
    recovered_at=get(root,:recovered_at,nothing)
    if isnothing(recovered_at)
        original.event==root.event==work.event && original.before==work.before &&
            original.decision_sha256==work.ticket.decision_sha256 && original.response==work.response ||
            error("Program condition fitting moved to a different frozen intervention")
    else
        (;refutation)=duty
        dispatch_path=store_path(store,"decisions",original.command*".json")
        recovered_at==work.event && original.event==root.event==work.before &&
            refutation.root==root && refutation.dispatch==original &&
            isfile(dispatch_path) && content_hash_file(dispatch_path)==original.decision_sha256 &&
            !isnothing(frozen_step_entry(store,original.event,original.response)) ||
            error("Recovered program condition lost its original frozen intervention")
    end
    source=frozen_step_entry(store,original.before,original.before_response)
    isnothing(source) && error("Required program interface has no original public predecessor")
    step=cursor.program.steps[root.step]
    cursor.program.definition==root.program && cursor.program.publication==root.publication &&
        step["event_ref"]==root.training_event && judgment.interface==application.interface==root.interface ||
        error("Required program interface changed its published step")
    frontier=get(work,:program_condition_frontier,nothing)
    branches=NamedTuple[]
    certificate=(;store,branches)
    query_scope=(;kind="program_interface_condition",root...)
    function fit(positive,negative)
        function search(refs,good,bad,pool,evaluate)
            rows=[haskey(positive,r) ? positive[r] : negative[r] for r in refs]
            test=cached_predicate_values(evaluate)
            while true
                empty!(branches)
                result=optimize(()->search_guard_branches(refs,good,bad,pool,test;
                    max_atoms=nothing,max_work=get(limits,:guard_work,nothing),local_scopes=false,frontier,
                    keep_frontier=false,query_scope,groundings=()->rows,certificate))
                result.complete && return result
                result.visited>0 && !isnothing(result.frontier) ||
                    error("Required program fitting did not advance its scoped finite inputs")
                frontier=result.frontier
                remember((program_condition_frontier=frontier,))
                advance()
            end
        end
        return program_interface_guards(positive,negative;search)
    end
    obs=source.observation
    # Delayed repairs use the original pre-frame and its confirmed predecessor.
    prior_ref=source.event["before_ref"]
    previous=if !isnothing(prior_ref) && guard_command(obs.action["id"]) &&
            isfile(store_path(store,"events",prior_ref*".json"))
        prior=experiment_entry(store,experiment_event(store,prior_ref))
        sequence_previous_action(prior,source,step["action"]["id"])
    end
    history=(previous,)
    gap=reopen_program_interface!(cursor,obs,judgment,root.use_scope;
        programs=state.knowledge.programs,state_history,history,fit_guards=fit,recovered_at)
    isnothing(gap) && error("A refuted adopted program port has no completed interface condition")
    length(branches)==1 || error("Required interface fitting lacks its finite source certificate")
    comparison=program_interface_view(cursor,application,(;public_observation=obs,public_history=history),
        (;state_history,action=step["action"]))
    !isnothing(comparison) && comparison.revision.version==gap.version && !comparison.ready && !comparison.qualified ||
        error("The ordinary program interface still licenses its measured counterexample")
    queries=sort!([q.query for q in judgment.checks if q.result=="refuted"])
    state.program_refutations[root.use_scope] = if gap.scope==root.use_scope
        (;event=root.event,queries,suspended=cursor)
    else
        (;event=root.event,queries,revision_scope=gap.scope)
    end
    record=(;root,revision=gap,branches,consumer=(;kind="program_interface_view",version=gap.version,
        cell=string.(comparison.cell),comparison.ready,comparison.qualified))
    isnothing(recovered_at) || (record=merge(record,(;duty.refutation)))
    path=store_path(store,"learning","program-condition-proofs",root.event*".json")
    digest=atomic_json(path,record;digest=true)
    return (;root,version=gap.version,certificate=digest,consumer=record.consumer)
end

function endpoint_scope_learning(transitions,endpoints,event;changes=nothing)
    gains = NamedTuple[]
    for row in endpoints
        revision = response_field(row,:revision)
        isnothing(revision) && continue
        source(k) = response_field(revision,k)
        old,new = source(:parent_meaning),source(:replacement_meaning)
        source(:kind)=="endpoint_domain" && source(:domain_continuous)===true &&
            source(:event_ref)==event || continue
        key = response_field(row,:key)
        location = (source(:signature),source(:context))
        excluded(body) = Set(Tuple(x) for x in response_field(body,:excluded))
        prior = excluded(old)
        location ∉ prior && excluded(new)==union(prior,[location]) &&
            response_field(old,:key)==response_field(new,:key)==key &&
            all(k->response_field(old,k)==response_field(new,k),(:rule,:rule_type,:phase,:guard)) || continue
        rejected = sort!(String[response_field(q,:query_ref) for q in response_field(row,:queries)
            if response_field(q,:event)==event && response_field(q,:observable)===true &&
                response_field(q,:independent)===true && string(response_field(q,:window))!="recovery" &&
                string(response_field(q,:applicability))=="applicable" && string(response_field(q,:agreement))=="refuted"])
        isempty(rejected) && continue
        rejected==sort!(copy(source(:refuted_queries))) || continue
        candidate = get(transitions.candidates,key,nothing)
        isnothing(candidate) && error("A revised endpoint lost its registered domain")
        endpoint_scope_excluded(candidate,location) || error("A revised endpoint did not exclude the observed scope")
        gain=(;key,signature=first(location),context=last(location),withdrawn=source(:withdrawn),
            replacement=source(:replacement),refuted_queries=rejected,consumer="transition_trials")
        push!(gains,gain)
        record_learning_change!(changes,event,gain.consumer,gain.refuted_queries,(key,location...),
            (gain.withdrawn,:applicable),(gain.replacement,:excluded),gain)
    end
    return sort!(gains;by=r->(r.key,r.withdrawn,r.replacement))
end

function history_input_gain(relation,event;changes=nothing)
    isnothing(relation) && return nothing
    refinement = response_field(relation,:history_refinement)
    isnothing(refinement) && return nothing
    response_field(refinement,:status)=="refined" || return nothing
    information = response_field(refinement,:input_information_loss)
    isnothing(information) && return nothing
    before,after = response_field(information,:before),response_field(information,:after)
    ref = event["event_id"]
    witnesses = response_field(refinement,:evidence)
    reads = response_field(information,:reads)
    matrix = response_field(refinement,:response_matrix)
    rows = response_field(matrix,:rows)
    length(witnesses)==2 && first(witnesses)!=ref && last(witnesses)==ref && all(in(reads),witnesses) &&
        allunique(reads) && isfinite(before) && 0<=after<before &&
        any(ref in response_field(cell,:reads) && string(response_field(cell,:status))=="observed"
            for row in rows for cell in response_field(row,:cells)) ||
        error("A history refinement has no current confirmed response query")
    gain=(;context=response_field(refinement,:context),event=ref,consumer="frontier_response_matrix",
        before_scope=response_field(information,:before_scope),after_scope=response_field(information,:after_scope),
        original_interventions=length(reads),witnesses,matrix_sha256=semantic_hash(parse_json(JSON.json(matrix))))
    carrier=response_field(information,:carrier_sha256)
    if !isnothing(carrier)
        cutoff=response_field(information,:cutoff)
        domain=response_field(information,:fine_domain)
        response_field(information,:complete)===true && cutoff==ref &&
            domain=="common_refinement_of_observed_history_scopes" || error("History gain changed its empirical carrier")
        gain=merge(gain,(carrier_sha256=carrier,fine_domain=domain,cutoff=cutoff))
    end
    columns=response_field(information,:column_cover)
    if !isnothing(columns)
        response_field(columns,:version)===1 || error("Unknown history column proof")
        gain=merge(gain,(column_cover=columns,))
    end
    record_learning_change!(changes,ref,gain.consumer,(gain.context,gain.before_scope),gain.context,
        gain.before_scope,gain.after_scope,gain)
    return gain
end

function changed_context_gain(settlement,comparison,event;changes=nothing)
    isnothing(comparison) && return nothing
    for row in settlement.questions
        query = get(row,:public_query,nothing)
        if isnothing(query) || query.kind!=:changed_context_response || row.status!=:resolved
            continue
        end
        row.event==event && row.observed==comparison.response_changed ||
            error("Context comparison gained evidence from another receipt")
        gain=(;event,question=row.question,comparison,consumer="changed_context_probes")
        if !isnothing(changes)
            scope=(comparison.previous_context,comparison.context,comparison.appearance)
            record_learning_change!(changes,event,gain.consumer,row.question,scope,:unobserved,row.observed,gain)
        end
        return gain
    end
    return nothing
end

window_feedback_outcome(::Nothing) = nothing
function window_feedback_outcome(feedback)
    id,status=response_field(feedback,:id),response_field(feedback,:status)
    id isa AbstractString && status isa AbstractString || error("Invalid window request feedback")
    return (;id,status)
end

# Reopen the comparison that motivated each addressed request. A new
# event can still share its before-frame with the discovery evidence.
function request_sources(request)
    continuation=response_field(request,:continuation)
    isnothing(continuation) || return response_field(continuation,:support)
    source=response_field(request,:source)
    rows=response_field(request,:owner)=="history" ? source : (source,)
    return sort!(unique!(String[e for row in rows for e in response_field(row,:events)]))
end

function compare_window_requests(decision,check)
    # Archived decisions contain the full arbitration. Live settlement retains
    # only the dispatched request, passed directly into the same comparison.
    review=response_field(get(decision,"task_arbitration",(;)),:window_history_review,nothing)
    history_request=isnothing(review) ? nothing : response_field(review,:request)
    return compare_window_requests(history_request,get(decision,"window_construction_request",nothing),check)
end

function compare_window_requests(history_request,construction_request,check)
    pairs=Dict{String,Any}()
    judgment=check["operator_judgment"]
    before=response_field(judgment,:before)
    event=response_field(judgment,:event)
    function identify(owner,request,feedback)
        id,window,status=map(k->response_field(feedback,k),(:id,:window,:status))
        response_field(request,:id)==id && response_field(request,:window)==window &&
            response_field(request,:owner)==owner && event==check["event_ref"] ||
            error("Detached window request")
        sources=request_sources(request)
        !isempty(sources) && event ∉ sources || error("Window reused its discovery receipt")
        return (;version=1,owner,id,window,before,event,sources,before_outside=before ∉ sources,status)
    end
    history=get(check,"window_history_feedback",nothing)
    isnothing(history)==isnothing(history_request) || error("Incomplete history request or feedback")
    if !isnothing(history)
        header=identify("history",history_request,history)
        audit=response_field(judgment,:reviews)
        arm=only(r for r in response_field(audit,:decisions) if response_field(r,:cause)=="window_history_review")
        previous=response_field(audit,:alternatives)[response_field(arm,:slot)]
        isnothing(response_field(previous,:unissued_outcome)) || error("Unexpected history outcome")
        function forecast(q,row)
            command,signal,past,conditioned=map(k->response_field(row,k),(:command,:signal,:history,:conditioned))
            return (;question=q,command,signal,history=past,conditioned)
        end
        baseline=forecast(response_field(arm,:question),response_field(previous,:judgment))
        selected=forecast(response_field(arm,:selected),judgment)
        baseline.command!=selected.command || error("An unchanged history action acquired a comparison")
        consequence=(;context=response_field(history,:context),receipt=response_field(history,:receipt),
            changed=response_field(judgment,:changed),edits=response_field(judgment,:edits),
            operator_status=response_field(judgment,:status),history_loss=response_field(judgment,:history_loss),
            conditioned_loss=response_field(judgment,:conditioned_loss))
        pairs["history"]=(;header...,baseline,selected,consequence,unissued_outcome=nothing)
    end
    construction=get(check,"window_construction_feedback",nothing)
    if !isnothing(construction)
        request=construction_request
        isnothing(request) && error("Missing construction request")
        header=identify("construction",request,construction)
        original=response_field(construction,:original)
        selected=response_field(construction,:selected)
        candidates=response_field(construction,:candidates)
        question=response_field(request,:question)
        rank=isnothing(candidates) ? nothing : findfirst(==(question),candidates)
        # The total belongs to the intervention, not to the selected slice.
        pairs["construction"]=(;header...,question,catalog=response_field(request,:catalog),baseline=original,selected,
            rank,queued=isnothing(candidates) ? nothing : length(candidates),
            constructed_in_intervention=response_field(construction,:constructed_in_intervention),
            attributed_to_slice=nothing,without_outcome=nothing)
    end
    return pairs
end

function summarize_window_request_feedback(check)
    summary=(;version=1,
        construction=window_feedback_outcome(get(check,"window_construction_feedback",nothing)),
        history=window_feedback_outcome(get(check,"window_history_feedback",nothing)))
    preserved=window_feedback_outcome(get(check,"window_preservation_feedback",nothing))
    if haskey(check,"operator_judgment")
        pair=get(check,"preservation_comparison",nothing)
        isnothing(pair)==isnothing(preserved) || error("Incomplete preservation comparison")
        result=merge(summary,(version=3,preservation=pair,operator=check["operator_judgment"]))
        if haskey(check,"window_comparisons")
            comparisons=check["window_comparisons"]
            for owner in ("history","construction")
                expected=get(check,"window_"*owner*"_feedback",nothing)
                ismissing_pair=!haskey(comparisons,owner)
                ismissing_pair==isnothing(expected) || error("Missing addressed comparison")
                ismissing_pair && continue
                all(k->response_field(comparisons[owner],k)==response_field(expected,k),(:id,:window,:status)) ||
                    error("Window comparison changed its request")
            end
            return merge(result,(;version=4,comparisons))
        end
        return result
    end
    return isnothing(preserved) ? summary : merge(summary,(version=2,preservation=preserved))
end

function intervention_fit(check,claims,proofs,choice,contracts,event;frozen,compact,transitions=nothing,
                          scientific_questions=(),learning_changes=nothing)
    check["event_ref"]==event["event_id"] && check["action"]==event["action"] ||
        error("Receipt fit belongs to a different intervention")
    roots = check_receipt_contracts(check["effect_query_checks"],claims,check["question_settlement"],contracts,event;
        compact,scientific_questions)
    relation = get(check,"public_relation_feedback",nothing)
    feedback = isnothing(relation) ? nothing : response_field(relation,:feedback)
    endpoints = isnothing(feedback) ? () : response_field(feedback,:transition_checks,())
    required_endpoints = frozen ? String[] : required_endpoint_repairs(transitions,endpoints,proofs,choice,contracts,event["event_id"])
    history_gain = compact && !frozen ? history_input_gain(relation,event;changes=learning_changes) : nothing
    endpoint_gains = !frozen && !isnothing(transitions) ?
        endpoint_scope_learning(transitions,endpoints,event["event_id"];changes=learning_changes) : NamedTuple[]
    comparison = response_field(something(relation,(;)),:context_comparison,
        response_field(something(feedback,(;)),:comparison))
    context_gain = compact && !frozen ?
        changed_context_gain(check["question_settlement"],comparison,event["event_id"];changes=learning_changes) : nothing
    binding_gain=compact && !frozen ? response_field(something(relation,(;)),:frontier_binding_gain,nothing) : nothing
    circuit_gain=compact && !frozen ? get(check,"circuit_weight_gain",nothing) : nothing
    circuit_effect_gain=compact && !frozen ? get(check,"circuit_effect_projection_gain",nothing) : nothing
    circuit_output_gain=compact && !frozen ? get(check,"circuit_output_projection_gain",nothing) : nothing
    program_interface_gain=compact && !frozen ? get(check,"program_interface_gain",nothing) : nothing
    joint_output_gains=compact && !frozen ? get(check,"joint_output_gains",()) : ()
    output_observation_gains=get(check,"output_observation_gains",())
    if !isempty(output_observation_gains)
        compact && !frozen || error("Output observation learning requires an ordinary learning receipt fit")
        questions=check["question_settlement"].questions
        for gain in output_observation_gains
            row=only(q for q in questions if q.question==gain.question)
            reading=last(gain.observations)
            row.event==reading.event==gain.event==event["event_id"] && row.status==:resolved &&
                row.output_answer.scope==gain.scope && row.output_answer.value==reading.value &&
                row.before_ref==reading.before || error("Output observation gain differs from its checked receipt")
        end
    end
    scoped=scoped_verdict(get(check,"scoped_settlement",nothing),event)
    return (;roots,required_endpoints,scoped,control=confirmed_control_outputs(check,proofs,choice,endpoints),
        history_gain,endpoint_gains,context_gain,binding_gain,circuit_gain,circuit_effect_gain,circuit_output_gain,program_interface_gain,
        joint_output_gains,output_observation_gains,learning_primary=compact,learning_changes,
        window_request_feedback=summarize_window_request_feedback(check))
end

function archived_intervention_fit(store,event,work;transitions=nothing)
    command = event["command_ref"] * ".json"
    check_bytes = read(store_path(store,"checks",command))
    check = parse_json(String(copy(check_bytes)))
    decision = read_public_decision(store,command)
    expand_stored_verdicts!(store,command,check,get(decision,"effect_declarations",()))
    arbitration=get(decision,"task_arbitration",Dict())
    choice=get(arbitration,"choice",Dict())
    registry=get(arbitration,"scientific_questions",Dict())
    scientific_questions=Set(c["scientific_question"] for c in decision["question_contracts"]
        if haskey(c,"scientific_question") && haskey(registry[c["scientific_question"]]["request"],"window"))
    fit = intervention_fit(check,get(decision,"effect_declarations",()),get(decision,"adopted_proofs",()),
        choice,decision["question_contracts"],event;work.frozen,compact=false,transitions,scientific_questions)
    return (;fit...,check=write_blob(store,check_bytes))
end

function archived_receipt_learned(source,fit,program_condition,open_repairs,continued,observation_gains)
    return source.learned || !isnothing(get(fit,:history_gain,nothing)) || !isempty(get(fit,:endpoint_gains,())) ||
        !isnothing(get(fit,:context_gain,nothing)) || !isnothing(get(fit,:binding_gain,nothing)) ||
        !isnothing(program_condition) || !isnothing(get(fit,:circuit_gain,nothing)) ||
        !isnothing(get(fit,:circuit_effect_gain,nothing)) || !isnothing(get(fit,:program_interface_gain,nothing)) ||
        !isnothing(get(fit,:circuit_output_gain,nothing)) ||
        !isempty(get(fit,:joint_output_gains,())) || !isempty(observation_gains) ||
        any(r->!isempty(r.gains),open_repairs) || any(r->!isnothing(r.gain),continued)
end

function adjudicate_intervention!(store,state,event,work;advance=()->nothing,optimize=run->run(),
        optimize_open=run->run(),optimize_program=run->run(),remember=_->nothing)
    mark_cognitive_write!(:intervention_closure)
    ref = event["event_id"]
    closure = state.intervention_closure
    !haskey(closure.verdicts,ref) || error("The intervention was already adjudicated")
    fit = hasproperty(work,:fit) ? work.fit : archived_intervention_fit(store,event,work)
    (;roots,control,check) = fit
    pending_changes=get(fit,:learning_changes,nothing)
    changes=isnothing(pending_changes) ? nothing : copy(pending_changes)
    isnothing(changes) || receipt_source_learning!(changes,work.source,ref)
    endpoints = fit.required_endpoints
    endpoints==work.required_endpoints && allunique(endpoints) ||
        error("The scope of required endpoint fitting differs from the receipt")
    repairs=NamedTuple[get(work,:completed_repairs,())...]
    length(repairs)<=length(endpoints) && getproperty.(repairs,:scope)==endpoints[1:length(repairs)] ||
        error("Completed repairs do not match the original endpoint order")
    remaining=endpoints[length(repairs)+1:end]
    required_open=get(fit,:required_open,())
    program_condition=get(work,:completed_program_condition,nothing)
    program_duty=get(fit,:required_program,nothing)
    required_recovered=get(fit,:required_recovered_programs,())
    recovered_programs=NamedTuple[get(work,:completed_recovered_programs,())...]
    length(recovered_programs)<=length(required_recovered) &&
        [p.root for p in recovered_programs]==[d.root for d in required_recovered[1:length(recovered_programs)]] ||
        error("Recovered program fitting changed its original work order")
    if !isnothing(program_duty) || !isempty(required_recovered)
        mark_cognitive_write!(:knowledge)
    end
    for duty in required_recovered[length(recovered_programs)+1:end]
        advance()
        result=finish_required_program_condition!(store,state,duty,work,fit.open_limits;
            advance,optimize=optimize_program,remember)
        push!(recovered_programs,result)
        remember((completed_recovered_programs=copy(recovered_programs),program_condition_frontier=nothing))
        work=merge(work,(;program_condition_frontier=nothing))
        advance()
    end
    if !isnothing(program_duty) && isnothing(program_condition)
        advance()
        program_condition=finish_required_program_condition!(store,state,program_duty,work,fit.open_limits;
            advance,optimize=optimize_program,remember)
        remember((completed_program_condition=program_condition,program_condition_frontier=nothing))
        advance()
    end
    if !isnothing(changes) && !isnothing(program_condition)
        program_condition_learning!(changes,program_condition)
    end
    open_repairs=NamedTuple[get(work,:completed_open_repairs,())...]
    length(open_repairs)<=length(required_open) &&
        getproperty.(open_repairs,:parent)==[r.parent for r in required_open[1:length(open_repairs)]] ||
        error("Completed open-output repairs do not match their original order")
    if !isempty(required_open) || !isempty(get(fit,:continuations,()))
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)  # W and the relation owner share the dependency index.
    end
    session=store_path(store,"learning","session.json")
    query_version = if (!isempty(required_open) || !isempty(get(fit,:continuations,()))) && isfile(session)
        get(read_json(session),"open_query_rechecks_version",0)
    else
        0
    end
    frozen_guard=query_version===2
    watch_open=query_version===1 || frozen_guard
    for duty in required_open[length(open_repairs)+1:end]
        advance()
        result=repair_open_effect_condition!(store,state.knowledge,duty,ref,fit.open_limits;
            advance,optimize=optimize_open,frozen_guard)
        result=record_open_query_rechecks!(state.knowledge,duty,result,event;watch=watch_open,frozen_guard)
        install_open_repair!(state.knowledge,duty,result)
        push!(open_repairs,result)
        remember((completed_open_repairs=copy(open_repairs),))
        advance()
    end
    if !isnothing(changes)
        for result in open_repairs
            record_open_learning!(changes,result)
        end
    end
    continued=NamedTuple[get(work,:continued_open,())...]
    continuations=get(fit,:continuations,())
    getproperty.(continued,:request)==[c.answer.request for c in continuations[1:length(continued)]] ||
        error("Open condition continuation changed its original work order")
    for c in continuations[length(continued)+1:end]
        answer=c.answer
        owner=state.knowledge.open_repairs[answer.request]
        owner.request.event==answer.origin && answer.event==ref || error("Open evidence belongs to another revision")
        result=nothing
        gain=nothing
        revised=nothing
        evaluation=nothing
        if answer.truth!=unknown_truth
            source=only(t for t in state.knowledge.trials if t.sample.event_id==ref)
            record_trial_assessment!(source,owner.duty.rule,
                JointTrialAssessment(answer.truth,effect_role.(c.fragments),measured_scope(c.fragments)))
            result=repair_open_effect_condition!(store,state.knowledge,owner.duty,answer.origin,fit.open_limits;
                advance,optimize=optimize_open,continuation=ref,frozen_guard)
            result=record_open_query_rechecks!(state.knowledge,owner.duty,result,event;watch=watch_open,frozen_guard)
            slot=open_condition_slot(state.knowledge,owner.duty.rule.id)
            if answer.truth==proven && !isnothing(slot) && !isnothing(answer.prior) &&
                    !answer.prior.feasible && answer.prior.truth==unknown_truth
                sample=source.sample
                revised=open_repair_consumer(first(slot)[last(slot)],sample.before,public_components(sample.before),
                    source.action,sample.previous_actions,trial_meters(source.effects),sample.before_id;transients=sample.previous_transients)
                haskey(event,"sequence") &&
                    (evaluation=register_learning_evaluation!(state.knowledge,answer,source,revised,event))
                if revised.truth==proven && revised.meaning!=answer.prior.meaning
                    gain=(consumer="candidate_evaluation",before=sample.before_id,prior=answer.prior,revised)
                end
            end
            if !hasproperty(result,:next_query) && answer.truth==proven
                delete!(state.knowledge.open_repairs,answer.request)
                forget_consumer!(state.knowledge.dependencies,answer.request)
            elseif hasproperty(result,:next_query)
                install_open_repair!(state.knowledge,owner.duty,result)
            end
        end
        owner.attempts[answer.scope]=ref
        record=(;answer.request,answer.origin,answer.event,answer.scope,answer.truth,result,revised,gain)
        push!(continued,isnothing(evaluation) ? record : merge(record,(;evaluation)))
        remember((continued_open=copy(continued),))
        advance()
    end
    if !isnothing(changes)
        for result in continued
            record_open_continuation_learning!(changes,result)
        end
    end
    fallback=get(work,:fallback_endpoint,nothing)
    (isnothing(fallback) || !isempty(remaining) && fallback==first(remaining)) ||
        error("Condition search moved to a different required endpoint")
    live=state.relations.transitions
    memory=get(work,:endpoint_fit_memory,live)
    isempty(endpoints) || mark_cognitive_write!(:relations)
    for key in remaining
        function start_explicit_search()
            remember((completed_repairs=copy(repairs),fallback_endpoint=key))
            advance()
        end
        fit_optimizer=memory===live ? optimize : isolated_endpoint_optimizer(optimize,key)
        repair=fit_revised_endpoint!(memory,key,ref,advance;optimize=fit_optimizer,
            explicit_search=key==fallback,start_explicit_search)
        push!(repairs,repair)
        remember((completed_repairs=copy(repairs),fallback_endpoint=nothing))
    end
    if memory!==live
        for (key,repair) in zip(endpoints,repairs)
            repair.status=="finite_scope_evaluated" || continue
            saved=memory.candidates[key]
            current=get(live.candidates,key,nothing)
            isnothing(current) && continue
            if isequal(current.condition.rows,saved.condition.rows) &&
                    endpoint_domain_definition(key,current)==endpoint_domain_definition(key,saved)
                current.condition.construction=saved.condition.construction
                finish_condition_frontier!(live,current.condition,findfirst(==(key),live.condition_queue))
            end
        end
    end
    for (i,repair) in enumerate(repairs)
        repair.status=="awaiting_supporting_response" || continue
        # A restored partial fit can contain a receipt from before explicit requests.
        if !hasproperty(repair,:next_query)
            witness=memory.candidates[repair.scope].condition.rows[ref]
            repair=merge(repair,(next_query=endpoint_support_request(witness),))
            repairs[i]=repair
        end
        install_endpoint_support!(live,repair.next_query)
    end
    history_gain = get(fit,:history_gain,nothing)
    endpoint_gains = get(fit,:endpoint_gains,NamedTuple[])
    context_gain = get(fit,:context_gain,nothing)
    binding_gain = get(fit,:binding_gain,nothing)
    circuit_gain = get(fit,:circuit_gain,nothing)
    circuit_effect_gain = get(fit,:circuit_effect_gain,nothing)
    circuit_output_gain = get(fit,:circuit_output_gain,nothing)
    program_interface_gain = get(fit,:program_interface_gain,nothing)
    joint_output_gains = get(fit,:joint_output_gains,())
    observation_gains=get(fit,:output_observation_gains,())
    if !isempty(observation_gains)
        observation_gains=verified_output_observation_gains(state.knowledge.constructions,observation_gains;changes)
    end
    classify=get(work.ticket,:action_object_contract_version,0)==6
    classify && isnothing(changes) && error("The frozen learning contract requires a signed change ledger")
    learning=isnothing(changes) ? nothing : receipt_learning_ledger(changes,event;work.frozen,control,classify)
    # L remains the cognitive completion contract, including a first recorded
    # fact. Only the effects field can credit a change to an existing use.
    learned=isnothing(learning) ? archived_receipt_learned(work.source,fit,program_condition,open_repairs,continued,observation_gains) :
        !isempty(learning.changes)
    verdict = learned && get(fit,:learning_primary,false) ? "L" : !isempty(control) ? "R" : learned ? "L" : "F"
    proof = (;event=ref,stage="event_fit",verdict,necessary_complete=true,
        work.source,
        control,roots,repairs,history_gain,endpoint_gains,context_gain,frozen=work.frozen,decision=work.ticket.decision_sha256,check)
    scoped=get(fit,:scoped,nothing)
    if !isnothing(scoped)
        scoped.root==scoped_event_root(event) || error("Adjudication changed the original intervention")
        proof=merge(proof,(;scoped))
    end
    hasproperty(fit,:window_request_feedback) && (proof=merge(proof,(;fit.window_request_feedback)))
    isnothing(learning) || (proof=merge(proof,(;learning)))
    isnothing(binding_gain) || (proof=merge(proof,(;binding_gain)))
    isempty(open_repairs) || (proof=merge(proof,(;open_repairs)))
    isempty(continued) || (proof=merge(proof,(continued_open=continued,)))
    isnothing(program_condition) || (proof=merge(proof,(;program_condition)))
    isempty(recovered_programs) || (proof=merge(proof,(recovered_program_conditions=recovered_programs,)))
    isnothing(circuit_gain) || (proof=merge(proof,(;circuit_gain)))
    isnothing(circuit_effect_gain) || (proof=merge(proof,(;circuit_effect_gain)))
    isnothing(circuit_output_gain) || (proof=merge(proof,(;circuit_output_gain)))
    isnothing(program_interface_gain) || (proof=merge(proof,(;program_interface_gain)))
    isempty(joint_output_gains) || (proof=merge(proof,(;joint_output_gains)))
    isempty(observation_gains) || (proof=merge(proof,(output_observation_gains=observation_gains,)))
    effect_trace=get(fit,:effect_trace,nothing)
    isnothing(effect_trace) || (proof=merge(proof,(effect_reads=effect_trace,)))
    digest = write_blob(store,codeunits(JSON.json(proof)))
    closure.verdicts[ref] = (;verdict,proof=digest)
    delete!(closure.unfinished,ref)
    return proof
end
