include("stitch_fixture.jl")

@testset "Partial incidence round trips all facts; small intents survive materialization" begin
    objects=["first","second"]
    attrs=["A","B","C"]
    cells=[(o,a) for o in objects for a in attrs]
    options=[TC.disproven,TC.unknown_truth,TC.proven]
    for code in 0:(3^length(cells)-1)
        facts=Dict(cell=>options[1+div(code,3^(i-1))%3] for (i,cell) in enumerate(cells))
        seeds=([objects[1]],[objects[2]],objects)
        result=TC.relational_factors(objects,attrs,facts,seeds)
        @test all(TC.factor_incidence(result,o,a)==facts[(o,a)] for (o,a) in cells)
        expected=Set()
        for seed in seeds
            intent=filter(a->all(o->facts[(o,a)]==TC.proven,seed),attrs)
            isempty(intent) && continue
            lower=filter(o->all(a->facts[(o,a)]==TC.proven,intent),objects)
            upper=filter(o->all(a->facts[(o,a)]!=TC.disproven,intent),objects)
            push!(expected,(Tuple(lower),Tuple(intent),Tuple(upper)))
        end
        @test Set((Tuple(c.extent),Tuple(c.intent),Tuple(c.possible)) for c in result.concepts)==expected
        @test all(facts[(o,a)]==TC.proven for f in result.factors for o in f.extent for a in f.intent)
    end
    sparse=TC.relational_factors(objects,attrs,Dict(("first","A")=>TC.proven,("second","B")=>TC.disproven),[["first"]])
    @test isempty(sparse.factors) && only(sparse.concepts).possible==objects
    @test TC.factor_incidence(sparse,"second","A")==TC.unknown_truth
    @test_throws ArgumentError TC.factor_incidence(sparse,"missing","C")
    atoms=Dict(a=>(kind="color_present",value=i) for (i,a) in enumerate(attrs))
    votes=Dict("A"=>[true,nothing,false],"B"=>[true,false,nothing],"C"=>[true,false,false])
    inputs=TC.policy_factor_inputs(atoms,votes,1,3)
    compound=findfirst(d->d.kind=="all",inputs.definitions)
    @test !isnothing(compound) && [v[compound] for v in inputs.valuations]==[true,false,false]
    @test !isempty(inputs.rectangles.concepts) && isempty(inputs.rectangles.factors)
end

@testset "Pre-index checkpoint ownership cannot resume as the current build" begin
    knowledge=TC.OnlineKnowledge()
    wire=TC.parse_json(TC.JSON.json(TC.pack_cognition(knowledge)))
    node=wire["nodes"][wire["root"][2]]
    @test node[1]=="struct" && last(fieldnames(typeof(knowledge)))==:association_indexes
    pop!(node[3])
    @test_throws "Cognitive field schema changed" TC.unpack_cognition(wire)
    mktempdir() do dir
        store=TC.RunStore(dir)
        TC.atomic_json(TC.store_path(store,"supervision.json"),Dict(
            "learning_build"=>"solver","config_sha256"=>"configuration",
            "engine_identity"=>"stitch","policy_sha256"=>"policy"))
        build=TC.cognitive_build(store)
        previous=merge(build,(;julia_sources=repeat("0",64)))
        event=Dict("event_id"=>"public-receipt","sequence"=>1,"response_blob"=>"public-frame")
        TC.checkpoint_cognition!(store,event,(;knowledge),previous)
        @test_throws "Cognitive checkpoint build differs" TC.recover_cognition(store,[(;event)];build)
        TC.checkpoint_cognition!(store,event,(;knowledge),build)
        saved=TC.recover_cognition(store,[(;event)];build)
        @test isempty(saved.owners["knowledge"].association_indexes)
    end
end

