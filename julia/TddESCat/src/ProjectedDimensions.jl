# Only a held-out response at a public input can nominate a role pair.
# One anchor is already named by the counterexample. Scan its shared, unique
# references once. Do not form the Cartesian product of all scene components.
function role_distance_signature(program)
    return DimensionDefinition(:role_separation,:role_pair,"public_pixel";
        program,comparison=:refines,frame=:scene,uses=(:experiment,:plan))
end

function role_distance_dimension(row)
    get(row,"status",nothing)=="resolved" && get(row,"verdicts",nothing)==["compatible","counterexample"] &&
        !isnothing(get(row,"successor",nothing)) || return nothing
    feature=get(row,"separator",nothing)
    !isnothing(feature) && feature["kind"]=="role_anchors" || return nothing
    left,right=row["comparisons"]
    left["source_shape"]==right["source_shape"] && left["source_actions"]==right["source_actions"] &&
        left["history"]==right["history"] || return nothing
    a,b=left["public_roles"],right["public_roles"]
    common=sort!([key for key in keys(a) if length(a[key])==length(get(b,key,()))==1])
    # The old absolute separator can name a disappearing component. Only
    # a shared, demonstrably displaced anchor can stand in for that role.
    moved=filter(key->a[key]!=b[key],common)
    isempty(moved) && return nothing
    subject=feature["role"] in moved ? feature["role"] : first(moved)
    for reference in common
        reference==subject && continue
        for axis in 1:2
            offset(roles)=only(roles[subject])[axis]-only(roles[reference])[axis]
            lhs,rhs=offset(a),offset(b)
            lhs==rhs && continue
            # The integer cut is between the observations, including when
            # offsets are negative. Store the sign of the witnessed side.
            program=(;op="relative_anchor_threshold",subject,reference,axis,
                threshold=fld(lhs+rhs,2),lower=lhs<rhs)
            return role_distance_signature(program)
        end
    end
    return nothing
end

function role_distance_value(code,roles)
    subject=get(roles,code["subject"],())
    reference=get(roles,code["reference"],())
    (isempty(subject) || isempty(reference)) && return nothing
    # All pairings are retained. Bounds suffice for a monotone threshold.
    axis=code["axis"]
    a,b=extrema(p->p[axis],subject)
    c,d=extrema(p->p[axis],reference)
    b-c<=code["threshold"] && return code["lower"]
    a-d>code["threshold"] && return !code["lower"]
    return nothing
end

function evaluate_dimension(d::DimensionDefinition,state::ProjectedState;use=:plan)
    d.name==:role_separation && !isnothing(d.program) && d.version==1 && d.phase==:before &&
        d.frame==:scene && d.clock==:command && use in d.uses || return nothing
    code=parse_json(d.program)
    d==role_distance_signature(code) && get(code,"op",nothing)=="relative_anchor_threshold" &&
        get(code,"subject",nothing) isa String && get(code,"reference",nothing) isa String &&
        code["subject"]!=code["reference"] && strict_integer(get(code,"axis",nothing)) && code["axis"] in 1:2 &&
        get(code,"lower",nothing) isa Bool && strict_integer(get(code,"threshold",nothing)) || return nothing
    return role_distance_value(code,projected_roles(state.frame).roles)
end

function scene_preimage(model,command,positive,unread)
    results=Dict{Int,Union{Bool,Nothing}}()
    for s in model.states
        scope=transition_view(model,s,command)
        # A frontier is not evidence for a negative or an illegal command.
        if scope.domain!=proven || scope.failed || !scope.complete || isempty(scope.states)
            results[s]=nothing
            continue
        end
        answer=effect_preimage(scope,positive;unread)
        results[s]=answer.guaranteed==unknown_truth ? nothing : answer.guaranteed==proven
    end
    return results
end

function scene_witness(projection,ids,command,kind)
    selected=BitSet(ids)
    edges=NamedTuple[]
    if kind==:preimage
        for state in ids
            successor=transition_view(projection.model,state,command)
            union!(selected,successor.states)
            push!(edges,(;state,targets=sort!(collect(successor.states)),reads=sort!(collect(successor.dependencies))))
        end
    end
    # Bind the two original query states, plus their actual declared targets.
    # Pixels are shared by hash. Other states need no duplicate frame dump.
    pixels=Dict{String,String}()
    views=map(collect(selected)) do id
        state=projection.states[id]
        frame=frame_key(state.frame)
        get!(() -> bytes2hex(vec(state.frame)),pixels,frame)
        return (;id,frame,shape=size(state.frame))
    end
    return (;kind,views,pixels,edges)
