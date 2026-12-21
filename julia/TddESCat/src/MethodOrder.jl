# Learn a search order, not a filter. Only a pair of completed trials
# differing in one grammar choice can change its priority. Unknown trials
# retain their place and every production remains available.
function learn_method_order(learned,previous,cohort,strategies)
    missing=(;status=:insufficient_history)
    learned.status==:generated && !isnothing(previous) && haskey(previous,"discovery") || return missing
    earlier=previous["discovery"]
    earlier["learning"]=="generated" && previous["phase"]=="settled" || return missing
    fields=(:event,:group,:before,:prior_group)
    all(s->all(k->!isnothing(get(s,k,nothing)),fields),strategies) || return missing
    blocked=Set(getproperty(s,k) for s in strategies for k in fields)
    preferences=Dict{String,String}()
    witnesses=NamedTuple[]
    grammar=Dict("quantifier"=>("any","all"),"recovery"=>("strategy","requirement"))
    for (problem,item) in zip(previous["preservation_problems"],earlier["methods"])
        problem["cohort"]==item["cohort"] || error("Discovery changed its target")
        problem["cohort"]==cohort && continue
        audit=item["audit"]
        audit["status"]=="verified" && audit["definition"]==learned.definition || continue
        sources=problem["strategies"]
        (isempty(sources) || any(s->any(k->isnothing(get(s,k,nothing)) || s[k] in blocked,
            ("event","group","before","prior_group")),sources)) && continue
        # New records learn from the actual winning path and one-field
        # siblings. A historical default-order replay remains a different arm.
        pair=get(audit,"pairs",nothing)
        paths=isnothing(pair) && get(audit,"primary",nothing)=="learned_order" ?
            audit["rewrite"]["reference_paths"] : audit["paths"]
        accepted=findall(p->p["accepted"]===true,paths)
        length(accepted)==1 && only(accepted)==length(paths) || continue
        winner=last(paths)["program"]
        for field in ("quantifier","recovery")
            winner[field] in grammar[field] || continue
            loser=findfirst(paths) do p
                trial=p["program"]
                p["accepted"]===false && trial[field] in grammar[field] && trial[field]!=winner[field] &&
                    keys(trial)==keys(winner) && all(k->k==field || trial[k]==winner[k],keys(winner))
            end
            probe=nothing
            if !isnothing(pair)
                peer=only(a for a in pair["alternatives"] if a["field"]==field)
                peer["accepted"]===false || continue
                peer["alternative"] in grammar[field] && peer["alternative"]!=winner[field] &&
                    peer["attempt"]==loser && peer["mode"]==(isnothing(loser) ? "after_freeze" : "primary") ||
                    error("Changed one-field comparison")
                probe=(;seal=pair["seal"],mode=peer["mode"],alternative=peer["alternative"])
            elseif isnothing(loser)
                continue
            end
            preferred=get!(preferences,field,winner[field])
            preferred==winner[field] || return (;status=:incompatible)
            witness=(;cohort=item["cohort"],events=[s["event"] for s in sources],
                field,accepted=only(accepted),rejected=loser,preferred)
            push!(witnesses,isnothing(probe) ? witness : merge(witness,(;probe)))
        end
    end
    isempty(witnesses) && return missing
    material=(;version=1,method=learned.definition,window=previous["id"],witnesses)
    return (;status=:generated,material,definition=semantic_hash(material))
end

function ordered_productions(order,field,choices)
    isnothing(order) && return choices
    order.status==:generated && semantic_hash(order.material)==order.definition ||
        error("Search order changed after learning")
    prefer=unique([r.preferred for r in order.material.witnesses if r.field==field])
    isempty(prefer) && return choices
    at=findfirst(x->string(x)==only(prefer),choices)
    isnothing(at) && error("Search order referred to an unknown production")
    return (choices[at],(x for x in choices if x!=choices[at])...)
end

function order_comparison(order,measured,baseline)
    order.status==:generated || return (;order.status)
    run=measured.proof
    same_result=if isnothing(baseline.solution) || isnothing(run.solution)
        nothing
    else
        baseline.solution.cover==run.solution.cover
    end
    return (;order,run.status,run.paths,run.executions,run.work,measured.elapsed_ns,same_result,
        reference_paths=baseline.paths)
end
