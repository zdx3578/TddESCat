const METER_GOAL_VERSION=2

# First-instruction questions share one binding pass per concrete command.
# The batch is private to one proposed dispatch. Only confirmed decisions
# advance the agenda, so a withdrawn choice cannot consume a wake-up.
function query_batch(before,obs,context,transfer;goals=(),share_roles=false)
    role_library=share_roles ? query_role_library() : nothing
    meter_goals=transfer || isempty(goals) ? () : pending_meter_goals(goals,obs)
    return (;before,level=obs.levels_completed,context,transfer,meter_goals,role_library,
        cache=Dict{PublicActionKey,NamedTuple}(),attempts=Dict{String,NamedTuple}(),
        readers=Dict{String,NamedTuple}())
end

function query_relation_tests(agenda,context,obs,decision,action,meters)
    batch=get(decision,:query_batch,nothing)
    function bind()
        rejected=NamedTuple[]
        tests=prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,
            condition_view=get(decision,:condition_view,nothing),
            rejections=isnothing(batch) ? nothing : rejected)
        return (;tests,rejected)
    end
    isnothing(batch) && return bind()
    batch.context==context || error("Binding outside current query context")
    return get!(bind,batch.cache,action_key(action))
end

function query_route(reason)
    reason=="unverified_slot_route" && return ("measurement","slot_or_outcome_reading")
    reason=="ready" && return ("policy","binding_or_version_change")
    reason=="missing_target_producer" && return ("effect_discovery","local_producer")
    reason in ("competing_measurement_successors","unresolved_joint_output","competing_channels") &&
        return ("measurement","new_reading_or_expression")
    reason=="action_unavailable" && return ("frontier","menu_change")
    reason in ("local_counterexample","observed_failure") && return ("revision","scope_change")
    return ("role_binding","role_or_condition_change")
end

include("BlockedEffectReaders.jl")
include("QueryEndpointEvidence.jl")

function query_binding!(agenda,obs,decision,meters,action,sought)
    batch=decision.query_batch
    key=action_key(action)
    if observed_failure(agenda,batch.context,key,agenda.previous)
        return (;action,reason="observed_failure",producers=String[],reads=String[],rejections=(),readers=String[])
    end
    profile=if key[1]==6
        support=point_component(decision.groups,key[2:3])
        isnothing(support) ? nothing : click_profile(support,key[2:3])
    else
        primitive_profile(first(key))
    end
    producers=sort!([id for id in get(agenda.by_action,profile,String[])
        if isempty(sought) || agenda.producers[id].relations==sought])
    reads=String[]
    for id in producers
        p=agenda.producers[id]
        for i in Iterators.flatten((p.support,p.refuted))
            append!(reads,relation_refs(agenda.samples[i]))
        end
    end
    readers=String[]
    rejections=NamedTuple[]
    reason="missing_target_producer"
    if !isempty(producers)
        bound=query_relation_tests(agenda,batch.context,obs,decision,action,meters)
        for r in bound.rejected
            r.key in producers || continue
            evidence=if !isnothing(r.result)
                e=joint_dimension_evidence(r.rule,r.result,action;before_ref=batch.before,library=batch.role_library)
                append!(reads,e.reads)
                e
            end
            isnothing(r.condition) || append!(reads,r.condition.reads)
            rejected=(;r.key,scope=string(r.scope),r.reason,r.condition,evidence)
            if !isnothing(evidence) && r.reason in ("competing_measurement_successors","unresolved_joint_output",
                    "incomplete_effect_binding","competing_joint_outputs","unresolved_joint_role_equality",
                    "unresolved_condition","learned_condition_unknown","measurement_interaction_unproved")
                # Only local effects (primitive or concrete click) ask the
                # goal question. First-instruction layouts share the cached
                # evaluation but must retain their original, exact demands.
                goals=isempty(sought) ? batch.meter_goals : ()
                plan=blocked_effect_plan!(batch,r,evidence,action,obs;goals,reads)
                rejected=merge(rejected,(;plan))
            end
            push!(rejections,rejected)
        end
        relevant=filter(t->t.key in producers,bound.tests)
        for t in relevant
            append!(reads,t.reads)
        end
        reason=if isempty(relevant)
            isempty(rejections) ? "unbound_producer" : first(rejections).reason
        elseif !allequal(t.expected for t in bound.tests)
            "competing_channels"
        elseif all(t->t.scope==:unverified,relevant)
            "unverified_binding"
        else
            "ready"
        end
    end
    result=(;action,reason,producers,reads=sort!(unique!(reads)),rejections,readers)
    any(r->hasproperty(r,:plan),rejections) || return result
    history=(previous=obs.action,receipt=relation_receipt(obs,batch.context))
    return merge(result,(;history))
