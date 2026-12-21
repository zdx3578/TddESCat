# Consecutive, different commands can reveal an inverse even when their
# support has no rectangular decomposition. Keep only exact inverse writes.
# The remaining pixels must independently belong to a modelled strip.
function inverse_writes(r)
    return get!(r.inferred,:inverse_writes) do
        Set((x,y,b,a) for (x,y,a,b) in r.edits)
    end::Set{ResponseWrite}
end

function reversible_residual(r,body,faces)
    residual=[e for e in r.edits if e ∉ body]
    length(residual)+length(body)==length(r.edits) || return false
    isempty(residual) && return true
    measured=slot_tick(r,residual)
    return !ismissing(measured) && measured.face in faces
end

function intact_patch(frame,body)
    return all(frame[y+1,x+1]==ink for (x,y,ink,_) in body)
end

function reversible_response!(parts,rows,frame,command)
    length(rows)>=2 && all(p->p.kind in ("clock","strip"),parts) || return nothing
    faces=Set(response_face(p.box,p.edge) for p in parts)
    proposal=nothing
    for i in 2:length(rows)
        a,b=rows[i-1],rows[i]
        command in (a.command,b.command) && a.command!=b.command || continue
        (isempty(a.edits) || isempty(b.edits)) && continue
        source,undo=command==a.command ? (a,b) : (b,a)
        reverse=inverse_writes(undo)
        writes=filter(in(reverse),source.edits)
        (isempty(writes) || !intact_patch(frame,writes)) && continue
        body=Set(writes)
        inverse=Set((x,y,v,u) for (x,y,u,v) in writes)
        reversible_residual(source,body,faces) && reversible_residual(undo,inverse,faces) || continue
        # Different supported answers on this preimage remain undecided.
        if !isnothing(proposal)
            proposal.writes==writes || return nothing
            continue
        end
        any(parts) do p
            x,y,w,h,_=p.box
            any(e->x<=e[1]<x+w && y<=e[2]<y+h,writes)
        end && continue
        proposal=(;writes,body,inverse,opposite=undo.command,source=source.event_id,undo=undo.event_id)
    end
    isnothing(proposal) && return nothing
    (;writes,body,inverse,opposite,source,undo)=proposal
    sites=Set(w[1:2] for w in writes)
    scope=String[]
    for r in rows
        r.command in (command,opposite) || continue
        effect=r.command==command ? body : inverse
        if intact_patch(r.before,effect)
            reversible_residual(r,effect,faces) || return nothing
        elseif all(w->w[1:2] ∉ sites,r.edits)
            # A disjoint response to either command can mean the
            # selection moved. The old pixels alone no longer bind it.
            reversible_residual(r,(),faces) || return nothing
        end
        push!(scope,r.event_id)
    end
    push!(parts,(;kind="reversible",mode="replace",writes,opposite,source,undo))
    return scope
end

# A selector can move away and return while the payload at its former
# location remains intact. Split the command history only on masks which
# themselves moved in both directions under other commands.
function selector_returns(rows,command,opposite)
    shifts=Dict{Any,String}()
    found=NamedTuple[]
    seen=Set()
    for r in rows
        (r.command in (command,opposite) || isempty(r.edits)) && continue
        for rule in get!(() -> rigid_sources(r.before,r.after,r.edits),r.inferred,:rigid)
            pose=first(rule.poses)
            rule.target==pose || continue
            key=(rule.background,pose)
            key in seen && continue
            outbound=get(shifts,(key,.-rule.shift),nothing)
            if !isnothing(outbound)
                push!(found,(;rule,outbound,back=r.event_id))
                push!(seen,key)
            end
            get!(shifts,(key,rule.shift),r.event_id)
        end
    end
    return found
end

function selector_patch(rows,frame,command,opposite,faces,mark,index)
    (;rule,outbound,back)=mark
    pose=first(rule.poses)
    bind(f,s)=rigid_bind(f,s,rule)
    active=bind(frame,response_index!(index,frame))
    (isnothing(active) || active.pose!=pose) && return nothing
    w=maximum(first,pose)+1
    h=maximum(c->c[2],pose)+1
    cells=Set(c[1:2] for c in pose)
    function inside(origin,edit)
        point=edit[1:2].-origin
        return 0<=point[1]<w && 0<=point[2]<h && point ∉ cells
    end
    # A round trip establishes the command pairing. Keep the latest edit
    # separately at each selected site, including counterexamples.
    last_at=Dict{Pixel,NamedTuple}()
    pair=direct=nothing
    for r in rows
        if r.command ∉ (command,opposite)
            any(e->inside(active.origin,e),r.edits) && return nothing
            continue
        end
        site=bind(r.before,r.left)
        (isnothing(site) || site.pose!=pose || bind(r.after,r.right)!=site) && return nothing
        body=filter(e->inside(site.origin,e),r.edits)
        (isempty(body) || !reversible_residual(r,Set(body),faces)) && return nothing
        # Even a clean return elsewhere cannot overrule a paid answer
        # to this command at the very same local preimage.
        if site.origin==active.origin && r.command==command
            x,y=site.origin
            if view(r.before,y+1:y+h,x+1:x+w)==view(frame,y+1:y+h,x+1:x+w)
                (isnothing(direct) || direct==body) || return nothing
                direct=body
            end
        end
        prior=get(last_at,site.origin,nothing)
        if !isnothing(prior) && prior.command!=r.command
            prior.inverse==body || return nothing
            if isnothing(pair)
                pair=command==prior.command ? (prior.event,r.event_id) : (r.event_id,prior.event)
            end
        end
        inverse=ResponseWrite[(x,y,b,a) for (x,y,a,b) in body]
        last_at[site.origin]=(;r.command,inverse,event=r.event_id)
    end
    (isnothing(pair) || length(last_at)<2) && return nothing
    recent=get(last_at,active.origin,nothing)
    (isnothing(recent) || recent.command!=opposite || !intact_patch(frame,recent.inverse)) && return nothing
    (isnothing(direct) || direct==recent.inverse) || return nothing
    binding=(;active.origin,pose,rule.background,outbound,back,writer=recent.event)
    return (;kind="reversible",mode="replace",writes=recent.inverse,opposite,source=pair[1],undo=pair[2],binding)
end

function selected_inverse!(parts,rows,frame,command,index)
    length(rows)>=5 && all(p->p.kind in ("clock","strip"),parts) || return nothing
    faces=Set(response_face(p.box,p.edge) for p in parts)
    tried=Set{PublicActionKey}()
    candidate=nothing
    for i in 2:length(rows)
        a,b=rows[i-1],rows[i]
        a.command!=b.command && command in (a.command,b.command) || continue
        opposite=command==a.command ? b.command : a.command
        opposite in tried && continue
        patch=filter(in(inverse_writes(b)),a.edits)
        isempty(patch) && continue
        reversible_residual(a,Set(patch),faces) &&
            reversible_residual(b,Set((x,y,v,u) for (x,y,u,v) in patch),faces) || continue
        push!(tried,opposite)
        for mark in selector_returns(rows,command,opposite)
            plan=selector_patch(rows,frame,command,opposite,faces,mark,index)
            isnothing(plan) && continue
            any(parts) do p
                x,y,w,h,_=p.box
                any(e->x<=e[1]<x+w && y<=e[2]<y+h,plan.writes)
            end && continue
            isnothing(candidate) || return nothing
            candidate=plan
        end
    end
    isnothing(candidate) && return nothing
    push!(parts,candidate)
    return [r.event_id for r in rows]
end
