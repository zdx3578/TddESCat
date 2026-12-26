# Reopen an actual reset dispatch, settle only the provisional membership
# window and repack to a separate in-memory graph. Never rewrite a ledger.
include("v21_member_recovery.jl")

function reset_recovery(public)
    store=M.RunStore(public)
    head()=M.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    start=head()
    current=start
    visited=Set{String}()
    result=NamedTuple[]
    while !isnothing(current)
        current ∉ visited || error("Cycle in cognitive settlements")
        push!(visited,current)
        m=M.parse_json(String(M.read_blob(store,current)))
        current=m["parent"]
        m["changes"]["phase"]=="settled" && !isnothing(current) || continue
        event=M.read_json(joinpath(public,"events",m["event"]*".json"))
        event["action"]["id"]==0 || continue
        dispatch=M.parse_json(String(M.read_blob(store,current)))
        dispatch["changes"]["phase"]=="dispatch" && dispatch["event"]==event["before_ref"] &&
            m["event"]==event["event_id"] && m["sequence"]==event["sequence"] &&
            m["response"]==event["response_blob"] || error("Unbound reset")
        state,n=projected_membership(store,dispatch)
        receipt,k=projected_membership(store,m)
        journal=state.membership
        isempty(journal.active) && error("No pre-reset membership")
        prior=copy(journal.settled)
        owners=(;run=(;state,ticket=nothing))
        epoch=M.CognitiveEpoch()
        M.pack_cognition(owners;epoch)
        writes=Set([:intervention_closure])
        packed=Base.ScopedValues.with(M.INTERVENTION_WRITES=>writes) do
            M.reset_member_command!(state,event)
            keep=M.stable_intervention_owners(owners,"settled",dispatch,event)
            M.pack_cognition(owners;epoch,stable_owners=keep)
        end
        wire=M.parse_json(M.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root)))
        restored=M.unpack_cognition(wire;store).run.state
        :membership in writes && restored.membership==journal &&
            prior==journal.settled==receipt.membership.settled &&
            isempty(journal.active) && isempty(journal.pending) || error("Lost reset boundary")
        M.reset_member_command!(restored,event)
        restored.membership==journal || error("Reset charged twice")
        push!(result,(;event=m["event"],pages=n+k,paid=length(prior),
            old_active=length(receipt.membership.active),new_active=length(journal.active)))
    end
    !isempty(result) && head()==start || error("Missing or changing reset evidence")
    (;start,result)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && println(M.JSON.json(reset_recovery(only(ARGS))))
