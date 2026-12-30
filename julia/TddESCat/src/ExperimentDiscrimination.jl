# A vote is a single existing, executable question. All extrapolations on
# the same command can still be inspected, without a vote or a second price.
# These functions are also used by the actual consumers at settlement.
trial_decision(ports,hit)=(;status=hit==1 ? "supported" : "refuted",
                            retained=isnothing(hit) ? nothing : ports[hit])
extension_decision(constant,copy,mixed)=constant ? "constant" : copy ? "copy" :
    mixed ? "split" : "neither"

# Distinct scalar commitments to a whole group partition every *complete*
# response into one class per colour plus unmatched / split. In any of
# these cases at most one commitment survives. The lower bound only uses
# pairs whose two values have exact command support. A missing, overlapping
# or interrupted receipt proves nothing, even for these pairs.
function interpretations(values,observed,confirmed)
    outcomes=Set(values)
    known=confirmed ? length(intersect(outcomes,observed)) : 0
    pairs(n)=n*(n-1)÷2
    (;guaranteed=pairs(known),possible=pairs(length(outcomes)))
end

# Count executions here, not the size of a stored term or the number of
# members it covers. Reuse these results for the image test and cold call.
function projection_input(d,ports,c,accepted)
    emissions=Dict{Int,Vector{Int}}()
    inputs=Int[]
    values=Int[]
    reads=clicks=0
    for k in ports
        if iszero(k)
            v=G.at(d.frame,c[2:3]...)
            clicks+=1
        else
            v=D.ink(d.frame,k)
        end
        reads+=1
        aliases=get!(Vector{Int},emissions,v)
        if isempty(aliases)
            push!(inputs,k)
            push!(values,v)
        end
        push!(aliases,k)
    end
    cold=first(values)
    if !isnothing(accepted)
        i=findfirst(v->insorted(accepted,emissions[v]),values)
        isnothing(i) && error("Retained address was withdrawn")
        v=values[i]
        deleteat!(inputs,i)
        deleteat!(values,i)
        pushfirst!(inputs,accepted)
        pushfirst!(values,v)
    end
    (;ports=inputs,values,emissions,cold,work=(;reads,clicks))
end

# An experiment must not displace an active continuation or put one of
# its external guards at risk. Recheck intermediate changes from the
# original words even if both the forecast and the final pixel agree.
function held_inputs(width,p)
    cells=Set{Int}()
    (isnothing(p) || p.kind ∉ ("prepare","continue") || isnothing(get(p,:plan,nothing))) && return cells
    for h in (p.kind=="prepare" ? p.plan.holds : get(p.plan,:protected,()))
        push!(cells,D.site(width,h[1:2]...))
    end
    cells
end

function protection(d,c,p,forecast)
    (isnothing(p) || p.kind ∉ ("prepare","continue")) && return "clear"
    hasproperty(p,:plan) && !isnothing(p.plan) || return "unknown"
    plan=p.plan
    if p.kind=="continue"
        c==p.command || return "reserved"
        hasproperty(plan,:protected) || return "unknown"
        holds=plan.protected
    else
        holds=plan.holds
        if !isempty(holds) || c!=p.command
            c in plan.universal || return "unproven"
        end
    end
    isempty(holds) && return "clear"
    all(h->G.visible(d.frame,h),holds) || return "stale"
    guards=Dict(h[1:2]=>last(h) for h in holds)
    for e in forecast, point in e.members
        haskey(guards,point) || continue
        any(a->a.value!=guards[point],e.evidence) && return "damage"
    end
    covered=false
    width=size(d.frame,2)
    for s in d.samples
        s.command==c || continue
        all(p->G.at(s.frame,p[1:2]...)==G.at(d.frame,p[1:2]...),
            Iterators.flatten((plan.wanted,plan.holds))) || continue
        any(p->haskey(s.words,D.site(width,p[1:2]...)),holds) && return "damage"
        covered=true
    end
    covered ? "clear" : "unknown"
end

function origin_class(groups,sources,ancestry)
    known=Set{String}()
    for s in sources
        g=T.confirmation_group(groups,s)
        isnothing(g) && return nothing
        push!(known,g)
    end
    isempty(known) && return nothing
    key=T.semantic_hash(sort!(collect(known)))
    ancestry[key]=known
    key
end

