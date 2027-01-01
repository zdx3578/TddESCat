# Only paid sessions are durable. A prospective copy may be replaced on
# an unsent decision. A sealed order has to pass the ordinary dispatcher.
mutable struct ReverseJournal
    current::Session
    pending::Union{Nothing,NamedTuple}
end
ReverseJournal(o::Switches)=ReverseJournal(Session(o),nothing)

function configuration(spec)
    spec isa AbstractDict && Set(keys(spec))==Set(["numerical","goal","structural","work","readers"]) ||
        throw(ArgumentError("Incomplete reverse experiment configuration"))
    Switches((spec[k] for k in ("numerical","goal","structural","work","readers"))...)
end

function protocol(config)
    haskey(config,"reverse_experiment") || return nothing
    get(config,"search_experiment_version",nothing)===1 &&
        get(config,"search_experiment_mode",nothing)=="full" &&
        get(config,"step_review_version",nothing)===1 &&
        get(config,"source_route_version",nothing)===1 ||
        throw(ArgumentError("Directed experiments require an active reviewed search session"))
    flags(configuration(config["reverse_experiment"]))
end

function fields(config,restored)
    settings=protocol(config)
    isnothing(settings) && return (;)
    journal=isnothing(restored) ? ReverseJournal(configuration(config["reverse_experiment"])) :
        restored.state.reverse_journal
    flags(journal.current.options)==settings || error("Changed experiment switches")
    (;reverse_journal=journal)
end

function preview(journal,d,commands,obs,build,remaining,invalid)
    menu=sort!(unique(Cmd[c for c in commands if T.GeneratedRoutes.admissible(c,obs)]))
    isempty(menu) && return nothing
    # No provisional inference can change the previous paid world.
    active=deepcopy(journal.current)
    plan=prepare!(active,d,menu,build,remaining;invalid)
    (;active,plan)
end

# No execution closure, in-memory solver, candidate universe or foreign
# result is required to restore a pending confirmation.
function minimal(issued)
    (;order,graphs,plan)=issued
    data=plan.payload
    isnothing(data) && return issued
    (;fit,ranking,ticket,p,commands)=data
    retained=[r for r in fit.rules if r.side==:revision && r.command==order.selected]
    scores=Dict(order.selected=>ranking.tickets[order.selected])
    payload=(;ticket,p,commands,fit=(;rules=retained),
        ranking=(;ranking.rows,tickets=scores))
    (;order,graphs,plan=(;plan.seal,plan.header,payload))
end

function issue!(journal,preview,d,ar,contracts)
    (;active,plan)=preview
    # A late offer by another supplier can bring an unlisted click.
    # Keep it as outside this comparison; no post hoc reforecast.
    selected=T.action_key(ar.choice.action)
    if selected ∉ plan.header.menu
        !any(p->hasproperty(p,:reverse_probe),contracts) || error("Vote outside prepared menu")
        journal.pending=nothing
        record=(;plan.header,selected,status="outside_menu")
        return (;record...,seal=T.semantic_hash(record))
    end
    issued=minimal(commit!(active,plan,d,ar,contracts))
    record=(;plan.header,issued.order,status="frozen")
    signed=(;record...,seal=T.semantic_hash(record))
    journal.pending=(;active,issued,signed)
    signed
end

function check_record(journal,record,before,cmd,arb;invalid=Set{String}())
    h=record.header
    record.seal==T.semantic_hash(Base.structdiff(record,(;seal=nothing))) &&
        flags(journal.current.options)==h.options && before==h.before ||
        error("Wrong directed record")
    if record.status=="outside_menu"
        isnothing(journal.pending) && cmd==record.selected && cmd ∉ h.menu &&
            !any(c->hasproperty(c,:reverse_probe),arb.contracts) || error("Unbound late proposal")
        return nothing
    end
    b=journal.pending
    !isnothing(b) && b.signed==record && b.issued.order==record.order &&
        b.issued.plan.header==h || error("Stale directed ticket")
    authorize(b.active,b.issued,before,cmd,arb;invalid)
    b
end

function check_owner(state,record,before,cmd,arb;invalid=Set{String}())
    enabled=hasproperty(state,:reverse_journal) && haskey(record,"search_experiment")
    enabled==haskey(record,"reverse_experiment") || error("Missing or unsolicited directed vote")
    if !enabled
        hasproperty(arb,:contracts) && any(c->hasproperty(c,:reverse_probe),arb.contracts) &&
            error("Unbound directed service")
        return
    end
    check_record(state.reverse_journal,record["reverse_experiment"],before,cmd,arb;invalid)
end

function receipt!(journal,record,entry,resulting,arb)
    (;event,observation)=resulting
    before=entry.event["event_id"]
    cmd=T.action_key(event["action"])
    event["completion"]=="confirmed" && event["before_ref"]==before && event["action"]==observation.action ||
        error("Unconfirmed experiment")
    recovery=check_record(journal,record,before,cmd,arb)
    isnothing(recovery) && return (;event=event["event_id"],selected=cmd,status="outside_menu",served=false)
    prior=entry.observation
    boundary=T.receipt_query_boundary(prior,observation).history
    delta=T.AdjacentEffects.action_frame_diff(event["event_id"],before,cmd,last(prior.frames),
        observation.frames;boundary,menu=prior.available_actions)
    receipt=pay!(recovery.active,recovery.issued,delta,arb)
    journal.current=recovery.active
    journal.pending=nothing
    receipt
end
