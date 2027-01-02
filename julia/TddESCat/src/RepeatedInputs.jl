# Index immutable public responses, including the last action of an episode.
# Only a confirmation extends the index. No mutable solver state is a key.
mutable struct RepeatedInputs
    last::Union{Nothing,String}
    input::Union{Nothing,String}
    segment::Int
    events::Dict{String,NamedTuple}
    by_input::Dict{String,Dict{PublicActionKey,Vector{String}}}
end

RepeatedInputs()=RepeatedInputs(nothing,nothing,0,Dict(),Dict())

function record_repeat_input!(index,event)
    ref=event["event_id"]
    event["completion"]=="confirmed" && event["before_ref"]==index.last &&
        !haskey(index.events,ref) || error("Discontinuous or duplicate public input")
    command=action_key(event["action"])
    if iszero(first(command))
        index.segment+=1
    else
        isnothing(index.input) && error("Missing initial response")
        commands=get!(Dict{PublicActionKey,Vector{String}},index.by_input,index.input)
        push!(get!(Vector{String},commands,command),ref)
    end
    response=event["response_blob"]
    index.events[ref]=(;before=index.last,input=index.input,command,response,index.segment)
    index.input=response
    index.last=ref
end

# A resumed run and a series of isolated experiments can each advance by
# multiple receipts. Follow predecessor links only up to the current input.
function sync_repeat_inputs!(index,store,event)
    index.last==event["event_id"] && return
    pending=Any[event]
    while last(pending)["before_ref"]!=index.last
        ref=last(pending)["before_ref"]
        isnothing(ref) && error("Missing replay predecessor")
        prior=read_json(store_path(store,"events",ref*".json"))
        prior["event_id"]==ref && prior["sequence"]<last(pending)["sequence"] ||
            error("Invalid replay predecessor")
        push!(pending,prior)
    end
    for row in Iterators.reverse(pending)
        record_repeat_input!(index,row)
    end
end

function repeat_input_proof(index,store,current_level)
    isnothing(index) && return nothing
    known=get(index.by_input,index.input,nothing)
    isnothing(known) && return nothing
    rows=NamedTuple[]
    for command in sort!(collect(keys(known)))
        sources=known[command]
        response=index.events[first(sources)].response
        all(ref->index.events[ref].response==response,sources) || continue
        outcome=parse_json(String(read_blob(store,response)))
        loss=outcome["state"]=="GAME_OVER" && outcome["levels_completed"]==current_level
        push!(rows,(;command,sources=copy(sources),response,loss))
    end
    isempty(rows) ? nothing : (;version=1,before=index.last,index.input,rows)
end

# Return a witness only for an entire contiguous test already reproduced
# from this exact public input in different episodes. A conflicting result
# on ANY leg, a fresh probe or a paid continuation keeps its authority.
function witnessed_history(index,ticket)
    isnothing(index) && return nothing
    isempty(response_field(ticket,:events)) &&
        isnothing(response_field(ticket,:probe)) &&
        isnothing(response_field(ticket,:controlled_requirement)) || return nothing
    steps=response_field(ticket,:steps)
    length(steps)>1 || return nothing
    ref=response_field(ticket,:source)
    refs=String[]
    for step in Iterators.reverse(steps)
        row=get(index.events,ref,nothing)
        isnothing(row) && return nothing
        first(row.command)>0 && join(row.command,":")==first(step) || return nothing
        occurrences=index.by_input[row.input][row.command]
        all(e->index.events[e].response==row.response,occurrences) || return nothing
        push!(refs,ref)
        ref=row.before
    end
    reverse!(refs)
    first_input=index.events[first(refs)]
    first_input.input==index.input || return nothing
    for lastref in index.by_input[index.events[last(refs)].input][index.events[last(refs)].command]
        index.events[lastref].segment==first_input.segment && continue
        alternative=String[]
        other=lastref
        for e in Iterators.reverse(refs)
            actual=get(index.events,other,nothing)
            expected=index.events[e]
            !isnothing(actual) && actual.command==expected.command && actual.input==expected.input &&
                actual.response==expected.response || break
            push!(alternative,other)
            other=actual.before
        end
        length(alternative)==length(refs) || continue
        return (;ticket=response_field(ticket,:id),model=response_field(ticket,:model_ref),
            column=response_field(ticket,:column),source=refs,reproduction=reverse!(alternative))
    end
    return nothing
end

# Repeating a terminal loss cannot test a continuous-effect reader under
# the observed outcome. Prefer another command when the only ready users
# are optional observations. Keep controls and active measurements intact.
function optional_observation(p)
    p.source in (:intervention,:base) && !p.control && !p.unvisited && p.unit==:observation || return false
    any(key->hasproperty(p,key),(:operational_probe,:endpoint_repetition,:generated_probe,
        :control_use,:control_recheck,:policy_conflict_probe,:goal_continuation,:visual_continuation,
        :permutation_probe,:slot_probes,:pulse_probe,:operator_probe)) && return false
    common=get(p,:common_probe,nothing)
    return isnothing(common) || (get(common,:supplied,nothing)===false &&
        get(common,:question_supported,nothing)===false)
end

function prefer_unseen(offers,priority,ready,settings)
    proof=get(settings,:repeated_inputs,nothing)
    (isnothing(proof) || !isempty(get(settings,:branches,()))) && return offers,priority
    postpone=Set(r.command for r in proof.rows if r.loss)
    isempty(postpone) && return offers,priority
    known=Set(r.command for r in proof.rows)
    alternative=false
    for p in offers
        p.question in ready || continue
        key=action_key(p.action)
        key in known || (alternative=true)
        key in postpone && !optional_observation(p) && delete!(postpone,key)
    end
    alternative && any(p->p.question in priority && action_key(p.action) in postpone,offers) ||
        return offers,priority
    kept=filter(p->action_key(p.action) ∉ postpone,offers)
    return kept,any(p->p.question in priority,kept) ? priority : ready
end
