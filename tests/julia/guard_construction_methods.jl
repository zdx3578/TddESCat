using Test,TddESCat
const G=TddESCat

function guard_sample(label,color;holds=true,offset=0,second=nothing)
    frame=zeros(UInt8,20,22)
    x,y=8+offset,8
    frame[y:y+2,x:x+2].=4
    frame[y-1,x+1]=color
    isnothing(second) || (frame[y+1,x+3]=second)
    support=G.point_component(G.public_components(frame),(x,y))
    event=G.semantic_hash(["guard-event",label])
    before=G.semantic_hash(["guard-before",label])
    sample=G.MotionExample(event,before,1,frame,frame,Int[])
    return G.AssociationExample(sample,G.MotionBinding(support,G.anchor(support)),holds ? G.proven : G.disproven)
end

function original_guard(examples,color)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    query=color isa Tuple ? G.conjoined_relation_condition!(signature,4,color) : G.relation_condition!(signature,4,color)
    for _ in 1:18
        query=G.relation_project!(signature,query,[0])
    end
    program=G.render_term(query.term)
    entry=G.relation_definition(program,signature)
    comparisons=map(examples) do example
        sample=example.sample
        context=G.observed_relation_context(sample.before,example.binding,sample.before_id)
        verdict=G.relation_truth(program,signature,context,4)
        @test verdict.verdict==example.verdict
        Dict("event_ref"=>sample.event_id,"before_ref"=>sample.before_id,"verdict"=>string(example.verdict),
            "witnesses"=>[verdict.witness],"dag"=>context.context.witnesses)
    end
    candidate=Dict("entry"=>entry,"program"=>program,"connectivity"=>4,"path_length"=>1)
    operands=[(;event=e.sample.event_id,before=e.sample.before_id,support=e.binding.support) for e in examples]
    cert=Dict{String,Any}("kind"=>"constructed-query","candidates"=>[candidate],"comparison"=>comparisons,
        "recalled_events"=>[e.sample.event_id for e in examples],"incidence_views"=>[(connectivity=4,operands=operands)])
    return G.RelationPredicate([entry["stable_id"]],[program],signature,cert,G.semantic_hash(cert),
        Dict{String,Any}[],String[])
end

function release_guard(dir,knowledge,predicate)
    search=G.GuardSearch(G.MotionPredicate[G.EffectPortPredicate(1,predicate)],[],[],[],true,true,1)
    mechanism=G.JointMechanism("rule",1,[],[],"scope",[],[],[],nothing,nothing)
    model=G.ActiveMechanism(mechanism,search,[],[])
    G.persist_relation_certificates!(G.RunStore(dir),[model];knowledge)
    return G.current_learning_library(joinpath(dir,"publication"))
end

function save_guard_fixture(dir,read,held,examples)
    sources=Dict()
    for (i,e) in enumerate(examples)
        sample=e.sample
        sources[sample.before_id]=(;sequence=2i-1,frame=[collect.(eachrow(sample.before))])
        sources[sample.event_id]=(;completion="confirmed",sequence=2i,before_ref=sample.before_id)
    end
    G.atomic_json(joinpath(dir,"guard-method-fixture.json"),(;read,sources,
        prior=(;frame=[collect.(eachrow(held.sample.before))]),before=held.sample.before_id))
end

function check_guard_methods(dir)
    knowledge=G.OnlineKnowledge()
    reds=[guard_sample("known-red",2),guard_sample("red-control",3;holds=false)]
    blues=[guard_sample("known-blue",3),guard_sample("blue-control",2;holds=false)]
    red=original_guard(reds,2)
    blue=original_guard(blues,3)
    @test isempty(release_guard(dir,knowledge,red).methods)
    library=release_guard(dir,knowledge,blue)
    method=only(library.methods)
    @test startswith(method["header"],"guard_")
    @test length(method["parameters"])==1 && length(method["bindings"])==2
    restored=G.unpack_cognition(G.parse_json(G.JSON.json(G.pack_cognition(knowledge))))
    examples=[guard_sample("new-green",5),guard_sample("green-control",3;holds=false)]
    predicate=G.construct_relation(examples;methods=G.guard_method_language(restored))
    candidate=only(c for c in predicate.certificate["candidates"] if haskey(c,"construction_method"))
    application=candidate["construction_method"]
    @test application["term"]["method"]==method["id"]
    @test only(application["term"]["operators"]) ∉ only.(method["bindings"])
    id=candidate["entry"]["stable_id"]
    library=release_guard(dir,restored,predicate)
    @test only(r for r in library.evidence if r["stable_id"]==id)["guard_method_application"]==application

    function forecast(example)
        part=(family=:translation,basis=example.binding.support,expected=(0,1))
        branches=G.effect_guard_predictions([G.EffectPortPredicate(1,predicate)],[part],example.sample.before,Int[];
            source=example.sample.before_id)
        return only(only(b.relations) for b in branches if only(b.relations).definition==id)
    end
    held=guard_sample("outside-green",5;offset=3)
    contrary=guard_sample("outside-wrong-color",2;holds=false,offset=4)
    frozen=forecast(held)
    @test frozen.truth=="proven" && frozen.methods==[method["id"]] && frozen.method_reads==method["reads"]
    @test forecast(contrary).truth=="disproven"

    conjunctive=[guard_sample("both-markers",5;second=3),
        guard_sample("green-only",5;holds=false),guard_sample("blue-only",3;holds=false)]
    composed=G.construct_relation(conjunctive;methods=G.guard_method_language(restored))
    applications=[c["construction_method"] for c in composed.certificate["candidates"] if haskey(c,"construction_method")]
    @test any(a->a["term"]["kind"]=="Call" && method["id"] in G.construction_method_calls(a["term"]),applications)
    release_guard(dir,restored,composed)
    save_guard_fixture(dir,frozen,held,[reds;blues;examples;conjunctive])
