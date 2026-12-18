# The learned progress reader consumes the still-visible set of sites. Its
# premise lasts from the current public observation to the consumer dispatch.
# No intermediate-frame claim follows from these command-boundary readings.
function contact_boundary_scope(goal::PublicPreparation)
    domain=goal.domain
    spatial=domain.spatial
    step=measured_offset(spatial,goal.outcome_action["id"])
    motion=if !isnothing(step) && !isempty(last(step))
        event=first(last(step))
        orientation=if isempty(spatial.orientations)
            1
        elseif haskey(spatial.motion_contexts,event)
            binding=spatial_binding(spatial.motion_contexts[event].frame,spatial)
            binding isa NamedTuple ? binding.orientation : nothing
        end
        (;delta=first(step),event,orientation)
    end
    sites=copy(domain.facts.remaining)
    sources=sort!(unique([goal.reads;domain.facts.domain_reads;spatial.role_reads;
        domain.progress.reads;domain.fitted.reads;[s.event for (_,s) in sites];
        isnothing(motion) ? String[] : [motion.event]]))
    # Freeze values, not pointers to a live mutable control or scene.
    return (;version=1,phase="command_boundary",goal=goal_query_record(goal),
        role=copy(spatial.role),orientations=deepcopy(spatial.orientations),role_reads=copy(spatial.role_reads),
        field=domain.control.field,sites,domain=domain.facts.domain_version,
        domain_reads=copy(domain.facts.domain_reads),model=domain.progress.model,motion,sources)
end

function contact_boundary_binding(scope,frame)
    # A first displacement needs a pair of observations. Each newly witnessed
    # orientation needs at least one further observation.
    isempty(scope.role) && return nothing
    length(unique(scope.role_reads))>=2+length(scope.orientations) || return nothing
    found=spatial_binding(frame,scope.role,scope.orientations)
    return found isa NamedTuple ? found : nothing
end

function contact_boundary_maintain(scope,frame,binding=contact_boundary_binding(scope,frame))
    isnothing(binding) && return nothing
    here=binding.point
    unread=isempty(scope.sites)
    for (point,site) in scope.sites
        here==point && return false
        value=visual_value(frame,site.field)
        if isnothing(value)
            unread=true
        elseif value!=site.value
            return false
        end
    end
    return unread ? nothing : true
end

function contact_boundary_row(goal,scope,state,before)
    binding=contact_boundary_binding(scope,state.frame)
    maintain=contact_boundary_maintain(scope,state.frame,binding)
    reading(settled,plan=nothing,reads=String[])=(;maintain,settled,plan,reads)
    maintain===true || return reading(maintain)
    id=goal.outcome_action["id"]
    id in state.actions || return reading(false)
    (isempty(state.history) || isnothing(scope.motion) || scope.model!=goal.condition.model ||
        scope.domain!=CONTACT_DOMAIN || isnothing(scope.field)) && return reading(nothing)
    # This admission reader is trained in the base orientation. A learned
    # rotated pose can maintain the sites but cannot inherit a base consumer.
    binding.orientation==1 && scope.motion.orientation===1 || return reading(nothing)
    point=binding.point .+ scope.motion.delta
    point in goal.condition.targets || return reading(false)
    candidate=feasible_contact(goal.domain,state.frame,last(state.history),before;
        target=(;point,action=id),available_actions=state.actions)
    # An unread route, resource guard, or conflicting training outcome cannot
    # certify this consumer. The state can still have other preparation edges.
    isnothing(candidate) && return reading(nothing)
    plan=candidate.plan
    return reading(candidate.rank==0,plan,sort!(unique(candidate.reads)))
end

function contact_boundary_inputs(projection)
    b=projection.obligations
    # Public views bind frame hashes. Include only one copy of each distinct
    # frame so the independent reader can recover every predicate itself.
    pixels=Dict{String,String}()
    for s in projection.states
        get!(() -> bytes2hex(vec(s.frame)),pixels,frame_key(s.frame))
    end
    return parse_json(JSON.json((;b.before,b.scope,b.rows,pixels)))
end

function current_contact_boundary(pending,goals,obs,history,before)
    hasproperty(pending,:contact_boundary) || return pending.preparation
    goal=findfirst(g->g.definition==pending.preparation.definition,goals)
    isnothing(goal) && return nothing
    current=goals[goal]
    scope=contact_boundary_scope(current)
    contact_scope_version(scope)==pending.contact_boundary || return nothing
    contact_boundary_maintain(scope,last(obs.frames))===true || return nothing
    if isnothing(pending.cursor)
        state=ProjectedState(last(obs.frames),sort(obs.available_actions),history)
        contact_boundary_row(current,scope,state,before).settled===true || return nothing
    end
    return current
