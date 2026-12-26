module HistoryPaths
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory

@testset "共用有序前缀，缺边、冲突、回执身份分别复核" begin
    model=Dict{String,Any}("initial"=>0,"origin"=>"root","edges"=>Dict(
        "0"=>Dict("a"=>Dict("state"=>1,"output"=>"x"),"unused"=>Dict("state"=>0,"output"=>"k")),
        "1"=>Dict("b"=>Dict("state"=>0,"output"=>"y"))))
    paths=[[(;input,output,event="r$i-$k") for (k,(input,output)) in
        enumerate([("a","x"),("b",iseven(i) ? "y" : "z"),("a","x"),("c","y"),("a","x")])] for i in 1:20]
    rng=MersenneTwister(4837)
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        report=T.native_history_paths(worker,model,paths)
        @test (report.steps,report.nodes,report.evaluated,report.edges)==(100,9,5,2)
        @test report.walks==[T.frozen_history_walk(model,p) for p in paths]
        @test report.walks[1]==(;status=:contradicted,state=1,event="r1-2")
        @test report.walks[20]==(;status=:unknown,state=1,event="r20-4")
        @test !T.history_agrees(model,[(;origin="root",steps) for steps in paths])
        @test T.history_agrees(model,[(;origin="root",steps) for steps in paths[2:2:end]])
        @test !T.history_agrees(model,[(;origin="changed",steps=paths[2])])
        @test T.history_walk(model,[])==(;status=:supported,state=0,event=nothing)
        @test T.history_walk(merge(model,Dict("edges"=>Dict("0"=>Dict()))),paths[1]).status==:unknown
        for i in 1:100
            episodes=[[(input=rand(rng,("a","b","c")),output=rand(rng,("x","y")),event=(i,j,k))
                for k in 1:rand(rng,0:12)] for j in 1:16]
            expected=[T.frozen_history_walk(model,p) for p in episodes]
            reply=T.native_history_paths(worker,model,episodes)
            @test reply.walks==expected
            @test reply.evaluated<=reply.nodes<=reply.steps
        end
    end
end
end
