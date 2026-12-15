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
            reading=T.context_readout(T.receipt_pattern(prior,entry))
            isnothing(reading) && error("Unobserved or discontinuous replay input")
            push!(rows,(;event=event["event_id"],before=event["before_ref"],command=T.action_key(action),reading...))
        end
        prior=entry
    end
    final=last(rows)
    proposal=T.context_experiment(rows[1:end-1],final.command)
    proposal.status==:predicted || error("Could not recover the prediction before the refuting action")
    o=proposal.obligation
    o.expected!=final.detail || error("Unrefuted forecast cannot train a repair")
    fitted=T.context_revision(last(rows,min(length(rows),T.CONTEXT_SPAN)),final.command)
    return (;event=final.event,query=o,revision=(;retired=o.definition,cutoff=final.event,fitted...))
end

println(T.JSON.json(replay_refutation.(T.parse_json(read(stdin,String)))))
