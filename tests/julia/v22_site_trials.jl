using Test, JSON
include(joinpath(@__DIR__,"..","bench","v22_site_trials.jl"))

@testset "从过往职责产生下一次试验，当前命令和回执不参与选择" begin
    T=SiteTrials
    start=(;op="start",frame=[[1,0,1,2,0]])
    change=[[1,1,1,2,0]]
    light=[[0,0,0,0,0]]
    first=(;op="issue",command=[6,1,2],targets=[[2,1]])
    other=(;op="issue",command=[6,2,1],targets=[])
    receipt(i,f;ok=true)=(;op="close",frame=f,event=string(i),continuous=ok)
    items=Any[start,first,receipt(1,change),other,receipt(2,start.frame),first,
              receipt(3,change),other,receipt(4,light),other,receipt(5,change)]
    function answers(msg)
        sink=IOBuffer()
        input=IOBuffer(join(JSON.json.(msg),"\n")*"\n")
        n=T.solve(input,sink)
        seekstart(sink)
        result=JSON.parse.(readlines(sink))
        @test length(result)==n
        result
    end
    decisions=answers(items)
    @test all(isempty(r["trials"]) for r in decisions[1:4])
    r=only(last(decisions)["trials"])
    @test r["teachers"]==["1","3"]
    @test r["command"]==[6,1,2]
    @test r["positive"]==1 && r["prior"]==0 && r["target"]==1
    @test [2,1,0,1] in r["predictions"]
    @test r["unsupported"]==3
    alternate=copy(items)
    alternate[10]=(op="issue",command=[2,-1,-1],targets=[[3,1]])
    alternate[11]=receipt(5,light)
    @test answers(alternate)==decisions
    cut=copy(items)
    cut[9]=receipt(4,light;ok=false)
    @test isempty(last(answers(cut))["trials"])
    missing=copy(items)
    missing[2]=missing[6]=merge(first,(;targets=[]))
    @test isempty(last(answers(missing))["trials"])
    @test_throws ErrorException answers([items;Any[first,receipt(5,light)]])
    @test_throws ErrorException answers([items;Any[(;op="issue",command=[7,-1,-1],targets=[]),receipt(6,light)]])
end
