const ConcreteAction = Tuple{Int,Int,Int}

struct ObservedGoal
    role_color::UInt8
    role_geometry::Vector{Pixel}
    marker::MotionShape
    cue_color::Union{Nothing,UInt8}
    pixel_distance::Int
end

function bind_observed_goal(frame, config)
    groups = public_components(frame)
    roles = filter(s -> first(s)[3] == config["role_color"], groups)
    marks = filter(s -> first(s)[3] == config["marker_color"], groups)
    length(roles) == length(marks) == 1 || return nothing
    cue = get(config,"cue_color",nothing)
    marker = only(marks)
    distance = 1 + get(config,"marker_gap",0)*support_grid(marker).unit
    return ObservedGoal(first(only(roles))[3],geometry(only(roles)),marker,
        isnothing(cue) ? nothing : UInt8(cue),distance)
end

function observed_goal_relations(goal::ObservedGoal,frame,history=Int[])
    groups = public_components(frame)
    cue = isnothing(goal.cue_color) || goal.cue_color in frame ? proven : disproven
    unavailable = (near_marker=unknown_truth,cue_visible=cue)
    goal.marker in groups || return unavailable
    roles = filter(s -> first(s)[3] == goal.role_color && geometry(s) == goal.role_geometry, groups)
    length(roles) == 1 || return unavailable
    nearby = any(abs(x-u)+abs(y-v) <= goal.pixel_distance
        for (x,y,_) in goal.marker for (u,v,_) in only(roles))
    return (near_marker=nearby ? proven : disproven,cue_visible=cue)
end

function goal_truth(goal,frame,history=Int[])
    facts = observed_goal_relations(goal,frame,history)
    any(==(disproven),facts) && return disproven
    return all(==(proven),facts) ? proven : unknown_truth
end

projected_goal_relations(goal,after) = observed_goal_relations(goal,after.frame,after.history)

goal_target(goal::ObservedGoal) = goal.marker
function goal_binding(goal::ObservedGoal)
    return (role_color=Int(goal.role_color),role_geometry=goal.role_geometry,marker=goal.marker,
        cue_color=goal.cue_color,distance=goal.pixel_distance)
end
function goal_query_record(goal::ObservedGoal)
    row = Dict{String,Any}("relation"=>"distance_to_marker","role_color"=>goal.role_color,
        "marker"=>goal.marker,"maximum_pixel_distance"=>goal.pixel_distance)
    isnothing(goal.cue_color) || (row["cue_color"] = goal.cue_color)
    return row
end

function project_frame(choice,before)
    patch = projection_patch(choice,before)
    return isnothing(patch) ? nothing : patch.frame
end

function compatible_frame_projection(supports,expected,frame;memory=ProjectionMemory(),history=Int[],
                                     action=nothing,public_input=nothing,forecasts=())
    # A partial alternative is relevant to a whole-frame prediction; an
    # outstanding forecast is never silently removed from the model census.
    open=String[]
    conflicts=NamedTuple[]
    for forecast in forecasts
        if any(q->q.guard!="disproven" && (isnothing(q.holds) || !haskey(expected,q.channel) ||
                         q.holds===true && !isequal(q.value,expected[q.channel])),forecast.claims)
            push!(open,forecast.choice.model.id)
        end
    end
    choices=filter(s->s.expected==expected,supports)
    isempty(choices) && return (choice=nothing,frame=nothing,contract=nothing,probe=nothing,conflict=false,conflicts)
    contracts=[projected_contract(memory,s,frame,history;action,public_input,conflicts) for s in choices]
    known=[(c,p) for (c,p) in zip(choices,contracts) if !isnothing(p)]
    isempty(known) && return (choice=first(choices),frame=nothing,contract=nothing,probe=nothing,conflict=false,conflicts)
    chosen,base=first(known)
    coverage=base.coverage
    consensus=copy(coverage.known_pixels)
    for (_,p) in Iterators.drop(known,1)
        filter!(consensus) do pixel
            x,y=pixel
            pixel in p.coverage.known_pixels && p.frame[y+1,x+1]==base.frame[y+1,x+1]
        end
    end
    unresolved=!isempty(open) || length(known)!=length(choices)
    full=!unresolved && all(row->projection_allowed(last(row)),known)
    disagreement=full && any(row->last(row).frame!=base.frame,known)
    actions=all(row->last(row).coverage.action_complete && last(row).coverage.next_actions==coverage.next_actions,known)
    combined=merge(coverage,(frame_complete=full && !disagreement,action_complete=!unresolved && actions,
        next_actions=!unresolved && actions ? coverage.next_actions : nothing,
        known_pixels=unresolved ? Pixel[] : consensus,open_models=unique(open),
        reads=unique([ref for (_,p) in known for ref in p.coverage.reads]),
        model_versions=[active_id(c.model) for c in choices]))
    contract=merge(base,(coverage=combined,))
    return (choice=chosen,frame=combined.frame_complete ? contract.frame : nothing,contract,
        probe=(chosen,contract),conflict=disagreement,conflicts)
end

