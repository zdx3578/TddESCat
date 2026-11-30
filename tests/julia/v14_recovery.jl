using Test, TddESCat
const T = TddESCat

function science(state)
    models = Dict(k=>(;version=c.version, reads=Set(c.witnesses), tested=c.checked,
        accepted=c.confirmed_contexts, rejected=c.contradicted_contexts)
        for (k,c) in state.relations.transitions.candidates)
    return (;history=state.history, completed=copy(state.service.receipts), round=state.service.number,
        ready=state.service.remaining, blocked=state.service.blocked, trials=Set(keys(state.knowledge.observations)),
        arena=[T.relation_ref(row) for row in state.relations.samples], models,
        search=Dict(k=>T.scalar_checkpoint(f) for (k,f) in state.relations.transitions.frontiers),
        obligations=(state.experiments.round,state.experiments.cursor,state.experiments.receipts),
        feedback=state.knowledge.query_feedback, programs=state.program_refutations,
        next_step=isnothing(state.program_cursor) ? nothing : state.program_cursor.next_step)
end

function immutable_sources(store)
    return Dict((folder,file)=>T.content_hash(read(T.store_path(store,folder,file)))
        for folder in ("events","commands") for file in readdir(T.store_path(store,folder)))
end

function exercise_recovery(public,output)
    store = T.RunStore(public)
    events = T.recover_run(store;read_only=true)
    config = T.load_run_config(joinpath(public,"agent.toml"))
    build = T.cognitive_build(store,config)
    pointers = joinpath(public,"learning","cognitive-journal")
    last_event = last(events).event
    @test last_event["action"]["id"] != 0
    origin = last_event["before_ref"]
    baseline = T.recover_cognition(store,events;build)
    original = science(baseline.owners["run"].state)
    @test Set(original.arena) == original.completed
    cp(public,output)
    replica = T.RunStore(output)
    before = immutable_sources(replica)
    previous = findfirst(e->e.event["event_id"]==origin,events)
    ticket = T.read_json(joinpath(pointers,origin*"-dispatch.json"))
    checked = T.store_path(replica,"checks",last_event["command_ref"]*".json")
    expected_check = T.read_json(checked)
    target = T.store_path(replica,"learning","cognitive-current.json")
    # A frozen but unsent dispatch has no successor in the raw prefix. The
    # resume entry point may restore the ticket, but may issue no command.
    T.atomic_json(target,ticket)
    parked = T.recover_cognitive_watermarks!(replica,events[1:previous],config;frozen=false)
    @test isempty(parked.report.reprocessed) && parked.report.sent == 0 && parked.report.awaiting_receipt
    @test last_event["event_id"] ∉ parked.state.service.receipts
    # Simulate process loss after the durable public receipt and before the
    # per-query checks. Use the same receipt reducer as the online session.
    T.atomic_json(target,ticket)
    rm(checked)
    first = T.recover_cognitive_watermarks!(replica,events,config;frozen=false)
    @test first.report.reprocessed == [last_event["event_id"]]
    @test science(first.state) == original
    actual = T.read_json(checked)
    for key in ("event_ref","effect_query_checks","assessments","revisions","public_relation_feedback",
            "program","effect_comparison","repeat_confirmation","coverage")
        @test actual[key] == expected_check[key]
    end
    # This time the individual service and program files already exist.
    T.atomic_json(target,ticket)
    partial = T.recover_cognitive_watermarks!(replica,events,config;frozen=false)
    @test science(partial.state) == original
    resumed = T.recover_cognitive_watermarks!(replica,events,config;frozen=false)
    @test isempty(resumed.report.reprocessed) && science(resumed.state) == original
    @test immutable_sources(replica) == before
    @test_throws ErrorException T.recover_cognition(replica,events;build=(different="build",))
    return (;event=last_event["event_id"],prefix=origin,confirmed=length(original.completed),
        repeated_settlements=2,extra_dispatches=0,queries=length(expected_check["effect_query_checks"]))
end

include("online_effect_confirmation_dispatch.jl")

@testset "Cognitive owners and frozen decisions recover from the raw public ledger" begin
    public,output,report = ARGS
    audit_confirmation_dispatch(abspath(public))
    result = exercise_recovery(abspath(public),abspath(output))
    T.atomic_json(report,result)
end