end

function register_blocked_query!(agenda,batch,request,consumer,bindings,reason)
    id=semantic_hash(request)
    current=get(batch.attempts,id,nothing)
    if !isnothing(current)
        consumer in current.consumers || push!(current.consumers,consumer)
        return current
    end
    prior=get(agenda.query_heads,id,nothing)
    if any(b->hasproperty(b,:history),bindings)
        bindings=[hasproperty(b,:history) ? bind_effect_duties(b,prior,b.history) : b for b in bindings]
    end
    owner,wake=query_route(reason)
    version=projection_digest((;batch.context,bindings,reason))
    attempt=isnothing(prior) ? 1 : prior.attempt+1
    previous=isnothing(prior) ? nothing : prior.before
    change=isnothing(prior) ? "first" : prior.reason!=reason ? "blocker_changed" :
        prior.version!=version ? "inputs_changed" : "unchanged"
    # Carry one outstanding opportunity across competing duties. A new
    # command is eligible only after a missing producer has actually appeared.
    pending_since=if reason!="ready"
        previous_gap=isnothing(prior) ? nothing : prior.pending_since
        isnothing(previous_gap) && reason=="missing_target_producer" ? batch.before : previous_gap
    end
    row=(;id,request,batch.before,attempt,previous,change,version,reason,owner,wake,pending_since,bindings,
        consumers=NamedTuple[consumer])
    batch.attempts[id]=row
    return row
end

function waiting_policy_scopes(agenda,level)
    return Set(c.scope for head in values(agenda.query_heads)
        if head.level==level && head.reason!="ready" for c in head.consumers if hasproperty(c,:scope))
end

function register_first_guard!(agenda,batch,policy,status)
    request=(;use="first_guard",batch.level,policy.definition,window="final")
    consumer=(;policy.definition,policy.publication,scope=policy.body["scope"])
    reason=status in (:task,:stopped) ? "ready" : string(status)
    if reason!="ready" || haskey(agenda.query_heads,semantic_hash(request))
        register_blocked_query!(agenda,batch,request,consumer,NamedTuple[],reason)
    end
end

function register_first_instruction!(agenda,obs,decision,meters,next,proposal)
    batch=decision.query_batch
    instruction=next.instruction
    layout=instruction.node["layout"]
    policy=next.cursor.policy
    consumer=(;policy.definition,policy.publication,scope=policy.body["scope"])
    # Training-dependent preconditions and lookback can turn the same
    # low-level binding into different policy eligibility decisions.
    qualification=semantic_hash((;policy.training,next.cursor.max_lookback))
    request=(;use="first_instruction",batch.level,layout,instruction.shared,qualification,
        outputs=get(instruction,:required_outputs,()),preparations=get(instruction,:preparations,()),window="final")
    existing=get(batch.attempts,semantic_hash(request),nothing)
    if !isnothing(existing)
        consumer in existing.consumers || push!(existing.consumers,consumer)
        return
    end
    id=layout["id"]
    bindings=NamedTuple[]
    if id in obs.available_actions && !get(layout,"wait",false) && !isempty(get(layout,"relations",()))
        for row in decision.ranked
            row.action["id"]==id || continue
            if id==6
                point=action_key(row.action)[2:3]
                support=point_component(decision.groups,point)
                !isnothing(support) && click_profile(support,point)==layout["role"] || continue
            end
            push!(bindings,query_binding!(agenda,obs,decision,meters,row.action,layout["relations"]))
        end
    end
    reason=!isnothing(proposal) ? "ready" : id ∉ obs.available_actions ? "action_unavailable" :
        isempty(bindings) ? "unbound_first_task" : any(b->b.reason=="ready",bindings) ?
        "policy_constraints" : first(bindings).reason
    register_blocked_query!(agenda,batch,request,consumer,bindings,reason)
end