function projected_program_ports(choice,frame,selected=eachindex(choice.fragments))
    groups = public_components(frame)
    enclosed = [role.target for role in enclosure_pairs(groups)]
    ports = Any[]
    for index in selected
        model,part = choice.model.rule.effects[index],choice.fragments[index]
        port = if part.family == :measurement
            (instance=part.instance,value=part.expected)
        elseif part.family == :count
            members = discrete_members(model.count_domain,model.template,frame,groups,part.meters)
            (isnothing(members) || length(members) != part.expected) && return nothing
            support = sort!(reduce(vcat,members;init=ColorCell[]))
            (instance=part.instance,count=part.expected,support)
        elseif part.family == :translation
            model_binding(model,groups,enclosed;position=part.value .+ part.expected)
        elseif part.family == :selection
            part.basis
        else
            ColorCell[(x,y,UInt8(part.expected)) for (x,y,_) in part.basis]
        end
        isnothing(port) && return nothing
        push!(ports,port)
    end
    return ports
end

function projected_program_state(contract,previous,history;action=nothing,state_history=nothing,history_agenda=nothing)
    projection_allowed(contract) || return nothing
    frame,coverage = contract.frame,contract.coverage
    available_actions = coverage.action_complete ? copy(coverage.next_actions) : nothing
    game_id = hasproperty(previous,:game_id) ? previous.game_id : nothing
    projected=(;frame,frames=[frame],available_actions,history,coverage,
        levels_completed=previous.levels_completed,game_id)
    next_history=isnothing(action) ? nothing :
        witnessed_history_successor(history_agenda,previous,state_history,projected,action,coverage)
    isnothing(next_history) || (coverage=merge(coverage,(reads=union(coverage.reads,next_history.reads),)))
    return merge(projected,(state_history=next_history,coverage=coverage))
end

planning_history_open(cell) = !isnothing(cell) && isnothing(qualified_history_read(cell))

goal_reads_history(goal) = goal isa PublicPreparation && goal.condition.kind==:interface_query &&
    get(goal.condition.query,"kind",nothing)=="history_cell"

function forecast_program(knowledge,obs,history,cursor,coordinates,meters,accepts,reaches,steps_available;
                          state_history=nothing,history_agenda=nothing)
    draft = ProgramCursor(cursor.program,cursor.next_step,copy(cursor.outputs))
    merge!(draft.substitution,cursor.substitution)
    observation = obs
    sequence = NamedTuple[]
    previous = last(obs.frames)
    width = goal_history_width(knowledge)
    recent = copy(history)
    for i in 1:min(steps_available,length(draft.program.steps)-draft.next_step+1)
        decision = ranked_public_actions(knowledge,observation,recent,Dict{ConcreteAction,Int}(),
            coordinates;composing=true,programs_pending=true,program_cursor=draft,meters,state_history)
        item = current_program_step(draft,decision)
        isnothing(item) && return nothing
        frame = item.projection
        isnothing(frame) && return nothing
        accepts(i,previous,item,frame) || return nothing
        outputs = projected_program_ports(item.chosen,frame,item.program_ports)
        isnothing(outputs) && return nothing
        recent = [recent;item.action["id"]]
        recent = last(recent,min(width,length(recent)))
        successor = projected_program_state(item.projection_contract,observation,recent;
            action=item.action,state_history,history_agenda)
        isnothing(successor) && return nothing
        push!(sequence,(;item,frame,successor))
        reaches(i,successor) && return sequence
        (isnothing(successor.available_actions) || planning_history_open(successor.state_history)) && return nothing
        draft.outputs = outputs
        # Hypothetical values stay inside this forecast. The executing cursor waits for the receipt.
        assignments=program_output_substitution(item.program_application,Dict(enumerate(outputs)),nothing)
        isnothing(assignments) && return nothing
        merge!(draft.substitution,item.program_application.inputs,assignments)
        draft.next_step += 1
        previous = frame
        observation = successor
        state_history=successor.state_history
    end
    return nothing
end

function goal_program(knowledge,obs,history,cursor,coordinates,meters,goal,spatial,visual,
                      spatial_choice,primitive_limit,primitive;state_history=nothing,history_agenda=nothing)
    left = length(cursor.program.steps)-cursor.next_step+1
    if !isnothing(goal)
        path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
            (_,_,_,_)->true,(_,after)->all(==(proven),projected_goal_relations(goal,after)),min(left,primitive_limit);
            state_history,history_agenda)
        if !isnothing(path)
            return (contract=goal_query_record(goal)["relation"],target=goal_target(goal),role=nothing,path,continuation=nothing)
        end
        isnothing(primitive) && return nothing
        trace = projected_trace(primitive)
        targets = Dict((state_key(primitive.projection.states[step["after"]]),
                get(primitive.projection.model.versions,planning_history_dependency(step["after"]),nothing))=>(index,trace[index+1:end])
            for (index,step) in enumerate(trace[1:end-1]))
        successor = nothing
        function establishes_tail(index,after)
            (isnothing(after.available_actions) || planning_history_open(after.state_history)) && return false
            key = (state_key(ProjectedState(after.frame,sort(after.available_actions),after.history)),
                planning_history_version(after.state_history))
            target = get(targets,key,nothing)
            isnothing(target) && return false
            index == left && index <= first(target) || return false
            successor = last(target)
            return true
        end
        path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,(_,_,_,_)->true,
            establishes_tail,min(left,primitive_limit);state_history,history_agenda)
        isnothing(path) && return nothing
        return (contract="goal_predecessor",target=frame_key(last(path).frame),role=nothing,path,
            continuation=successor)
    elseif !isnothing(spatial_choice) && !isnothing(visual) && !isnothing(visual.continuation) &&
            !get(spatial_choice,:executes_contact,true)
        left <= primitive_limit || return nothing
        tail = visual.continuation.steps
        cut = findfirst(step->!isnothing(step.contact),tail)
        isnothing(cut) || (tail = tail[1:cut-1])
        anchors = Pixel[spatial_choice.destination,(step.to for step in tail)...]
        path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
            (_,_,_,frame)->!isnothing(locate_role(frame,spatial.role)),
            (_,after)->locate_role(after.frame,spatial.role) in anchors,left;state_history,history_agenda)
        isnothing(path) && return nothing
        return (contract="observed_route_waypoint",target=locate_role(last(path).frame,spatial.role),role=copy(spatial.role),path,
            continuation=nothing)
    end
    return nothing
