# A repeated command with non-advancing controls supplies a local comparison
# for the first public advancement. The advancing reply labels the last input.
# No pixel of that reply becomes an input or a permutation example.
function progress_slot_view(obs,action;view=nothing)
    frame=last(obs.frames)
    isnothing(view) && (view=EndpointView(frame,public_components(frame)))
    groups=view.groups
    role=if action["id"]==6
        support=point_component(groups,action_key(action)[2:3])
        isnothing(support) && return nothing
        semantic_hash(sort!(collect(support)))
    end
    return (;role,shape=size(frame),view.rectangles)
end

# Historical source colours must match every comparison. Repeated colours
# leave an equivalence class of possible sources, never an invented assignment.
function progress_slot_fields(views)
    layouts=Dict{Pixel,Vector{EndpointBox}}()
    for b in keys(first(views).rectangles)
        push!(get!(Vector{EndpointBox},layouts,box_size(b)),b)
    end
    fields=NamedTuple[]
    for shape in sort!(collect(keys(layouts)))
        boxes=sort!(layouts[shape])
        length(boxes)>1 && all(v->all(b->haskey(v.rectangles,b),boxes),views) || continue
        states=[Int[v.rectangles[b] for b in boxes] for v in views]
        input=[Tuple(s[i] for s in states[1:end-1]) for i in eachindex(boxes)]
        output=[Tuple(s[i] for s in states[2:end]) for i in eachindex(boxes)]
        sort(input)==sort(output) && !allequal(states) || continue
        origin=length(fields)
        by_input=Dict{Tuple,Vector{Int}}()
        for (i,history) in pairs(input)
            push!(get!(Vector{Int},by_input,history),origin+i)
        end
        for (i,box) in enumerate(boxes)
            matches=by_input[output[i]]
            push!(fields,(;box,color=last(states)[i],negative=sort!(unique(collect(input[i]))),sources=matches))
        end
    end
    return fields
end

function progress_slot_induction(views,refs,action,game,level)
    length(views)>=2 && length(refs)==length(views)+1 || return nothing
    fields=progress_slot_fields(views)
    isempty(fields) && return nothing
    clauses=[BitSet(i for (i,f) in pairs(fields) if view.rectangles[f.box]!=f.color)
        for view in views[1:end-1]]
    # A class with the same exclusion vector has one deletion witness per
    # cover, even when many concrete choices are represented by that class.
    sources=refs[2:end-1]
    basis=minimal_distinction_cover(clauses;sources)
    work=length(fields)*length(clauses)
    factored=factored_guard_subsets(clauses,length(fields);work)
    deletions=NamedTuple[]
    if !isnothing(factored)
        for (at,cover) in pairs(factored.covers), factor in cover
            representatives=[first(factored.factors[i]) for i in cover]
            witness=findfirst(c->intersect(c,representatives)==BitSet([first(factored.factors[factor])]),clauses)
            push!(deletions,(;at,factor,event=sources[witness]))
        end
    end
    status=basis.status!=:covered ? "unseparated" : isnothing(factored) ? "partial" : "hypothesis"
    material=(;version=1,game,level,action,role=last(views).role,shape=last(views).shape,window="final",refs,fields)
    return (;material...,id=semantic_hash(material),status,basis,factored,deletions)
end

function witnessed_slot_progress(before,after,read_entry)
    isnothing(read_entry) && return nothing
    a,b=before.observation,after.observation
    action=b.action
    action["id"] in 1:6 && action["id"] in a.available_actions && a.action==action &&
        (b.levels_completed>a.levels_completed || b.state=="WIN") &&
        receipt_query_boundary(a,b).reason in (:continuous,:level_boundary) &&
        after.event["before_ref"]==before.event["event_id"] || return nothing
    current=progress_slot_view(a,action)
    isnothing(current) && return nothing
    refs=String[after.event["event_id"],before.event["event_id"]]
    seen=Set(refs)
    views=NamedTuple[current]
    newer=before
    while newer.observation.action==action
        ref=newer.event["before_ref"]
        isnothing(ref) && break
        ref in seen && error("Cyclic slot-progress receipt chain")
        push!(seen,ref)
        older=read_entry(ref)
        older.event["event_id"]==ref || error("Wrong slot-progress predecessor")
        old=older.observation
        receipt_query_boundary(old,newer.observation).history==:continuous &&
            Set(old.available_actions)==Set(a.available_actions) || break
        view=progress_slot_view(old,action)
        !isnothing(view) && view.role==current.role || break
        push!(refs,ref)
        push!(views,view)
        newer=older
    end
    return progress_slot_induction(reverse!(views),reverse!(refs),action,a.game_id,a.levels_completed)
end

# Expose at most one experimentally separable single-port hypothesis per
# outcome. Retain every other minimal explanation, including conjunctions.
# Only observed negative values count as a dissenting forecast. A successor
# here is a request to the existing endpoint planner, never proof of a move.
function progress_slot_choice(proof,obs)
    proof.status=="hypothesis" && obs.game_id==proof.game && proof.level==obs.levels_completed &&
        proof.action["id"] in obs.available_actions && obs.state=="NOT_FINISHED" &&
        size(last(obs.frames))==proof.shape || return nothing
    view=progress_slot_view(obs,proof.action)
    !isnothing(view) && view.role==proof.role && all(f->haskey(view.rectangles,f.box),proof.fields) || return nothing
    values=[Int(view.rectangles[f.box]) for f in proof.fields]
    target=[f.color for f in proof.fields]
    inventory(colors)=sort!([(box_size(f.box),colors[i]) for (i,f) in pairs(proof.fields)])
    inventory(values)==inventory(target) || return nothing
    singletons=[i for (i,f) in pairs(proof.fields) if f.color ∉ f.negative]
    length(singletons)>=2 || return nothing
    function separate(input)
        yes=findfirst(i->input[i]==proof.fields[i].color,singletons)
        isnothing(yes) && return nothing
        any(i->input[i] in proof.fields[i].negative,singletons) || return nothing
        return singletons[yes]
    end
    live=separate(values)
    !isnothing(live) && return live
    all(i->length(proof.fields[i].sources)==1,singletons) || return nothing
    predicted=[length(f.sources)==1 ? values[only(f.sources)] : nothing for f in proof.fields]
    # No disagreement may be reachable before progress changes the scene.
    # Regress one observed preparation only when its full prior image is
    # unique. A uniquely coloured landmark provides one observable target.
    if all(f->length(f.sources)==1,proof.fields) && (values==target || predicted==target)
        anchors=filter(i->count(==(target[i]),target)==1,singletons)
        length(anchors)==1 && return only(anchors)
    end
    next=separate(predicted)
    return !isnothing(next) && values[next]!=predicted[next] ? next : nothing
end
