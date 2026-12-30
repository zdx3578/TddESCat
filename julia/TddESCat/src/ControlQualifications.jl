visual_control_value(value) =
    isnothing(value) ? nothing : (;value.width,value.height,mask=string(value.mask),value.pigment)

function control_use_context(obs,state_history=nothing)
    cell=qualified_history_read(state_history)
    history=isnothing(cell) ? nothing : (;cell.definition,cell.value)
    return (;obs.game_id,obs.guid,scene=relation_context(obs),previous=action_key(obs.action),history)
end

include("ControlRiskAdmission.jl")

function active_control_grant(index,scope;cutoff=nothing)
    live_owner=LIVE_AUTHORITY[]
    if !isnothing(live_owner)
        limit=live_owner.next_sequence-1
        cutoff=min(something(cutoff,limit),limit)
    end
    entry=get(index.owners,scope,nothing)
    isnothing(entry) && return nothing
    r=entry.origin
    r.kind==:control_qualification && isnothing(r.withdrawal) && !isnothing(r.grant) &&
        scope ∉ index.invalid || return nothing
    # Check the sealed proof again on every ranking and dispatch. A missing
    # dependency posting or reader after restore cannot confer permission.
    g=r.grant
    (g.id in index.invalid || !(g.sequence isa Int) || g.sequence<=0 ||
        !isnothing(cutoff) && g.sequence>cutoff) && return nothing
    e=get(r,:authorization,nothing)
    !isnothing(e) && g.scope==scope==e.scope && g.event==e.event && e.status==:supported &&
        g.group==e.group && all(control_risk_ref,(g.event,g.before,g.response,g.group)) &&
        e.source_outside && !isempty(e.proof_paths) && g.proof==response_digest(e) &&
        g.id==response_digest(Base.structdiff(g,(id=nothing,))) &&
        r.proof_paths==[p.reads for p in e.proof_paths] || return nothing
    if hasproperty(r,:risk_plan) || haskey(index.owners,CONTROL_RISK_PLAN)
        risk=control_empirical_test(index,scope;cutoff)
        if hasproperty(r,:risk_plan) || risk.status!==:undeclared
            risk.numerical && get(r,:risk_plan,nothing)==risk.plan &&
                control_risk_key(scope) in r.required_reads || return nothing
        end
    end
    function live(ref)
        scope in get(index.readers,ref,()) || return false
        startswith(ref,"action-object-read/") || return true
        reader=get(index.owners,ref,nothing)
        isnothing(reader) && return false
        obj=reader.origin
        return obj.kind==:action_object_interpretation_read && obj.event==g.event &&
            obj.response_blob==g.response && obj.result=="supported" && !hasproperty(obj,:withdrawn_at) &&
            ref=="action-object-read/"*semantic_hash([obj.event,obj.question,obj.unit,obj.version]) &&
            obj.version in reader.reads && isdisjoint(reader.reads,index.invalid) &&
            all(source->ref in get(index.readers,source,()),reader.reads)
    end
    return dependency_proof_status(index,scope,entry,live)==:preserved ? g : nothing
end

function control_refutation(index,use)
    (isnothing(index) || isnothing(use)) && return nothing
    entry=get(index.owners,use.scope,nothing)
    isnothing(entry) && return nothing
    origin=entry.origin
    origin.kind==:control_qualification && !isnothing(origin.withdrawal) || return nothing
    return (;use.scope,refutation=origin.withdrawal)
end

function proposed_control_use(index,definition,training)
    isempty(training) && return nothing
    scope=response_digest(definition)
    grant=active_control_grant(index,scope)
    # A lost proof is not an unqualified first visit. Keep the old grant
    # quarantined until its original owner supplies a complete live path.
    entry=get(index.owners,scope,nothing)
    if !isnothing(entry) && isnothing(grant)
        r=entry.origin
        get(r,:kind,nothing)==:control_qualification && !isnothing(r.grant) &&
            isnothing(r.withdrawal) && return nothing
    end
    return (;scope,definition,training=sort!(unique(String[training...])),grant)
end

function spatial_control_use(index,model,proposal,field,obs)
    isnothing(proposal) && return nothing
    observes_visual_frontier(proposal) && return nothing
    destination=get(proposal,:destination,nothing)
    # A contact that predicts progress needs its own public goal receipt.
    (isnothing(destination) || get(proposal,:executes_contact,false) || hasproperty(proposal,:survey) ||
        hasproperty(proposal,:region_probe) || length(model.role_reads)<2) && return nothing
    start=spatial_binding(last(obs.frames),model)
    start isa NamedTuple && start.point==proposal.role && proposal.id in obs.available_actions || return nothing
    orientation=get(get(proposal,:pose,(;)),:after,nothing)
    start.point==destination && (isnothing(orientation) || orientation==start.orientation) && return nothing
    expected=get(proposal,:expected,nothing)
    !isnothing(expected) && (isnothing(field) || isnothing(visual_value(last(obs.frames),field))) && return nothing
    signal=isnothing(expected) ? nothing : (;field,expected=visual_control_value(expected))
    target=(;binding=start,role=copy(model.role),orientations=copy(model.orientations),destination,orientation,signal)
    definition=(owner=:spatial,context=control_use_context(obs),action=Dict("id"=>proposal.id),target,ports=())
    return proposed_control_use(index,definition,[model.role_reads;proposal.reads])
end

control_goal_operation(op)=op in ("apply_public_goal_producer","regress_public_goal","regress_public_endpoint","observe_goal_preimage")

function projected_goal_use_matches(item,successor)
    if hasproperty(successor,:branches)
        choices=get(item,:projected_choices,())
        length(choices)==length(successor.branches) || return false
        return all(zip(choices,successor.branches)) do (choice,branch)
            choice.contract.rule==branch.rule && choice.contract.mechanism==branch.mechanism &&
                projected_goal_use_matches((;projection_contract=choice.contract),branch.successor)
        end
    end
    projection=get(item,:projection_contract,nothing)
    return projection_allowed(projection;require_actions=true) &&
        size(projection.frame)==successor.shape && frame_key(projection.frame)==successor.frame &&
        projection.coverage.next_actions==successor.actions && successor.next_action["id"] in successor.actions
end

