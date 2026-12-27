# A complete incidence can coincide even when the public endpoints differ.
# Search the missing pre-action context only on this local equivalence class.
# The output is a retrieval hint. It cannot certify a guard or authorize a use.
function context_reading(example)
    (;sample,binding)=example
    cells=contrast_support(sample.before,binding)
    shifts=((-1,0),(0,-1),(0,1),(1,0))
    entries=[isnothing(cells) ? nothing : entry_profile(sample.before,cells,d) for d in shifts]
    return (;origin=isempty(binding.support) ? nothing : anchor(binding.support),sample.click,entries)
end

function peer_edges(value)
    order_finite(value) && value.definition==ASSOCIATION_VIEWS.attribute &&
        !isempty(value.known) || return nothing
    # A member-colour tuple and a relative component location have different
    # carriers. Only read a closed extension of the latter definition.
    points=parse_json.(value.known)
    return (extrema(first,points),extrema(last,points))
end

context_accepts(v,p)=(v>=p.minimum && (!hasproperty(p,:maximum) || v<=p.maximum))==p.positive

# The coarse end-colour relation can hide which of two equal-colour
# pixels changed. Only expand ties with a non-functional colour map.
function contextual_endpoints(index,ids,cases)
    length(ids)>1 && cases.ref in ids || return nothing
    orders=index.orders
    target=orders.records[cases.ref*"/mechanism"].value
    subject=orders.records[cases.ref*"/object"].value
    order_finite(target) && order_finite(subject) && length(target.known)>1 || return nothing
    ties=filter(ids) do id
        mechanism=orders.records[id*"/mechanism"].value
        role=orders.records[id*"/object"].value
        order_finite(role) && role.known==subject.known && order_finite(mechanism) && mechanism.known==target.known
    end
    length(ties)>1 || return nothing
    counts=Dict{Int,Int}()
    for value in target.known
        c=parse_json(value)[2]
        counts[c]=get(counts,c,0)+1
    end
    ambiguous=Set(k for (k,n) in counts if n>1)
    isempty(ambiguous) && return nothing
    function read(id)
        example=index.entries[id]
        origin=anchor(example.binding.support)
        x0,y0=origin
        pixels=sort!([(x-x0,y-y0,Int(c),Int(example.sample.after[y+1,x+1])) for (x,y,c) in example.binding.support
            if Int(c) in ambiguous])
        return (;id,origin,pixels)
    end
    sources=read.(sort!(ties))
    ref=only(s.pixels for s in sources if s.id==cases.ref)
    return (;sources,conflicts=[s.id for s in sources if s.pixels!=ref])
end

