# A selected member can retain its marker while other members disappear
# beyond the observed support. Preserve its action on relative members
# across interruptions. Every pose must be read from the new segment.
struct MarkerBasis
    marker::Int
    ground::UInt8
    domain::BitMatrix
    forms::Vector{RebindPlate}
    moves::Dict{Command,RebindMotion}
    switches::Dict{Tuple{Command,Int},Int}
    clipped::Bool
    preferred::Dict{Tuple{Int,Int},Int}
    retained::Set{Tuple{Int,Int,Int,UInt8}}
    passive::Set{Tuple{Int,UInt8}}
    evidence::Vector{RebindPoseReceipt}
end

struct MarkerRejection
    event::String
    command::Command
    form::Vector{RebindCell}
end

struct RebindMarkers
    prior::Vector{MarkerBasis}
    rejected::Vector{MarkerRejection}
end

function marker_basis(layer)
    isnothing(layer) && return nothing
    layer.marker>=0 && layer.active>0 || return nothing
    isempty(layer.select) && return nothing
    all(p->first(p)==0,values(layer.motions)) || return nothing
    isempty(layer.disputed) || return nothing
    all(i->i>0,values(layer.select)) || return nothing
    all(r->first(r.action)!=6,layer.receipts) || return nothing
    shapes=RebindPlate[]
    for p in layer.parts
        length(p.on)==length(p.off)>1 || return nothing
        all(zip(p.on,p.off)) do (a,b)
            a[1:2]==b[1:2] && b[3]!=layer.marker &&
                (a[3]==b[3] || a[3]==layer.marker)
        end || return nothing
        any(t->t[3]==layer.marker,p.on) || return nothing
        any(q->q.on==p.on || q.off==p.off,shapes) && return nothing
        push!(shapes,RebindPlate(0,0,p.w,p.h,p.on,p.off))
    end
    retained=Set{Tuple{Int,Int,Int,UInt8}}()
    for (i,x,y,u,v,c) in keys(layer.retained)
        x==u && y==v && push!(retained,(i,x,y,c))
    end
    passive=Set{Tuple{Int,UInt8}}((i,c) for (i,dx,dy,c,kind,_) in layer.invariants
        if kind==:passive && dx==dy==0)
    MarkerBasis(layer.marker,layer.ground,layer.domain,shapes,copy(layer.motions),
        copy(layer.select),layer.translated_clip,copy(layer.preferred),retained,passive,copy(layer.receipts))
end

function marker_archive!(mem)
    basis=marker_basis(mem.layer)
    isnothing(basis) || isempty(basis.moves) || push!(mem.markers.prior,basis)
    nothing
end

function marker_bind(basis,layer,roles)
    basis.ground==layer.ground && layer.domain==basis.domain || return nothing
    layer.marker<0 || basis.marker==layer.marker || return nothing
    all(get(basis.moves,k,v)==v for (k,v) in layer.motions) || return nothing
    parts=copy(basis.forms)
    assigned=BitSet()
    indices=Int[]
    for p in layer.parts
        k=findfirst(b->p.on==b.on && (isempty(p.off) || b.off==p.off),basis.forms)
        (isnothing(k) || k in assigned) && return nothing
        push!(assigned,k)
        push!(indices,k)
        form=parts[k]
        parts[k]=RebindPlate(p.x,p.y,p.w,p.h,form.on,form.off)
    end
    for ((key,k),target) in layer.select
        k>0 && target>0 || return nothing
        get(basis.switches,(key,indices[k]),indices[target])==indices[target] || return nothing
    end
    scene=layer.scene
    for (i,p) in pairs(parts)
        i in assigned && continue
        present=[body for (body,_) in roles if body.form==p.off]
        length(present)==1 || return nothing
        b=only(present)
        parts[i]=RebindPlate(b.column,b.row,p.w,p.h,p.on,p.off)
        scene===layer.scene && (scene=copy(scene))
        for (x,y,_) in p.off
            scene[b.row+y+1,b.column+x+1]=basis.ground
        end
    end
    (;parts,active=indices[layer.active],scene)
end

function marker_valid(basis,x,y)
    checkbounds(Bool,basis.domain,y+1,x+1) && basis.domain[y+1,x+1]
end

# A recoverable marker is the boundary condition of this proposal. The
# shape itself is allowed to be partially visible only after a witnessed
# translation with missing members.
function marker_advance(basis,binding,command)
    (;active,parts)=binding
    if haskey(basis.moves,command)
        move=basis.moves[command]
        part=rebind_step(parts[active],move)
        clipped=false
        for (x,y,c) in part.on
            marker_valid(basis,part.x+x,part.y+y) && continue
            basis.clipped || return nothing
            clipped=true
        end
        if clipped && !any(t->t[3]==basis.marker &&
                marker_valid(basis,part.x+t[1],part.y+t[2]),part.on)
            return (;parts,active,kind=:blocked)
        end
        changed=copy(parts)
        changed[active]=part
        return (;parts=changed,active,kind=:motion)
    end
    target=get(basis.switches,(command,active),0)
    if target==0
        # Complete a switch only if there is a unique partner and this
        # control previously performed the reciprocal marker exchange.
        others=filter(!=(active),eachindex(parts))
        length(others)==1 || return nothing
        get(basis.switches,(command,only(others)),0)==active || return nothing
        target=only(others)
    end
    (;parts,active=target,kind=:select)
end

