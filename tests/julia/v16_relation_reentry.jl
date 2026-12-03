include("stitch_fixture.jl")

@testset "A relevant publication reopens the original relation corpus without a new intervention" begin
    sig=schema_context(evidence_signature())
    term=TC.relation_condition!(sig,4,2).term
    text=render_term(term)
    entry=TC.relation_definition(text,sig)
    key=entry["stable_id"]
    compare=[Dict("event_ref"=>"source","before_ref"=>"before-source")]
    certificate=Dict("comparison"=>compare,"candidates"=>[Dict("connectivity"=>4,"entry"=>entry,"program"=>text)])
    predicate=TC.RelationPredicate([key],[text],sig,certificate,TC.semantic_hash(certificate),[],[])
    guard=TC.GuardSearch(TC.MotionPredicate[predicate],["source"],[],[],true,true,1)
    mechanism=TC.JointMechanism("joint",1,[],[],"source",[],[],[],nothing,nothing)
    knowledge=TC.OnlineKnowledge()
    push!(knowledge.active,TC.ActiveMechanism(mechanism,guard,[],[]))
    cfg=(learning=Dict("policy_file"=>CONFIG),)
    store=TC.RunStore(RUN)
    settings=Dict("policy_sha256"=>TC.content_hash(read(CONFIG)),"engine_identity"=>TC.parse_json(read(`$WORKER --identity`,String)))
    TC.atomic_json(joinpath(RUN,"supervision.json"),settings)
    prepare()=TC.prepare_relation_learning!(knowledge,cfg,store,ROOT)
    function collect_job(job)
        code=run_fixture_worker(joinpath(job.job,"input"),joinpath(job.job,"output"))
        @test code==0
        return TC.collect_relation_learning!(knowledge,store,job,Dict("code"=>code,"policy_sha256"=>settings["policy_sha256"]))
    end
    function publish(program)
        def=TC.relation_definition(render_term(program),sig)
        schema=(ref=def["stable_id"],entry=def,sources=["basis-a","basis-b"],
            inputs=fill(render_term(program),2),substitutions=fill([render_term(Slot(0))],2),
            slot_sorts=fill(["SceneBefore"],2),ports=[1,1])
        TC.publish_constructed_definitions!(joinpath(RUN,"publication"),[schema],sig)
        return schema.ref
    end
    knowledge.relation_publications[predicate.certificate_sha]=nothing
    first_job=prepare()
    @test first_job.corpus.programs==[text] && collect_job(first_job)===nothing
    @test isnothing(prepare())
    unrelated=publish(TC.relation_condition!(sig,8,7).term)
    @test isnothing(prepare())
    # Extract the observed color filter, then let the native worker decide whether to fold it.
    filter_node=only(term.children).children[2]
    filter_id=publish(filter_node)
    restored=TC.unpack_cognition(TC.parse_json(TC.JSON.json(TC.pack_cognition(knowledge))))
    knowledge=restored
    second=prepare()
    @test first_job.snapshot!=second.snapshot
    input=TC.read_json(joinpath(second.job,"relation-corpus.json"))
    @test input["events"]==["source"] && input["definition_reads"]==[filter_id]
    @test input["interpretation"]==second.snapshot
    @test !isnothing(collect_job(second))
    active=only(knowledge.active).condition.atoms[1]
    @test filter_id in active.macro_refs && occursin(filter_id,only(active.programs))
    @test predicate.certificate_sha==active.certificate_sha && length(knowledge.active)==1 && isnothing(prepare())
    state=TC.relation_learning_state(knowledge,predicate.certificate_sha)
    @test state.attempts[first_job.snapshot].result=="no_reusable_relation_root"
    @test state.attempts[second.snapshot].result=="published"
    # The new macro-bearing root remains a valid source of another native learning job.
    macro_corpus=TC.selected_relation_corpus(active)
    @test macro_corpus.programs==active.programs
    dependency=publish(term)
    next=prepare()
    @test !isnothing(next) && only(next.corpus.programs)==only(active.programs)
    next_input=TC.read_json(joinpath(next.job,"relation-corpus.json"))
    @test Set(next_input["definition_reads"])==Set([filter_id,dependency]) && unrelated ∉ next_input["definition_reads"]
    @test !isnothing(collect_job(next))
    verifier=joinpath(ROOT,"tests","bench","check_relation_input.py")
    jobs=[first_job,second,next]
    paths=[j.job for j in jobs]
    @test readlines(`python3 $verifier $paths`)==[j.snapshot for j in jobs]
    final=only(knowledge.active).condition.atoms[1]
    @test dependency in final.macro_refs && isnothing(prepare())
    frame=zeros(UInt8,12,12)
    frame[5:6,5:6].=4
    frame[4,5]=2
    support=TC.point_component(TC.public_components(frame),(4,4))
    binding=TC.MotionBinding(support,TC.anchor(support))
    @test TC.relation_predictions(final,frame,binding,"held-out")[key].verdict==TC.proven
    frame[4,5]=0
    @test TC.relation_predictions(final,frame,binding,"counterexample")[key].verdict==TC.disproven
    wire=TC.wire_call("pair",[TC.wire_slot(0),TC.wire_slot(10)])
    @test TC.rebind_relation_scene(wire,11)["args"]==[TC.wire_slot(11),TC.wire_slot(10)]
end
