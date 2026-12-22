struct ProjectionTrial
    event::String
    before_ref::String
    before::Matrix{UInt8}
    history::Vector{Int}
    quantities::Vector{Int}
    outcome::String
    correction::Vector{NTuple{5,Int}}
    origin::Union{Nothing,Pixel}
    channels::Vector{String}
    public_transition::Union{Nothing,NamedTuple}
end

ProjectionTrial(event,before_ref,before,history,quantities,outcome,correction,origin,channels) =
    ProjectionTrial(event,before_ref,before,history,quantities,outcome,correction,origin,channels,nothing)

ProjectionTrial(event,before_ref,before,history,quantities,outcome,correction) =
    ProjectionTrial(event,before_ref,before,history,quantities,outcome,correction,nothing,String[])

struct ProjectionScope
    version::String
    trials::Vector{ProjectionTrial}
    conditions::Vector
    corrections::Dict{String,Vector{NTuple{5,Int}}}
    disputed::Bool
    relative::Bool
end

mutable struct ProjectionMemory
    identities::Dict{String,String}
    scopes::Dict{String,ProjectionScope}
    abstraction_trials::Dict{String,Dict{String,Any}}
    lift_cursors::Dict{String,Dict{String,Any}}
end

ProjectionMemory(identities,scopes,trials) = ProjectionMemory(identities,scopes,trials,Dict())

ProjectionMemory(identities,scopes) = ProjectionMemory(identities,scopes,Dict{String,Dict{String,Any}}())
ProjectionMemory() = ProjectionMemory(Dict(),Dict())

function projection_identity(memory,rule)
    return get!(memory.identities,rule.id) do
        "projection-" * semantic_hash(["public-frame-patch-v1",mechanism_key(rule;composing=true)])
    end
end

function projection_feature(feature, frame, history, quantities, origin=nothing, channels=String[])
    kind,index = feature
    if kind in ("pixel","relative")
        kind == "relative" && isnothing(origin) && return nothing
        x,y = index
        kind == "relative" && ((x,y) = (x,y) .+ origin)
        return checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : nothing
    elseif kind == "history"
        return length(history) < index ? nothing : Tuple(last(history,index))
    elseif kind == "meter"
        i = findall(==(index),channels)
        return length(i) == 1 ? quantities[only(i)] : nothing
    elseif kind == "joint"
        values = Tuple(projection_feature(part,frame,history,quantities,origin,channels) for part in index)
        return any(isnothing,values) ? nothing : values
    end
    return index <= length(quantities) ? quantities[index] : nothing
end

projection_feature(feature,trial::ProjectionTrial) =
    projection_feature(feature,trial.before,trial.history,trial.quantities,trial.origin,trial.channels)

function shift_correction(correction,offset)
    dx,dy = offset
    return [(x+dx,y+dy,old,base,new) for (x,y,old,base,new) in correction]
end

function supported_relative_patch(trials)
    any(trial->isnothing(trial.origin),trials) && return false
    anchors = Dict{String,Set{Pixel}}()
    for trial in trials
        isempty(trial.correction) && continue
        relative = shift_correction(trial.correction,(-trial.origin[1],-trial.origin[2]))
        push!(get!(Set{Pixel},anchors,semantic_hash(relative)),trial.origin)
    end
    return !isempty(anchors) && all(group->length(group)>1,values(anchors))
end

function projection_condition(feature,trials,outcomes,witnesses)
    readings = Any[projection_feature(feature,trial) for trial in trials]
    (any(isnothing,readings) || allequal(readings)) && return nothing
    relation = empirical_relation(readings,outcomes,witnesses)
    isnothing(relation) && return nothing
    repeated = Dict{Any,Set{String}}()
    for (input,trial) in zip(readings,trials)
        push!(get!(Set{String},repeated,input),frame_key(trial.before))
    end
    any(rows->length(rows)>1,values(repeated)) || return nothing
    return (;feature,relation,repeated)
end

