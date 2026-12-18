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
    semantic_hash(parse_json(JSON.json(scope)))==pending.contact_boundary || return nothing
    contact_boundary_maintain(scope,last(obs.frames))===true || return nothing
    if isnothing(pending.cursor)
        state=ProjectedState(last(obs.frames),sort(obs.available_actions),history)
        contact_boundary_row(current,scope,state,before).settled===true || return nothing
    end
    return current
end
