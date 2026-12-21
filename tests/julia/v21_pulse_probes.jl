using Test,TddESCat

@testset "同图返原脉冲只提出未触域内的重复支撑，跨域预测保持未知" begin
    T=TddESCat
    frame=zeros(UInt8,12,14)
    frame[4:5,5:6].=7
    frame[7:8,8:9].=7
    frame[4,10]=3
    flash=copy(frame)
    flash[2,3]=flash[10,12]=2
    function observation(i,point,mid=flash)
        action=T.click_action(point)
        obs=T.PublicObservation("example","same",[frame,mid,frame],"NOT_FINISHED",0,2,action,[6],false)
        event=Dict("event_id"=>"p$i","before_ref"=>i==0 ? nothing : "p$(i-1)","action"=>action,
            "completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(obs.frames)),"sequence"=>i+1)
        return (;event,observation=obs)
    end
    function received(a,b)
        sample=(;event_id=b.event["event_id"],before_id=a.event["event_id"],action=6,before=frame,after=frame)
        return (;sample,action=b.event["action"],effects=(pattern=T.receipt_pattern(a,b),))
    end
    a,b,c=observation(0,(0,0)),observation(1,(1,1)),observation(2,(0,1))
    trials=[received(a,b),received(b,c)]
    function tests(trials)
        offers=NamedTuple[(;candidate=o,action=T.click_action(o.point),goal=nothing,reason="probe_visible_object")
            for o in T.intervention_scene(frame,T.public_components(frame))]
        T.bind_pulse_probes!(offers,c.observation,trials,"p2",IdDict())
        return [p for p in offers if hasproperty(p,:pulse_probe)]
    end
    points=tests(trials)
    @test length(points)==2
    @test all(p->p.pulse_probe.sources==["p1","p2"] && p.pulse_probe.bounds==(2,1,11,9),points)
    @test sort([p.candidate.point for p in points])==[(4,3),(7,6)]
    @test isempty(tests(trials[2:end]))
    for other in (observation(2,(1,1)),observation(2,(5,5)),observation(2,(0,1),frame))
        @test isempty(tests([first(trials),received(b,other)]))
    end
    predict(pos)=T.freeze_response_operator(trials,"p2",frame,T.click_action(pos))
    @test predict((4,3)).status=="unseen" && isnothing(predict((4,3)).phase)
    @test predict((0,5)).phase.scope=="distinct_contacts"
    @test predict((1,1)).phase.scope=="exact"
    probe=(source=:intervention,action=T.click_action((4,3)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",pulse_probe=first(points).pulse_probe)
    other=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    ready=Set(["a","b"])
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    rank(;kwargs...)=T.select_action_group(NamedTuple[other,probe],ready,ready,0,merge(inputs,(;kwargs...)))
    result=rank()
    @test result.choice==probe && !result.choice.control
    @test result.comparison.pulse_experiment.changed_command
    @test result.comparison.pulse_experiment.without.action==other.action
    @test rank(;pulse_experiments=false).choice==other
    @test rank(;coverage_start=true).choice==other
end