end

function goal_program_record(forecast)
    return Dict("contract"=>forecast.contract,"target"=>forecast.target,"role"=>forecast.role,
        "continuation"=>forecast.continuation,
        "regression"=>get(forecast,:regression,nothing),
        "steps"=>[Dict("action"=>step.item.action,"frame_sha256"=>frame_key(step.frame),
            "mechanism"=>active_id(step.item.chosen.model),"queries"=>step.item.chosen.expected,
            "history"=>get(step.item,:state_history,nothing),"successor_history"=>step.successor.state_history,
            "next_action_domain"=>step.successor.available_actions,"successor_reads"=>step.successor.coverage.reads)
            for step in forecast.path])
end

struct ProjectedState
    frame::Matrix{UInt8}
    actions::Vector{Int}
    history::Vector{Int}
end

struct ProjectedEdge
    target::Int
    rule::String
    expected::Dict{String,Any}
end

struct GoalProjection
    model::PlanningModel{Int,ConcreteAction,String}
    states::Vector{ProjectedState}
    edges::Dict{Tuple{Int,ConcreteAction},ProjectedEdge}
    goals::Set{Int}
    gaps::Vector{NamedTuple}
    work::Int
    level::Int
end

struct GoalCursor
    projection::GoalProjection
    node::PolicyNode{Int,ConcreteAction,String}
    root_command::String
    state::Int
    index::DependencyIndex
    definitions::Vector{String}
end

plan_ref(kind, root, state) = "$kind:$root:$state"

function index_observed_policy(projection, node, root)
    index = DependencyIndex()
    state = 1
    prior = nothing
    while !isnothing(node.action)
        binding = plan_ref("binding",root,state)
        relation = plan_ref("relation",root,state)
        condition = plan_ref("condition",root,state)
        if !isnothing(prior)
            track_reads!(index,binding,[prior])
        end
        edge = projection.edges[(state,node.action)]
        track_reads!(index,relation,[binding,edge.rule])
        track_reads!(index,condition,[relation])
        prior = track_reads!(index,plan_ref("pending_action",root,state),[condition])
        state = edge.target
        node = only(values(node.branches))
    end
    return index
end

function goal_invalidation!(cursor::GoalCursor, kind)
    origin = plan_ref(kind,cursor.root_command,cursor.state)
    return Dict("origin"=>origin,"invalidated"=>invalidate_dependents!(cursor.index,[origin]),
        "retained_definitions"=>cursor.definitions)
end

frame_key(frame) = content_hash(vec(frame))
state_key(state) = (frame_key(state.frame), Tuple(state.actions), Tuple(state.history))

planning_history_dependency(index) = "public-history-state-" * string(index)

function planning_history_version(cell)
    isnothing(cell) && return nothing
    binding=history_read_binding(cell)
    return semantic_hash(isnothing(binding) ? (cell.definition,nothing) : binding)
end