function fit_projection_scope(trials, history_lengths)
    relative = supported_relative_patch(trials)
    patches = [relative ? shift_correction(trial.correction,(-trial.origin[1],-trial.origin[2])) :
        trial.correction for trial in trials]
    outcomes = [relative && !isempty(patch) ? semantic_hash(patch) : trial.outcome
        for (trial,patch) in zip(trials,patches)]
    corrections = Dict(outcome=>patch for (outcome,patch) in zip(outcomes,patches) if outcome != "unresolved")
    disputed = any(!=("unchanged"),outcomes)
    variables = Set{Tuple{String,Any}}((relative ? "relative" : "pixel",(change[1],change[2]))
        for patch in patches for change in patch)
    for length in history_lengths
        length > 0 && push!(variables,("history",length))
    end
    if all(trial->isempty(trial.channels),trials)
        for index in 1:minimum(length(trial.quantities) for trial in trials)
            push!(variables,("quantity",index))
        end
    else
        for channel in reduce(intersect,(Set(trial.channels) for trial in trials))
            push!(variables,("meter",channel))
        end
    end
    conditions = NamedTuple[]
    if disputed && !allequal(outcomes)
        witnesses = [[trial.before_ref,trial.event] for trial in trials]
        for feature in sort!(collect(variables);by=repr)
            result = projection_condition(feature,trials,outcomes,witnesses)
            isnothing(result) || push!(conditions,result)
        end
        if isempty(conditions) && relative
            local_inputs = sort!([feature for feature in variables if first(feature) == "relative" &&
                !allequal(projection_feature(feature,trial) for trial in trials)];by=repr)
            for i in eachindex(local_inputs), j in i+1:length(local_inputs)
                feature = ("joint",(local_inputs[i],local_inputs[j]))
                row = projection_condition(feature,trials,outcomes,witnesses)
                isnothing(row) || push!(conditions,row)
            end
        end
        if isempty(conditions) && all(trial->!isnothing(trial.origin),trials)
            # Search a dependency between an already named role/quantity input
            # and a fixed context pixel. Reject private or one-off table keys.
            named = filter(feature->!allequal(projection_feature(feature,trial) for trial in trials),
                sort!(collect(variables);by=repr))
            h,w = size(first(trials).before)
            if !isempty(named) && all(trial->size(trial.before) == (h,w),trials)
                run_pixel = Dict{Tuple,Vector{Pixel}}()
                for y in 0:h-1, x in 0:w-1
                    readings = Tuple(trial.before[y+1,x+1] for trial in trials)
                    allequal(readings) && continue
                    length(unique(readings)) < length(trials) || continue
                    push!(get!(Vector{Pixel},run_pixel,readings),(x,y))
                end
                for positions in values(run_pixel)
                    fixed = ("pixel",first(positions))
                    for feature in named
                        row = projection_condition(("joint",(feature,fixed)),trials,outcomes,witnesses)
                        isnothing(row) && continue
                        for point in positions
                            push!(conditions,merge(row,(feature=("joint",(feature,("pixel",point))),)))
                        end
                    end
                end
                sort!(conditions;by=row->repr(row.feature))
            end
        end
    end
    rows = [(item.feature,sort!(collect(keys(item.relation.evidence));by=repr),
        sort!([key for (key,rows) in item.repeated if length(rows) > 1];by=repr)) for item in conditions]
    identity = [disputed,sort!(unique(outcomes)),rows]
    relative && push!(identity,"relative")
    version = "projection-scope-" * semantic_hash(identity)
    return ProjectionScope(version,trials,conditions,corrections,disputed,relative)
end

function projection_applicability(memory, id, before, history, quantities;origin=nothing,channels=String[])
    scope = get(memory.scopes,id,nothing)
    (isnothing(scope) || !scope.disputed) &&
        return (status="witnessed_base",version=id,reads=String[],correction=NTuple{5,Int}[])
    unresolved = (;status="unproved_projection_scope",version=scope.version,
        reads=sort!(unique([ref for row in scope.trials for ref in (row.before_ref,row.event)])),
        correction=NTuple{5,Int}[])
    isempty(scope.conditions) && return unresolved
    outcomes = String[]
    for item in scope.conditions
        input = projection_feature(item.feature,before,history,quantities,origin,channels)
        value = empirical_successor(item.relation,input)
        isnothing(value) && return unresolved
        length(item.repeated[input]) > 1 || return unresolved
        push!(outcomes,value)
    end
    allequal(outcomes) && haskey(scope.corrections,first(outcomes)) || return unresolved
    correction = scope.corrections[first(outcomes)]
    if scope.relative
        isnothing(origin) && return unresolved
        correction = shift_correction(correction,origin)
    end
    return merge(unresolved,(status="conditioned_projection",correction))
end

