using Test,TddESCat

@testset "初始静态输出种子只存配方，队列、动态候选和证据保持独立" begin
    T=TddESCat
    function cycle(x)
        e=T.CognitiveEpoch()
        first=T.pack_cognition(x;epoch=e)
        second=T.pack_cognition(x;epoch=e)
        wire=T.parse_json(T.JSON.json((;schema_version=1,e.types,e.nodes,second.root)))
        (;restored=T.unpack_cognition(wire),first,second)
    end
    for family in (:count,:measurement,:translation,:pigment)
        language=T.output_construction_language(family,nothing)
        front=(signature=language.sig,library=language.entries,output=language.output)
        before=deepcopy(front)
        legacy=T.output_construction_seeds(front,family)
        left=T.initial_output_seeds(front,family)
        right=T.initial_output_seeds(front,family)
        @test front==before
        @test left!==right && only(left)===only(right)
        @test only(left).program==only(legacy).program
        @test !hasproperty(only(left),:signature)
        original=cycle([legacy,deepcopy(legacy)])
        compact=cycle([left,right])
        @test compact.first.reachable<original.first.reachable
        @test compact.second.examined<original.second.examined
        @test compact.restored[1]!==compact.restored[2]
        paths=NamedTuple[(;definition="alternative")]
        compact.restored[1][1]=merge(only(left),(generation_paths=paths,))
        a=T.take_output_seed!((;family,seeds=compact.restored[1]))
        @test a==merge(only(legacy),(generation_paths=paths,))
        @test isempty(compact.restored[1]) && length(compact.restored[2])==1
        empty!(a.signature["operators"])
        @test T.take_output_seed!((;family,seeds=compact.restored[2]))==only(legacy)
        @test T.take_output_seed!((;family,seeds=original.restored[1]))==only(legacy)
        external=merge(only(legacy),(;attribute_probe="external"))
        pushfirst!(right,external)
        @test T.take_output_seed!((;family,seeds=right))===external
        @test only(right)===only(left)
        for bad in (merge(only(left),(;program="other")),
                    merge(only(left),(;pending_base=T.PendingBaseImage(family,1,"stale"))),
                    merge(only(left),(;pending_base=T.PendingBaseImage(family,0,"old"))),
                    merge(only(left),(;pending_base=T.PendingBaseImage(:other,1,"wrong"))),
                    merge(only(left),(;signature=front.signature)))
            queue=NamedTuple[bad]
            @test_throws ErrorException T.take_output_seed!((;family,seeds=queue))
            @test only(queue)===bad
        end
        incompatible=deepcopy(front)
        only(x for x in incompatible.signature["sorts"] if x["id"]=="Integer")["extra"]=1
        @test_throws ErrorException T.initial_output_seeds(incompatible,family)
        @test_throws ErrorException T.output_construction_seeds(incompatible,family)
    end
end

@testset "有库的输出构造按目录生成，保留多个同族候选和队列顺序" begin
    T=TddESCat
    language=T.output_construction_language(:count,nothing)
    signature=language.sig
    add=T.pure_scalar_operator!(signature,"add",["Integer","Integer"])
    registry,_=T.registry_from(signature,[])
    method=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    front=(;signature,library=[method],output=language.output)
    legacy=T.output_construction_seeds(front,:count)
    seeds=T.initial_output_seeds(front,:count)
    @test length(seeds)>1 && seeds==legacy
    @test all(s->!hasproperty(s,:pending_base),seeds)
    task=(family=:count,seeds=seeds)
    @test [T.take_output_seed!(task) for _ in eachindex(legacy)]==legacy
    @test isempty(seeds)
end
