using Test,TddESCat

@testset "同图返原脉冲只提出未触域内的重复支撑，跨域预测保持未知" begin
    T=TddESCat
    frame=zeros(UInt8,12,14)
    frame[4:5,5:6].=7
    frame[7:8,8:9].=7
    frame[4,10]=3
    frame[end,:].=12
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

    colored=copy(frame)
    colored[4:5,5:6].=8
    colored[end,end-1:end].=11
    sample=(;event_id="p3",before_id="p2",action=6,before=frame,after=colored)
    extension(s)=NamedTuple[trials...,(;sample=s,action=T.click_action((4,3)),effects=nothing)]
    history=extension(sample)
    target=T.click_action((7,6))
    current=T.PublicObservation("example","same",[colored],"NOT_FINISHED",0,2,target,[6],false)
    offers=NamedTuple[merge(probe,(;action=target,candidate=(point=(7,6),),goal=nothing))]
    T.bind_pulse_probes!(offers,current,history,"p3",IdDict())
    updated=only(offers)
    @test updated.pulse_probe.transform==(;color=8,sources=["p3"])
    @test updated.pulse_probe.target==(7,6,2,2,7)
    transfer=T.freeze_response_operator(history,"p3",colored,target)
    @test transfer.status=="forecast" && isempty(transfer.sources)
    @test transfer.scope==["p1","p2","p3"] && isnothing(transfer.phase)
    @test [p.kind for p in transfer.parts]==["recolor","strip"]
    @test transfer.parts[1].writes==[(x,y,7,8) for x in 7:8 for y in 6:7]
    @test transfer.parts[2].writes==[(x,11,12,11) for x in 10:11]
    @test T.freeze_response_operator(history,"p3",colored,target;repaint=false).status=="unseen"
    @test T.freeze_response_operator(history,"p3",colored,T.click_action((8,7))).status=="unseen"
    ordinary=merge(other,(;source=:intervention,reason="distinguish_uncovered_coordinate",unvisited=false))
    round=Set(["a"])
    @test isempty(T.slot_reopen([ordinary,probe],round;repaint=true))
    @test isempty(T.slot_reopen([other,updated],round;repaint=true))
    @test isempty(T.slot_reopen([merge(ordinary,(control=true,)),updated],round;repaint=true))
    admission=T.slot_reopen([ordinary,updated],round;repaint=true)
    @test admission==["b"]
    changed=T.select_action_group(NamedTuple[ordinary,updated],ready,ready,0,merge(inputs,(pulse_reopened=admission,)))
    @test changed.choice==updated
    @test changed.comparison.pulse_experiment.reopened==admission
    @test changed.comparison.pulse_experiment.without.action==ordinary.action
    for (x,y,value) in [(4,3,7),(0,0,2)]
        partial=copy(colored)
        partial[y+1,x+1]=value
        altered=extension(merge(sample,(after=partial,)))
        @test T.freeze_response_operator(altered,"p3",partial,target).status=="unseen"
    end
    failed=(;event_id="p4",before_id="p3",action=6,before=colored,after=colored)
    push!(history,(;sample=failed,action=target,effects=nothing))
    @test isnothing(T.pulse_repaint(T.response_timeline(history,1:4,IdDict())))
end