"""Each live binding must cover one class of head edges. A split root may
repeat an edge, but neither copies nor hidden identities get another vote."""
function bound_goal_successors(head,bindings)
    isempty(bindings) && return nothing
    covered=BitSet()
    successors=NamedTuple[]
    visible=Dict{Tuple,NamedTuple}()
    for binding in bindings
        matches=findall(row->row.binding==binding,head)
        isempty(matches) && return nothing
        isdisjoint(covered,matches) || return nothing
        step=head[first(matches)].successor
        all(i->head[i].successor==step,matches) || return nothing
        label=(step.frame,step.shape,Tuple(step.actions),step.level)
        get!(visible,label,step)==step || return nothing
        union!(covered,matches)
        push!(successors,step)
    end
    return length(covered)==length(head) ? successors : nothing
end

function goal_control_use(index,offer,obs;state_history=nothing,typed_observations=(),context=nothing,preparations=nothing,
        history=())
    note=offer.note
    op=note["operation"]
    g=get(note,"goal",nothing)
    control_goal_operation(op) && g isa AbstractDict && get(g,"relation",nothing)=="public_advancement" &&
        isempty(get(note,"counterexamples",())) || return nothing
    action=offer.item.action
    action["id"] in obs.available_actions || return nothing
    preparation=g["preparation"]
    if get(preparation,:quantifier,nothing)==:probability
        witness=get(note,"preparation_query",nothing)
        !isnothing(witness) && op=="regress_public_goal" && witness.control &&
            witness.query==preparation && g["definition"] ∉ index.invalid &&
            preparation.risk.parent ∉ index.invalid && isdisjoint(note["event_reads"],index.invalid) &&
            issubset(witness.reads,note["event_reads"]) && supported_goal_risk(witness.preimage.answer,
                get(witness.preimage,:distribution,nothing);invalid=index.invalid) || return nothing
    end
    read_preparation()=public_preparation_truth(preparation,obs;state_history,typed_observations,history,outcome=g["goal_action"])
    binding=preparation.kind==:admissible_contact ? contact_control_binding(offer,obs) : nothing
    ready=if preparation.kind==:admissible_contact
        (isnothing(binding) || !isdisjoint(binding.reads,index.invalid)) && return nothing
        binding.row.settled ? proven : disproven
    else
        isnothing(preparations) ? read_preparation() : get!(read_preparation,preparations,
            response_digest((preparation,guard_command(g["goal_action"]["id"]))))
    end
    training=String[note["event_reads"]...]
    target=(;goal=g["definition"],operation=op,preparation,goal_action=g["goal_action"])
    if !isnothing(binding)
        target=merge(target,(contact_boundary=binding.version,))
        append!(training,binding.reads)
    end
    function qualify(definition)
        use=proposed_control_use(index,definition,training)
        (isnothing(binding) || isnothing(use)) && return use
        return merge(use,(contact_binding=binding,))
    end
    # A common plan declares the disjunction of its visible branches.
    # Bind every required port now, but only judge those for the public
    # successor actually observed. Other outcomes are not counterexamples.
    if haskey(note,"goal_plan") && hasproperty(offer.item,:projected_choices)
        op=="regress_public_goal" && ready==disproven || return nothing
        branches=NamedTuple[]
        ports=NamedTuple[]
        head=filter(s->s["rank"]==note["goal_plan"].rank,note["steps"])
        all(s->s["action"]==action_key(action) && s["successor"].level==obs.levels_completed,head) || return nothing
        inputs=[(;binding=(s["rule"],s["expected"],s["successor"].frame,s["successor"].shape,s["successor"].actions),
            successor=s["successor"]) for s in head]
        choices=offer.item.projected_choices
        bindings=[(r.contract.rule,r.choice.expected,frame_key(r.contract.frame),size(r.contract.frame),
            r.contract.coverage.next_actions) for r in choices]
        successors=bound_goal_successors(inputs,bindings)
        isnothing(successors) && return nothing
        for (row,successor) in zip(choices,successors)
            choice,projection=row.choice,row.contract
            queries=required_effect_queries(choice,eachindex(choice.fragments),action)
            length(queries)==length(choice.fragments) && !isempty(queries) &&
                all(q->q.holds===true && q.guard=="proven" && q.window==:final,queries) || return nothing
            projected_goal_use_matches((;projection_contract=projection),successor) || return nothing
            append!(training,[projection.training;projection.reads;projection.coverage.reads])
            start=length(ports)+1
            for q in queries
                append!(training,q.reads)
                push!(ports,(;kind=:effect,q.port,q.definition,q.definition_version,q.semantic_digest,q.channel,q.qualification,
                    q.operand,q.value))
            end
            push!(branches,(;projection.rule,projection.mechanism,successor,indices=collect(start:length(ports))))
        end
        isempty(branches) && return nothing
        target=merge(target,(;successor=(;branches)))
        definition=(owner=:public_goal,context=isnothing(context) ? control_use_context(obs,state_history) : context,action,target,ports)
        return qualify(definition)
    end
    ports=if op=="apply_public_goal_producer"
        ready==proven && action==g["goal_action"] || return nothing
        ()
    elseif ready!=disproven
        return nothing
    elseif op=="regress_public_endpoint"
        rows=NamedTuple[]
        for t in note["endpoint_queries"]
            forecast=response_digest(t.expected)
            append!(rows,[(;kind=:endpoint,t.key,t.version,t.signature,forecast,operand) for operand in t.required_ports])
        end
        rows
    else
        chosen=get(offer.item,:chosen,nothing)
        isnothing(chosen) && return nothing
        queries=required_effect_queries(chosen,eachindex(chosen.fragments),action)
        for q in queries
            append!(training,q.reads)
        end
        [(;kind=:effect,q.port,q.definition,q.definition_version,q.semantic_digest,q.channel,q.qualification,
            q.operand,q.value) for q in queries if q.holds===true && q.guard=="proven" && q.window==:final]
    end
    if op in ("regress_public_goal","observe_goal_preimage")
        length(ports)==length(offer.item.chosen.fragments) && !isempty(ports) || return nothing
    elseif op=="regress_public_endpoint"
        isempty(ports) && return nothing
    end
    if haskey(note,"goal_plan")
        step=first(note["steps"])
        successor=step["successor"]
        haskey(step,"rank") && any(s->s["rank"]==step["rank"] &&
            (s["rule"]!=step["rule"] || s["expected"]!=step["expected"] || s["successor"]!=successor),
            note["steps"]) && return nothing
        op=="regress_public_goal" && step["action"]==action_key(action) && successor.level==obs.levels_completed &&
            projected_goal_use_matches(offer.item,successor) || return nothing
        projection=offer.item.projection_contract
        append!(training,[projection.training;projection.reads;projection.coverage.reads])
        target=merge(target,(;successor))
    end
    definition=(owner=:public_goal,context=isnothing(context) ? control_use_context(obs,state_history) : context,action,target,ports)
    return qualify(definition)
