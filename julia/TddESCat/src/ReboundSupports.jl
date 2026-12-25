# Preserve qualified action relations, never the pose or the scene.
# The new interval must independently produce a complete binding and a
# measured motion consistent with the stored program.
function rebound_archive!(memory)
    layer=memory.layer
    isnothing(layer) && return
    layer.issued_turn || return
    receipts=filter(r->r.kind==:motion,layer.receipts)
    motions=Dict{Command,RebindMotion}()
    for r in receipts
        haskey(layer.motions,r.action) || continue
        any(t->first(t)==r.action,keys(layer.disputed)) && continue
        motions[r.action]=layer.motions[r.action]
    end
    any(rebind_pivot,values(motions)) || return
    filter!(r->haskey(motions,r.action),receipts)
    if !layer.translated_clip
        append!(receipts,(r for r in layer.receipts if r.kind==:blocked && haskey(motions,r.action)))
    end
    shapes=RebindPlate[RebindPlate(0,0,p.w,p.h,p.on,RebindCell[]) for p in layer.parts]
    isempty(shapes) || push!(memory.catalog,RebindBasis(layer.domain,layer.ground,shapes,Dict(),motions,
        receipts,copy(layer.retained)))
    nothing
end

function rebound_congruent(shape,part,motions)
    quarter=any(m->rebind_pivot(m) && isodd(m[1]),values(motions))
    for turn in (quarter ? (0,1,2,3) : (0,2))
        restored=rebind_step(shape,(turn,0,0))
        restored.w==part.w && restored.h==part.h && restored.on==part.on && return true
    end
    false
end

function rebound_bind!(memory)
    layer=memory.layer
    isnothing(layer) && return
    length(layer.parts)==1 && !isempty(layer.motions) || return
    part=only(layer.parts)
    options=Dict{Command,Set{RebindMotion}}()
    seen=RebindPoseReceipt[]
    retained=empty(layer.retained)
    for basis in memory.catalog
        basis.ground==layer.ground && basis.domain==layer.domain || continue
        all(!haskey(basis.rejected,cmd) && get(basis.motions,cmd,nothing)==motion
            for (cmd,motion) in layer.motions) || continue
        matches=findall(p->rebound_congruent(p,part,basis.motions),basis.shapes)
        length(matches)==1 || continue
        for (key,event) in basis.retained
            key[1]==only(matches) || continue
            retained[(1,Base.tail(key)...)]=event
        end
        for (cmd,motion) in basis.motions
            haskey(basis.rejected,cmd) && continue
            push!(get!(Set{RebindMotion},options,cmd),motion)
        end
        append!(seen,(r for r in basis.receipts if !haskey(basis.rejected,r.action)))
    end
    any(v->length(v)==1 && rebind_pivot(only(v)),values(options)) || return
    for (cmd,choices) in options
        length(choices)==1 && (layer.motions[cmd]=only(choices))
    end
    layer.issued_turn=true
    append!(layer.inherited,filter(r->length(options[r.action])==1,seen))
    evidence=Set(r.event for r in layer.inherited)
    for (key,event) in retained
        event in evidence && get!(layer.retained,key,event)
    end
    nothing
end

# A subsequent interruption must not silently reinstall an operator
# contradicted in a matched binding. Withdrawal replays the same prefix.
function rebound_refute!(memory,layer,command,event)
    isempty(layer.inherited) && return
    witnesses=Set(r.event for r in layer.inherited if r.action==command)
    isempty(witnesses) && return
    for basis in memory.catalog
        any(r->r.event in witnesses,basis.receipts) || continue
        get!(basis.rejected,command,event)
    end
    nothing
end