function projection_patch(choice,before;conflicts=nothing)
    rule = choice.model.rule
    function gap(reason;detail=nothing,unknown=false)
        if !isnothing(conflicts)
            push!(conflicts,(;rule=rule.id,source=rule.training_event,version=active_id(choice.model),
                kind=unknown ? :unknown_interface : :model_conflict,reason,detail))
        end
        return nothing
    end
    patch = rule.patch
    (isnothing(patch) || !choice.model.condition.complete) && return nothing
    size(before) == patch.shape || return nothing
    isempty(choice.fragments) && return gap(:missing_roles;detail=Int[],unknown=true)
    missing=findall(isnothing,choice.fragments)
    isempty(missing) || return gap(:missing_roles;detail=missing,unknown=true)
    # All conditions and final values within this single explanation must
    # admit the same typed assignment. Other explanations are evaluated separately.
    factors = [(;ref=string(i),complete=!isnothing(part.expected),
        rows=isnothing(part.expected) ? Dict{String,Any}[] : [Dict(scope_key(part)=>part.expected)])
        for (i,part) in enumerate(choice.fragments)]
    bindings=joint_bindings(factors)
    if isempty(bindings.rows)
        return gap(:incompatible_effect_ports;detail=bindings.conflict,unknown=!bindings.complete)
    end
    moved = filter(part -> part.family == :translation, choice.fragments)
    shift = (0,0)
    if relative_effect_roles(rule.click)
        shift = first(choice.fragments).click_origin
    elseif !isempty(moved)
        offsets = [part.value .- source for (part,source) in zip(moved,rule.anchors)]
        length(offsets) == length(moved) == length(rule.anchors) || return nothing
        allequal(offsets) || return nothing
        shift = first(moved).value
    elseif !isnothing(rule.click) && rule.click.local_pigment
        shift = anchor(first(choice.fragments).basis)
    end
    target = copy(before)
    touched = Set{Pixel}()
    writers = Dict{Pixel,Tuple{String,Int}}()
    for (origin,changes,(dx,dy)) in (("moving_patch",patch.moving,shift),("fixed_patch",patch.fixed,(0,0)))
        for (u,v,old,new) in changes
            x,y = u+dx,v+dy
            checkbounds(Bool,before,y+1,x+1) && before[y+1,x+1] == old || return nothing
            if haskey(writers,(x,y)) && writers[(x,y)][2]!=new
                return gap(:contradictory_pixel_writes;detail=(;point=(x,y),first=writers[(x,y)],other=(origin,new)))
            end
            writers[(x,y)]=(origin,new)
            push!(touched,(x,y))
            target[y+1,x+1] = new
        end
    end
    quantities = Int[]
    channels = String[]
    binding_reads = Set{Pixel}()
    bindings = []
    for part in choice.fragments
        push!(bindings,(family=string(part.family),port=program_input(part)))
        if part.family == :measurement
            box = part.binding.face.box
            for x in box.x-1:box.x+box.width, y in box.y-1:box.y+box.height
                push!(binding_reads,(x,y))
            end
            affected = meter_pixels(part.binding,part.basis,part.expected)
            # The reading commits to every stripe cell. Check its unchanged cells
            # against other writers as well, and keep physical write counts separate.
            0<=part.expected<=meter_length(box) && !isnothing(read_meter(before,part.binding)) ||
                return gap(:unbound_measurement;detail=part.instance,unknown=true)
            for u in 0:meter_length(box)-1, v in 0:meter_thickness(box)-1
                point=meter_point(box,u,v)
                x,y=point
                value=Int(meter_ink(part.binding,part.expected,u))
                if haskey(writers,point) && writers[point][2]!=value
                    return gap(:contradictory_pixel_writes;detail=(;point,first=writers[point],other=(part.instance,value)))
                end
                writers[point]=(string(part.instance),value)
                target[y+1,x+1]=value
            end
            union!(touched,affected)
            push!(quantities,part.basis)
            push!(channels,meter_identity(part.binding))
        elseif part.family == :count
            union!(binding_reads,effect_points(part.token_support))
            push!(quantities,part.basis)
            push!(channels,part.instance)
        else
            union!(binding_reads,effect_points(part.basis))
        end
    end
    observed = measure_joint((model=rule,fragments=choice.fragments),target)
    joint_truth=joint_query_truth(observed.assessments)
    joint_truth == proven || return gap(:joint_postcondition;detail=observed.assessments,unknown=joint_truth!=disproven)
    origin = relative_effect_roles(rule.click) ? shift : !isempty(moved) ? anchor(first(moved).basis) :
        !isnothing(rule.click) && rule.click.local_pigment ? shift : nothing
    return (;frame=target,writes=sort!(collect(touched)),binding_reads=sort!(collect(binding_reads)),
        bindings,quantities,channels,origin)
end

# A sparse effect patch predicts its written queries. Invariance of omitted
# public cells and availability of the next command need their own witnesses.
function projection_public_transition(action,previous,next,frame)
    (isnothing(previous) || isnothing(next)) && return nothing
    boundary=receipt_query_boundary(previous,next)
    return (game=previous.game_id,level=previous.levels_completed,prior_actions=sort(previous.available_actions),
        action=action_key(action),post_actions=sort(next.available_actions),state=next.state,
        continuous=boundary.reason==:continuous,final_digest=frame_key(frame))
end

