# A slot observation only concerns the named rectangles. It leaves missing
# joint producers, control qualifications and policy publications unchanged.
function slot_preparation(proof)
    proof.status=="hypothesis" || return nothing
    fields=proof.fields
    all(f->length(f.sources)==1,fields) || return nothing
    counts=Dict{Int,Int}()
    for f in fields
        counts[f.color]=get(counts,f.color,0)+1
    end
    anchors=[i for (i,f) in pairs(fields) if counts[f.color]==1 && f.color ∉ f.negative]
    length(anchors)==1 || return nothing
    column=only(anchors)
    source=only(fields[column].sources)
    source!=column || return nothing
    return (;status="observed_alignment",proof=proof.id,window="final",
        before=proof.refs[end-2],event=proof.refs[end-1],source,column,
        from=fields[source].box,to=fields[column].box,color=fields[column].color)
end

# Regress the complete assignment through the witnessed permutation.
# Stop at the first observed input. A route never extrapolates a cycle or
# treats correspondence of one landmark as correspondence of a whole board.
function slot_route(proof,obs,menu,origin;view=nothing,distances=nothing)
    proof.game==obs.game_id && proof.level==obs.levels_completed &&
        obs.state=="NOT_FINISHED" && proof.action["id"] in obs.available_actions &&
        Set(menu)==Set(obs.available_actions) && size(last(obs.frames))==proof.shape || return nothing
    anchor=slot_preparation(proof)
    isnothing(anchor) && return nothing
    current=progress_slot_view(obs,proof.action;view)
    !isnothing(current) && current.role==proof.role || return nothing
    boxes=[f.box for f in proof.fields]
    all(b->haskey(current.rectangles,b),boxes) || return nothing
    # An added slot may participate in the permutation even when every
    # old rectangle and the unique anchor still look familiar.
    shapes=Set(box_size(b) for b in boxes)
    count(b->box_size(b) in shapes,keys(current.rectangles))==length(boxes) || return nothing
    values=Int[current.rectangles[b] for b in boxes]
    source=Int[only(f.sources) for f in proof.fields]
    allunique(source) && all(i->i in eachindex(source),source) || return nothing
    distance=if isnothing(distances)
        slot_inverse_distance(proof,source,values)
    else
        get(distances,content_hash(UInt8.(values)),nothing)
    end
    isnothing(distance) && return nothing
    columns=[anchor.column]
    for _ in 1:distance
        push!(columns,source[last(columns)])
    end
    operation=distance==0 ? "test_advancement" : "test_placement"
    expected=distance==0 ? nothing : values[source]
    witness=proof.refs[end-distance]
    return (;kind="slot_route",origin,proof=proof.id,witness,operation,anchor,columns,boxes,values,expected)
end

function slot_inverse_distance(proof,source,values)
    desired=Int[f.color for f in proof.fields]
    desired==values && return 0
    prior=similar(desired)
    for distance in 1:length(proof.refs)-2
        prior[source]=desired
        prior==values && return distance
        prior,desired=desired,prior
    end
    return nothing
end

# Keep a witnessed counterexample after temporary query heads have been
# cleared at a boundary. A different proof still gets its own experiment.
slot_scope(id)=(;kind=:slot_route,proof=id)

function retire_slot_route!(agenda,id,ref)
    isempty(agenda.samples) && return
    relation_ref(last(agenda.samples))==ref || error("Slot counterexample refers to another event")
    get!(agenda.advancement_counterexamples,slot_scope(id),length(agenda.samples))
end

function register_slot_routes!(agenda,batch,obs,sources;groups=nothing)
    isempty(sources) && (batch.transfer || isempty(agenda.outcomes)) && return
    shared=Ref{Union{Nothing,EndpointView}}(nothing)
    function candidate(proof,menu,origin,distances=nothing)
        proof.game==obs.game_id && proof.level==batch.level &&
            !haskey(agenda.advancement_counterexamples,slot_scope(proof.id)) || return
        action=proof.action
        request=(;use="slot_route",batch.level,action,window="final",proof=proof.id)
        head=get(agenda.query_heads,semantic_hash(request),nothing)
        !isnothing(head) && get(head,:slot_refuted,false) && return
        if isnothing(shared[])
            frame=last(obs.frames)
            shared[]=EndpointView(frame,isnothing(groups) ? public_components(frame) : groups)
        end
        probe=slot_route(proof,obs,menu,origin;view=shared[],distances)
        isnothing(probe) && return
        id=response_digest((;batch.before,action,probe))
        batch.readers[id]=(;id,action,probe)
        # Imported receipts are sealed separately and cannot become local
        # producers. Only the target observation binds this concrete command.
        reads=origin=="prior" ? [batch.before] : [proof.refs;batch.before]
        reason="unverified_slot_route"
        binding=(;action,reason,producers=String[],reads=sort!(unique!(reads)),rejections=NamedTuple[],readers=[id])
        register_blocked_query!(agenda,batch,request,(owner="progress",),[binding],reason)
    end
    for r in sources
        obs.guid==r.guid || candidate(r.proof,r.menu,"prior",get(r,:distances,nothing))
    end
    batch.transfer && return
    for o in agenda.outcomes
        hasproperty(o,:slot_preparation) || continue
        proof=o.slot_progress
        row=agenda.samples[o.index]
        last(proof.refs)==o.event==relation_ref(row) && proof.refs[end-1]==o.before &&
            proof.level==row.level && proof.action==row.effects.action || error("Detached local slot source")
        batch.before in proof.refs && continue
        # Within one native intervention group, the fixed-width command
        # ordinal must be later than the outcome that supplied this proof.
        prefix=first(o.event,max(0,length(o.event)-9))
        endswith(prefix,"-c") && startswith(batch.before,prefix) && batch.before<=o.event && continue
        candidate(proof,row.available,"local")
    end
end

function read_slot_route(probe,before,after,after_groups,boundary)
    interrupted=(;status="interrupted",value=nothing,excluded=String[])
    if probe.operation=="test_advancement"
        boundary.reason in (:continuous,:level_boundary) || return interrupted
        advanced=after.levels_completed>before.levels_completed || after.state=="WIN"
        return (;status="separated",value=advanced,excluded=[advanced ? "no_progress" : "route"])
    end
    boundary.history==:continuous || return interrupted
    view=EndpointView(last(after.frames),after_groups)
    all(b->haskey(view.rectangles,b),probe.boxes) || return (;status="unread",value=nothing,excluded=String[])
    value=Int[view.rectangles[b] for b in probe.boxes]
    hit=value==probe.expected
    stayed=value==probe.values
    excluded=hit ? ["persistence"] : stayed ? ["route"] : ["persistence","route"]
    return (;status=hit || stayed ? "separated" : "neither",value,excluded)
end
