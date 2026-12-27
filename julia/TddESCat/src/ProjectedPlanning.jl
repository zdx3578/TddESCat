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
                         q.holds===true && !isequal(q.value,expected[q.channel])),comparison_bodies(forecast.claims))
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
    partition=get(get(contract,:receipt_successor,(;)),:partition,nothing)
    next_history=isnothing(action) ? nothing :
        witnessed_history_successor(history_agenda,previous,state_history,projected,action,coverage;partition)
    reads=projection_review_reads(get(contract,:successor_review,nothing))
    isempty(reads) || (coverage=merge(coverage,(reads=union(coverage.reads,reads),)))
    isnothing(next_history) || (coverage=merge(coverage,(reads=union(coverage.reads,next_history.reads),)))
    return merge(projected,(state_history=next_history,coverage=coverage))
end

planning_history_open(cell) = !isnothing(cell) && isnothing(qualified_history_read(cell))

goal_reads_history(goal) = goal isa PublicPreparation && goal.condition.kind==:interface_query &&
    get(goal.condition.query,"kind",nothing)=="history_cell"

# The only cursor-dependent part of the root ranking is program_click_actions.
# Without a click menu all cursors use the same observations and scoring inputs.
# Scope the shared ranking to one read-only offer loop, never a later receipt.
mutable struct ProgramRankingRoot
    owner::Union{Nothing,Task}
    inputs::Union{Nothing,Tuple}
    decision::Union{Nothing,NamedTuple}
    reused::Int
    numeric_requests::Int
    cache::ScopedReuse{Nothing,NamedTuple}
    identities::MechanismIdentityTable
    ProgramRankingRoot()=new(current_task(),nothing,nothing,0,0,ScopedReuse{Nothing,NamedTuple}(:program_root),
        MechanismIdentityTable(:mechanism_identity))
end

function Base.close(root::ProgramRankingRoot)
    isnothing(root.owner) && return
    require_scope(root.cache)
    # Publish root costs together with their reuse scope. Numeric batches
    # can have closed on earlier intervals of this same decision.
    work=root.cache.work
    work.first>0 && count_work!("program_root_rankings_computed",work.first)
    work.unbound>0 && count_work!("program_root_cursor_dependent",work.unbound)
    work.reused>0 && count_work!("program_root_rankings_reused",work.reused)
    work.first>0 && count_work!("program_root_numeric_requests",root.numeric_requests)
    work.reused>0 && count_work!("program_root_numeric_requests_skipped",root.numeric_requests*work.reused)
    close(root.cache)
    close(root.identities)
    root.owner=root.inputs=root.decision=nothing
end

# This executes only the pure command binding prefix of current_program_step.
# A variable may accept several commands. Keep every one in menu order so a
# competing port map or candidate can still invalidate the whole step.
function program_step_actions(cursor,obs,groups)
    menu=obs.available_actions
    step=cursor.program.steps[cursor.next_step]
    actions=Dict{String,Int}[]
    if step["action"]["id"] == 6
        if 6 in menu && program_accepts_action(cursor,6)
            hits=qualified_program_commands(cursor,(;groups,public_observation=obs))
            length(hits)==1 && push!(actions,only(hits).action)
        end
    else
        for id in menu
            program_accepts_action(cursor,id) && push!(actions,Dict("id"=>id))
        end
    end
    count_work!("program_private_rankings")
    count_work!("program_menu_ids",length(menu))
    count_work!("program_ranked_ids",length(actions))
    count_work!("program_excluded_ids",length(menu)-length(actions))
    return actions
end

function program_ranking(root,knowledge,observation,history,draft,coordinates,meters,state_history,
                         effect_evidence,guard_source;step_demand=false,
                         identities=isnothing(root) ? nothing : root.identities,identity_mode=:reuse)
    step_demand && !isnothing(root) && 6 ∉ observation.available_actions &&
        error("A shared root cannot be limited to one cursor")
    rank()=ranked_public_actions(knowledge,observation,history,Dict{ConcreteAction,Int}(),
        coordinates;composing=true,programs_pending=true,program_cursor=draft,meters,state_history,
        guard_source,step_demand,identities,identity_mode,effect_evidence...)
    isnothing(root) && return rank()
    root.owner===current_task() || error("Expired program ranking scope")
    # Click candidates depend on the cursor. They are outside the equivalence
    # contract, including when two screens happen to look alike.
    if 6 in observation.available_actions
        return reuse_value!(rank,root.cache,nothing;bound=false)
    end
    inputs=(knowledge,observation,history,coordinates,meters,state_history,effect_evidence,guard_source)
    isnothing(root.inputs) || root.inputs===inputs || error("Changed program ranking inputs")
    root.inputs=inputs
    root.decision=reuse_value!(root.cache,nothing) do
        measured=measure_numeric_requests(rank)
        root.numeric_requests=measured.requests
        measured.value
    end
    root.reused=root.cache.work.reused
    return root.decision
end

function forecast_program(knowledge,obs,history,cursor,coordinates,meters,accepts,reaches,steps_available;
                          state_history=nothing,history_agenda=nothing,effect_evidence=(;),guard_source=nothing,ranking_root=nothing)
    draft = ProgramCursor(cursor.program,cursor.next_step,copy(cursor.outputs))
    merge!(draft.substitution,cursor.substitution)
    observation = obs
    sequence = NamedTuple[]
    previous = last(obs.frames)
    width = goal_history_width(knowledge)
    recent = history
    for i in 1:min(steps_available,length(draft.program.steps)-draft.next_step+1)
        source = i==1 ? guard_source : nothing
        i>1 && !isnothing(ranking_root) && count_work!("program_projected_rankings")
        root=i==1 ? ranking_root : nothing
        step_demand=isnothing(root) || 6 in observation.available_actions
        decision = program_ranking(root,knowledge,observation,recent,draft,coordinates,meters,
            state_history,effect_evidence,source;step_demand,
            identities=isnothing(ranking_root) ? nothing : ranking_root.identities)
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
                      effect_evidence=(;),guard_source=nothing,ranking_root=nothing)
    left = length(cursor.program.steps)-cursor.next_step+1
    if !isnothing(goal)
        path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
            (_,_,_,_)->true,(_,after)->all(==(proven),projected_goal_relations(goal,after)),min(left,primitive_limit);
            state_history,history_agenda,effect_evidence,guard_source,ranking_root)
        if !isnothing(path)
            return (contract=goal_query_record(goal)["relation"],target=goal_target(goal),role=nothing,path,continuation=nothing)
        end
        isnothing(primitive) && return nothing
        trace = projected_trace(primitive)
        # A linear program cannot claim an arbitrary path through a branch.
        length(trace)==projected_rank(primitive.node) || return nothing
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
            establishes_tail,min(left,primitive_limit);state_history,history_agenda,effect_evidence,guard_source,ranking_root)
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
            state_history,history_agenda,effect_evidence,guard_source,ranking_root)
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

include("ContactObligations.jl")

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
    edges::Dict{Tuple{Int,ConcreteAction},Vector{ProjectedEdge}}
    roots::Set{Int}
    census::Dict{Tuple{Int,ConcreteAction},NamedTuple}
    goals::Set{Int}
    gaps::Vector{NamedTuple}
    work::Int
    level::Int
    obligations::Union{Nothing,NamedTuple}
end

GoalProjection(model,states,edges,roots,census,goals,gaps,work,level) =
    GoalProjection(model,states,edges,roots,census,goals,gaps,work,level,nothing)

function GoalProjection(model,states,edges,goals,gaps,work,level)
    grouped=Dict(k=>v isa ProjectedEdge ? ProjectedEdge[v] : v for (k,v) in edges)
    return GoalProjection(model,states,grouped,Set([1]),Dict(),goals,gaps,work,level)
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

# A forced first command can revisit the same information set with a
# different continuation. The scalar cursor.state is only a display id.
projected_belief(node)=sort!(collect(node.belief))
projected_node_key(node)=(node.belief,node.action)

function projected_nodes(node)
    pending=[node]
    seen=Set{Tuple{Set{Int},ConcreteAction}}()
    ordered=typeof(node)[]
    for current in pending
        (isnothing(current.action) || projected_node_key(current) in seen) && continue
        push!(seen,projected_node_key(current))
        push!(ordered,current)
        for label in sort!(collect(keys(current.branches)))
            push!(pending,current.branches[label])
        end
    end
    return ordered
end

function projected_rank(node,seen=Dict{Tuple{Set{Int},ConcreteAction},Int}())
    isnothing(node.action) && return 0
    return get!(seen,projected_node_key(node)) do
        1 + maximum(child->projected_rank(child,seen),values(node.branches))
    end
end

function projected_rows(projection,node)
    return ((;state,edge,node,position) for state in projected_belief(node)
            for (position,edge) in enumerate(projection.edges[(state,node.action)]))
end

function projected_support_reads!(reads,trace)
    for step in trace
        append!(reads,get(step,"support_reads",()))
        for proof in get(step,"control_proofs",())
            push!(reads,proof.control_validation.event)
        end
        witness=get(step,"receipt_successor",nothing)
        isnothing(witness) && continue
        for group in get(witness,:partition,(witness,)), source in group.sources
            push!(reads,source.before,source.event)
        end
    end
    return reads
end

function index_observed_policy(projection, node, root)
    index = DependencyIndex()
    for current in projected_nodes(node), row in projected_rows(projection,current)
        state,edge=row.state,row.edge
        binding = plan_ref("binding",root,state)
        relation = plan_ref("relation",root,state)
        condition = plan_ref("condition",root,state)
        track_reads!(index,relation,[binding,edge.rule])
        track_reads!(index,condition,[relation])
        pending=track_reads!(index,plan_ref("pending_action",root,state),[condition])
        child=current.branches[only(projection.model.observations[edge.target])]
        isnothing(child.action) && continue
        for successor in child.belief
            track_reads!(index,plan_ref("binding",root,successor),[pending])
        end
    end
    return index
end

