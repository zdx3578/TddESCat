visual_control_value(value) =
    isnothing(value) ? nothing : (;value.width,value.height,mask=string(value.mask),value.pigment)

function control_use_context(obs,state_history=nothing)
    cell=qualified_history_read(state_history)
    history=isnothing(cell) ? nothing : (;cell.definition,cell.value)
    return (;obs.game_id,obs.guid,scene=relation_context(obs),previous=action_key(obs.action),history)
end

function active_control_grant(index,scope)
    entry=get(index.owners,scope,nothing)
    isnothing(entry) && return nothing
    r=entry.origin
    return r.kind==:control_qualification && isnothing(r.withdrawal) && scope ∉ index.invalid ? r.grant : nothing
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
    return (;scope,definition,training=sort!(unique(String[training...])),grant=active_control_grant(index,scope))
end

function spatial_control_use(index,model,proposal,field,obs)
    isnothing(proposal) && return nothing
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
    projection=get(item,:projection_contract,nothing)
    return projection_allowed(projection;require_actions=true) &&
        size(projection.frame)==successor.shape && frame_key(projection.frame)==successor.frame &&
        projection.coverage.next_actions==successor.actions && successor.next_action["id"] in successor.actions
end

function goal_control_use(index,offer,obs;state_history=nothing,typed_observations=(),context=nothing,preparations=nothing)
    note=offer.note
    op=note["operation"]
    g=get(note,"goal",nothing)
    control_goal_operation(op) && g isa AbstractDict && get(g,"relation",nothing)=="public_advancement" &&
        isempty(get(note,"counterexamples",())) || return nothing
    action=offer.item.action
    action["id"] in obs.available_actions || return nothing
    preparation=g["preparation"]
    read_preparation()=public_preparation_truth(preparation,obs;state_history,typed_observations)
    ready=isnothing(preparations) ? read_preparation() : get!(read_preparation,preparations,response_digest(preparation))
    training=String[note["event_reads"]...]
    target=(;goal=g["definition"],operation=op,preparation,goal_action=g["goal_action"])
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
        op=="regress_public_goal" && step["action"]==action_key(action) && successor.level==obs.levels_completed &&
            projected_goal_use_matches(offer.item,successor) || return nothing
        projection=offer.item.projection_contract
        append!(training,[projection.training;projection.reads;projection.coverage.reads])
        target=merge(target,(;successor))
    end
    definition=(owner=:public_goal,context=isnothing(context) ? control_use_context(obs,state_history) : context,action,target,ports)
    return proposed_control_use(index,definition,training)
end

function control_use_summary(use)
    grant=use.grant
    return (;use.scope,mode=isnothing(grant) ? :validate : :adopt,grant=isnothing(grant) ? nothing : grant.id)
end

function freeze_control_use(use,choice,item,before_ref,cutoff,relation_task)
    isnothing(use) && return nothing
    definition=use.definition
    definition.owner==choice.source && definition.action==choice.action==item.action &&
        use.scope==response_digest(definition) && choice.control==!isnothing(use.grant) ||
        error("Control qualification changed its original use")
    if hasproperty(definition.target,:successor)
        projected_goal_use_matches(item,definition.target.successor) ||
            error("Goal control changed the frozen public successor")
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
    return (;use...,choice.question,before_ref,cutoff,ports=collect(ports))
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
    return (;status,final,signal)
end

function control_goal_result(target,before,after;state_history,typed_observations)
    boundary=receipt_query_boundary(before,after)
    if target.operation=="apply_public_goal_producer"
        readable=boundary.reason in (:continuous,:level_boundary)
        outcome=readable ? (after.state=="WIN" || after.levels_completed>before.levels_completed) : nothing
        return (;status=isnothing(outcome) ? :unread : outcome ? :supported : :refuted,advanced=outcome)
    end
    access=query_window(boundary,:final,-1;global_extent=true)
    truth=access.readable ? public_preparation_truth(target.preparation,after;state_history,typed_observations) : unknown_truth
    if hasproperty(target,:successor)
        expected=target.successor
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
        return (;status=refuted ? :refuted : unread ? :unread : :supported,preparation=truth,successor=measured)
    end
    return (;status=truth==proven ? :supported : truth==disproven ? :refuted : :unread,preparation=truth)
