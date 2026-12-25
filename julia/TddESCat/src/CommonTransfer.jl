# A coloured control can have more than one legal click position. Use the
# public changelog's own member partition and matching machinery for this
# coarser question. Neither the changelog nor its exact keys are mutated.
struct TransferControl
    cells::Vector{Address}
    value::Int
end

function transfer_button(frame,p)
    x,y=p
    checkbounds(Bool,frame,y+1,x+1) || return nothing
    color=pixel(frame,p)
    cells=Address[p]
    seen=Set(cells)
    for a in cells, d in Neighbors
        q=a.+d
        checkbounds(Bool,frame,q[2]+1,q[1]+1) && q ∉ seen && pixel(frame,q)==color || continue
        push!(seen,q)
        push!(cells,q)
    end
    TransferControl(sort!(cells),color)
end

function transfer_component(frame,cells)
    all(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),cells) || return false
    root=first(cells)
    mask=Set(cells)
    v=pixel(frame,root)
    for p in cells
        pixel(frame,p)==v || return false
        for d in Neighbors
            q=p.+d
            checkbounds(Bool,frame,q[2]+1,q[1]+1) && pixel(frame,q)==v && q ∉ mask && return false
        end
    end
    true
end

function transfer_sources(history,button)
    any(p->haskey(history.leader,p),button.cells) && return nothing
    indices=Int[]
    # A visible control can have receptive points between its coloured
    # members. Include the complete Cartesian support of its coordinate
    # projections as training evidence. A single incompatible click in
    # that larger class blocks the generalisation.
    columns=Set(first(p) for p in button.cells)
    rows=Set(last(p) for p in button.cells)
    for ((key,x,y),ids) in history.commands
        key==6 && x in columns && y in rows && append!(indices,ids)
    end
    sort!(indices)
    any(i->isempty(history.events[i].change.endpoint),indices) && return nothing
    for i in indices
        e=history.events[i]
        haskey(history.leader,e.change.command[2:3]) && return nothing
        transfer_component(e.frame,button.cells) || return nothing
    end
    indices
end

function transfer_recover(history,command,indices)
    keys=unique!(Command[history.events[i].change.command for i in indices])
    if length(keys)==1
        return get(history.rules,only(keys),nothing)
    end
    length(indices)>1 || return nothing
    sites=sort!(unique!(Address[p for k in keys for p in history.moved[k] if history.leader[p]==p]))
    length(sites)>1 || return nothing
    groups=[history.pieces[p] for p in sites]
    signatures=evidence_counts(sites,groups,history,indices)
    chosen=balanced_support(signatures.input,signatures.output)
    length(chosen)>1 || return nothing
    members=groups[chosen]
    positions=sites[chosen]
    bound=evidence_counts(positions,members,history,indices)
    blocks=signature_blocks(bound.input,bound.output)
    isnothing(blocks) && return nothing
    mapping=position_map(positions,blocks)
    motion_rule(nothing,command,positions,members,mapping,indices,bound.counts,nothing)
end

function transfer_form(rule,frame)
    isnothing(rule) && return false
    isempty(rule.map.move) && return false
    isnothing(rule.guard) && isnothing(rule.structure.first_conflict) || return false
    all(i->rule.map.move[i]!=i,eachindex(rule.sites)) || return false
    rule.structure.templates==1 && rule.structure.rows>0 || return false
    all(cells->transfer_component(frame,cells),rule.members)
end

# Reapply the proposed correspondence to every source, including unchanged
# pixels and any counterexamples reached through a different click position.
function transfer_replay_matches(history,groups,move,indices)
    for i in indices
        e=history.events[i]
        values=Dict(r[1:2]=>r[4] for r in e.change.endpoint)
        isempty(values) && return false
        visible=false
        for (u,v) in pairs(move)
            for (p,q) in zip(groups[u],groups[v])
                pixel(e.frame,p)==get(values,q,pixel(e.frame,q)) || return false
                visible|=haskey(values,q)
            end
        end
        visible || return false
    end
    true