function projection_coverage(memory,id,before,history,action,public_input,target,writes,training,qualified)
    scope=get(memory.scopes,id,nothing)
    match=ProjectionTrial[]
    if !isnothing(scope) && !isnothing(action) && !isnothing(public_input) &&
            hasproperty(public_input,:game_id)
        for trial in scope.trials
            public=trial.public_transition
            isnothing(public) && continue
            public.action==action_key(action) && public.prior_actions==sort(public_input.available_actions) &&
                public.game==public_input.game_id && public.level==public_input.levels_completed &&
                trial.history==history && trial.before==before && push!(match,trial)
        end
    end
    known=qualified ? copy(writes) : Pixel[]
    receipts=sort!(unique([r for t in match for r in (t.before_ref,t.event)]))
    complete=qualified && !isempty(match) && all(t->t.public_transition.continuous &&
        t.public_transition.final_digest==frame_key(target),match)
    action_known=!isempty(match) && all(t->t.public_transition.continuous && t.public_transition.state=="NOT_FINISHED",match) &&
        allequal(t.public_transition.post_actions for t in match)
    return (frame_complete=complete,known_pixels=known,action_complete=action_known,
        next_actions=action_known ? copy(first(match).public_transition.post_actions) : nothing,
        source=training,reads=receipts,open_models=String[])
end

"""Group readable outcomes by exact public observations. Distinct evidence for
one observation stays together. A single unread row invalidates the domain."""
function observed_successor_groups(observations)
    groups=NamedTuple[]
    for row in observations
        isnothing(row) && return nothing
        i=findfirst(g->g.frame==row.frame && g.actions==row.actions,groups)
        if isnothing(i)
            push!(groups,(;row.frame,row.actions,sources=[row.source]))
        else
            push!(groups[i].sources,row.source)
        end
    end
    return groups
end

successor_partition(groups)=[(;observable_successor(g.frame,g.actions)...,g.sources) for g in groups]

"""Read comparable confirmed successors from the ordinary public visit index."""
function receipt_successor_readers(agenda,read_event,read_entry,cutoff,width;partitioned=false)
    descriptors=Dict{String,Any}()
    entries=Dict{String,Any}()
    results=Dict{Tuple,Any}()
    visits=Dict{Tuple,Vector{Int}}()
    event(ref)=get!(()->read_event(ref),descriptors,ref)
    entry(ref)=get!(()->read_entry(event(ref)),entries,ref)
    function history_version(context,index)
        haskey(agenda.history_scopes,context) || return nothing
        cell=public_history_cell(agenda,context,index)
        return semantic_hash((cell.definition,cell.value))
    end
    function matching(game,context,action,preceding,history)
        key=(game,context,action_key(action),preceding,history)
        return get!(visits,key) do
            filter(get(agenda.visits,(context,action_key(action)),Int[])) do index
                sample=agenda.samples[index]
                row=event(relation_ref(sample))
                row["sequence"]<cutoff || return false
                prior=sample.effects.before_id
                row["before_ref"]==prior && row["action"]==action ||
                    error("The indexed public successor changed its original command")
                receipt_action_history(event,prior,length(preceding)).value==preceding || return false
                origin=entry(prior).observation
                return origin.game_id==game && relation_context(origin)==context &&
                    (isnothing(history) || history_version(context,sample.preceding)==history)
            end
        end
    end
    function successor(input,action,history)
        preceding=Tuple(last(history,min(length(history),width)))
        context=relation_context(input)
        key=(input.game_id,context,action_key(action),preceding)
        return get!(results,key) do
            before=last(input.frames)
            sources=NamedTuple[]
            outcomes=Union{Nothing,NamedTuple}[]
            for index in matching(input.game_id,context,action,preceding,nothing)
                sample=agenda.samples[index]
                ref=relation_ref(sample)
                prior=sample.effects.before_id
                origin=entry(prior).observation
                last(origin.frames)==before || continue
                observed=entry(ref).observation
                public=projection_public_transition(action,origin,observed,last(observed.frames))
                push!(sources,(;before=prior,event=ref))
                if !public.continuous || public.state!="NOT_FINISHED" || size(last(observed.frames))!=size(before)
                    push!(outcomes,nothing)
                    continue
                end
                push!(outcomes,(frame=last(observed.frames),actions=public.post_actions,source=last(sources)))
            end
            isempty(sources) && return nothing
            groups=observed_successor_groups(outcomes)
            singleton=!isnothing(groups) && length(groups)==1
            observed=(;sources,history=collect(preceding),cutoff,context,
                frame=singleton ? only(groups).frame : nothing,actions=singleton ? only(groups).actions : nothing)
            return partitioned ? merge(observed,(;groups,)) : observed
        end
    end
    function preparation(game,level,state,command,targets)
        action=concrete_action(Tuple(command))
        context=semantic_hash([level,state["shape"],state["frame"],state["actions"]])
        indices=matching(game,context,action,Tuple(state["history"]),state["history_version"])
        supported=Set{Int}()
        sources=NamedTuple[]
        for index in indices
            sample=agenda.samples[index]
            ref=relation_ref(sample)
            before=entry(sample.effects.before_id).observation
            after=entry(ref).observation
            receipt_query_boundary(before,after).reason==:continuous && after.state=="NOT_FINISHED" || return nothing
            outcome=observable_successor(last(after.frames),after.available_actions)
            matched=false
            for target in targets
                outcome.frame==target["frame"] && outcome.shape==Tuple(target["shape"]) &&
                    outcome.actions==target["actions"] || continue
                history=target["history"]
                receipt_action_history(event,ref,length(history)).value==Tuple(history) || continue
                version=target["history_version"]
                isnothing(version) || history_version(sample.next_context,index)==version || continue
                push!(supported,target["id"])
                matched=true
            end
            matched || return nothing
            push!(sources,(before=sample.effects.before_id,event=ref))
        end
        return length(supported)==length(targets) ? sources : nothing
    end
    return (;successor,preparation)