function project_goal_model(knowledge,obs,history,goal,history_width,max_action_coordinates;
                            meters=(),state_history=nothing,history_agenda=nothing)
    initial = ProjectedState(last(obs.frames),sort(obs.available_actions),copy(history))
    states = [initial]
    histories=Union{Nothing,NamedTuple}[state_history]
    ids = Dict{Tuple,Vector{Int}}((state_key(initial),planning_history_version(state_history))=>[1])
    model_versions = Dict(rule.rule.id=>active_id(rule) for rule in knowledge.active)
    enabled = Dict{Int,Set{ConcreteAction}}()
    effects = Dict{Tuple{Int,ConcreteAction},SuccessorScope{Int}}()
    edges = Dict{Tuple{Int,ConcreteAction},ProjectedEdge}()
    goals = Set{Int}()
    gaps = NamedTuple[]
    work = 0
    index = 1
    expanded=Set{Int}()
    while index <= length(states)
        state = states[index]
        current_history=histories[index]
        version=planning_history_version(current_history)
        facts = projected_goal_relations(goal,(;state.frame,state.history,available_actions=state.actions,state_history=current_history))
        achieved=all(==(proven),facts)
        if !isnothing(version) && (!achieved || goal_reads_history(goal))
            model_versions[planning_history_dependency(index)]=version
        end
        if achieved
            push!(goals,index)
            enabled[index] = Set{ConcreteAction}()
            break
        elseif planning_history_open(current_history)
            push!(gaps,(state=index,action=nothing,reason="unproved_public_history_successor",definition=current_history.definition))
        else
            push!(expanded,index)
            view = (frames=[state.frame],available_actions=state.actions,levels_completed=obs.levels_completed,game_id=hasproperty(obs,:game_id) ? obs.game_id : nothing)
            decision = ranked_public_actions(knowledge,view,state.history,Dict{ConcreteAction,Int}(),
                max_action_coordinates;composing=true,meters,state_history=current_history)
            enabled[index] = Set(action_key(item.action) for item in decision.ranked)
            if 6 in state.actions && decision.click_count < 4096
                push!(gaps,(state=index,action=nothing,reason="unmodeled_click_domain"))
            end
            for item in decision.ranked
                action = action_key(item.action)
                work += 1
                choice = item.chosen
                predicted = item.projection
                contract=item.projection_contract
                for issue in get(item,:projection_conflicts,())
                    push!(gaps,(;state=index,action,reason="joint_interface_recheck",issue))
                end
                if isnothing(predicted) || !projection_allowed(contract;require_actions=true)
                    reason = isnothing(choice) ? item.reason : "unproved_frame_projection"
                    push!(gaps,(state=index,action,reason))
                    continue
                end
                rule = choice.model.rule.id
                failed = disproved_projection(knowledge.projections,obs,state,action,rule,model_versions[rule],predicted)
                if !isnothing(failed)
                    model_versions[failed] = failed
                    effects[(index,action)] = SuccessorScope(Set{Int}(),unknown_truth,false,Set([rule,failed]))
                    push!(gaps,(state=index,action,reason="refuted_abstract_prediction",event=failed))
                    continue
                end
                advanced = [state.history;action[1]]
                next_history = last(advanced,min(history_width,length(advanced)))
                successor=projected_program_state(contract,view,next_history;
                    action=item.action,state_history=current_history,history_agenda)
                after = ProjectedState(predicted,successor.available_actions,next_history)
                key = state_key(after)
                bucket = get!(Vector{Int},ids,(key,planning_history_version(successor.state_history)))
                position = findfirst(id->states[id].frame==after.frame && states[id].actions==after.actions &&
                    states[id].history==after.history,bucket)
                if !isempty(bucket)
                    record_operation!("planning","state_content",length(after.frame)÷16) do
                        wire_state(v)=(;size=size(v.frame),pixels=bytes2hex(vec(v.frame)),v.actions,v.history)
                        (;digest=first(key),query=wire_state(after),candidates=wire_state.(states[bucket]),
                            position,training=choice.model.rule.training_event)
                    end
                end
                target = if isnothing(position)
                    push!(states,after)
                    push!(histories,successor.state_history)
                    push!(bucket,length(states))
                    length(states)
                else
                    bucket[position]
                end
                edges[(index,action)] = ProjectedEdge(target,rule,choice.expected)
                refs=Set([rule;contract.coverage.reads])
                for ref in contract.coverage.reads
                    model_versions[ref]=ref
                end
                effects[(index,action)] = SuccessorScope(Set([target]),proven,contract.coverage.frame_complete &&
                    contract.coverage.action_complete,refs)
            end
        end
        index += 1
    end
    # Equal digest and pixel count can describe different two-dimensional views.
    # Keep the original observation token for ordinary frames and distinguish
    # an actual content collision without splitting histories of the same image.
    observations=Dict{Int,Set{String}}()
    exemplars=Dict{String,Vector{Int}}()
    for (i,state) in enumerate(states)
        digest=frame_key(state.frame)
        bucket=get!(Vector{Int},exemplars,digest)
        hit=findfirst(other->states[other].frame==state.frame,bucket)
        if isnothing(hit)
            push!(bucket,i)
            label=length(bucket)==1 ? digest : string(digest,"/",length(bucket))
        else
            label=only(observations[bucket[hit]])
            label=first(split(label,"/history-";limit=2))
        end
        version=planning_history_version(histories[i])
        isnothing(version) || (label=string(label,"/history-",version))
        observations[i]=Set([label])
    end
    model = PlanningModel(Set(1:length(states)),enabled,effects,observations,model_versions)
    for state in setdiff(model.states,union(expanded,goals))
        push!(gaps,(;state,action=nothing,reason="unexpanded_task_frontier"))
    end
    return GoalProjection(model,states,edges,goals,gaps,work,obs.levels_completed)
end

# Project witnessed component correspondences, preserving every candidate for
# a repeated role. Addresses are refinements within the current public frame.
# Absolute positions are omitted provisionally and tested by all interventions.
function projected_roles(frame)
    roles = Dict{String,Vector{Pixel}}()
    measurements = Tuple{UInt8,Int}[]
    for shape in public_components(frame)
        push!(measurements,(first(shape)[3],length(shape)))
        ref = semantic_hash(shape_template(shape))
        push!(get!(Vector{Pixel},roles,ref),anchor(shape))
    end
    return (;roles,observation=semantic_hash([size(frame),sort!(measurements)]))
end

