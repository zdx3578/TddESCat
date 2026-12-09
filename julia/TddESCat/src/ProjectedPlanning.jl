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
                                     action=nothing,public_input=nothing,forecasts=(),review_successors=false,
                                     state_history=nothing)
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
    empty_result=(frame=nothing,contract=nothing,probe=nothing,conflict=false,conflicts,review=nothing)
    isempty(choices) && return merge(empty_result,(choice=nothing,))
    outcomes=NamedTuple[]
    known=Tuple{NamedTuple,NamedTuple}[]
    kept_versions=String[]
    scope = if review_successors && !isnothing(public_input) && !isnothing(action)
        ProjectedState(frame,sort(public_input.available_actions),collect(history))
    end
    for choice in choices
        contract=projected_contract(memory,choice,frame,history;action,public_input,conflicts)
        if !isnothing(scope) && projection_allowed(contract;require_actions=true)
            successor=observable_successor(contract.frame,contract.coverage.next_actions)
            event=disproved_projection(memory,public_input,scope,action_key(action),contract.rule,contract.mechanism,
                contract.frame;next_actions=successor.actions,state_history,verified=true)
            push!(outcomes,(;contract.rule,mechanism=contract.mechanism,successor,event))
            isnothing(event) || continue
        end
        push!(kept_versions,active_id(choice.model))
        isnothing(contract) || push!(known,(choice,contract))
    end
    review = if length(kept_versions)<length(choices)
        (;action,game=public_input.game_id,level=public_input.levels_completed,
            before=frame_key(frame),shape=size(frame),scope.actions,scope.history,
            history_version=planning_history_version(qualified_history_read(state_history)),outcomes,selected=nothing)
    end
    isempty(known) && return merge(empty_result,(choice=first(choices),review))
    chosen,base=first(known)
    coverage=base.coverage
    consensus=copy(coverage.known_pixels)
    for (_,p) in Iterators.drop(known,1)
        filter!(consensus) do pixel
            x,y=pixel
            pixel in p.coverage.known_pixels && p.frame[y+1,x+1]==base.frame[y+1,x+1]
        end
    end
    unresolved=!isempty(open) || length(known)!=length(kept_versions)
    full=!unresolved && all(row->projection_allowed(last(row)),known)
    disagreement=full && any(row->last(row).frame!=base.frame,known)
    actions=all(row->last(row).coverage.action_complete && last(row).coverage.next_actions==coverage.next_actions,known)
    combined=merge(coverage,(frame_complete=full && !disagreement,action_complete=!unresolved && actions,
        next_actions=!unresolved && actions ? coverage.next_actions : nothing,
        known_pixels=unresolved ? Pixel[] : consensus,open_models=unique(open),
        reads=unique([ref for (_,p) in known for ref in p.coverage.reads]),
        model_versions=kept_versions))
    contract=merge(base,(coverage=combined,))
    if !isnothing(review)
        selected=projection_allowed(contract;require_actions=true) ?
            first(r for r in outcomes if r.rule==contract.rule && r.mechanism==contract.mechanism && isnothing(r.event)) : nothing
        review=merge(review,(;selected))
        contract=merge(contract,(successor_review=review,))
    end
    return (choice=chosen,frame=combined.frame_complete ? contract.frame : nothing,contract,
        probe=(chosen,contract),conflict=disagreement,conflicts,review)
end

projection_review_reads(review)=isnothing(review) ? String[] :
    unique(String[r.event for r in review.outcomes if !isnothing(r.event)])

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
    reads=projection_review_reads(get(contract,:successor_review,nothing))
    isempty(reads) || (coverage=merge(coverage,(reads=union(coverage.reads,reads),)))
    isnothing(next_history) || (coverage=merge(coverage,(reads=union(coverage.reads,next_history.reads),)))
    return merge(projected,(state_history=next_history,coverage=coverage))
end

planning_history_open(cell) = !isnothing(cell) && isnothing(qualified_history_read(cell))

goal_reads_history(goal) = goal isa PublicPreparation && goal.condition.kind==:interface_query &&
    get(goal.condition.query,"kind",nothing)=="history_cell"

function forecast_program(knowledge,obs,history,cursor,coordinates,meters,accepts,reaches,steps_available;
                          state_history=nothing,history_agenda=nothing,effect_evidence=(;),guard_source=nothing)
    draft = ProgramCursor(cursor.program,cursor.next_step,copy(cursor.outputs))
    merge!(draft.substitution,cursor.substitution)
    observation = obs
    sequence = NamedTuple[]
    previous = last(obs.frames)
    width = goal_history_width(knowledge)
    recent = copy(history)
    for i in 1:min(steps_available,length(draft.program.steps)-draft.next_step+1)
        source = i==1 ? guard_source : nothing
        decision = ranked_public_actions(knowledge,observation,recent,Dict{ConcreteAction,Int}(),
            coordinates;composing=true,programs_pending=true,program_cursor=draft,meters,state_history,
            guard_source=source,effect_evidence...)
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
                      spatial_choice,primitive_limit,primitive;state_history=nothing,history_agenda=nothing,
                      effect_evidence=(;),guard_source=nothing)
    left = length(cursor.program.steps)-cursor.next_step+1
    if !isnothing(goal)
        path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
            (_,_,_,_)->true,(_,after)->all(==(proven),projected_goal_relations(goal,after)),min(left,primitive_limit);
            state_history,history_agenda,effect_evidence,guard_source)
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
            establishes_tail,min(left,primitive_limit);state_history,history_agenda,effect_evidence,guard_source)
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
            (_,after)->locate_role(after.frame,spatial.role) in anchors,left;
            state_history,history_agenda,effect_evidence,guard_source)
        isnothing(path) && return nothing
        return (contract="observed_route_waypoint",target=locate_role(last(path).frame,spatial.role),role=copy(spatial.role),path,
            continuation=nothing)
    end
    return nothing
end

function projected_effect_proofs(choice)
    proofs=NamedTuple[(;q.port,q.channel,q.definition,q.qualification,q.definition_version,q.semantic_digest,
        q.output_reads,q.control_validation)
        for q in values(get(choice,:proofs,(;))) if hasproperty(q,:control_validation)]
    return sort!(proofs;by=q->q.port)
end

