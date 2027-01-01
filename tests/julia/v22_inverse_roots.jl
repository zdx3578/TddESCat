using Test, JSON
include(joinpath(@__DIR__,"..","bench","v22_inverse_roots.jl"))

@testset "首个确认来源只从事后回执进入下一次请求" begin
    x=[1,-1,-1]
    action=(;op="issue",command=x,targets=[])
    start=(;op="start",frame=[[1,0,0,0]])
    frame(n)=[[Int(i==n) for i in 1:4]]
    receipt(n)=(;op="close",event=string(n),frame=frame(n+1),continuous=true)
    proof(n)=(;event=string(n),command=x,boundary="continuous",group=string(n))
    query=merge(action,(;targets=[[2,1],[4,1]]))
    issued=Any[start,action,receipt(1),action,receipt(2),query,receipt(3)]
    paid=proof.(1:3)
    wire(rows)=IOBuffer(join(JSON.json.(rows),"\n")*"\n")
    function run(rows,records)
        sink=IOBuffer()
        n=InverseRoots.solve(wire(rows),wire(records),sink)
        seekstart(sink)
        out=JSON.parse.(readlines(sink))
        @test n==length(out)
        last(out)
    end
    both=run(issued,paid)
    @test both["teachers"]==["1","2"]
    @test both["answer"]["verdict"]["answers"][1]["rechecked"]
    @test run(issued,[paid[1],paid[2],merge(paid[3],(;group=nothing))])==both
    for group in ("1",nothing)
        fewer=run(issued,[paid[1],merge(paid[2],(;group)),paid[3]])
        @test fewer["teachers"]==["1"]
        @test !fewer["answer"]["verdict"]["answers"][1]["rechecked"]
    end
    different=merge(action,(;command=[6,0,1]))
    mixed=copy(issued)
    mixed[4]=different
    res=run(mixed,[paid[1],merge(paid[2],(;command=different.command)),paid[3]])
    @test res["teachers"]==["1"]
    @test isnothing(res["answer"]["verdict"])
    restarted=copy(issued)
    insert!(restarted,6,start)
    @test isempty(run(restarted,paid)["teachers"])
    @test_throws ErrorException run(issued,[paid;paid])
    @test_throws ErrorException run(issued,reverse(paid))
    @test_throws ErrorException run(mixed,paid)
    @test_throws ErrorException run(issued[1:end-1],paid)
end
