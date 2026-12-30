# Queries are issued by the original reader. Numeric sample positions
# become public receipt identities before a new search can be scheduled.
function observed_requests(k,reader)
    requests=NamedTuple[]
    search_mode() in (:no_discovery,:no_failure) && return requests
    index=k.dependencies
    space=("search-evidence",reader.anchor)
    ids=get(index.watches,(:interest,space,1,reader.command),())
    waiting=Dict{String,String}()
    for id in ids
        id in index.invalid && continue
        owner=index.owners[id]
        isdisjoint(owner.reads,index.invalid) && issubset(owner.reads,reader.reads) || continue
        waiting[owner.origin.problem]=id
    end
    for (j,r) in pairs(get(reader,:rows,()))
        r.status=="known" && isempty(waiting) && continue
        # The role and the exact protected members are the identity.
        # Neither the candidate port nor its expected value is a key.
        problem=semantic_hash((reader.anchor,reader.command,r.prior,r.sites))
        old=get(waiting,problem,nothing)
        isnothing(old) && r.status=="known" && continue
        condition=r.status=="known" ? "available" :
            r.status=="withdrawn" ? "authorization" :
            r.status=="inapplicable" ? "guard" :
            r.status=="inseparable" ? "distinction" :
            r.status=="missing_read" ? "prerequisite" : "observation"
        conflict=String[]
        if !isnothing(r.conflict)
            for i in r.conflict
                i in 1:length(reader.reads)-1 || error("Unobserved search witness")
                push!(conflict,reader.reads[i+1])
            end
        end
        push!(requests,(;row=j,problem,r.status,condition,conflict,old))
    end
    requests
end

# An interest wakes the original consumer. It cannot serve as a proof or
# invalidate that consumer merely because an unrelated fact was observed.
function settle_requests!(k,issue,reader,after,event)
    results=NamedTuple[]
    space=("search-evidence",issue.anchor)
    bank=k.constructions
    for request in issue.requests
        r=reader.rows[request.row]
        problem=request.problem
        prior=request.old
        if !isnothing(prior)
            haskey(bank.search_frontiers,prior) || error("Unbound search interest")
            delete!(bank.search_frontiers,prior)
            forget_consumer!(k.dependencies,prior)
        end
        if request.condition=="available"
            tested=length(r.sites)
            correct=count(i->GeneratedReads.ink(last(after.frames),i)==r.value,r.sites)
            push!(results,(;problem,prior,status=correct==tested ? "supported" : "refuted",tested,correct))
        elseif search_mode()!=:no_retention
            body=(;problem,issue.anchor,issue.command,source=event,request.condition,request.conflict)
            seal=semantic_hash(body)
            id="search-wait/"*seal
            origin=(;kind=:search_wait,problem,source=event)
            register_consumer!(k.dependencies,id,origin;reads=[issue.reads;event],
                watches=[(;kind=:interest,space,pattern=(issue.command,problem))])
            bank.search_frontiers[id]=(;body,seal)
            push!(results,(;problem,prior,status="waiting",id))
        end
    end
    results
end

struct SearchWithdrawal
    kind::Symbol
    origin::String
    ids::Vector{String}
end

function search_step!(k,s,e::SearchWithdrawal)
    e.kind==:withdrawal && e.origin==s.prefix && s.phase==:after &&
        !isempty(e.ids) && allunique(e.ids) || throw(ArgumentError("Invalid search withdrawal"))
    slot="withdrawal/"*e.origin
    bank=k.constructions
    history=get(bank.search_events,slot,nothing)
    material=(;e.ids,s.anchor,s.prefix,s.build,s.catalog)
    if !isnothing(history)
        history.material==material || throw(ArgumentError("Rewritten withdrawal"))
        return deepcopy(history.result)
    end
    all(id->id in s.permissions || (haskey(k.dependencies.owners,id) &&
        k.dependencies.owners[id].origin.kind==:search_use &&
        k.dependencies.owners[id].origin.source in s.permissions),e.ids) ||
        throw(ArgumentError("Unrelated search withdrawal"))
    effect=revalidate_consumers!(k.dependencies;withdrawn=e.ids)
    for id in effect.isolated
        delete!(bank.search_frontiers,id)
    end
    result=(;status=:withdrawn,effect...)
    bank.search_events[slot]=deepcopy((;material,result))
    result
end
