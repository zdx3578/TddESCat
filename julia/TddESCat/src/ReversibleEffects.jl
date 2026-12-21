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
