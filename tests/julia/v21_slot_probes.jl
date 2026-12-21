using Test,TddESCat

@testset "跨场景的尺度提议局限于未试代表点和已观察移动轴" begin
    T=TddESCat
    figure=UInt8[0 7 7;7 7 7;0 7 7]
    function render(scale)
        frame=zeros(UInt8,12,16)
        frame[2:4,2:4].=figure
        frame[3,8]=9
        return repeat(frame;inner=(scale,scale))
    end
    group(n)=only(g for g in T.public_components(render(n)) if first(g)[3]==7)
    for n in 1:5
        @test T.slot_silhouette(group(n)).unit==n
        @test T.slot_silhouette(group(n)).cells==T.slot_silhouette(group(1)).cells
    end
    proto=T.slot_silhouette(group(2))
    a=(;proof="prior",origin="e2",advance="e3",level=0,source=(6,4,4),shape=proto,
        axis=1,color=9,extent=(2,2))
    click=(;point=(2,2),support=group(1))
    tiles=T.response_rectangles(render(1))
    p=T.slot_probe_match(a,click,tiles)
    @test p.scale==(1,2) && p.seats==[(7,2,1,1,9)]
    @test isnothing(T.slot_probe_match(merge(a,(axis=2,)),click,tiles))
    @test isnothing(T.slot_probe_match(merge(a,(color=8,)),click,tiles))
    @test isnothing(T.slot_probe_match(merge(a,(extent=(1,1),)),click,tiles))
end

@testset "跨关实验不能挤掉已开始的任务，不增加控制资格" begin
    T=TddESCat
    other=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    probe=(source=:intervention,action=T.click_action((7,4)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",slot_probes=[(;origin="prior")])
    ready=Set(["a","b"])
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    offers=NamedTuple[other,probe]
    rank(;kwargs...)=T.select_action_group(offers,ready,ready,0,merge(inputs,(;kwargs...)))
    result=rank()
    @test result.choice==probe && !result.choice.control
    @test result.comparison.slot_experiment.changed_command
    @test result.comparison.slot_experiment.without.action==other.action
    @test rank(;slot_experiments=false).choice==other
    @test rank(;coverage_start=true).choice==other
    offers[1]=merge(other,(source=:repeat_confirmation,))
    @test rank().choice==offers[1]
end

@testset "被单独证明的标记和轮廓支持改变位置后的实验" begin
    T=TddESCat
    f=zeros(UInt8,14,19)
    f[2:3,2:3].=3
    f[[1,4],[1,4]].=5
    f[2:3,8:9].=5
    f[10:12,3:5].=UInt8[0 7 7;7 7 7;0 7 7]
    groups=T.public_components(f)
    proto=T.slot_silhouette(only(g for g in groups if first(g)[3]==7))
    source=(;proof="prior",origin="e2",advance="e3",level=0,source=(6,7,4),shape=proto,
        axis=1,color=5,extent=(2,2),cue=(point=(3,3),marker=(1,1)))
    function roles(frame;src=source)
        T.displaced_slot_roles(src,T.intervention_scene(frame,T.public_components(frame)),T.response_rectangles(frame))
    end
    witness=only(values(roles(f)))
    @test witness.target==(3,10) && witness.displaced.targets==[(1,1)]
    @test witness.seats==[(7,1,2,2,5)]
    @test isempty(roles(f;src=merge(source,(cue=nothing,))))
    for (pos,replacement) in (((1,1),0),((2,9),3),((11,4),0))
        g=copy(f)
        g[pos...]=replacement
        @test isempty(roles(g))
    end
    g=copy(f)
    g[1:3,13:15].=f[10:12,3:5]
    @test isempty(roles(g))
    # A source and a destination aligned to different roles still have
    # a source probe. Removing that alignment admits the destination only.
    g[2:3,8:9].=0
    g[6:7,8:9].=5
    target=only(values(roles(g)))
    @test target.target==(13,1) && target.displaced.matched==[(1,1)]
    @test target.seats==[(7,5,2,2,5)]
    g[6:7,8:9].=0
    g[10:11,8:9].=5
    @test isempty(roles(g))
    g[1,1]=0
    @test isempty(roles(g))
    click=(source=:intervention,action=T.click_action(witness.target),reason="probe_visible_object",
        question="b",ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",slot_probes=[witness])
    unchanged=(source=:experiment,action=T.click_action((1,3)),reason="distinguish_public_experiment",
        question="a",ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="a")
    offers=NamedTuple[unchanged,click]
    ready=Set(["a"])
    extra=T.slot_reopen(offers,ready)
    @test extra==["b"]
    @test isempty(T.slot_reopen([merge(unchanged,(control=true,)),click],ready))
    @test isempty(T.slot_reopen([merge(unchanged,(source=:relation,)),click],ready))
    @test isempty(T.slot_reopen(offers,Set(["a","b"])))
    inputs=(;slot_reopened=extra,protect=true,compatible=true,enabled=true,remaining=9,
        experiment_deadline_version=1,branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    round=union(ready,extra)
    result=T.select_action_group(offers,round,round,0,inputs)
    @test result.choice==click && result.comparison.slot_experiment.reopened==["b"]
    @test result.comparison.slot_experiment.without.action==unchanged.action
end
