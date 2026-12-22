using Test, TddESCat
const T = TddESCat

function recovery_snapshot(f)
    # Production scalar serialization assigns references by logical index
    # key. Compare it directly, including every ordered queue and proof.
    raw=T.scalar_checkpoint(f)
    isnothing(raw.scoped) || T.semantic_hash(raw.scoped)==raw.scoped_digest ||
        error("Invalid scoped digest before comparison")
    return raw
end

function same_answer_storage(a,b)
    keys(a)==keys(b) || return false
    forward,backward=IdDict(),IdDict()
    for key in keys(a)
        left,right=a[key].answers,b[key].answers
        get!(forward,left,right)===right && get!(backward,right,left)===left || return false
    end
    return true
end

function science(state)
    models = Dict(k=>(;version=c.version, reads=Set(c.witnesses), tested=c.checked,
        accepted=c.confirmed_contexts, rejected=c.contradicted_contexts)
        for (k,c) in state.relations.transitions.candidates)
    index=state.knowledge.dependencies
    scoped=Dict(id=>owner for (id,owner) in index.owners if startswith(id,"scoped-"))
    live=Dict(k=>T.current_scoped_claim(index,v.origin.scope) for (k,v) in scoped if v.origin.kind==:scoped_claim)
    return (;history=state.history, completed=copy(state.service.receipts), round=state.service.number,
        scoped,live,queue=copy(state.knowledge.constructions.queue),pending=state.service.pending,
        generator=copy(state.generator),
        ready=state.service.remaining, blocked=state.service.blocked, trials=Set(keys(state.knowledge.observations)),
        arena=[T.relation_ref(row) for row in state.relations.samples], models,
        search=Dict(k=>recovery_snapshot(f) for (k,f) in state.relations.transitions.frontiers),
        obligations=(state.experiments.round,state.experiments.cursor,state.experiments.receipts),
        feedback=state.knowledge.query_feedback, programs=state.program_refutations,
        next_step=isnothing(state.program_cursor) ? nothing : state.program_cursor.next_step)
end

function immutable_sources(store)
    return Dict((folder,file)=>T.content_hash(read(T.store_path(store,folder,file)))
        for folder in ("events","commands") for file in readdir(T.store_path(store,folder)))
end

# A live Dict can traverse its buckets differently from its reconstruction.
# Compare every live field, including ordered work and proof vectors. Separately
# compare the full serialized search and digest after reopening both roots.
function check_recovery_state(actual,expected,store,events,build)
    a,b=science(actual),science(expected)
    for field in keys(b)
        field===:search && continue
        @test isequal(a[field],b[field])
    end
    reopened=T.recover_cognition(store,events;build).owners["run"].state
    checkpoint=science(reopened)
    for field in keys(b)
        @test isequal(checkpoint[field],b[field])
    end
    right=expected.relations.transitions.frontiers
    for state in (actual,reopened)
        left=state.relations.transitions.frontiers
        @test keys(left)==keys(right)
        for key in keys(right)
            f,g=left[key],right[key]
            @test typeof(f)===typeof(g)
            for extra in (0,40)
                x,y=extra==0 ? (f,g) : (T.advanced_numeric_frontier(f,extra),T.advanced_numeric_frontier(g,extra))
                for field in fieldnames(typeof(g))
                    @test isequal(getfield(x,field),getfield(y,field))
                end
                @test same_answer_storage(x.claims,y.claims)
                @test T.numeric_meaning(x)==T.numeric_meaning(y)
            end
        end
    end
end

