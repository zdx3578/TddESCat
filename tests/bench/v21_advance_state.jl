# Conditional binding is a short-lived cursor. Reuse only prefix evidence,
# and only for readers that can check their precondition on the new pixels.
mutable struct ConditionalBindings
    anchor::Effects.RebindMemory
    attached::Bool
    notes::Vector{String}
end

state_note(cursor::ConditionalBindings)=join(cursor.notes,'|')

function private_fields(t::T;updated...) where T
    fields=map(k->get(updated,k,getfield(t,k)),fieldnames(T))
    T(fields...)
end

function state_cursor(memory,state,branch,frame)
    source=state.rebindings
    m=branch.rebindings
    m!==source || error("shared binding cursor")
    cursor=ConditionalBindings(source,!isempty(source.records) && source.observed==frame,String[])
    cursor.attached || return cursor
    # Deep-copy only the state the continuation can change. All empirical
    # rows, laws, exclusions, counts and graph edges remain read-only.
    m.shift=nothing
    m.observed=frame
    m.covered=copy(source.covered)
    m.transport=private_fields(source.transport;under=copy(source.transport.under))
    m.convergence=private_fields(source.convergence;active=copy(source.convergence.active))
    !isnothing(source.layer) && (m.layer=private_fields(source.layer;scene=copy(source.layer.scene)))
    !isnothing(source.link) && (m.link=private_fields(source.link))
    if !isnothing(source.facing)
        overlay=private_fields(source.facing.overlay;active=nothing)
        m.facing=private_fields(source.facing;overlay)
    end
    cursor
end

function conditional_plate!(bank,prior,image,command)
    layer=bank.layer
    isnothing(layer) && return :absent
    old=Effects.rebind_surface(layer,layer.parts,layer.active)
    if !Effects.rebind_fits_surface(prior,old) || haskey(layer.disputed,(command,layer.active))
        bank.layer=nothing
        return :detached
    end
    plan=Effects.rebind_future_pose(layer,command,old)
    if isnothing(plan)
        rows=@view bank.records[end-length(layer.receipts)+1:end]
        plan=Effects.rebound_select(layer,bank.roles,prior,command,rows)
    end
    if !isnothing(plan)
        terrain=get(plan,:terrain,layer.scene)
        current=Effects.rebind_surface(layer,plan.parts,plan.active;scene=terrain)
        if Effects.rebind_surface_matches(layer,old,current,image)
            layer.scene=terrain
            layer.parts=plan.parts
            layer.active=plan.active
            for i in CartesianIndices(image)
                prior[i]==image[i] && continue
                p=(i[2]-1,i[1]-1)
                if !haskey(old.paint,p) && !haskey(current.paint,p)
                    layer.scene[i]=image[i]
                end
            end
            return plan.kind
        end
    end
    # Retain a visible stationary support only if all its members are known
    # and none of the proposed pose readings contradict it.
    if isnothing(plan) && isempty(old.uncertain) && !isempty(old.paint) &&
            Effects.rebind_fits_surface(image,old)
        return :held
    end
    bank.layer=nothing
    :unresolved
end

function conditional_link!(bank,frame,image,command)
    link=bank.link
    isnothing(link) && return :absent
    ctx=Effects.rebind_link_context(link,frame,true,bank.roles)
    link.pose=nothing
    (isnothing(ctx) || first(command)!=6) && return :detached
    pose,mode=Effects.rebind_click_pose(link,ctx.pose,command)
    any(r->r.pose==ctx.pose && r.action==command,link.conflict) && return :refuted
    any(r->r.effect==mode,link.support) || return :unknown
    next=Effects.rebind_draw(link,pose)
    Effects.rebind_explains(link,ctx.old,next,image) || return :unresolved
    link.pose=pose
    mode
end

