module RegionTest
using Test
include("../bench/v22_command_regions.jl")
const C=CommandRegions

function toy(;blocked=false)
    frame=[fill(2,5) for _ in 1:5]
    a=deepcopy(frame)
    a[1][1]=5
    b=deepcopy(frame)
    b[3][2]=1
    arm(x,y,fs)=Dict{String,Any}("command"=>[6,x,y],"frames"=>fs)
    arms=[arm(0,0,[frame]),arm(1,1,[a,frame]),arm(1,3,[a,frame]),arm(3,1,[a,frame]),
          arm(0,3,[b]),arm(0,4,[b])]
    blocked && push!(arms,arm(2,2,[frame]))
    Dict{String,Any}("frame"=>frame,"arms"=>arms),
        Dict{String,Any}("frame"=>frame,"menu"=>[6],"exclude"=>[a["command"] for a in arms])
end

@testset "命令坐标的有序域、共同终点与不同的过程" begin
    C.N.with_backend(C.N.contract()) do
        panel,request=toy()
        result=C.discover(panel,request)
        @test (result.quotient.classes,result.quotient.blocks,result.quotient.conflicts)==(3,2,1)
        rows=Dict(r.command=>r for r in result.proposals)
        @test rows[(6,3,3)].kind=="product"
        @test rows[(6,2,2)].kind=="interval"
        @test rows[(6,3,0)].kind=="neighbor"
        @test all(Tuple(c) ∉ keys(rows) for c in request["exclude"])
        @test all(length(r.witness)>=2 for r in result.proposals if r.kind=="product")
        opposite=C.discover(toy(;blocked=true)...)
        @test any(!isempty(c.blocked) for c in opposite.classes)
        @test !any(r.command==(6,3,3) for r in opposite.proposals)
        @test_throws ErrorException C.discover(merge(panel,Dict("answers"=>[1])),request)
        @test_throws ErrorException C.discover(panel,merge(request,Dict("exclude"=>Any[])))
        @test_throws ErrorException C.discover(panel,merge(request,Dict("frame"=>[[3]])))
    end
end
end