function marker_surface(basis,pose)
    out=Dict{RebindPoint,UInt8}()
    owners=Dict{RebindPoint,Int}()
    for (i,p) in pairs(pose.parts)
        i==pose.active && continue
        for (x,y,v) in p.off
            point=p.x+x,p.y+y
            marker_valid(basis,point...) || continue
            get(out,point,v)==v || return nothing
            out[point]=v
            owners[point]=i
        end
    end
    # The proposed action transports all visible members in one operation.
    # An observed collision can disprove this correspondence for the action.
    p=pose.parts[pose.active]
    for (x,y,v) in p.on
        point=p.x+x,p.y+y
        marker_valid(basis,point...) || continue
        if haskey(owners,point)
            other=owners[point]
            order=minmax(other,pose.active)
            get(basis.preferred,order,pose.active)==other && continue
        end
        out[point]=v
    end
    out
end

function marker_propose(mem,frame,command,roles;trace=nothing)
    layer=mem.layer
    (isnothing(layer) || first(command)==6 || layer.active==0) && return nothing
    isempty(layer.disputed) || return nothing
    isempty(mem.markers.prior) && (layer.marker<0 || isempty(layer.select)) && return nothing
    old=rebind_surface(layer,layer.parts,layer.active)
    rebind_fits_surface(frame,old) || return nothing
    standard=rebind_future_pose(layer,command,old)
    if !isnothing(standard)
        new=rebind_surface(layer,standard.parts,standard.active)
        !isnothing(new) && isempty(old.uncertain) && isempty(new.uncertain) && return nothing
    end
    basis=marker_basis(layer)
    evidence=copy(layer.receipts)
    choices=copy(mem.markers.prior)
    isnothing(basis) || push!(choices,basis)
    result=nothing
    scope=Set{RebindPoint}()
    stable=Set{RebindPoint}()
    for description in choices
        binding=marker_bind(description,layer,roles)
        isnothing(binding) && continue
        next=marker_advance(description,binding,command)
        isnothing(next) && continue
        prior=marker_surface(description,binding)
        isnothing(prior) && continue
        all(frame[y+1,x+1]==v for ((x,y),v) in prior) || continue
        target=marker_surface(description,next)
        isnothing(target) && continue
        for (x,y) in keys(prior)
            get!(target,(x,y),binding.scene[y+1,x+1])
        end
        if !isnothing(result) && result!=target
            rebind_note!(trace,:marker,:ambiguous,mem.records;support=evidence,conflict=description.evidence)
            return nothing
        end
        append!(evidence,description.evidence)
        # Keep the scope of a veto inside occupied or reachable members.
        # Translation of an observed stationary role is independent of
        # the previous physical position of that role.
        for (i,p) in pairs(binding.parts)
            current=i==binding.active ? p.on : p.off
            for (x,y,c) in current
                point=p.x+x,p.y+y
                push!(scope,point)
                if get(prior,point,nothing)==c==get(target,point,nothing) &&
                        ((i,x,y,c) in description.retained || (i,c) in description.passive)
                    push!(stable,point)
                end
                for (_,dx,dy) in values(description.moves)
                    push!(scope,(point[1]+dx,point[2]+dy))
                end
            end
        end
        result=target
    end
    isnothing(result) ? nothing : (;target=result,evidence,scope,stable)
end

function marker_rejection(mem,command)
    form=mem.layer.parts[mem.layer.active].on
    findfirst(r->r.command==command && r.form==form,mem.markers.rejected)
end

# Apply the same check on learning-only replays and after withdrawal.
function marker_check!(mem,frame,command,roles,after,event)
    proposal=marker_propose(mem,frame,command,roles)
    isnothing(proposal) && return
    isnothing(marker_rejection(mem,command)) || return
    violated=any(after[y+1,x+1]!=v for ((x,y),v) in proposal.target)
    layer=mem.layer
    for (x,y) in proposal.scope
        marker_valid(layer,x,y) && !haskey(proposal.target,(x,y)) || continue
        frame[y+1,x+1]==layer.scene[y+1,x+1] || continue
        violated|=after[y+1,x+1]!=frame[y+1,x+1]
    end
    if violated
        form=mem.layer.parts[mem.layer.active].on
        push!(mem.markers.rejected,MarkerRejection(event,command,form))
    end
    nothing
end

function marker_predict!(taken,mem,frame,command,roles,trace,held,requested,clock)
    proposal=marker_propose(mem,frame,command,roles;trace)
    isnothing(proposal) && return
    dst=proposal.target
    k=marker_rejection(mem,command)
    if !isnothing(k)
        rebind_note!(trace,:marker,:counterexample,mem.records;
            support=proposal.evidence,conflict=(mem.markers.rejected[k],))
        return
    end
    targets=Set{RebindPoint}(e[1:2] for e in requested)
    # A previous shift can lead to an independent restoration proposal
    # later in the same arbitration. Test those members now even when
    # the initial prediction asked only about the newly selected role.
    if !isnothing(mem.shift)
        for e in mem.shift.edits
            e[1:2] in proposal.scope && push!(targets,e[1:2])
        end
    end
    layer=mem.layer
    for p in targets
        p in proposal.scope || continue
        x,y=p
        layer.domain[y+1,x+1] && layer.scene[y+1,x+1]==frame[y+1,x+1] || continue
        get!(dst,p,frame[y+1,x+1])
    end
    support=Union{RebindPoseReceipt,RebindEvent}[]
    append!(support,proposal.evidence)
    filter!(dst) do pair
        (x,y),value=pair
        haskey(clock,x*size(frame,1)+y+1) && return false
        frame[y+1,x+1]!=value && return true
        (x,y) in targets || return false
        (x,y) in proposal.stable && return true
        i=findfirst(r->r.before[y+1,x+1]==r.after[y+1,x+1]==value,mem.records)
        isnothing(i) && return false
        push!(support,mem.records[i])
        true
    end
    isempty(dst) && return
    rebind_commit!(taken,dst,trace,:marker,frame,mem.records;held,support)
end