end

function control_use_summary(use)
    grant=use.grant
    return (;use.scope,mode=isnothing(grant) ? :validate : :adopt,grant=isnothing(grant) ? nothing : grant.id)
end

function freeze_control_use(use,choice,item,before_ref,cutoff,relation_task;strict=true)
    isnothing(use) && return nothing
    definition=use.definition
    definition.owner==choice.source && definition.action==choice.action==item.action &&
        use.scope==response_digest(definition) && choice.control==!isnothing(use.grant) ||
        error("Control qualification changed its original use")
    if !contact_control_current(use,before_ref)
        strict && error("Contact control changed its original boundary")
        return nothing
    end
    if hasproperty(definition.target,:successor) && !projected_goal_use_matches(item,definition.target.successor)
        strict && error("Goal control changed the frozen public successor")
        return nothing
    end
    ports=map(definition.ports) do p
        if p.kind==:endpoint
            rows=[q for t in get(something(relation_task,(;)),:transitions,())
                if (t.key,t.version,t.signature)==(p.key,p.version,p.signature) && response_digest(t.expected)==p.forecast
                for q in get(t,:query_refs,()) if q.operand==p.operand && q.window==:final && q.before_ref==before_ref]
        else
            rows=[q for f in get(item,:forecasts,()) for q in f.claims if q.before_ref==before_ref && q.action==item.action &&
                q.window==:final && q.guard=="proven" && q.holds===true &&
                all(k->k==:kind || getproperty(q,k)==getproperty(p,k),keys(p))]
        end
        refs=unique(String[q.query_ref for q in rows])
        return (kind=p.kind,query=length(refs)==1 ? only(refs) : nothing)
    end
    bound=(;use...,choice.question,before_ref,cutoff,ports=collect(ports))
    if strict
        complete_control_bindings(bound) || error("Incomplete control bindings")
        !isnothing(use.grant) && use.grant.sequence>cutoff && error("Future control qualification")
    end
    return bound
end

function control_observation_forecasts(item,offers)
    forecasts=collect(NamedTuple,get(item,:forecasts,()))
    isempty(offers) && return merge(item,(;forecasts))
    known=Set(q.query_ref for f in forecasts for q in f.claims)
    for offer in offers
        ports=filter(p->p.kind==:effect,collect(offer.use.definition.ports))
        isempty(ports) && continue
        for forecast in get(something(offer.item,(;)),:forecasts,())
            any(q->any(p->all(k->k==:kind || get(q,k,nothing)==getproperty(p,k),keys(p)),ports),forecast.claims) || continue
            refs=[q.query_ref for q in forecast.claims]
            any(in(known),refs) && continue
            all(q->q.action==item.action,forecast.claims) || continue
            push!(forecasts,forecast)
            union!(known,refs)
        end
    end
    return merge(item,(;forecasts))
end

function freeze_control_uses(offers,item,before_ref,cutoff,relation_task)
    uses=Dict{String,NamedTuple}()
    gaps=NamedTuple[]
    for offer in offers
        p=offer.proposal
        primary=offer.participation==:dispatch
        use=freeze_control_use(offer.use,p,item,before_ref,cutoff,relation_task;strict=primary)
        visible=!isnothing(use)
        missing=visible && !complete_control_bindings(use)
        reason=if isnothing(NativeActionCategory.CHANNEL[])
            isnothing(LIVE_AUTHORITY[]) || error("Live dispatch lost the control preflight owner")
            if primary && (!visible || missing)
                :lost_dispatch
            else
                !visible ? :successor_unbound : missing ? :missing_required_port : nothing
            end
        else
            control_rule(5,visible,missing,primary)
        end
        reason===:lost_dispatch && error("Dispatch lost a required control binding after arbitration")
        if !isnothing(reason)
            push!(gaps,(;p.question,offer.use.scope,reason))
            continue
        end
        uses[p.question]=merge(use,(;offer.participation,origin=deepcopy(offer.origin)))
    end
    return (;uses,gaps)
end

function control_spatial_result(target,before,after)
    start=spatial_binding(last(before.frames),target.role,target.orientations)
    start==target.binding || error("Control use moved away from its original spatial input")
    boundary=receipt_query_boundary(before,after)
    boundary.reason==:continuous && all(==(boundary.before_size),boundary.sizes) ||
        return (;status=:unread,final=nothing,signal=nothing)
    poses=[spatial_binding(frame,target.role,target.orientations) for frame in after.frames]
    all(p->p isa NamedTuple,poses) || return (;status=:unread,final=nothing,signal=nothing)
    final=last(poses)
    spatial=final.point==target.destination && (isnothing(target.orientation) || final.orientation==target.orientation)
    signal=isnothing(target.signal) ? nothing : visual_control_value(visual_value(last(after.frames),target.signal.field))
    status= !spatial ? :refuted : isnothing(target.signal) ? :supported : isnothing(signal) ? :unread :
        signal==target.signal.expected ? :supported : :refuted
    if hasproperty(target,:meter_motion)
        r=metered_result(target.role,start.point,target.destination,target.meter_motion,before,after)
        status=isnothing(r) || length(after.frames)!=1 ? :unread : !r.complete ? :refuted : status
        return (;status,final,signal,meter_motion=r)
    end
    return (;status,final,signal)
end

