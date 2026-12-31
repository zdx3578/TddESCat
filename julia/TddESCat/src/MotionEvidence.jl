# This cache is a derivation of GeneratedReads.History. It is discarded
# on a segment change. Rows point back to the original public samples.
function memory(anchor)
    (;anchor,events=String[],models=NamedTuple[],known=Dict{String,Int}(),
        scope=equation_scope(),quotients=Dict{String,N.MemberProof}())
end

function support_id(seed)
    T.semantic_hash((seed.kind,seed.colors,seed.marker,seed.offsets,
        seed.kind=="anchor" ? seed.paint : nothing))
end

function displacements(seed,left,right)
    out=Union{Nothing,Point}[]
    for color in seed.colors
        a=get(left,color,nothing)
        b=get(right,color,nothing)
        if isnothing(a) || isnothing(b) || length(a)!=length(b)
            push!(out,nothing)
        else
            step=first(b).-first(a)
            push!(out,all(p.+step==q for (p,q) in zip(a,b)) ? step : nothing)
        end
    end
    out
end

function observe!(m,before,after,command,event)
    size(before)==size(after) && D.legal(command) && !isempty(event) &&
        event!=m.anchor && event ∉ m.events || error("Invalid movement evidence")
    left=layers(before)
    right=layers(after)
    evidence=NamedTuple[]
    seeds=discover(before,after;left,right,event,cache=m.quotients,evidence)
    record_supports!(m,before,after,command,event,left,right,seeds,evidence;components=true)
end

function record_supports!(m,before,after,command,event,left,right,seeds,evidence;components)
    length(seeds)==length(evidence) || error("Incomplete support derivations")
    new=String[]
    slot=length(m.events)+1
    for (seed,origin) in zip(seeds,evidence)
        id=support_id(seed)
        if !haskey(m.known,id)
            push!(new,id)
            push!(m.models,(;id,seed,roots=Int[],origins=Dict{Int,NamedTuple}(),rebindings=Dict{Int,NamedTuple}(),rows=NamedTuple[],pieces=NamedTuple[],
                readings=Dict{Tuple{Int,Point,Int},Vector{Any}}()))
            m.known[id]=length(m.models)
        end
        model=m.models[m.known[id]]
        haskey(model.origins,slot) && error("Duplicate support derivation")
        model.origins[slot]=origin
        push!(model.roots,slot)
        seed==model.seed || (model.rebindings[slot]=seed)
    end
    for model in m.models
        seed=model.seed
        source=bind(seed,before,left)
        parts=components ? displacements(seed,left,right) : nothing
        if components && seed.kind=="union" && all(!isnothing,parts)
            # A decomposition must remain observable when the old support
            # ceases to bind. Keep the separate shapes, not their union.
            shapes=component_shapes(left,seed.colors)
            positions=Point[first(left[c]) for c in seed.colors]
            push!(model.pieces,(;slot,event,command,shapes,parts,positions))
        end
        isnothing(source) && continue
        target=bind(seed,after,right)
        step=isnothing(target) ? nothing : target.origin.-source.origin
        paint=isnothing(target) ? Int[] : target.paint
        push!(model.rows,(;slot,event,command,source.origin,prior=source.paint,step,paint,parts))
    end
    push!(m.events,event)
    new
end

function history!(d)
    m=get!(d.motion,"support") do
        memory(d.anchor)
    end
    # Never use a prior reference-only solve to authorize a live request.
    if !hasproperty(m,:scope) || m.scope!=equation_scope()
        m=d.motion["support"]=memory(d.anchor)
    end
    n=length(d.samples)
    k=length(m.events)
    m.anchor==d.anchor && k<=n && all(i->d.samples[i].event==m.events[i],eachindex(m.events)) ||
        error("Movement history crossed a segment")
    for i in k+1:n
        s=d.samples[i]
        after=i==n ? d.frame : d.samples[i+1].frame
        s.before==(i==1 ? d.anchor : d.samples[i-1].event) &&
            s.event==(i==n ? d.before : d.samples[i+1].before) || error("Unbound movement sample")
        observe!(m,s.frame,after,s.command,s.event)
    end
    m
end

# Target positions are obtained from the failed operator. Generate the
# remaining orientations by rotations of that very displacement. Readers
# that need finer source data are only constructed after an actual clash.
rotate((x,y))=(-y,x)
function motions(frame,body,step)
    views=NamedTuple[]
    for _ in 1:4
        trace=transfer(frame,body,step)
        counts=Dict{Int,Int}()
        for j in trace.entering
            c=ink(frame,trace.target[j])
            counts[c]=get(counts,c,0)+1
        end
        histogram=sort!([(k,v) for (k,v) in counts])
        push!(views,(;trace,histogram))
        step=rotate(step)
    end
    views
end

function variables(frame,body,step,depth;context=nothing)
    views=motions(frame,body,step)
    values=Any[step,body.origin]
    ops=["step","origin"]
    for (i,v) in pairs(views)
        push!(ops,"histogram(enter(turn$(i-1)))")
        push!(values,(v.trace.outside,v.histogram))
    end
    if depth>=2
        for (i,v) in pairs(views)
            cells=[(j,ink(frame,v.trace.target[j])) for j in v.trace.entering]
            push!(ops,"align(enter(turn$(i-1)))")
            push!(values,(v.trace.outside,cells))
        end
    end
    if depth>=3
        push!(ops,"predecessor(command)")
        push!(values,context)
    end
    (;ops,values)
end

# These readouts depend only on a fixed public sample, not on later labels.
# A changed displacement or a different binding never shares the cache.
function past_variables(d,model,r,step,depth)
    get!(model.readings,(r.slot,step,depth)) do
        body=(;r.origin,offsets=model.seed.offsets,paint=r.prior)
        prev=r.slot>1 ? d.samples[r.slot-1].command : nothing
        variables(d.samples[r.slot].frame,body,step,depth;context=prev).values
    end
end

function conflict(rows)
    seen=Dict{Command,Int}()
    for (i,r) in pairs(rows)
        isnothing(r.step) && continue
        j=get!(seen,r.command,i)
        (rows[j].step==ZERO)!=(r.step==ZERO) && return (j,i)
    end
    nothing
end

function conditions(d,model,rows,body,step;maxdepth=3)
    witness=conflict(rows)
    isnothing(witness) && return nothing
    # A witnessed displacement for a full command supplies its domain.
    # The current receipt cannot set a step and confirm it in one use.
    steps=Dict{Command,Point}()
    for r in rows
        !isnothing(r.step) && r.step!=ZERO && get!(steps,r.command,r.step)
    end
    training=[r for r in rows if haskey(steps,r.command) && !isnothing(r.step)]
    events=String[r.event for r in training]
    answers=Int[Int(r.step!=ZERO)+1 for r in training]
    basis=(rows[first(witness)].slot,rows[last(witness)].slot)
    checked=0
    for depth in 1:maxdepth
        past=[past_variables(d,model,r,steps[r.command],depth) for r in training]
        now=variables(d.frame,body,step,depth;context=last(d.samples).command)
        columns=[[p[j] for p in past] for j in eachindex(now.ops)]
        p=project(columns,answers,now.values,events)
        checked+=p.checked
        if p.status!="inseparable" || depth==maxdepth
            return (;basis,depth,now.ops,slots=[r.slot for r in training],p.status,p.answer,
                p.aliases,p.omitted,p.conflict,p.alternatives,checked)
        end
    end
end