end

function scene_source_live(row,invalid)
    isempty(invalid) && return true
    isdisjoint(get(get(row,"joint_refinement",Dict()),"reads",()),invalid) || return false
    return get(row,"event",nothing) ∉ invalid && all(get(row,"comparisons",())) do comparison
        isdisjoint(get(comparison,"reads",()),invalid) && isdisjoint(values(get(comparison,"versions",(;))),invalid)
    end
end

function scene_planning_queries!(projection,role_maps,queries,reads,candidates,excluded)
    isempty(candidates) && return NamedTuple[]
    model=projection.model
    roles(s)=role_maps[only(model.observations[s])]
    # The projection numbers reachable states in public breadth-first order.
    states=eachindex(projection.states)
    baseline=Dict(i=>(roles(i).observation,i in projection.goals,Tuple(q[i] for q in queries)) for i in states)
    allunique(Base.values(baseline)) && return NamedTuple[]
    seen=Set{Tuple{String,ConcreteAction}}()
    added=NamedTuple[]
    for (event,row) in candidates
        definition=role_distance_dimension(row)
        isnothing(definition) && continue
        material=dimension_material(definition)
        !isempty(excluded) && semantic_hash(material) in excluded && continue
        command=Tuple(row["command"])
        key=(definition.program,command)
        key in seen && continue
        push!(seen,key)
        code=parse_json(definition.program)
        values=Dict(i=>role_distance_value(code,roles(i).roles) for i in states)
        cells=possible_query_cells(states,values,baseline)
        # An unresolved state belongs to both possible answers. It cannot
        # establish a split by itself or disappear from a concrete policy.
        isempty(cells.positive) && continue
        isempty(cells.negative) && continue
        preimage=scene_preimage(model,command,cells.positive,cells.unread)
        inverse=possible_query_cells(states,preimage,baseline)
        split=something(inverse.split,cells.split,missing)
        ismissing(split) && continue
        index=nothing
        if isempty(cells.unread)
            push!(queries,Dict(i=>Bool(values[i]) for i in states))
            push!(reads,event)
            index=length(queries)
        end
        kind=isnothing(inverse.split) ? :state : :preimage
        witness=scene_witness(projection,split,command,kind)
        packet=(;version=1,event,definition=material,command,index,
            positive=cells.positive,negative=cells.negative,unread=cells.unread,witness)
        state,other=split
        query=(;scene_dimension=packet)
        push!(projection.gaps,(;state,other,action=nothing,reason="query_disagreement",query))
        push!(added,(;event,definition,command,index,cells,inverse))
        if kind==:preimage
            # An excluded guarantee alone need not identify an experiment.
            # Require opposite, readable predictions on the whole command.
            outcomes=[unique([values[t] for t in edge.targets]) for edge in witness.edges]
            all(row->length(row)==1 && only(row) isa Bool,outcomes) || continue
            # Send a witnessed difference to the ordinary contrast planner.
            # Its two source commands, eligibility, reachability, budget and
            # observation distinguishability are still checked before dispatch.
            push!(projection.gaps,(;state,other,action=command,reason="abstract_intervention_disagreement",
                query=(;scene_source=event,scene_definition=semantic_hash(material),definition=material,
                    expected=only.(outcomes))))
        end
    end
    return added
end

function scene_query_feedback(memory,marker,after,matched)
    source=response_field(marker,:source)
    row=get(memory.abstraction_trials,source,nothing)
    isnothing(row) && error("Missing scene question source")
    definition=role_distance_dimension(row)
    identity=response_field(marker,:scene_definition)
    !isnothing(definition) && semantic_hash(dimension_material(definition))==identity ||
        error("Scene question changed its frozen program")
    expected=response_field(marker,:expected)
    length(expected)==2 && all(x->x isa Bool,expected) && !allequal(expected) ||
        error("Non-separating scene question")
    value=if matched && after.state=="NOT_FINISHED"
        role_distance_value(parse_json(definition.program),projected_roles(last(after.frames)).roles)
    end
    status=isnothing(value) ? "unread" : value==first(expected) ? "supported" : "refuted"
    return (;source,identity,expected,value,status)
end