# Detect a repeated test by what it would measure. A new prefix alone
# does not change the alternatives, but a new producer or projection does.
function query_trial_key(context,binding,readers)
    # The endpoint's query_ref includes before_ref. Only a changed model,
    # variable, version or prediction constitutes a new discrimination.
    signature(p)=p.kind=="endpoint" ? semantic_hash([p.question,p.observation.attempt]) : projection_digest(p)
    probes=sort!([signature(readers[id].probe) for id in binding.readers])
    return semantic_hash((;context,binding.action,binding.producers,binding.reason,probes))
end

# One order-preserving posting list per exact command, shared by blocked
# observation and click requests in this dispatch. Transfer membership
# depends on the trial table, so compute it lazily by table ownership.
struct EndpointQueryIndex
    rows::Dict{PublicActionKey,Vector{NamedTuple}}
    transfers::IdDict{Any,Set{String}}
end
function EndpointQueryIndex(offers)
    rows=Dict{PublicActionKey,Vector{NamedTuple}}()
    for p in offers
        get(p,:endpoint_ready,false) || continue
        push!(get!(Vector{NamedTuple},rows,action_key(p.action)),p)
    end
    EndpointQueryIndex(rows,IdDict{Any,Set{String}}())
end
query_endpoints(offers,action)=offers
query_endpoints(index::EndpointQueryIndex,action)=get(index.rows,action_key(action),())
query_clicks(offers)=offers
query_clicks(index::EndpointQueryIndex)=Iterators.flatten(rows for (k,rows) in index.rows if k[1]==6)


# A witnessed terminal port can be queried even when another output
# prevents forming a joint producer. Reuse a frozen, serviceable endpoint
# comparison only for its own command, never for a policy's required layout.
function query_endpoint_source!(batch,binding,prior,endpoint,service;request=nothing)
    binding.reason=="missing_target_producer" && !isnothing(prior) &&
        prior.reason==binding.reason && !isnothing(prior.pending_since) || return binding
    action=binding.action
    saved=get(prior,:endpoint_answer,nothing)
    for offer in query_endpoints(endpoint,action)
        offer.action==action && get(offer,:endpoint_ready,false) || continue
        observation=get(offer,:endpoint_observation,nothing)
        isnothing(observation) && continue
        variable=observation.variable
        first(variable) in ("edge","support") && variable[end-1:end]==("final",-1) &&
            observation.predicate==:distinguish && observation.context==batch.context &&
            !isempty(observation.reads) || continue
        models=offer.obligation.models
        length(unique(m.value for m in models if !isnothing(m.value)))>=2 || continue
        ids=[m.definition for m in models]
        if endpoint isa EndpointQueryIndex
            transfers=get!(endpoint.transfers,offer.transitions) do
                Set{String}(t.key for t in offer.transitions if !isnothing(t.transfer))
            end
            any(in(transfers),ids) && continue
        else
            all(t->t.key ∉ ids || isnothing(t.transfer),offer.transitions) || continue
        end
        question=service_question_key(:endpoint,(offer.intent,action_key(action),variable,observation.predicate,ids))
        waiting=isnothing(service) ? nothing : get(service.pending,question,nothing)
        hasproperty(waiting,:observation) && !isnothing(waiting.observation) &&
            waiting.observation.attempt==observation.attempt && continue
        probe=(;kind="endpoint",question,observation)
        id=projection_digest((;batch.before,action,probe))
        reader=(;id,action,probe)
        recheck=recheck_query_endpoint(saved,request,reader,batch.before)
        if !isnothing(recheck)
            batch.readers[id]=reader
            binding=merge(binding,(;endpoint_recheck=recheck,reads=sort!(union(observation.reads,[saved.event]))))
            continue
        end
        proposed=merge(binding,(readers=[id],reads=sort!(union(binding.reads,observation.reads))))
        !isempty(prior.tested) && query_trial_key(batch.context,proposed,Dict(id=>reader)) in prior.tested && continue
        # One already-ordered contrast per command. Other endpoints retain
        # their own questions and cannot add votes for this blocked request.
        batch.readers[id]=reader
        return proposed
    end
    return binding
end

