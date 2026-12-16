# Invoked by verify-diagnostic on independently verified public receipts.
# No controller, environment connection, recorder or persistent memory.
using TddESCat
const T = TddESCat

function replay_refutation(task)
    rows=NamedTuple[]
    prior=nothing
    for record in task["prefix"]
        event=record["event"]
        bytes=codeunits(record["response"])
        T.content_hash(bytes)==event["response_blob"] || error("Receipt digest changed")
        action=Dict{String,Int}(event["action"])
        observation=T.validate_response(bytes,task["game"],nothing,action)
        entry=(;event,observation)
        if !isnothing(prior)
            event["before_ref"]==prior.event["event_id"] && action["id"] in 1:6 &&
                action["id"] in prior.observation.available_actions || error("Invalid replay edge")
            reading=T.context_readout(T.receipt_pattern(prior,entry);spatial=task["extended"])
            isnothing(reading) && error("Unobserved or discontinuous replay input")
            push!(rows,(;event=event["event_id"],before=event["before_ref"],command=T.action_key(action),reading...))
        end
        prior=entry
    end
    final=last(rows)
    index=T.DependencyIndex()
    source=get(task,"rebound",nothing)
    if !isnothing(source)
        k=only(findall(r->r.event==source["cutoff"],rows))
        1<k<length(rows)-1 || error("Invalid context cutoff")
        old=T.active_context(index,rows[1:k-1],final.command).obligation
        reading=rows[k]
        reason=isnothing(old.expected) ? :context_measured :
            old.expected==reading.detail ? :context_supported : :context_refuted
        string(reason)==source["reason"] || error("Replay changed the earlier test")
        T.register_context!(index,old,reason,reading.event,T.context_revision(rows[1:k],final.command))
    end
    proposal=T.active_context(index,rows[1:end-1],final.command)
    proposal.status==:predicted || error("Could not recover the prediction before the refuting action")
    o=proposal.obligation
    o.expected!=final.detail || error("Unrefuted forecast cannot train a repair")
    fitted=T.context_revision(last(rows,min(length(rows),T.CONTEXT_SPAN)),final.command)
    !task["extended"] && fitted.status==:insufficient_reads && (fitted=(;status=:fixed_conflict))
    return (;event=final.event,query=o,revision=(;retired=o.definition,cutoff=final.event,fitted...))
end

println(T.JSON.json(replay_refutation.(T.parse_json(read(stdin,String)))))
