module PartialRoleTest
using Test
include("../bench/v22_partial_roles.jl")
const P=PartialRoleTrials
const S=P.S

function panel(groups)
    before=zeros(Int,6*length(groups))
    for i in eachindex(groups)
        before[6i-4:6i-3].=7
    end
    arms=Any[]
    for (i,keys) in pairs(groups),(j,k) in pairs(keys)
        after=copy(before)
        if j==1
            after[6i-4:6i-3].=4
        end
        push!(arms,Dict{String,Any}("command"=>[6,6i-5+k,0],"frames"=>[[after]]))
    end
    Dict{String,Any}("frame"=>[before],"arms"=>arms)
end

@testset "同形只提问，实际共同测量的条件才能接续" begin
    S.N.with_backend(S.N.contract()) do
        p=panel([(0,1),(0,2),(1,2)])
        @test isempty(only(first(S.learn([p]))).charts)
        models,rules=P.learn([p])
        raw=S.GeneratedBranchTrials.observations(p)
        dense=P.G.transfer_observations(raw)
        sparse=P.G.transfer_observations(raw;changed_only=true)
        @test P.incidence([dense])==P.incidence([sparse])==only(models).sections
        pairs_in(t)=sum(length(r.answers) for instances in values(t.classes) for r in instances)
        @test pairs_in(dense)==18 && pairs_in(sparse)==3
        proof=only(only(models).sections)
        @test proof.keys==[(6,0,0),(6,1,0),(6,2,0)]
        @test proof.origins==[(1,1,0),(1,7,0),(1,13,0)]
        @test proof.supports==[[1,2],[1,3],[2,3]]
        @test proof.edges==[(1,2,1),(2,3,3)]
        @test map(r->r.proof.status,rules)==["constant","inseparable","constant"]
        target=Dict{String,Any}("frame"=>[[0,0,7,7,0]],"menu"=>[6],"commands"=>[[6,i,0] for i in 2:4])
        @test map(c->c.after,S.predict(models,rules,target))==[[4,4],nothing,[7,7]]
        @test isempty(S.predict(models,rules,merge(target,Dict("frame"=>[[0,0,7,8,0]]))))
        @test isempty(only(first(P.learn([panel([(0,),(0,),(1,),(1,)])]))).charts)
        @test isempty(only(first(P.learn([panel([(0,1)])]))).charts)
        @test_throws ErrorException P.learn([p,p])
        @test_throws ErrorException P.learn([merge(p,Dict("answers"=>[]))])
        @test_throws ErrorException S.predict(models,rules,merge(target,Dict("answers"=>[])))
        comparisons=P.bind(P.prepare([p],5),target,5)
        @test length(comparisons.control)==5
        for group in comparisons.answers
            @test sort!(reduce(vcat,[p.commands for p in group.plans]))==target["commands"]
            @test [p.k for p in group.plans]==collect(1:5)
        end
    end
end

@testset "撤证不自动扩大原用途，保留其他实测证明" begin
    G=P.G
    request=(;application="sample",command=(6,2,0),members=[(2,0),(3,0)])
    previous=(;request...,sources=["1","2"])
    survived=(;request...,sources=["1"],after=[4,4])
    changed=(;request...,sources=["3"],after=[7,7])
    @test G.rebind_transfer(previous,[survived],["2"])==(;status="accepted",covered=["1"],after=[4,4])
    @test G.rebind_transfer(previous,[changed],["1","2"])==(;status="missing_support",covered=String[],after=nothing)
    @test G.rebind_transfer(previous,[changed,survived],["2"]).status=="unresolved"
    @test G.rebind_transfer(previous,[],["1","2"]).status=="lost"
    @test_throws ErrorException G.rebind_transfer(previous,[survived],["1"])
    @test_throws ErrorException G.rebind_transfer(previous,[merge(survived,(;after=[4]))],["2"])
    @test_throws ErrorException G.rebind_transfer(previous,[merge(survived,(;members=reverse(survived.members)))],["2"])
    @test_throws ErrorException G.rebind_transfer(previous,[merge(survived,(;application="stale"))],["2"])
end
end