# The original endpoint question can be outside this service round. In that
# case preserve the exact transition trials for the served query itself.
function query_requires_endpoint(batch,arbitration)
    isempty(batch.readers) && return false
    return any(p->p.source==:relation && p.reason=="probe_blocked_query" &&
        p.question in arbitration.served && p.action==arbitration.choice.action &&
        any(k->batch.readers[k].probe.kind=="endpoint",last(p.subject).readers),arbitration.candidates)
end

include("FrontierObservation.jl")
include("ClickQueries.jl")

function query_experiments!(agenda,obs,decision,meters;endpoint=(),service=nothing,slot_sources=(),
                            click_sites=nothing,click_offers=())
    batch=decision.query_batch
    register_slot_routes!(agenda,batch,obs,slot_sources;groups=get(decision,:groups,nothing))
    # Before the first policy publication, ask for an independently readable
    # local producer for each primitive. A click needs its concrete role above.
    if !batch.transfer
        endpoint=EndpointQueryIndex(endpoint)
        for row in decision.ranked
            id=row.action["id"]
            1<=id<=5 && id in obs.available_actions || continue
            binding=query_binding!(agenda,obs,decision,meters,row.action,())
            request=(;use="local_effect",batch.level,action=row.action,window="final")
            if binding.reason=="missing_target_producer"
                request_id=semantic_hash(request)
                prior=get(agenda.query_heads,request_id,nothing)
                binding=query_endpoint_source!(batch,binding,prior,endpoint,service;request=request_id)
                if isempty(binding.readers) && !isnothing(prior) && !isnothing(prior.pending_since)
                    binding=frontier_observation!(batch,binding,prior,agenda.transitions,obs,decision.groups)
                end
            end
            register_blocked_query!(agenda,batch,request,(owner="relation",),[binding],binding.reason)
        end
    end
    offer_click_queries!(agenda,obs,decision,meters,click_sites,endpoint,service,click_offers)
    # Collapse multiple requests into a single vote per command.
    plans=Dict{PublicActionKey,NamedTuple}()
    for id in sort!(collect(keys(batch.attempts)))
        row=batch.attempts[id]
        row.reason=="ready" && continue
        for b in row.bindings
            command=action_key(b.action)
            command[1] in (0,7) && continue
            discovery=b.reason=="missing_target_producer" && row.request.use=="first_instruction"
            discovery || !isempty(b.readers) || continue
            prior=get(agenda.query_heads,id,nothing)
            !hasproperty(b,:duties) && !isnothing(prior) &&
                query_trial_key(batch.context,b,batch.readers) in prior.tested && continue
            plan=get!(plans,command,(;b.action,requests=String[],readers=String[],reads=String[],reopened=String[]))
            !isempty(b.readers) && !isnothing(row.pending_since) && push!(plan.reopened,id)
            push!(plan.requests,id)
            union!(plan.readers,b.readers)
            union!(plan.reads,b.reads)
        end
    end
    return [(;p.action,intent=:probe_blocked_query,tests=NamedTuple[],reads=sort!(p.reads),
        obligation=(;scope=semantic_hash(p.requests),p.requests,p.reopened,readers=sort!(p.readers),before=batch.before))
        for p in (plans[k] for k in sort!(collect(keys(plans))))]
end

function freeze_query_batch(batch,arbitration)
    attempts=[batch.attempts[id] for id in sort!(collect(keys(batch.attempts)))]
    proposals=NamedTuple[]
    for p in arbitration.candidates
        p.source==:relation && p.reason=="probe_blocked_query" || continue
        p.control && error("A blocked instruction cannot grant control")
        o=last(p.subject)
        served=p.question in arbitration.served && p.action==arbitration.choice.action
        push!(proposals,(;p.question,p.action,o.requests,o.readers,served,selected=p.question==arbitration.choice.question))
    end
    without=arbitration.without_query
    record=(;effect_query_version=2,meter_goal_version=METER_GOAL_VERSION,
        endpoint_evidence_version=ENDPOINT_EVIDENCE_VERSION,batch.before,batch.context,batch.transfer,attempts,proposals,
        readers=[batch.readers[k] for k in sort!(collect(keys(batch.readers)))],
        without=(;without.action,without.question),changed=arbitration.choice.action!=without.action)
    isnothing(batch.role_library) && return record
    return merge(record,(role_library=frozen_query_roles(batch.role_library),))
end