end

function transfer_scope(history,frame,button)
    indices=transfer_sources(history,button)
    isnothing(indices) && return nothing
    length(indices)>1 || return nothing
    rule=transfer_recover(history,history.events[last(indices)].change.command,indices)
    transfer_form(rule,frame) || return nothing
    any(p->any(g->p in g,rule.members),button.cells) && return nothing
    transfer_replay_matches(history,rule.members,rule.map.move,indices) || return nothing
    (;rule,button,indices)
end

function transfer_catalog(history,frame,current)
    controls=NamedTuple[]
    tested=Set{Address}()
    # Prefer exact application. Recompute only a requested quotient with
    # distinct click coordinates on one currently visible component.
    for trigger in sort!(collect(keys(history.rules)))
        first(trigger)==6 || continue
        rule=history.rules[trigger]
        transfer_form(rule,frame) || continue
        location=trigger[2:3]
        location in tested && continue
        button=transfer_button(frame,location)
        union!(tested,button.cells)
        control=transfer_scope(history,frame,button)
        isnothing(control) || push!(controls,control)
    end
    if first(current.cells) ∉ tested
        control=transfer_scope(history,frame,current)
        isnothing(control) || push!(controls,control)
    end
    controls
end

# A movement may have been invisible at an intermediate role. Insert
# a site only along a repeated observed step, with a complete present
# reading, and then replay the extension on the whole measured prefix.
function transfer_complete(history,frame,control)
    (;rule,indices)=control
    groups=copy(rule.members)
    move=copy(rule.map.move)
    directions=Dict{Address,Int}()
    for (i,j) in pairs(move)
        d=rule.sites[j].-rule.sites[i]
        directions[d]=get(directions,d,0)+1
    end
    template=footprint(first(groups))
    occupied=Set(Iterators.flatten(groups))
    for (i,j) in pairs(rule.map.move)
        a,b=rule.sites[i],rule.sites[j]
        delta=b.-a
        candidates=Tuple{Int,Address}[]
        for (d,n) in directions
            n>1 || continue
            axis=d[1]==0 ? 2 : 1
            k=div(delta[axis],d[axis])
            k>1 && k.*d==delta && push!(candidates,(k,d))
        end
        length(candidates)==1 || continue
        k,d=only(candidates)
        extra=[[a.+m.*d.+offset for offset in template] for m in 1:k-1]
        any(p->p in occupied,Iterators.flatten(extra)) && continue
        all(g->transfer_component(frame,g),extra) || continue
        all(t->all(g->transfer_component(history.events[t].frame,g),extra),indices) || continue
        previous=i
        for g in extra
            union!(occupied,g)
            push!(groups,g)
            move[previous]=length(groups)
            push!(move,j)
            previous=length(groups)
        end
    end
    transfer_replay_matches(history,groups,move,indices) || return nothing
    (;groups,move,control)
end

function transfer_reversed(catalog,history,frame)
    opposites=NamedTuple[]
    for item in catalog, axis in (1,2)
        base=item.control.button
        low,high=extrema(p->p[axis],Iterators.flatten(item.groups))
        mirrored=sort!(Address[Base.setindex(p,low+high-p[axis],axis) for p in base.cells])
        first(mirrored)==first(base.cells) && continue
        transfer_component(frame,mirrored) || continue
        any(p->haskey(history.leader,p),mirrored) && continue
        button=TransferControl(mirrored,pixel(frame,first(mirrored)))
        indices=transfer_sources(history,button)
        isnothing(indices) && continue
        move=invperm(item.move)
        observed=!isempty(indices) && transfer_replay_matches(history,item.groups,move,indices)
        key=(base.value,footprint(base.cells),button.value,axis)
        push!(opposites,(;item,button,move,indices,key,observed))
    end
    opposites
