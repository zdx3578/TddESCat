using Test,TddESCat

@testset "临时变色的活动对象与扫过区域在首次相交前提供区别实验" begin
    T=TddESCat
    function board(x,c=3)
        img=zeros(UInt8,12,15)
        img[5:6,x+1:x+2].=c
        return img
    end
    function step(i,id,x,y;path=nothing)
        sample=(;event_id="q$i",before_id="q$(i-1)",action=id,before=board(x),after=board(y))
        frames=[sample.before]
        if !isnothing(path)
            push!(frames,board(x,2))
            for k in (2,4,6)
                f=copy(last(frames))
                f[k+1:k+2,path+1:path+2].=6
                push!(frames,f)
            end
        end
        push!(frames,sample.after)
        windows=[T.receipt_window(a,b,:aligned) for (a,b) in zip(frames,frames[2:end])]
        return (;sample,action=Dict("id"=>id),effects=(;pattern=(;windows,boundary=:continuous)))
    end
    trials=[step(1,2,5,3),step(2,3,3,5),step(3,5,5,5;path=9),
        step(4,2,5,3),step(5,5,3,3;path=9)]
    function propose(rows;ids=1:5)
        frame=last(rows).sample.after
        offers=NamedTuple[(;action=Dict("id"=>id),source=:intervention,control=false,
            reason="sample_action_alternative",goal=nothing,question="pick$id") for id in ids]
        T.bind_operator_probes!(offers,T.OperatorMonitor(),last(rows).sample.event_id;
            trials=rows,frame,index=IdDict())
        return filter(p->hasproperty(p,:operator_probe),offers)
    end
    @test isempty(propose(trials[1:4]))
    @test isempty(propose([trials[1:3];step(4,5,5,5;path=9)]))
    @test isempty(propose([trials[1:4];step(5,5,3,3;path=10)]))
    @test isempty(propose(trials;ids=[2]))
    selected=only(propose(trials))
    @test selected.action["id"]==3
    hypothesis=only(selected.operator_probe.sweeps)
    @test hypothesis.track.area==(9,2,2,6) && hypothesis.track.stride==(0,2)
    @test hypothesis.gap==5 && hypothesis.remaining==3 && hypothesis.flash==2
    @test hypothesis.landing.visited && hypothesis.landing.inverse=="q1"
    @test [r.event for r in hypothesis.sources]==["q3","q5"]
    simple=(;source=:intervention,reason="probe_visible_object",action=Dict("id"=>6),control=false,question="p")
    ordinary=(;question="alt",operator_probe=(;history=nothing))
    @test T.operator_reopen([simple,selected,ordinary],Set(["p"]))==["pick3"]
    @test isempty(T.operator_reopen([merge(simple,(;control=true)),selected],Set(["p"])))
    push!(trials,step(6,3,3,5),step(7,3,5,7))
    @test only(only(propose(trials)).operator_probe.sweeps).remaining==0
    push!(trials,step(8,3,7,9))
    target=only(propose(trials;ids=[5]))
    @test target.action["id"]==5 && isnothing(only(target.operator_probe.sweeps).landing)
    @test isempty(propose([trials;step(9,5,9,9)]))
    @test isempty(propose([trials[3],trials[4],trials[5]]))
end
