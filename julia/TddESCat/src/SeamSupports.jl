# Infer a multi-colour support from the clicked component and collect
# conditions for each adjacent, previously unassigned cell. A seam
# outside the support may be filled only when history says so.
struct SeamRead
    point::RebindPoint
    outside::Vector{RebindPoint}
end
struct SeamRule
    core::Vector{RebindCell}
    target::UInt8
    reads::Vector{SeamRead}
    support::Vector{RebindEvent}
    rejection::Vector{RebindEvent}
    responses::Dict{Tuple{UInt8,Bool},Dict{UInt8,RebindEvent}}
end

function seam_reads(core)
    shape=Set((x,y) for (x,y,_) in core)
    near=Dict{RebindPoint,Vector{RebindPoint}}()
    for (x,y) in shape, i in -1:1, j in -1:1
        p=x+i,y+j
        p in shape || push!(get!(Vector{RebindPoint},near,p),(i,j))
    end
    reads=SeamRead[]
    for (p,dirs) in near
        # A cardinal neighbour takes precedence over the more distant
        # diagonal neighbours. Concave corners with tied normals abstain.
        distance=minimum(d->abs(d[1])+abs(d[2]),dirs)
        filter!(d->abs(d[1])+abs(d[2])==distance,dirs)
        length(dirs)==1 || continue
        dx,dy=only(dirs)
        outside=RebindPoint[(p[1]+i,p[2]+j) for i in unique((0,dx)), j in unique((0,dy)) if i!=0 || j!=0]
        push!(reads,SeamRead(p,sort!(outside)))
    end
    sort!(reads;by=r->r.point)
end

function seam_core(visit)
    row=visit.row
    _,x,y=row.command
    part=findfirst(p->(x,y) in p.cells,visit.effects)
    isnothing(part) && return nothing
    seed=visit.effects[part]
    # Project the clicked component onto each axis. Keep all observed
    # internal members converging on its output, including other colours.
    cols=Set(first.(seed.cells))
    rows=Set(last.(seed.cells))
    core=RebindCell[]
    for effect in visit.effects
        seed.new==effect.new || continue
        for (i,j) in effect.cells
            i in cols && j in rows && push!(core,(i-x,j-y,effect.old))
        end
    end
    length(core)>length(seed.cells) || return nothing
    sort!(core),seed.new
end

function seam_matches(rule,frame,x,y)
    all(checkbounds(Bool,frame,y+j+1,x+i+1) && frame[y+j+1,x+i+1]==c for (i,j,c) in rule.core)
end

function seam_input(frame,rule,reading,x,y)
    i,j=reading.point
    checkbounds(Bool,frame,y+j+1,x+i+1) || return nothing
    c=frame[y+j+1,x+i+1]
    c==rule.target && return nothing
    complete=true
    for (u,v) in reading.outside
        checkbounds(Bool,frame,y+v+1,x+u+1) || return nothing
        complete &= frame[y+v+1,x+u+1]==rule.target
    end
    (c,complete)
end

function seam_observe!(rule,row)
    _,x,y=row.command
    seam_matches(rule,row.before,x,y) || return
    if !all(row.after[y+j+1,x+i+1]==rule.target for (i,j,_) in rule.core)
        push!(rule.rejection,row)
        return
    end
    push!(rule.support,row)
    for reading in rule.reads
        key=seam_input(row.before,rule,reading,x,y)
        isnothing(key) && continue
        i,j=reading.point
        outputs=get!(Dict{UInt8,RebindEvent},rule.responses,key)
        get!(outputs,row.after[y+j+1,x+i+1],row)
    end
end

function seam_remember!(model,visit)
    for rule in model.seams
        seam_observe!(rule,visit.row)
    end
    seed=seam_core(visit)
    isnothing(seed) && return
    core,target=seed
    any(r->r.core==core && r.target==target,model.seams) && return
    rule=SeamRule(core,target,seam_reads(core),RebindEvent[],RebindEvent[],Dict())
    for v in model.visits
        seam_observe!(rule,v.row)
    end
    push!(model.seams,rule)
end

function seam_predict!(taken,model,frame,command,trace,held,clock)
    _,x,y=command
    candidate=nothing
    for rule in model.seams
        seam_matches(rule,frame,x,y) || continue
        isnothing(candidate) || return
        candidate=rule
    end
    isnothing(candidate) && return
    rule=candidate
    rows=RebindEvent[v.row for v in model.visits]
    if !isempty(rule.rejection)
        rebind_note!(trace,:widget,:counterexample,rows;support=rule.support,conflict=rule.rejection)
        return
    end
    dst=Dict((x+i,y+j)=>rule.target for (i,j,_) in rule.core)
    for reading in rule.reads
        key=seam_input(frame,rule,reading,x,y)
        isnothing(key) && continue
        haskey(rule.responses,key) || continue
        options=rule.responses[key]
        length(options)==1 || continue
        v=only(keys(options))
        v in (first(key),rule.target) || continue
        i,j=reading.point
        dst[(x+i,y+j)]=v
    end
    any(haskey(clock,u*size(frame,1)+v+1) for (u,v) in keys(dst)) && return
    rebind_commit!(taken,dst,trace,:widget,frame,rows;support=rule.support,held)
end
