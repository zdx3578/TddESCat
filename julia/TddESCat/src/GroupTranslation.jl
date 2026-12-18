# Infer a relation on whole sets of same-form components. Even an exact
# translated set does not identify a particular moving object.
function translation_catalog(groups,classes)
    table=Dict{String,Vector{MotionShape}}()
    for group in groups
        (Int(first(group)[3]),length(group)) in classes || continue
        key=semantic_hash(shape_template(group))
        push!(get!(Vector{MotionShape},table,key),group)
    end
    return table
end

function translation_pixels(roles,table)
    all(r->length(get(table,r.template,()))==length(r.offsets),roles) || return nothing
    pixels=Dict{Pixel,Int}()
    origin=anchor(anchor(g) for r in roles for g in table[r.template])
    for r in roles
        groups=table[r.template]
        sort!([anchor(g).-origin for g in groups])==r.offsets || return nothing
        for g in groups
            length(g)==r.area && first(g)[3]==r.color || return nothing
            for (x,y,c) in g
                pixels[(x,y)]=c
            end
        end
    end
    return pixels
end

# The fill is an observable predecessor value on the entire entering
# frontier. Other backgrounds, partial occlusion, clipping and a missing
# member leave every output unknown. Overlap is read from the old frame.
function translation_masks(view,pixels,delta)
    isnothing(pixels) && return nothing
    incoming=Dict(p.+delta=>c for (p,c) in pixels)
    fill_color=nothing
    masks=Dict{Pixel,Set{Pixel}}()
    for (p,c) in incoming
        old=screen_color(view.frame,p)
        isnothing(old) && return nothing
        if !haskey(pixels,p)
            !isnothing(fill_color) && old!=fill_color && return nothing
            fill_color=Int(old)
        end
        push!(get!(Set{Pixel},masks,(old,c)),p)
    end
    isnothing(fill_color) && return nothing
    for (p,old) in pixels
        haskey(incoming,p) && continue
        push!(get!(Set{Pixel},masks,(old,fill_color)),p)
    end
    return (;fill_color,masks)
end

translation_operation(term,new)=new==term.fill_color ? ("constant",0,0) : ("copy",-term.dx,-term.dy)
function translation_atom(view,rule,term)
    pair=(rule.input_color,rule.query_color)
    term.pair==pair && pair in term.writes && length(rule.selectors)==1 && !rule.total &&
        rule.operation==translation_operation(term,pair[2]) || throw(ArgumentError("Invalid translation read"))
    classes=Set((r.color,r.area) for r in term.roles)
    pixels=translation_pixels(term.roles,translation_catalog(view.groups,classes))
    result=translation_masks(view,pixels,(term.dx,term.dy))
    ok=!isnothing(result) && result.fill_color==term.fill_color &&
        sort!(collect(keys(result.masks)))==term.writes
    for key in term.writes
        selector=merge(term,(pair=key,))
        view.support_masks[(key[1],selector,nothing)]=ok ? result.masks[key] : Set{Pixel}()
    end
    return view.support_masks[(pair[1],term,nothing)]
end

function translation_contract(rule,term)
    length(rule.parts)==length(term.writes) || return false
    return all(zip(rule.parts,term.writes)) do (p,key)
        (p.input_color,p.query_color)==key && !p.total && p.operation==translation_operation(term,key[2]) &&
            length(p.selectors)==1 && only(p.selectors)==merge(term,(pair=key,))
    end
end

function synthesize_group_translations!(compositions,before,after,pending)
    isempty(pending) && return
    # Ask first whether any residual pigment could belong to repeated
    # components. Index only size classes present on both frames.
    gained=Set(Int(after.frame[y+1,x+1]) for (x,y) in pending)
    lost=Set(Int(before.frame[y+1,x+1]) for (x,y) in pending)
    colors=union(gained,lost)
    sizes(view)=Set((Int(first(g)[3]),length(g)) for g in view.groups)
    classes=intersect(sizes(before),sizes(after))
    counts=Dict{Pixel,Int}()
    for g in before.groups
        k=(Int(first(g)[3]),length(g))
        k in classes && (counts[k]=get(counts,k,0)+1)
    end
    any(k->k[1] in colors && counts[k]>1,keys(counts)) || return
    left=translation_catalog(before.groups,classes)
    right=translation_catalog(after.groups,classes)
    moves=Dict{Pixel,Vector{String}}()
    for (id,old) in left
        new=get(right,id,())
        length(old)==length(new) || continue
        a=anchor.(old)
        b=Set(anchor.(new))
        delta=anchor(b).-anchor(a)
        delta!=(0,0) && all(p->(p.+delta) in b,a) || continue
        push!(get!(Vector{String},moves,delta),id)
    end
    for ((dx,dy),ids) in sort!(collect(moves);by=first)
        any(id->length(left[id])>1,ids) || continue
        origin=anchor([anchor(g) for id in ids for g in left[id]])
        roles=map(sort!(ids)) do id
            all=left[id]
            r=first(all)
            (;template=id,area=length(r),color=Int(first(r)[3]),offsets=sort!([anchor(g).-origin for g in all]))
        end
        pixels=translation_pixels(roles,left)
        result=translation_masks(before,pixels,(dx,dy))
        isnothing(result) && continue
        (;fill_color,masks)=result
        any(r->r.color==fill_color,roles) && continue
        writes=sort!(collect(keys(masks)))
        any(k->!isdisjoint(masks[k],pending),writes) || continue
        all(k->all(p->screen_color(after.frame,p)==k[2],masks[k]),writes) || continue
        parts=SupportTransform[]
        for pair in writes
            term=(;kind="group_translation",dx,dy,roles,fill_color,writes,pair)
            push!(parts,SupportTransform(pair...,[term],translation_operation(term,pair[2]),false))
        end
        rule=JointSupportTransform(parts)
        inputs=endpoint_input(rule,before,(0,0))
        any(isnothing,inputs) && continue
        claim=endpoint_expectation(rule,inputs,before,(0,0))
        endpoint_agreement(rule,claim,before,after).status==:established || continue
        push!(compositions,rule)
        for m in values(masks)
            setdiff!(pending,m)
        end
    end
end
