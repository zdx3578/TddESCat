# Only verified complete answers carry an ownership map. It allows
# local substitutions on the frozen prefix without using actual pixels as
# prediction inputs. In particular an unchanged overlap can still fail.
function decomposition(c)
    p=c.corrected
    e=c.external
    old=isnothing(c.baseline) ? nothing : (;c.baseline.claimed,c.baseline.edits)
    body=(;version=1,prior=e.prior,extent=e.extent,colors=e.group,step=c.movement.value,
        target=p.sites,claimed=p.claimed,old)
    (;body...,seal=T.semantic_hash((c.id,c.ref,c.sources,body)))
end

function endpoint_map(frame,edits)
    writes=Dict{Int,Int}()
    for (t,x,y,a,b) in edits
        t==0 && inside(frame,(x,y)) && ink(frame,(x,y))==a && a!=b && 0<=b<=255 ||
            error("Invalid frozen image edit")
        i=index(frame,(x,y))
        haskey(writes,i) && error("Duplicate frozen image edit")
        writes[i]=b
    end
    writes
end

# The earlier local proposal and the presence of the exterior form
# four possible programs. Never report an unavailable path as a miss.
# Return all minimal substitutions, including an inseparable pair.
function repairs(matches)
    matches.complete && return Vector{String}[]
    solutions=Vector{String}[]
    matches.old_joined===true && push!(solutions,["conditional"])
    matches.local_only && push!(solutions,["external"])
    isempty(solutions) && matches.baseline===true && push!(solutions,["conditional","external"])
    solutions
end

function diagnose_path(w,before,after,prior,predicted,actual,left,right)
    m=w.decomposition
    raw=Base.structdiff(m,(;m.seal))
    m.version===1 && m.extent==size(before) && m.prior==prior &&
        m.seal==T.semantic_hash((w.id,w.ref,w.sources,raw)) ||
        error("Unbound decomposition")
    src=footprint(before,left,m.colors)
    isnothing(src) && error("Missing original support")
    source=Int[index(before,src.origin.+p) for p in src.offsets]
    expected=Int[]
    for p in src.offsets
        q=src.origin.+p.+m.step
        inside(before,q) || error("Displacement outside the frame")
        push!(expected,index(before,q))
    end
    expected==m.target && m.claimed==sort!(union(source,expected)) &&
        all(i->get(predicted,i,D.ink(before,i)) in m.colors,expected) ||
        error("Misplaced original or translated support")
    owned=Set(m.claimed)
    external=Dict(i=>v for (i,v) in predicted if i ∉ owned)
    internal=Dict(i=>v for (i,v) in predicted if i in owned)
    target=footprint(after,right,m.colors)
    same_shape=!isnothing(target) && target.offsets==src.offsets
    position=same_shape && target.origin==src.origin.+m.step
    paint=position ? all(i->get(predicted,i,D.ink(before,i))==D.ink(after,i),expected) : nothing
    parts=displacements((;colors=m.colors),left,right)
    split=same_shape ? nothing : split_problem((;colors=m.colors),parts)
    holes=setdiff(source,expected)
    missed=sort!(Int[i for (i,v) in actual if !haskey(predicted,i)])
    wrong=sort!(Int[i for (i,v) in actual if haskey(predicted,i) && predicted[i]!=v])
    extra=sort!(Int[i for i in keys(predicted) if !haskey(actual,i)])
    failure=sort!(vcat(missed,wrong,extra))
    # The actual support can occupy an expected hole or an exterior
    # cell. The hidden fill at an occupied site is not observable.
    occupied=Set(i for i in failure if D.ink(after,i) in m.colors)
    vacant=setdiff(intersect(failure,holes),occupied)
    other=setdiff(failure,m.claimed,occupied)
    occluded=Int[i for i in failure if i in occupied && i ∉ expected]
    needs=String[]
    if !same_shape
        push!(needs,"support")
    elseif !position
        push!(needs,"movement")
    elseif !paint
        push!(needs,"palette")
    end
    !isempty(vacant) && push!(needs,"fill")
    !isempty(other) && push!(needs,"external")
    isempty(needs)==isempty(failure) || error("Unattributed image error")
    baseline=old_joined=nothing
    if !isnothing(m.old)
        old=endpoint_map(before,m.old.edits)
        issubset(keys(old),m.old.claimed) || error("Baseline writes outside support")
        baseline=old==actual
        isdisjoint(m.old.claimed,keys(external)) && (old_joined=merge(old,external)==actual)
    end
    matches=(;baseline,local_only=internal==actual,old_joined,complete=predicted==actual)
    (;w.id,w.ref,seal=m.seal,same_shape,position,paint,split,parts,vacant,other,occluded,needs,matches,
        repairs=repairs(matches))
end

function image_diagnosis(use,before,after)
    size(before)==size(after) || error("Changed extent")
    prior=Residual.raster_hash(before)
    predicted=endpoint_map(before,use.forecast)
    actual=Dict{Int,Int}(i=>D.ink(after,i) for i in 1:length(before) if D.ink(before,i)!=D.ink(after,i))
    left,right=layers(before),layers(after)
    paths=[diagnose_path(w,before,after,prior,predicted,actual,left,right)
        for w in use.witnesses if hasproperty(w,:decomposition)]
    isempty(paths) && error("Absent image dependency")
    (;version=1,authority=false,paths)
end