function control_goal_result(target,before,after;state_history,typed_observations,contact_binding=nothing)
    boundary=receipt_query_boundary(before,after)
    if target.operation=="apply_public_goal_producer"
        readable=boundary.reason in (:continuous,:level_boundary)
        outcome=readable ? (after.state=="WIN" || after.levels_completed>before.levels_completed) : nothing
        return (;status=isnothing(outcome) ? :unread : outcome ? :supported : :refuted,advanced=outcome)
    end
    access=query_window(boundary,:final,-1;global_extent=true)
    truth=if !access.readable
        unknown_truth
    elseif hasproperty(target,:contact_boundary)
        contact_receipt_truth(contact_binding,after)
    else
        public_preparation_truth(target.preparation,after;state_history,typed_observations,
            history=boundary.history==:continuous ? (after.action["id"],) : (),outcome=target.goal_action)
    end
    if hasproperty(target,:successor)
        expected=target.successor
        if hasproperty(expected,:branches)
            selected=filter(expected.branches) do branch
                goal=branch.successor
                goal.frame==frame_key(last(after.frames)) && goal.shape==size(last(after.frames)) &&
                    goal.actions==sort(after.available_actions) && goal.level==after.levels_completed
            end
            if isempty(selected)
                status=boundary.reason in (:continuous,:level_boundary) ? :refuted : :unread
                return (;status,preparation=truth,successor=nothing,indices=Int[],next_action=nothing,prepares=false)
            end
            goals=unique([b.successor for b in selected])
            length(goals)==1 || return (;status=:unread,preparation=truth,successor=nothing,
                indices=Int[],next_action=nothing,prepares=false)
            step=only(goals)
            result=control_goal_result(merge(target,(;successor=step)),before,after;state_history,typed_observations,contact_binding)
            return merge(result,(;indices=sort!(unique!([i for b in selected for i in b.indices])),step.next_action,step.prepares))
        end
        boundary.reason in (:continuous,:level_boundary) ||
            return (;status=:unread,preparation=truth,successor=nothing)
        frame=last(after.frames)
        cell=isnothing(expected.history_version) ? nothing : qualified_history_read(state_history)
        history=isnothing(cell) ? nothing : (;cell.definition,cell.value,cell.reads,width=cell.scope.width,receipts=cell.scope.receipts)
        measured=(;frame=frame_key(frame),shape=size(frame),actions=sort(after.available_actions),
            level=after.levels_completed,after.state,history)
        matched=all(k->getproperty(measured,k)==getproperty(expected,k),(:frame,:shape,:actions,:level)) &&
            after.state=="NOT_FINISHED" && after.win_levels==before.win_levels
        needs_history=!isnothing(expected.history_version)
        refuted=!matched || needs_history && !isnothing(history) && planning_history_version(cell)!=expected.history_version ||
            expected.prepares && truth==disproven
        unread=needs_history && isnothing(history) || expected.prepares && truth!=proven
        if hasproperty(target,:contact_boundary)
            unread |= truth==unknown_truth
            refuted |= !expected.prepares && truth==proven
        end
        return (;status=refuted ? :refuted : unread ? :unread : :supported,preparation=truth,successor=measured)
    end
    return (;status=truth==proven ? :supported : truth==disproven ? :refuted : :unread,preparation=truth)
end

function control_port_results(ports,effects,endpoints,event;strict_joint_receipt=true)
    isempty(ports) && return NamedTuple[]
    if !strict_joint_receipt
        return map(ports) do p
            candidates=p.kind==:effect ? effects : Iterators.flatten(get(t,:queries,()) for t in endpoints)
            for row in candidates
                isnothing(p.query) && break
                get(row,:query_ref,nothing)==p.query && get(row,:observable,false) &&
                    get(row,:independent,false) && readable_control_port(row,p.kind) || continue
                return (;p.query,status=row.status in (:supported,:established) ? :supported : :refuted)
            end
            return (;p.query,status=:unread)
        end
    end
    jointly_required = count(p->p.kind==:effect,ports)>1
    readings=Dict{Tuple{Symbol,String},Set{Symbol}}()
    for (kind,candidates) in ((:effect,effects),(:endpoint,Iterators.flatten(get(t,:queries,()) for t in endpoints)))
        required=Set(p.query for p in ports if p.kind==kind && !isnothing(p.query))
        isempty(required) && continue
        for row in candidates
            ref=get(row,:query_ref,nothing)
            ref in required && get(row,:event,nothing)==event && get(row,:observable,false) &&
                get(row,:independent,false) && readable_control_port(row,kind) || continue
            status=row.status in (:supported,:established) ? :supported : :refuted
            if jointly_required && kind==:effect
                joint=get(row,:joint_status,:unresolved)
                status=status==:refuted || joint==:refuted ? :refuted :
                    joint==:established ? :supported : :unread
            end
            push!(get!(Set{Symbol},readings,(kind,ref)),status)
        end
    end
    return map(ports) do p
        statuses=get(readings,(p.kind,p.query),())
        return (;p.query,status=length(statuses)==1 ? only(statuses) : :unread)
    end
end

function readable_control_port(row,kind)
    return kind==:effect ? row.applicability==:applicable && row.status in (:supported,:refuted) :
        row.agreement in (:established,:refuted) && row.status in (:established,:refuted)
end

function withdraw_control_use!(index,scope,question,grant,evidence;changes,aliases=nothing)
    withdrawal=(;event=evidence.event,grant=grant.id,evidence=response_digest(evidence))
    entry=index.owners[scope]
    # Keep the original authorization for audit. No path may continue to
    # support an explicitly refuted use or any pending plans that depend on it.
    owner=merge(Base.structdiff(entry.origin,(proof_paths=nothing,required_reads=nothing,)),(;grant,withdrawal))
    # A later use may have a different representative and different aliases.
    # Keep the original audience for replay of the issuing receipt.
    audience=(;representative=question,aliases=isnothing(aliases) ? nothing : copy(aliases))
    owner=merge(owner,(;withdrawal_audience=audience))
    register_consumer!(index,scope,owner;
        reads=[entry.reads;evidence.event],watches=entry.watches)
    revalidate_consumers!(index;withdrawn=(scope,grant.id))
    record_learning_change!(changes,evidence.event,"control_qualification",question,scope,
        :qualified,:withdrawn,withdrawal)
    return withdrawal
end

include("ControlComponents.jl")

