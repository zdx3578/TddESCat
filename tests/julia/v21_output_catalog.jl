using Test,TddESCat

@testset "同一目录共享编译，逐题过滤、恢复、撤证及实际取用保持独立" begin
    T=TddESCat
    family=:translation
    lang=T.output_construction_language(family,nothing)
    add=T.pure_scalar_operator!(lang.sig,"add",["Integer","Integer"])
    registry,_=T.registry_from(lang.sig,[])
    entry=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    language=merge(lang,(;entries=[entry]))
    id=entry["stable_id"]
    fresh=Set([id])
    bank=T.RelationConstructionBank()
    batch=IdDict{Any,Any}()
    function staged(question;tested=String[])
        front=T.typed_relation_catalog(question,lang.sig,lang.entries,T.output_atoms(family),
            lang.output,NamedTuple[];share_catalog=true)
        for p in tested
            front.tested[p]=(;answer=:unknown)
        end
        original=(;front,family,base_question=question)
        result=T.stage_output_catalog!((;constructions=bank),original,language,fresh;batch)
        @test result.status==:created
        @test result.task.front.tested===front.tested
        @test result.task.inherited==fresh
        @test T.stage_output_catalog!((;constructions=bank),original,language,fresh;batch).status==:existing
        return result.task
    end
    a=staged("first")
    b=staged("second")
    eager=filter(x->!isempty(x.library),T.output_construction_seeds(a.front,family))
    @test length(eager)==length(a.seeds)==length(b.seeds)==2
    @test length(batch)==1
    @test a.seeds!==b.seeds && a.front.tested!==b.front.tested
    @test all(x->hasproperty(x,:catalog_template),a.seeds)
    @test all(x.signature===y.signature for (x,y) in zip(a.seeds,b.seeds))
    @test getproperty.(eager,:program)==getproperty.(a.seeds,:program)
    c=staged("tried";tested=[eager[1].program])
    @test only(c.seeds)===a.seeds[2]
    @test isempty(T.staged_output_seeds!(batch,a.front,family,Set(["unrelated"])))
    @test isempty(T.staged_output_seeds!(batch,deepcopy(a.front),family,Set(["unrelated"])))
    @test length(batch)==2
    if haskey(ENV,"TDDE_CATALOG_CASE")
        T.atomic_json(ENV["TDDE_CATALOG_CASE"],T.pack_cognition((;family,front=a.front,eager,a=a.seeds,b=b.seeds)))
    end
    path=T.generation_path(a.front,a.seeds[1],(;kind="seed",probe=nothing,attribute=nothing))
    a.seeds[1]=merge(a.seeds[1],(;generation_paths=NamedTuple[path]))
    @test !hasproperty(b.seeds[1],:generation_paths)
    function roundtrip(value)
        epoch=T.CognitiveEpoch()
        T.pack_cognition(value;epoch)
        info=T.pack_cognition(value;epoch)
        wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,info.root)))
        return T.unpack_cognition(wire),info
    end
    (ra,rb),small=roundtrip((a,b))
    _,full=roundtrip((merge(a,(;seeds=deepcopy(eager),)),merge(b,(;seeds=deepcopy(eager),))))
    @test small.examined<full.examined
    @test small.reachable<full.reachable
    @test ra.seeds!==rb.seeds && ra.seeds[1].signature===rb.seeds[1].signature
    @test ra.seeds[1].library===ra.front.library
    image=T.take_output_seed!(ra)
    @test image==merge(eager[1],(;generation_paths=NamedTuple[path]))
    @test !hasproperty(image,:catalog_template)
    changes=NamedTuple[]
    @test isnothing(T.revalidate_generation(image,Set([path.definition]),changes,:candidate))
    @test only(changes).path==path
    empty!(image.signature["operators"])
    @test T.take_output_seed!(rb)==eager[1]
    @test T.take_output_seed!(rb)==T.take_output_seed!(ra)==eager[2]
    @test isempty(ra.seeds) && isempty(rb.seeds)
    original=b.seeds[1]
    for bad in (merge(original,(;program=eager[2].program)),merge(original,(;catalog_template="unverified")),
                merge(original,(;library=deepcopy(original.library))),merge(original,(;extra=true)))
        local queue=NamedTuple[bad]
        @test_throws ErrorException T.take_output_seed!(merge(b,(;seeds=queue)))
        @test only(queue)===bad
    end
    @test_throws ErrorException T.take_output_seed!(merge(b,(;family=:count)))
    @test first(b.seeds)===original
    damaged=deepcopy(b)
    pop!(damaged.seeds[1].signature["operators"])
    @test_throws ErrorException T.take_output_seed!(damaged)
    @test length(damaged.seeds)==2
    @test T.take_output_seed!(b)==eager[1]
end