end

# The public preparation itself is a relation, not a truth value. Bind it
# again on the current command and on each distinct visible successor of the
# live head. Neither a successful old cursor nor a bare target licenses use.
contact_scope_version(scope)=semantic_hash(parse_json(JSON.json(scope)))

function contact_input(goal,obs,before)
    isnothing(before) && return nothing
    scope=contact_boundary_scope(goal)
    scope.model==goal.condition.model && scope.domain==CONTACT_DOMAIN &&
        scope.goal["level"]==obs.levels_completed && scope.goal["source_level"]==obs.levels_completed &&
        first.(scope.sites)==goal.condition.targets && goal.actions==sort(obs.available_actions) &&
        goal.outcome_action["id"] in 1:5 && goal.outcome_action["id"] in obs.available_actions || return nothing
    state=ProjectedState(last(obs.frames),goal.actions,[obs.action["id"]])
    row=contact_boundary_row(goal,scope,state,before)
    return (;before,scope,row)
end

function contact_control_binding(offer,obs)
    goal=get(offer,:preparation,nothing)
    isnothing(goal) && return nothing
    note=offer.note
    goal_query_record(goal)==note["goal"] || return nothing
    plan=get(note,"goal_plan",nothing)
    present=note["operation"]=="apply_public_goal_producer"
    present || (!isnothing(plan) && note["operation"]=="regress_public_goal") || return nothing
    b=present ? nothing : offer.cursor.projection.obligations
    !present && isnothing(b) && return nothing
    before=present ? get(offer,:contact_before,nothing) : something(plan.previous,b.before)
    input=contact_input(goal,obs,before)
    isnothing(input) && return nothing
    input.row.maintain===true && input.row.settled===present || return nothing
    scope=input.scope
    version=contact_scope_version(scope)
    reads=String[scope.sources;input.row.reads]
    rows=NamedTuple[]
    pixels=Dict{String,String}()
    if !present
        p=offer.cursor.projection
        version==contact_scope_version(b.scope) && obligation_certificate(offer.cursor.node,b) || return nothing
        seen=Set{Tuple}()
        for step in note["steps"]
            step["rank"]==plan.rank || continue
            s=step["successor"]
            key=(s.frame,s.shape,Tuple(s.actions),s.level)
            key in seen && continue
            push!(seen,key)
            state=p.states[step["after"]]
            state.actions==s.actions && frame_key(state.frame)==s.frame && size(state.frame)==s.shape &&
                s.level==obs.levels_completed && !isempty(state.history) &&
                last(state.history)==offer.item.action["id"] || return nothing
            row=contact_boundary_row(goal,scope,state,before)
            row.maintain===true && row.settled===s.prepares || return nothing
            s.prepares && s.next_action!=goal.outcome_action && return nothing
            push!(rows,(;s.frame,s.shape,s.actions,s.level,row))
            get!(() -> bytes2hex(vec(state.frame)),pixels,s.frame)
            append!(reads,row.reads)
        end
        isempty(rows) && return nothing
    end
    return (;input...,version,rows,pixels,reads=sort!(unique!(reads)))
end

# Only a fully bound projected view can answer the preparation question.
# A different response is handled independently as a successor refutation.
function contact_receipt_truth(binding,after)
    isnothing(binding) && return unknown_truth
    frame=last(after.frames)
    key=frame_key(frame)
    after.state=="NOT_FINISHED" || return unknown_truth
    matches=filter(binding.rows) do s
        s.frame==key && s.shape==size(frame) && s.actions==sort(after.available_actions) &&
            s.level==after.levels_completed
    end
    length(matches)==1 || return unknown_truth
    contact_boundary_maintain(binding.scope,frame)===true || return unknown_truth
    ready=only(matches).row.settled
    return isnothing(ready) ? unknown_truth : ready ? proven : disproven
end


function contact_control_current(use,before_ref)
    d=use.definition
    b=get(use,:contact_binding,nothing)
    if !hasproperty(d.target,:contact_boundary)
        return isnothing(b)
    end
    isnothing(b) && return false
    goal=b.scope.goal
    return b.before==before_ref && b.version==d.target.contact_boundary==contact_scope_version(b.scope) &&
        d.target.goal==goal["definition"] && d.target.goal_action==goal["goal_action"] &&
        d.target.preparation==goal["preparation"] && issubset(b.reads,use.training) &&
        b.row.maintain===true && b.row.settled===(d.target.operation=="apply_public_goal_producer")
end
