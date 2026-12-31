# A guard can disable several edges. Split only along a still-live path,
# and only if every protected connection survives. A path is a constraint,
# not proof that an arbitrarily chosen edge caused the error.
function path_to(graph,from,to,removed)
    from==to && return Int[]
    predecessor=Dict(from=>(0,0))
    queue=[from]
    for v in queue
        for (w,edge,guard) in graph[v]
            (guard in removed || haskey(predecessor,w)) && continue
            predecessor[w]=(v,edge)
            if w==to
                path=Int[]
                while w!=from
                    w,i=predecessor[w]
                    push!(path,i)
                end
                return reverse!(path)
            end
            push!(queue,w)
        end
    end
    nothing
end

function repair_links(n,edges,separate,protect;limit=4096)
    n>0 && limit>0 || throw(ArgumentError("Invalid graph or search bound"))
    graph=[NTuple{3,Int}[] for _ in 1:n]
    for (i,(u,v,guard)) in pairs(edges)
        1<=u<=n && 1<=v<=n && guard>=0 || throw(ArgumentError("Unbound relation"))
        push!(graph[u],(v,i,guard))
        push!(graph[v],(u,i,guard))
    end
    all(p->all(i->1<=i<=n,p),Iterators.flatten((separate,protect))) ||
        throw(ArgumentError("Unknown endpoint"))
    pending=[Int[]]
    seen=Set(pending)
    solutions=Vector{Int}[]
    checked=0
    first_path=nothing
    for key in pending
        any(s->issubset(s,key),solutions) && continue
        checked==limit && return (;status="limited",checked,first_path,solutions=Vector{Int}[])
        checked+=1
        any(p->isnothing(path_to(graph,p...,key)),protect) && continue
        witness=nothing
        for p in separate
            path=path_to(graph,p...,key)
            isnothing(path) && continue
            isnothing(first_path) && (first_path=(;ends=p,path))
            candidates=sort!(unique(Int[edges[i][3] for i in path if edges[i][3]>0]))
            (isnothing(witness) || length(candidates)<length(witness)) && (witness=candidates)
            isempty(witness) && break
        end
        if isnothing(witness)
            # Every smaller set preserves positive obligations. Reinstating
            # any one disabled guard must reconnect a forbidden pair.
            for g in key
                restored=filter(!=(g),key)
                any(p->!isnothing(path_to(graph,p...,restored)),separate) ||
                    error("Nonminimal edge revision")
            end
            push!(solutions,key)
            continue
        end
        for g in witness
            extended=sort!([key;g])
            extended in seen && continue
            push!(seen,extended)
            push!(pending,extended)
        end
    end
    (;status=isempty(solutions) ? "incompatible" : "complete",checked,first_path,solutions)
end

# A path through the old projection that mapped two distinguishable
# occurrences to the same key has to be repaired before answering again.
# Each row is the SAME occurrence in all columns, including the query.
function partition(values)
    names=Dict{Any,Int}()
    Int[get!(names,v,length(names)+1) for v in values]
end

function candidate_columns(input,query)
    length(input)==length(query) || throw(DimensionMismatch("Missing query columns"))
    classes=Dict{Vector{Int},Int}()
    aliases=Vector{Int}[]
    columns=Vector{Int}[]
    lookup=Int[]
    omitted=Int[]
    for (i,col) in pairs(input)
        if any(isnothing,col) || isnothing(query[i])
            push!(omitted,i)
            continue
        end
        # An equal training signature can behave differently at this query.
        values=partition(Iterators.flatten((col,(query[i],))))
        allequal(@view values[1:end-1]) && continue
        j=get!(classes,values) do
            push!(columns,values[1:end-1])
            push!(lookup,last(values))
            push!(aliases,Int[])
            length(columns)
        end
        push!(aliases[j],i)
    end
    (;columns,lookup,aliases,omitted)
end