function check_recovered_effect(store,result,baseline)
    original=baseline.owners["run"]
    k=original.state.knowledge
    k.learning_jobs>0 || return
    name=T.effect_job_name(k.learning_jobs)
    job=T.store_path(store,"learning",name)
    isfile(joinpath(job,"batch.json")) || return
    actual=result.state.knowledge
    @test actual.learning_jobs==k.learning_jobs
    @test result.jobs.publications==original.jobs.publications
    @test result.jobs.inflight==original.jobs.inflight
    @test result.jobs.last_job==original.jobs.last_job
    @test T.learning_batch(result.state.pairs)==T.learning_batch(original.state.pairs)
    @test [r.id for r in actual.rules]==[r.id for r in k.rules]
    @test T.active_id.(actual.active)==T.active_id.(k.active)
    @test actual.definition_depths==k.definition_depths
    @test actual.dependencies.generation==k.dependencies.generation
    root=T.parse_json(String(T.read_blob(store,result.report.checkpoint)))
    @test root["knowledge_release"]==baseline.manifest["knowledge_release"]
    @test isempty(get(result.report.model_status,:resumed,()))
    return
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
    reference = baseline.owners["run"].state
    original = science(reference)
    @test Set(original.arena) == original.completed
    cp(public,output)
    replica = T.RunStore(output)
    before = immutable_sources(replica)
    previous = findfirst(e->e.event["event_id"]==origin,events)
    ticket = T.read_json(joinpath(pointers,origin*"-dispatch.json"))
    checked = T.store_path(replica,"checks",last_event["command_ref"]*".json")
    expected_check = T.read_json(checked)
    target = T.store_path(replica,"learning","cognitive-current.json")
    # Each rewind must reopen the library from that exact cognitive root,
    # just as the native recovery entry does. Never write into the input run.
    resume(prefix)=T.with_knowledge_run(output) do writer
        T.recover_cognitive_watermarks!(writer,prefix,config;frozen=false)
    end
    # A frozen but unsent dispatch has no successor in the raw prefix. The
    # resume entry point may restore the ticket, but may issue no command.
    T.atomic_json(target,ticket)
    parked = resume(events[1:previous])
    @test isempty(parked.report.reprocessed) && parked.report.sent == 0 && parked.report.awaiting_receipt
    @test last_event["event_id"] ∉ parked.state.service.receipts
    @test !hasproperty(parked.report,:effect)
    @test isempty(get(parked.report.model_status,:resumed,()))
    @test isempty(parked.report.commits)
    @test parked.report.checkpoint==parked.report.original_checkpoint==ticket["manifest"]
    @test T.read_json(target)==ticket
    # Simulate process loss after the durable public receipt and before the
    # per-query checks. Use the same receipt reducer as the online session.
    T.atomic_json(target,ticket)
    paths=T.paid_paths(replica,last_event["command_ref"])
    original_paths=T.paid_paths(store,last_event["command_ref"])
    original_hash=T.content_hash_file(original_paths.check)
    sealed=isfile(paths.seal)
    sealed && rm(paths.seal)
    rm(checked)
    first = resume(events)
    @test first.report.reprocessed == [last_event["event_id"]]
    @test count(==("settlement"),first.report.commits)==1
    @test first.report.original_checkpoint==ticket["manifest"]
    @test first.report.checkpoint==T.read_json(target)["manifest"]
    @test first.state.generator==reference.generator
    @test first.state.knowledge.dependencies.invalid==reference.knowledge.dependencies.invalid
    check_recovery_state(first.state,reference,replica,events,build)
    actual = T.read_json(checked)
    @test get(actual,"scoped_settlement",nothing)==get(expected_check,"scoped_settlement",nothing)
    for key in ("event_ref","effect_query_checks","assessments","revisions","public_relation_feedback",
            "program","effect_comparison","repeat_confirmation","coverage")
        @test actual[key] == expected_check[key]
    end
    # Rewind with the ORIGINAL paid service, not the new measurement
    # produced by the separate no-check crash above.
    @test isnothing(actual["round_trip_seconds"])
    cp(original_paths.check,checked;force=true)
    sealed && cp(original_paths.seal,paths.seal;force=true)
    prior_inode=stat(checked).inode
    T.atomic_json(target,ticket)
    partial = resume(events)
    @test T.content_hash_file(checked)==original_hash && stat(checked).inode==prior_inode
    @test partial.state.confirmations.origin_prices==reference.confirmations.origin_prices
    check_recovery_state(partial.state,reference,replica,events,build)
    resumed = resume(events)
    @test isempty(resumed.report.reprocessed) && isempty(resumed.report.commits)
    @test !hasproperty(resumed.report,:effect)
    @test T.content_hash_file(checked)==original_hash && stat(checked).inode==prior_inode
    @test resumed.state.confirmations.origin_prices==reference.confirmations.origin_prices
    sealed && @test read(paths.seal)==read(original_paths.seal)
    @test get(first.report,:effect,nothing)==get(partial.report,:effect,nothing)
    for trial in (first,partial,resumed)
        check_recovered_effect(replica,trial,baseline)
    end
    prior=T.parse_json(String(T.read_blob(replica,ticket["manifest"])))["response_refs"]
    for kind in ("pending","history_pending")
        if !isnothing(prior) && !isnothing(get(prior,kind,nothing))
            @test all(trial->trial.response_refs[kind]==prior[kind],(first,partial,resumed))
        end
    end
    @test resumed.report.checkpoint==resumed.report.original_checkpoint==partial.report.checkpoint
    @test resumed.state.generator==partial.state.generator==reference.generator
    @test resumed.state.knowledge.dependencies.invalid==reference.knowledge.dependencies.invalid
    recovered=T.recover_cognition(replica,events;build)
    @test T.checked_recovery_protocol(T.read_json(joinpath(public,"learning","session.json")),
        recovered.owners["run"],false)==T.cognitive_run_protocol(T.read_json(joinpath(public,"learning","session.json")),false)
    @test isnothing(T.verify_recovery_cursor(replica,recovered.manifest,recovered.owners["run"]))
    check_recovery_state(resumed.state,reference,replica,events,build)
    @test immutable_sources(replica) == before
    @test_throws ErrorException T.recover_cognition(replica,events;build=(different="build",))
    checks=expected_check["effect_query_checks"]
    queries=checks isa AbstractDict ? checks["count"] : length(checks)
    @test all(x->x.report.sent==0,(first,partial,resumed))
    return (;event=last_event["event_id"],prefix=origin,confirmed=length(original.completed),
        repeated_settlements=2,extra_dispatches=0,queries,parked=parked.report,first=first.report,
        payment=(;sealed,original_hash,recovered_hash=T.content_hash_file(checked),
            windows=length(reference.confirmations.origin_prices.closed),groups=length(reference.confirmations.origin_prices.groups)),
        partial=partial.report,resumed=resumed.report,diagnosis=get(recovered.manifest,"self_diagnosis",nothing),
        ledger=length(resumed.state.generator))
