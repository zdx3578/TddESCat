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
    session=N.with_backend(N.contract()) do
        @test_throws ErrorException N.member_quotients!(nothing,[counter])
        response=N.member_quotients!(N.CHANNEL[],queries)
        @test response==expected
        @test response[2].allowed==[2] && response[2].blocked==[(1,1),(3,3)]
        pop!(response[1].projection)
        @test response[3]==expected[3]
        worker=N.CHANNEL[]
        cache=worker.members
        sent=cache.sent
        @test sent==length(unique(queries)) && cache.requested==length(queries)
        # Every occurrence, even a duplicate within a batch, has fresh
        # storage. Mutating the caller's inputs and outputs cannot poison
        # another occurrence of the same proof.
        copied=deepcopy(counter)
        hits=N.member_quotients!(worker,[copied,isolated,counter])
        @test hits==expected[1:3] && cache.sent==sent && cache.batches==1 && cache.reused==2
        pop!(copied.pairs)
        empty!(hits[1].forest)
        @test hits[3]==expected[3] && only(N.member_quotients!(worker,[counter]))==expected[1]
        # Identical quotient sets do not imply the same ordered forest,
        # exclusion reasons or witnesses.
        changed=merge(counter,(;pairs=[(1,4),(1,4),(2,3),(3,4)]))
        other=merge(counter,(;excluded=[5,1]))
        mix=[counter,changed,isolated,other]
        @test N.member_quotients!(worker,mix)==N.member_reference.(N.member_request.(mix))
        @test cache.sent==sent+2 && cache.batches==2 && cache.reused+cache.sent==cache.unique_rows
        @test cache.words<=N.MEMBER_CACHE_WORDS
        cache.rows[counter].projection[1]=2
        @test_throws ErrorException N.member_quotients!(worker,[counter])
        worker
    end
    @test_throws ErrorException N.member_quotients!(session,[counter])
    # Eviction only changes the cost of a later query, never admissibility.
    cache=N.MemberCache()
    cache.words=N.MEMBER_CACHE_WORDS
    cache.rows[isolated]=expected[2]
    N.store_members!(cache,counter,expected[1])
    @test length(cache.rows)==1 && haskey(cache.rows,counter) && cache.words<=N.MEMBER_CACHE_WORDS
    huge=merge(isolated,(;pairs=fill((1,1),N.MEMBER_CACHE_WORDS÷2+1)))
    N.store_members!(cache,huge,expected[2])
    @test length(cache.rows)==1 && haskey(cache.rows,counter)
end
end