function passive_impacts(tests,groups,origins=Dict{String,Union{Nothing,String}}(),
                         ancestry=Dict{String,Set{String}}())
    effects=Dict{Command,Set{String}}()
    for t in tests
        t.masked && continue
        root=get!(origins,t.problem) do
            origin_class(groups,t.sources,ancestry)
        end
        isnothing(root) && continue
        # Probe the same consumer as observe_extensions. Outcomes with
        # the same verdict share a single branch.
        any(v->extension_decision(v==t.constant,true,false)!=extension_decision(true,false,false),
            t.outside) || continue
        push!(get!(Set{String},effects,t.command),root)
    end
    effects
end

# Merge shared confirmation groups, including partial overlaps. The set
# of independently affected consumers is bounded below by the connected
# components, not by the number of test labels or distinct support lists.
function components(roots,ancestry)
    parent=Dict(r=>r for r in roots)
    owner=Dict{String,String}()
    function head(r)
        while parent[r]!=r
            parent[r]=parent[parent[r]]
            r=parent[r]
        end
        r
    end
    for r in roots, g in ancestry[r]
        prior=get!(owner,g,r)
        parent[head(r)]=head(prior)
    end
    (;affected=length(Set(head(r) for r in roots)),used=keys(owner))
end

# The three axes have no weights. For each projection kind and guarantee
# retain the cheapest previously seen point with at least this much impact.
# Sweep by impact so queries run over scalar outcome cardinalities, never
# a cross product of trials. Equal points have no strict domination.
function dominated_by(scores)
    result=zeros(Int,length(scores))
    ordered=sort!([i for i in eachindex(scores) if !isnothing(scores[i].work)];
        by=i->(-scores[i].affected,-scores[i].guaranteed,scores[i].work.reads,i))
    cheapest=Dict{Int,Dict{Int,Int}}()
    for i in ordered
        s=scores[i]
        table=get!(Dict{Int,Int},cheapest,s.work.clicks)
        best=-1
        for (g,j) in table
            g>=s.guaranteed && g>best || continue
            prior=scores[j]
            prior.work.reads<=s.work.reads && prior!=s || continue
            result[i]=j
            best=g
        end
        iszero(result[i]) && (table[s.guaranteed]=i)
    end
    result
end

# Keep the complete path set once per problem. Compact alternatives name
# that set and a complete command. Only the winning program is compiled.
function discriminate(active,candidates,extensions,groups)
    origins=Dict{String,Union{Nothing,String}}()
    ancestry=Dict{String,Set{String}}()
    passive=passive_impacts(extensions,groups,origins,ancestry)
    attached=Dict(c=>components(roots,ancestry) for (c,roots) in passive)
    slots=Dict(c=>i for (i,c) in enumerate(active))
    companions=[(;command=D.code(c),origins=sort!(collect(passive[c])),attached[c].affected)
                for c in active if haskey(passive,c)]
    basis=NamedTuple[]
    queries=Dict{String,Int}()
    scores=NamedTuple[]
    ids=Dict{NamedTuple,Int}()
    rows=NamedTuple[]
    for trial in candidates
        (;vote,inputs,work)=trial
        (;problem,command,sources,values,ports,reference,guard,test)=vote
        b=get!(queries,problem) do
            origin=get!(origins,problem) do
                origin_class(groups,sources,ancestry)
            end
            push!(basis,(;problem,origin,inputs=collect(inputs),support=T.semantic_hash(sources)))
            length(basis)
        end
        origin=basis[b].origin
        outcomes=[values;reference]
        (isnothing(test) || test.masked) || push!(outcomes,test.constant)
        (;guaranteed,possible)=interpretations(outcomes,guard.observed,!isnothing(origin))
        possible>0 || error("Undistinguishable experiment")
        observed=get(attached,command,(;affected=0,used=()))
        live=!isnothing(origin) && trial_decision(ports,1)!=trial_decision(ports,nothing)
        affected=observed.affected+Int(live && isdisjoint(ancestry[origin],observed.used))
        score=(;guaranteed,affected,work)
        key=get!(ids,score) do
            push!(scores,score)
            length(scores)
        end
        push!(rows,(;basis=b,command=D.code(command),score=key,possible,reference,exploratory=iszero(guaranteed)))
    end
    defeated=dominated_by(scores)
    winner=nothing
    for (i,r) in pairs(rows)
        iszero(defeated[r.score]) || continue
        if isnothing(winner) || slots[candidates[i].vote.command]<slots[candidates[winner].vote.command]
            winner=i
        end
    end
    (;version=1,conditional="separate_complete",missing=0,companions,basis,scores,defeated,rows,winner)
end