end

function transfer_select(catalog,current,history,frame)
    isempty(catalog) && return nothing
    indices=transfer_sources(history,current)
    isnothing(indices) && return nothing
    direct=findfirst(b->b.control.button.cells==current.cells,catalog)
    if !isnothing(direct)
        item=catalog[direct]
        return (;item,item.groups,item.move,mode=:direct,sources=indices)
    end
    proposals=NamedTuple[]
    for item in catalog
        button=item.control.button
        button.value==current.value && footprint(button.cells)==footprint(current.cells) || continue
        haskey(history.validated,item.control.rule.command) || continue
        shift=first(current.cells).-first(button.cells)
        groups=[[p.+shift for p in group] for group in item.groups]
        all(g->transfer_component(frame,g),groups) || continue
        any(p->p in current.cells,Iterators.flatten(groups)) && continue
        transfer_replay_matches(history,groups,item.move,indices) || continue
        sources=sort!(union(item.control.indices,indices))
        push!(proposals,(;item,groups,item.move,mode=:translated,sources))
    end
    opposites=transfer_reversed(catalog,history,frame)
    for opposite in opposites
        opposite.button.cells==current.cells || continue
        (;item,move,key,observed)=opposite
        evidence=copy(item.control.indices)
        if observed
            append!(evidence,opposite.indices)
        else
            isempty(opposite.indices) || continue
            witnesses=filter(x->x.key==key && x.observed,opposites)
            isempty(witnesses) && continue
            any(x->x.key==key && !isempty(x.indices) && !x.observed,opposites) && continue
            for x in witnesses
                append!(evidence,x.item.control.indices)
                append!(evidence,x.indices)
            end
        end
        mode=observed ? :reverse : :paired_reverse
        push!(proposals,(;item,item.groups,move,mode,sources=sort!(unique!(evidence))))
    end
    length(proposals)==1 ? only(proposals) : nothing
end

function transfer_residual(history,members)
    region=Set(Iterators.flatten(members))
    indices=Int[]
    for (i,e) in pairs(history.events)
        isempty(e.change.endpoint) && continue
        first(e.change.command)==6 || return nothing
        any(r->r[1:2] in region,e.change.endpoint) || return nothing
        push!(indices,i)
    end
    series=residual_series(history,(;members,rules=[(;sources=indices)]))
    series.mode==:unknown ? nothing : (;region,series)
end

function transfer_inactive(history,region,command)
    previous=get(history.commands,command,nothing)
    if !isnothing(previous)
        all(i->isempty(history.events[i].change.endpoint),previous) || return nothing
        return copy(previous)
    end
    command[2:3] in region || return nothing
    controls=Int[]
    for (i,e) in pairs(history.events)
        key=e.change.command
        first(key)==6 && key[2:3] in region || continue
        isempty(e.change.endpoint) || return nothing
        push!(controls,i)
    end
    isempty(controls) ? nothing : controls
end

# A previously observed stationary reading is required at the same
# site or in a corresponding unaltered member of the same footprint.
function transfer_still(history,frame,point,groups)
    v=pixel(frame,point)
    k=findfirst(g->point in g,groups)
    for (i,e) in pairs(history.events)
        if pixel(e.frame,point)==v && all(r->r[1:2]!=point,e.change.endpoint)
            return (;index=i,point)
        end
        isnothing(k) && continue
        for g in groups
            length(g)==length(groups[k]) && footprint(g)==footprint(groups[k]) || continue
            all(p->pixel(e.frame,p)==v,g) || continue
            all(r->r[1:2] ∉ g,e.change.endpoint) || continue
            return (;index=i,point=first(g).+(point.-first(groups[k])))
        end
    end
    nothing
end

function transfer_clock_cell(series,p)
    series.mode==:advance || return false
    p[3-series.axis]==series.fixed && (p[series.axis]-series.next)*series.direction>=0
