# Restrict a generated count by the legal completions of the signed finite
# program. No names of roots, historical target columns or later images are
# needed. A missing completion can add to the unpaid count only.
function revision_fibres(issued)
    p=issued.proof.program
    visible=findall(==(0),p.sig.available)
    fibres=Dict{Tuple,Vector{Vector{Int}}}()
    for row in p.domain
        key=Tuple(finite_pattern(p.language,p.sig.inputs[visible],row[visible]))
        values=execute_finite(p,row)
        push!(get!(Vector{Vector{Int}},fibres,key),isnothing(values) ? zeros(Int,length(p.roots)) : values)
    end
    [(g.weights,fibres[Tuple(g.key)]) for g in issued.plan.groups]
end

function revision_interval(fibres,ports)
    lower=upper=0
    for (weight,values) in fibres
        a,b=extrema(sum(row[n] for n in ports) for row in values)
        lower+=weight*a
        upper+=weight*b
    end
    lower,upper
end

function revision_answer(kind=:open,expected=nothing;ports=Int[],inputs=Int[],trials=0,candidates=Int[])
    (;kind,ports,inputs,expected,trials,candidates)
end

# Try a one-slot change of the existing projection. The result must fit
# *all* earlier examples, cover this visible query and have a unique
# admissible prediction. Multiple hypotheses for a value do not add votes.
function revision_replacement(item,query,lower,upper)
    lower==upper && return revision_answer(:forced,lower)
    trials=0
    proposals=Dict{Int,Vector{Int}}()
    for i in eachindex(item.ports),p in 1:length(query)-1
        p in item.ports && continue
        trials+=1
        ports=copy(item.ports)
        ports[i]=p
        chosen=[1;ports .+ 1]
        key=Tuple(query[chosen])
        -1 in key && continue
        seen=Dict{Tuple,Int}()
        valid=true
        for (row,target) in zip(item.rows,item.target)
            pattern=Tuple(row[chosen])
            if -1 in pattern || get!(seen,pattern,target)!=target
                valid=false
                break
            end
        end
        valid && haskey(seen,key) && lower<=seen[key]<=upper || continue
        get!(proposals,seen[key],ports)
    end
    candidates=sort!(collect(keys(proposals)))
    length(candidates)==1 || return revision_answer(;trials,candidates)
    expected=only(candidates)
    ports=proposals[expected]
    revision_answer(:projection,expected;ports,inputs=query[[1;ports .+ 1]],trials,candidates)
end

# Check the sum over the same completions, rather than summing independent
# maxima. Inspect pairs and the whole requested set. If only a joint
# contradiction is known, no individual is singled out as its cause.
function revision_joint(fibres,values)
    ports=sort!(collect(keys(values)))
    length(ports)>1 || return nothing
    function conflict(subset)
        lower,upper=revision_interval(fibres,subset)
        proposals=Int[values[n] for n in subset]
        lower<=sum(proposals)<=upper ? nothing : (;subset,proposals,lower,upper)
    end
    length(ports)>2 || return conflict(ports)
    for j in 2:length(ports),i in 1:j-1
        denied=conflict(Int[ports[i],ports[j]])
        isnothing(denied) || return denied
    end
    conflict(ports)
end

function screen_revisions(calls,issued,active,query)
    any(c->c.purpose===:aggregate,calls) || return (;calls,challenges=NamedTuple[])
    fibres=revision_fibres(issued)
    selected=Dict{Int,Int}()
    excluded=Dict{Int,NamedTuple}()
    for c in calls
        c.purpose===:aggregate || continue
        for n in c.members
            !haskey(selected,n) && !haskey(excluded,n) || error("Duplicate aggregate candidate")
            lower,upper=revision_interval(fibres,(n,))
            if lower<=c.expected<=upper
                selected[n]=c.expected
            else
                answer=lower==upper ? revision_answer(:forced,lower) :
                    revision_replacement(active[c.id],query(c.id,n),lower,upper)
                excluded[n]=(;reason=:single,subset=[n],proposals=[c.expected],lower,upper,answer)
            end
        end
    end
    while true
        denied=revision_joint(fibres,selected)
        isnothing(denied) && break
        for n in denied.subset
            delete!(selected,n)
            excluded[n]=(;reason=:joint,denied...,answer=revision_answer())
        end
    end
    # A speculative change cannot suppress an already admissible reader.
    # Discard incompatible alternatives rather than clipping their values.
    for n in sort!(collect(keys(excluded)))
        challenge=excluded[n]
        a=challenge.answer
        isnothing(a.expected) && continue
        selected[n]=a.expected
        if !isnothing(revision_joint(fibres,selected))
            delete!(selected,n)
            answer=revision_answer(;a.trials,a.candidates)
            excluded[n]=merge(challenge,(;answer))
        end
    end
    live=NamedTuple[]
    challenges=NamedTuple[]
    for c in calls
        if c.purpose!==:aggregate
            push!(live,c)
            continue
        end
        members=Int[]
        for n in c.members
            if haskey(excluded,n)
                push!(challenges,merge(c,(;members=[n]),excluded[n]))
            else
                push!(members,n)
            end
        end
        isempty(members) || push!(live,merge(c,(;members)))
    end
    (;calls=live,challenges)
end
