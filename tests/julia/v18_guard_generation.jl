using Test, TddESCat

@testset "守卫方法的首创归因与三值反例" begin
    # Pure Boolean predicates over integers. No game, dispatch or receipt.
    G=TddESCat
    groups=[(;active=[Dict("id"=>"parity")])]
    history=G.guard_generation(groups,"even",1)
    expected=[(;verdict=iseven(i) ? G.proven : G.disproven) for i in 1:4]
    ordinary=G.propose_guard!(history,"(even x)",4,"ordinary";generator="predicate")
    G.judge_guard!(history,ordinary,expected,eachindex(expected)) do
        [(;verdict=e.verdict,witness=nothing) for e in expected]
    end
    trace=G.construction_method_call("parity",["even"])
    for kind in ("definition_compression","equivalent_source")
        proposal=G.propose_guard!(history,"(even x)",4,kind;trace)
        proposal["outcome"]="reused"
        attribution=G.guard_application(proposal,1,trace,[])["generation"]
        @test attribution["first"]==1 && attribution["order"]>1 && attribution["kind"]==kind
    end
    for unknown_only in (true,false)
        program=unknown_only ? "(partial-even x)" : "(partial-odd x)"
        proposal=G.propose_guard!(history,program,4,"first_generation";trace)
        G.judge_guard!(history,proposal,expected,eachindex(expected)) do
            [(;verdict=i==1 ? G.unknown_truth : iseven(i)==unknown_only ? G.proven : G.disproven,
               witness=nothing) for i in eachindex(expected)]
        end
        @test proposal["first"]==proposal["order"]
        @test proposal["unknown"]["index"]==1
        @test proposal["outcome"]==(unknown_only ? "unknown" : "counterexample")
        @test unknown_only || proposal["counterexample"]["index"]==2
    end
    record=G.guard_generation_record(history)
    @test record["version"]==1 && record["proposals"][1]["outcome"]=="supported"
end

@testset "跨用途偏好按不同来源计数，同一候选集合双序复算" begin
    T=TddESCat
    default=[("a",),("b",),("c",),("d",)]
    hint(op,scope,status="supported")=(;operators=[op],scope,status)
    sources=[hint("a","x"),hint("a","x"),hint("b","x"),hint("b","y"),
        hint("d","x"),hint("d","z"),hint("d","x","refuted"),hint("c","current")]
    @test T.guard_binding_support(default,sources,"current")==[1,2,0,0]
    order=T.guard_binding_order(default,sources,"current")
    @test order==[2,1,3,4]
    block=(;order,default,attempted=[2,3,4,5],start=2)
    entry(key,outcome,first) = Dict("first"=>first,"program"=>key,"outcome"=>outcome,
        "kind"=>outcome=="reused" ? "equivalent_source" : "first_generation")
    rows=[entry("prior","supported",1),entry("p","supported",2),entry("q","unknown",3),
        entry("prior","reused",1),entry("p","reused",2)]
    report=T.guard_search_comparison(block,rows)
    @test report.delta==1 && report.evaluated==2 && report.applied.index==2
    @test report.original.program==report.applied.program=="p"
    @test report.original.evaluations==2 && report.applied.evaluations==1
    rows[2]["outcome"]="counterexample"
    @test isnothing(T.guard_search_comparison(block,rows).delta)
    rows[3]["outcome"]="supported"
    @test T.guard_search_comparison(block,rows).delta == -1
    rows[2]["outcome"]="evaluation_error"
    @test isnothing(T.guard_search_comparison(block,rows))
    @test isnothing(T.guard_search_comparison(merge(block,(attempted=[2],)),rows))
end
