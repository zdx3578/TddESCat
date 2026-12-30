# Compare a *fixed* input, member set and duty. Appending an edit can split
# a class and reveal a column. Give the old reader all the resulting aliases
# of every column it could already read, even if the old representative was
# different. A different address or a changed pixel alone is not a new map.
function reach_outcomes(old,current,without_inputs,without_all,opened_values)
    image(v)=sort!(unique(v))
    before,now,masked,withdrawn=image(old),image(current),image(without_inputs),image(without_all)
    added=setdiff(now,before,withdrawn,masked)
    # The single-deletion solutions are the fibres of the *whole* image,
    # including old paths. Count equivalent substitutes without a quadratic
    # enumeration of identical projections.
    counts=Dict{Int,Int}()
    for value in current
        counts[value]=get(counts,value,0)+1
    end
    replaceable=count(v->counts[v]>1,opened_values)
    kind=if !isempty(added)
        isempty(before) && isempty(withdrawn) ? "new_domain" : "new_result"
    elseif length(now)==1 && length(before)>1 && length(withdrawn)>1
        "decidable"
    else
        "equivalent"
    end
    (;kind,before,current=now,without_inputs=masked,without_all=withdrawn,added,replaceable)
end

function trigger_for(failed,new,mode)
    failed && !(mode==:no_failure && new) ? "failure" : new ? "opportunity" : "exploration"
end
masked_trigger(mode,trigger)=mode==:no_discovery || mode==:no_failure && trigger=="failure" ||
    mode==:no_opportunity && trigger=="opportunity"

function scope_at(blocks,cut)
    # Reconstruct the old quotient once per cut, including the old members
    # which are no longer the first address of their class.
    leaders=Dict{Vector{Int},Int}()
    unchanged=BitSet()
    visible=BitSet([0])
    for b in blocks
        prefix=b.answers[1:cut]
        all(iszero,prefix) && continue
        k=first(b.sites)
        push!(visible,k)
        if haskey(leaders,prefix)
            delete!(unchanged,leaders[prefix])
        else
            leaders[prefix]=k
            push!(unchanged,k)
        end
    end
    (;representatives=push!(BitSet(values(leaders)),0),unchanged,visible)
end

const REACH="experiment-search/eligibility/"

function reach_index(d,book,blocks,matches,mode,groups)
    retained=mode ∉ (:no_retention,:shadow,:no_discovery)
    previous=Dict{Int,Vector{NamedTuple}}()
    if retained
        for (slot,s) in Iterators.reverse(pairs(d.samples))
            cursor=get(book.stats,REACH*s.event,nothing)
            isnothing(cursor) && continue
            cursor.slot==slot && cursor.before==s.before && cursor.event==s.event ||
                error("Crossed search snapshot")
            for key in cursor.eligible
                push!(get!(Vector{NamedTuple},previous,key),cursor)
            end
        end
    end
    (;d,book,blocks,matches,groups,previous,retained,views=Dict{Int,NamedTuple}())
end

# A shared site or button alone does not identify a question. Recover the
# last *eligible* occurrence of this exact whole command, role and prior.
# Intervening unrelated dispatches confer no eligibility. A split cannot
# be reversed by going back farther in a refining partition.
function previous_scope(request,c)
    (;index,sites,prior,indices,answers)=request
    site=first(sites)
    for cursor in get(index.previous,D.code(c),())
        slot=cursor.slot
        cut=slot-1
        n=searchsortedlast(indices,cut)
        n>0 && any(!=(prior),view(answers,1:n)) || break
        D.ink(index.d.samples[slot].frame,site)==prior || continue
        visible=get!(index.views,cut) do
            scope_at(index.blocks,cut)
        end
        site in visible.unchanged || break
        return (;visible,n,previous=(;cursor.before,cursor.event,slot,cursor.seal))
    end
    nothing
end