function read_query_probe(probe,before,after,groups,after_groups,boundary)
    boundary.history==:continuous || return (;status="interrupted",value=nothing,excluded=String[])
    if probe.kind=="support"
        visible_support(before,probe.source) && !visible_support(before,probe.target) ||
            error("Changed public support probe")
        original=visible_support(after,probe.source)
        moved=visible_support(after,probe.target)
        # Both or neither is evidence against the binary forecast. Do not
        # guess which object has moved or score either as a success.
        value=(;original,moved)
        excluded=String[]
        original && !moved || push!(excluded,"persistence")
        moved && !original || push!(excluded,"displacement")
        return (;status=original==moved ? "neither" : "separated",value,excluded)
    end
    probe.kind=="value" || error("Unknown blocked-query reader")
    b=probe.binding
    prior=frozen_numeric_value(b,before,groups)
    value=prior==b.before ? frozen_numeric_value(b,after,after_groups) : nothing
    isnothing(value) && return (;status="unread",value,excluded=String[])
    excluded=sort!(unique(p.definition for p in probe.alternatives if p.value!=value))
    hit=any(p->p.value==value,probe.alternatives)
    return (;status=hit ? "separated" : "neither",value,excluded)
end

function read_query_endpoint(probe,checks,before,ref,boundary)
    boundary.history==:continuous || return (;status="interrupted",value=nothing,excluded=String[])
    o=probe.observation
    readable=true
    for p in o.predictions
        q=get(checks,p.query_ref,nothing)
        !isnothing(q) && q.independent && q.window==:final && q.phase==-1 &&
            q.before_ref==before && q.context==o.context || error("Missing original blocked-query endpoint")
        readable &= q.applicability==:applicable && q.observable
    end
    value=endpoint_question_feedback(o,checks,ref).observed_value
    readable && !isnothing(value) || return (;status="unread",value=nothing,excluded=String[])
    excluded=sort!(unique(p.definition for p in o.predictions if p.value!=value))
    hit=any(p->p.value==value,o.predictions)
    return (;status=hit ? "separated" : "neither",value,excluded)
end

function query_observation_status(observations,acquired)
    any(r->r.status=="separated",observations) && return :separated
    any(r->r.status=="neither",observations) && return :neither
    any(r->r.status=="observed",observations) && return :observed
    return isempty(observations) && acquired ? :producer_observed : :unresolved
end

function query_request_outcome(row,action,observations,producer)
    b=only(b for b in row.bindings if b.action==action)
    local_reads=filter(r->r.id in b.readers,observations)
    hasproperty(b,:duties) && return settle_effect_duties(row,b,local_reads)
    required=get(get(row.request,:layout,Dict()),"relations",())
    matching=!isnothing(producer) && any(p->isempty(required) || p.relations==required,
        (producer,producer.domains...))
    status=query_observation_status(local_reads,matching)
    return (;row.id,readers=b.readers,status)
end