function search_observed_goal(knowledge,obs,history,goal,history_width,max_action_coordinates,command;
                              meters=(),state_history=nothing,history_agenda=nothing)
    projection = project_goal_model(knowledge,obs,last(history,min(history_width,length(history))),
        goal,history_width,max_action_coordinates;meters,state_history,history_agenda)
    role_maps = Dict{String,NamedTuple}()
    for (i,state) in enumerate(projection.states)
        label = only(projection.model.observations[i])
        get!(role_maps,label) do
            roles=projected_roles(state.frame)
            version=get(projection.model.versions,planning_history_dependency(i),nothing)
            isnothing(version) ? roles : merge(roles,(observation=semantic_hash([roles.observation,version]),))
        end
    end
    function failed_mapping(w)
        peer = w.source == w.left ? w.right : w.left
        for command in sort!(collect(w.actions);by=repr)
            push!(projection.gaps,(state=w.source,action=command,reason="abstract_intervention_disagreement",
                other=peer,history=projection.states[w.source].history,other_history=projection.states[peer].history,
                query=w.query,roles=role_maps[only(projection.model.observations[w.source])].roles,
                other_roles=role_maps[only(projection.model.observations[peer])].roles))
        end
    end
    learned = abstraction_queries(knowledge.projections,obs,projection.states)
    for event in learned.reads
        projection.model.versions[event] = semantic_hash(knowledge.projections.abstraction_trials[event])
    end
    solved = solve_policy(projection.model,Set([1]),projection.goals;on_revision=failed_mapping,
        observation=o->role_maps[o].observation,queries=learned.queries,query_reads=learned.reads)
    cursor = nothing
    certified = isnothing(solved.policy) || isnothing(solved.policy.action) ||
        finite_policy_certificate(projection.model,solved.policy,Set([1]),projection.goals)
    if !certified
        push!(projection.gaps,(state=1,action=solved.policy.action,reason="unproved_sequential_interface"))
    end
    if certified && !isnothing(solved.policy) && !isnothing(solved.policy.action)
        index = index_observed_policy(projection,solved.policy,command)
        refs = Set(ref for model in knowledge.active for ref in model.rule.references
            if haskey(solved.policy.dependencies,model.rule.id))
        cursor = GoalCursor(projection,solved.policy,command,1,index,sort!(collect(refs)))
    end
    status = !certified || isnothing(solved.policy) && !isempty(projection.gaps) ? "incomplete" : solved.status
    return (;cursor,projection,status,search_work=solved.work,role_maps,learned=learned.reads,
        abstraction=get(solved,:abstraction,nothing))
end

function live_goal_step(cursor::GoalCursor, knowledge, decision, obs)
    p = cursor.projection
    state = p.states[cursor.state]
    plan_ref("pending_action",cursor.root_command,cursor.state) ∉ cursor.index.invalid ||
        return (reason="invalidated_suffix",item=nothing)
    state.frame == last(obs.frames) && state.actions == sort(obs.available_actions) &&
        obs.levels_completed == p.level ||
        return (reason="public_observation_changed",item=nothing)
    version=get(p.model.versions,planning_history_dependency(cursor.state),nothing)
    isnothing(version) || version==planning_history_version(get(decision,:state_history,nothing)) ||
        return (reason="public_history_changed",item=nothing)
    active = Dict(item.rule.id=>active_id(item) for item in knowledge.active)
    evidence=Set(ref for scope in values(knowledge.projections.scopes) for trial in scope.trials
        for ref in (trial.before_ref,trial.event))
    for ref in keys(cursor.node.dependencies)
        ref in evidence && (active[ref]=ref)
        fact = get(knowledge.projections.abstraction_trials,ref,nothing)
        isnothing(fact) || (active[ref] = semantic_hash(fact))
    end
    all(get(active,rule,nothing) == version for (rule,version) in cursor.node.dependencies) ||
        return (reason="dependency_changed",item=nothing)
    edge = p.edges[(cursor.state,cursor.node.action)]
    selected = findfirst(decision.ranked) do item
        action_key(item.action) == cursor.node.action && !isnothing(item.chosen) &&
            item.chosen.model.rule.id == edge.rule && item.chosen.expected == edge.expected
    end
    isnothing(selected) && return (reason="live_binding_unproved",item=nothing)
    chosen = decision.ranked[selected]
    projected = chosen.projection
    projected == p.states[edge.target].frame || return (reason="frame_patch_changed",item=nothing)
    return (reason="ready",item=chosen)
end

function confirm_goal_step(cursor::GoalCursor, obs, assessment;state_history=nothing)
    p = cursor.projection
    edge = p.edges[(cursor.state,cursor.node.action)]
    after = p.states[edge.target]
    needed = keys(edge.expected)
    if !any(key->get(assessment.assessments,key,"unknown") == "refuted",needed) &&
            any(key->get(assessment.assessments,key,"unknown") != "supported",needed)
        return (status="suspended_unobserved_query",next=nothing,invalidation=nothing)
    end
    if any(key->get(assessment.assessments,key,"unknown") == "refuted",needed) || last(obs.frames) != after.frame
        binding_conflict = any(startswith(query,"selection-") && result == "refuted"
            for (query,result) in assessment.assessments)
        return (status="withdrawn_after_feedback",next=nothing,
            invalidation=goal_invalidation!(cursor,binding_conflict ? "binding" : "relation"))
    end
    if obs.state == "GAME_OVER" || (obs.state == "WIN" && edge.target ∉ p.goals) ||
        (obs.state != "WIN" && (sort(obs.available_actions) != after.actions || obs.levels_completed != p.level))
        return (status="withdrawn_public_transition",next=nothing,
            invalidation=goal_invalidation!(cursor,"condition"))
    end
    history=get(p.model.versions,planning_history_dependency(edge.target),nothing)
    if !isnothing(history) && history!=planning_history_version(state_history)
        return (status="withdrawn_public_history",next=nothing,invalidation=goal_invalidation!(cursor,"condition"))
    end
    live = continue_policy(p.model,cursor.node,only(p.model.observations[edge.target]),Set([edge.target]))
    live.status == "ready" || return (status=live.status,next=nothing,
        invalidation=live.status == "achieved" ? nothing : goal_invalidation!(cursor,"condition"))
    return (status="supported",invalidation=nothing,
        next=GoalCursor(p,live.policy,cursor.root_command,edge.target,cursor.index,cursor.definitions))
end

