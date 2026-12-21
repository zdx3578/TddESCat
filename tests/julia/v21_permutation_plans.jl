using Test, TddESCat

@testset "按同色占位约化，区分不可达和预算耗尽" begin
    T=TddESCat
    a,b,c,d=(1,1),(3,1),(5,1),(3,3)
    line=(;ring=[a,b,c],shift=1,command=(6,0,1))
    cross=(;ring=[b,d],shift=1,command=(6,3,0))
    reached=T.shortest_slot_path([a,c],[b,d],[line,cross])
    @test reached.status=="reached"
    @test reached.path==[1,2,1]
    @test reached.states<=6
    @test T.shortest_slot_path([a,c],[b,d],[line]).status=="unreachable"
    @test T.shortest_slot_path([a,c],[b,d],[line,cross];limit=2)==(;status="limited",path=Int[],states=2)
    @test T.shortest_slot_path([a,c],[c,a],[line,cross];limit=1)==(;status="reached",path=Int[],states=1)
    witness=(;source=(;),plan=(;laws=[line,cross],path=[1,2]))
    alternative=(;source=(;),plan=(;laws=[line,cross],path=[2]))
    point=(;point=(0,1))
    @test T.permutation_probe([witness],point,Set()).purpose=="test_composition"
    @test isnothing(T.permutation_probe([witness,alternative],point,Set()))
end

@testset "进展前的对齐必须可见，标记和作用位置同步缩放" begin
    T=TddESCat
    boxes=[(1,1,2,2,9),(5,1,2,2,3),(4,0,1,1,9),(7,0,1,1,9),(4,3,1,1,9),(7,3,1,1,9)]
    source=(;cue=(;marker=(2,2)),extent=(4,4),color=9)
    @test T.aligned_goal(source,(2,2),boxes)==(;shape=(2,2),start=[(1,1)],targets=[(5,1)])
    @test isnothing(T.aligned_goal(merge(source,(cue=nothing,)),(2,2),boxes))
    @test isnothing(T.aligned_goal(merge(source,(extent=(5,4),)),(2,2),boxes))
    @test isnothing(T.aligned_goal(source,(2,2),boxes[1:end-1]))
    @test isnothing(T.aligned_goal(source,(2,2),[boxes;(9,1,2,2,9)]))
end

@testset "组合首步只作为实验，并在原候选集去掉其优先权再裁决" begin
    T=TddESCat
    other=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    probe=(source=:intervention,action=T.click_action((7,4)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",
        permutation_probe=(;purpose="test_composition"))
    ready=Set(["a","b"])
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    offers=NamedTuple[other,probe]
    rank(;kwargs...)=T.select_action_group(offers,ready,ready,0,merge(inputs,(;kwargs...)))
    result=rank()
    @test result.choice==probe && !result.choice.control
    @test result.comparison.permutation_experiment.changed_command
    @test result.comparison.permutation_experiment.without.action==other.action
    @test rank(;permutation_experiments=false).choice==other
    @test rank(;coverage_start=true).choice==other
    offers[1]=merge(other,(source=:repeat_confirmation,))
    @test rank().choice==offers[1]
end