end

function control_port_results(ports,effects,endpoints)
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

function readable_control_port(row,kind)
    return kind==:effect ? row.applicability==:applicable && row.status in (:supported,:refuted) :
        row.agreement in (:established,:refuted) && row.status in (:established,:refuted)
end

function withdraw_control_use!(index,scope,question,grant,evidence;changes)
    withdrawal=(;event=evidence.event,grant=grant.id,evidence=response_digest(evidence))
    entry=index.owners[scope]
    register_consumer!(index,scope,(;entry.origin.kind,grant,withdrawal);
        reads=[entry.reads;evidence.event],watches=entry.watches)
    record_learning_change!(changes,evidence.event,"control_qualification",question,scope,
        :qualified,:withdrawn,withdrawal)
    return withdrawal
end

function settle_control_use!(index,use,before,after,event,prior_sequence,confirmation_groups;
                            effects=(),endpoints=(),before_history=nothing,state_history=nothing,typed_observations=(),
                            role_bindings=nothing,learning_changes=nothing,learn=true)
    isnothing(use) && return nothing
    d=use.definition
    ref=event["event_id"]
    use.before_ref==event["before_ref"] && use.cutoff==prior_sequence<event["sequence"] &&
        d.action==event["action"]==after.action && use.scope==response_digest(d) &&
        d.context==control_use_context(before,isnothing(d.context.history) ? nothing : before_history) &&
        event["completion"]=="confirmed" || error("Control qualification requires the original confirmed dispatch")
    live=active_control_grant(index,use.scope)
    use.grant==live || error("Control qualification changed after dispatch")
    result=if d.owner==:spatial
        control_spatial_result(d.target,before,after)
    elseif d.owner==:relation
        answer=role_bindings[use.question]
        answer.event==ref || error("Role control received a different intervention")
        role_control_result(d.target,answer)
    else
        control_goal_result(d.target,before,after;state_history,typed_observations)
    end
    ports=control_port_results(use.ports,effects,endpoints)
    statuses=[result.status;[p.status for p in ports]]
    status=:refuted in statuses ? :refuted : all(==(:supported),statuses) ? :supported : :unread
    origin=confirmation_group(confirmation_groups,ref)
    source_outside=outside_confirmation_sources(confirmation_groups,ref,use.training)
    admitted=rejection=withdrawal=nothing
    evidence=(;event=ref,use.scope,use.question,result,ports,status,group=origin,source_outside)
    if learn && isnothing(live) && !haskey(index.owners,use.scope) && status==:supported && source_outside
        material=(;scope=use.scope,event=ref,before=use.before_ref,sequence=event["sequence"],group=origin,
            response=event["response_blob"],proof=response_digest(evidence))
        admitted=(;material...,id=response_digest(material))
        owner=(kind=:control_qualification,grant=admitted,withdrawal=nothing)
        refs=[ref;use.training;[p.definition_version for p in d.ports if p.kind==:effect];
            [p.version for p in d.ports if p.kind==:endpoint]]
        register_consumer!(index,use.scope,owner;reads=refs)
        record_learning_change!(learning_changes,ref,"control_qualification",use.question,use.scope,
            :unqualified,:qualified,admitted)
    elseif learn && !haskey(index.owners,use.scope) && status==:refuted
        rejection=(;event=ref,evidence=response_digest(evidence))
        owner=(kind=:control_qualification,grant=nothing,withdrawal=rejection)
        register_consumer!(index,use.scope,owner;reads=[ref;use.training])
    elseif learn && !isnothing(live) && status==:refuted
        withdrawal=withdraw_control_use!(index,use.scope,use.question,live,evidence;changes=learning_changes)
    end
    return (;evidence...,use.grant,admitted,rejection,withdrawal)
end