end

receipt_successor_reader(args...) = receipt_successor_readers(args...).successor

function project_qualified_receipt(memory,choice,input,action,history,read_successor)
    rule=choice.model.rule
    all(m->!isnothing(m.output_relation),rule.effects) || return choice
    proofs=required_effect_queries(choice,eachindex(choice.fragments),action)
    length(proofs)==length(rule.effects) && !isempty(proofs) &&
        all(q->hasproperty(q,:qualification_origin) && hasproperty(q,:control_validation),proofs) || return choice
    support=first(proofs).control_validation.event
    all(q->q.control_validation.event==support,proofs) || return choice
    observed=read_successor(input,action,history)
    isnothing(observed) && return choice
    if isnothing(observed.frame)
        # A divergent census is never an admissible singleton projection.
        blocked=merge(choice,(receipt_projection=nothing,))
        groups=get(observed,:groups,nothing)
        !isnothing(groups) && length(groups)>1 && any(s->s.event==support,observed.sources) || return blocked
        partition=successor_partition(groups)
        contracts=NamedTuple[]
        for group in groups
            verdict=joint_query_truth(measure_joint((model=rule,fragments=choice.fragments),group.frame).assessments)
            verdict==unknown_truth && return blocked
            if verdict!=proven
                any(s->s.event==support,group.sources) && return blocked
                continue
            end
            branch=merge(observed,(;group.frame,group.actions,group.sources,partition))
            push!(contracts,qualified_receipt_projection(memory,choice,input,action,history,branch,support))
        end
        return isempty(contracts) ? blocked : merge(blocked,(receipt_branches=contracts,))
    end
    any(s->s.event==support,observed.sources) || return choice
    checked=measure_joint((model=rule,fragments=choice.fragments),observed.frame)
    joint_query_truth(checked.assessments)==proven || return merge(choice,(receipt_projection=nothing,))
    projection=qualified_receipt_projection(memory,choice,input,action,history,observed,support)
    return merge(choice,(receipt_projection=projection,))
end

function qualified_receipt_projection(memory,choice,input,action,history,observed,support)
    rule=choice.model.rule
    frame,before=observed.frame,last(input.frames)
    id=projection_identity(memory,rule)
    writes=Pixel[(x,y) for (x,y,_,_) in projection_changes(before,frame)]
    evidence=(;source=support,observed.sources,observed.history,observed.cutoff,observed.context,
        game=input.game_id,level=input.levels_completed,
        action,before=frame_key(before),after=frame_key(frame),actions=sort(input.available_actions),
        next_actions=observed.actions)
    sources=observed.sources
    if hasproperty(observed,:partition)
        evidence=merge(evidence,(;observed.partition))
        sources=Iterators.flatten(g.sources for g in observed.partition)
    end
    coverage=(frame_complete=true,known_pixels=writes,action_complete=true,next_actions=observed.actions,
        source=rule.training_event,reads=unique([ref for r in sources for ref in (r.before,r.event)]),
        open_models=String[])
    bindings=[(family=string(p.family),port=program_input(p)) for p in choice.fragments]
    projection=(;id,version=semantic_hash([id,evidence]),status="witnessed_receipt",reads=String[],coverage,
        frame,base=frame,writes,base_scope=writes,bindings,binding_reads=Pixel[],quantities=Int[],channels=String[],
        origin=nothing,history=copy(history),mechanism=active_id(choice.model),rule=rule.id,
        training=rule.training_event,body=nothing,conditions=predicate_record.(choice.model.condition.atoms),
        receipt_successor=evidence,receipt_control_proofs=projected_effect_proofs(choice),
        observable_successor_version=1)
    return projection
end