function evaluate_control_use(use,before,after,event,prior_sequence,confirmation_groups;
                              effects=(),endpoints=(),before_history=nothing,state_history=nothing,
                              typed_observations=(),role_bindings=nothing,strict_joint_receipt=true)
    d=use.definition
    ref=event["event_id"]
    use.before_ref==event["before_ref"] && use.cutoff==prior_sequence<event["sequence"] &&
        d.action==event["action"]==after.action && use.scope==response_digest(d) && contact_control_current(use,use.before_ref) &&
        d.context==control_input_context(d,before,isnothing(d.context.history) ? nothing : before_history) &&
        event["completion"]=="confirmed" || error("Control qualification requires the original confirmed dispatch")
    result=if d.owner==:spatial
        control_spatial_result(d.target,before,after)
    elseif d.owner==:relation
        answer=role_bindings[use.question]
        answer.event==ref || error("Role control received a different intervention")
        role_control_result(d.target,answer)
    else
        control_goal_result(d.target,before,after;state_history,typed_observations,
            contact_binding=get(use,:contact_binding,nothing))
    end
    ports=if hasproperty(get(d.target,:successor,nothing),:branches)
        readings=NamedTuple[]
        for branch in d.target.successor.branches
            issubset(branch.indices,result.indices) || continue
            append!(readings,control_port_results(use.ports[branch.indices],effects,endpoints,ref;strict_joint_receipt))
        end
        readings
    else
        control_port_results(use.ports,effects,endpoints,ref;strict_joint_receipt)
    end
    statuses=[result.status;[p.status for p in ports]]
    status=:refuted in statuses ? :refuted : all(==(:supported),statuses) ? :supported : :unread
    origin=confirmation_group(confirmation_groups,ref)
    source_outside=outside_confirmation_sources(confirmation_groups,ref,use.training)
    return (;event=ref,use.scope,use.question,result,ports,status,group=origin,source_outside)
end

function control_grant_record(use,evidence,event)
    material=(;scope=use.scope,event=evidence.event,before=use.before_ref,sequence=event["sequence"],group=evidence.group,
        response=event["response_blob"],proof=response_digest(evidence))
    return (;material...,id=response_digest(material))
end

function control_evidence_decision(index,use,evidence,event,learn)
    entry=get(index.owners,use.scope,nothing)
    previous=isnothing(entry) ? nothing : entry.origin
    stored=isnothing(previous) ? nothing : previous.grant
    withdrawal=isnothing(previous) ? nothing : previous.withdrawal
    granted=isnothing(stored) ? nothing : stored.event
    lost=isnothing(withdrawal) ? nothing : withdrawal.event
    frozen=use.grant
    raw=get(event,"event_id",evidence.event)
    invalid=use.scope in index.invalid
    if !isnothing(previous)
        previous.kind===:control_qualification && !(isnothing(stored) && isnothing(withdrawal)) ||
            error("Malformed control owner")
    end
    if isnothing(NativeActionCategory.CHANNEL[])
        isnothing(LIVE_AUTHORITY[]) || error("Live control settlement lost the native owner")
        use.scope==evidence.scope && raw==evidence.event || error("Mismatched control evidence")
        if raw==granted
            isnothing(frozen) || error("Changed original grant")
            return 4
        elseif raw==lost
            frozen==stored || error("Changed original withdrawal")
            return isnothing(stored) ? 5 : 6
        end
        isnothing(frozen) || frozen==stored || error("Changed control grant")
        if learn && isnothing(previous) && !invalid && evidence.status==:supported &&
                evidence.source_outside && !isempty(evidence.proof_paths)
            return 1
        elseif learn && isnothing(previous) && evidence.status==:refuted
            return 2
        elseif learn && !isnothing(frozen) && evidence.status==:refuted && isnothing(withdrawal)
            return 3
        end
        return 0
    end
    grant_id(g)=isnothing(g) ? 0 : authority_id(response_digest(g))
    status=evidence.status==:supported ? 1 : evidence.status==:refuted ? -1 : 0
    row=(Int(learn),status,Int(evidence.source_outside),length(evidence.proof_paths),Int(invalid),
        authority_id(use.scope),authority_id(evidence.scope),authority_id(raw),authority_id(evidence.event),
        grant_id(stored),authority_id(granted),authority_id(lost),grant_id(frozen))
    answer=authority_request(13,(row,)).reply
    length(answer)==2 && answer[1]==13 && answer[2] in 0:6 || error("Invalid native control decision")
    answer[2]
end

function apply_control_evidence!(index,use,evidence,event;changes,learn,aliases=nothing,training=use.training)
    ref=evidence.event
    live=use.grant
    d=use.definition
    admitted=rejection=withdrawal=nothing
    decision=control_evidence_decision(index,use,evidence,event,learn)
    if decision==1
        risk=control_empirical_test(index,use.scope;cutoff=event["sequence"])
        if risk.status!==:undeclared
            risk.numerical && risk.latest==control_risk_event(use.scope,ref) ||
                return (;evidence...,use.grant,admitted,rejection,withdrawal)
        end
        admitted=control_grant_record(use,evidence,event)
        owner=(kind=:control_qualification,grant=admitted,withdrawal=nothing,authorization=deepcopy(evidence),
            proof_paths=[copy(p.reads) for p in evidence.proof_paths],
            scene=get(get(d,:context,(;)),:scene,nothing))
        isnothing(aliases) || (owner=merge(owner,(;representative=use.question,aliases=copy(aliases))))
        retained=retained_spatial_use(use)
        isnothing(retained) || (owner=merge(owner,(spatial_use=retained,)))
        reads=[admitted.id]
        if risk.numerical
            owner=merge(owner,(risk_plan=risk.plan,))
            push!(reads,control_risk_key(use.scope))
        end
        register_consumer!(index,use.scope,owner;reads,watches=spatial_control_watches(d,retained,ref))
        record_learning_change!(changes,ref,"control_qualification",use.question,use.scope,
            :unqualified,:qualified,admitted)
    elseif decision==2
        rejection=(;event=ref,evidence=response_digest(evidence))
        owner=(kind=:control_qualification,grant=nothing,withdrawal=rejection)
        isnothing(aliases) || (owner=merge(owner,(;representative=use.question,aliases=copy(aliases))))
        register_consumer!(index,use.scope,owner;reads=[ref;training])
    elseif decision==3
        withdrawal=withdraw_control_use!(index,use.scope,use.question,live,evidence;changes,aliases)
    end
    return (;evidence...,use.grant,admitted,rejection,withdrawal)
end

function settle_control_use!(index,use,before,after,event,prior_sequence,confirmation_groups;
                             learning_changes=nothing,learn=true,options...)
    isnothing(use) && return nothing
    primary=merge(use,(participation=:dispatch,))
    return settle_control_uses!(index,[primary],before,after,event,prior_sequence,confirmation_groups;
        learning_changes,learn,options...)[use.question]
