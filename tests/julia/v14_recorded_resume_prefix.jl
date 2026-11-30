# Audit the live-resumption identity test against archived, completed original scorecards.
include("audit_partial_public_queries.jl")

for directory in ARGS
    game = pinned_source(directory)
    store = T.RunStore(directory)
    commands = T.records(store,"commands")
    opened = only(c for c in commands if c["kind"]=="open_scorecard" && c["completion"]=="confirmed")
    closed = only(c for c in commands if c["kind"]=="close_scorecard" && c["completion"]=="confirmed")
    original = T.checked_receipt(store,opened)
    score = T.response_json(T.read_blob(store,closed["response_blob"]))
    sources = T.recover_run(store;read_only=true)
    plays = T.check_scorecard_prefix(score,original,sources)
    if length(sources)>1
        rejected = try
            T.check_scorecard_prefix(score,original,sources[1:end-1])
            false
        catch e
            e isa T.ProtocolError || rethrow()
            true
        end
        @assert rejected
    end
    refused = try
        cfg = T.load_run_config(joinpath(ROOT,"config","v14_public25.toml"))
        T.resume_recorder(store,cfg,sources)
        false
    catch e
        e isa T.ProtocolError && e.reason=="resume_requires_open_card" || rethrow()
        true
    end
    @assert refused
    println(T.JSON.json((;game,watermark=last(sources).event["event_id"],records=length(sources),plays,
        matched=true,shorter_prefix_rejected=length(sources)>1,closed_card_rejected=refused)))
end
