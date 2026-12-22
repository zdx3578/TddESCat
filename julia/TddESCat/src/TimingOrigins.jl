# Keep RESET in the evidence path. It is a conditioning picture and
# cannot supply an intervention. Only an original confirmed RESET with
# the same child, request, frame and public session has this exception.
const TIMING_ORIGIN_VERSION=1

function timing_initial(store,ref,child;frame=nothing)
    isnothing(ref) && return nothing
    prior=experiment_event(store,ref)
    prior["action"]["id"]===0 || return nothing
    event=experiment_event(store,child)
    id=prior["command_ref"]
    prior["action"]==Dict("id"=>0) && prior["sequence"] isa Int &&
        command_id(prior["sequence"])==id && event["before_ref"]==ref &&
        event["sequence"]>prior["sequence"] && event["action"]["id"] isa Int && 1<=event["action"]["id"]<=6 &&
        event["intervention_group"]==prior["intervention_group"] &&
        event["version_refs"]["game"]==prior["version_refs"]["game"] ||
        error("Unbound timing initial condition")
    command=read_json(store_path(store,"commands",id*".json"))
    command["kind"]=="reset" && command["path"]=="/api/cmd/RESET" &&
        command["command_id"]==id && command["event_id"]==ref &&
        command["completion"]=="confirmed" && command["sequence"]==prior["sequence"] &&
        content_hash(codeunits(command["request_body"]))==command["request_sha256"] ||
        error("Invalid timing RESET command")
    obs=checked_receipt(store,command)
    prior==event_record(command,obs) && (isnothing(frame) || last(obs.frames)==frame) ||
        error("Timing RESET differs from the original public image")
    return (;event=ref,child,sequence=prior["sequence"],request=prior["request_sha256"],
        response=prior["response_blob"])
end

function verify_timing_initial(store,contract)
    initial=get(contract,:initial,nothing)
    isnothing(initial) && return
    initial==timing_initial(store,initial.event,initial.child) ||
        error("Changed timing RESET binding")
    return nothing
end

function timing_interventions(groups,event,sources,initial)
    # If the public group table itself assigns a group, it must still be
    # checked. No ungrouped ordinary predecessor may disappear.
    if !isnothing(initial) && isnothing(confirmation_group(groups,initial.event)) &&
            !isempty(sources) && first(sources)==initial.event
        initial.event!=event && length(sources)>=2 && sources[2]==initial.child &&
            count(==(initial.event),sources)==1 || error("Misplaced timing boundary")
        sources=@view sources[2:end]
    end
    return string(assess_source_independence(groups,event,sources).status)
end