function projected_contract(memory,choice,before,history;action=nothing,public_input=nothing,conflicts=nothing)
    if hasproperty(choice,:receipt_projection)
        projection=choice.receipt_projection
        isnothing(projection) && return nothing
        witness=projection.receipt_successor
        !isnothing(public_input) && action==witness.action && public_input.game_id==witness.game &&
            relation_context(public_input)==witness.context && frame_key(before)==witness.before &&
            length(history)>=length(witness.history) && last(history,length(witness.history))==witness.history ||
            return nothing
        return projection
    end
    patch = projection_patch(choice,before;conflicts)
    isnothing(patch) && return nothing
    id = projection_identity(memory,choice.model.rule)
    scope = projection_applicability(memory,id,before,history,patch.quantities;
        origin=patch.origin,channels=patch.channels)
    target = copy(patch.frame)
    status = scope.status
    for (x,y,old,base,new) in scope.correction
        if !checkbounds(Bool,before,y+1,x+1) || before[y+1,x+1] != old || target[y+1,x+1] != base
            status = "projection_condition_binding_unknown"
            target = copy(patch.frame)
            break
        end
        target[y+1,x+1] = UInt8(new)
    end
    if status == "conditioned_projection"
        allowed = measure_joint((model=choice.model.rule,fragments=choice.fragments),target)
        if joint_query_truth(allowed.assessments) != proven
            status = "projection_condition_binding_unknown"
            target = copy(patch.frame)
        end
    end
    writes = copy(patch.writes)
    if status == "conditioned_projection"
        append!(writes,[(x,y) for (x,y,_,_,_) in scope.correction])
        sort!(unique!(writes))
    end
    coverage=projection_coverage(memory,id,before,history,action,public_input,target,writes,choice.model.rule.training_event,
        status in ("witnessed_base","conditioned_projection"))
    return (;id,scope.version,status,scope.reads,coverage,frame=target,base=patch.frame,writes,
        base_scope=patch.writes,
        patch.bindings,patch.binding_reads,patch.quantities,patch.channels,patch.origin,history=copy(history),
        mechanism=active_id(choice.model),rule=choice.model.rule.id,
        training=choice.model.rule.training_event,body=choice.model.rule.patch,
        conditions=predicate_record.(choice.model.condition.atoms))
end

function projection_allowed(projection;pixels=nothing,require_actions=false)
    isnothing(projection) && return false
    projection.status in ("witnessed_base","conditioned_projection","witnessed_receipt") || return false
    coverage=projection.coverage
    require_actions && !coverage.action_complete && return false
    return coverage.frame_complete || !isnothing(pixels) && issubset(pixels,coverage.known_pixels)
end

function projection_changes(before,after)
    size(before) == size(after) || return nothing
    result = NTuple{4,Int}[]
    for y in axes(before,1), x in axes(before,2)
        before[y,x] != after[y,x] && push!(result,(x-1,y-1,Int(before[y,x]),Int(after[y,x])))
    end
    return result
end

function projection_record(projection,before)
    record=Dict(
        "contract"=>projection.id,"version"=>projection.version,"status"=>projection.status,
        "rule"=>projection.rule,"rule_training_event"=>projection.training,"mechanism"=>projection.mechanism,
        "mechanism_patch"=>projection.body,
        "conditions"=>projection.conditions,"condition_reads"=>projection.reads,
        "history"=>projection.history,"quantities"=>projection.quantities,
        "anchor"=>projection.origin,"quantity_channels"=>projection.channels,
        "bindings"=>projection.bindings,"binding_reads"=>projection.binding_reads,
        "writes"=>projection.writes,"base_scope"=>projection.base_scope,
        "known_pixels"=>projection.coverage.known_pixels,"coverage"=>projection.coverage,
        "invariance"=>"only_queries_with_frozen_invariance_evidence",
        "base_writes"=>projection_changes(before,projection.base),
        "projected_writes"=>projection_changes(before,projection.frame),
        "base_sha256"=>frame_key(projection.base),"projected_sha256"=>frame_key(projection.frame))
    version=get(projection,:observable_successor_version,0)
    version==0 || (record["observable_successor_version"]=version)
    if hasproperty(projection,:receipt_successor)
        record["receipt_successor"]=projection.receipt_successor
        record["receipt_control_proofs"]=projection.receipt_control_proofs
    end
    hasproperty(projection,:successor_review) && (record["successor_review"]=projection.successor_review)
    return record
end

function projection_outcome(projection,before,after,local_supported,complete,public_changes;observed_actions=nothing)
    observable=get(projection,:observable_successor_version,0)==1
    scene_changes=observable ? filter(!=("available_actions"),public_changes) : public_changes
    # The frame patch and the legal menu have different public readers.
    expected_actions=observable ? projection.coverage.next_actions : nothing
    action_match=isnothing(expected_actions) ? "available_actions" ∉ public_changes : expected_actions==observed_actions
    discrepancy = projection_changes(projection.frame,after)
    base_changes = projection_changes(projection.base,after)
    correction = NTuple{5,Int}[]
    if !isnothing(base_changes) && local_supported && complete && isempty(scene_changes)
        correction = [(x,y,Int(before[y+1,x+1]),expected,actual) for (x,y,expected,actual) in base_changes]
    end
    outcome = if isnothing(base_changes) || !local_supported || !complete || !isempty(scene_changes)
        "unresolved"
    elseif isempty(correction)
        "unchanged"
    else
        semantic_hash(correction)
    end
    declared = Set(projection.writes)
    discrepancy = something(discrepancy,NTuple{4,Int}[])
    matching = size(projection.frame) == size(after) && isempty(discrepancy) && isempty(scene_changes) && action_match
    return (;outcome,correction,matching,
        inside_writes=[row for row in discrepancy if (row[1],row[2]) in declared],
        outside_writes=[row for row in discrepancy if (row[1],row[2]) ∉ declared],
        binding_or_visibility_unresolved=!local_supported || !complete,
        dimensions_match=size(projection.frame) == size(after),public_changes=sort!(collect(public_changes)))
