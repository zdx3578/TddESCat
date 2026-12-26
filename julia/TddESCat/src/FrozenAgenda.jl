# The frozen evaluator deliberately has no live worker. This path is
# also an independent reference for same-input native comparisons.
function frozen_domain(admissible,competing,grouped,priority,service_ready,service_index,comparison_inputs)
    scopes=sort!(unique(p.comparison_scope for p in admissible if competing(p)))
    rotate_scopes!(scopes,admissible,get(comparison_inputs,:scope_rotation_version,0);eligible=competing)
    scope=scopes[mod1(service_index+1,length(scopes))]
    eligible(p)=p.comparison_scope==scope && competing(p)
    leaders=Dict{PublicActionKey,NamedTuple}()
    counts=Dict{PublicActionKey,Int}()
    for p in admissible
        eligible(p) || continue
        key=action_key(p.action)
        if !haskey(leaders,key) || offer_choice_rank(p)>offer_choice_rank(leaders[key])
            leaders[key]=p
        end
    end
    # Binding depends on this round's readiness, never just the command.
    plans=Dict{PublicActionKey,NamedTuple}()
    function service_for(key)
        get!(plans,key) do
            planning_service(grouped[key],leaders[key],service_ready)
        end
    end
    for (key,leader) in leaders
        compatible=comparison_inputs.compatible
        counts[key]=service_vote_count(grouped[key],leader,priority,service_ready;
            compatible,plan=compatible ? service_for(key) : nothing)
    end
    keys_in_order=sort!(collect(keys(leaders)))
    (;scope,scopes,leaders,counts,plans,keys_in_order,diagrams=0)
end

frozen_service_order(commands,scores,counts)=
    sortperm(eachindex(commands);by=i->(-scores[i],-counts[commands[i]],commands[i]))
