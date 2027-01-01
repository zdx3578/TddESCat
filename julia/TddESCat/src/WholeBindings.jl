# Repeated positions are repeated reads of a single input, not additional
# evidence or separate resources. Only pure intersections can be copied.
const MEET="shared_edit"
const SORT="EditWitnesses"
const SIGNATURE=Dict(MEET=>T.primitive((SORT,SORT),SORT))

function incidence(event,before,paths,observed)
    isempty(observed) && throw(ArgumentError("Cannot glue an empty fibre"))
    contracts=map(eachindex(paths)) do i
        prefix="$event/before"
        output="$event/answer"
        ports=[(;ref=event,sort="Event",phase="event"),(;ref=prefix,sort="Frame",phase="before"),
            (;ref=output,sort=SORT,phase="after")]
        edges=[(prefix,event)]
        occurrences=Union{Nothing,T.RoleOccurrence}[(;origin=event,ref="issue",role="issued",phase="before")]
        row=Dict{String,Any}(prefix=>before,output=>observed)
        for p in paths[i]
            ref="$event/member/$p"
            push!(ports,(;ref,sort="Position",phase="after"))
            push!(edges,(event,ref),(ref,output))
            # Both sides read the same measured occurrence. The argument
            # links to the parent preserve their multiplicity and order.
            push!(occurrences,(;origin=event,ref,role="position",phase="after"),nothing)
            row[ref]=p
        end
        (;ref=string(i),event,before=prefix,after=output,ports,incidence=edges,occurrences,rows=[row],complete=true)
    end
    joined=T.join_effect_roles(contracts)
    joined.status===:bound && joined.resolution===:closed_single &&
        only(joined.binding.rows)[first(contracts).after]==observed || error("No unique whole assignment")
    joined.span
end

function wiring(event,paths)
    sites=unique(reduce(vcat,paths))
    ports=[(;index,source=event,phase="after",sort=SORT,ref=string(site),
        copyable=true,discardable=false,writable=false) for (index,site) in pairs(sites)]
    positions=Dict(p=>i for (i,p) in pairs(sites))
    slots=[[positions[p] for p in path] for path in paths]
    meet(x,y)=T.Call(MEET,x,y)
    terms=[foldl(meet,T.Slot.(indices)) for indices in slots]
    graph=T.open_relation_program([foldl(meet,terms)],ports,SIGNATURE)
    solved=T.checked_relation_program(graph,SIGNATURE)
    (;graph,term=only(solved.terms),sites,slots)
end
function evaluate(t,inputs)
    t isa T.Slot && return inputs[t.index]
    t isa T.Call && t.name==MEET && length(t.children)==2 || error("Unknown whole operation")
    intersect(evaluate(first(t.children),inputs),evaluate(last(t.children),inputs))
end

function tokens(d,s,column,p)
    j=get(s.words,p,0)
    iszero(j) ? Int[] : sort!(unique!(Int[e[column] for e in d.words[j]]))
end
function readings(d,s,column,paths)
    [foldl(intersect,(tokens(d,s,column,p) for p in part)) for part in paths]
end
guard(frame,paths)=[Int[D.ink(frame,p) for p in part] for part in paths]
function obstruction(paths,read)
    # One inclusion-minimal conflict, not a claim of a smallest explanation.
    sites=unique(reduce(vcat,paths))
    live=copy(sites)
    for p in sites
        rest=filter(!=(p),live)
        !isempty(rest) && isempty(foldl(intersect,read.(rest))) && (live=rest)
    end
    live
end

# Seek the first separating context by witness postings. A strict class
# represented by a single generator has already been discarded. Never
# form the square of the state set to find the pair.
function contrast(a)
    high=a.strict
    length(high)>=2 || return nothing
    postings=fill(big(0),length(a.closure.domain.keys))
    for (i,u) in pairs(high)
        active=a.boundaries[a.labels[u]]
        while !iszero(active)
            postings[trailing_zeros(active)+1]|=bit(i)
            active&=active-1
        end
    end
    all=bit(length(high)+1)-1
    for (i,u) in pairs(high)
        peers=big(0)
        active=a.boundaries[a.labels[u]]
        while !iszero(active)
            peers|=postings[trailing_zeros(active)+1]
            active&=active-1
        end
        other=all⊻peers
        iszero(other) && continue
        v=high[trailing_zeros(other)+1]
        peers⊻=bit(i)
        equal=iszero(peers) ? u : high[trailing_zeros(peers)+1]
        return (;left=u,right=v,equal)
    end
    nothing
end

# The compiler cache lives only on the derived prefix and carries no
# authority. An interrupted closure advances with subsequent prefix events.
function incremental(d,s,column,pos)
    key=(s.command,column)
    record=get!(d.whole_inputs,key) do
        (;s.event,closure=Closure(domain(d,s,column)))
    end
    record.event==s.event && d.samples[pos]===s && d.latest[s.command]==pos ||
        error("Stale whole index")
    hasproperty(record,:compiled) && return record.compiled
    c=record.closure
    work=length(s.frame)*(1+length(d.samples)-pos)
    advance!(c,max(0,work-c.work))==:closed || return nothing
    a=interface(c)
    choice=contrast(a)
    compiled=isnothing(choice) ? nothing : (;a,choice)
    d.whole_inputs[key]=(;s.event,compiled)
    compiled
end

# The upper operation consumes two *published boundaries*. Independently
# recompute the raw result and the typed wiring. The negative question has
# no positive joint graph. Each local whole and the positive alternative
# still have their own verified incident edges and decomposition.
function certify_use(d,s,column,compiled,paths)
    (;a,choice)=compiled
    c=a.closure
    (;left,right,equal)=choice
    inputs=[left,right]
    outputs=readings(d,s,column,paths)
    outputs==[values_at(c.domain,c.states[i]) for i in inputs] || error("Changed member binding")
    code=wiring(s.event,paths)
    read(p)=tokens(d,s,column,p)
    actual=evaluate(code.term,read.(code.sites))
    projected=a.boundaries[combine(a,left,right)]
    common=intersect(outputs...)
    common==actual && isempty(actual) && iszero(projected) && all(!isempty,outputs) ||
        error("Projected disagreement does not survive expansion")
    alt=equal==left ? first(paths) : decompose(a,equal)
    support=intersect(first(outputs),values_at(c.domain,c.states[equal]))
    !isempty(support) && !iszero(a.boundaries[combine(a,left,equal)]) || error("Missing alternative")
    spans=[incidence(s.event,s.before,[paths[1],alt],support),incidence(s.event,s.before,[paths[2]],outputs[2])]
    cert=certify(a)
    failure=repair(a,[(left,equal),(left,right),(equal,left),(right,left)])
    failure.covers==[3] || error("Failed to recover both missing inputs")
    retained=values_at(c.domain,a.keep)
    boundaries=[values_at(c.domain,a.boundaries[a.labels[i]]) for i in inputs]
    outputs[1] ∩ retained==boundaries[1] && outputs[2] ∩ retained==boundaries[2] ||
        error("Unbound stored boundary")
    (;cert,retained,boundaries,outputs,code.slots,alt,support,spans,failure,
        substitutions=substitutions(d,s,column,a,inputs,paths),
        core=obstruction(paths,read),work=c.work,wires=length(code.graph.wires))
end