end

function observe_projection!(memory, id, trial, history_lengths)
    existing = get(memory.scopes,id,nothing)
    history = isnothing(existing) ? [trial] : [existing.trials;trial]
    updated = fit_projection_scope(history,history_lengths)
    memory.scopes[id] = updated
    return updated
end

function check_projection!(memory, projection, before, after, effects, assessment, history_lengths; frozen,previous=nothing,next=nothing)
    supported = joint_query_truth(assessment.assessments) == proven
    eligible = effects.complete && isempty(effects.residual)
    changes = [key for key in keys(effects.public_delta) if key != "response_trace"]
    actions=isnothing(next) ? nothing : sort(next.available_actions)
    observed = projection_outcome(projection,before,after,supported,eligible,changes;observed_actions=actions)
    revision = nothing
    if !frozen && !hasproperty(projection,:receipt_successor)
        old = get(memory.scopes,projection.id,nothing)
        trial = ProjectionTrial(effects.event_id,effects.before_id,before,projection.history,
            projection.quantities,observed.outcome,observed.correction,projection.origin,projection.channels,
            projection_public_transition(effects.action,previous,next,after))
        updated = observe_projection!(memory,projection.id,trial,history_lengths)
        previous = isnothing(old) ? projection.id : old.version
        if updated.version != previous && (updated.disputed || !isnothing(old) && old.disputed)
            revision = (withdrawn=previous,replacement=updated.version,
                conditions=[(feature=row.feature,rows=sort!(collect(keys(row.relation.evidence));by=repr))
                    for row in updated.conditions],
                supporting=[row.event for row in updated.trials if row.outcome == "unchanged"],
                counterexamples=[row.event for row in updated.trials if row.outcome != "unchanged"])
        end
    end
    return merge(observed,(;contract=projection.id,version=projection.version,
        observed_sha256=frame_key(after),local_supported=supported,hypothesis_complete=eligible,revision))
end

function projection_frame_from_writes(before,changes,digest)
    frame = copy(before)
    seen = Set{Pixel}()
    for (x,y,old,new) in changes
        checkbounds(Bool,before,y+1,x+1) && before[y+1,x+1] == old && (x,y) ∉ seen ||
            error("Projection write does not match its confirmed input")
        frame[y+1,x+1] = UInt8(new)
        push!(seen,(x,y))
    end
    frame_key(frame) == digest || error("Projection frame digest differs from its writes")
    return frame
end

function replay_receipt_successor(witness,read,prior,current,forecast)
    before=prior.observation
    action=current.observation.action
    witness["action"]==action && witness["game"]==before.game_id &&
        witness["context"]==relation_context(before) && witness["level"]==before.levels_completed &&
        witness["actions"]==sort(before.available_actions) && witness["before"]==frame_key(last(before.frames)) &&
        witness["after"]==frame_key(forecast) && witness["cutoff"]<=current.event["sequence"] ||
        error("Replayed successor changed its frozen public scope")
    sources=witness["sources"]
    allunique(s["event"] for s in sources) && any(s->s["event"]==witness["source"],sources) ||
        error("Replayed successor lacks its qualified source")
    for source in sources
        receipt,origin=read(source["event"]),read(source["before"])
        history=receipt_action_history(ref->read(ref).event,source["before"],length(witness["history"]))
        receipt.event["sequence"]<witness["cutoff"] && receipt.event["before_ref"]==source["before"] &&
            receipt.observation.action==action && origin.observation.game_id==before.game_id &&
            relation_context(origin.observation)==witness["context"] && collect(history.value)==witness["history"] &&
            receipt_query_boundary(origin.observation,receipt.observation).reason==:continuous &&
            receipt.observation.state=="NOT_FINISHED" && sort(receipt.observation.available_actions)==witness["next_actions"] &&
            last(receipt.observation.frames)==forecast || error("Replayed successor differs from its original receipt")
    end
end