function settle_query_batch!(agenda,frozen,contracts,before,after,event,groups,after_groups,boundary,feedback)
    frozen.before==event["before_ref"] && event["completion"]=="confirmed" &&
        frozen.context==relation_context(before) || error("Stale query prefix")
    ref=event["event_id"]
    answers=Dict{String,NamedTuple}()
    results=NamedTuple[]
    readers=Dict(r.id=>r for r in frozen.readers)
    attempts=Dict(row.id=>row for row in frozen.attempts)
    served=Dict{String,NamedTuple}()
    endpoint_evidence=same_command_endpoints(frozen,attempts,readers,event,boundary,feedback)
    side=Dict(e.request=>e for e in endpoint_evidence)
    slot_failures=Set{String}()
    sample_groups=Dict{Int,Any}()
    for p in frozen.proposals
        p.served || continue
        c=only(c for c in contracts if c.question==p.question)
        c.action==p.action==event["action"] && c.reason=="probe_blocked_query" &&
            last(c.subject).requests==p.requests && last(c.subject).readers==p.readers ||
            error("Blocked-query observation changed after dispatch")
        observations=map(p.readers) do id
            reader=readers[id]
            reader.action==p.action && response_digest((;frozen.before,p.action,reader.probe))==id ||
                error("Stale probe binding")
            result=if reader.probe.kind=="slot_route"
                read_slot_route(reader.probe,before,after,after_groups,boundary)
            elseif reader.probe.kind in ("quantity_samples","pigment","selection")
                read_effect_probe(reader.probe,before,after,groups,after_groups,boundary,sample_groups)
            elseif reader.probe.kind=="endpoint"
                trials=get(something(get(something(feedback,(;)),:feedback,nothing),(;)),:transition_checks,())
                checks=Dict(q.query_ref=>q for t in trials for q in get(t,:queries,()) if hasproperty(q,:query_ref))
                read_query_endpoint(reader.probe,checks,frozen.before,ref,boundary)
            else
                read_query_probe(reader.probe,last(before.frames),last(after.frames),groups,after_groups,boundary)
            end
            reader.probe.kind=="slot_route" && "route" in result.excluded && push!(slot_failures,id)
            (;id,result...)
        end
        producer=boundary.history==:continuous && !isnothing(feedback) ? feedback.producer : nothing
        outcomes=[query_request_outcome(attempts[id],p.action,observations,producer) for id in p.requests]
        for outcome in outcomes
            haskey(served,outcome.id) && error("One query consumed twice")
            served[outcome.id]=outcome
        end
        status=if any(o->hasproperty(o,:complete),outcomes)
            incomplete=any(o->o.status in (:unresolved,:partial),outcomes)
            informative=any(o->o.status!=:unresolved,outcomes)
            summary=query_observation_status(observations,false)
            incomplete ? (informative ? :partial : :unresolved) : summary==:unresolved ? :observed : summary
        else
            query_observation_status(observations,any(o->o.status==:producer_observed,outcomes))
        end
        answer=(;p.question,p.requests,observations,outcomes,status,event=ref)
        push!(results,answer)
        answers[p.question]=answer
    end
    for c in contracts
        c.reason=="probe_blocked_query" && !haskey(answers,c.question) && error("Missing blocked-query answer")
    end
    for row in frozen.attempts
        prior=get(agenda.query_heads,row.id,nothing)
        if !isnothing(prior) && prior.event==ref
            prior.before==row.before && prior.version==row.version || error("Conflicting repeated query")
            continue
        end
        row.before==frozen.before && semantic_hash(row.request)==row.id &&
            (isnothing(prior) ? row.attempt==1 && isnothing(row.previous) :
                prior.before==row.previous && prior.attempt+1==row.attempt) ||
            error("Lost blocked-query predecessor")
        outcome=get(served,row.id,nothing)
        answered=!isnothing(outcome) && get(outcome,:complete,outcome.status in (:separated,:neither))
        tested=isnothing(prior) ? Set{String}() : prior.tested
        resolved=isnothing(prior) ? Dict{String,String}() : get(prior,:resolved,Dict{String,String}())
        effect_answers=isnothing(prior) ? Dict{String,NamedTuple}() : get(prior,:effect_answers,Dict{String,NamedTuple}())
        tried=isnothing(prior) ? Dict{String,String}() : get(prior,:tried,Dict{String,String}())
        pending_since=answered ? nothing : row.pending_since
        if !isnothing(outcome) && boundary.history==:continuous
            binding=only(b for b in row.bindings if b.action==event["action"])
            if hasproperty(outcome,:checks)
                for c in outcome.checks
                    t=binding.duties[c.duty]
                    tried[t.attempt]=ref
                    if c.verdict!=:unread
                        resolved[t.key]=ref
                        effect_answers[t.key]=confirmed_effect_answer(t.key,ref,c)
                    end
                end
                answered || (pending_since=something(row.pending_since,row.before))
            else
                push!(tested,query_trial_key(frozen.context,binding,readers))
            end
        end
        slot_refuted=!isnothing(outcome) && any(id->id in slot_failures,outcome.readers)
        slot_refuted && retire_slot_route!(agenda,row.request.proof,ref)
        head=(;row.before,row.attempt,row.version,row.reason,event=ref,
            row.consumers,level=row.request.level,pending_since,tested,slot_refuted,resolved,tried,effect_answers)
        # The missing producer remains open. Retain only this receipt's
        # measurement, never an older answer after another intervention.
        if haskey(side,row.id)
            isnothing(outcome) || error("Endpoint observation double counted as service")
            head=merge(head,(endpoint_answer=side[row.id],))
        end
        agenda.query_heads[row.id]=head
    end
    boundary.history==:continuous || empty!(agenda.query_heads)
    return (;answers,results,endpoint_evidence)
end
