module NativePaymentTests
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory

@testset "逐次核验独立来源、运动恢复付款和优先权撤回" begin
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        N.begin_dispatch!()
        n=worker.kernel.sequence
        for i in 1:4
            group=Dict("train"=>"old$i","test"=>"new$i","repeat"=>"new$i")
            @test T.outside_confirmation_sources(group,"test",("train",))
            @test T.assess_source_independence(group,"test",("train","train")).source_groups==["old$i"]
            @test !T.outside_confirmation_sources(group,"test",("train","repeat"))
            @test T.assess_source_independence(group,"test",("missing","repeat")).status==:overlap
        end
        @test worker.kernel.sequence==n+3
        N.begin_dispatch!()
        @test isempty(worker.ledger.origins)
        for file in ("v19_confirmation_sources.jl","v19_source_capability.jl","v21_metered_motion.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
        @test Set(first.(collect(keys(worker.ledger.motion))))==Set(1:8)
        N.begin_dispatch!()
        @test isempty(worker.ledger.motion)
    end
end
end
