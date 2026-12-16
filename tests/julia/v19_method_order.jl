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
    groups=Dict(r=>"g-"*r for r in ("first","second","l","r"))
    sources=T.available_discovery_sources(index,[];groups)
    method=T.discover_cover_method(sources)
    @test method.transport.status==:extended
    @test T.discover_cover_method([sources[1],merge(sources[2],(;reads=["l"]))]).status==:insufficient_sources
    needs=[(;action=Dict("id"=>i)) for i in 1:3]
    strategy(menu,event)=(;menu,event,group=uppercase(event),before="pre"*event,prior_group="prior"*event)
    strategies=[strategy([1,2],"a"),strategy([2,3],"b")]
    training=T.discover_preservation(method,needs,strategies)
    previous=T.parse_json(T.JSON.json((;id="window",phase="settled",preservation_problems=[(;cohort="past",strategies)],
        discovery=(;learning="generated",methods=[(;cohort="past",training.audit)]))))
    held=[strategy([2,3],"c"),strategy([1,3],"d")]
    test=T.discover_preservation(method,needs,held;previous,cohort="held")
    rewrite=test.audit.rewrite
    @test rewrite.status==:verified && rewrite.same_result
    @test training.audit.producer==training.audit.primary==:default_order
    @test test.audit.producer==test.audit.primary==:learned_order
    @test test.audit.work==rewrite.work<test.audit.comparison[3].work
    @test test.audit.paths==rewrite.paths && test.audit.elapsed_ns==rewrite.elapsed_ns
    @test test.result==T.preservation_problem(needs,held)
    @test length(rewrite.reference_paths)==4 && only(test.audit.paths).accepted
    missing=[(;event="free",group="free")]
    @test T.learn_method_order(method,previous,"held",missing).status==:insufficient_history
    overlap=[merge(first(held),(;prior_group="A"))]
    @test T.learn_method_order(method,previous,"held",overlap).status==:insufficient_history
    third=T.parse_json(T.JSON.json((;id="second",phase="settled",preservation_problems=[(;cohort="held",strategies=held)],
        discovery=(;learning="generated",methods=[(;cohort="held",test.audit)]))))
    next=T.discover_preservation(method,needs,[strategy([2],"e")];previous=third,cohort="later")
    @test next.audit.producer==:learned_order && next.audit.rewrite.order.material.window=="second"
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