function order_context(index,ids,cases;max_work=2048,spatial=contextual_endpoints(index,ids,cases))
    rivals=Set(r.id for r in cases.unresolved if r.reason=="same_subject")
    isnothing(spatial) || union!(rivals,spatial.conflicts)
    isempty(rivals) && return nothing
    orders=index.orders
    subject=orders.records[cases.ref*"/object"].value
    group=sort!(filter(ids) do id
        v=orders.records[id*"/object"].value
        order_finite(v) && v.known==subject.known && order_finite(orders.records[id*"/mechanism"].value)
    end)
    # The training class can have four completely observed directions while
    # a different support at the edge of the same board has an open side.
    readings=NamedTuple[context_reading(index.entries[id]) for id in group]
    history=[index.entries[id].sample.previous_actions for id in group]
    labels=[id in rivals ? disproven : proven for id in group]
    positives=findall(==(proven),labels)
    negatives=findall(==(disproven),labels)
    predicates=NamedTuple[]
    columns=Vector{Truth}[]
    function add(key,counts)
        any(i->isnothing(counts[i]),positives) && return
        levels=sort!(unique([counts[i] for i in positives]))
        cuts=NamedTuple[(;key...,minimum=first(levels),positive=true),
            (;key...,minimum=last(levels)+1,positive=false)]
        # An interior rival cannot be excluded by a single monotone cut.
        # Only consider gaps bounded on both sides by observed positives.
        for i in 2:length(levels)
            a,b=levels[i-1]+1,levels[i]-1
            a<=b && push!(cuts,(;key...,minimum=a,maximum=b,positive=false))
        end
        for p in cuts
            any(i->!isnothing(counts[i]) && !context_accepts(counts[i],p),negatives) || continue
            push!(predicates,p)
            push!(columns,[isnothing(c) ? unknown_truth : context_accepts(c,p) ? proven : disproven for c in counts])
        end
    end
    for axis in 1:2
        add((;op=:click_offset,axis),[isnothing(r.click) || isnothing(r.origin) ? nothing :
            r.click[axis]-r.origin[axis] for r in readings])
    end
    for direction in 1:4
        values=[r.entries[direction] for r in readings]
        colors=sort!(unique([i-1 for row in values if !isnothing(row) for i in eachindex(row) if row[i]>0]))
        for pigment in colors
            add((;op=:entry_count,direction,member=pigment),
                [isnothing(row) ? nothing : row[pigment+1] for row in values])
        end
    end
    # Stop at the shortest distinguishing suffix per pair. Missing history
    # cannot be used to infer a negative observation.
    suffixes=Set{Tuple{Int,Int}}()
    pivot=history[findfirst(==(cases.ref),group)]
    for i in negatives
        other=history[i]
        for width in 1:min(length(pivot),length(other))
            v=pivot[end-width+1]
            u=other[end-width+1]
            v==u && continue
            push!(suffixes,(width,v),(width,u))
            break
        end
    end
    for (width,member) in sort!(collect(suffixes))
        add((;op=:command_count,width,member),[length(h)<width ? nothing :
            count(==(member),@view h[end-width+1:end]) for h in history])
    end
    edges(id)=peer_edges(orders.records[id*"/attribute"].value)
    if any(i->all(c->c[i]!=disproven,columns),negatives)
        peer=edges.(group)
        for axis in 1:2, upper in (false,true)
            add((;op=:peer_edge,axis,upper),[isnothing(e) ? nothing : e[axis][1+upper] for e in peer])
        end
    end
    rows=[Truth[c[i] for c in columns] for i in eachindex(group)]
    inversion=inverse_extent(rows,labels;bindings=group,max_work)
    alternatives=inversion.alternatives
    # A partial cover or an unknown input is never promoted to a separator.
    used=inversion.status=="covered" ? sort!(unique!(Int[j for a in alternatives for j in a.selected])) : Int[]
    ranks=Dict{String,Int}()
    answers=Vector{Int}[]
    tested=copy(group)
    if !isempty(used)
        for id in sort!(setdiff(ids,group))
            # Revoked observations remain in recall but cannot supply their
            # old history or frame through the explanatory context.
            order_finite(orders.records[id*"/time"].value) || continue
            push!(tested,id)
            push!(readings,context_reading(index.entries[id]))
            push!(history,index.entries[id].sample.previous_actions)
        end
        use_peers=any(j->predicates[j].op==:peer_edge,used)
        score=Vector{Int}(undef,length(predicates))
        for (id,r,h) in zip(tested,readings,history)
            peer=use_peers ? edges(id) : nothing
            for j in used
                score[j]=context_predicate_rank(predicates[j],r,h,peer)
            end
            # Conjunction within each separator, unanimity across separators.
            # Keep all distinct answers including contradiction plus unknown.
            votes=sort!(unique!([maximum(j->score[j],a.selected;init=0) for a in alternatives]))
            push!(answers,votes)
            ranks[id]=consensus_rank(votes)
        end
    end
    return (;version=2,group,tested,readings,predicates,status=inversion.status,alternatives,used,ranks,answers,
        inversion.work,inversion.witness)
end

# Ranking hints only. Disagreement, missing input and no separator are
# neutral. Neither a majority nor enumeration order can break the tie.
consensus_rank(votes)=isempty(votes) || !allequal(votes) ? 1 : first(votes)

function context_rank(predicates,r,history,peer=nothing)
    return maximum(p->context_predicate_rank(p,r,history,peer),predicates;init=0)
end

function context_predicate_rank(p,r,history,peer)
    value=if p.op==:click_offset
        isnothing(r.click) || isnothing(r.origin) ? nothing : r.click[p.axis]-r.origin[p.axis]
    elseif p.op==:peer_edge
        isnothing(peer) ? nothing : peer[p.axis][1+p.upper]
    elseif p.op==:entry_count
        entry=r.entries[p.direction]
        isnothing(entry) ? nothing : entry[p.member+1]
    elseif p.op==:command_count
        length(history)<p.width ? nothing : count(==(p.member),@view history[end-p.width+1:end])
    else
        throw(ArgumentError("Unknown contextual comparison"))
    end
    return isnothing(value) ? 1 : context_accepts(value,p) ? 0 : 2
end
