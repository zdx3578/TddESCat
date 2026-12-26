module InitialPredictionTests
using Test,TddESCat
const T=TddESCat

function problem(family)
    language=T.output_construction_language(family,nothing)
    base=T.compile_relation_effect(family)
    sig=deepcopy(language.sig)
    T.merge_semantic_signature!(sig,base.signature)
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    registry,_=T.registry_from(sig,[])
    root=T.decode_program(base.program,registry)
    inner=only(root["args"])
    call=T.Call(root["operator"],T.Call(inner["operator"],T.Parameter(0)))
    entry=T.constructed_definition(call,["SceneBefore"],registry[root["operator"]]["output"],registry)
    scalar=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    front=T.typed_relation_catalog("sample",sig,[entry,scalar],T.output_atoms(family),language.output,NamedTuple[];
        share_catalog=true)
    return front
end

function checkpoint(value)
    e=T.CognitiveEpoch()
    T.pack_cognition(value;epoch=e)
    info=T.pack_cognition(value;epoch=e)
    data=T.JSON.json((;schema_version=1,e.types,e.nodes,info.root))
    return T.unpack_cognition(T.parse_json(data)),info
end

@testset "首次建题和再次打开同一目录都保留真实预测定义" begin
    for family in (:count,:translation,:pigment)
        front=problem(family)
        expected=T.output_construction_seeds(front,family)
        slot=only(findall(x->hasproperty(x,:prediction_probe),expected))
        probe=expected[slot]
        batch=IdDict{Any,Any}()
        make(f=front)=(;family,front=f,seeds=T.initial_output_seeds(f,family;seed_batch=batch))
        a,b=make(),make()
        @test length(batch)==1
        @test a.seeds!==b.seeds
        @test a.seeds[slot]===b.seeds[slot]===T.pending_prediction(family,probe)
        @test getproperty.(a.seeds,:program)==getproperty.(expected,:program)
        @test all(i==slot || a.seeds[i]==expected[i] for i in eachindex(expected))
        @test all(i==slot || a.seeds[i].signature!==b.seeds[i].signature for i in eachindex(expected))
        @test all(i==slot || expected[i].library!==front.library ||
                  a.seeds[i].library===front.library for i in eachindex(expected))
        @test !any(s->hasproperty(s,:generation_paths),b.seeds)
        path=T.generation_path(front,a.seeds[slot],(;kind="seed",probe=probe.prediction_probe,attribute=nothing))
        a.seeds[slot]=merge(a.seeds[slot],(generation_paths=NamedTuple[path],))
        (ra,rb),compact=checkpoint((a,b))
        # A legacy queue still contains complete images. It must remain readable.
        old=(;family,front,seeds=expected)
        rr,_=checkpoint(old)
        @test ra.seeds!==rb.seeds && ra.seeds[slot]!==rb.seeds[slot]
        for (i,base) in enumerate(expected)
            left=T.take_output_seed!(ra)
            right=T.take_output_seed!(rb)
            @test right==base==T.take_output_seed!(rr)
            @test left==(i==slot ? merge(base,(generation_paths=NamedTuple[path],)) : base)
            @test left.signature!==right.signature
            if i==slot
                @test left.library!==right.library
                changes=NamedTuple[]
                @test isnothing(T.revalidate_generation(left,Set([path.definition]),changes,:candidate))
                @test only(changes).path==path && !hasproperty(right,:generation_paths)
            end
        end
        @test isempty(ra.seeds) && isempty(rb.seeds) && isempty(rr.seeds)
        c=make(deepcopy(front))
        @test length(batch)==2
        damaged=deepcopy(c)
        deleteat!(damaged.seeds,1:slot-1)
        empty!(damaged.front.library)
        original=first(damaged.seeds)
        @test_throws ErrorException T.take_output_seed!(damaged)
        @test first(damaged.seeds)===original
        # A prior answer is only a filter when reopening existing work.
        front.tested[probe.program]=(;forecasts=Dict())
        @test make().seeds[slot]===b.seeds[slot]
        @test T.output_probe(b.seeds[slot])==probe.prediction_probe
    end
end

@testset "正式建题按目录共享，问题来源和撤回独立" begin
    k=T.OnlineKnowledge()
    front=problem(:translation)
    language=(sig=front.signature,entries=front.library,output=front.output,version=1)
    batch=IdDict{Any,Any}()
    function register(id)
        sources=[(;before=id*"-before"*j,event=id*"-event"*j,rows=[(1,)],readable=true,
                  command=nothing) for j in ("one","two")]
        T.register_output_task!(k,"source-"*id,nothing,:translation,id,nothing,nothing,
                                sources,language;library_ready=true,seed_batch=batch)
        k.constructions.tasks[T.semantic_hash([id,nothing])]
    end
    left=register("a")
    right=register("b")
    @test left===register("a")
    @test length(k.constructions.queue)==length(k.constructions.tasks)==2
    @test length(batch)==1
    @test left.seeds!==right.seeds && left.seeds==right.seeds
    @test left.front!==right.front && left.front.sources!=right.front.sources
    @test left.front.library===right.front.library
    @test only(T.affected_by(k.dependencies;changed=["a-eventone"])).origin.key==left.base_question
    @test only(T.affected_by(k.dependencies;changed=["b-eventone"])).origin.key==right.base_question
    push!(left.accepted_proofs,"witness")
    @test isempty(right.accepted_proofs)
    expected=T.output_construction_seeds(left.front,left.family)
    @test [T.take_output_seed!(left) for _ in expected]==expected
    @test isempty(left.seeds) && length(right.seeds)==length(expected)
end
end
