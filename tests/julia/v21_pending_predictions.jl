using Test,TddESCat
module PendingPredictionTests
using Test,TddESCat
const T=TddESCat

function probe_fixture(family)
    language=T.output_construction_language(family,nothing)
    base=T.compile_relation_effect(family)
    sig=deepcopy(language.sig)
    T.merge_semantic_signature!(sig,base.signature)
    registry,_=T.registry_from(sig,[])
    root=T.decode_program(base.program,registry)
    inner=only(root["args"])
    call=T.Call(root["operator"],T.Call(inner["operator"],T.Parameter(0)))
    entry=T.constructed_definition(call,["SceneBefore"],registry[root["operator"]]["output"],registry)
    language=merge(language,(;sig,entries=[entry]))
    ref=entry["stable_id"]
    front=T.typed_relation_catalog("sample",sig,[entry],T.output_atoms(family),language.output,NamedTuple[];
        share_catalog=true)
    fresh=Set([ref])
    return (;family,language,ref,front,fresh)
end

function roundtrip(value)
    epoch=T.CognitiveEpoch()
    T.pack_cognition(value;epoch)
    info=T.pack_cognition(value;epoch)
    wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,info.root)))
    return T.unpack_cognition(wire),info
end

@testset "未使用的预测凭原有目录恢复，重建核对后才出队" begin
    for family in (:translation,:count,:pigment)
        (;front,fresh,ref)=probe_fixture(family)
        eager=only(x for x in T.output_construction_seeds(front,family) if hasproperty(x,:prediction_probe))
        batch=IdDict{Any,Any}()
        staged()=(;seeds=T.staged_output_seeds!(batch,front,family,fresh),front,family)
        a,b=staged(),staged()
        raw=only(a.seeds)
        @test raw===only(b.seeds)
        @test a.seeds!==b.seeds && raw.program==eager.program && T.output_probe(raw)==ref
        @test keys(raw)==(:program,:prediction_probe,:pending_prediction)
        @test isempty(T.staged_output_seeds!(batch,front,family,Set(["unrelated"])))
        @test length(batch)==1
        route=(;kind="seed",probe=ref,attribute=nothing)
        path=T.generation_path(front,raw,route)
        @test path==T.generation_path(front,eager,route)
        a.seeds[1]=merge(raw,(;generation_paths=NamedTuple[path]))
        @test !hasproperty(only(b.seeds),:generation_paths)
        expected=merge(eager,(;generation_paths=NamedTuple[path]))
        (ra,rb),small=roundtrip((a,b))
        full(x)=(;seeds=NamedTuple[deepcopy(x)],front,family)
        (_,legacy),large=roundtrip((full(expected),full(eager)))
        @test small.reachable<large.reachable && small.examined<large.examined
        @test T.take_output_seed!(legacy)==eager
        image=T.take_output_seed!(ra)
        @test image==expected
        changes=NamedTuple[]
        @test isnothing(T.revalidate_generation(image,Set([path.definition]),changes,:candidate))
        @test only(changes).path==path
        empty!(image.signature["operators"])
        empty!(image.library)
        @test T.take_output_seed!(rb)==eager
        @test isempty(ra.seeds) && isempty(rb.seeds)
        @test_throws ErrorException T.pending_prediction(family,merge(eager,(;extra=true)))
        for bad in (merge(raw,(;program="changed")),merge(raw,(;pending_prediction="forged")),
                    merge(raw,(;prediction_probe="other")),merge(raw,(;extra=true)))
            task=full(bad)
            @test_throws ErrorException T.take_output_seed!(task)
            @test only(task.seeds)==bad
        end
        damaged=deepcopy(b)
        empty!(damaged.front.library)
        @test_throws ErrorException T.take_output_seed!(damaged)
        @test length(damaged.seeds)==1
        @test_throws ErrorException T.take_output_seed!(merge(b,(;family=family==:count ? :pigment : :count)))
        @test only(b.seeds)===raw
        @test T.take_output_seed!(b)==eager
    end
end

end
