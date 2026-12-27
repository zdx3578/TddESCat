module UnclaimedImages
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
@testset "遗漏提问按实际读数与已消费端口限制" begin
    rng=MersenneTwister(63)
    inputs=[NTuple{9,Int}[(rand(rng,1:3),rand(rng,0:4),rand(rng,0:4),rand(rng,0:4),rand(rng,0:4),
            rand(rng,-1:2),rand(rng,0:1),rand(rng,0:1),rand(rng,0:1)) for _ in 1:rand(rng,1:75)] for _ in 1:150]
    agenda=[[(;action=Dict("id"=>rand(rng,1:5)),mode=rand(rng,["repeat","subsequent","before_partition"]),
              scope=string(rand(rng,1:6)),facts=fill("event",rand(rng,1:4)),first_sequence=rand(rng,1:5))
              for _ in 1:rand(rng,1:40)] for _ in 1:120]
    expected=T.unclaimed_dimensions.(inputs)
    order=T.observation_agenda.(agenda)
    N.with_backend(N.contract()) do
        for (a,b) in zip(inputs,expected)
            @test T.unclaimed_dimensions(a)==b
        end
        for (a,b) in zip(agenda,order)
            @test T.observation_agenda(a)==b
        end
        @test T.unclaimed_dimensions([(1,3,3,3,6,-1,1,0,1),(2,2,4,0,0,-1,1,1,0),
            (3,5,5,0,9,2,1,1,1),(3,2,4,0,3,2,1,0,0),(3,2,4,0,6,3,1,0,0)])==
            [(1,1,-1,6),(3,3,2,9),(4,4,-1,4)]
        @test isempty(T.unclaimed_dimensions(NTuple{9,Int}[]))
        @test isempty(T.observation_agenda(NamedTuple[]))
        include("v21_unclaimed.jl")
    end
end
end
