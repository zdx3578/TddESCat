module V22NativeLineage
using Test, TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory
N.with_backend(N.contract()) do
    worker=N.CHANNEL[]
    @testset "仅独立新根可以复用生成器，按原序保留首个证明" begin
        rng=MersenneTwister(5210)
        function check(items)
            selected=T.native_revision_pair(worker,items)
            @test selected==T.recorded_revision_pair(items)
            selected
        end
        equal(g)=(;groups=g,distinct=[[1,2]])
        inclusion(g)=(;groups=g,distinct=[[2],[1,2]])
        @test isempty(check(NamedTuple[]))
        @test check([equal(["a"]),equal(["b"]),inclusion(["a"]),inclusion(["b"])])==[3,4]
        @test check([inclusion(["a"]),equal(["a"]),equal(["b"]),inclusion(["a","b"])])==[2,3]
        @test check([equal(["a"]),equal(["a","b"]),inclusion(["b"])])==[3]
        @test isempty(check([(;groups=["x"],distinct=[[1],[2]])]))
        for trial in 1:350
            items=NamedTuple[]
            for _ in 1:rand(rng,1:16)
                groups=sort!(unique(string.(rand(rng,1:6,rand(rng,1:4)))))
                rows=unique([sort!(unique(rand(rng,1:6,rand(rng,1:4)))) for _ in 1:rand(rng,2:6)])
                push!(items,(;groups,distinct=rows))
            end
            check(items)
        end
        arm(n,value=1)=(;supplied=n,call=(;answer=(;value)))
        @test T.revision_trial([arm(4),arm(2),arm(4)],(;value=1))==:fewer_rows
        @test T.revision_trial([arm(4),arm(2),arm(5)],(;value=1))==:no_reduction
        @test T.revision_trial([arm(4),arm(2,2),arm(4)],(;value=1))==:regression
        @test T.revision_trial([arm(4),arm(4),arm(4)],(;value=1))==:no_reduction
    end
    @testset "原生核验生成器提议和重新激活" begin
        for suite in ("v21_generator_publication","v21_generator_lineage")
            Base.include(Module(),joinpath(@__DIR__,suite*".jl"))
        end
    end
end
end
