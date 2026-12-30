# An observation is available only at a strictly later occurrence. Derive
# partial functional relations from those strict availability edges. No
# event id or position in the tape is an input value for a learned table.
const Native=T.NativeActionCategory

function incidence(links,n)
    prior=zeros(Int,n)
    for (earlier,later) in links
        1<=earlier<later<=n || return nothing
        iszero(prior[later]) || return nothing
        prior[later]=earlier
    end
    iszero(last(prior)) ? nothing : prior
end

function derive_order(worker,n)
    n>1 || error("No comparable input")
    # Establish the expression on the actual strict relation. For larger
    # total orders a chain of consecutive triples covers every generator.
    # Every non-neighbour pair has a middle witness, so its composition
    # need not be materialised. Neither projection of a branching fibre
    # can silently pick the first incident edge.
    m=min(n,3)
    relation=Tuple{Int,Int}[(i,j) for j in 2:m for i in 1:j-1]
    proof=Native.relation_covers!(worker,m,relation)
    leaf=incidence(proof.direct,m)
    !isnothing(leaf) && isempty(intersect(proof.direct,proof.composite)) &&
        sort!(union(proof.direct,proof.composite))==sort(relation) || error("Unverified incidence")
    links=if n==m
        proof.direct
    else
        edges=Native.ordered_covers!(worker,n)
        # Check both ends of every piece against the relation expression,
        # even when the sparse skeleton was shared by another caller.
        length(edges)==n-1 && all(j->all(t->edges[j+t-1]==
            (proof.direct[t][1]+j-1,proof.direct[t][2]+j-1),eachindex(proof.direct)),1:n-m+1) ||
            error("Incorrect sparse composition")
        edges
    end
    input=incidence(links,n)
    isnothing(input) && error("No single-valued earlier observation")
    # If an availability relation is already single-valued, no composite
    # is needed. Otherwise the required map comes from its finite difference.
    (;input,steps=isempty(proof.composite) ? ["order","inverse"] :
        ["order","pullback","image","difference","inverse"])
end

function trace_readings(geometry,answers)
    n=length(answers)
    next=geometry.input
    length(next)==n+1 || error("Detached availability graph")
    # The bottom marker denotes an empty fibre, not a palette value.
    all(>=(0),answers) || error("Unknown observation label")
    cursor=collect(1:n+1)
    columns=Vector{Int}[]
    query=Int[]
    history=NamedTuple[]
    current=ones(Int,n+1)
    first_local=0
    while true
        for j in eachindex(cursor)
            k=cursor[j]
            iszero(k) || (cursor[j]=next[k])
        end
        iszero(last(cursor)) && break
        values=Int[iszero(k) ? -1 : answers[k] for k in cursor]
        push!(query,last(values))
        push!(columns,values[1:n])
        current=Native.fibre_classes(current,values)
        supported=Int[i for i in 1:n if current[i]==last(current)]
        conflict=Native.fibre_conflict(view(current,1:n),answers)
        single=!isempty(supported) && allequal(answers[supported])
        single && iszero(first_local) && (first_local=length(query))
        push!(history,(;conflict,hits=length(supported)))
        # Refining an empty query fibre cannot restore a missing value.
        (isempty(supported) || isnothing(conflict)) && break
    end
    (;columns,query,history,first_local,geometry.steps)
end

function finite_inputs(data,ports)
    slots=Dict{Vector{Int},Int}()
    classes=NamedTuple[]
    for j in eachindex(ports)
        k=get!(slots,[data.columns[j];data.current[j]]) do
            push!(classes,(;column=data.columns[j],current=data.current[j],sites=Int[]))
            length(classes)
        end
        push!(classes[k].sites,ports[j])
    end
    (;data,classes)
end