function reach_basis(request,c)
    scope=previous_scope(request,c)
    isnothing(scope) && return nothing
    get!(request.by_slot,scope.previous.slot) do
        solve_reach_basis(request,scope)
    end
end

function solve_reach_basis(request,scope)
    (;index,indices,answers,ports)=request
    (;visible,n,previous)=scope
    # Solve again without the new labelled rows and, separately, with
    # those rows but without any new column. These are not the selected
    # old program, nor a test of its name.
    earlier=n==length(indices) ? ports : index.matches(view(indices,1:n),view(answers,1:n))
    old=intersect(earlier,visible.representatives)
    without_inputs=intersect(ports,visible.visible)
    without_all=intersect(earlier,visible.visible)
    opened=setdiff(ports,visible.visible)
    samples=index.d.samples
    sources=String[samples[i].event for i in indices]
    support=String[]
    if n<length(sources)
        known=Set(T.confirmation_group(index.groups,s) for s in view(sources,1:n))
        if nothing ∉ known
            for s in view(sources,n+1:length(sources))
                g=T.confirmation_group(index.groups,s)
                if !isnothing(g) && g ∉ known
                    push!(known,g)
                    push!(support,s)
                end
            end
        end
    end
    (;previous,old,without_inputs,without_all,opened,earlier,support,n)
end

function reach_proof(d,c,basis,ports)
    if isnothing(basis)
        return (;kind="unknown")
    end
    values_at(ps)=Int[k==0 ? G.at(d.frame,c[2:3]...) : D.ink(d.frame,k) for k in ps]
    r=reach_outcomes(values_at(basis.old),values_at(ports),values_at(basis.without_inputs),
        values_at(basis.without_all),values_at(basis.opened))
    # Reuse the first two routes to each result as deletion witnesses. A
    # whole class of aliases shares one output and cannot cast more votes.
    paths=Dict{Int,Vector{Int}}()
    for (k,v) in zip(ports,values_at(ports))
        options=get!(Vector{Int},paths,v)
        length(options)<2 && push!(options,k)
    end
    alternatives=NamedTuple[]
    for (k,v) in zip(basis.opened,values_at(basis.opened))
        options=paths[v]
        other=first(options)!=k ? first(options) : length(options)>1 ? last(options) : nothing
        start=findfirst(s->haskey(s.writes,k),d.samples)
        !isnothing(start) && start>=basis.previous.slot || error("Unbound new projection")
        push!(alternatives,(;port=k,value=v,appeared=d.samples[start].event,other))
    end
    count(p->!isnothing(p.other),alternatives)==r.replaceable || error("Changed substitute")
    # Never use an overlapping or unconfirmed repeat as evidence of a new decision.
    kind=r.kind=="decidable" && isempty(basis.support) ? "unconfirmed" : r.kind
    (;r...,kind,basis.previous,opened=collect(basis.opened),alternatives,
      without_rows=sort!(unique(values_at(basis.earlier))),basis.support,previous_rows=basis.n,paths=length(ports))
end

# Replaying a copy on the old rows verifies the identity only on its
# image. A constant and an identity can agree on every old use and part
# company on this one. The new result is then an experiment, not a licence.
const SPLIT="experiment-search/separation/"

