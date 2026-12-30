module ConditionalBallotTests
using Test,TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
include("v22_conditional_ballot.jl")
include("v22_purpose_contract.jl")
const C=GeneratedPurposeCandidateTests
@testset "遍历命令与原生成入口的仲裁都封存在实收以前" begin
    menu=G.Command[(6,2,3),(2,-1,-1)]
    @test coverage_ballot((;offers=(),offer=nothing),menu,2).selected==first(menu)
    @test coverage_ballot((;offers=(),offer=nothing),reverse(menu),1).selected==last(menu)
    @test_throws ErrorException coverage_ballot((;offers=(),offer=nothing,purpose=:checked),menu,2)
    baseline,comparison=C.compare(progress=true)
    ranked=coverage_ballot(baseline,reverse(C.menu),3)
    @test ranked.without==C.second
    @test ranked.selected in (C.second,baseline.offer.command)
    @test ranked.changed==(ranked.selected!=C.second)
    @test_throws ErrorException coverage_ballot(comparison,C.menu,3)
end
end