end

# A role or phase reader is part of the frozen purpose. Recover its identity
# from the question, never from the set of answers that happened to arrive.
function control_object_requirement(c)
    probe=get(c,:role_binding_probe,nothing)
    joint=!isnothing(probe) && hasproperty(probe.premise,:joint)
    read=joint ? get(get(probe,:action_object,(;)),:read,nothing) : get(c,:action_object_read,nothing)
    if isnothing(read)
        return joint ? (;kind=:joint_role,missing=true) : nothing
    end
    return (;kind=joint ? :joint_role : :phase,missing=false,read.source,read.unit,read.version,
        read.scope,read.before_ref,read.action)
end

function freeze_control_object(c)
    hasproperty(c,:control_use) || return c
    requirement=control_object_requirement(c)
    return isnothing(requirement) ? c : merge(c,(control_use=merge(c.control_use,(;object_requirement=requirement)),))
end

function control_object_path(index,use,event,stability)
    r=get(use,:object_requirement,nothing)
    target=use.definition.target
    if hasproperty(target,:interpretation)
        (isnothing(r) || r.missing) && return nothing
        target.interpretation==(;r.unit,r.version) && r.scope==target.binding ||
            error("Control scope changed its object generation")
    end
    isnothing(r) && return String[]
    (r.missing || isnothing(stability)) && return nothing
    r.before_ref==use.before_ref==event["before_ref"] && r.action==event["action"] ||
        error("Control object changed its frozen prefix")
    rows=filter(row->row.question==use.question,stability.rows)
    length(rows)==1 || return nothing
    row=only(rows)
    row.event==event["event_id"] && row.source==r.source && row.version==r.version &&
        row.scope==r.scope && row.action==r.action || error("Detached control object interpretation")
    row.source_outside && row.result=="supported" && isempty(row.missing) || return nothing
    id="action-object-read/"*semantic_hash([row.event,use.question,r.unit,r.version])
    row.consumer==id || error("Wrong control object reader")
    hit=get(index.owners,id,nothing)
    (isnothing(hit) || id in index.invalid || r.version in index.invalid) && return nothing
    x=hit.origin
    x.kind==:action_object_interpretation_read && x.question==use.question && x.event==row.event &&
        x.response_blob==event["response_blob"] && x.version==r.version && x.unit==r.unit &&
        x.source==r.source && x.scope==r.scope && x.result=="supported" && !hasproperty(x,:withdrawn_at) &&
        r.version in hit.reads || error("Broken interpretation proof for control")
    return [r.version,id]
end

"""A complete source proof covers every alias under a single isolation rule."""
function control_source_paths(groups,ref,ordinary,replicas,boundaries,bases=ordinary)
    length(ordinary)==length(replicas)==length(boundaries)==length(bases)>0 ||
        throw(ArgumentError("Control proof has an incomplete audience"))
    candidates=NamedTuple[]
    for (mode,sources) in ((:ordinary,ordinary),(:replication,replicas))
        if mode==:replication
            all(k->!isnothing(k) && isnothing(confirmation_group(groups,k)),boundaries) || continue
            all(i->!isnothing(replicas[i]) && issubset(ordinary[i],bases[i]) &&
                sort([boundaries[i];replicas[i]])==bases[i],
                eachindex(ordinary)) || continue
        end
        all(s->!isnothing(s) && !isempty(s) && outside_confirmation_sources(groups,ref,s),sources) || continue
        push!(candidates,(;mode,sources))
    end
    return candidates
end

"""Build complete, independently checkable supports, never a union of partial proofs.

All aliases must pass the same source test before any can witness the use.
Only aliases with identical object obligations can replace one another.
A spatial RESET remains a dependency of the prefix, never a motion sample.
"""
function control_proof_paths(index,rows,event,groups,stability)
    ref=event["event_id"]
    use=first(rows).use
    grant=use.grant
    result=NamedTuple[]
    objects=[control_object_path(index,r.use,event,stability) for r in rows]
    any(isnothing,objects) && return result
    common=String[ref,use.before_ref,event["response_blob"]]
    for p in use.definition.ports
        push!(common,p.kind==:effect ? p.definition_version : p.version)
    end
    if !isnothing(grant)
        confirmation_group(groups,grant.event)==grant.group &&
            outside_confirmation_sources(groups,ref,(grant.event,)) || return result
        append!(common,(grant.event,grant.id))
    end
    if !isnothing(stability)
        for row in stability.rows
            any(r->r.use.question==row.question,rows) || continue
            row.event==ref && row.group==confirmation_group(groups,ref) ||
                error("Stale action-object evidence for control")
            row.source_outside && row.result=="supported" && isempty(row.missing) || return result
        end
    end
    if any(r->get(r.use,:object_requirement,nothing)!=get(use,:object_requirement,nothing),rows)
        append!(common,Iterators.flatten(objects))
    end
    ordinary=[r.use.training for r in rows]
    bases=[get(r.use,:replication_basis,r.use.training) for r in rows]
    replicas=[replicated_motion_sources(r.use) for r in rows]
    boundaries=[isnothing(replicas[i]) ? nothing : r.use.replication.boundary for (i,r) in enumerate(rows)]
    for (;mode,sources) in control_source_paths(groups,ref,ordinary,replicas,boundaries,bases)
        mode==:replication || !hasproperty(use.definition.target,:meter_motion) || continue
        for (i,r) in enumerate(rows)
            u=r.use
            replication=mode==:replication ? response_digest(u.replication) : nothing
            # Keep the complete original prefix even when only ordinary pairs
            # contribute to source independence. Confirmations have one origin.
            training=mode==:ordinary ? ordinary[i] : bases[i]
            reads=String[common;training;objects[i];confirmation_group(groups,ref)]
            append!(reads,(confirmation_group(groups,k) for k in sources[i]))
            isnothing(replication) || push!(reads,replication)
            sort!(unique!(reads))
            # Revocation after dispatch must not rewrite a frozen adoption.
            # Replaying the issuing event also must not re-grant it.
            isnothing(grant) && !r.replay && !isdisjoint(reads,index.invalid) && continue
            push!(result,(;mode,u.question,sources=sort!(collect(String,sources[i])),replication,reads))
        end
    end
    return result
end

