include("ClickGrid.jl")

const CLICK_BINDING_CLASSES = (:object, :background, :ambiguous, :unread)

function click_binding_view(regions,enclosure=enclosure_pairs(regions.groups))
    height,width=size(regions.owner)
    roots=[minimum(y*width+x for (x,y,_) in support) for support in regions.groups]
    parent_labels=[Int[] for _ in regions.groups]
    label(pixel)=regions.owner[pixel[2]+1,pixel[1]+1]
    for pair in enclosure
        push!(parent_labels[label(first(pair.target))],label(first(pair.signal)))
    end
    corners=(regions.owner[1,1],regions.owner[1,width],regions.owner[height,1],regions.owner[height,width])
    background=allequal(corners) ? first(corners) : 0
    kinds=map(eachindex(roots)) do i
        i==background && return :background
        return isempty(parent_labels[i]) && regions.exterior[i]==0 ? :object : :ambiguous
    end
    alternatives=[sort!(unique!(roots[labels])) for labels in parent_labels]
    return (;regions,roots,kinds,alternatives,extent=(height,width))
end

function click_binding_class(view,point)
    x,y=point
    return checkbounds(Bool,view.regions.owner,y+1,x+1) ?
        view.kinds[view.regions.owner[y+1,x+1]] : :unread
end

function click_binding_site(view,point)
    kind=click_binding_class(view,point)
    kind==:unread && return (;point,kind,component=nothing,alternatives=Int[])
    x,y=point
    i=view.regions.owner[y+1,x+1]
    support=view.regions.groups[i]
    origin=anchor(support)
    component=(;root=view.roots[i],origin,cells=length(support),template=semantic_hash(shape_template(support)),
        relative=point .- origin,pigment=last(first(support)))
    return (;point,kind,component,alternatives=view.alternatives[i])
end

function rebound_click_matches(row,obs)
    action=row.effects.action
    action["id"]==6 || return true
    original=get(something(row.binding,(;)),:click_target,nothing)
    point=(action["x"],action["y"])
    !isnothing(original) && original.kind==:object && original.point==point || return false
    current=click_binding_site(click_binding_view(frame_regions(last(obs.frames))),point)
    return current.kind==:object && original.component.template==current.component.template &&
        original.component.relative==current.component.relative && original.component.pigment==current.component.pigment
end

function frozen_click_domain(obs,view,before,action,previous;candidates=nothing)
    6 in obs.available_actions || return nothing
    area=prod(view.extent)
    rows=map(sortperm(view.roots)) do i
        (view.roots[i],string(view.kinds[i]),length(view.regions.groups[i]),view.alternatives[i])
    end
    counts=NamedTuple{CLICK_BINDING_CLASSES}((
        (sum((r[3] for r in rows if r[2]==string(kind));init=0) for kind in CLICK_BINDING_CLASSES[1:3])...,4096-area))
    visited=isnothing(previous) ? nothing : begin
        seen=Set(r.key[2:3] for r in previous if r.key[1]==6)
        classified=click_binding_class.(Ref(view),collect(seen))
        NamedTuple{CLICK_BINDING_CLASSES}(Tuple(count(==(kind),classified) for kind in CLICK_BINDING_CLASSES))
    end
    selected=if action["id"]==6
        point=(action["x"],action["y"])
        all(coord,point) || error("Click evidence requires a legal protocol coordinate")
        click_binding_site(view,point)
    end
    domain=(;before,context=relation_context(obs),view.extent,partition=semantic_hash(rows),counts,visited,selected)
    isnothing(candidates) && return domain
    return merge(domain,(grid_to_screen=frozen_click_grid(view,before,action,candidates),))
end

function settle_click_binding(domain,before,after,boundary;before_regions,after_regions)
    before.event["event_id"]==domain.before==after.event["before_ref"] &&
        before_regions.event==domain.before && after_regions.event==after.event["event_id"] &&
        domain.context==relation_context(before.observation) &&
        domain.extent==boundary.before_size || error("Click evidence changed its original public frame")
    action=after.observation.action
    point=(action["x"],action["y"])
    selected=domain.selected
    after.event["action"]==action && action["id"]==6 && selected.point==point ||
        error("Click evidence changed its original public coordinate")
    x,y=point
    old_regions=last(before_regions.frames)
    hasproperty(domain,:grid_to_screen) && verify_click_grid_hit(domain,old_regions)
    present=checkbounds(Bool,old_regions.owner,y+1,x+1)
    present==!isnothing(selected.component) || error("Click evidence changed the visible extent of its input")
    old=present ? old_regions.groups[old_regions.owner[y+1,x+1]] : nothing
    if present
        selected.component.pigment==last(first(old)) && selected.component.origin==anchor(old) &&
            selected.component.template==semantic_hash(shape_template(old)) ||
            error("Click evidence changed its original component")
    end
    phases=map(eachindex(after_regions.frames)) do index
        window=query_window(boundary,:indexed,index-1;global_extent=true)
        if !window.readable || isnothing(old)
            reason=window.readable ? :missing_public_input : window.reason
            return (;phase=window.index,reason,pigment=nothing,pixel=:unread,component=:unread)
        end
        regions=after_regions.frames[index]
        support=regions.groups[regions.owner[y+1,x+1]]
        pigment=last(first(support))
        pixel=pigment==selected.component.pigment ? :held : :changed
        component=support==old ? :held : :changed
        return (;phase=window.index,window.reason,pigment,pixel,component)
    end
    return (;event=after.event["event_id"],domain.before,domain.partition,selected,phases)
end