function image_guard(d,c,request,ports,problem,mode)
    (;indices,answers,index)=request
    exact=findall(j->d.samples[indices[j]].command==c,eachindex(indices))
    observed=sort!(unique(answers[exact]))
    image=sort!(unique(answers))
    constant=length(image)==1 ? only(image) : nothing
    emissions=Dict{Int,Vector{Int}}()
    for k in ports
        v=k==0 ? G.at(d.frame,c[2:3]...) : D.ink(d.frame,k)
        push!(get!(Vector{Int},emissions,v),k)
    end
    values=sort!(collect(keys(emissions)))
    outside=setdiff(values,image)
    inside=intersect(values,observed)
    unsupported=setdiff(values,inside,outside)
    # Separate support for the whole command from equality obtained by
    # pooling all clicks. New coordinates cannot inherit another click's use.
    role=isempty(exact) ? "transport" : "observed"
    guard=(;image,observed,inside,unsupported,outside,role,constant)
    (isnothing(constant) || isempty(outside)) && return (;guard,test=nothing)
    experiments=NamedTuple[]
    for v in outside
        key=T.semantic_hash((problem,c,constant,v))
        prior=index.retained ? get(index.book.stats,SPLIT*key,nothing) : nothing
        push!(experiments,(;key,value=v,ports=sort(emissions[v]),previous=prior))
    end
    # All distinct deterministic outcomes partition the same observation.
    # Every incompatible pair is eliminated by any complete response,
    # including a mixed group or a value outside both proposed extensions.
    outcomes=sort!([constant;outside])
    pairs=length(outcomes)*(length(outcomes)-1)÷2
    fresh=!isempty(exact) && any(e->isnothing(e.previous),experiments)
    support=String[d.samples[indices[j]].event for j in exact]
    test=(;constant,outside,experiments,support,fresh,pairs,
           masked=mode==:no_discovery || (mode==:no_opportunity && fresh),authority=false)
    (;guard,test)
end

function guarded_reach(reach,guard)
    reach.kind in ("new_domain","new_result","decidable") || return reach
    values=reach.kind=="decidable" ? reach.current : reach.added
    admitted=intersect(values,guard.inside)
    kind=!isempty(admitted) ? reach.kind : isempty(guard.observed) ? "transport" : "outside"
    (;reach...,kind,projection=reach.kind,admitted)
end

function motivation(d,c,request,ports,conflict,mode,problem)
    (;guard,test)=image_guard(d,c,request,ports,problem,mode)
    reach=guarded_reach(reach_proof(d,c,reach_basis(request,c),ports),guard)
    failed=!isempty(conflict)
    new=reach.kind in ("new_domain","new_result","decidable") || !isnothing(test) && test.fresh
    trigger=trigger_for(failed,new,mode)
    (;trigger,legacy_trigger=failed ? "failure" : "opportunity",reach,guard,test)
end

# These measurements have no vote. Where the same member was consumed by
# another prediction, that receipt remains its only source of payment.
function observe_extensions(order,groups,event,after,boundary)
    group=T.confirmation_group(groups,event)
    overlap=!isnothing(group) && any(r->T.confirmation_group(groups,r)==group,order.reads)
    trials=NamedTuple[]
    for t in order.frontier.extensions
        t.command==order.selected && !t.masked || continue
        issubset(t.support,order.reads) && !t.authority && !isempty(t.outside) ||
            error("Detached extension test")
        role=if order.served && t.problem==order.choice.problem
            "ballot"
        elseif hasproperty(order,:predictions) && any(r->r.problem==t.problem,order.predictions.rows)
            "prediction"
        else
            "passive"
        end
        separation=nothing
        actual=Int[]
        verdict="unobserved"
        errors=Int[]
        if boundary=="continuous"
            # Full extension support includes the validation rows used for
            # the button-level fit as well as exact-command examples.
            basis=T.assess_source_independence(groups,event,t.sources)
            separation=overlap ? "overlap" : string(basis.status)
            actual=Int[D.ink(last(after.frames),k) for k in t.sites]
            errors=Int[count(!=(v),actual) for v in [t.constant;t.outside]]
            verdict=iszero(first(errors)) ? "constant" : any(iszero,errors) ? "copy" :
                allequal(actual) ? "neither" : "split"
        end
        push!(trials,(;t.problem,role,separation,actual,errors,verdict,credit=false))
    end
    trials
end

function keep_extensions!(book,order,event)
    cursor=(;event,order.before,order.seal)
    for t in order.frontier.extensions
        t.masked && continue
        for e in t.experiments
            get!(book.stats,SPLIT*e.key,cursor)
        end
    end
end
