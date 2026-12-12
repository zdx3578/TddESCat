using Test, TddESCat

@testset "同一谓词的不同数值输出应分别验证，归因须有共同结论" begin
    G=TddESCat
    # Pure integer predictions. No dispatch or synthetic public observations.
    domain=(:positive,1)
    other=(:positive,2)
    function reading(expected;actual=2,key=domain,eligible=true)
        status=isnothing(expected) || isnothing(actual) ? :unknown :
            expected==actual ? :supported : :refuted
        return (;key,status,actual,eligible)
    end
    verdict(rows...)=G.guard_attribution_verdicts(rows)[domain].status
    yes=reading(2)
    no=reading(1)
    @test isempty(G.guard_attribution_verdicts(()))
    @test verdict(yes)==:supported
    @test verdict(no)==:refuted
    @test verdict(no,reading(4),reading(7))==:refuted
    @test verdict(yes,reading(abs(-2)))==:supported
    @test verdict(yes,no)==verdict(no,yes)==:unresolved
    @test verdict(no,yes,no)==verdict(yes,no,yes)==:unresolved
    @test verdict(no,reading(1;actual=3))==:unresolved
    @test verdict(yes,reading(3;actual=3))==:unresolved
    for missing in (reading(nothing),reading(2;actual=nothing),reading(1;eligible=false),reading(2;eligible=false))
        @test verdict(missing,no)==verdict(no,missing)==:unresolved
        @test verdict(missing,yes)==verdict(yes,missing)==:unresolved
    end
    results=G.guard_attribution_verdicts([no,reading(2;key=other),reading(3)])
    @test results[domain]==(status=:refuted,actual=2)
    @test results[other]==(status=:supported,actual=2)
    full=(operand=(components=[1,3,4],),)
    summary=(operand_digest=G.semantic_hash(full.operand),)
    @test G.effect_operand_digest(full)==G.effect_operand_digest(summary)
    @test G.effect_operand_digest(full)!=G.effect_operand_digest((operand=(components=[1,3],),))
end