function projected_trace(cursor::GoalCursor)
    trace = []
    p = cursor.projection
    id = cursor.state
    node = cursor.node
    while !isnothing(node.action)
        action = node.action
        edge = p.edges[(id,action)]
        push!(trace,Dict("before"=>id,"after"=>edge.target,"action"=>action,
            "rule"=>edge.rule,"expected"=>edge.expected))
        id = edge.target
        node = only(values(node.branches))
    end
    return trace
end

function public_mapping_record(view,role_maps,learned;observation_query="public_component_color_and_size")
    return Dict("alpha"=>[Dict("state"=>s,"class"=>c) for (s,c) in sort!(collect(view.alpha);by=first)],
            "rho"=>[Dict("state"=>s,"operation"=>op,"commands"=>sort!(collect(actions)))
                for ((s,op),actions) in sort!(collect(view.rho);by=first)],
            "claimed_queries"=>["goal_membership",observation_query,"intervention_image"],
            "candidate_omissions"=>["absolute_positions","component_identity","history"],
            "refined_with"=>learned,
            "proof_scope"=>"declared_task_model","certificate"=>get(view,:task_scope,nothing),"definition_reads"=>sort!(collect(view.reads)),
            "role_refinements"=>role_maps,
            "quotient"=>[(;class=c,observations=view.quotient.observations[c],
                operations=[(;operation=op,targets=transition_view(view.quotient,c,op).states)
                    for op in sort!(collect(view.quotient.enabled[c]))])
                for c in sort!(collect(view.quotient.states))])
end

function public_projection_record(result)
    p=result.projection
    view=get(result,:abstraction,nothing)
    mapping=isnothing(view) ? nothing : public_mapping_record(view,get(result,:role_maps,Dict()),get(result,:learned,String[]))
    return Dict("status"=>result.status,"scope"=>"observed_frame_patches","abstraction"=>mapping,
        "projection_work"=>p.work,"search_work"=>result.search_work,"gaps"=>p.gaps,
        "expanded_states"=>sort!(collect(setdiff(keys(p.model.enabled),p.goals))),
        "frontier_states"=>sort!(collect(setdiff(p.model.states,keys(p.model.enabled)))),
        "states"=>[Dict("id"=>i,"frame_sha256"=>frame_key(state.frame),
            "actions"=>state.actions,"goal"=>(i in p.goals),"shape"=>size(state.frame),"history"=>state.history,
            "observation"=>only(p.model.observations[i])) for (i,state) in enumerate(p.states)],
        "edges"=>[Dict("before"=>index,"action"=>action,"after"=>edge.target,
            "rule"=>edge.rule,"expected"=>edge.expected,
            "reads"=>sort!(collect(transition_view(p.model,index,action).dependencies)))
            for ((index,action),edge) in sort!(collect(p.edges);by=first)],
        "steps"=>isnothing(result.cursor) ? [] : projected_trace(result.cursor),
        "readers"=>isnothing(result.cursor) ? Dict() :
            Dict(key=>sort!(collect(value)) for (key,value) in result.cursor.index.readers))
end

"""Lift an intervention witness (or its first required preparation) to a legal
candidate at the current dispatch point. No cursor is consumed during preview.
"""
function abstraction_experiment(projection,decision,goal;knowledge=nothing,obs=nothing)
    for gap in projection.gaps
        gap.reason=="joint_interface_recheck" && gap.issue.reason==:contradictory_pixel_writes || continue
        command=gap.action
        if gap.state!=1
            path=solve_policy(projection.model,Set([1]),Set([gap.state]);abstract=false)
            (isnothing(path.policy) || isnothing(path.policy.action)) && continue
            command=path.policy.action
        end
        ranked=findfirst(row->action_key(row.action)==command,decision.ranked)
        isnothing(ranked) && continue
        issue=gap.issue
        x,y=issue.detail.point
        predicted_values=[last(issue.detail.first),last(issue.detail.other)]
        frame=projection.states[gap.state].frame
        before=frame_key(frame)
        question=semantic_hash([issue.rule,issue.version,issue.source,gap.action,before,[x,y],predicted_values])
        if !isnothing(knowledge) && any(r->r["question"]==question && r["status"]=="resolved",
                values(knowledge.projections.abstraction_trials))
            continue
        end
        obligation=Dict{String,Any}(goal_query_record(goal))
        get!(() -> semantic_hash(obligation),obligation,"definition")
        return (item=merge(decision.ranked[ranked],(reason="test_joint_interface",)),cursor=nothing,
            note=Dict("operation"=>"test_joint_interface","status"=>"experimental","goal"=>obligation,
                "phase"=>gap.state==1 ? "intervention" : "preparation","event_reads"=>[issue.source],
                "definition_reads"=>[issue.version],"question"=>question,"command"=>gap.action,
                "before"=>before,"point"=>[x,y],"competing_values"=>predicted_values,"rule"=>issue.rule,
                "version"=>issue.version,"history"=>projection.states[gap.state].history))
    end
    witnesses = filter(g->g.reason=="abstract_intervention_disagreement",projection.gaps)
    sort!(witnesses;by=g->(g.state!=1,g.state,repr(g.action)))
    for witness in witnesses
        action = witness.action
        if witness.state != 1
            route = solve_policy(projection.model,Set([1]),Set([witness.state]);abstract=false)
            (isnothing(route.policy) || isnothing(route.policy.action)) && continue
            action = route.policy.action
        end
        ranked = findfirst(row->action_key(row.action)==action,decision.ranked)
        isnothing(ranked) && continue
        states = (witness.state,witness.other)
        comparisons = [begin
            scope = transition_view(projection.model,s,witness.action)
            Dict("state"=>s,"before"=>frame_key(projection.states[s].frame),"history"=>projection.states[s].history,
                "public_roles"=>projected_roles(projection.states[s].frame).roles,"domain"=>string(scope.domain),
                "versions"=>Dict(ref=>projection.model.versions[ref] for ref in scope.dependencies),
                "complete"=>scope.complete,"reads"=>sort!(collect(scope.dependencies)),
                "frames"=>sort!(unique([frame_key(projection.states[t].frame) for t in scope.states])))
        end for s in states]
        obligation = Dict{String,Any}(goal_query_record(goal))
        get!(() -> semantic_hash(obligation),obligation,"definition")
        reads = sort!(unique([ref for row in comparisons for ref in row["reads"]]))
        events = String[]
        if !isnothing(knowledge)
            append!(events,[a.rule.training_event for a in knowledge.active if a.rule.id in reads])
        end
        question = semantic_hash([obligation["definition"],witness.action,comparisons])
        if !isnothing(knowledge) && !isnothing(obs) && any(r->r["question"]==question &&
                r["game"]==obs.game_id && r["level"]==obs.levels_completed && r["status"]=="resolved",
                values(knowledge.projections.abstraction_trials))
            continue
        end
        return (item=merge(decision.ranked[ranked],(reason="abstract_intervention_disagreement",)),cursor=nothing,
            note=Dict("operation"=>"test_control_abstraction","status"=>"experimental","goal"=>obligation,
                "phase"=>witness.state==1 ? "intervention" : "preparation","event_reads"=>unique(events),
                "definition_reads"=>reads,"question"=>question,
                "witness_state"=>witness.state,"competing_state"=>witness.other,"command"=>witness.action,
                "comparisons"=>comparisons))

    end
    return nothing
