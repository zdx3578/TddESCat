function open_condition_slot(knowledge,id)
    index=findfirst(m->m.rule.id==id,knowledge.active)
    isnothing(index) || return (knowledge.active,index)
    key=findfirst(m->m.rule.id==id,knowledge.observed_conditions)
    return isnothing(key) ? nothing : (knowledge.observed_conditions,key)
end

function open_condition_domain(model)
    guard=model.condition
    return (;version=active_id(model),meaning=mechanism_digest(model),
        support=sort!(unique([guard.support;reduce(vcat,values(guard.local_support);init=String[])])),
        counterexamples=sort!(copy(model.counterexamples)),unknown=sort!(copy(model.unknown)),guard.feasible)
end

function repair_open_effect_condition!(store,knowledge,duty,event,limits;advance,optimize,continuation=nothing)
    gains=NamedTuple[]
    for q in duty.queries
        isnothing(continuation) || continue
        cause=effect_qualification_withdrawal(knowledge.query_feedback,q.definition,q.qualification)
        cause==event || error("A necessary open-output counterexample lost its original withdrawal")
        prior=duty.prior[q.query_ref]
        if isnothing(prior) || prior.status!=:refuted
            push!(gains,(;q.query_ref,q.definition,q.qualification,prior,
                after=(status=:refuted,event=cause),consumer="frozen_effect_queries"))
        end
    end
    slot=open_condition_slot(knowledge,duty.rule.id)
    isnothing(slot) && error("The refuted open effect has no condition owner")
    table,key=slot
    source=findfirst(t->t.sample.event_id==event,knowledge.trials)
    isnothing(source) && error("The open effect has no original confirmed intervention in its condition corpus")
    current=table[key]
    original=knowledge.trials[source]
    function request(status,missing)
        queries=[q.query_ref for q in duty.queries]
        id=semantic_hash(["open-effect-revision",duty.rule.id,duty.parent,event,queries])
        return (;id,rule=duty.rule.id,parent=duty.parent,event,before=original.sample.before_id,
            domain=knowledge.trial_scope,action=original.action,queries,missing,status,window=:final)
    end
    if isnothing(continuation) && any(isnothing,duty.fragments)
        missing=findall(isnothing,duty.fragments)
        return (;parent=duty.parent,rule=duty.rule.id,event,queries=duty.queries,status="awaiting_joint_binding",gains,
            missing,original_domain=duty.domain,branches=NamedTuple[],next_query=request("awaiting_joint_binding",missing))
    end
    knowledge.trials[source].assessments[duty.rule]=JointTrialAssessment(disproven,effect_role.(duty.fragments),
        any(isnothing,duty.fragments) ? nothing : measured_scope(duty.fragments))
    branches=NamedTuple[]
    certificate=(;store,branches,support_count=Ref(0),event,queries=getproperty.(duty.queries,:query_ref))
    while true
        empty!(branches)
        current=optimize(()->fit_joint_condition(duty.rule,knowledge.trials,limits;
            frontier=current.condition.frontier,knowledge,certificate))
        event in current.counterexamples || error("An open-output condition did not retain the original counterexample")
        table[key]=current
        current.condition.complete && break
        current.condition.visited>0 && !isnothing(current.condition.frontier) ||
            error("Necessary open-output fitting did not advance its original condition domain")
        advance()
    end
    status=iszero(certificate.support_count[]) ? "awaiting_supporting_response" : "finite_scope_evaluated"
    result=(;parent=duty.parent,rule=duty.rule.id,event,queries=duty.queries,status,branches,gains,original_domain=duty.domain,domain=open_condition_domain(current),
        counterexamples=sort!(copy(current.counterexamples)),replacement=active_id(current),meaning=mechanism_meaning(current))
    return status=="awaiting_supporting_response" ? merge(result,(next_query=request(status,Int[]),)) : result
end

function watch_open_repair!(knowledge,r)
    group=("public-intervention",r.domain)
    watch=(kind=:range,space=group,pattern=(r.action["id"],))
    register_consumer!(knowledge.dependencies,r.id,(kind=:open_repair,request=r.id);
        reads=[r.event,r.before,r.rule,r.parent,r.queries...],watches=[watch])
end

