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
    query=G.relation_condition!(signature,4,color)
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
    sources=Dict()
    for (i,e) in enumerate([reds;blues;examples;conjunctive])
        sample=e.sample
        sources[sample.before_id]=(;sequence=2i-1,frame=[collect.(eachrow(sample.before))])
        sources[sample.event_id]=(;completion="confirmed",sequence=2i,before_ref=sample.before_id)
    end
    G.atomic_json(joinpath(dir,"guard-method-fixture.json"),(;read=frozen,sources,
        prior=(;frame=[collect.(eachrow(held.sample.before))]),before=held.sample.before_id))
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
