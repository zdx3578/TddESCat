# The action domain already owns the public menu, point partition and object
# inputs. Add only binding decisions indexed by the original proposal order.
function unavailable_offer(p,blocked)
    hasproperty(p,:control_refutation) && return :refuted_control
    hasproperty(p,:preflight_gap) && return :missing_required_queries
    hasproperty(p,:control_request) && return :control_proof
    hasproperty(p,:repair_request) && return :missing_repair
    p.unit==:unscored && return :unscored_literal
    p.source==:circuit && p.information<=0 && return :no_information
    haskey(blocked,p.question) && return blocked[p.question]
    if hasproperty(p,:survey_gate)
        return isnothing(p.survey_gate.failed) ? :missing_survey : :failed_survey
    end
    error("No exclusion reason for a blocked command")
end

function dispatch_inventory(ar,before,action;isolated=false)
    primary=findfirst(isequal(ar.choice),ar.candidates)
    !isnothing(primary) && ar.choice.ready && ar.choice.action==action && ar.choice.question in ar.served ||
        error("Primary service is missing from the candidate inventory")
    ready=Set(ar.ready)
    ranked=isempty(ar.ranking_ready) ? ready : Set(ar.ranking_ready)
    served=Set(ar.served)
    ar.choice.question in ranked || error("Unranked primary command")
    decisions=Symbol[]
    domain=Any[]
    readers=Set{String}()
    for (i,p) in enumerate(ar.candidates)
        push!(domain,[string(p.source),p.question,p.action,string(p.reason),p.ready])
        read=p.ready && p.question in served && p.action==action
        read && push!(readers,p.question)
        reason=if !p.ready
            unavailable_offer(p,ar.endpoint_blocked)
        elseif i==primary
            :selected
        elseif read
            p.question in ranked ? :shared_vote : :companion
        elseif p.question in ranked
            :lost_ranking
        else
            :deferred_round
        end
        push!(decisions,reason)
    end
    phase=get(ar,:phase_companion,nothing)
    companion=if !isnothing(phase)
        phase.action==action && phase.question ∉ readers && phase.question ∉ ar.ranking_ready ||
            error("An accompanying observation became a vote")
        push!(readers,phase.question)
        phase.question
    end
    served==readers || error("A paid reader has no available command")
    early=ar.precluded
    root=semantic_hash([before,domain,companion,parse_json(JSON.json(early))])
    return (;before,mode=isolated ? :isolated : :ordinary,root,primary,companion,decisions,early)
end

function seal_dispatch_inventory!(record,ar)
    version=get(record,"dispatch_inventory_version",0)
    version==0 && return
    version===1 || error("Unknown command inventory version")
    inventory=dispatch_inventory(ar,record["before_ref"],record["action"];isolated=haskey(record,"isolated_probe"))
    record["dispatch_inventory"]=inventory
    return nothing
end

function check_inventory_ticket(record,ticket)
    version=get(record,"dispatch_inventory_version",0)
    version===get(ticket,"dispatch_inventory_version",0) && version in (0,1) ||
        error("Changed command inventory protocol")
    if version==0
        !haskey(record,"dispatch_inventory") && !haskey(ticket,"inventory_root") ||
            error("Unregistered command inventory")
        return
    end
    inventory=record["dispatch_inventory"]
    ticket["inventory_root"]==semantic_hash(inventory) && inventory["before"]==record["before_ref"] &&
        inventory["mode"]==(haskey(record,"isolated_probe") ? "isolated" : "ordinary") ||
        error("Command eligibility changed on recovery")
end