end

function common_transfer(history,frame,command,body;equalize=local_equalizer)
    isnothing(history) && return body,nothing
    first(command)==6 && length(history.events)>1 || return body,nothing
    history.previous==frame || return body,nothing
    p=command[2:3]
    checkbounds(Bool,frame,p[2]+1,p[1]+1) || return body,nothing
    touched=haskey(history.leader,p)
    touched && isempty(body) && return body,nothing
    known=any(r->first(r.command)==6 && !isempty(r.map.move) && isnothing(r.guard),values(history.rules))
    if !known
        touched && return body,nothing
        matches=0
        for e in history.events
            first(e.change.command)==6 && !isempty(e.change.endpoint) || continue
            haskey(history.leader,e.change.command[2:3]) && continue
            matches+=1
            matches>=2 && break
        end
        matches>=2 || return body,nothing
    end
    previous=get(history.commands,command,nothing)
    dormant=!isnothing(previous) && all(i->isempty(history.events[i].change.endpoint),previous)
    dormant && isempty(body) && return body,nothing
    current=touched || dormant ? TransferControl(Address[p],pixel(frame,p)) : transfer_button(frame,p)
    !touched && !dormant && any(q->haskey(history.leader,q),current.cells) && return body,nothing
    controls=transfer_catalog(history,frame,current)
    isempty(controls) && return body,nothing
    catalog=NamedTuple[]
    for control in controls
        item=transfer_complete(history,frame,control)
        isnothing(item) || push!(catalog,item)
    end
    isempty(catalog) && return body,nothing
    selected=touched || dormant ? nothing : transfer_select(catalog,current,history,frame)
    members=unique!([g for item in catalog for g in item.groups])
    isnothing(selected) || union!(members,selected.groups)
    result=transfer_residual(history,members)
    isnothing(result) && return body,nothing
    (;region,series)=result
    screen=copy(frame)
    moving=Set{Address}()
    if isnothing(selected)
        sources=transfer_inactive(history,region,command)
        isnothing(sources) && return body,nothing
        mode=:inactive
        rule=nothing
        groups=Vector{Address}[]
        move=Int[]
        side=:hold
    else
        (;mode,groups,move,sources)=selected
        rule=motion_record(history,selected.item.control.rule)
        union!(moving,Iterators.flatten(groups))
        concretize!(screen,frame,groups,invperm(move))
        side=series.mode==:hold ? :hold :
            next_residual!(screen,series,copy(series.counts),Ref(series.next),region)
    end
    proposed=RebindWrite[(0,e...) for e in edits(frame,screen)]
    held=RebindWrite[]
    witnesses=Int[]
    anchors=Address[]
    for (x,y,prior,value) in body
        screen[y+1,x+1]==prior || continue
        pos=(x,y)
        pos in region || (side!=:unknown && transfer_clock_cell(series,pos) &&
            prior==series.prior && value==series.value) || continue
        proof=transfer_still(history,frame,pos,members)
        isnothing(proof) && continue
        push!(witnesses,proof.index)
        push!(anchors,proof.point)
        push!(held,(0,x,y,prior,prior))
    end
    isempty(proposed) && isempty(held) && return body,nothing
    final,reconciliation=apply_rebinding(frame,body,proposed,equalize;held)
    labels(ids)=String[history.events[i].change.event for i in ids]
    removals=[(;edit,reason=edit[1:2] in moving ? :different_source :
        edit[1:2] in region ? :outside_motion : :residual) for edit in reconciliation.opposed]
    trace=(;mode,command,trigger=current.cells,pigment=current.value,rule,groups,move,
        sources=labels(sources),reads=labels(eachindex(history.events)),region=members,
        side,series=merge(series,(;indices=labels(series.indices))),edits=proposed,held,
        prior=body,witnesses=labels(witnesses),anchors,reconciliation,removals)
    sort!(final),trace
end