function settle_control_uses!(index,uses,before,after,event,prior_sequence,groups;
                              learning_changes=nothing,learn=true,stability=nothing,options...)
    uses=sort!(collect(uses);by=u->u.question)
    allunique(u.question for u in uses) || error("A frozen question has multiple formal control uses")
    scopes=Dict{String,Vector{NamedTuple}}()
    for use in uses
        owner=get(index.owners,use.scope,nothing)
        previous=isnothing(owner) ? nothing : owner.origin
        ref=event["event_id"]
        replay=!isnothing(previous) && any(r->!isnothing(r) && r.event==ref,(previous.grant,previous.withdrawal))
        if replay
            expected=(!isnothing(previous.grant) && previous.grant.event==ref) ? nothing : previous.grant
            use.grant==expected || error("Control replay changed its original qualification")
        end
        # A late withdrawal blocks future dispatches. It cannot change what
        # was frozen for an already issued command.
        issued=!isnothing(previous) && previous.grant==use.grant && !isnothing(use.grant)
        recorded=haskey(index.owners,CONTROL_RISK_PLAN) &&
            haskey(index.owners,control_risk_event(use.scope,ref))
        (replay || issued || recorded || use.grant==active_control_grant(index,use.scope;cutoff=prior_sequence)) ||
            error("Control qualification changed after dispatch")
        !isnothing(use.grant) && use.grant.sequence>prior_sequence && error("Future control qualification")
        complete_control_bindings(use) || error("Incomplete control bindings")
        evidence=evaluate_control_use(use,before,after,event,prior_sequence,groups;options...)
        if hasproperty(use,:replication)
            evidence=merge(evidence,(replication_proof=isnothing(use.replication) ? nothing : response_digest(use.replication),))
        end
        push!(get!(Vector{NamedTuple},scopes,use.scope),(;use,evidence,replay,previous))
    end
    results=Dict{String,NamedTuple}()
    for scope in sort!(collect(keys(scopes)))
        rows=scopes[scope]
        selected=findfirst(r->r.use.participation==:dispatch,rows)
        primary=rows[something(selected,1)]
        aliases=[r.use.question for r in rows]
        training=sort!(unique([ref for r in rows for ref in r.use.training]))
        compatible=all(r->r.use.definition==primary.use.definition && r.use.ports==primary.use.ports &&
            r.use.grant==primary.use.grant && r.evidence.result==primary.evidence.result &&
            r.evidence.ports==primary.evidence.ports,rows)
        proof_paths=compatible ? control_proof_paths(index,rows,event,groups,stability) : NamedTuple[]
        outside=!isempty(proof_paths)
        evidence=merge(primary.evidence,(;source_outside=outside,proof_paths))
        haskey(index.owners,CONTROL_RISK_PLAN) &&
            record_control_risk!(index,rows,primary.use,evidence,event;compatible,learn,
                joint=get(options,:strict_joint_receipt,true))
        change=if primary.replay
            previous=primary.previous
            # Reconstruct only the change made by this event. A subsequent
            # withdrawal stays in force even when replaying the original grant.
            decision=control_evidence_decision(index,primary.use,evidence,event,learn && compatible)
            decision in 4:6 || error("Control replay lost its previous change")
            admitted=decision==4 ? previous.grant : nothing
            revoke=isnothing(admitted) ? previous.withdrawal : nothing
            audience=!isnothing(revoke) && !isnothing(previous.grant) ? previous.withdrawal_audience : previous
            audience.representative==primary.use.question && audience.aliases==aliases ||
                error("Control aliases changed on recovery")
            if isnothing(admitted)
                revoke.evidence==response_digest(evidence) || error("Control refutation changed on recovery")
            else
                admitted==control_grant_record(primary.use,evidence,event) || error("Control grant changed on recovery")
            end
            (;admitted,rejection=decision==5 ? revoke : nothing,withdrawal=decision==6 ? revoke : nothing)
        else
            apply_control_evidence!(index,primary.use,evidence,event;changes=learning_changes,
                learn=learn && compatible,aliases,training)
        end
        changed=something(change.admitted,change.rejection,change.withdrawal,(;))
        change_ref=isempty(changed) ? nothing : response_digest(changed)
        for r in rows
            own=r.use.question==primary.use.question
            measured=merge(r.evidence,(;source_outside=outside,proof_paths))
            reported=(;measured...,r.use.grant,aliases,representative=primary.use.question,
                r.use.participation,qualification_change_ref=change_ref,scope_conflict=!compatible,
                admitted=own ? change.admitted : nothing,rejection=own ? change.rejection : nothing,
                withdrawal=own ? change.withdrawal : nothing)
            results[r.use.question]=merge(reported,(evidence_ref=response_digest(measured),))
        end
    end
    return results
end

# A lookup key can only propose a new validation. Scope equality and the
# original proof remain mandatory for adoption, including on exact revisits.
const SPATIAL_RECHECK_SPACE="spatial-control-recheck-v1"

function spatial_recheck_key(d)
    get(d,:owner,nothing)==:spatial && d.action["id"] in 1:5 || return nothing
    t=d.target
    hasproperty(t,:meter_motion) && return nothing
    # The output signal, if present, is itself an obligation. Do not treat
    # two different fields as translations of one another.
    return response_digest((;d.action,t.role,t.orientations,before=t.binding.orientation,
        after=t.orientation,delta=t.destination .- t.binding.point,t.signal))
end

function recheck_watches(d)
    key=spatial_recheck_key(d)
    return isnothing(key) ? () : ((kind=:interest,space=SPATIAL_RECHECK_SPACE,pattern=(key,)),)
end

function spatial_recheck_source(index,use)
    (isnothing(index) || !isnothing(use.grant) || use.scope in index.invalid) && return nothing
    key=spatial_recheck_key(use.definition)
    isnothing(key) && return nothing
    postings=get(index.watches,(:interest,SPATIAL_RECHECK_SPACE,1,key),())
    # A single live witness suffices for scheduling. Every target must
    # acquire its own independent public evidence under its full definition.
    for scope in sort!(collect(String,postings))
        scope==use.scope && continue
        grant=active_control_grant(index,scope)
        isnothing(grant) && continue
        return (;key,scope,grant=grant.id,event=grant.event,use.definition)
    end
    return nothing
end

