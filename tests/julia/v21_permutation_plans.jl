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

@testset "共享位置上的异色目标必须同时满足并保持已对齐颜色" begin
    T=TddESCat
    a,b,c,d=(1,1),(5,1),(9,1),(13,1)
    classes=[(;color=2,start=[a],targets=[b]),(;color=3,start=[b],targets=[a])]
    one=(;ring=[a,b,c],shift=1)
    two=(;ring=[b,d],shift=1)
    @test isempty(T.shortest_slot_path([a,b],[b,a],[one,two]).path)
    joined=T.shortest_slot_path([a,b],[b,a],[one,two];classes)
    @test joined.status=="reached" && !isempty(joined.path)
    @test T.shortest_slot_path([a,b],[b,a],[one];classes).status=="unreachable"
    @test T.shortest_slot_path([a,b],[b,a],[one,two];classes,limit=1).status=="limited"
    @test_throws ArgumentError T.shortest_slot_path([a,b],[a,b],[one,two];classes)
    @test_throws ArgumentError T.shortest_slot_path([a,b],[a,a],[one,two];classes)
    function marked(p,color)
        [(x,y,1,1,color) for x in (p[1]-1,p[1]+2) for y in (p[2]-1,p[2]+2)]
    end
    tiles=[(a...,2,2,2),(b...,2,2,3),(c...,2,2,1)]
    source=(;cue=(;marker=(2,2)),extent=(4,4),color=2)
    boxes=[tiles;vec(marked(a,3));vec(marked(b,2))]
    @test T.joint_slot_goal(source,(2,2),boxes)==(;shape=(2,2),start=[a,b],targets=[b,a],classes)
    @test T.joint_slot_goal(source,(2,2),reverse(boxes)).classes==classes
    @test isnothing(T.joint_slot_goal(source,(2,2),[boxes;vec(marked(c,3))]))
    @test isnothing(T.joint_slot_goal(source,(2,2),[tiles;vec(marked(a,2));vec(marked(b,3))]))
    protected=T.joint_slot_goal(source,(2,2),[tiles;vec(marked(a,2));vec(marked(c,3))])
    @test protected.start==[a,b] && protected.targets==[a,c]
end

@testset "仅在已证不可达且尚有固定缺口时试验垂直方向" begin
    T=TddESCat
    line=(;ring=[(x,y) for y in (2,7) for x in (2,4,8,10)],shift=7,command=(6,0,2))
    plan=(;status="unreachable",shape=(1,1),start=[(4,5),(10,9)],targets=[(4,7),(10,9)],laws=[line],path=Int[])
    gaps=T.uncovered_slot_projections(plan,1)
    @test gaps==[4]
    @test isempty(T.uncovered_slot_projections(merge(plan,(status="limited",)),1))
    @test isempty(T.uncovered_slot_projections(merge(plan,(laws=[line,(;ring=[(4,5),(4,7)])],)),1))
    source=(;shape=(;color=8,cells=[(0,0),(0,1),(1,0)],unit=1),extent=(1,1),axis=1)
    candidate=(;point=(4,0),support=[(4,0,3),(5,0,3),(5,1,3)])
    test=[(;source,plan,gaps)]
    @test T.permutation_probe(test,candidate,Set()).purpose=="seek_uncovered_site"
    @test isnothing(T.permutation_probe(test,candidate,Set([(6,4,0)])))
    @test isnothing(T.permutation_probe(test,merge(candidate,(point=(5,0),)),Set()))
    @test isnothing(T.permutation_probe(test,merge(candidate,(support=[(4,0,8),(5,0,8)],)),Set()))
end

@testset "独立资格、同题传播和重排优先逐层撤回" begin
    T=TddESCat
    plain=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    probe=(source=:intervention,action=T.click_action((7,4)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",
        scientific_question="ab",permutation_probe=(;purpose="test_composition"))
    alias=merge(plain,(;question="c",unit=:observation,unvisited=false,comparison_scope="b",scientific_question="ab"))
    deadline=merge(alias,(;source=:public_goal,question="d",reason="prepare_observed_effect",contrast=true,unit=:controlled_contrast,
        planning_service=(;linked=false,binding=false),capability=(;previous=nothing,goal=(;condition=(;producer=plain.action)))))
    offers=NamedTuple[plain,probe,alias,deadline]
    settings=(;protect=true,compatible=true,enabled=true,tradeoffs=true,remaining=2,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),scientific_domains=Dict())
    context=(;history_starts=Set{String}(),visual_continuations=Set{String}(),committed_control=false,
        spatial_start_version=1,fresh=false,coverage_service=true,window_history=nothing,service_index=0,
        history_offer=_->nothing,settings)
    copies=deepcopy(offers)
    rows=NamedTuple[]
    function compare(questions;ctx=context)
        available=Set(questions)
        actual=T.decide_experiment_round(offers,available,ctx;record=true)
        r=T.compare_permutation_routes(offers,available,ctx,actual.trace)
        @test sort!(collect(available))==r.independent
        @test actual.ranked_group.choice.action==r.actual.choice.action
        @test r.rank_only.eligible==r.actual.eligible
        @test r.actual.deadline==get(actual.ranked_group.comparison,:deadline,nothing)
        push!(rows,(;offers=deepcopy(offers),fresh=ctx.fresh,route=r))
        return r
    end
    first=compare(["a"])
    @test first.additional==["b"] && first.actual.propagated==["c","d"]
    @test first.actual.eligible==["a","b","c","d"] && first.withdrawn.eligible==["a"]
    @test !isempty(first.actual.deadline.due) && isempty(first.withdrawn.deadline.due)
    second=compare(["a","c"])
    @test second.withdrawn.eligible==second.actual.eligible
    @test second.withdrawn.propagated==["b","d"]
    independent=compare(["a","b"])
    @test isempty(independent.additional) && independent.rank_only==independent.withdrawn
    @test offers==copies
    pop!(offers)
    vote=compare(["a"])
    @test vote.rank_only.changed_command && vote.withdrawn.changed_question
    @test vote.withdrawn.changed_candidates && !vote.rank_only.changed_candidates
    offers[1]=merge(plain,(;action=probe.action))
    same=compare(["a"])
    @test same.withdrawn.changed_question && !same.withdrawn.changed_command
    protected=compare(["a","b","c"];ctx=merge(context,(fresh=true,)))
    @test protected.actual.coverage_start && !protected.rank_only.changed_question
    haskey(ENV,"TDDE_PERMUTATION_ROUTES") && write(ENV["TDDE_PERMUTATION_ROUTES"],T.JSON.json(rows))
end
