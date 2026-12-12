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