function goal_invalidation!(cursor::GoalCursor, kind)
    origins = [plan_ref(kind,cursor.root_command,id) for id in projected_belief(cursor.node)]
    return Dict("origin"=>first(origins),"origins"=>origins,"invalidated"=>invalidate_dependents!(cursor.index,origins),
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

function projected_claims_covered(choices,claims)
    # A disproven sufficient guard abstains. A total query with the same
    # guard instead predicts the absence of that particular value.
    required=filter(q->q.guard!="disproven" || q.holds===false,comparison_bodies(claims))
    isempty(required) && return true
    return any(choices) do c
        all(q->!isnothing(q.holds) && !isnothing(q.value) && haskey(c.expected,q.channel) &&
            isequal(q.value,c.expected[q.channel])==q.holds,required)
    end
end

function covered_receipt_partition(partition,outcomes)
    isnothing(partition) && return true
    length(partition)>1 && all(g->!isempty(g.sources),partition) || return false
    key(row)=(row.frame,Tuple(row.shape),Tuple(row.actions))
    expected=Set(key(g) for g in partition)
    return length(expected)==length(partition) && expected==Set(key(o) for o in outcomes)
end

# A cached ranking can refer to a withdrawn proof even when the board,
# action, prediction and the saved projection still agree exactly.
function projection_inputs_live(knowledge,contract)
    invalid=planning_withdrawals(knowledge)
    isempty(invalid) && return true
    get(contract,:rule,nothing) in invalid && return false
    get(contract,:training,nothing) in invalid && return false
    isdisjoint(get(contract,:reads,()),invalid) &&
        isdisjoint(get(contract.coverage,:reads,()),invalid) &&
        isdisjoint(projection_review_reads(get(contract,:successor_review,nothing)),invalid)
end

"""Check whole joint bindings before reducing the action to a prediction.
A forecast must be accounted for by one entire binding. Values from different
sources may not be spliced together to close an unresolved forecast."""
function projected_alternatives(knowledge,item,obs,history;state_history=nothing)
    memory=knowledge.projections
    state=ProjectedState(last(obs.frames),sort(obs.available_actions),history)
    command=action_key(item.action)
    choices=get(item,:effect_sources,())
    alternatives=NamedTuple[]
    unresolved=String[]
    refuted=NamedTuple[]
    conflicts=NamedTuple[]
    partition=nothing
    for choice in choices
        rule=choice.model.rule.id
        if !planning_model_live(knowledge,choice.model)
            push!(unresolved,rule)
            continue
        end
        projections=hasproperty(choice,:receipt_branches) ?
            (merge(choice,(receipt_projection=c,)) for c in choice.receipt_branches) : (choice,)
        for bound in projections
            contract=projected_contract(memory,bound,state.frame,history;
                action=item.action,public_input=obs,conflicts)
            if !projection_allowed(contract;require_actions=true) || !projection_inputs_live(knowledge,contract)
                push!(unresolved,rule)
                continue
            end
            witnessed=get(get(contract,:receipt_successor,(;)),:partition,nothing)
            if !isnothing(witnessed)
                isnothing(partition) || partition==witnessed || push!(unresolved,rule)
                partition=witnessed
            end
            event=disproved_projection(memory,obs,state,command,rule,contract.mechanism,contract.frame;
                next_actions=contract.coverage.next_actions,state_history,verified=get(item,:review_successors,false))
            if !isnothing(event)
                if isnothing(witnessed) && event ∉ planning_withdrawals(knowledge)
                    push!(refuted,(;rule,contract.mechanism,event))
                else
                    # A refuted member cannot remove a whole empirical class.
                    push!(unresolved,rule)
                end
                continue
            end
            push!(alternatives,(;choice,contract))
        end
    end
    if !isnothing(partition)
        outcomes=[observable_successor(c.contract.frame,c.contract.coverage.next_actions)
            for c in alternatives if hasproperty(get(c.contract,:receipt_successor,nothing),:partition)]
        covered_receipt_partition(partition,outcomes) &&
            covered_receipt_partition(partition,(observable_successor(c.contract.frame,c.contract.coverage.next_actions)
                for c in alternatives)) ||
            append!(unresolved,[c.contract.rule for c in alternatives])
    end
    for forecast in get(item,:forecasts,())
        projected_claims_covered(choices,forecast.claims) || push!(unresolved,forecast.choice.model.id)
    end
    census=(;candidates=[(;rule=c.model.rule.id,mechanism=active_id(c.model),c.expected,
            bindings=program_input.(c.fragments)) for c in choices],
        unresolved=sort!(unique!(unresolved)),refuted)
    isnothing(partition) || (census=merge(census,(;partition)))
    return (;alternatives,census,conflicts,complete=!isempty(alternatives) && isempty(unresolved))
end

# A stopping decision is common to every interpretation of the same
# visible result. Compute it before splitting the root into hypotheses.
function joint_goal_terminals(labels,eligible,complete)
    length(labels)==length(eligible) || throw(DimensionMismatch("Missing joint goal alternative"))
    blocked=Set(labels[i] for i in eachindex(labels) if !eligible[i])
    return [complete && label ∉ blocked for label in labels]
end

function joint_goal_edges(goal,action,evaluated,outputs)
    labels=Tuple[]
    evidence=NamedTuple[]
    for alternative in evaluated.alternatives
        contract,choice=alternative.contract,alternative.choice
        actions=contract.coverage.next_actions
        push!(labels,successor_key(observable_successor(contract.frame,actions)))
        witness=get(contract,:receipt_successor,nothing)
        sources=NamedTuple[]
        if !isnothing(witness)
            binding=(;contract.rule,contract.mechanism,choice.expected,bindings=program_input.(choice.fragments))
            for source in witness.sources
                rows=get(outputs,source.event,())
                queries=joint_goal_source_queries(goal.condition.rows,rows,binding,source.before,action)
                push!(sources,(;source.before,source.event,queries))
            end
        end
        eligible=!isempty(sources) && all(s->!isempty(s.queries),sources) &&
            legal_projected_experiment((;actions),action_key(goal.outcome_action))
        push!(evidence,(;witness,sources,eligible))
    end
    stop=joint_goal_terminals(labels,[e.eligible for e in evidence],evaluated.complete)
    return [merge(e,(;terminal=stop[i])) for (i,e) in enumerate(evidence)]
end

# Factor the current information set by witnessed bindings. A root fixes only
# the command witnessed by that binding. All other commands retain their
# entire successor relations. No invented cross-command pairing, and no
# commitment to the most favourable mechanism on a later revisit.
function projected_roots!(states,enabled,effects,edges,census,versions)
    available=get(enabled,1,Set{ConcreteAction}())
    split=sort!([a for a in available if length(get(edges,(1,a),()))>1 && effects[(1,a)].complete])
    isempty(split) && return Set([1])
    roots=Set{Int}()
    for action in split, (position,edge) in enumerate(edges[(1,action)])
        push!(states,first(states))
        id=length(states)
        push!(roots,id)
        enabled[id]=copy(available)
        version=get(versions,planning_history_dependency(1),nothing)
        isnothing(version) || (versions[planning_history_dependency(id)]=version)
        for a in available
            source=(1,a)
            haskey(effects,source) || continue
            scope=effects[source]
            effects[(id,a)]=a==action ? SuccessorScope(Set([edge.target]),scope.domain,scope.complete,scope.dependencies) : scope
            census[(id,a)]=merge(census[source],(;binding=a==action ? edge.rule : nothing))
            if a==action && hasproperty(census[source],:joint_edges)
                census[(id,a)]=merge(census[(id,a)],(;joint_edges=[census[source].joint_edges[position]]))
            end
            haskey(edges,source) || continue
            edges[(id,a)]=a==action ? ProjectedEdge[edge] : edges[source]
        end
    end
    return roots
end

"""Each ordinary preparation still needs to dispatch its final consumer."""
function preparation_depth(decision,remaining)
    version=get(decision,:projected_prefix_version,0)
    version===0 || version===1 || error("Unknown projection prefix contract")
    (version==0 || remaining==typemax(Int)) && return nothing
    remaining>1 || throw(ArgumentError("A preparation needs a consumer dispatch"))
    return remaining-1
end

function project_goal_model(knowledge,obs,history,goal,history_width,max_action_coordinates;
                            meters=(),state_history=nothing,history_agenda=nothing,effect_evidence=(;),
                            require_goal_action=false,root_decision=nothing,joint_goal_plans=false,prefix_depth=nothing)
    joint_goal = if joint_goal_plans && require_goal_action && goal isa PublicPreparation &&
            goal.condition.kind==:joint_effect_values && get(goal.condition,:phase,nothing)==:final
        parse_json(JSON.json(goal_query_record(goal)))
    end
    obligations=if goal isa PublicPreparation && goal.condition.kind==:admissible_contact &&
            !isnothing(root_decision) && hasproperty(root_decision,:family_before) &&
            get(root_decision,:contact_boundary_version,0)==1 &&
            get(root_decision,:recursive_discovery_version,0)>=4
        (;scope=contact_boundary_scope(goal),before=root_decision.family_before,rows=NamedTuple[])
    end
    initial = ProjectedState(last(obs.frames),sort(obs.available_actions),copy(history))
    states = [initial]
    # States are enqueued once, after exact content and history matching.
    # FIFO thus gives the earliest possible dispatch, even for a cyclic graph.
    depths=Int[0]
    histories=Union{Nothing,NamedTuple}[state_history]
    ids = Dict{Tuple,Vector{Int}}((state_key(initial),planning_history_version(state_history))=>[1])
    model_versions = live_planning_versions(knowledge)
    enabled = Dict{Int,Set{ConcreteAction}}()
    effects = Dict{Tuple{Int,ConcreteAction},SuccessorScope{Int}}()
    edges = Dict{Tuple{Int,ConcreteAction},Vector{ProjectedEdge}}()
    census = Dict{Tuple{Int,ConcreteAction},NamedTuple}()
    goals = Set{Int}()
    gaps = NamedTuple[]
    work = 0
    index = 1
    expanded=Set{Int}()
    while index <= length(states)
        state = states[index]
        current_history=histories[index]
        version=planning_history_version(current_history)
        achieved=if isnothing(obligations)
            facts = projected_goal_relations(goal,(;state.frame,state.history,available_actions=state.actions,state_history=current_history))
            index in goals || all(==(proven),facts) && (!require_goal_action || goal.outcome_action["id"] in state.actions)
        else
            row=contact_boundary_row(goal,obligations.scope,state,obligations.before)
            push!(obligations.rows,row)
            if row.maintain!==true
                # A contradicted premise rules this state out. Missing evidence
                # is an open frontier and never removes the incoming branch.
                enabled[index]=Set{ConcreteAction}()
                row.maintain===false && depths[index]!=prefix_depth && push!(expanded,index)
                index+=1
                continue
            end
            isnothing(row.settled) && push!(gaps,(state=index,action=nothing,reason="unread_contact_consumer"))
            row.settled===true
        end
        if !isnothing(version) && (!achieved || goal_reads_history(goal))
            model_versions[planning_history_dependency(index)]=version
        end
        if achieved
            push!(goals,index)
            enabled[index] = Set{ConcreteAction}()
        elseif planning_history_open(current_history)
            push!(gaps,(state=index,action=nothing,reason="unproved_public_history_successor",definition=current_history.definition))
        elseif !isnothing(prefix_depth) && depths[index]>=prefix_depth
            # Keep every incoming branch, including this node's observation.
            # The frontier below makes a nonterminal boundary explicitly open.
            enabled[index] = Set{ConcreteAction}()
        else
            push!(expanded,index)
            view = (frames=[state.frame],available_actions=state.actions,levels_completed=obs.levels_completed,game_id=hasproperty(obs,:game_id) ? obs.game_id : nothing)
            decision = index==1 && !isnothing(root_decision) ? root_decision :
                ranked_public_actions(knowledge,view,state.history,Dict{ConcreteAction,Int}(),
                    max_action_coordinates;composing=true,meters,state_history=current_history,effect_evidence...)
            enabled[index] = Set(action_key(item.action) for item in decision.ranked)
            if 6 in state.actions && decision.click_count < 4096
                push!(gaps,(state=index,action=nothing,reason="unmodeled_click_domain"))
            end
            for item in decision.ranked
                action = action_key(item.action)
                work += 1
                evaluated=projected_alternatives(knowledge,item,view,state.history;state_history=current_history)
                key_action=(index,action)
                for issue in evaluated.conflicts
                    push!(gaps,(;state=index,action,reason="joint_interface_recheck",issue))
                end
                if !evaluated.complete
                    reason=isempty(evaluated.census.refuted) ?
                        (isempty(evaluated.census.candidates) ? item.reason : "unproved_frame_projection") :
                        "refuted_abstract_prediction"
                    push!(gaps,(;state=index,action,reason,evaluated.census))
                end
                isempty(evaluated.census.candidates) && continue
                receipts=[(;c.contract.rule,reads=sort!(unique(c.contract.coverage.reads))) for c in evaluated.alternatives]
                census[key_action]=merge(evaluated.census,(;receipts))
                if !isnothing(joint_goal)
                    joint_edges=joint_goal_edges(goal,item.action,evaluated,knowledge.access.output_events)
                    census[key_action]=merge(census[key_action],(;joint_goal,joint_edges))
                end
                refs=Set{String}()
                for row in evaluated.census.refuted
                    ref=projected_refutation_dependency(row.event)
                    version=projected_refutation_version(knowledge.projections,row.event)
                    if isnothing(version)
                        ref=version=row.event
                    end
                    model_versions[ref]=version
                    push!(refs,ref)
                end
                targets=Set{Int}()
                for (branch,alternative) in enumerate(evaluated.alternatives)
                    choice,contract=alternative.choice,alternative.contract
                    predicted,rule=contract.frame,contract.rule
                    advanced = [state.history;action[1]]
                    next_history = last(advanced,min(history_width,length(advanced)))
                    successor=projected_program_state(contract,view,next_history;
                        action=item.action,state_history=current_history,history_agenda)
                    after = ProjectedState(predicted,successor.available_actions,next_history)
                    key = state_key(after)
                    # The same frame may also be reached by a different
                    # action whose final typed output has never been read.
                    terminal=!isnothing(joint_goal) && joint_edges[branch].terminal
                    identity=(key,planning_history_version(successor.state_history))
                    bucket = get!(Vector{Int},ids,terminal ? (identity...,:terminal) : identity)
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
                        push!(depths,depths[index]+1)
                        push!(histories,successor.state_history)
                        push!(bucket,length(states))
                        length(states)
                    else
                        bucket[position]
                    end
                    terminal && push!(goals,target)
                    edge=ProjectedEdge(target,rule,choice.expected,projected_effect_proofs(choice),
                        get(contract,:receipt_successor,nothing))
                    push!(get!(Vector{ProjectedEdge},edges,key_action),edge)
                    push!(targets,target)
                    union!(refs,projected_edge_dependencies!(model_versions,knowledge.projections,rule,contract))
                end
                effects[key_action]=SuccessorScope(targets,isempty(targets) ? unknown_truth : proven,evaluated.complete,refs)
            end
        end
        index += 1
    end
    # Internal role, history and mechanism identities are not observations.
    # Only publicly distinguishable frames and legal menus split a branch.
    roots=projected_roots!(states,enabled,effects,edges,census,model_versions)
    if !isnothing(obligations)
        while length(obligations.rows)<length(states)
            push!(obligations.rows,first(obligations.rows))
        end
    end
    observations=Dict(i=>Set([semantic_hash(observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    model = PlanningModel(Set(1:length(states)),enabled,effects,observations,model_versions)
    for state in setdiff(model.states,union(expanded,goals,setdiff(roots,[1])))
        gap=(;state,action=nothing,reason="unexpanded_task_frontier")
        if depths[state]==prefix_depth
            gap=merge(gap,(;prefix_depth))
        end
        push!(gaps,gap)
    end
    return GoalProjection(model,states,edges,roots,census,goals,gaps,work,obs.levels_completed,obligations)
end

function projection_frontier(projection)
    return sort!(unique([g.state for g in projection.gaps if g.reason in
        ("unexpanded_task_frontier","unmodeled_click_domain","unproved_public_history_successor","unread_contact_consumer")]))
end

function projection_inputs(projection;effect_route=false,prefix_depth=nothing)
    frontier=projection_frontier(projection)
    views=[(;id,observable_successor(s.frame,s.actions)...,s.history) for (id,s) in pairs(projection.states)]
    bindings=NamedTuple[]
    joint_goal=nothing
    for ((state,action),read) in sort!(collect(projection.census);by=first)
        outgoing=get(projection.edges,(state,action),())
        edges=[(;edge.rule,edge.expected,edge.target) for edge in outgoing]
        if effect_route
            edges=[merge(edges[i],(;edge.control_proofs,edge.receipt_successor)) for (i,edge) in enumerate(outgoing)]
        end
        if hasproperty(read,:joint_edges)
            joint_goal=read.joint_goal
            edges=[merge(edge,(;joint_goal=read.joint_edges[i])) for (i,edge) in enumerate(edges)]
            read=Base.structdiff(read,(;joint_goal=nothing,joint_edges=nothing))
        end
        push!(bindings,(;state,action,read...,edges))
    end
    inputs=isnothing(joint_goal) ? (;frontier,views,bindings) : (;frontier,views,bindings,joint_goal)
    if !isnothing(projection.obligations)
        inputs=merge(inputs,(contact_boundary=contact_boundary_inputs(projection),))
    end
    isnothing(prefix_depth) && return inputs
    boundary=sort!([g.state for g in projection.gaps if get(g,:prefix_depth,nothing)==prefix_depth])
    # Subsequent contrast probes target intermediate beliefs of this same
    # graph. Keep the original terminal set for their horizon checks.
    prefix=(;version=1,remaining=prefix_depth+1,reserved=1,depth=prefix_depth,boundary,
        terminal=sort!(collect(projection.goals)))
    return merge(inputs,(;prefix))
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

include("ProjectedDimensions.jl")
include("ProjectedMethods.jl")

function record_projection_abstraction_gap!(projection,role_maps,witness)
    if hasproperty(witness.query,:lift_family)
        # Record one obligation, without claiming that a probe was issued.
        family=witness.query.lift_family
        source=first(family.inputs).state
        gap=(state=source,action=nothing,reason="joint_lift_conflict",
            history=projection.states[source].history,query=family)
        if hasproperty(witness,:price)
            any(g->g.reason=="joint_lift_conflict" && g.query==family,projection.gaps) && return nothing
            gap=merge(gap,(;witness.price))
        end
        gap in projection.gaps || push!(projection.gaps,gap)
        return nothing
    end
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
                              require_goal_action=false,root_decision=nothing,open_contrasts=false,joint_goal_plans=false,
                              prefix_depth=nothing)
    projection = project_goal_model(knowledge,obs,last(history,min(history_width,length(history))),
        goal,history_width,max_action_coordinates;meters,state_history,history_agenda,effect_evidence,require_goal_action,
        root_decision,joint_goal_plans,prefix_depth)
    role_maps = Dict{String,NamedTuple}()
    for (i,state) in enumerate(projection.states)
        label = only(projection.model.observations[i])
        get!(role_maps,label) do
            projected_roles(state.frame)
        end
    end
    learned = abstraction_queries(knowledge.projections,obs,projection.states;projection,role_maps,
        before_ref=get(something(root_decision,(;)),:family_before,nothing),
        sequences=get(effect_evidence,:sequence_by_event,nothing),invalid=knowledge.dependencies.invalid,
        excluded=get(something(root_decision,(;)),:excluded_scene_dimensions,()))
    # Direct observations and repairs can search before the public-goal
    # offer loop. Retain their actual scene reads on the same dispatch.
    if !isempty(learned.dimensions) && hasproperty(root_decision,:scene_queries)
        target=hasproperty(goal,:definition) ? goal.definition : semantic_hash(goal_query_record(goal))
        for gap in projection.gaps
            scene=get(something(get(gap,:query,nothing),(;)),:scene_dimension,nothing)
            isnothing(scene) && continue
            push!(root_decision.scene_queries,(before_ref=root_decision.family_before,goal=target,gap=gap,
                reads=unique([learned.reads;scene.event])))
        end
    end
    for event in learned.reads
        projection.model.versions[event] = semantic_hash(knowledge.projections.abstraction_trials[event])
    end
    family_task=nothing
    function lift_proof()
        wire=planning_wire(projection.model,projection.roots,projection.goals,nothing)
        return merge(wire,(projected_inputs=projection_inputs(projection;prefix_depth),))
    end
    lift_target=hasproperty(goal,:definition) ? goal.definition : semantic_hash(goal_query_record(goal))
    lift_context=(target=lift_target,cursors=knowledge.projections.lift_cursors,proof=lift_proof)
    solved = solve_policy(projection.model,projection.roots,projection.goals;depth=prefix_depth,lift_context,
        on_revision=w->record_projection_abstraction_gap!(projection,role_maps,w),
        observation=o->role_maps[o].observation,queries=learned.queries,query_reads=learned.reads)
    if !isnothing(root_decision) && get(root_decision,:recursive_discovery_version,0)>=4 &&
            (!isnothing(projection.obligations) || length(projection.roots)>1 || any(t->length(t.states)>1,values(projection.model.effects)))
        solved=joint_goal_policy(projection.model,projection.roots,projection.goals,solved;
            deadline=prefix_depth,frontier=projection_frontier(projection),obligations=projection.obligations)
        if hasproperty(root_decision,:family_searches)
            target=hasproperty(goal,:definition) ? goal.definition : semantic_hash(goal_query_record(goal))
            wire=planning_wire(projection.model,projection.roots,projection.goals,
                projection.work+length(root_decision.ranked)+1)
            inputs=projection_inputs(projection;prefix_depth)
            proof=merge(wire,(;projected_inputs=inputs))
            family_task=register_family_search!(root_decision,target,proof,solved.family)
        end
    end
    if !isempty(learned.joint) && hasproperty(root_decision,:lift_comparisons) &&
            hasproperty(root_decision,:family_before)
        compare_lift_queries!(root_decision,projection,learned,role_maps,lift_target,solved,prefix_depth)
    end
    cursor = nothing
    certified = isnothing(solved.policy) || isnothing(solved.policy.action) ||
        finite_policy_certificate(projection.model,solved.policy,projection.roots,projection.goals)
    if !certified
        push!(projection.gaps,(state=1,action=solved.policy.action,reason="unproved_sequential_interface"))
    end
    if certified && !isnothing(solved.policy) && !isnothing(solved.policy.action)
        index = index_observed_policy(projection,solved.policy,command)
        refs = Set(ref for model in knowledge.active for ref in model.rule.references
            if haskey(solved.policy.dependencies,model.rule.id))
        cursor = GoalCursor(projection,solved.policy,command,minimum(projection.roots),index,sort!(collect(refs)))
    end
    unresolved=any(g->g.reason in ("unexpanded_task_frontier","unmodeled_click_domain",
        "unproved_public_history_successor","unread_contact_consumer","unproved_sequential_interface"),projection.gaps)
    status = !certified || isnothing(solved.policy) && unresolved ? "incomplete" : solved.status
    if status=="no_policy_in_scope" && (length(projection.roots)>1 ||
            any(t->length(t.states)>1,values(projection.model.effects)))
        future=!isnothing(root_decision) && get(root_decision,:future_distinction_version,0)==1 ? NamedTuple[] : nothing
        conflict=common_policy_conflict(projection.model,projection.roots,projection.goals,learned.queries;future)
        if conflict.status in (:conflict,:needs_operation)
            roots=projection.roots
            proof=merge(planning_wire(projection.model,roots,projection.goals,nothing),
                (;projected_inputs=projection_inputs(projection;prefix_depth)))
            refinement=policy_read_refinement(projection.model,roots,projection.goals,learned.queries;initial=conflict)
            probes=policy_conflict_probes(projection.model,refinement)
            graph=solve_policy(projection.model,roots,projection.goals;abstract=false,root_frontier=true)
            prepared=prepared_policy_probes(projection.model,roots,projection.goals;graph)
            if length(roots)>1 || !isempty(prepared)
                query=(;conflict,proof,columns=[[q[id] for id in conflict.core] for q in learned.queries],refinement,probes,prepared)
                if get(something(root_decision,(;)),:control_routing,false) && !isempty(probes)
                    front=control_distinction_front(projection.model,refinement,projection.goals,probes,graph)
                    query=merge(query,(control_front=front,conflict_family_version=2))
                end
                if !isnothing(future)
                    # Break equal-rank ties only. The test must retain the
                    # entire indistinguishable posterior on arrival.
                    if !isempty(future)
                        posteriors=Set(Tuple(r.successors) for r in future)
                        sort!(prepared;by=p->(p.preparation_rank,p.rank,Tuple(p.belief) ∉ posteriors))
                    end
                    query=merge(query,(;future))
                end
                push!(projection.gaps,(;state=first(conflict.core),action=nothing,reason="common_policy_conflict",query))
            end
        else
            status="incomplete"
        end
    end
    if open_contrasts && status=="incomplete" && certified && isnothing(solved.policy) &&
            any(t->length(t.states)>1,values(projection.model.effects))
        frontier=any(g->g.reason in ("unexpanded_task_frontier","unmodeled_click_domain",
            "unproved_public_history_successor","unread_contact_consumer"),projection.gaps)
        probes=pending_policy_contrasts(projection.model,projection.roots,projection.goals;frontier)
        if !isempty(probes.probes) || !isempty(probes.prepared)
            proof=merge(planning_wire(projection.model,projection.roots,projection.goals,nothing),
                (;projected_inputs=projection_inputs(projection;prefix_depth)))
            query=(;status="incomplete",proof,probes...)
            push!(projection.gaps,(;state=minimum(projection.roots),action=nothing,reason="open_policy_contrast",query))
        end
    end
    return (;cursor,projection,status,search_work=solved.work,family_task,family=get(solved,:family,nothing),role_maps,learned=learned.reads,
        abstraction=get(solved,:abstraction,nothing),dimensions=learned.dimensions)
end

function projected_qualification_change(cursor::GoalCursor,feedback,sequences)
    for node in projected_nodes(cursor.node), projected in projected_rows(cursor.projection,node)
        state,edge=projected.state,projected.edge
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
    end
    return nothing
end

function receipt_groups_current(original,current)
    length(current)==length(original) || return false
    return all(original) do prior
        any(g->g.frame==prior.frame && g.shape==prior.shape && g.actions==prior.actions &&
            issubset(prior.sources,g.sources),current)
    end
end

function receipt_partition_current(witness,latest,target;exact_sources=false)
    isnothing(latest) && return false
    # A new example with the same pixels can still lack a required typed
    # reading. A terminal edge must be re-planned against that new example.
    supported(sources)=exact_sources ? witness.sources==sources : issubset(witness.sources,sources)
    if !hasproperty(witness,:partition)
        return latest.frame==target.frame && latest.actions==target.actions && supported(latest.sources)
    end
    groups=get(latest,:groups,nothing)
    !isnothing(groups) && receipt_groups_current(witness.partition,successor_partition(groups)) || return false
    return any(g->g.frame==target.frame && g.actions==target.actions && supported(g.sources),groups)
end

function recheck_receipt_successors(cursor::GoalCursor,obs,read_successor)
    p=cursor.projection
    evidence=Set{String}()
    for node in projected_nodes(cursor.node), row in projected_rows(p,node)
        state,edge=row.state,row.edge
        witness=edge.receipt_successor
        if !isnothing(witness)
            before=p.states[state]
            input=(;game_id=obs.game_id,levels_completed=p.level,frames=[before.frame],available_actions=before.actions)
            latest=isnothing(read_successor) ? nothing : read_successor(input,concrete_action(node.action),witness.history)
            target=p.states[edge.target]
            binding=get(p.census,(state,node.action),nothing)
            exact_sources=hasproperty(binding,:joint_edges) && binding.joint_edges[row.position].terminal
            if !receipt_partition_current(witness,latest,target;exact_sources)
                return (;evidence,change=(;state,action=node.action,witness,
                    current=isnothing(latest) ? nothing : latest.sources))
            end
            for group in get(witness,:partition,(witness,)), source in group.sources
                push!(evidence,source.before,source.event)
            end
        end
    end
    return (;evidence,change=nothing)
end

function live_projection_binding(current)
    outcomes=[(;b.contract.rule,b.choice.expected,
        observable_successor(b.contract.frame,b.contract.coverage.next_actions)...,
        control_proofs=projected_effect_proofs(b.choice),
        receipt_successor=get(b.contract,:receipt_successor,nothing),
        support_reads=sort!(unique(b.contract.coverage.reads)),
        review_reads=sort!(projection_review_reads(get(b.contract,:successor_review,nothing))))
        for b in current.alternatives]
    return (;current.census,outcomes)
end

function live_goal_step(cursor::GoalCursor, knowledge, decision, obs;require_successor=false,explain=false)
    p = cursor.projection
    node=cursor.node
    if !isnothing(p.obligations)
        obligation_certificate(node,p.obligations) && contact_boundary_maintain(p.obligations.scope,last(obs.frames))===true ||
            return (reason="invalidated_suffix",item=nothing)
    end
    revalidate_policy(p.model,node,node.belief)=="ready" || return (reason="invalidated_suffix",item=nothing)
    for id in node.belief
        state=p.states[id]
        plan_ref("pending_action",cursor.root_command,id) ∉ cursor.index.invalid ||
            return (reason="invalidated_suffix",item=nothing)
        state.frame == last(obs.frames) && state.actions == sort(obs.available_actions) &&
            obs.levels_completed == p.level ||
            return (reason="public_observation_changed",item=nothing)
        version=get(p.model.versions,planning_history_dependency(id),nothing)
        if !isnothing(version)
            current=planning_history_version(get(decision,:state_history,nothing))
            if version!=current
                rejected=(reason="public_history_changed",item=nothing)
                return explain ? merge(rejected,(change=(;state=id,version,current),)) : rejected
            end
        end
    end
    active = live_planning_versions(knowledge)
    evidence=Set(ref for scope in values(knowledge.projections.scopes) for trial in scope.trials
        for ref in (trial.before_ref,trial.event))
    effect_evidence=get(decision,:projected_effect_evidence,(;))
    read_successor=get(effect_evidence,:receipt_successors,nothing)
    observed=recheck_receipt_successors(cursor,obs,read_successor)
    isnothing(observed.change) || return (reason="projected_receipt_successor_changed",item=nothing,receipt_change=observed.change)
    union!(evidence,observed.evidence)
    invalid=planning_withdrawals(knowledge)
    for ref in keys(cursor.node.dependencies)
        event=projected_refutation_event(ref)
        if ref in invalid || (!isnothing(event) && event in invalid)
            delete!(active,ref)
            continue
        end
        if !isnothing(event)
            current=projected_refutation_version(knowledge.projections,event)
            isnothing(current) || (active[ref]=current)
            continue
        end
        ref in evidence && (active[ref]=ref)
        fact = get(knowledge.projections.abstraction_trials,ref,nothing)
        if !isnothing(fact)
            if !scene_source_live(fact,invalid)
                delete!(active,ref)
            else
                active[ref]=semantic_hash(fact)
            end
        end
    end
    for (source,version) in cursor.node.dependencies
        current=get(active,source,nothing)
        current==version && continue
        rejected=(reason="dependency_changed",item=nothing)
        return explain ? merge(rejected,(change=(;source,version,current),)) : rejected
    end
    sequences=get(effect_evidence,:sequence_by_event,nothing)
    effect_change=projected_qualification_change(cursor,knowledge.query_feedback,sequences)
    isnothing(effect_change) || return (reason="projected_effect_qualification_changed",item=nothing,effect_change)
    selected=findfirst(it->action_key(it.action)==node.action,decision.ranked)
    isnothing(selected) && return (reason="live_binding_unproved",item=nothing)
    item=decision.ranked[selected]
    history=p.states[cursor.state].history
    current=projected_alternatives(knowledge,item,obs,history;state_history=get(decision,:state_history,nothing))
    function reject_binding(reason)
        explain || return (;reason,item=nothing)
        return (;reason,item=nothing,change=live_projection_binding(current))
    end
    current.complete || return reject_binding("live_successor_unproved")
    # Equality in both directions. A newly admitted rival is as important as
    # the disappearance of a previously relied-on proof.
    rows=collect(projected_rows(p,node))
    function matches(row,c)
        edge=row.edge
        after=p.states[edge.target]
        prior=edge.receipt_successor
        latest=get(c.contract,:receipt_successor,nothing)
        if hasproperty(prior,:partition) || hasproperty(latest,:partition)
            hasproperty(prior,:partition) && hasproperty(latest,:partition) &&
                prior.source==latest.source && prior.context==latest.context && prior.history==latest.history &&
                receipt_groups_current(prior.partition,latest.partition) || return false
        end
        return edge.rule==c.contract.rule && edge.expected==c.choice.expected &&
            c.contract.frame==after.frame && c.contract.coverage.next_actions==after.actions &&
            projected_effect_proofs(c.choice)==edge.control_proofs
    end
    branches=current.alternatives
    all(r->any(c->matches(r,c),branches),rows) && all(c->any(r->matches(r,c),rows),branches) ||
        return reject_binding("frame_patch_changed")
    chosen=if length(branches)==1
        c=only(branches)
        merge(item,(;chosen=c.choice,projection=c.contract.frame,projection_contract=c.contract,projection_probe=nothing))
    else
        # There is no single forecast to declare or to apply as a patch.
        merge(item,(;chosen=nothing,projection=nothing,projection_contract=nothing,
            projection_probe=nothing,projected_choices=branches))
    end
    ready=(reason="ready",item=chosen)
    return explain ? merge(ready,(live=live_projection_binding(current),)) : ready
end

function projected_receipt_goal(cursor,item)
    isnothing(cursor) && return nothing
    rows=collect(projected_rows(cursor.projection,cursor.node))
    length(rows)==1 && !isnothing(only(rows).edge.receipt_successor) || return nothing
    projection=get(item,:projection_contract,nothing)
    hasproperty(projection,:receipt_successor) && projection_allowed(projection;require_actions=true) || return nothing
    return (;cursor.root_command,cursor.state,contract=projection.id,version=projection.version)
end

function confirm_goal_step(cursor::GoalCursor, obs, assessment;state_history=nothing,
                           alternatives=(),effects=nothing,boundary=nothing,groups=nothing,qualified=false)
    p,node=cursor.projection,cursor.node
    invalid(status,kind)=(;status,next=nothing,invalidation=goal_invalidation!(cursor,kind))
    unread=(status="suspended_unobserved_query",next=nothing,invalidation=nothing)
    obs.state=="GAME_OVER" && return invalid("withdrawn_public_transition","condition")
    if !isnothing(p.obligations)
        guard=contact_boundary_maintain(p.obligations.scope,last(obs.frames))
        isnothing(guard) && return unread
        guard || return invalid("withdrawn_public_transition","condition")
    end
    rows=collect(projected_rows(p,node))
    frames=filter(r->p.states[r.edge.target].frame==last(obs.frames),rows)
    isempty(frames) && return invalid("withdrawn_after_feedback","relation")
    matching=filter(frames) do r
        t=r.edge.target
        obs.state=="WIN" ? t in p.goals : obs.levels_completed==p.level && p.states[t].actions==sort(obs.available_actions)
    end
    isempty(matching) && return invalid("withdrawn_public_transition","condition")
    labels=Set(only(p.model.observations[r.edge.target]) for r in matching)
    length(labels)==1 || return unread
    label=only(labels)
    belief=Set(r.edge.target for r in matching)
    child=get(node.branches,label,nothing)
    !isnothing(child) && child.belief==belief || return invalid("withdrawn_public_transition","condition")
    for r in matching
        edge=r.edge
        history=get(p.model.versions,planning_history_dependency(edge.target),nothing)
        if !isnothing(history)
            isnothing(qualified_history_read(state_history)) && return unread
            history==planning_history_version(state_history) || return invalid("withdrawn_public_history","condition")
        end
        # Learned goals already checked every applicable port of this
        # visible branch against this dispatch in evaluate_control_use.
        qualified && continue
        observed=assessment
        if !isempty(alternatives)
            found=findfirst(c->c.contract.rule==edge.rule && c.choice.expected==edge.expected &&
                c.contract.frame==last(obs.frames) && c.contract.coverage.next_actions==p.states[edge.target].actions,
                alternatives)
            isnothing(found) && return unread
            choice=alternatives[found].choice
            observed=measure_joint((model=choice.model.rule,fragments=choice.fragments),last(obs.frames);
                effects,groups,boundary)
        end
        statuses=[get(observed.assessments,key,"unknown") for key in keys(edge.expected)]
        if "refuted" in statuses
            binding=any(startswith(query,"selection-") && result=="refuted" for (query,result) in observed.assessments)
            return invalid("withdrawn_after_feedback",binding ? "binding" : "relation")
        end
        all(==("supported"),statuses) || return unread
    end
    live = continue_policy(p.model,node,label,belief)
    live.status == "ready" || return (status=live.status,next=nothing,
        invalidation=live.status == "achieved" ? nothing : goal_invalidation!(cursor,"condition"))
    return (status="supported",invalidation=nothing,
        next=GoalCursor(p,live.policy,cursor.root_command,minimum(belief),
            index_observed_policy(p,live.policy,cursor.root_command),cursor.definitions))
end

function projected_trace(cursor::GoalCursor;goal_action=nothing)
    trace = []
    p = cursor.projection
    ranks=Dict{Tuple{Set{Int},ConcreteAction},Int}()
    for node in projected_nodes(cursor.node)
        belief=projected_belief(node)
        for row in projected_rows(p,node)
            edge,id=row.edge,row.state
            action=node.action
            label=only(p.model.observations[edge.target])
            child=node.branches[label]
            step=Dict{String,Any}("before"=>id,"after"=>edge.target,"action"=>action,"rule"=>edge.rule,
                "expected"=>edge.expected,"belief"=>belief,"label"=>label,
                "next_belief"=>projected_belief(child),"next_command"=>child.action,"rank"=>projected_rank(node,ranks))
            if haskey(p.census,(id,action))
                binding=p.census[(id,action)]
                sources=binding.receipts
                hasproperty(binding,:joint_edges) && (step["joint_goal"]=binding.joint_edges[row.position])
                step["support_reads"]=sort!(unique([ref for r in sources if r.rule==edge.rule for ref in r.reads]))
            end
            isempty(edge.control_proofs) || (step["control_proofs"]=edge.control_proofs)
            isnothing(edge.receipt_successor) || (step["receipt_successor"]=edge.receipt_successor)
            if !isnothing(goal_action)
                successor=p.states[edge.target]
                prepares=isnothing(child.action)
                next_action=prepares ? goal_action : concrete_action(child.action)
                step["successor"]=(;frame=frame_key(successor.frame),shape=size(successor.frame),actions=successor.actions,
                    p.level,history_version=get(p.model.versions,planning_history_dependency(edge.target),nothing),next_action,prepares)
            end
            push!(trace,step)
        end
    end
    return trace
end

# Before the first advance the experiment asks whether the witnessed input
# of B can be reached again. A shared route only establishes that input.
# No predicted port or successful branch grants control or proves A necessary.
function effect_route_denial(root,goals,remaining;prefix_depth=nothing)
    isempty(root.branches) && return "incomplete_root"
    length(root.branches)>1 || return "unsplit_root"
    any(b->issubset(b.belief,goals),root.branches) || return "missing_demonstration"
    if isnothing(root.guaranteed)
        if !isnothing(prefix_depth)
            root.status==:work_limit && return "work_limit"
            root.status==:incomplete && return "incomplete_route"
        end
        return "no_common_route"
    end
    root.guaranteed<remaining || return "insufficient_budget" # reserve B
    return nothing
end

function reject_effect_route!(routes,goal,previous,proof,reason)
    push!(routes.rejections,(;goal.definition,previous,proof,reason))
    return nothing
end

function reject_effect_route!(routes,goal,previous,proof,checked::NamedTuple)
    change=get(checked,:change,get(checked,:effect_change,get(checked,:receipt_change,nothing)))
    isnothing(change) && return reject_effect_route!(routes,goal,previous,proof,checked.reason)
    push!(routes.rejections,(;goal.definition,previous,proof,checked.reason,change))
    return nothing
end

function effect_route_offer(goal,item,cursor,root_command,confirmed,proof,live)
    isnothing(cursor)==isnothing(live) || error("Missing or misplaced effect route recheck")
    previous=isempty(confirmed) ? nothing : last(confirmed)
    operation=isnothing(cursor) ? "test_prepared_effect" : "route_observed_effect"
    steps=isnothing(cursor) ? Any[] : projected_trace(cursor;goal_action=goal.condition.consumer)
    route=(;root_command,confirmed,steps,proof)
    capability=(;goal,previous,route)
    isnothing(live) || (capability=merge(capability,(;live)))
    reads=effect_preparation_reads(capability)
    query=Dict{String,Any}("relation"=>"experimental_effect","definition"=>goal.definition,
        "condition"=>goal.condition,"reads"=>goal.reads)
    note=Dict{String,Any}("operation"=>operation,"status"=>"experimental","goal"=>query,
        "event_reads"=>reads,"prepared_by"=>previous,"effect_route"=>route)
    return (;item=merge(item,(;reason=operation)),note,cursor=nothing,effect_cursor=cursor,capability)
end

function plan_effect_route(routes,goal,decision,obs,before_ref,remaining)
    (;knowledge,agenda,history,coordinates,meters,root_command)=routes
    c=goal.condition
    action=action_key(c.producer)
    width=goal_history_width(knowledge)
    # Reuse the public observable predicate, without constructing an
    # advancement offer or training a control qualification from its result.
    target=PublicPreparation(goal.definition,obs.levels_completed,sort(obs.available_actions),
        c.consumer,(;kind=:observed_context,context=c.prepared),goal.reads,nothing)
    prefix_depth=preparation_depth(decision,remaining)
    projection=project_goal_model(knowledge,obs,last(history,min(width,length(history))),target,width,coordinates;
        meters,state_history=get(decision,:state_history,nothing),history_agenda=agenda,
        effect_evidence=get(decision,:projected_effect_evidence,(;)),require_goal_action=true,root_decision=decision,
        prefix_depth)
    root_width=length(get(projection.model.enabled,1,()))
    compared=root_action_consequences(projection.model,projection.roots,projection.goals,[action];
        before_ref,goal_ref=goal.definition,max_work=projection.work+root_width+1,
        projected_inputs=projection_inputs(projection;effect_route=true,prefix_depth))
    proof=compared.domain.projection
    routes.proofs[proof]=compared.proof
    denial=effect_route_denial(compared.results[action],projection.goals,remaining;prefix_depth)
    isnothing(denial) || return reject_effect_route!(routes,goal,nothing,proof,denial)
    node=compared.policies[action]
    index=index_observed_policy(projection,node,root_command)
    definitions=sort!(unique(String[ref for model in knowledge.active if haskey(node.dependencies,model.rule.id)
        for ref in model.rule.references]))
    cursor=GoalCursor(projection,node,root_command,minimum(projection.roots),index,definitions)
    launch=live_goal_step(cursor,knowledge,decision,obs;require_successor=true,explain=true)
    isnothing(launch.item) && return reject_effect_route!(routes,goal,nothing,proof,launch)
    return effect_route_offer(goal,launch.item,cursor,root_command,String[],proof,launch.live)
end

function resume_effect_route(routes,pending,decision,obs,remaining)
    (;capability,effect_route,event,effect_cursor)=pending
    (;root_command,confirmed,proof)=effect_route
    last(confirmed)==event || error("Detached public effect route")
    reject(reason)=reject_effect_route!(routes,capability,event,proof,reason)
    c=capability.condition
    # The demonstration had no refined input for B. Discovery of one retires
    # the old route, even if its visible endpoint has stayed unchanged.
    haskey(routes.agenda.history_scopes,c.prepared) && return reject("refined_effect_history")
    if isnothing(effect_cursor)
        relation_context(obs)==c.prepared && c.consumer["id"] in obs.available_actions ||
            return reject("public_observation_changed")
        item=bind_effect_command!(decision,c.consumer)
        live=nothing
    else
        projected_rank(effect_cursor.node)<remaining || return reject("insufficient_budget")
        # The witnessed continuation can be a legal coordinate outside the
        # current visual shortlist. Bind it before checking all live rivals.
        action=concrete_action(effect_cursor.node.action)
        action["id"] in obs.available_actions && bind_effect_command!(decision,action)
        checked=live_goal_step(effect_cursor,routes.knowledge,decision,obs;require_successor=true,explain=true)
        isnothing(checked.item) && return reject(checked)
        item,live=checked.item,checked.live
    end
    return effect_route_offer(capability,item,effect_cursor,root_command,confirmed,proof,live)
end

function effect_route_outcome(note,action,previous,next)
    route=note["effect_route"]
    c=note["goal"]["condition"]
    initial=isempty(route.confirmed)
    final=isempty(route.steps)
    note["prepared_by"]==(initial ? nothing : last(route.confirmed)) &&
        note["operation"]==(final ? "test_prepared_effect" : "route_observed_effect") ||
        error("Effect route changed its frozen prefix")
    if final
        !initial && action==c.consumer && relation_context(previous)==c.prepared ||
            error("Effect route did not reach the consumer's original input")
    else
        !initial || action==c.producer && relation_context(previous)==c.origin ||
            error("Effect route substituted its demonstrated command")
        first(route.steps)["action"]==action_key(action) || error("Effect route substituted its planned command")
    end
    next.state=="NOT_FINISHED" && receipt_query_boundary(previous,next).reason==:continuous ||
        return :effect_boundary
    if final
        relation_context(next)==c.expected || return :effect_mismatch
        return length(route.confirmed)==1 ? :effect_repeated : :effect_transferred
    end
    label=semantic_hash(observable_successor(last(next.frames),next.available_actions))
    head=first(route.steps)
    matching=filter(s->s["rank"]==head["rank"] && s["label"]==label,route.steps)
    isempty(matching) && return :effect_mismatch
    prepared=relation_context(next)==c.prepared
    all(s->s["successor"].prepares==prepared && s["successor"].level==next.levels_completed,matching) ||
        return :effect_mismatch
    return prepared ? :effect_prepared : :effect_routed
end

function effect_route_branch(cursor,label)
    projection=cursor.projection
    belief=Set(r.edge.target for r in projected_rows(projection,cursor.node)
        if label==only(projection.model.observations[r.edge.target]))
    step=continue_policy(projection.model,cursor.node,label,belief)
    isnothing(step.policy) && return step
    step.policy.belief==belief || error("Effect route lost a visible interpretation")
    return step
end

function next_effect_route(note,cursor,event,obs)
    feedback=note["public_goal_feedback"]
    route=note["effect_route"]
    query=note["goal"]
    feedback.query_status in (:effect_prepared,:effect_routed) && feedback.event==event &&
        feedback.scope==query["definition"] && cursor.root_command==route.root_command &&
        event ∉ route.confirmed && event ∉ query["reads"] || error("Invalid effect route confirmation")
    label=semantic_hash(observable_successor(last(obs.frames),obs.available_actions))
    projection=cursor.projection
    step=effect_route_branch(cursor,label)
    step.status==(feedback.query_status==:effect_prepared ? "achieved" : "ready") ||
        error("Effect route did not retain the complete visible branch")
    effect_cursor=if step.status=="ready"
        GoalCursor(projection,step.policy,route.root_command,minimum(step.policy.belief),
            index_observed_policy(projection,step.policy,route.root_command),cursor.definitions)
    end
    capability=(definition=query["definition"],condition=query["condition"],reads=query["reads"])
    effect_route=(;route.root_command,confirmed=[route.confirmed;event],route.proof)
    return (;capability,event,effect_route,effect_cursor)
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
    record=Dict{String,Any}("status"=>result.status,"scope"=>"observed_frame_patches","abstraction"=>mapping,
        "roots"=>sort!(collect(p.roots)),"projected_inputs"=>projection_inputs(p),"projection_work"=>p.work,"search_work"=>result.search_work,"gaps"=>p.gaps,
        "expanded_states"=>sort!(collect(setdiff(keys(p.model.enabled),p.goals))),
        "frontier_states"=>sort!(collect(setdiff(p.model.states,keys(p.model.enabled)))),
        "states"=>[Dict("id"=>i,"frame_sha256"=>frame_key(state.frame),
            "actions"=>state.actions,"goal"=>(i in p.goals),"shape"=>size(state.frame),"history"=>state.history,
            "observation"=>only(p.model.observations[i])) for (i,state) in enumerate(p.states)],
        "edges"=>[Dict("before"=>index,"action"=>action,"after"=>edge.target,
            "rule"=>edge.rule,"expected"=>edge.expected,
            "reads"=>sort!(collect(transition_view(p.model,index,action).dependencies)))
            for ((index,action),rows) in sort!(collect(p.edges);by=first) for edge in rows],
        "steps"=>isnothing(result.cursor) ? [] : projected_trace(result.cursor),
        "readers"=>isnothing(result.cursor) ? Dict() :
            Dict(key=>sort!(collect(value)) for (key,value) in result.cursor.index.readers))
    isnothing(get(result,:family,nothing)) || (record["family_control"]=result.family)
    return record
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
    ids=IdDict{typeof(policy),Int}()
    nodes=NamedTuple[]
    states=Set{Int}()
    function add(node)
        haskey(ids,node) && return ids[node]
        id=length(nodes)+1
        ids[node]=id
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

function projected_binding_reads(p,key,rules)
    dependencies=copy(rules)
    for r in p.census[key].receipts
        r.rule in rules && union!(dependencies,r.reads)
    end
    union!(dependencies,filter(r->startswith(r,PROJECTED_REFUTATION_PREFIX),p.model.effects[key].dependencies))
    return dependencies
end

function freeze_prepared_comparison!(proof,p,probe)
    versions=Dict{String,String}()
    for s in probe.belief
        for ref in transition_view(p.model,s,probe.action).dependencies
            versions[ref]=p.model.versions[ref]
        end
    end
    # Freeze all alternatives, including those outside the tested pair.
    # A later visit must still support this exact joint action relation.
    for node in proof["nodes"]
        action=isnothing(node["action"]) ? probe.action : Tuple(node["action"])
        node["candidates"]=[p.census[(s,action)].candidates for s in node["belief"]]
        node["bindings"]=[(;state=s,edge.rule,edge.expected,
            versions=Dict(r=>p.model.versions[r] for r in projected_binding_reads(p,(s,action),Set([edge.rule]))),
            successor=observable_successor(p.states[edge.target].frame,p.states[edge.target].actions))
            for s in node["belief"] for edge in p.edges[(s,action)]]
    end
    proof["comparison"]=(;probe.belief,probe.action,versions)
    return parse_json(JSON.json(proof))
end

function experiment_reachability(projection,target;depth=nothing,receipt_census=nothing,game=nothing,comparison=nothing,delayed=nothing)
    model=projection.model
    prepare_comparison=!isnothing(comparison)
    target==1 && !prepare_comparison && isnothing(delayed) && return (;status="achieved",proof=nothing)
    goal=prepare_comparison ? Set(comparison.belief) : Set([target])
    census_cache=Dict{Tuple{Int,ConcreteAction},Union{Nothing,Vector{NamedTuple}}}()
    plan(m)=hasproperty(comparison,:trail) ? joint_experiment_route(m,projection.roots,comparison,depth) :
        isnothing(delayed) ? solve_policy(m,projection.roots,goal;abstract=false,depth,prepare_comparison) :
        delayed_route(m,projection.roots,target,depth,delayed)
    route=plan(model)
    while !isnothing(route.policy)
        finite_policy_certificate(model,route.policy,projection.roots,goal) ||
            return (;status="uncertified_policy",proof=nothing)
        proof=isnothing(route.policy.action) ? nothing : experiment_policy_record(projection,route.policy,target)
        if !isnothing(delayed)
            proof["delayed"]=parse_json(JSON.json(delayed))
            if !isnothing(receipt_census)
                peer=delayed_peer_evidence(projection,delayed,receipt_census,game)
                isnothing(peer) && return (;status="unverified_competing_path",proof=nothing)
                proof["delayed"]["peer"]=peer
            end
        end
        if prepare_comparison
            (isnothing(proof) || isnothing(receipt_census)) && return (;status="incomplete",proof=nothing)
            proof=freeze_prepared_comparison!(proof,projection,comparison)
        end
        (isnothing(proof) || isnothing(receipt_census)) && return (;route.status,proof)
        states=Dict(s["id"]=>s for s in proof["states"])
        rejected=Tuple{Int,ConcreteAction}[]
        for node in proof["nodes"], scope in node["scopes"]
            command=Tuple(node["action"])
            key=(scope["state"],command)
            sources=get!(census_cache,key) do
                receipt_census(game,proof["level"],states[scope["state"]],command,[states[t] for t in scope["targets"]])
            end
            if isnothing(sources) || isempty(sources)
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
        route=plan(model)
    end
    (prepare_comparison || !isnothing(delayed)) && return (;route.status,proof=nothing)
    route.status=="no_policy_in_scope" || return (;route.status,proof=nothing)
    # A failure of the common-policy search may still permit an existential
    # route. A truncated public action census cannot establish unreachability.
    visited=copy(projection.roots)
    queue=sort!(collect(visited))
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
                                      receipt_census=nothing,game=nothing,comparison=nothing,delayed=nothing)
    command=Tuple(note["command"])
    reach=if !legal_projected_experiment(projection.states[target],command)
        (;status="target_action_unavailable",proof=nothing)
    elseif !isnothing(remaining) && remaining<=0
        (;status="depth_limit",proof=nothing)
    else
        experiment_reachability(projection,target;depth=isnothing(remaining) ? nothing : remaining-1,
            receipt_census,game,comparison,delayed)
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
    if haskey(proof,"delayed")
        append!(reads,projected_receipt_dependencies(proof["delayed"]["future"]["versions"]))
        for edge in get(proof["delayed"],"peer",()), source in edge["receipts"]
            push!(reads,source["before"],source["event"])
        end
    end
    if haskey(proof,"comparison")
        append!(reads,projected_receipt_dependencies(proof["comparison"]["versions"]))
    end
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

# Splitting a root cannot turn a multi-valued rule into a single-valued one.
# Refutation is safe only if all outcomes of each cited rule are retained.
function complete_comparison_rules(original,bound)
    isempty(bound) && return false
    rules=Set(e.rule for e in bound)
    retained=Set((e.rule,e.target) for e in bound)
    return all(e->e.rule ∉ rules || (e.rule,e.target) in retained,original)
end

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
                                receipt_census=nothing,conflict_probes=false,partition_probes=false)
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
    witnesses=NamedTuple[]
    if observable_successors && conflict_probes
        for gap in projection.gaps
            if gap.reason=="joint_lift_conflict"
                append!(witnesses,lift_experiments(gap.query))
                continue
            end
            gap.reason in ("common_policy_conflict","open_policy_contrast") || continue
            problem=semantic_hash(parse_json(JSON.json(gap.query)))
            if gap.reason=="open_policy_contrast"
                for probe in Iterators.flatten((gap.query.probes,gap.query.prepared))
                    push!(witnesses,(;probe...,problem))
                end
                continue
            end
            direct=gap.query.probes
            if hasproperty(gap.query,:control_front)
                # A witnessed loss in any successor disqualifies that direct
                # experiment. Sort only within this problem's frozen census.
                order=Dict(r.action=>i for (i,r) in pairs(gap.query.control_front) if r.ordinary)
                direct=sort!(filter(p->haskey(order,p.action),direct);by=p->order[p.action])
            end
            for probe in direct
                probe.guaranteed==0 && continue
                push!(witnesses,(;probe...,problem))
            end
            for probe in get(gap.query,:prepared,())
                push!(witnesses,(;probe...,problem))
            end
            for probe in direct
                probe.guaranteed==0 && push!(witnesses,(;probe...,problem))
            end
        end
    end
    retry_gaps=NamedTuple[]
    if observable_successors && get(decision,:recursive_discovery_version,0)>=1
        delayed=NamedTuple[]
        for gap in projection.gaps
            gap.reason=="no_public_distinguishing_command" && hasproperty(gap.query,:future) || continue
            push!(retry_gaps,gap)
            candidates=delayed_witnesses(projection,gap)
            if isempty(candidates)
                push!(reachability,(question=semantic_hash(parse_json(JSON.json(gap.query.future))),target=gap.state,
                    command=nothing,status="unverified_delayed_distinction"))
            end
            append!(delayed,candidates)
        end
        append!(witnesses,sort!(delayed;by=w->(w.delayed.start!=1,length(w.delayed.future.steps))))
    end
    function propose(witness)
        joint=get(witness,:lift_probe,nothing)
        states=isnothing(joint) ? (witness.state,witness.other) : joint["members"]
        delayed=get(witness,:delayed,nothing)
        conflict=hasproperty(witness,:problem)
        group=!isnothing(joint) && joint["version"]>=2
        direct=group && !haskey(joint,"route") && Set(states)==projection.roots
        function blocked(reason)
            push!(reachability,(question=joint["problem"],target=witness.state,command=witness.action,status=reason))
            return nothing
        end
        if group
            all((get(projection.model.versions,k,nothing)==v for (k,v) in joint["versions"])) ||
                return blocked("changed_source_version")
            # Root aliases need no navigation. For a prepared question
            # keep the complete joint belief right through the endpoint.
            all(s->legal_projected_experiment(projection.states[s],witness.action),states) ||
                return blocked("target_action_unavailable")
            views=[experiment_state(projection,s) for s in states]
            allequal([(v.frame,v.shape,v.actions,v.history,v.history_version) for v in views]) ||
                return blocked("distinct_public_inputs")
        end
        prepared=conflict && hasproperty(witness,:targets)
        if conflict && !prepared && (partition_probes || get(witness,:pending,false))
            original=projection.edges[(1,witness.action)]
            all(s->complete_comparison_rules(original,projection.edges[(s,witness.action)]),states) || return nothing
        end
        if prepared
            # State 1 is the original unfactored decision. A loop back
            # to that same input cannot establish a future distinction.
            1 in witness.belief && return nothing
            all(s->legal_projected_experiment(projection.states[s],witness.action),witness.belief) || return nothing
            # The public prefix must apply to both sides. Never infer a
            # contrast by comparing different history cells at the endpoint.
            allsame=[experiment_state(projection,s) for s in witness.belief]
            allequal([(v.frame,v.shape,v.actions,v.history,v.history_version) for v in allsame]) || return nothing
            # A mechanism with multiple possible outcomes cannot be
            # refuted by comparing just one of its bindings.
            all(enumerate(states)) do (i,s)
                edges=projection.edges[(s,witness.action)]
                rules=Set(e.rule for e in edges if e.target==witness.targets[i])
                !isempty(rules) && all(e->e.rule ∉ rules || e.target==witness.targets[i],edges)
            end || return nothing
        end
        # Both factored roots represent the actual public input. Their ids
        # distinguish hypotheses, not locations to navigate to.
        target=direct || conflict && !prepared ? 1 : witness.state
        comparisons = [begin
            scope = transition_view(projection.model,s,witness.action)
            source=experiment_state(projection,s)
            dependencies=group ? Set(witness.support[i].reads) : scope.dependencies
            targets=prepared ? (witness.targets[i],) : scope.states
            if conflict
                # Never attribute the union of all possible successors to a
                # narrowed binding. Carry only sources of the retained edges.
                key=(s,witness.action)
                rules=Set(e.rule for e in projection.edges[key] if e.target in targets)
                dependencies=projected_binding_reads(projection,key,rules)
            end
            row=Dict{String,Any}("state"=>s,"before"=>source.frame,"history"=>source.history,
                "public_roles"=>projected_roles(projection.states[s].frame).roles,"domain"=>string(scope.domain),
                "versions"=>Dict(ref=>projection.model.versions[ref] for ref in dependencies),
                "complete"=>scope.complete,"reads"=>sort!(collect(dependencies)))
            if observable_successors
                row["source_shape"]=source.shape
                row["source_actions"]=source.actions
                row["source_history_version"]=source.history_version
                futures=[observable_successor(projection.states[t].frame,projection.states[t].actions) for t in targets]
                row["successors"]=sort!(unique(futures);by=successor_key)
                if partition_probes && (conflict || group)
                    partition=get(projection.census[(s,witness.action)],:partition,nothing)
                    # All prior groups stay dependencies. Only the declared
                    # outcomes are predictions of the retained rules.
                    isnothing(partition) || (row["partition"]=partition)
                end
            else
                row["frames"]=sort!(unique([frame_key(projection.states[t].frame) for t in scope.states]))
            end
            row
        end for (i,s) in enumerate(states)]
        obligation = Dict{String,Any}(goal_query_record(goal))
        get!(() -> semantic_hash(obligation),obligation,"definition")
        reads = sort!(unique([ref for row in comparisons for ref in row["reads"]]))
        events = String[ref for row in comparisons for ref in projected_receipt_dependencies(row["versions"])]
        if !isnothing(knowledge)
            append!(events,[a.rule.training_event for a in knowledge.active if a.rule.id in reads])
        end
        material=Any[obligation["definition"],witness.action,comparisons]
        isnothing(joint) || push!(material,joint)
        question = semantic_hash(material)
        outcomes=comparison_outcomes.(comparisons)
        comparable=all(c->c["domain"]==string(proven),comparisons) && all(!isempty,outcomes)
        separated=if isnothing(joint)
            length(comparisons)==2 || error("Pair experiment changed its arity")
            (comparisons[1]["complete"] && !issubset(outcomes[2],outcomes[1])) ||
                (comparisons[2]["complete"] && !issubset(outcomes[1],outcomes[2]))
        else
            matching_lift_outcomes(witness.support,comparisons)
        end
        if !comparable || !separated
            push!(reachability,(;question,target=witness.state,command=witness.action,status="predictions_not_distinguishable"))
            return nothing
        end
        if !isnothing(knowledge) && !isnothing(obs) && any(r->r["question"]==question &&
                r["game"]==obs.game_id && r["level"]==obs.levels_completed && r["status"]=="resolved",
                values(knowledge.projections.abstraction_trials))
            group && push!(reachability,(;question,target,command=witness.action,status="already_resolved"))
            return nothing
        end
        note=Dict{String,Any}("operation"=>"test_control_abstraction","status"=>"experimental","goal"=>obligation,
                "phase"=>target==1 && !prepared && isnothing(delayed) ? "intervention" : "preparation","event_reads"=>unique(events),
                "definition_reads"=>reads,"question"=>question,
                "witness_state"=>witness.state,"competing_state"=>witness.other,"command"=>witness.action,
                "comparisons"=>comparisons)
        source=get(something(get(witness,:query,nothing),(;)),:scene_source,nothing)
        if !isnothing(source) && observable_successors
            note["scene_distinction"]=(;source,witness.query.scene_definition,witness.query.definition,witness.query.expected)
            union!(note["event_reads"],[source])
        end
        isnothing(joint) || (note["lift_probe"]=joint)
        observable_successors && (note["observable_successor_version"]=1)
        isnothing(delayed) || (note["delayed_distinction_version"]=1)
        if conflict
            note["policy_conflict_probe"]=witness
        end
        comparison=prepared ? witness : group && !direct ? (;belief=sort(collect(states)),witness.action) : nothing
        if group && haskey(joint,"route")
            comparison=merge(comparison,(trail=joint["trail"],))
        end
        offer=abstraction_experiment_offer(projection,decision,target,note,reachability;remaining,receipt_census,game,
            comparison,delayed)
        isnothing(offer) || attach_scene_method!(offer.note,knowledge,decision,obs)
        return offer
    end
    i=1
    while i<=length(witnesses)
        witness=witnesses[i]
        marker=get(witness,:lift_probe,nothing)
        if isnothing(marker) || marker["version"]<2
            offer=propose(witness)
            isnothing(offer) || return offer
            i+=1
            continue
        end
        # Probe order already compares the entire future family. Retain
        # the remaining same-problem reachability decisions for replay.
        alternatives=NamedTuple[]
        first_ready=nothing
        while i<=length(witnesses)
            trial=witnesses[i]
            other=get(trial,:lift_probe,nothing)
            (isnothing(other) || other["problem"]!=marker["problem"]) && break
            prior=length(reachability)
            cost=@timed propose(trial)
            length(reachability)==prior+1 || error("Missing joint reachability assessment")
            offered=cost.value
            if !isnothing(offered) && isnothing(first_ready)
                first_ready=offered
            end
            proof=isnothing(offered) ? nothing : get(offered.note,"preparation",nothing)
            rank=isnothing(proof) ? nothing : first(proof["nodes"])["rank"]
            route=haskey(other,"route") ? (route=other["route"],) : (;)
            push!(alternatives,(;last(reachability)...,route...,available=!isnothing(offered),preparation_rank=rank,
                first=isnothing(offered) ? nothing : action_key(offered.item.action),reads=length(trial.support),
                elapsed_ns=compression_ns(cost),allocated=cost.bytes))
            i+=1
        end
        if hasproperty(decision,:lift_reviews)
            path=haskey(marker,"route") ?
                (route=isnothing(first_ready) ? nothing : first_ready.note["lift_probe"]["route"],) : (;)
            push!(decision.lift_reviews,(;problem=marker["problem"],alternatives,path...,
                selected=isnothing(first_ready) ? nothing : first_ready.note["command"]))
        end
        isnothing(first_ready) || return first_ready
    end
    for gap in retry_gaps
        offer=next_delayed_offer(propose,projection,gap,remaining,receipt_census,game,reachability)
        isnothing(offer) || return offer
    end
    ordinary=filter(g->g.reason=="abstract_intervention_disagreement",projection.gaps)
    # At equal reachability, prefer a verified split of a nominated role
    # threshold over a difference of whole-frame digests alone.
    directed(g)=observable_successors && hasproperty(get(g,:query,nothing),:scene_source)
    for witness in sort!(ordinary;by=g->(g.state!=1,g.state,!directed(g),repr(g.action)))
        offer=propose(witness)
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
    comparison=haskey(proof,"comparison")
    comparison && inputs!=node["belief"] && error("Prepared comparison lost a live explanation")
    boundary=receipt_query_boundary(before,after)
    next_history=[history;event["action"]["id"]]
    version=get(proof,"receipt_transition_contract",0)
    conditioned=version in (1,2,3)
    known=conditioned ? preparation_targets(node,inputs) : nothing
    possible=conditioned ? preparation_targets(node,[s for (s,truth) in measured if truth!=disproven]) : nothing
    matched=Dict{Int,Set{Int}}()
    unknown=comparison ? boundary.reason!=:continuous || after.state!="NOT_FINISHED" :
        version>=2 && boundary.reason ∉ (:continuous,:level_boundary)
    if boundary.reason==:continuous && after.state=="NOT_FINISHED"
        for branch in node["branches"]
            next=branch["next"]
            for t in proof["nodes"][next]["belief"]
                conditioned && t ∉ possible && continue
                truth=experiment_state_match(states[t],after,next_history,after_history)
                if truth==proven && (!conditioned || t in known)
                    push!(get!(Set{Int},matched,next),t)
                elseif truth!=disproven || comparison &&
                        branch["label"]==semantic_hash(observable_successor(last(after.frames),after.available_actions))
                    # A public answer that fits while a history read has
                    # changed is not a refutation of the predicted frame.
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

function live_distinction_projection(knowledge,item,obs,history,active=live_planning_versions(knowledge))
    contract=get(item,:projection_contract,nothing)
    chosen=get(item,:chosen,nothing)
    supports=get(item,:effect_sources,())
    all(c->planning_model_live(knowledge,c.model),supports) || return nothing
    if !isnothing(contract)
        projection_inputs_live(knowledge,contract) || return nothing
        if hasproperty(contract,:rule)
            haskey(active,contract.rule) && active[contract.rule]==get(contract,:mechanism,nothing) || return nothing
        end
        return contract
    end
    (isnothing(chosen) || !planning_model_live(knowledge,chosen.model)) && return nothing
    all(other->issubset(keys(other.expected),keys(chosen.expected)),supports) || return nothing
    inferred=compatible_frame_projection(supports,chosen.expected,last(obs.frames);memory=knowledge.projections,
        history,action=item.action,public_input=obs,forecasts=get(item,:forecasts,()),
        review_successors=get(item,:review_successors,false),state_history=get(item,:state_history,nothing)).contract
    return !isnothing(inferred) && projection_inputs_live(knowledge,inferred) ? inferred : nothing
end

function prepared_bindings_current(knowledge,item,obs,history,state_history,node)
    current=projected_alternatives(knowledge,item,obs,history;state_history)
    current.complete || return false
    frozen_candidates=semantic_hash(parse_json(JSON.json(current.census.candidates)))
    all(c->semantic_hash(c)==frozen_candidates,node["candidates"]) || return false
    frozen=Set(semantic_hash((;rule=row["rule"],expected=row["expected"],successor=row["successor"]))
        for row in node["bindings"])
    observed=Set(semantic_hash((;c.contract.rule,c.choice.expected,
        successor=observable_successor(c.contract.frame,c.contract.coverage.next_actions))) for c in current.alternatives)
    return !isempty(frozen) && frozen==observed
end

function abstraction_followup(knowledge,decision,obs,history,before_ref;remaining=nothing,receipt_census=nothing)
    memory=knowledge.projections
    record=get(memory.abstraction_trials,before_ref,nothing)
    isnothing(record) && return nothing
    get(record,"phase",nothing)=="preparation" && record["status"]=="confirmed" || return nothing
    record["game"]==obs.game_id && record["level"]==obs.levels_completed || return nothing
    original=record["note"]
    if haskey(original,"scene_distinction")
        marker=original["scene_distinction"]
        event=response_field(marker,:source)
        row=get(memory.abstraction_trials,event,nothing)
        (isnothing(row) || !scene_source_live(row,knowledge.dependencies.invalid)) && return nothing
        d=role_distance_dimension(row)
        !isnothing(d) && semantic_hash(dimension_material(d))==response_field(marker,:scene_definition) || return nothing
    end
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
    comparison=get(proof,"comparison",nothing)
    if !isnothing(comparison)
        inputs==Set(node["belief"]) || return nothing
        preparing || (node["belief"]==comparison["belief"] && Tuple(original["command"])==Tuple(comparison["action"])) ||
            return nothing
    end
    active=live_planning_versions(knowledge)
    invalid=planning_withdrawals(knowledge)
    refutations=Dict{String,Union{Nothing,String}}()
    function valid_versions(versions)
        for (ref,version) in versions
            ref in invalid && return false
            event=projected_refutation_event(ref)
            if isnothing(event)
                ref==version || get(active,ref,nothing)==version || return false
            else
                event in invalid && return false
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
    isnothing(comparison) || valid_versions(comparison["versions"]) || return nothing
    if haskey(proof,"delayed")
        semantic_hash(proof)==note["preparation_sha256"] || return nothing
        valid_versions(proof["delayed"]["future"]["versions"]) || return nothing
    end
    version=get(proof,"receipt_transition_contract",0)
    conditioned=version in (1,2,3)
    version==3 && isnothing(receipt_census) && return nothing
    if version==3 && haskey(proof,"delayed")
        for edge in proof["delayed"]["peer"]
            sources=receipt_census(obs.game_id,proof["level"],edge["source"],edge["action"],[edge["target"]])
            (isnothing(sources) || isempty(sources)) && return nothing
            for source in sources
                (source.before in invalid || source.event in invalid) && return nothing
                union!(note["event_reads"],[source.before,source.event])
            end
        end
    end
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
                    (source.before in invalid || source.event in invalid) && return nothing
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
    (before_ref in invalid || note["preparation_origin"] in invalid) && return nothing
    command=Tuple(preparing ? node["action"] : original["command"])
    selected=findfirst(it->action_key(it.action)==command,decision.ranked)
    isnothing(selected) && return nothing
    if !isnothing(comparison)
        # Re-read all alternatives even at the terminal intervention. A
        # changed menu, withdrawn edge or new rival retires this route.
        width=maximum(s->length(states[s]["history"]),possible)
        prefix=last(history,min(width,length(history)))
        prepared_bindings_current(knowledge,decision.ranked[selected],obs,prefix,state_history,node) || return nothing
    elseif preparing
        width=maximum(s->length(states[s]["history"]),possible)
        contract=live_distinction_projection(knowledge,decision.ranked[selected],obs,last(history,min(width,length(history))),active)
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
            note["steps"] = projected_trace(pending)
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
        effect_evidence=get(decision,:projected_effect_evidence,(;)),root_decision=decision)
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
    isnothing(result.family_task) || (note["family_task"]=result.family_task)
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

include("LiftDimensions.jl")

function observe_abstraction_trial!(memory, note, command, event, before, after, history;
        before_ref=nothing,before_history=nothing,store=nothing)
    marker=projected_distinction_marker(note)
    if !isnothing(marker) && !isnothing(marker.digest) && marker.phase=="intervention"
        proof=declared_experiment_policy(memory,note)
        !isnothing(proof) && semantic_hash(proof)==marker.digest || error("Changed the frozen preparation policy")
        if get(proof,"receipt_transition_contract",0)!=0
            scope=preparation_input_states(memory,note,proof,before_ref)
            target=proof["target"]
            state=only(s for s in proof["states"] if s["id"]==target)
            if haskey(proof,"comparison")
                scope==proof["comparison"]["belief"]==proof["nodes"][marker.node]["belief"] &&
                    Tuple(note["command"])==Tuple(proof["comparison"]["action"]) &&
                    all(c->comparison_source_matches(c,last(before.frames),before.available_actions,history,before_history),
                        note["comparisons"]) || error("Prepared comparison lost its original pair")
            end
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
            inputs=haskey(note,"policy_conflict_probe") ? comparisons : (source,)
            all(c->comparison_source_matches(c,last(before.frames),before.available_actions,history,before_history),inputs)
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
        assessment=if haskey(note,"lift_probe")
            direct=[comparison_source_matches(row,last(before.frames),before.available_actions,history,before_history)
                for row in comparisons]
            settle_lift_probe(note["lift_probe"],comparisons,verdicts,direct;successor)
        end
        resolved = isnothing(assessment) ? "counterexample" in verdicts && "unknown" ∉ verdicts : assessment["resolved"]
        joint=!isnothing(assessment) && get(note["lift_probe"],"version",1)>=2
        refinement=if joint
            support=if !isnothing(store) && !isnothing(before_ref) && !assessment["unread"] &&
                    !assessment["unexplained"] && "counterexample" in verdicts
                lift_support_histories(comparisons,note["command"],store,before_ref,before.game_id,before.levels_completed)
            end
            parse_json(JSON.json(lift_separator(comparisons,verdicts,assessment["direct"],support)))
        end
        separator=joint ? refinement["feature"] : resolved && verdicts[1]=="compatible" ?
            common_abstraction_separator(comparisons,verdicts) : nothing
        evidence=Dict{String,Any}("question"=>note["question"],"game"=>before.game_id,"level"=>before.levels_completed,
            "event"=>event,"before"=>public_before,"after"=>actual,"command"=>collect(note["command"]),
            "history"=>context,"comparisons"=>deepcopy(comparisons),"verdicts"=>verdicts,
            "status"=>resolved ? "resolved" : "open","separator"=>separator)
        isnothing(assessment) || (evidence["lift_result"]=assessment)
        joint && (evidence["joint_refinement"]=refinement)
        modern && (evidence["successor"]=successor)
        if haskey(note,"scene_distinction")
            evidence["scene_query"]=scene_query_feedback(memory,note["scene_distinction"],after,matched)
        end
        if haskey(note,"scene_method")
            evidence["scene_method"]=scene_method_feedback(note["scene_method"],before,after,matched)
        end
        haskey(note,"policy_conflict_probe") && (evidence["policy_conflict_probe"]=note["policy_conflict_probe"])
        evidence
    end
    return record
end

function abstraction_queries(memory,obs,states;projection=nothing,role_maps=nothing,before_ref=nothing,
                             sequences=nothing,invalid=(),excluded=())
    queries,reads = Dict{Int,Bool}[],String[]
    candidates=Tuple{String,Dict{String,Any}}[]
    joint=NamedTuple[]
    cutoff=isnothing(sequences) || isnothing(before_ref) ? nothing : get(sequences,before_ref,nothing)
    known = Set{String}()
    for (event,row) in sort!(collect(memory.abstraction_trials);by=first)
        row["game"]==obs.game_id && row["level"]==obs.levels_completed || continue
        (event in invalid || !scene_source_live(row,invalid)) && continue
        if !isnothing(cutoff)
            0<=get(sequences,event,-1)<=cutoff || continue
        end
        feature = row["separator"]
        isnothing(feature) && continue
        if feature["kind"]=="joint_partition"
            get(row,"event",nothing)==event || continue
            for test in feature["tests"]
                key=semantic_hash(test)
                (key in known || key in excluded) && continue
                query=joint_query(test,states,projection,role_maps)
                (isnothing(query) || allequal(values(query))) && continue
                push!(known,key)
                push!(queries,query)
                push!(reads,event)
                push!(joint,(;event,key,index=length(queries)))
            end
            continue
        end
        if !isnothing(projection) && !isnothing(cutoff) && feature["kind"]=="role_anchors" &&
                get(row,"event",nothing)==event
            push!(candidates,(event,row))
        end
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
                roles=isnothing(role_maps) ? projected_roles(state.frame).roles :
                    role_maps[only(projection.model.observations[i])].roles
                anchors = get(roles,feature["role"],Pixel[])
                Tuple.(anchors) == Tuple.(feature["value"])
            end
        end
        push!(queries,query)
        push!(reads,event)
    end
    dimensions=scene_planning_queries!(projection,role_maps,queries,reads,candidates,excluded)
    return (;queries,reads,dimensions,joint)
end

function direct_refutation_cases(row)
    comparisons=row["comparisons"]
    # A group can eliminate an interpretation without a counterexample
    # to its rule at a different public input.
    if haskey(row,"lift_result")
        return [c for (i,c) in pairs(comparisons) if row["verdicts"][i]=="counterexample" &&
            row["lift_result"]["direct"][i] && (i==1 || length(c["successors"])==1)]
    end
    # Only a probe on two factored roots verifies BOTH contexts against
    # the same public input. Never cross-attribute rules in a union.
    return [c for (i,c) in pairs(comparisons) if row["verdicts"][i]=="counterexample" &&
        (i==1 || haskey(row,"policy_conflict_probe") && length(c["successors"])==1)]
end

function verified_projection_counterexample(row)
    if get(row,"phase",nothing)=="preparation"
        return row["status"]=="refuted" && get(row["result"],"boundary",nothing) in ("continuous","level_boundary")
    end
    return !isnothing(get(row,"successor",nothing)) && !isempty(direct_refutation_cases(row))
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
        # A refuted joint preparation excludes only the witnessed
        # (rule, successor) pairs, never their Cartesian product.
        records=haskey(proof,"comparison") ? node["bindings"] : node["scopes"]
        scopes=map(filter(s->s["state"] in result["inputs"],records)) do scope
            state=states[scope["state"]]
            successors=haskey(scope,"successor") ? [scope["successor"]] :
                [(;frame=states[i]["frame"],shape=states[i]["shape"],actions=states[i]["actions"]) for i in scope["targets"]]
            return (;frame=state["frame"],shape=state["shape"],actions=state["actions"],history=state["history"],
                history_version=state["history_version"],versions=scope["versions"],successors)
        end
        action=result["action"]
    else
        scopes=[(;frame=source["before"],shape=source["source_shape"],actions=source["source_actions"],
            history=source["history"],history_version=source["source_history_version"],
            versions=source["versions"],successors=source["successors"]) for source in direct_refutation_cases(row)]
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
        action==Tuple(row["command"]) || continue
        for source in direct_refutation_cases(row)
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
