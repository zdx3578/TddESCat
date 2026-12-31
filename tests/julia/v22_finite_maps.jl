module FiniteMapTests
using Test,TddESCat
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery

function examples()
    cases=NamedTuple[]
    to_rows(f)=[collect(row) for row in eachrow(f)]
    function ask(before,after;budget=65536)
        origin=string("window/",length(cases)+1)
        result=D.discover(before,after;origin,budget)
        @test result.authority===false && result.certificate.charged<=budget
        @test result==D.discover(before,after;origin,budget,solve=qs->T.NativeActionCategory.member_reference.(qs))
        push!(cases,(;before=to_rows(before),after=to_rows(after),origin,budget,result))
        for c in result.candidates
            eq=D.occurrences(before,after,result,c.request;origin)
            @test all(!isempty,eq.edges) && all(!isempty,eq.excluded)
            proof=result.certificate
            index=proof.slots[c.request]
            witness=proof.answers[index]
            @test length(witness.forest)==length(proof.colors)-maximum(witness.projection)
            @test sum(length,eq.edges;init=0)+sum(length,eq.excluded;init=0)>=length(before)
            @test all(q->checkbounds(Bool,after,q[2]+1,q[1]+1),c.target)
        end
        result
    end
    before=[0 1 2 0 0]
    after=[0 0 2 1 0]
    r=ask(before,after)
    joint=only(filter(c->length(c.colors)==2 && c.ports==(1,2),r.candidates))
    @test joint.colors==[1,2] && joint.shared && !joint.copy && joint.step==(1,0)
    @test joint.source==[(1,0),(2,0)] && joint.target==[(2,0),(3,0)]
    @test any(c->c.colors==[1] && c.step==(2,0) && !c.shared && c.copy,r.candidates)
    @test !any(c->c.colors==[2],r.candidates)
    @test_throws ErrorException D.occurrences(before,after,r,joint.request;origin="other")
    @test_throws ErrorException D.occurrences(after,before,r,joint.request;origin="window/1")
    tampered=deepcopy(r)
    tampered.certificate.requests[1].pairs[1]=(2,2)
    @test_throws ErrorException D.occurrences(before,after,tampered,joint.request;origin="window/1")
    @test_throws ErrorException D.discover(before,after;solve=_ -> [])
    @test_throws ErrorException D.discover(before,after;solve=qs->begin
        ans=T.NativeActionCategory.member_reference.(qs)
        ans[1].projection[1]+=1
        ans
    end)
    @test_throws ErrorException Base.ScopedValues.with(T.NativeActionCategory.CHANNEL=>:live) do
        D.discover(before,after;solve=_->[])
    end
    N=T.NativeActionCategory
    N.with_backend(N.contract()) do
        @test D.discover(before,after;origin="window/1")==r
    end
    @test ask(before,before).state=="unknown"
    @test isempty(ask([0 1 1 0 1],[0 0 1 1 1]).candidates)
    @test isempty(ask([0 1 1],[1 1 1]).candidates)
    @test any(c->c.ports==(2,1) && c.shared,ask([0 1 0;0 1 0],[1 1 0;0 0 0]).candidates)
    for n in (0,1,r.certificate.charged-1)
        partial=ask(before,after;budget=n)
        @test partial.state=="pending" && isempty(partial.candidates)
    end
    @test_throws ArgumentError D.discover(before,after;budget=-1)
    @test_throws ArgumentError D.discover(before,after[:,1:4])
    @test_throws ArgumentError D.discover(before,fill(false,size(before)))
    @test_throws ArgumentError D.discover(before,fill(-1,size(before)))
    # Exhaust every pair of 2 x 2 Boolean-labelled images. Integer tags
    # are arbitrary and can be permuted without changing the equations.
    image(i)=reshape([iszero(i & 1<<j) ? 10 : 500 for j in 0:3],2,2)
    for i in 0:15, j in 0:15
        ask(image(i),image(j))
    end
    cases
end

@testset "公共端口生成关系，单轴必要条件与全部成员回代" begin
    cases=examples()
    if !isempty(ARGS)
        open(only(ARGS),"w") do stream
            for row in cases
                println(stream,T.JSON.json(row))
            end
        end
    end
end
end