function goal_program_record(forecast)
    steps=map(forecast.path) do step
        record=Dict("action"=>step.item.action,"frame_sha256"=>frame_key(step.frame),
            "mechanism"=>active_id(step.item.chosen.model),"queries"=>step.item.chosen.expected,
            "history"=>get(step.item,:state_history,nothing),"successor_history"=>step.successor.state_history,
            "next_action_domain"=>step.successor.available_actions,"successor_reads"=>step.successor.coverage.reads)
        proofs=projected_effect_proofs(step.item.chosen)
        isempty(proofs) || (record["control_proofs"]=proofs)
        projection=step.item.projection_contract
        hasproperty(projection,:receipt_successor) && (record["receipt_successor"]=projection.receipt_successor)
        return record
    end
    return Dict("contract"=>forecast.contract,"target"=>forecast.target,"role"=>forecast.role,
        "continuation"=>forecast.continuation,
        "regression"=>get(forecast,:regression,nothing),"steps"=>steps)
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
    control_proofs::Vector{NamedTuple}
    receipt_successor::Union{Nothing,NamedTuple}
end

ProjectedEdge(target,rule,expected,proofs=NamedTuple[]) = ProjectedEdge(target,rule,expected,proofs,nothing)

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

const PROJECTED_REFUTATION_PREFIX = "projection-refutation:"
projected_refutation_dependency(event) = PROJECTED_REFUTATION_PREFIX * event
projected_refutation_event(ref) =
    startswith(ref,PROJECTED_REFUTATION_PREFIX) ? chopprefix(ref,PROJECTED_REFUTATION_PREFIX) : nothing

function projected_receipt_dependencies(versions)
    return String[something(projected_refutation_event(ref),ref) for (ref,version) in versions
        if ref==version || startswith(ref,PROJECTED_REFUTATION_PREFIX)]
end

function projected_refutation_version(memory,event)
    row=get(memory.abstraction_trials,event,nothing)
    isnothing(row) && return nothing
    fact=projection_refutation(memory,row)
    return isnothing(fact) ? nothing : semantic_hash(fact)
end

function projected_edge_dependencies!(versions,memory,rule,contract)
    refs=Set([rule;contract.coverage.reads])
    for ref in contract.coverage.reads
        versions[ref]=ref
    end
    for event in projection_review_reads(get(contract,:successor_review,nothing))
        ref=projected_refutation_dependency(event)
        get!(versions,ref) do
            version=projected_refutation_version(memory,event)
            isnothing(version) && error("Projected edge lost its confirmed successor refutation")
            version
        end
        push!(refs,ref)
    end
    return refs
end

function planning_history_version(cell)
    isnothing(cell) && return nothing
    binding=history_read_binding(cell)
    return semantic_hash(isnothing(binding) ? (cell.definition,nothing) : binding)
end

function project_goal_model(knowledge,obs,history,goal,history_width,max_action_coordinates;
                            meters=(),state_history=nothing,history_agenda=nothing,effect_evidence=(;),
                            require_goal_action=false)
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
        achieved=all(==(proven),facts) && (!require_goal_action || goal.outcome_action["id"] in state.actions)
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
                max_action_coordinates;composing=true,meters,state_history=current_history,effect_evidence...)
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
                    review=item.successor_review
                    if isnothing(review)
                        reason = isnothing(choice) ? item.reason : "unproved_frame_projection"
                        push!(gaps,(state=index,action,reason))
                    else
                        push!(gaps,(state=index,action,reason="refuted_abstract_prediction",review))
                    end
                    continue
                end
                rule = choice.model.rule.id
                failed = !get(effect_evidence,:review_successors,false) ?
                    disproved_projection(knowledge.projections,obs,state,action,rule,model_versions[rule],predicted;
                        next_actions=contract.coverage.next_actions,state_history=current_history) : nothing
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
                edges[(index,action)] = ProjectedEdge(target,rule,choice.expected,projected_effect_proofs(choice),
                    get(contract,:receipt_successor,nothing))
                refs=projected_edge_dependencies!(model_versions,knowledge.projections,rule,contract)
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

function record_projection_abstraction_gap!(projection,role_maps,witness)
    source=witness.source
    peer=source==witness.left ? witness.right : witness.left
    reason=isempty(witness.actions) ? string(witness.reason) : "abstract_intervention_disagreement"
    commands=isempty(witness.actions) ? (nothing,) : sort!(collect(witness.actions);by=repr)
    for command in commands
        gap=(state=source,action=command,reason,other=peer,
            history=projection.states[source].history,other_history=projection.states[peer].history,
            query=witness.query,roles=role_maps[only(projection.model.observations[source])].roles,
            other_roles=role_maps[only(projection.model.observations[peer])].roles)
        gap in projection.gaps || push!(projection.gaps,gap)
    end
    return nothing
end

