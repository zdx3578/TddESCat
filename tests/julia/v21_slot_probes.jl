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