# Intersect per-outcome inverse images before asking the native prover.
# Keep one actual obstruction for each rejected input and all address aliases.
function search_factors!(probes,geometry,inputs,cache,d,c,ports,q)
    (;indices,answers)=q
    issorted(indices) && allunique(indices) && all(i->i in eachindex(d.samples),indices) ||
        error("Noncausal use order")
    n=length(indices)
    worker=Native.CHANNEL[]
    shape=get!(geometry,n) do
        derive_order(worker,n+1)
    end
    basis=trace_readings(shape,answers)
    function ask(columns,query)
        push!(probes,(;columns,answers,query))
        length(probes)
    end
    # A failed projection is a real conflict in the terminal quotient.
    # All probes, even the terminal one, cite this same ordered support.
    initial=ask(Vector{Int}[],Int[])
    depths=filter(!iszero,unique([basis.first_local,length(basis.query)]))
    evidence=[ask(basis.columns[1:i],basis.query[1:i]) for i in depths]
    problem=get!(inputs,indices) do
        data=get!(cache,indices) do
            recipe_inputs(d,c,ports,indices)
        end
        finite_inputs(data,ports)
    end
    ports_ok=NamedTuple[]
    rejected=Tuple{Int,Int,Int}[]
    seen=zeros(Int,256)
    for cls in problem.classes
        fill!(seen,0)
        conflict=nothing
        for (j,x) in enumerate(cls.column)
            i=seen[x+1]
            if iszero(i)
                seen[x+1]=j
            elseif answers[i]!=answers[j]
                conflict=(i,j)
                break
            end
        end
        if isnothing(conflict)
            slot=ask([cls.column],[cls.current])
            push!(ports_ok,(;cls.sites,slot))
        else
            append!(rejected,((k,conflict...) for k in cls.sites))
        end
    end
    (;initial,basis,depths,evidence,ports_ok,rejected)
end

function proved_factor(probes,replies,slot,exact)
    r=replies[slot]
    input=probes[slot]
    body=T.guarded_definition(input,r)
    (;status=string(r.status),r.conflict,r.deletions,keys=length(r.representatives),
      r.index,r.support,eligible=intersect(r.support,exact),r.value,r.local_value,body)
end

function supported_recipes(d,c,q,ports,trial,matrices)
    isnothing(trial) && return nothing
    f=matrices[q.indices].data
    slots=Int[searchsortedfirst(ports,k) for k in trial.program.sites]
    ids=Int[i for i in eachindex(q.indices) if all(j->f.columns[j][i]==f.current[j],slots)]
    all(i->q.answers[i]==trial.value,ids) || error("Recipe changed its observed image")
    eligible=filter(i->d.samples[q.indices[i]].command==c,ids)
    (;support=ids,eligible)
end

# Every surviving factor retains its aliases, guarded definition and full
# fibre. The report contains all obligations even for identical requests.
function proof_rows(d,c,requests,plans,probes,replies)
    rows=NamedTuple[]
    for (q,p) in zip(requests,plans)
        (;basis,depths,initial)=p
        exact=Int[i for (i,k) in enumerate(q.indices) if d.samples[k].command==c]
        origin=replies[initial]
        origin.status==:conflict || error("A finite distinction is not required")
        trace=NamedTuple[]
        for (depth,slot) in zip(depths,p.evidence)
            proof=proved_factor(probes,replies,slot,exact)
            proof.conflict==basis.history[depth].conflict &&
                length(proof.support)==basis.history[depth].hits || error("Unbound order factor")
            push!(trace,(;depth,proof))
        end
        inputs=NamedTuple[]
        for cls in p.ports_ok
            proof=proved_factor(probes,replies,cls.slot,exact)
            isnothing(proof.conflict) || error("Rejected input passed the intersection test")
            push!(inputs,(;cls.sites,proof))
        end
        rejected=(;count=length(p.rejected),witness=isempty(p.rejected) ? nothing : first(p.rejected),
                  seal=T.semantic_hash(p.rejected))
        trigger=T.finite_obstacle(origin.status)
        ordered=(;basis.steps,basis.history,basis.first_local,trace)
        push!(rows,(;trigger,origin.conflict,exact,ordered,inputs,rejected))
    end
    rows
end

function discover_definitions(d,c,ports,requests,cache)
    probes=NamedTuple[]
    inputs=Dict{Vector{Int},NamedTuple}()
    geometry=Dict{Int,NamedTuple}()
    # Ask the live catalogue before calling an adapter. Its signature is
    # already bound to the running build and to the dispatch inventory.
    T.active_search_inventory()
    plans=[search_factors!(probes,geometry,inputs,cache,d,c,ports,q) for q in requests]
    replies=Native.structure_factors!(Native.CHANNEL[],probes)
    definitions=proof_rows(d,c,requests,plans,probes,replies)
    (;definitions,inputs,geometry)
end