function search_observed_goal(knowledge,obs,history,goal,history_width,max_action_coordinates,command;
                              meters=(),state_history=nothing,history_agenda=nothing,effect_evidence=(;),
                              require_goal_action=false)
    projection = project_goal_model(knowledge,obs,last(history,min(history_width,length(history))),
        goal,history_width,max_action_coordinates;meters,state_history,history_agenda,effect_evidence,require_goal_action)
    role_maps = Dict{String,NamedTuple}()
    for (i,state) in enumerate(projection.states)
        label = only(projection.model.observations[i])
        get!(role_maps,label) do
            roles=projected_roles(state.frame)
            version=get(projection.model.versions,planning_history_dependency(i),nothing)
            isnothing(version) ? roles : merge(roles,(observation=semantic_hash([roles.observation,version]),))
        end
    end
    learned = abstraction_queries(knowledge.projections,obs,projection.states)
    for event in learned.reads
        projection.model.versions[event] = semantic_hash(knowledge.projections.abstraction_trials[event])
    end
    solved = solve_policy(projection.model,Set([1]),projection.goals;
        on_revision=w->record_projection_abstraction_gap!(projection,role_maps,w),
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
    unresolved=any(g->g.reason!="query_disagreement",projection.gaps)
    status = !certified || isnothing(solved.policy) && unresolved ? "incomplete" : solved.status
    return (;cursor,projection,status,search_work=solved.work,role_maps,learned=learned.reads,
        abstraction=get(solved,:abstraction,nothing))
end

function projected_qualification_change(cursor::GoalCursor,feedback,sequences)
    state,node=cursor.state,cursor.node
    while !isnothing(node.action)
        edge=cursor.projection.edges[(state,node.action)]
        for proof in edge.control_proofs
            row=get(feedback,(proof.definition,proof.qualification),nothing)
            current=effect_control_support(row)
            validation=typed_output_revalidation(feedback,proof.definition,proof.qualification,proof.output_reads,sequences;
                include_head=REVALIDATE_TYPED_OUTPUT_HEAD[])
            if current!=proof.control_validation || !isempty(validation.pending)
                return (;state,action=node.action,proof,current,refutations=validation.pending,
                    withdrawal=effect_qualification_withdrawal(feedback,proof.definition,proof.qualification))
            end
        end
        state,node=edge.target,only(values(node.branches))
    end
    return nothing
end

function recheck_receipt_successors(cursor::GoalCursor,obs,read_successor)
    state,node=cursor.state,cursor.node
    p=cursor.projection
    evidence=Set{String}()
    while !isnothing(node.action)
        edge=p.edges[(state,node.action)]
        witness=edge.receipt_successor
        if !isnothing(witness)
            before=p.states[state]
            input=(;game_id=obs.game_id,levels_completed=p.level,frames=[before.frame],available_actions=before.actions)
            latest=isnothing(read_successor) ? nothing : read_successor(input,concrete_action(node.action),witness.history)
            target=p.states[edge.target]
            if isnothing(latest) || latest.frame!=target.frame || latest.actions!=target.actions ||
                    !issubset(witness.sources,latest.sources)
                return (;evidence,change=(;state,action=node.action,witness,
                    current=isnothing(latest) ? nothing : latest.sources))
            end
            for row in witness.sources
                push!(evidence,row.before,row.event)
            end
        end
        state,node=edge.target,only(values(node.branches))
    end
    return (;evidence,change=nothing)
end

function live_goal_step(cursor::GoalCursor, knowledge, decision, obs;require_successor=false)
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
    effect_evidence=get(decision,:projected_effect_evidence,(;))
    read_successor=get(effect_evidence,:receipt_successors,nothing)
    observed=recheck_receipt_successors(cursor,obs,read_successor)
    isnothing(observed.change) || return (reason="projected_receipt_successor_changed",item=nothing,receipt_change=observed.change)
    union!(evidence,observed.evidence)
    for ref in keys(cursor.node.dependencies)
        event=projected_refutation_event(ref)
        if !isnothing(event)
            current=projected_refutation_version(knowledge.projections,event)
            isnothing(current) || (active[ref]=current)
            continue
        end
        ref in evidence && (active[ref]=ref)
        fact = get(knowledge.projections.abstraction_trials,ref,nothing)
        isnothing(fact) || (active[ref] = semantic_hash(fact))
    end
    all(get(active,rule,nothing) == version for (rule,version) in cursor.node.dependencies) ||
        return (reason="dependency_changed",item=nothing)
    sequences=get(effect_evidence,:sequence_by_event,nothing)
    effect_change=projected_qualification_change(cursor,knowledge.query_feedback,sequences)
    isnothing(effect_change) || return (reason="projected_effect_qualification_changed",item=nothing,effect_change)
    edge = p.edges[(cursor.state,cursor.node.action)]
    selected = findfirst(decision.ranked) do item
        action_key(item.action) == cursor.node.action && !isnothing(item.chosen) &&
            item.chosen.model.rule.id == edge.rule && item.chosen.expected == edge.expected
    end
    isnothing(selected) && return (reason="live_binding_unproved",item=nothing)
    chosen = decision.ranked[selected]
    projected = chosen.projection
    if isnothing(projected) && (require_successor || !isnothing(edge.receipt_successor))
        contract=live_distinction_projection(knowledge,chosen,obs,state.history)
        projection_allowed(contract;require_actions=true) || return (reason="live_successor_unproved",item=nothing)
        projected=contract.frame
        chosen=merge(chosen,(;projection=projected,projection_contract=contract))
    end
    projected == p.states[edge.target].frame || return (reason="frame_patch_changed",item=nothing)
    if require_successor
        contract=chosen.projection_contract
        projection_allowed(contract;require_actions=true) && contract.rule==edge.rule &&
            contract.coverage.next_actions==p.states[edge.target].actions || return (reason="live_successor_unproved",item=nothing)
    end
    return (reason="ready",item=chosen)
end

function projected_receipt_goal(cursor,item)
    isnothing(cursor) && return nothing
    edge=cursor.projection.edges[(cursor.state,cursor.node.action)]
    projection=get(item,:projection_contract,nothing)
    isnothing(edge.receipt_successor) && return nothing
    hasproperty(projection,:receipt_successor) && projection_allowed(projection;require_actions=true) || return nothing
    return (;cursor.root_command,cursor.state,contract=projection.id,version=projection.version)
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

function projected_trace(cursor::GoalCursor;goal_action=nothing)
    trace = []
    p = cursor.projection
    id = cursor.state
    node = cursor.node
    while !isnothing(node.action)
        action = node.action
        edge = p.edges[(id,action)]
        step=Dict("before"=>id,"after"=>edge.target,"action"=>action,"rule"=>edge.rule,"expected"=>edge.expected)
        isempty(edge.control_proofs) || (step["control_proofs"]=edge.control_proofs)
        isnothing(edge.receipt_successor) || (step["receipt_successor"]=edge.receipt_successor)
        id = edge.target
        node = only(values(node.branches))
        if !isnothing(goal_action)
            successor=p.states[id]
            prepares=isnothing(node.action)
            next_action=prepares ? goal_action : concrete_action(node.action)
            step["successor"]=(;frame=frame_key(successor.frame),shape=size(successor.frame),actions=successor.actions,
                p.level,history_version=get(p.model.versions,planning_history_dependency(id),nothing),next_action,prepares)
        end
        push!(trace,step)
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

function experiment_state(projection,index)
    s=projection.states[index]
    version=get(projection.model.versions,planning_history_dependency(index),nothing)
    return (;id=index,frame=frame_key(s.frame),shape=size(s.frame),actions=s.actions,history=s.history,
        labels=sort!(collect(projection.model.observations[index])),history_version=version)
end

"""Serialize the selected finite policy on its concrete model, including all branches."""
function experiment_policy_record(projection,policy,target)
    model=projection.model
    ids=Dict{Set{Int},Int}()
    nodes=NamedTuple[]
    states=Set{Int}()
    function add(node)
        haskey(ids,node.belief) && return ids[node.belief]
        id=length(nodes)+1
        ids[node.belief]=id
        belief=sort!(collect(node.belief))
        union!(states,belief)
        push!(nodes,(;id))
        branches=[(;label,next=add(node.branches[label])) for label in sort!(collect(keys(node.branches)))]
        rank=isempty(branches) ? 0 : 1 + maximum(nodes[b.next].rank for b in branches)
        scopes = isnothing(node.action) ? [] : map(belief) do s
            scope=transition_view(model,s,node.action)
            versions=Dict(ref=>model.versions[ref] for ref in scope.dependencies)
            (;state=s,targets=sort!(collect(scope.states)),versions)
        end
        nodes[id]=(;id,belief,action=node.action,rank,scopes,branches)
        return id
    end
    root=add(policy)
    return parse_json(canonical_bytes((scope="declared_projected_model",receipt_transition_contract=2,projection.level,target,root,
        states=experiment_state.(Ref(projection),sort!(collect(states))),nodes)))
end

function experiment_reachability(projection,target;depth=nothing,receipt_census=nothing,game=nothing)
    model=projection.model
    goal=Set([target])
    census_cache=Dict{Tuple{Int,ConcreteAction},Union{Nothing,Vector{NamedTuple}}}()
    route=solve_policy(model,Set([1]),goal;abstract=false,depth)
    while !isnothing(route.policy)
        finite_policy_certificate(model,route.policy,Set([1]),goal) ||
            return (;status="uncertified_policy",proof=nothing)
        proof=isnothing(route.policy.action) ? nothing : experiment_policy_record(projection,route.policy,target)
        (isnothing(proof) || isnothing(receipt_census)) && return (;route.status,proof)
        states=Dict(s["id"]=>s for s in proof["states"])
        rejected=Tuple{Int,ConcreteAction}[]
        for node in proof["nodes"], scope in node["scopes"]
            command=Tuple(node["action"])
            key=(scope["state"],command)
            sources=get!(census_cache,key) do
                receipt_census(game,proof["level"],states[scope["state"]],command,[states[t] for t in scope["targets"]])
            end
            if isnothing(sources)
                push!(rejected,key)
            else
                scope["receipts"]=sources
            end
        end
        if isempty(rejected)
            proof["receipt_transition_contract"]=3
            return (;route.status,proof)
        end
        # Keep a contradicted edge open and search again for another route.
        effects=copy(model.effects)
        foreach(key->delete!(effects,key),rejected)
        model=PlanningModel(model.states,model.enabled,effects,model.observations,model.versions)
        route=solve_policy(model,Set([1]),goal;abstract=false,depth)
    end
    route.status=="no_policy_in_scope" || return (;route.status,proof=nothing)
    # A failure of the common-policy search may still permit an existential
    # route. A truncated public action census cannot establish unreachability.
    visited=Set([1])
    queue=[1]
    closed=true
    for s in queue
        s==target && return (;status="no_guaranteed_policy",proof=nothing)
        actions=get(model.enabled,s,Set{ConcreteAction}())
        available=projection.states[s].actions
        required=sum(id->id==6 ? 4096 : 1,unique(available);init=0)
        closed &= haskey(model.enabled,s) && length(actions)==required &&
            all(a->legal_projected_experiment(projection.states[s],a),actions)
        for action in actions
            scope=transition_view(model,s,action)
            closed &= scope.complete && scope.domain==proven
            for next in scope.states
                next in visited && continue
                push!(visited,next)
                push!(queue,next)
            end
        end
    end
    return (;status=closed ? "unreachable_in_declared_model" : "incomplete",proof=nothing)
end

function legal_projected_experiment(state,command)
    id,x,y=command
    return id in state.actions && (id==6 ? 0<=x<64 && 0<=y<64 : x==y==-1)
end

function abstraction_experiment_offer(projection,decision,target,note,observations;remaining=nothing,
                                      receipt_census=nothing,game=nothing)
    command=Tuple(note["command"])
    reach=if !legal_projected_experiment(projection.states[target],command)
        (;status="target_action_unavailable",proof=nothing)
    elseif !isnothing(remaining) && remaining<=0
        (;status="depth_limit",proof=nothing)
    else
        experiment_reachability(projection,target;depth=isnothing(remaining) ? nothing : remaining-1,
            receipt_census,game)
    end
    status=reach.status
    if status in ("policy","achieved")
        proof=reach.proof
        step=isnothing(proof) ? command : Tuple(first(proof["nodes"])["action"])
        ranked=findfirst(row->action_key(row.action)==step,decision.ranked)
        if !isnothing(ranked)
            if !isnothing(proof)
                note["preparation"]=proof
                note["preparation_node"]=proof["root"]
                note["preparation_sha256"]=semantic_hash(proof)
                note["event_reads"]=union(note["event_reads"],experiment_preparation_reads(proof))
            end
            push!(observations,(question=note["question"],target,command,status))
            return (;item=merge(decision.ranked[ranked],(reason=note["operation"]=="test_joint_interface" ?
                "test_joint_interface" : "abstract_intervention_disagreement",)),cursor=nothing,note)
        end
        status="root_action_unavailable"
    end
    push!(observations,(question=note["question"],target,command,status))
    return nothing
end

function experiment_preparation_reads(proof)
    reads=String[]
    for node in proof["nodes"], scope in node["scopes"]
        append!(reads,projected_receipt_dependencies(scope["versions"]))
        for source in get(scope,"receipts",())
            push!(reads,response_field(source,:before),response_field(source,:event))
        end
    end
    return sort!(unique!(reads))
end

observable_successor(frame,actions) = (frame=frame_key(frame),shape=size(frame),actions=sort(actions))

successor_key(row) = (response_field(row,:frame),Tuple(response_field(row,:shape)),Tuple(response_field(row,:actions)))

function comparison_outcomes(row)
    return haskey(row,"successors") ? Set(successor_key.(row["successors"])) : Set(row["frames"])
end

function comparison_source_matches(row,frame,actions,history,state_history)
    frame_key(frame)==row["before"] && last(history,min(length(history),length(row["history"])))==row["history"] ||
        return false
    haskey(row,"source_shape") || return true
    size(frame)==Tuple(row["source_shape"]) && sort(actions)==row["source_actions"] || return false
    version=row["source_history_version"]
    return isnothing(version) || !isnothing(qualified_history_read(state_history)) && planning_history_version(state_history)==version
end

"""Lift an intervention witness (or its first required preparation) to a legal
candidate at the current dispatch point. No cursor is consumed during preview.
"""
function abstraction_experiment(projection,decision,goal;knowledge=nothing,obs=nothing,
                                reachability=NamedTuple[],remaining=nothing,observable_successors=false,
                                receipt_census=nothing)
    game=isnothing(obs) ? nothing : obs.game_id
    for gap in projection.gaps
        gap.reason=="joint_interface_recheck" && gap.issue.reason==:contradictory_pixel_writes || continue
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
        note=Dict{String,Any}("operation"=>"test_joint_interface","status"=>"experimental","goal"=>obligation,
                "phase"=>gap.state==1 ? "intervention" : "preparation","event_reads"=>[issue.source],
                "definition_reads"=>[issue.version],"question"=>question,"command"=>gap.action,
                "before"=>before,"point"=>[x,y],"competing_values"=>predicted_values,"rule"=>issue.rule,
                "version"=>issue.version,"history"=>projection.states[gap.state].history,"source"=>issue.source)
        offer=abstraction_experiment_offer(projection,decision,gap.state,note,reachability;remaining,receipt_census,game)
        isnothing(offer) || return offer
    end
    witnesses = filter(g->g.reason=="abstract_intervention_disagreement",projection.gaps)
    sort!(witnesses;by=g->(g.state!=1,g.state,repr(g.action)))
    for witness in witnesses
        states = (witness.state,witness.other)
        comparisons = [begin
            scope = transition_view(projection.model,s,witness.action)
            source=experiment_state(projection,s)
            row=Dict{String,Any}("state"=>s,"before"=>source.frame,"history"=>source.history,
                "public_roles"=>projected_roles(projection.states[s].frame).roles,"domain"=>string(scope.domain),
                "versions"=>Dict(ref=>projection.model.versions[ref] for ref in scope.dependencies),
                "complete"=>scope.complete,"reads"=>sort!(collect(scope.dependencies)))
            if observable_successors
                row["source_shape"]=source.shape
                row["source_actions"]=source.actions
                row["source_history_version"]=source.history_version
                futures=[observable_successor(projection.states[t].frame,projection.states[t].actions) for t in scope.states]
                row["successors"]=sort!(unique(futures);by=successor_key)
            else
                row["frames"]=sort!(unique([frame_key(projection.states[t].frame) for t in scope.states]))
            end
            row
        end for s in states]
        obligation = Dict{String,Any}(goal_query_record(goal))
        get!(() -> semantic_hash(obligation),obligation,"definition")
        reads = sort!(unique([ref for row in comparisons for ref in row["reads"]]))
        events = String[ref for row in comparisons for ref in projected_receipt_dependencies(row["versions"])]
        if !isnothing(knowledge)
            append!(events,[a.rule.training_event for a in knowledge.active if a.rule.id in reads])
        end
        question = semantic_hash([obligation["definition"],witness.action,comparisons])
        first_case,second_case=comparisons
        first_outcomes,second_outcomes=comparison_outcomes.(comparisons)
        comparable=all(c->c["domain"]==string(proven),comparisons) && !isempty(first_outcomes) && !isempty(second_outcomes)
        separated=(first_case["complete"] && !issubset(second_outcomes,first_outcomes)) ||
            (second_case["complete"] && !issubset(first_outcomes,second_outcomes))
        if !comparable || !separated
            push!(reachability,(;question,target=witness.state,command=witness.action,status="predictions_not_distinguishable"))
            continue
        end
        if !isnothing(knowledge) && !isnothing(obs) && any(r->r["question"]==question &&
                r["game"]==obs.game_id && r["level"]==obs.levels_completed && r["status"]=="resolved",
                values(knowledge.projections.abstraction_trials))
            continue
        end
        note=Dict{String,Any}("operation"=>"test_control_abstraction","status"=>"experimental","goal"=>obligation,
                "phase"=>witness.state==1 ? "intervention" : "preparation","event_reads"=>unique(events),
                "definition_reads"=>reads,"question"=>question,
                "witness_state"=>witness.state,"competing_state"=>witness.other,"command"=>witness.action,
                "comparisons"=>comparisons)
        observable_successors && (note["observable_successor_version"]=1)
        offer=abstraction_experiment_offer(projection,decision,witness.state,note,reachability;remaining,receipt_census,game)
        isnothing(offer) || return offer
    end
    return nothing
end

function projected_distinction_marker(note)
    isnothing(note) && return nothing
    digest=get(note,"preparation_sha256",nothing)
    if isnothing(digest)
        get(note,"observable_successor_version",0)==1 && note["operation"]=="test_control_abstraction" &&
            note["phase"]=="intervention" || return nothing
        return (;question=note["question"],phase="intervention",node=nothing,digest,origin=nothing,previous=nothing)
    end
    return (;question=note["question"],phase=note["phase"],node=note["preparation_node"],digest,
        origin=get(note,"preparation_origin",nothing),previous=get(note,"preparation_previous",nothing))
end

function declared_experiment_policy(memory,note)
    haskey(note,"preparation") && return note["preparation"]
    origin=get(memory.abstraction_trials,get(note,"preparation_origin",""),nothing)
    return isnothing(origin) ? nothing : get(origin["note"],"preparation",nothing)
end

function experiment_state_match(s,obs,history,state_history)
    frame=last(obs.frames)
    frame_key(frame)==s["frame"] && size(frame)==Tuple(s["shape"]) && sort(obs.available_actions)==s["actions"] &&
        last(history,min(length(history),length(s["history"])))==s["history"] || return disproven
    version=s["history_version"]
    isnothing(version) && return proven
    isnothing(qualified_history_read(state_history)) && return unknown_truth
    return planning_history_version(state_history)==version ? proven : disproven
end

function preparation_input_states(memory,note,proof,before_ref)
    node=proof["nodes"][note["preparation_node"]]
    version=get(proof,"receipt_transition_contract",0)
    version===0 && return node["belief"]
    version in (1,2,3) || error("Unknown preparation receipt contract")
    previous=get(note,"preparation_previous",nothing)
    if isnothing(previous)
        note["preparation_node"]==proof["root"] && isnothing(get(note,"preparation_origin",nothing)) ||
            error("Preparation started outside its declared root")
        return node["belief"]
    end
    previous==before_ref || error("Preparation did not continue its confirmed predecessor")
    saved=get(memory.abstraction_trials,previous,nothing)
    !isnothing(saved) && get(saved,"phase",nothing)=="preparation" && saved["status"]=="confirmed" ||
        error("Preparation predecessor has no confirmed successor")
    result=saved["result"]
    inputs=result["next_states"]
    original=get(saved["note"],"preparation_origin",previous)
    note["preparation_origin"]==original && result["question"]==note["question"] &&
        result["preparation_sha256"]==note["preparation_sha256"] && result["next_node"]==node["id"] &&
        !isempty(inputs) && allunique(inputs) && issubset(inputs,node["belief"]) ||
        error("Preparation changed the confirmed successor scope")
    return inputs
end

function preparation_targets(node,inputs)
    return Set{Int}(t for row in node["scopes"] for t in row["targets"] if row["state"] in inputs)
end

function settle_experiment_preparation!(memory,note,marker,event,before,after,history;before_history=nothing,after_history=nothing)
    projected_distinction_marker(note)==marker && marker.phase=="preparation" || error("Changed the frozen experiment preparation")
    proof=declared_experiment_policy(memory,note)
    semantic_hash(proof)==marker.digest || error("Changed the frozen preparation policy")
    node=proof["nodes"][marker.node]
    Tuple(node["action"])==action_key(event["action"]) || error("Experiment preparation received another command")
    states=Dict(s["id"]=>s for s in proof["states"])
    input_scope=preparation_input_states(memory,note,proof,event["before_ref"])
    measured=[(s,experiment_state_match(states[s],before,history,before_history)) for s in input_scope]
    inputs=[s for (s,truth) in measured if truth==proven]
    before.levels_completed==proof["level"] && !isempty(inputs) ||
        error("Experiment preparation left its frozen input scope")
    boundary=receipt_query_boundary(before,after)
    next_history=[history;event["action"]["id"]]
    version=get(proof,"receipt_transition_contract",0)
    conditioned=version in (1,2,3)
    known=conditioned ? preparation_targets(node,inputs) : nothing
    possible=conditioned ? preparation_targets(node,[s for (s,truth) in measured if truth!=disproven]) : nothing
    matched=Dict{Int,Set{Int}}()
    unknown=version>=2 && boundary.reason ∉ (:continuous,:level_boundary)
    if boundary.reason==:continuous && after.state=="NOT_FINISHED"
        for branch in node["branches"]
            next=branch["next"]
            for t in proof["nodes"][next]["belief"]
                conditioned && t ∉ possible && continue
                truth=experiment_state_match(states[t],after,next_history,after_history)
                if truth==proven && (!conditioned || t in known)
                    push!(get!(Set{Int},matched,next),t)
                elseif truth!=disproven
                    unknown=true
                end
            end
        end
    end
    next_node=length(matched)==1 && !unknown ? only(keys(matched)) : nothing
    status=!isnothing(next_node) ? "confirmed" : unknown || !isempty(matched) ? "unread" : "refuted"
    result=Dict{String,Any}("event"=>event["event_id"],"before_ref"=>event["before_ref"],"question"=>marker.question,
        "preparation_sha256"=>marker.digest,"node"=>marker.node,"inputs"=>inputs,"next_node"=>next_node,
        "frame"=>frame_key(last(after.frames)),"actions"=>sort(after.available_actions),"status"=>status)
    conditioned && (result["next_states"]=isnothing(next_node) ? Int[] : sort!(collect(matched[next_node])))
    if version>=2
        result["action"]=event["action"]
        result["before"]=frame_key(last(before.frames))
        result["boundary"]=string(boundary.reason)
    end
    saved=get!(memory.abstraction_trials,event["event_id"]) do
        Dict{String,Any}("phase"=>"preparation","game"=>before.game_id,"level"=>before.levels_completed,
            "question"=>marker.question,"status"=>status,"separator"=>nothing,"note"=>copy(note),"result"=>result)
    end
    saved["result"]==result || error("Experiment preparation changed on replay")
    return result
end

function live_distinction_projection(knowledge,item,obs,history)
    contract=get(item,:projection_contract,nothing)
    isnothing(contract) || return contract
    chosen=get(item,:chosen,nothing)
    supports=get(item,:effect_sources,())
    isnothing(chosen) && return nothing
    all(other->issubset(keys(other.expected),keys(chosen.expected)),supports) || return nothing
    return compatible_frame_projection(supports,chosen.expected,last(obs.frames);memory=knowledge.projections,
        history,action=item.action,public_input=obs,forecasts=get(item,:forecasts,()),
        review_successors=get(item,:review_successors,false),state_history=get(item,:state_history,nothing)).contract
end

function abstraction_followup(knowledge,decision,obs,history,before_ref;remaining=nothing,receipt_census=nothing)
    memory=knowledge.projections
    record=get(memory.abstraction_trials,before_ref,nothing)
    isnothing(record) && return nothing
    get(record,"phase",nothing)=="preparation" && record["status"]=="confirmed" || return nothing
    record["game"]==obs.game_id && record["level"]==obs.levels_completed || return nothing
    original=record["note"]
    proof=declared_experiment_policy(memory,original)
    isnothing(proof) && return nothing
    index=record["result"]["next_node"]
    node=proof["nodes"][index]
    isnothing(remaining) || node["rank"]+1<=remaining || return nothing
    states=Dict(s["id"]=>s for s in proof["states"])
    preparing=!isnothing(node["action"])
    note=copy(original)
    pop!(note,"preparation",nothing)
    note["preparation_origin"]=get(original,"preparation_origin",before_ref)
    note["preparation_previous"]=before_ref
    note["preparation_node"]=index
    note["phase"]=preparing ? "preparation" : "intervention"
    note["event_reads"]=union(original["event_reads"],[before_ref,note["preparation_origin"]])
    state_history=get(decision,:state_history,nothing)
    scope=preparation_input_states(memory,note,proof,before_ref)
    evaluated=[(s,experiment_state_match(states[s],obs,history,state_history)) for s in scope]
    inputs=Set{Int}(s for (s,truth) in evaluated if truth==proven)
    isempty(inputs) && return nothing
    active=Dict(a.rule.id=>active_id(a) for a in knowledge.active)
    refutations=Dict{String,Union{Nothing,String}}()
    function valid_versions(versions)
        for (ref,version) in versions
            event=projected_refutation_event(ref)
            if isnothing(event)
                ref==version || get(active,ref,nothing)==version || return false
            else
                current=get!(() -> projected_refutation_version(memory,event),refutations,event)
                current==version || return false
            end
        end
        return true
    end
    if haskey(original,"comparisons")
        all(row->valid_versions(row["versions"]),original["comparisons"]) || return nothing
    else
        get(active,original["rule"],nothing)==original["version"] || return nothing
    end
    version=get(proof,"receipt_transition_contract",0)
    conditioned=version in (1,2,3)
    version==3 && isnothing(receipt_census) && return nothing
    possible=conditioned ? Set{Int}(s for (s,truth) in evaluated if truth!=disproven) : Set{Int}(node["belief"])
    pending=[(index,possible)]
    visited=Dict{Int,Set{Int}}()
    for (id,admitted) in pending
        seen=get!(Set{Int},visited,id)
        fresh=setdiff(admitted,seen)
        isempty(fresh) && continue
        union!(seen,fresh)
        step=proof["nodes"][id]
        for transition in step["scopes"]
            state=transition["state"]
            state in fresh || continue
            valid_versions(transition["versions"]) || return nothing
            if version==3
                sources=receipt_census(obs.game_id,proof["level"],states[state],step["action"],
                    [states[t] for t in transition["targets"]])
                isnothing(sources) && return nothing
                for source in sources
                    union!(note["event_reads"],[source.before,source.event])
                end
            end
        end
        targets=preparation_targets(step,fresh)
        for branch in step["branches"]
            next=branch["next"]
            allowed=intersect(targets,proof["nodes"][next]["belief"])
            isempty(allowed) || push!(pending,(next,allowed))
        end
    end
    command=Tuple(preparing ? node["action"] : original["command"])
    selected=findfirst(it->action_key(it.action)==command,decision.ranked)
    isnothing(selected) && return nothing
    if preparing
        width=maximum(s->length(states[s]["history"]),possible)
        contract=live_distinction_projection(knowledge,decision.ranked[selected],obs,last(history,min(width,length(history))))
        projection_allowed(contract;require_actions=true) || return nothing
        next=preparation_targets(node,conditioned ? inputs : possible)
        any(s->frame_key(contract.frame)==states[s]["frame"] && size(contract.frame)==Tuple(states[s]["shape"]) &&
            sort(contract.coverage.next_actions)==states[s]["actions"],next) || return nothing
    end
    reason=note["operation"]=="test_joint_interface" ? "test_joint_interface" : "abstract_intervention_disagreement"
    return (;item=merge(decision.ranked[selected],(;reason)),cursor=nothing,note)
end

function choose_observed_goal_step(rec,knowledge,goal,history,decision,pending,max_action_coordinates;
                                   meters=(),history_agenda=nothing,observable_successors=false,receipt_census=nothing)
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
        hasproperty(checked,:effect_change) && (note["effect_qualification_change"]=checked.effect_change)
        hasproperty(checked,:receipt_change) && (note["receipt_successor_change"]=checked.receipt_change)
    end
    history_width = goal_history_width(knowledge)
    id = command_id(rec.next_sequence)
    result = search_observed_goal(knowledge,rec.observation,history,goal,history_width,max_action_coordinates,id;
        meters,state_history=get(decision,:state_history,nothing),history_agenda,
        effect_evidence=get(decision,:projected_effect_evidence,(;)))
    proof = public_projection_record(result)
    proof["before_ref"] = rec.before_ref
    proof["goal"] = goal_query_record(goal)
    proof["history_width"] = history_width
    reachability=NamedTuple[]
    distinction = abstraction_experiment(result.projection,decision,goal;knowledge,obs=rec.observation,
        reachability,remaining=remaining_public_actions(rec),observable_successors,receipt_census)
    isempty(reachability) || (proof["experiment_reachability"]=reachability)
    atomic_json(store_path(rec.store,"plans",id * ".json"),proof)
    note["status"] = result.status
    note["artifact"] = "plans/" * id * ".json"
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
    if haskey(left,"source_actions") && left["source_actions"]!=right["source_actions"]
        return Dict("kind"=>"legal_actions","value"=>left["source_actions"])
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

function observe_abstraction_trial!(memory, note, command, event, before, after, history;
        before_ref=nothing,before_history=nothing)
    marker=projected_distinction_marker(note)
    if !isnothing(marker) && !isnothing(marker.digest) && marker.phase=="intervention"
        proof=declared_experiment_policy(memory,note)
        !isnothing(proof) && semantic_hash(proof)==marker.digest || error("Changed the frozen preparation policy")
        if get(proof,"receipt_transition_contract",0)!=0
            scope=preparation_input_states(memory,note,proof,before_ref)
            target=proof["target"]
            state=only(s for s in proof["states"] if s["id"]==target)
            action_key(command)==Tuple(note["command"]) && before.levels_completed==proof["level"] &&
                target in scope && isnothing(proof["nodes"][marker.node]["action"]) &&
                experiment_state_match(state,before,history,before_history)==proven ||
                error("Distinction did not reach its confirmed target")
        end
    end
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
    modern=get(note,"observable_successor_version",0)==1
    modern && receipt_query_boundary(before,after).reason!=:continuous && return nothing
    successor=modern && after.state=="NOT_FINISHED" ? observable_successor(last(after.frames),after.available_actions) : nothing
    record = get!(memory.abstraction_trials,event) do
        source = first(comparisons)
        public_before = frame_key(last(before.frames))
        context = collect(source["history"])
        matched=if modern
            comparison_source_matches(source,last(before.frames),before.available_actions,history,before_history)
        else
            public_before==source["before"] && last(history,min(length(history),length(context)))==context
        end
        verdicts = [begin
            if !matched || row["domain"] != string(proven) || modern && isnothing(successor)
                "unknown"
            elseif (modern ? successor_key(successor) : actual) in comparison_outcomes(row)
                "compatible"
            elseif row["complete"]
                "counterexample"
            else
                "unknown"
            end
        end for row in comparisons]
        resolved = "counterexample" in verdicts && "unknown" ∉ verdicts
        separator = resolved && verdicts[1] == "compatible" ? abstraction_separator(comparisons) : nothing
        evidence=Dict{String,Any}("question"=>note["question"],"game"=>before.game_id,"level"=>before.levels_completed,
            "event"=>event,"before"=>public_before,"after"=>actual,"command"=>collect(note["command"]),
            "history"=>context,"comparisons"=>deepcopy(comparisons),"verdicts"=>verdicts,
            "status"=>resolved ? "resolved" : "open","separator"=>separator)
        modern && (evidence["successor"]=successor)
        evidence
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
            elseif feature["kind"]=="legal_actions"
                sort(state.actions)==feature["value"]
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

function verified_projection_counterexample(row)
    if get(row,"phase",nothing)=="preparation"
        return row["status"]=="refuted" && get(row["result"],"boundary",nothing) in ("continuous","level_boundary")
    end
    return !isnothing(get(row,"successor",nothing)) && first(row["verdicts"])=="counterexample"
end

function projection_refutation_input(row)
    if get(row,"phase",nothing)=="preparation"
        result=row["result"]
        return result["before"],action_key(result["action"])
    end
    return row["before"],Tuple(row["command"])
end

function projection_refutation_actions(memory,obs)
    isempty(memory.abstraction_trials) && return Set{ConcreteAction}()
    frame=frame_key(last(obs.frames))
    actions=Set{ConcreteAction}()
    for row in values(memory.abstraction_trials)
        row["game"]==obs.game_id && row["level"]==obs.levels_completed && verified_projection_counterexample(row) || continue
        input,action=projection_refutation_input(row)
        input==frame && push!(actions,action)
    end
    return actions
end

function projection_refutation(memory,row)
    verified_projection_counterexample(row) || return nothing
    if get(row,"phase",nothing)=="preparation"
        result=row["result"]
        proof=declared_experiment_policy(memory,row["note"])
        isnothing(proof) && return nothing
        node=proof["nodes"][result["node"]]
        states=Dict(s["id"]=>s for s in proof["states"])
        scopes=map(filter(s->s["state"] in result["inputs"],node["scopes"])) do scope
            state=states[scope["state"]]
            successors=[(;frame=states[i]["frame"],shape=states[i]["shape"],actions=states[i]["actions"]) for i in scope["targets"]]
            return (;frame=state["frame"],shape=state["shape"],actions=state["actions"],history=state["history"],
                history_version=state["history_version"],versions=scope["versions"],successors)
        end
        action=result["action"]
    else
        source=first(row["comparisons"])
        scopes=[(;frame=source["before"],shape=source["source_shape"],actions=source["source_actions"],
            history=source["history"],history_version=source["source_history_version"],
            versions=source["versions"],successors=source["successors"])]
        action=concrete_action(Tuple(row["command"]))
    end
    return (;game=row["game"],level=row["level"],action,scopes)
end

function refutes_projected_scope(fact,scope,rule,mechanism,successor)
    (fact.game,fact.level,fact.action)==(scope.game,scope.level,scope.action) || return false
    return any(fact.scopes) do original
        original.frame==scope.frame && Tuple(original.shape)==Tuple(scope.shape) && original.actions==scope.actions &&
            length(original.history)<=length(scope.history) && last(scope.history,length(original.history))==original.history &&
            (isnothing(original.history_version) || original.history_version==scope.history_version) &&
            get(original.versions,rule,nothing)==mechanism && successor_key(successor) in successor_key.(original.successors)
    end
end

function projected_receipt_learning!(changes,memory,feedback,contract,event)
    gains=NamedTuple[]
    (isnothing(changes) || isnothing(feedback) || isnothing(contract)) && return gains
    ref=event["event_id"]
    haskey(memory.abstraction_trials,ref) && feedback["event"]==ref || error("Projection learning lost its confirmed receipt")
    row=memory.abstraction_trials[ref]
    marker=contract.projected_distinction
    row["question"]==feedback["question"]==marker.question && contract.action==event["action"] &&
        contract.before_ref==event["before_ref"] || error("Projection learning changed its frozen experiment")
    prior=[r for (e,r) in memory.abstraction_trials if e!=ref && r["game"]==row["game"] && r["level"]==row["level"]]
    question=contract.question
    domain=(;game=row["game"],level=row["level"])
    feature=row["separator"]
    if !isnothing(feature) && haskey(row,"successor") && !any(r->r["separator"]==feature,prior)
        push!(gains,(;kind="separator",event=ref,question,scope=domain,feature))
    end
    fact=projection_refutation(memory,row)
    if !isnothing(fact)
        input=projection_refutation_input(row)
        earlier=[projection_refutation(memory,r) for r in prior
            if verified_projection_counterexample(r) && projection_refutation_input(r)==input]
        seen=Set{String}()
        for input in fact.scopes, (rule,mechanism) in input.versions, successor in input.successors
            startswith(mechanism,"mechanism-") && rule!=mechanism || continue
            scope=(;domain...,fact.action,input.frame,input.shape,input.actions,input.history,input.history_version,rule,mechanism)
            key=semantic_hash([scope,successor])
            (key in seen || any(r->refutes_projected_scope(r,scope,rule,mechanism,successor),earlier)) && continue
            push!(seen,key)
            push!(gains,(;kind="excluded_successor",event=ref,question,scope,successor))
        end
    end
    sort!(gains;by=semantic_hash)
    for gain in gains
        if gain.kind=="separator"
            record_learning_change!(changes,ref,"projected_state_abstraction",gain.feature,gain.scope,"unobserved",gain.feature,gain)
        else
            query=(gain.scope.rule,gain.scope.mechanism,gain.successor)
            record_learning_change!(changes,ref,"projected_successor",query,gain.scope,"possible","excluded",gain)
        end
    end
    return gains
end

function disproved_projection(memory,obs,state,action,rule,version,frame;next_actions=nothing,state_history=nothing,
                              verified=false)
    rows=memory.abstraction_trials
    if verified
        isnothing(next_actions) && return nothing
        scope=(;game=obs.game_id,level=obs.levels_completed,action=concrete_action(action),
            frame=frame_key(state.frame),shape=size(state.frame),state.actions,state.history,
            history_version=planning_history_version(qualified_history_read(state_history)))
        successor=observable_successor(frame,next_actions)
        for event in sort!(collect(keys(rows)))
            row=rows[event]
            (row["game"],row["level"])==(scope.game,scope.level) || continue
            verified_projection_counterexample(row) && projection_refutation_input(row)==(scope.frame,action) || continue
            fact=projection_refutation(memory,row)
            !isnothing(fact) && refutes_projected_scope(fact,scope,rule,version,successor) && return event
        end
        return nothing
    end
    for (event,row) in rows
        row["game"]==obs.game_id && row["level"]==obs.levels_completed || continue
        if get(row,"phase",nothing)=="preparation"
            row["status"]=="refuted" || continue
            proof=declared_experiment_policy(memory,row["note"])
            result=row["result"]
            node=proof["nodes"][result["node"]]
            Tuple(node["action"])==action || continue
            states=Dict(s["id"]=>s for s in proof["states"])
            for scope in node["scopes"]
                scope["state"] in result["inputs"] && get(scope["versions"],rule,nothing)==version || continue
                source=states[scope["state"]]
                source["frame"]==frame_key(state.frame) && size(state.frame)==Tuple(source["shape"]) &&
                    source["actions"]==state.actions && source["history"]==state.history || continue
                history_version=source["history_version"]
                isnothing(history_version) || !isnothing(qualified_history_read(state_history)) &&
                    history_version==planning_history_version(state_history) || continue
                any(t->states[t]["frame"]==frame_key(frame) && Tuple(states[t]["shape"])==size(frame) &&
                    (isnothing(next_actions) || states[t]["actions"]==sort(next_actions)),scope["targets"]) &&
                    return event
            end
            continue
        end
        get(row,"operation",nothing)=="test_joint_interface" && continue
        first(row["verdicts"])=="counterexample" || continue
        action==Tuple(row["command"]) || continue
        source = first(row["comparisons"])
        get(source["versions"],rule,nothing) == version || continue
        if haskey(source,"successors")
            isnothing(next_actions) && continue
            comparison_source_matches(source,state.frame,state.actions,state.history,state_history) || continue
            successor_key(observable_successor(frame,next_actions)) in comparison_outcomes(source) && return event
        else
            past = row["history"]
            frame_key(state.frame) == row["before"] && last(state.history,min(length(state.history),length(past)))==past &&
                frame_key(frame) in source["frames"] && return event
        end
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