@testset "One intervention initiates a real worker job and rewrites only its lawful terms" begin
    frame=zeros(UInt8,16,16)
    frame[4:6,4:6].=0x04
    frame[4:6,7:9].=0x02
    frame[12:13,12:13].=0x06
    after=copy(frame)
    after[4:6,4:6].=0x05
    after[12:13,12:13].=0x07
    function entry(name,previous,board,id)
        action=Dict("id"=>id)
        obs=TC.PublicObservation("relation","session",[board],"NOT_FINISHED",0,1,action,[1],false)
        return (event=Dict("event_id"=>name,"before_ref"=>previous),observation=obs)
    end
    pre=entry("public-before",nothing,frame,0)
    event=entry("public-event","public-before",after,1)
    observed=TC.observed_effects(pre,event)
    rule=TC.observed_joint_model(observed,frame,after)
    support=only(g for g in TC.color_components(frame).groups if first(g)[3]==4)
    binding=TC.MotionBinding(support,TC.anchor(support))
    ex=TC.AssociationExample(TC.motion_example(pre,event),binding,TC.proven)
    generated=TC.construct_relation([ex])
    chosen=findall(c->c["connectivity"]==4 && get(c,"neighbor_count",nothing)==0,generated.certificate["candidates"])[1:5]
    certificate=deepcopy(generated.certificate)
    certificate["candidates"]=certificate["candidates"][chosen]
    for c in certificate["comparison"]
        c["witnesses"]=c["witnesses"][chosen]
    end
    candidate=TC.RelationPredicate(generated.candidates[chosen],generated.programs[chosen],generated.signature,
        certificate,TC.semantic_hash(certificate),Dict{String,Any}[],String[])
    knowledge=TC.OnlineKnowledge()
    domain=TC.trial_domain(pre.observation)
    knowledge.trial_scope=domain
    limits=(;association=true,context_radii=(1,),history_lengths=(),allow_full_frame=false,guard_work=4)
    sample=TC.PublicTrial(ex.sample,event.observation.action,observed)
    fitted=TC.fit_joint_condition(rule,[sample],limits;knowledge)
    @test fitted.condition.feasible
    @test all(haskey(knowledge.association_indexes,(domain,fitted.rule.id,port)) for port in eachindex(rule.effects))
    owner=knowledge.association_indexes[(domain,fitted.rule.id,1)]
    @test owner === TC.scoped_associations!(knowledge.association_indexes,domain,fitted.rule.id,1,values(owner.entries))
    peer=TC.scoped_associations!(knowledge.association_indexes,("other",0,(16,16)),fitted.rule.id,1,[ex])
    @test peer !== owner && length(peer.entries)==1
    restored=TC.unpack_cognition(TC.parse_json(TC.JSON.json(TC.pack_cognition(knowledge))))
    @test Set(keys(restored.association_indexes))==Set(keys(knowledge.association_indexes))
    for (key,index) in restored.association_indexes
        @test TC.order_checkpoint(index.orders)==TC.order_checkpoint(knowledge.association_indexes[key].orders)
    end
    before=length(owner.entries)
    TC.scoped_associations!(knowledge.association_indexes,domain,fitted.rule.id,1,TC.AssociationExample[])
    @test before>0 && isempty(owner.entries) && isempty(owner.orders.records) && length(peer.entries)==1
    condition=TC.GuardSearch(TC.MotionPredicate[TC.EffectPortPredicate(2,candidate)],["public-event"],String[],String[],true,true,1)
    push!(knowledge.active,TC.ActiveMechanism(rule,condition,String[],String[]))
    store=TC.RunStore(joinpath(RUN,"session"))
    identity=TC.parse_json(read(`$WORKER --identity`,String))
    TC.atomic_json(TC.store_path(store,"supervision.json"),(;engine_identity=identity,policy_sha256=TC.content_hash(read(CONFIG))))
    prepared=TC.prepare_relation_learning!(knowledge,(learning=Dict("policy_file"=>CONFIG),),store,ROOT)
    @test !isnothing(prepared) && Set(r["event_ref"] for r in prepared.corpus.origins)==Set(["public-event"])
    manifest=joinpath(prepared.job,"input","manifest.json")
    output=mkpath(joinpath(prepared.job,"output"))
    binary=run(ignorestatus(`$WORKER --manifest $manifest --output $output`))
    @test binary.exitcode==0
    status=Dict("code"=>binary.exitcode,"policy_sha256"=>prepared.manifest["config_file"]["sha256"])
    publication=TC.collect_relation_learning!(knowledge,store,prepared,status)
    @test !isnothing(publication)
    active=only(only(knowledge.active).condition.atoms)
    @test active isa TC.EffectPortPredicate && active.port==2
    compiled=active.predicate
    @test compiled.candidates==candidate.candidates && !isempty(compiled.macro_refs)
    @test TC.relation_predictions(compiled,frame,binding,"fresh")==TC.relation_predictions(candidate,frame,binding,"fresh")
    held=copy(frame)
    held[4:6,7:9].=0x01
    @test TC.relation_predictions(compiled,held,binding,"held")==TC.relation_predictions(candidate,held,binding,"held")
    @test length(only(compiled.certificate["comparison"])["witnesses"])==length(chosen)
    @test length(unique(only(knowledge.active).condition.support))==1
end
