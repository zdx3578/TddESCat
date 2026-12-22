using Test,TddESCat

@testset "从不同距离的点击恢复被遮挡底图，仅迁移到相容落点" begin
    T=TddESCat
    function frame(x)
        f=fill(UInt8(4),9,24)
        f[5,4:3:22].=8
        f[4:6,x:x+2].=6
        return f
    end
    function record(n,x,y;old=frame(x),new=frame(y))
        sample=(event_id="e$n",before_id="e$(n-1)",action=6,before=old,after=new)
        return (;sample,action=T.click_action((y,4)),effects=nothing)
    end
    function predict(history,x;screen=last(history).sample.after,kwargs...)
        T.freeze_response_operator(history,last(history).sample.event_id,screen,T.click_action((x,4));kwargs...)
    end
    active(p)=any(c->c.kind=="placement",p.parts)
    moves=NamedTuple[record(1,3,6),record(2,6,9),record(3,9,15)]
    @test !active(predict(moves[1:2],12))
    answer=predict(moves,18)
    @test active(answer) && answer.status=="forecast"
    @test answer.scope==["e1","e2","e3"]
    component=only(answer.parts)
    @test component.writes==T.response_edits(frame(15),frame(18))
    @test component.underlay==[4,4,4,4,8,4,4,4,4]
    @test !active(predict(moves,18;placement=false))
    @test !active(predict(moves,19))
    @test !active(predict([moves[1:2];record(3,9,12)],18))
    @test !active(predict(moves[2:end],18))
    obstacle=frame(15)
    obstacle[6,18]=0
    @test !active(predict(moves,18;screen=obstacle))
    damaged=frame(15)
    damaged[3,2]=7
    @test !active(predict([moves[1:2];record(3,9,15;new=damaged)],18))
    @test !active(predict([moves;record(4,15,12;new=frame(15))],18))
    @test !active(predict([moves;record(4,15,12;new=frame(9))],18))
    function options(h=moves;image=last(h).sample.after)
        opts=NamedTuple[(source=:intervention,action=T.click_action((x,4)),reason="probe_visible_object",
            question="point$x",ready=true,control=false,unit=:observation,unvisited=false,
            comparison_scope="same",goal=nothing) for x in (12,18,21)]
        T.bind_operator_probes!(opts,T.OperatorMonitor(),"e3";trials=h,frame=image,index=IdDict())
        return opts
    end
    @test T.placement_point_status(frame(3),(23,8))==:readable
    @test T.placement_point_status(frame(3),(63,1))==:outside_frame
    @test T.placement_point_status(frame(3),(-1,1))==:invalid_screen_point
    @test T.placement_point_status(frame(3),(false,1))==:invalid_screen_point
    @test T.placement_read_status(frame(3),frame(6)[1:8,:],(6,4))==:frame_change
    for i in eachindex(moves)
        outside=copy(moves)
        outside[i]=merge(moves[i],(;action=T.click_action((63,63))))
        @test !active(predict(outside,18))
        @test all(p->!hasproperty(p,:placement_probe),options(outside))
    end
    resize=copy(moves)
    resize[end]=record(3,9,15;old=frame(9)[1:3,:])
    @test all(p->!hasproperty(p,:placement_probe),options(resize))
    timeline=T.response_timeline(moves,eachindex(moves),IdDict())
    safe=T.placement_probes(timeline,frame(15),[(63,63),(12,4),(18,4),(21,4)],IdDict())
    @test Set(keys(safe))==Set([(12,4),(18,4),(21,4)])
    @test !active(predict(moves,63))
    probes=options()
    @test [o.placement_probe.span for o in probes]==[-3,3,6]
    @test all(o->o.placement_probe.sources==["e1","e2","e3"],probes)
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    function choose(opts,request=inputs)
        ready=Set(o.question for o in opts)
        return T.select_action_group(opts,ready,ready,0,request)
    end
    result=choose(probes)
    @test result.choice==probes[3] && result.comparison.reason==:placement_frontier
    @test result.comparison.placement_experiment.without.action==probes[1].action
    @test choose(probes[2:end]).choice==probes[3]
    @test choose(probes,merge(inputs,(history=Set(["point12"]),))).choice==probes[1]
    review=T.review_forecasts(T.OperatorMonitor(),predict(moves,21),result,moves,frame(15),IdDict())
    @test only(review.decisions).cause=="placement_experiment"
    @test only(review.alternatives).prediction.command==(6,12,4)
    @test isnothing(only(review.alternatives).unissued_outcome)
    @test all(p->!hasproperty(p,:placement_probe),options(moves[2:end]))
    @test all(p->!hasproperty(p,:placement_probe),options(;image=obstacle))
    @test all(p->!hasproperty(p,:placement_probe),options([moves[1:2];record(3,9,3)]))
    # When rectangles overlap, the common region must still be occupied.
    function overlapping(x)
        f=zeros(UInt8,9,24)
        f[5,4:2:22].=2
        f[4:6,x:x+2].=9
        return f
    end
    h=[record(i,x,y;old=overlapping(x),new=overlapping(y)) for
        (i,(x,y)) in enumerate(((3,5),(5,7),(7,11)))]
    shifted=predict(h,13)
    @test only(shifted.parts).writes==T.response_edits(overlapping(11),overlapping(13))
    @test only(shifted.parts).destination==(12,3,3,3,9)
end