# An observed postcondition may represent the current pose. Keep that case
# as the representative for the contact reader. Its other examples are a set,
# so no empirical input, output or witness is inserted, removed or changed.
function contact_binding(source,image)
    (isnothing(source) || isempty(source.samples)) && return nothing,"-"
    now=Effects.contact_read(image,source.shape)
    isnothing(now) && return nothing,"unread"
    samples=source.samples
    index=findlast(samples) do sample
        prior=sample.after
        prior.active==now.active && prior.edge==now.edge && prior.others==now.others
    end
    isnothing(index) && return nothing,"unseen"
    representative=samples[index]
    if index==lastindex(samples)
        return source,representative.row.event
    end
    choices=copy(samples)
    choices[index],choices[end]=choices[end],choices[index]
    private_fields(source;samples=choices),representative.row.event
end

# A branch may project the marker to a valid position that has never
# supplied a local reading. In that case there is no observed domain
# over which patch_rewrite could rank the change of basis.
function conditional_patch(source,image)
    isnothing(source) && return nothing,"absent"
    now=Effects.patch_origin(image,source.marker)
    if isnothing(now) || now.mask!=source.mask
        return nothing,"unaligned"
    end
    for r in Iterators.reverse(source.history)
        if now.origin==r.source || now.origin==r.target
            return source,string("known,",Int(source.marker),",",r.event)
        end
    end
    support=join((r.event for r in source.history),':')
    nothing,string("unseen,",Int(source.marker),",",support)
end

function conditional_motion!(m,prior,image,command)
    data=m.convergence
    # Advance only the applicability bit. No sign or role can be invented
    # from a projected change, even if it satisfies the applicability test.
    if size(image)==size(data.reference)
        h,w=size(prior)
        for p in data.sites
            i,j=rem(p-1,h)+1,div(p-1,h)+1
            prior[i,j]!=image[i,j] || continue
            if (i>1 && prior[i-1,j]!=image[i-1,j] || i<h && prior[i+1,j]!=image[i+1,j] ||
                j>1 && prior[i,j-1]!=image[i,j-1] || j<w && prior[i,j+1]!=image[i,j+1])
                fill!(data.active,true)
                break
            end
        end
    end
    data.active[first(command)]=false
    retains(p)=image[first(p)[2]+1,first(p)[1]+1]==first(last(p))
    filter!(retains,m.covered)
    filter!(retains,m.transport.under)
end

function state_step!(cursor::ConditionalBindings,history,branch,prior,result,payload)
    command=history.previous.command
    m=branch.rebindings
    source=cursor.anchor
    notes=empty!(cursor.notes)
    if !cursor.attached
        push!(notes,"detached")
        return
    end
    first(command) in 1:6 && prior==m.observed && size(prior)==size(result) ||
        error("unbound projected input")
    slot=conditional_plate!(m,prior,result,command)
    link=conditional_link!(m,prior,result,command)
    conditional_motion!(m,prior,result,command)
    m.contacts,witness=contact_binding(source.contacts,result)
    m.patch,patch=conditional_patch(source.patch,result)
    if !isnothing(m.route)
        visits=m.route.visits
        if isempty(visits) || Effects.route_position(m.route,result)!=last(visits).stop
            m.route=nothing
        end
    end
    # Trajectory readers also require the path since the last return.
    # Once the trajectory changes, an old current path cannot be reused.
    if !isnothing(m.track)
        t=m.track
        current=Effects.track_positions(t.basis,result)
        if isempty(t.history) || isnothing(current) || current.active!=last(t.history).after.active ||
                current.copies!=last(t.history).after.copies
            m.track=nothing
        end
    end
    # observed and roles are used as a frame cache by rebind_predict. The
    # private binding cache is not an observation archive or a new example.
    m.observed=result
    m.roles=prior==result ? m.roles : Effects.rebind_roles(Effects.rebind_bodies(result))
    m.records===source.records && m.index===source.index && m.serial==source.serial ||
        error("projected evidence was admitted")
    push!(notes,string(slot),string(link),witness,string(Int(!isnothing(m.route))),
          string(Int(!isnothing(m.track))),string(length(m.covered)),string(length(m.transport.under)),patch)
    nothing
end