function install_open_repair!(knowledge,duty,report)
    request=get(report,:next_query,nothing)
    isnothing(request) && return
    prior=get(knowledge.open_repairs,request.id,nothing)
    attempts=isnothing(prior) ? Dict{String,String}() : prior.attempts
    knowledge.open_repairs[request.id]=(;request,duty,attempts)
    watch_open_repair!(knowledge,request)
end

function freeze_open_repair_ports(rule,fragments)
    return map(eachindex(fragments)) do i
        part=fragments[i]
        numeric=part.family in (:count,:measurement) ? numeric_read_contract(rule.effects[i],part;value_only=true) : nothing
        (;port=i,channel=scope_key(part),operand=program_input(part),expected=part.expected,numeric,
            expected_rows=get(part,:expected_rows,nothing),complete=get(part,:output_complete,true),
            expression=get(part,:expression,nothing),reads=get(part,:reads,String[]))
    end
end

"""A suspended fit can ask for a new joint response even when its old guard abstains."""
function open_repair_offers(knowledge,decision,obs,history,meters,before)
    offers=NamedTuple[]
    frame=last(obs.frames)
    groups=decision.groups
    enclosure=enclosure_pairs(groups)
    group=("public-intervention",trial_domain(obs))
    updates=[(kind=:range,space=group,values=(a,)) for a in obs.available_actions]
    eligible=Set(h.id for h in affected_by(knowledge.dependencies;updates) if h.origin.kind==:open_repair)
    for (id,owner) in sort!(collect(knowledge.open_repairs);by=first)
        r=owner.request
        rule=owner.duty.rule
        actions=[row.action for row in decision.ranked if row.action["id"]==rule.action_id]
        rule.action_id in obs.available_actions && r.action ∉ actions && push!(actions,r.action)
        offered=false
        if id in eligible
            for action in actions
                binding=evaluate_joint_rule(rule,frame,groups,enclosure,action;meters,relative_transfer=true,
                    history,before_ref=before)
                binding.truth==proven && !any(isnothing,binding.fragments) || continue
                isnothing(plan_channels(binding.fragments)) && continue
                ports=freeze_open_repair_ports(rule,binding.fragments)
                # The binding already contains all numeric, historical and relational output values.
                # Source event names alone do not make the same input another experiment.
                visible=[Base.structdiff(p,(;reads=nothing)) for p in ports]
                scope=semantic_hash([id,action_key(action),frame_key(frame),parse_json(JSON.json(visible))])
                haskey(owner.attempts,scope) && continue
                slot=open_condition_slot(knowledge,rule.id)
                prior=isnothing(slot) ? nothing : open_repair_consumer(first(slot)[last(slot)],frame,groups,
                    action,history,meters,before)
                observation=(;request=r,before,action,scope,ports,prior)
                push!(offers,(;request=r,action,observation,fragments=binding.fragments))
                offered=true
            end
        end
        offered || push!(offers,(;request=r,action=r.action,observation=nothing,fragments=nothing))
    end
    return offers
end

function open_repair_consumer(model,frame,groups,action,history,meters,before;transients=nothing)
    result=candidate_evaluation(model,frame,groups,enclosure_pairs(groups),action,history;
        source=before,meters,transients,components=color_components(frame))
    return (;version=active_id(model),meaning=mechanism_digest(model),model.condition.feasible,
        truth=result.truth,reason=result.reason)
end

function read_open_repair(knowledge,contract,fragments,event,effects,after,groups,boundary)
    probe=contract.repair_probe
    owner=knowledge.open_repairs[probe.request.id]
    owner.request==probe.request && probe.before==contract.before_ref==event["before_ref"] &&
        probe.action==contract.action==event["action"] || error("Open repair observation lost its original owner")
    rule=owner.duty.rule
    freeze_open_repair_ports(rule,fragments)==probe.ports || error("Open repair ports changed after dispatch")
    measured=measure_joint((;model=rule,fragments),after;effects,groups,boundary)
    outputs=[(;p.port,p.channel,actual=get(measured.actual,p.channel,nothing),status=measured.assessments[p.channel]) for p in probe.ports]
    truth=joint_query_truth(measured.assessments)
    return (;question=contract.question,request=probe.request.id,origin=probe.request.event,
        event=event["event_id"],before=probe.before,scope=probe.scope,prior=probe.prior,truth,outputs)
end
