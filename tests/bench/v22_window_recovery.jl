# Run against an archived public/ directory, followed by command ordinals.
# Reads immutable settled heads. Withdrawals apply only to the decoded copy.
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function replay(public,i)
    store=T.RunStore(public)
    command="c"*lpad(i,9,"0")
    decision=T.read_json(T.store_path(store,"decisions",command*".json"))
    check=T.read_json(T.store_path(store,"checks",command*".json"))
    offer=decision["window_construction_request"]
    event=decision["before_ref"]
    receipt=check["window_construction_feedback"]
    @test all(offer[k]==receipt[k] for k in ("id","window","question","catalog"))
    @test receipt["status"] in ("ordinary_slice_already_due","construction_slice_reordered")
    @test receipt["selected"]==offer["question"]
    @test (first(receipt["candidates"])!=receipt["selected"])==(receipt["status"]=="construction_slice_reordered")
    ptr=T.read_json(T.store_path(store,"learning","cognitive-journal",event*"-settled.json"))
    digest=ptr["manifest"]
    m=T.parse_json(String(T.read_blob(store,digest)))
    @test m["event"]==event && m["sequence"]==i-1
    epoch=T.CognitiveEpoch(;page_nodes=m["graph"]["page_size"])
    graph=T.unpack_epoch_graph(store,m["graph"];epoch)
    k=graph["run"].state.knowledge
    @test isnothing(graph["run"].ticket)
    @test graph["run"].window_carry_version==2
    requests=m["self_diagnosis"]["pending_requests"]
    pub=T.parse_json(String(T.read_blob(store,m["response"])))
    obs=(game_id=pub["game_id"],levels_completed=pub["levels_completed"],frames=T.matrix_frame.(pub["frame"]))
    @test T.trial_domain(obs)==k.constructions.tasks[offer["question"]].domain
    idx=k.dependencies
    facts=idx.owners[T.scoped_claim_key(offer["source"]["id"])].origin.facts
    @test T.active_window_construction_request(requests,k,obs)==offer
    segment=m["sequence"]-m["cognitive_progress"]["counts"]["N"]
    prior=T.parse_json(String(T.read_blob(store,m["self_diagnosis"]["record"])))
    witnesses=[(;event=r["event"],check=r["check"]) for r in prior["interventions"]
        if r["event"] in offer["source"]["events"]]
    generate()=T.diagnosis_construction_requests((;knowledge=k),witnesses,offer["window"];verify_sources=true,segment)
    current=only(r for r in generate() if r.question==offer["question"])
    guarded=T.parse_json(T.JSON.json(current))
    @test guarded["source"]==merge(offer["source"],Dict("version"=>3,"segment"=>segment))
    @test T.active_window_construction_request([guarded],k,obs)==guarded

    function consume()
        feedback=Ref{Any}(nothing)
        bank=(queue=copy(k.constructions.queue),tasks=k.constructions.tasks)
        selected=T.window_construction_slice(bank,guarded,feedback;knowledge=k)
        @test feedback[].selected==selected
        return feedback[]
    end
    before=consume()
    @test before.selected==offer["question"] && before.status==receipt["status"]
    cut=[f for f in facts if idx.owners[f].origin.fact.event in offer["source"]["events"]]
    @test !isempty(cut) && isdisjoint(cut,idx.invalid)
    T.invalidate_dependents!(idx,cut)
    @test "construction/"*offer["question"] ∉ idx.invalid
    @test T.active_window_construction_request(requests,k,obs)==offer
    @test !any(r->r.id==current.id,generate())
    @test isnothing(T.active_window_construction_request([guarded],k,obs))
    after=consume()
    @test after.status=="stale_construction_scope" && after.selected==first(k.constructions.queue)
    println("evidence ",T.JSON.json((;command,digest,event,segment,receipt=check["event_ref"],
        cause=current.source.revision.cause,origin=current.source.events,
        previous=offer["id"],trial=current.id,cut,observed=receipt["status"],
        admitted=before.status,withdrawn=after.status)))
    flush(stdout)
end

N.with_backend(N.contract()) do
    @testset "真实签发前检查点逐一撤去作用来源" begin
        @test length(ARGS)>1
        for i in parse.(Int,ARGS[2:end])
            replay(ARGS[1],i)
            GC.gc(true)
        end
    end
end
