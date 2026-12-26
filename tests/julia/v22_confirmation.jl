module NativeConfirmationTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function evidence(variant)
    first=("edge",variant)
    second=("edge","unknown")
    series=(;reads=["root","seed","repeat","last","again"],
        judgments=[:same_at_origin,:unresolved,:same_displaced],
        local_checks=[Dict(first=>:supported,second=>:refuted),Dict(first=>:supported),Dict(first=>:supported)])
    proof=T.series_evidence(series)
    @test proof.confidence.response==(;grade=:supported_twice,matches=2,refutations=0,unresolved=1)
    @test !proof.reproduced && proof.strength==3
    @test proof.versions==Set([first])
    @test only(c for c in proof.confidence.contracts if c.version=="unknown").unresolved==2
    proof
end

@testset "同一连续确认组按版本核验，缺测不支持重绑" begin
    @test isnothing(N.CHANNEL[])
    reference=evidence("original")
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        sequence=w.kernel.sequence
        @test evidence("original")==reference
        other=evidence("other")
        @test other.versions!=reference.versions
        @test w.kernel.sequence==sequence+1
        N.begin_dispatch!()
        @test isempty(w.ledger.series_proofs)
        Base.include(Module(),joinpath(@__DIR__,"effect_comparison_integration.jl"))
    end
    @test isnothing(N.CHANNEL[])
end
end
