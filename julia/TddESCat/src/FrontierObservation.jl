# When the entering frontier violates the background assumption, an
# unchanged versus displaced footprint can still be tested. Neither
# answer settles the uncovered background or certifies object identity.
function frontier_observation(rule,view)
    geometry=role_geometry(rule,view)
    isnothing(geometry) && return nothing
    (;source,roles)=geometry
    classes=Set((r.color,r.area) for r in roles)
    pixels=translation_pixels(roles,translation_catalog(view.groups,classes))
    isnothing(pixels) && return nothing
    delta=(source.dx,source.dy)
    contact=NTuple{3,Int}[]
    for p in keys(pixels)
        next=p.+delta
        haskey(pixels,next) && continue
        old=screen_color(view.frame,next)
        isnothing(old) && return nothing
        old==source.fill_color || push!(contact,(next...,Int(old)))
    end
    isempty(contact) && return nothing
    support=sort!([(x,y,v) for ((x,y),v) in pixels])
    target=[(x+source.dx,y+source.dy,v) for (x,y,v) in support]
    visible_support(view.frame,target) && return nothing
    return (;source=support,target,contact=sort!(contact))
end

function frontier_observation!(batch,binding,prior,memory,obs,groups)
    id=binding.action["id"]
    trigger=(batch.level,id,primitive_profile(id))
    view=nothing
    for key in get(memory.triggers,trigger,())
        c=memory.candidates[key]
        c.rule isa JointSupportTransform && !c.restricted && c.phase==0 &&
            !haskey(memory.derivations,key) && length(c.witnesses)>=2 || continue
        head=first(first(c.rule.parts).selectors)
        head.kind=="group_translation" || continue
        isnothing(view) && (view=EndpointView(last(obs.frames),groups))
        reading=frontier_observation(c.rule,view)
        isnothing(reading) && continue
        priorevent,source_event=c.witnesses[1:2]
        priorevent==source_event && continue
        proof=(;key,trigger,syntax=support_syntax(c.rule),priorevent,source_event,reading.contact)
        probe=(;kind="support",reading.source,reading.target,frontier=proof)
        ref=response_digest((;batch.before,binding.action,probe))
        reader=(;id=ref,binding.action,probe)
        proposed=merge(binding,(readers=[ref],reads=sort!(union(binding.reads,[priorevent,source_event]))))
        query_trial_key(batch.context,proposed,Dict(ref=>reader)) in prior.tested && continue
        batch.readers[ref]=reader
        return proposed
    end
    return binding
end