# Only the pure rule is shared across proposals. A preview, binding,
# witness or authorization always belongs to the individual use.
function control_rule(stage,bits...)
    length(bits)==(7,6,4,3,3)[stage] || error("Invalid control preflight input")
    row=ntuple(i->i==1 ? stage : i<=length(bits)+1 ? Int(bits[i-1]) : 0,8)
    w=NativeActionCategory.CHANNEL[]
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native preflight worker")
        get!(w.ledger.preflight,row) do
            result=authority_request(20,(row,)).reply
            reasons=(nothing,:role_unbound,:interpretation_unbound,:scoped_control_refuted,:missing_required_port,
                :successor_unbound,:scoped_prediction_unavailable,:bind,:preview,:verify,:lost_dispatch)
            allowed=((0,1,2),(0,3,4,7,8),(0,4,5,9),(0,3,6),(0,4,5,10))
            length(result)==2 && first(result)==20 && last(result) in allowed[stage] ||
                error("Unexpected native control preflight response")
            reasons[last(result)+1]
        end
    end
end

function native_control_preflight(use,p,item,origin,prefix,preview,index)
    d=use.definition
    if d.owner==:relation
        joint=!isnothing(origin) && hasproperty(origin.premise,:joint)
        read=joint ? get(get(origin,:action_object,(;)),:read,nothing) : nothing
        present=!isnothing(read) && all(k->hasproperty(read,k),(:before_ref,:action,:scope,:unit,:version))
        gap=control_rule(1,!isnothing(origin),joint,present,present && read.before_ref==prefix.before_ref,
            present && read.action==p.action,present && hasproperty(d.target,:binding) && read.scope==d.target.binding,
            present && get(d.target,:interpretation,nothing)==(;read.unit,read.version))
        isnothing(gap) || return gap
    end
    adopted=!isnothing(index) && !isnothing(use.grant)
    prior=adopted ? current_scoped_claim(index,control_service_scope(p.question,use.scope)) : nothing
    status=isnothing(prior) ? nothing : prior.status
    step=control_rule(2,status===:refuted,status===:conflict,!isempty(d.ports),hasproperty(d.target,:successor),
        !isnothing(item),any(port->port.kind==:endpoint,d.ports))
    step in (:bind,:preview) || return step
    endpoint=step===:preview ? preview(p.action) : nothing
    bound=freeze_control_use(use,p,item,prefix.before_ref,prefix.cutoff,endpoint;strict=false)
    visible=!isnothing(bound)
    check=control_rule(3,visible,visible && !complete_control_bindings(bound),
        adopted,visible && any(r->r.kind==:effect,bound.ports))
    check===:verify || return check
    refs=Set(r.query for r in bound.ports if r.kind==:effect)
    for f in get(item,:forecasts,()), q in f.claims
        q.query_ref in refs && !isempty(get(q,:output_reads,())) || continue
        qualified=scoped_qualified(index,q)
        claim=qualified ? current_scoped_claim(index,scoped_claim_scope(q,"control",p.question,use.scope)) : nothing
        state=isnothing(claim) ? nothing : claim.status
        result=control_rule(4,qualified,state===:refuted,state===:conflict)
        isnothing(result) || return result
    end
    return nothing
end

function control_preflight(use,p,item,origin,prefix,preview;index=nothing)
    # Offline expression replays can supply a partial port query with no
    # receipt context. Every actual control use carries sources and context.
    if !isnothing(index) && (hasproperty(use,:training) || hasproperty(use.definition,:context) ||
            !isnothing(LIVE_AUTHORITY[]))
        (isempty(get(use,:training,())) || !isdisjoint(use.training,index.invalid)) && return :withdrawn_control_source
        use.scope==response_digest(use.definition) && use.definition.action==p.action &&
            use.definition.owner==p.source && p.control==!isnothing(use.grant) || return :changed_control_binding
        if !isnothing(use.grant)
            get(use.grant,:sequence,nothing) isa Int && use.grant.sequence<=prefix.cutoff ||
                return :future_control_grant
            use.grant==active_control_grant(index,use.scope;cutoff=prefix.cutoff) || return :withdrawn_control_grant
            risk=get(index.owners,control_risk_key(use.scope),nothing)
            !isnothing(risk) && risk.origin.claim.training!=response_digest(use.training) && return :changed_training
        end
    end
    if !isnothing(NativeActionCategory.CHANNEL[])
        return native_control_preflight(use,p,item,origin,prefix,preview,index)
    end
    isnothing(LIVE_AUTHORITY[]) || error("Live control preflight lost the native owner")
    d=use.definition
    if d.owner==:relation
        isnothing(origin) && return :role_unbound
        if hasproperty(origin.premise,:joint)
            read=get(get(origin,:action_object,(;)),:read,nothing)
            (isnothing(read) || read.before_ref!=prefix.before_ref || read.action!=p.action ||
                read.scope!=d.target.binding || get(d.target,:interpretation,nothing)!=(;read.unit,read.version)) &&
                return :interpretation_unbound
        end
    end
    if !isnothing(index) && !isnothing(use.grant)
        prior=current_scoped_claim(index,control_service_scope(p.question,use.scope))
        !isnothing(prior) && prior.status in (:conflict,:refuted) && return :scoped_control_refuted
    end
    isempty(d.ports) && !hasproperty(d.target,:successor) && return nothing
    isnothing(item) && return :missing_required_port
    endpoint=any(port->port.kind==:endpoint,d.ports) ? preview(p.action) : nothing
    bound=freeze_control_use(use,p,item,prefix.before_ref,prefix.cutoff,endpoint;strict=false)
    isnothing(bound) && return :successor_unbound
    complete_control_bindings(bound) || return :missing_required_port
    if !isnothing(index) && !isnothing(use.grant) && any(r->r.kind==:effect,bound.ports)
        refs=Set(r.query for r in bound.ports if r.kind==:effect)
        for f in get(item,:forecasts,()), q in f.claims
            q.query_ref in refs && !isempty(get(q,:output_reads,())) || continue
            scoped_qualified(index,q) || return :scoped_prediction_unavailable
            scope=scoped_claim_scope(q,"control",p.question,use.scope)
            result=current_scoped_claim(index,scope)
            !isnothing(result) && result.status in (:conflict,:refuted) && return :scoped_control_refuted
        end
    end
    return nothing
end

include("MeteredMotion.jl")
include("SpatialControlService.jl")