end

function check_joint_guard_binding(dir)
    knowledge=G.OnlineKnowledge()
    function contrasts(label,a,b)
        return [guard_sample(label*"-both",a;second=b),
            guard_sample(label*"-right-missing",a;second=10,holds=false),
            guard_sample(label*"-top-missing",10;second=b,holds=false)]
    end
    first_sources=contrasts("original-two-ports",2,3)
    second_sources=contrasts("independent-two-ports",5,6)
    release_guard(dir,knowledge,original_guard(first_sources,(2,3)))
    library=release_guard(dir,knowledge,original_guard(second_sources,(5,6)))
    method=only(library.methods)
    @test length(method["parameters"])==2
    next_sources=contrasts("two-new-operators",7,8)
    action=Dict("id"=>1)
    function trial(example)
        sample=example.sample
        after=copy(sample.before)
        if example.verdict==G.proven
            for (x,y,color) in example.binding.support
                after[y+1,x+1]=0
                after[y+5,x+1]=color
            end
        end
        motion=G.MotionExample(sample.event_id,sample.before_id,action["id"],sample.before,after,[0])
        return G.PublicTrial(motion,action)
    end
    basis=first(next_sources).binding.support
    effect=G.EffectModel(:translation,G.shape_template(basis),nothing,[0,4],G.MotionShape(),false)
    rule=G.JointMechanism("two-callable-ports",1,[effect],[],first(next_sources).sample.event_id,
        [G.anchor(basis)],[(0,0)],UInt8[0],nothing,nothing)
    limits=(;association=false,relation_guards=false,context_radii=(1,),allow_full_frame=false,history_lengths=(1,))
    rows=trial.(next_sources)
    @test [G.evaluate_joint_trial(rule,row).verdict for row in rows]==getproperty.(next_sources,:verdict)
    fitted=G.fit_joint_condition(rule,rows,limits;knowledge)
    predicate=only(p for a in fitted.condition.atoms for g in G.guard_leaves(a)
        for p in (G.inner_predicate(g),) if p isa G.RelationPredicate)
    match=first(r for r in predicate.certificate["candidates"] if r["construction_method"]["term"]["kind"]=="ApplyMethod")
    use=match["construction_method"]
    args=use["term"]["operators"]
    @test use["term"]["method"]==method["id"]
    @test all(source->all(i->source[i]!=args[i],eachindex(args)),method["bindings"])
    registry,_=G.registry_from(predicate.signature,predicate.library)
    first_frame=first(next_sources)
    context=G.observed_relation_context(first_frame.sample.before,first_frame.binding,first_frame.sample.before_id)
    for source in method["bindings"], i in eachindex(args)
        partial=copy(source)
        partial[i]=args[i]
        trace=G.construction_method_call(method["id"],partial)
        wire=G.expand_construction_calls(trace,Dict(method["id"]=>method),registry,method["header"])
        program=G.wire_text(G.instantiate_wire(wire,[G.wire_slot(0)]))
        @test G.relation_truth(program,predicate.signature,context,4;library=predicate.library).verdict==G.disproven
    end

    G.persist_relation_certificates!(G.RunStore(dir),[fitted];knowledge)
    definition=match["entry"]["stable_id"]
    function read_on(example)
        sample=example.sample
        parts=G.public_components(sample.before)
        selected=G.candidate_evaluation(fitted,sample.before,parts,G.enclosure_pairs(parts),action,[0];source=sample.before_id)
        reads=G.effect_guard_predictions([G.EffectPortPredicate(1,predicate)],selected.fragments,sample.before,[0];
            source=sample.before_id)
        return only(only(row.relations) for row in reads if only(row.relations).definition==definition)
    end
    held=guard_sample("independent-both",7;second=8,offset=5)
    first_missing=guard_sample("independent-top-missing",10;second=8,holds=false,offset=5)
    second_missing=guard_sample("independent-right-missing",7;second=10,holds=false,offset=5)
    read=read_on(held)
    @test read.methods==[method["id"]] && read.truth=="proven"
    @test read_on(first_missing).truth=="disproven" && read_on(second_missing).truth=="disproven"
    save_guard_fixture(dir,read,held,[first_sources;second_sources;next_sources])
end

@testset "Published guard traces generate source-independent ordinary port predicates" begin
    if isempty(ARGS)
        mktempdir(check_guard_methods)
    else
        dir=abspath(only(ARGS))
        isempty(readdir(mkpath(dir))) || error("Use a fresh guard proof directory")
        check_guard_methods(dir)
    end
end

@testset "An ordinary guard fills both independently necessary callable ports" begin
    if isempty(ARGS)
        mktempdir(check_joint_guard_binding)
    else
        dir=joinpath(abspath(only(ARGS)),"two-port")
        isempty(readdir(mkpath(dir))) || error("Use a fresh guard proof directory")
        check_joint_guard_binding(dir)
    end
end
