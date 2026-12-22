# Rebuild only the stationary part of a receipt ticket from the sealed
# decision. Emit results separately, without updating any historical check.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function stationary_dispatch(public,limit)
    game=pinned_source(public)
    previous=pending=nothing
    function prepare(q)
        q.action["id"]==0 && return
        path=joinpath(public,"decisions",q.id*".json")
        digest=T.content_hash_file(path)
        record=T.read_json(path)
        record["command_id"]==q.id && record["before_ref"]==q.before && record["action"]==q.action ||
            error("Stationary proposal belongs to a different dispatch")
        row=record["task_arbitration"]["choice"]
        choice=(;action=row["action"],source=Symbol(row["source"]),reason=row["reason"],
            question=row["question"],control=row["control"])
        compact=T.receipt_dispatch_inputs(record,digest,q.before,nothing,choice).decision_record
        frozen=Dict{String,Any}(k=>compact[k] for k in ("action","before_ref","stationary_obligation") if haskey(compact,k))
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(frozen))))
        T.check_stationary_dispatch(record,restored)
        pending=(;restored,digest)
    end
    each_receipt(public,limit;before_action=prepare) do entry
        event=entry.event
        game==entry.observation.game_id || error("Unexpected game")
        if !isnothing(pending)
            pending.digest==event["dispatch"]["decision_sha256"] || error("Public decision changed")
            ref=event["event_id"]
            result=T.stationary_response(pending.restored,previous.observation,entry.observation,ref)
            println(T.JSON.json((;ref,result)))
            pending=nothing
        end
        previous=entry
    end
    isnothing(pending) || error("Missing stationary response")
end

abspath(PROGRAM_FILE)==(@__FILE__) && stationary_dispatch(ARGS[1],parse(Int,ARGS[2]))
