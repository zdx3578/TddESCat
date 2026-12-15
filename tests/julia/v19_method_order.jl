using Test, TddESCat

@testset "由上一次生成路径学习枚举顺序，不复制目标或旧答案" begin
    T=TddESCat
    index=T.DependencyIndex()
    for (event,build) in [("first",()->T.numeric_guard_distinctions(Dict("a"=>1,"b"=>2),
            [Dict("a"=>1,"b"=>0),Dict("a"=>0,"b"=>2)],["l","r"])),
            ("second",()->T.count_key_cover([(0,0,1),(1,0,2),(0,1,2)],(),(0,1),(2,)))]
        traces=Dict{Symbol,NamedTuple}()
        Base.ScopedValues.with(T.DISCOVERY_TRACES=>traces) do
            build()
        end
        T.publish_discovery_traces!(index,traces,event)
    end
    sources=T.available_discovery_sources(index,[])
    method=T.discover_cover_method(sources)
    @test method.transport.status==:extended
    @test T.discover_cover_method([sources[1],merge(sources[2],(;reads=["l"]))]).status==:insufficient_sources
    needs=[(;action=Dict("id"=>i)) for i in 1:3]
    strategies=[(;menu=[1,2],event="a",group="A"),(;menu=[2,3],event="b",group="B")]
    training=T.discover_preservation(method,needs,strategies)
    previous=T.parse_json(T.JSON.json((;id="window",phase="settled",preservation_problems=[(;cohort="past",strategies)],
        discovery=(;learning="generated",methods=[(;cohort="past",training.audit)]))))
    held=[(;menu=[2,3],event="c",group="C"),(;menu=[1,3],event="d",group="D")]
    test=T.discover_preservation(method,needs,held;previous,cohort="held")
    rewrite=test.audit.rewrite
    @test rewrite.status==:verified && rewrite.same_result
    @test rewrite.work<test.audit.work && rewrite.executions<=test.audit.executions
    @test only(rewrite.paths).accepted && isnothing(only(rewrite.paths).source)
    @test Set(r.field for r in rewrite.order.material.witnesses)==Set(["quantifier","recovery"])
    @test T.learn_method_order(method,previous,"past",held).status==:insufficient_history
    @test T.learn_method_order(method,previous,"held",strategies).status==:insufficient_history
    @test T.learn_method_order(method,previous,"held",[(;event="unseen",group="B")]).status==:insufficient_history
    @test T.learn_method_order(merge(method,(;definition="withdrawn")),previous,"held",held).status==:insufficient_history
    @test_throws ErrorException T.ordered_productions(merge(rewrite.order,(;definition="invalid")),
        "recovery",(:strategy,:requirement))
    # A changed use can still reject the previously preferred construction.
    run=T.generate_cover_program(method,needs,held,["c","d"];order=rewrite.order) do c
        c.program.recovery==:strategy && c.program.quantifier==:any
    end
    @test run.status==:verified && length(run.paths)==4
end