end

function choose_observed_goal_step(rec,knowledge,goal,history,decision,pending,max_action_coordinates;meters=(),history_agenda=nothing)
    note = Dict{String,Any}("operation"=>"search_observed_goal","status"=>"unbound_observed_goal")
    isnothing(goal) && return (item=nothing,cursor=nothing,note)
    if !isnothing(pending)
        checked = live_goal_step(pending,knowledge,decision,rec.observation)
        note["status"] = checked.reason
        note["parent_command"] = pending.root_command
        if !isnothing(checked.item)
            note["operation"] = "revalidate_goal_suffix"
            return (item=merge(checked.item,(reason="revalidated_goal_policy",)),cursor=pending,note)
        end
        note["withdrawn_suffix"] = checked.reason
        note["invalidation"] = goal_invalidation!(pending,"condition")
    end
    history_width = goal_history_width(knowledge)
    id = command_id(rec.next_sequence)
    result = search_observed_goal(knowledge,rec.observation,history,goal,history_width,max_action_coordinates,id;
        meters,state_history=get(decision,:state_history,nothing),history_agenda)
    proof = public_projection_record(result)
    proof["before_ref"] = rec.before_ref
    proof["goal"] = goal_query_record(goal)
    proof["history_width"] = history_width
    atomic_json(store_path(rec.store,"plans",id * ".json"),proof)
    note["status"] = result.status
    note["artifact"] = "plans/" * id * ".json"
    distinction = abstraction_experiment(result.projection,decision,goal;knowledge,obs=rec.observation)
    if isnothing(result.cursor)
        isnothing(distinction) || return (item=distinction.item,cursor=nothing,note=distinction.note,distinction)
        experiment = choose_goal_experiment(goal,knowledge,rec.observation,history,decision,
            max_action_coordinates,meters)
        return isnothing(experiment) ? (item=nothing,cursor=nothing,note) :
            (item=experiment.item,cursor=nothing,note=experiment.note)
    end
    checked = live_goal_step(result.cursor,knowledge,decision,rec.observation)
    if isnothing(checked.item)
        note["status"] = checked.reason
        return (item=nothing,cursor=nothing,note)
    end
    note["operation"] = "freeze_observed_goal_policy"
    note["status"] = "ready"
    note["dependencies"] = result.cursor.node.dependencies
    return (item=merge(checked.item,(reason="observed_goal_policy",)),cursor=result.cursor,note,distinction)
end

function abstraction_separator(rows)
    left,right = rows
    a,b = left["history"],right["history"]
    for k in 1:max(length(a),length(b))
        u,v = last(a,min(length(a),k)),last(b,min(length(b),k))
        u == v || return Dict("kind"=>"history_suffix","width"=>k,"value"=>u)
    end
    # A relative role correspondence can still have multiple public anchors.
    # Preserve the complete anchor set of the first observable distinction.
    for role in sort!(collect(union(keys(left["public_roles"]),keys(right["public_roles"]))))
        u = get(left["public_roles"],role,())
        v = get(right["public_roles"],role,())
        u == v || return Dict("kind"=>"role_anchors","role"=>role,"value"=>collect(u))
    end
    return nothing
end

