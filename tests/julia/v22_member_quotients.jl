module MemberQuotientTests
using Test,TddESCat,Random
const N=TddESCat.NativeActionCategory

@testset "成员方程按输入行给出精确核和原生连接见证" begin
    counter=(;width=5,pairs=[(1,4),(2,3),(3,4)],excluded=[5])
    isolated=(;width=3,pairs=Tuple{Int,Int}[],excluded=[3,1])
    @test only(N.member_quotients!(nothing,[counter]))==
        (;projection=[1,1,1,1,2],forest=[1,2,3],allowed=[1],blocked=[(2,5)])
    @test isempty(N.member_quotients!(nothing,[]))
    for bad in ((;width=0,pairs=[],excluded=[]),merge(counter,(;pairs=[[1,6]])),
                merge(counter,(;pairs=[(true,1)])),merge(counter,(;pairs=[(1,)])),
                merge(counter,(;excluded=[0])),merge(counter,(;excluded=[true])))
        @test_throws ArgumentError N.member_quotients!(nothing,[bad])
    end
    wire=[1,5,3,1,1,1,1,1,1,2,1,2,3,1,2,5]
    @test N.member_reply(wire,[counter])==N.member_quotients!(nothing,[counter])
    for i in eachindex(wire)
        bad=copy(wire); bad[i]+=1
        @test_throws ErrorException N.member_reply(bad,[counter])
    end
    @test_throws ErrorException N.member_reply(wire[1:end-1],[counter])
    @test_throws ErrorException N.member_reply([wire;8],[counter])
    rng=MersenneTwister(78)
    queries=NamedTuple[counter,isolated,counter]
    for n in 1:8, _ in 1:8
        push!(queries,(;width=n,pairs=[(rand(rng,1:n),rand(rng,1:n)) for _ in 1:rand(rng,0:15)],
                        excluded=rand(rng,1:n,rand(rng,0:n))))
    end
    expected=N.member_quotients!(nothing,queries)
    N.with_backend(N.contract()) do
        @test_throws ErrorException N.member_quotients!(nothing,[counter])
        response=N.member_quotients!(N.CHANNEL[],queries)
        @test response==expected
        @test response[2].allowed==[2] && response[2].blocked==[(1,1),(3,3)]
        pop!(response[1].projection)
        @test response[3]==expected[3]
    end
end
end