# First try the one-read language. Only open joint search when no single
# reader works. Every offered alternative must cover the query; a failed
# one is a request for an observation, never a vote for the other side.
function project(input,answers,query,events;limit=4096)
    n=length(answers)
    length(events)==n && allunique(events) && all(!isempty,events) &&
        all(col->length(col)==n,input) || throw(ArgumentError("Misaligned revision rows"))
    (;columns,lookup,aliases,omitted)=candidate_columns(input,query)
    alternatives=NamedTuple[]
    checked=0
    function result(status;answer=nothing,conflict=nothing)
        (;status,answer,conflict,aliases,omitted,checked,alternatives)
    end
    isempty(answers) && return result("missing_output")
    all(a->a isa Int,answers) || throw(ArgumentError("Invalid response class"))
    if allequal(answers)
        # The empty family already determines a constant output. No
        # nonempty set can be deletion-minimal in this case.
        proof=only(N.structure_factors!(N.CHANNEL[],[(;columns=Vector{Int}[],answers,query=Int[])]))
        checked+=1
        proof.value==first(answers) && proof.support==collect(1:n) &&
            isempty(proof.deletions) || error("Invalid empty projection")
        push!(alternatives,(;key=Int[],answer=proof.value,support=proof.support,deletions=proof.deletions))
        return result("defined";answer=proof.value)
    end
    requests=[(;columns=[c],answers,query=[lookup[i]]) for (i,c) in pairs(columns)]
    singleton=N.structure_factors!(N.CHANNEL[],requests)
    checked+=length(singleton)
    indices=findall(p->isnothing(p.conflict),singleton)
    proofs=singleton[indices]
    keys=[Int[i] for i in indices]
    if isempty(indices)
        choices=[Set([v]) for v in answers]
        proof=T.witnessed_joint_refinements(columns,choices;bindings=events,limit)
        checked+=proof.checked
        if proof.status!="complete"
            conflict=isnothing(proof.first) ? nothing : proof.first.core
            return result(!isempty(omitted) && proof.status=="inseparable" ?
                "missing_read" : proof.status;conflict)
        end
        keys=sort(proof.minimal;by=k->(length(k),k))
        proofs=N.structure_factors!(N.CHANNEL[],
            [(;columns=columns[key],answers,query=lookup[key]) for key in keys])
    end
    for (key,p) in zip(keys,proofs)
        isnothing(p.conflict) && p.factor[p.projection]==answers &&
            all(!isnothing,p.deletions) || error("Unverified projection or redundant read")
        push!(alternatives,(;key,answer=p.value,support=p.support,deletions=p.deletions))
    end
    isempty(alternatives) && return result("unresolved")
    any(r->isnothing(r.answer),alternatives) && return result("outside_image")
    allequal(r.answer for r in alternatives) || return result("disagreement")
    result("defined";answer=first(alternatives).answer)
end

# Dually, add only an observed relation crossing the still-disconnected
# component of a required endpoint. Zero denotes an existing connection.
function repair_joins(n,edges,together,independent;limit=4096)
    n>0 && limit>0 || throw(ArgumentError("Invalid graph or search bound"))
    all(p->all(i->1<=i<=n,p),Iterators.flatten((together,independent))) &&
        all(e->1<=e[1]<=n && 1<=e[2]<=n && e[3]>=0,edges) ||
        throw(ArgumentError("Unknown endpoint or relation"))
    function classes(key)
        ids=collect(1:n)
        root(i)=begin
            while ids[i]!=i
                ids[i]=ids[ids[i]]
                i=ids[i]
            end
            i
        end
        for (u,v,g) in edges
            (g==0 || g in key) && (ids[root(u)]=root(v))
        end
        root.(ids)
    end
    pending=[Int[]]
    seen=Set(pending)
    solutions=Vector{Int}[]
    checked=0
    for key in pending
        any(s->issubset(s,key),solutions) && continue
        checked==limit && return (;status="limited",checked,solutions=Vector{Int}[])
        checked+=1
        ids=classes(key)
        any(p->ids[p[1]]==ids[p[2]],independent) && continue
        j=findfirst(p->ids[p[1]]!=ids[p[2]],together)
        if isnothing(j)
            push!(solutions,key)
            continue
        end
        block=ids[first(together[j])]
        for (u,v,g) in edges
            (ids[u]==block) ⊻ (ids[v]==block) || continue
            next=sort!([key;g])
            next in seen && continue
            push!(seen,next)
            push!(pending,next)
        end
    end
    (;status=isempty(solutions) ? "incompatible" : "complete",checked,solutions)
end