function observe_abstraction_trial!(memory, note, command, event, before, after, history)
    if !isnothing(note) && get(note,"operation",nothing)=="test_joint_interface"
        get(note,"phase",nothing)=="intervention" && Tuple(note["command"])==action_key(command) || return nothing
        return get!(memory.abstraction_trials,event) do
            x,y=note["point"]
            frame=last(after.frames)
            current=frame_key(last(before.frames))==note["before"] &&
                last(history,min(length(history),length(note["history"])))==note["history"]
            readable=current && query_window(receipt_query_boundary(before,after),:final,-1).readable &&
                checkbounds(Bool,frame,y+1,x+1)
            raw=readable ? Int(frame[y+1,x+1]) : nothing
            verdicts=[isnothing(raw) ? "unknown" : raw==v ? "compatible" : "counterexample" for v in note["competing_values"]]
            Dict{String,Any}("operation"=>"test_joint_interface","question"=>note["question"],"event"=>event,
                "game"=>before.game_id,"level"=>before.levels_completed,"command"=>action_key(command),"before"=>note["before"],
                "history"=>note["history"],"rule"=>note["rule"],"version"=>note["version"],"point"=>note["point"],
                "predictions"=>note["competing_values"],"after"=>frame_key(frame),"raw"=>raw,"verdicts"=>verdicts,
                "status"=>readable ? "resolved" : "unresolved","separator"=>nothing)
        end
    end
    (isnothing(note) || get(note,"operation","")!="test_control_abstraction" ||
        get(note,"phase","")!="intervention" || Tuple(note["command"])!=action_key(command)) && return nothing
    comparisons = note["comparisons"]
    actual = frame_key(last(after.frames))
    record = get!(memory.abstraction_trials,event) do
        source = first(comparisons)
        public_before = frame_key(last(before.frames))
        context = collect(source["history"])
        prefix = last(history,min(length(history),length(context)))
        verdicts = [begin
            if public_before != source["before"] || prefix != context || row["domain"] != string(proven)
                "unknown"
            elseif actual in row["frames"]
                "compatible"
            elseif row["complete"]
                "counterexample"
            else
                "unknown"
            end
        end for row in comparisons]
        resolved = "counterexample" in verdicts && "unknown" ∉ verdicts
        separator = resolved && verdicts[1] == "compatible" ? abstraction_separator(comparisons) : nothing
        Dict{String,Any}("question"=>note["question"],"game"=>before.game_id,"level"=>before.levels_completed,
            "event"=>event,"before"=>public_before,"after"=>actual,"command"=>collect(note["command"]),
            "history"=>context,"comparisons"=>deepcopy(comparisons),"verdicts"=>verdicts,
            "status"=>resolved ? "resolved" : "open","separator"=>separator)
    end
    return record
end

function abstraction_queries(memory,obs,states)
    queries,reads = Dict{Int,Bool}[],String[]
    known = Set{String}()
    for (event,row) in sort!(collect(memory.abstraction_trials);by=first)
        row["game"]==obs.game_id && row["level"]==obs.levels_completed || continue
        feature = row["separator"]
        isnothing(feature) && continue
        key = semantic_hash(feature)
        key in known && continue
        push!(known,key)
        query = Dict{Int,Bool}()
        for (i,state) in pairs(states)
            query[i] = if feature["kind"]=="history_suffix"
                width = feature["width"]
                last(state.history,min(width,length(state.history))) == feature["value"]
            else
                anchors = get(projected_roles(state.frame).roles,feature["role"],Pixel[])
                Tuple.(anchors) == Tuple.(feature["value"])
            end
        end
        push!(queries,query)
        push!(reads,event)
    end
    return (;queries,reads)
end

function disproved_projection(memory,obs,state,action,rule,version,frame)
    for (event,row) in memory.abstraction_trials
        get(row,"operation",nothing)=="test_joint_interface" && continue
        first(row["verdicts"])=="counterexample" || continue
        row["game"]==obs.game_id && row["level"]==obs.levels_completed && action==Tuple(row["command"]) || continue
        source = first(row["comparisons"])
        get(source["versions"],rule,nothing) == version || continue
        past = row["history"]
        frame_key(state.frame) == row["before"] && last(state.history,min(length(state.history),length(past)))==past &&
            frame_key(frame) in source["frames"] && return event
    end
    return nothing
end

"""Describe the evidence needed by this particular goal or program step."""
function describe_control_evidence(owner,item,use,choice,indices,missing,frame)
    ports=[(;port=i,channel=isnothing(choice.fragments[i]) ? nothing : scope_key(choice.fragments[i]),
        input=isnothing(choice.fragments[i]) ? nothing : program_input(choice.fragments[i])) for i in indices]
    reads=unique([r for i in indices for r in get(something(choice.fragments[i],(;)),:reads,())])
    outputs=NamedTuple[]
    # A resource limit concerns the actual successor of a calibrated public meter.
    # A receipt about that successor cannot discharge an unbound input role.
    if missing==:resource_output
        required=[r.port for r in ports if choice.fragments[r.port].family==:measurement]
        for q in required_effect_queries(choice,required,item.action)
            push!(outputs,(;q.port,q.channel,q.query_ref,q.definition,q.definition_version,q.semantic_digest))
        end
    end
    roles=NamedTuple[]
    if missing==:role_binding && !isnothing(frame)
        for i in indices
            part=choice.fragments[i]
            isnothing(part) && break
            cells=get(part,:token_support,nothing)
            isnothing(cells) && (cells=get(part,:basis,nothing))
            cells isa AbstractVector && !isempty(cells) && all(c->c isa ColorCell,cells) || break
            all(c->checkbounds(Bool,frame,c[2]+1,c[1]+1),cells) || break
            support=sort!(unique(cells))
            push!(roles,(;port=i,channel=scope_key(part),support,
                prior=[frame[y+1,x+1] for (x,y,_) in support]))
        end
        length(roles)==length(indices) || empty!(roles)
    end
    return (;owner,subject=use,missing,ports,outputs,roles,reads,wake=:recheck_bound_control_proof)
end
