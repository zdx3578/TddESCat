# A common, independently observable origin can survive a change of scale
# and pigment. Infer ray directions from the roles, never from action ids.
# Only contiguous, equally long, non-branching members can use this map.
function radial_layout(term)
    cores=filter(r->r.area==1,term.roles)
    length(cores)==1 || return nothing
    core=only(cores)
    length(core.offsets)==1 && core.template==semantic_hash([(0,0,core.color)]) || return nothing
    pivot=only(core.offsets)
    members=filter(r->r.area>1,term.roles)
    isempty(members) && return nothing
    width=first(members).area
    color=first(members).color
    all(r->r.area==width && r.color==color,members) && width<=64 && color!=core.color || return nothing
    directions=Pixel[]
    for r in members, offset in r.offsets
        (u,v)=offset.-pivot
        iszero(u) ⊻ iszero(v) || return nothing
        step=(sign(u),sign(v))
        (u,v)==(step.*(u+v>0 ? 1 : width)) || return nothing
        prototype=[(i*abs(step[1]),i*abs(step[2]),color) for i in 0:width-1]
        semantic_hash(prototype)==r.template || return nothing
        push!(directions,step)
    end
    length(directions)>1 && allunique(directions) || return nothing
    return (;core=core.color,directions=sort!(directions),width,color)
end

function role_geometry(rule,view)
    rule isa JointSupportTransform && !isempty(rule.parts) || return nothing
    first_part=first(rule.parts)
    length(first_part.selectors)==1 || return nothing
    source=only(first_part.selectors)
    source.kind=="group_translation" && translation_contract(rule,source) || return nothing
    layout=radial_layout(source)
    isnothing(layout) && return nothing
    cores=filter(g->length(g)==1 && first(g)[3]==layout.core,view.groups)
    length(cores)==1 || return nothing
    pivot=anchor(only(cores))
    neighbors=Set(pivot.+d for d in layout.directions)
    table=Dict{String,Vector{MotionShape}}()
    for group in view.groups
        if group!==only(cores) && !any(c->(c[1],c[2]) in neighbors,group)
            continue
        end
        push!(get!(Vector{MotionShape},table,semantic_hash(shape_template(group))),group)
    end
    sum(length,values(table))==length(neighbors)+1 || return nothing
    origin=anchor([anchor(g) for groups in values(table) for g in groups])
    roles=map(sort!(collect(keys(table)))) do id
        set=table[id]
        g=first(set)
        (;template=id,area=length(g),color=Int(first(g)[3]),offsets=sort!([anchor(k).-origin for k in set]))
    end
    target=radial_layout((;roles))
    !isnothing(target) && target.core==layout.core && target.directions==layout.directions &&
        target.color!=source.fill_color || return nothing
    return (;source,layout,target,roles,table)
end

function translated_role_candidate(rule,view)
    geometry=role_geometry(rule,view)
    isnothing(geometry) && return nothing
    (;source,layout,target,roles,table)=geometry
    roles==source.roles && return nothing
    delta=(source.dx,source.dy)
    result=translation_masks(view,translation_pixels(roles,table),delta)
    !isnothing(result) && result.fill_color==source.fill_color || return nothing
    writes=sort!(collect(keys(result.masks)))
    parts=map(writes) do pair
        term=merge(source,(;roles,writes,pair))
        SupportTransform(pair...,[term],translation_operation(term,pair[2]),false)
    end
    learned=JointSupportTransform(parts)
    any(isnothing,endpoint_input(learned,view,(0,0))) && return nothing
    mapping=(;kind="radial_layout",layout,target)
    return (;rule=learned,binding=(mapping,semantic_hash(support_syntax(learned))))
end