# Re-use a selector on a newly read body only if its clicked, preserved
# accent and the primary/marker relationship were both observed earlier.
function rebound_select(layer,roles,frame,command,rows)
    command[1]==6 && layer.marker>=0 && layer.active==0 || return nothing
    _,x,y=command
    cue=frame[y+1,x+1]
    any(zip(layer.receipts,rows)) do (receipt,row)
        receipt.kind==:select && row.command[1]==6 || return false
        _,u,v=row.command
        row.before[v+1,u+1]==row.after[v+1,u+1]==cue
    end || return nothing
    marker=UInt8(layer.marker)
    scene=layer.scene
    proposal=nothing
    for (body,_) in roles
        body.mixed && body.primary!=cue && marker!=body.primary || continue
        rebind_reference(body,layer.parts,marker) || continue
        any(t->(body.column+t[1],body.row+t[2])==(x,y),body.form) || continue
        all(body.form) do (u,v,color)
            a,b=body.column+u+1,body.row+v+1
            color!=marker && layer.domain[b,a] && scene[b,a]==color
        end || continue
        any(layer.parts) do part
            isempty(part.off) && return false
            replacements=unique(UInt8[a[3] for (a,b) in zip(part.off,part.on) if a[3]!=b[3]])
            length(replacements)==1 && rebind_recolor(part.off,only(replacements),marker)==part.on
        end || continue
        isnothing(proposal) || return nothing
        terrain=copy(scene)
        for (u,v,_) in body.form
            terrain[body.row+v+1,body.column+u+1]=layer.ground
        end
        parts=copy(layer.parts)
        on=rebind_recolor(body.form,body.primary,marker)
        push!(parts,RebindPlate(body.column,body.row,body.width,body.height,on,body.form))
        proposal=(;parts,active=length(parts),kind=:select,motion=nothing,terrain)
    end
    proposal
end

# A same-colour replacement can be rebound across positions only for
# the same owner, relative displacement and kind of observed operation.
function rebound_invariant(key,kind,command)
    i,x,y,u,v,color=key
    (i,u-x,v-y,color,kind,kind==:blocked ? 0 : command[1])
end

function rebound_outside(layer,frame)
    h=size(frame,1)
    runs=(Set{Int}(),Set{Int}())
    for r in Iterators.flatten((layer.receipts,layer.inherited)), i in r.outside
        push!(runs[Int(layer.domain[i])+1],i)
    end
    map(runs) do cells
        rows=Set{Int}()
        cols=Set{Int}()
        for i in cells
            push!(rows,rem(i-1,h))
            push!(cols,div(i-1,h))
        end
        # Two distinct samples on a single line separate its transverse
        # neighbour from the continuing motion on the line itself.
        if length(rows)==1 && length(cols)>1
            empty!(cols)
        elseif length(cols)==1 && length(rows)>1
            empty!(rows)
        end
        (;rows,cols)
    end
end

function rebound_passive!(layer,memory,parts,before)
    length(parts)>length(layer.parts) && !isempty(layer.receipts) || return
    prior=last(memory.records)
    prior.event==last(layer.receipts).event && prior.after==before || return
    for i in length(layer.parts)+1:length(parts)
        part=parts[i]
        all(part.off) do (x,y,v)
            prior.before[part.y+y+1,part.x+x+1]==before[part.y+y+1,part.x+x+1]==v
        end || continue
        for (_,_,v) in part.off
            push!(layer.invariants,(i,0,0,v,:passive,0))
        end
    end
end

function rebound_preserved(layer,key,plan,command)
    haskey(layer.retained,key) && return true
    signature=rebound_invariant(key,plan.kind,command)
    signature in layer.invariants && return true
    i,dx,dy,color,kind,_=signature
    dx==dy==0 || return false
    if i!=layer.active && i!=plan.active
        return (i,0,0,color,:passive,0) in layer.invariants
    end
    kind==:blocked && color==layer.marker || return false
    any(j->(j,0,0,color,:blocked,0) in layer.invariants,eachindex(layer.parts))
end

# Only hypothesise an initial hard boundary when both directions and
# free turns on the same support are witnessed. Translated clipping
# refutes that generalisation.
function rebound_boundary(layer,part,motion)
    layer.issued_turn && !layer.translated_clip || return false
    rebind_clipped(layer,part) && return false
    any(==((0,-motion[2],-motion[3])),values(layer.motions)) || return false
    any(r->r.kind==:outside,layer.receipts)
end