function replay_projection_feedback!(memory,directory,events,observations,history_lengths)
    prefix_actions = Int[]
    entries=nothing
    for (prior,current) in zip(events,Iterators.drop(events,1))
        previous_action = prior.observation.action["id"]
        previous_action == 0 && empty!(prefix_actions)
        push!(prefix_actions,previous_action)
        current.observation.action["id"] == 0 && continue
        ref = current.event["event_id"]
        command = current.event["command_ref"] * ".json"
        decision_path = joinpath(directory,"decisions",command)
        isfile(decision_path) || continue
        decision = read_json(decision_path)
        claim = get(decision,"projection",nothing)
        isnothing(claim) && continue
        prior.event["event_id"] == current.event["before_ref"] == decision["before_ref"] ||
            error("Replayed projection lacks its confirmed input")
        before,after = last(prior.observation.frames),last(current.observation.frames)
        base = projection_frame_from_writes(before,claim["base_writes"],claim["base_sha256"])
        forecast = projection_frame_from_writes(before,claim["projected_writes"],claim["projected_sha256"])
        id = claim["contract"]
        history = collect(Int,claim["history"])
        history == prefix_actions || error("Projection action history differs from the public prefix")
        quantities = collect(Int,claim["quantities"])
        origin = isnothing(get(claim,"anchor",nothing)) ? nothing : Tuple(Int.(claim["anchor"]))
        channels = collect(String,get(claim,"quantity_channels",String[]))
        status = claim["status"]
        receipt=get(claim,"receipt_successor",nothing)
        if isnothing(receipt)
            scoped = projection_applicability(memory,id,before,history,quantities;origin,channels)
            scoped.version == claim["version"] && scoped.reads == claim["condition_reads"] ||
                error("Projection claim used a different evidence prefix")
            if status in ("witnessed_base","conditioned_projection")
                scoped.status == status || error("Projection scope was unavailable at execution")
                expected = copy(base)
                for (x,y,old,from,to) in scoped.correction
                    before[y+1,x+1] == old && expected[y+1,x+1] == from ||
                        error("Replayed projection correction is outside its binding")
                    expected[y+1,x+1] = UInt8(to)
                end
                forecast == expected || error("Projection correction differs from its learned scope")
            elseif forecast != base
                error("Unproved projection recorded a non-base forecast")
            end
        else
            status=="witnessed_receipt" && base==forecast && claim["version"]==semantic_hash([id,receipt]) ||
                error("Projection changed its confirmed successor proof")
            isnothing(entries) && (entries=Dict(e.event["event_id"]=>e for e in events))
            replay_receipt_successor(receipt,ref->entries[ref],prior,current,forecast)
        end
        check_path = joinpath(directory,"checks",command)
        feedback = isfile(check_path) ? get(read_json(check_path),"projection",nothing) : nothing
        effects = observations[ref]
        complete = effects.complete && isempty(effects.residual)
        changes = [key for key in keys(effects.public_delta) if key != "response_trace"]
        version=get(claim,"observable_successor_version",0)
        version in (0,1) || error("Unknown projected successor contract")
        expected=version==1 ? claim["coverage"]["next_actions"] : nothing
        definition = (frame=forecast,base,writes=Tuple.(claim["writes"]),observable_successor_version=version,
            coverage=(next_actions=expected,))
        observed = projection_outcome(definition,before,after,
            !isnothing(feedback) && feedback["local_supported"],complete,changes;
            observed_actions=sort(current.observation.available_actions))
        if !isnothing(feedback)
            keys_to_check = ("outcome","matching","inside_writes","outside_writes","public_changes","correction")
            all(semantic_hash(getproperty(observed,Symbol(key))) == semantic_hash(feedback[key])
                for key in keys_to_check) || error("Projection feedback differs from the public replay")
            feedback["observed_sha256"] == frame_key(after) || error("Projection feedback received a different frame")
        end
        isnothing(receipt) || continue
        trial = ProjectionTrial(ref,prior.event["event_id"],before,history,quantities,
            observed.outcome,observed.correction,origin,channels,
            projection_public_transition(current.observation.action,prior.observation,current.observation,after))
        observe_projection!(memory,id,trial,history_lengths)
    end
    return memory
end

function persist_projection_scopes!(store,memory)
    path = store_path(store,"learning","projection-scopes.json")
    rows = Dict(id=>Dict("version"=>scope.version,"disputed"=>scope.disputed,
        "conditions"=>[(feature=row.feature,rows=[(input=input,outcome=outcome,reads=sort!(collect(reads)),
            repeated=length(row.repeated[input]) > 1)
            for ((input,outcome),reads) in sort!(collect(row.relation.evidence);by=entry->repr(first(entry)))]
            ) for row in scope.conditions],
        "outcomes"=>[Dict("event"=>trial.event,"before_ref"=>trial.before_ref,"outcome"=>trial.outcome)
            for trial in scope.trials],"corrections"=>scope.corrections) for (id,scope) in memory.scopes)
    atomic_json(path,rows)
    return length(rows)
end
