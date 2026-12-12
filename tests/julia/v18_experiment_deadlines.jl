using Test, TddESCat

@testset "临界实验按完整命令和题目轮转，不因同命令多票增权" begin
    T=TddESCat
    x,y=(6,2,3),(6,2,4)
    rows=[(;action,question,required=2,admitted=true)
        for (action,question) in ((x,"b"),(y,"c"),(x,"a"),(x,"a"))]
    allocation=[T.experiment_rotation(rows,[(1,-1,-1)],2,i) for i in 0:7]
    @test all(r->r.due==[x,y],allocation)
    @test all(r->r.turn==:coverage && isnothing(r.selected),allocation[1:2:end])
    @test [r.selected for r in allocation[2:2:end]]==[
        (;action=x,question="a"),(;action=y,question="c"),
        (;action=x,question="b"),(;action=y,question="c")]
    @test isnothing(T.experiment_rotation(rows,[],2,3).turn)
    @test isnothing(T.experiment_rotation(rows,[(1,-1,-1)],3,3).turn)
end

@testset "准备实验只同未访覆盖轮转，保留已开启的分支" begin
    T=TddESCat
    # A finite set of competing commands. No outcome or trial receipt.
    action=Dict("id"=>1)
    open_command=(;source=:base,action=Dict("id"=>2),question="coverage",ready=true,control=false,
        unit=:public_coverage,unvisited=true,comparison_scope="coverage")
    start=(;source=:public_goal,action,question="start",ready=true,control=false,contrast=true,
        reason="prepare_observed_effect",unit=:controlled_contrast,unvisited=false,comparison_scope="contrast",
        planning_service=(;linked=false,binding=false),
        capability=(;previous=nothing,goal=(;condition=(;producer=action))))
    other=merge(open_command,(;source=:repeat_confirmation,action=Dict("id"=>3),question="other",
        unvisited=false,comparison_scope="contrast",unit=:controlled_contrast))
    offers=NamedTuple[open_command,start,other]
    ready=Set(p.question for p in offers)
    inputs=(;protect=true,compatible=true,enabled=true,remaining=2,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=true,scientific_domains=Dict())
    rank(i;kwargs...)=T.select_action_group(offers,ready,ready,i,merge(inputs,(;kwargs...)))
    @test rank(0).choice==open_command
    @test rank(1).choice==start
    @test rank(2).choice==open_command
    @test rank(3).choice==start
    @test rank(3;remaining=3).choice==open_command
    @test rank(3;remaining=typemax(Int)).choice==open_command
    @test rank(3;experiment_deadline_version=0).choice==open_command
    @test !hasproperty(rank(3;experiment_deadline_version=0).comparison,:deadline)
    @test only(rank(3).comparison.deadline.rows).service==:leader
    pinned=rank(3;coverage_start=false,branches=Set(["coverage"]))
    @test pinned.choice==open_command
    @test only(pinned.comparison.deadline.rows).reason==:protected
    @test only(pinned.comparison.deadline.rows).service==:not_served
    push!(offers,merge(start,(;question="also")))
    offers[1]=merge(open_command,(;action))
    push!(ready,"also")
    @test [r.service for r in rank(0).comparison.deadline.rows]==[:accompanying,:not_served]
    @test [r.service for r in rank(1).comparison.deadline.rows]==[:not_served,:leader]
    @test T.experiment_dispatch_cost(start)==(;kind=:pair,required=2)
    chain=(;chain=[(1,2),(2,3)],stage=0,confirmed=[],condition=(;producer=action))
    longer=merge(start,(;capability=(;previous=nothing,goal=chain)))
    @test T.experiment_dispatch_cost(longer)==(;kind=:chain,required=3)
    @test isnothing(T.experiment_dispatch_cost(merge(start,(;capability=(;previous=1)))))
end