end

include("online_effect_confirmation_dispatch.jl")

@testset "Recovery retains queue order and answer identity" begin
    f=T.ScalarFrontier()
    f.cursor=1
    a=(T.ScalarProgram(big(0)),())
    b=(T.ScalarProgram(big(1)),())
    f.claims[a]=(;answers=Dict("e"=>:positive))
    f.claims[b]=(;answers=Dict("e"=>:positive))
    append!(f.work,(a,b))
    g=deepcopy(f)
    @test recovery_snapshot(f)==recovery_snapshot(g)
    @test same_answer_storage(f.claims,g.claims)
    reverse!(g.work)
    @test recovery_snapshot(f)!=recovery_snapshot(g)
    reverse!(g.work)
    g.claims[b]=g.claims[a]
    @test !same_answer_storage(f.claims,g.claims)
    @test !same_answer_storage(g.claims,f.claims)
    @test recovery_snapshot(f)!=recovery_snapshot(g)
end

@testset "Cognitive owners and frozen decisions recover from the raw public ledger" begin
    # Co-service and interruption are separate game-dependent opportunities.
    # The original combined fixture continues to require both. A checkpoint
    # test can also run on a prefix without any repeated confirmation.
    checkpoint_only=length(ARGS)==4 && first(ARGS)=="--checkpoint-only"
    public,output,report = checkpoint_only ? ARGS[2:end] : ARGS
    checkpoint_only || audit_confirmation_dispatch(abspath(public))
    result = exercise_recovery(abspath(public),abspath(output))
    T.atomic_json(report,result)
end
