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
    repeated=[trials[1:2];step(3,5,5,5;path=7);step(4,5,5,5;path=7)]
    function release(history,id;due=9,menu=[id])
        offers=NamedTuple[]
        delays=(ranked=[(;action=Dict("id"=>i)) for i in menu],schedule=Dict((2,id)=>(1,due)),
            level=2,ordinal=length(history))
        T.bind_operator_probes!(offers,T.OperatorMonitor(),last(history).sample.event_id;
            trials=history,frame=last(history).sample.after,index=IdDict(),delays)
        return offers
    end
    function no_click(menu)
        memory=T.InterventionMemory()
        memory.primitive_schedule[(2,3)]=(1,9)
        obs=(;levels_completed=2,available_actions=menu,frames=[last(repeated).sample.after])
        ranked=[(;action=Dict("id"=>id),rank=id) for id in menu]
        T.primitive_experiments(memory,T.OperatorMonitor(),obs,ranked,Dict(),4,repeated,"q4",IdDict())
    end
    released=no_click([3,7])
    @test released.evidence==(;version=1,ordinal=4,menu=[3],scheduled=Int[],presented=[3])
    @test isempty(no_click([1,4,7]).options)
    first_contact=only(release(repeated,3))
    @test only(released.options).operator_probe==first_contact.operator_probe
    proposed=first_contact.operator_probe
    @test proposed.version==4 && proposed.release==(;repeats=1,due=9,ordinal=4)
    @test only(proposed.sweeps).contact==(exposure="q4",arrival=nothing)
    @test only(proposed.sweeps).landing.target==(7,4)
    ordinary=(;source=:intervention,control=false,action=Dict("id"=>6),reason="probe_visible_object",question="a",comparison_scope="1")
    endpoint=(;source=:endpoint,control=false,action=Dict("id"=>5),reason="test_endpoint_transform",question="b",comparison_scope="2")
    candidate=merge(first_contact,(;source=:intervention,question="c",control=false))
    reopen(a,b,n=0)=T.operator_reopen(NamedTuple[a,b,candidate],Set(["a","b"]);ordinal=n)
    @test reopen(ordinary,endpoint)==["c"]
    @test isempty(reopen(ordinary,endpoint,1))
    @test isempty(reopen(ordinary,merge(endpoint,(control=true,))))
    @test isempty(reopen(ordinary,merge(endpoint,(action=Dict("id"=>4),))))
    @test isempty(reopen(ordinary,merge(endpoint,(endpoint_repetition=true,))))
    @test isempty(reopen(merge(ordinary,(pulse_probe=true,)),endpoint))
    @test only(propose(repeated)).operator_probe.version==3
    @test isempty(release(repeated[2:end],3))
    @test isempty(release(repeated,3;menu=[2,4]))
    @test isempty(release(repeated,3;due=4))
    @test isempty(release([repeated;step(5,2,5,3)],5))
    @test isempty(release([repeated;step(5,3,5,5)],5))
    arrival=[repeated;step(5,3,5,7)]
    contact=only(only(release(arrival,5)).operator_probe.sweeps)
    @test isnothing(contact.landing) && contact.gap==0 && contact.contact.arrival.event_id=="q5"
    @test contact.contact.arrival.approach==only(proposed.sweeps).landing
    @test isempty(release([arrival;step(6,1,7,7)],5))
    @test isempty(release([repeated;step(5,4,5,7)],5))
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
    function settle(x;earlier=3,proposal=selected,level=0)
        item=merge(selected,(;probe=:primitive,candidate=nothing,fallback=nothing))
        function entry(ref,u,l)
            observation=T.PublicObservation("demo","same",[board(u)],"NOT_FINISHED",l,2,item.action,collect(1:5),false)
            return (;observation,event=Dict("event_id"=>ref))
        end
        memory=T.InterventionMemory()
        memory.prior_observation=("q4",entry("q4",earlier,0).observation)
        feedback=T.observe_intervention!(memory,item,entry("q5",3,0),entry("q6",x,level),(;effects=());
            ordinal=6,selected=proposal)
        @test memory.primitive_schedule[(0,3)]==(feedback.schedule.repeats,feedback.schedule.eligible_at)
        return feedback.schedule
    end
    function issued(choice)
        record=Dict("task_arbitration"=>(;choice,candidates=[choice]))
        return T.receipt_dispatch_inputs(record,"digest","q5",nothing,choice).choice
    end
    @test !hasproperty(issued(simple),:operator_probe)
    reduced=issued(selected)
    @test !hasproperty(only(reduced.operator_probe.sweeps),:sources)
    @test settle(5;proposal=reduced)==settle(5)
    @test settle(4;proposal=reduced)==settle(4)
    actual=settle(5)
    @test actual.eligible_at==6 && actual.reconsideration.ordinary==8
    @test only(actual.reconsideration.measured).gap==3
    @test actual.reconsideration.question=="pick3"
    @test settle(5;proposal=nothing).eligible_at==8
    @test settle(5;level=1).eligible_at==8
    @test settle(4).eligible_at==8
    @test settle(5;earlier=5).eligible_at==14
    @test settle(3).eligible_at==14
    ambiguous=merge(selected,(operator_probe=(sweeps=[hypothesis,merge(hypothesis,(remaining=0,))],),))
    @test settle(5;proposal=ambiguous).eligible_at==8
    push!(trials,step(6,3,3,5),step(7,3,5,7))
    @test only(only(propose(trials)).operator_probe.sweeps).remaining==0
    push!(trials,step(8,3,7,9))
    target=only(propose(trials;ids=[5]))
    @test target.action["id"]==5 && isnothing(only(target.operator_probe.sweeps).landing)
    @test isnothing(only(issued(target).operator_probe.sweeps).landing)
    @test isempty(propose([trials;step(9,5,9,9)]))
    @test isempty(propose([trials[3],trials[4],trials[5]]))
end

@testset "两条实测支路需要同一偏移量、端点反应和已测可逆位移" begin
    T=TddESCat
    function branches(;delta=1,rotate=false,omit=false,restore=true)
        function board(x,ink=3)
            f=zeros(UInt8,17,18)
            f[5,x+1:x+3].=ink
            for (edge,offset) in ((7,1),(11,delta))
                f[13:14,edge+1:edge+2+offset].=7
                f[13,edge+1+offset]=0
            end
            return f
        end
        x=3
        rows=NamedTuple[]
        for (i,id) in enumerate((4,3,5,4,5,4,4,4,4,5,4,5))
            target=x+(id==3 ? -1 : id==4 ? 1 : 0)
            frames=[board(x)]
            if id==5
                f=board(x,2)
                push!(frames,copy(f))
                for t in 2:16
                    if x<8 || t<=4
                        f[t,11]=6
                    else
                        for (direction,edge,start,width) in ((-1,7,8,3),(1,11,6,delta+2))
                            if t<start
                                f[4,11+direction*(t-4)]=6
                            elseif t<start+8
                                omit && direction==1 && t==8 && continue
                                f[5+t-start,edge+1]=6
                            elseif t==start+8
                                replace!(@view(f[13:14,edge+1:edge+width]),0x07=>0x04)
                            end
                        end
                    end
                    push!(frames,copy(f))
                end
            end
            push!(frames,board(target))
            i==10 && !restore && (last(frames)[14,8]=4)
            rotate && (frames=rotr90.(frames))
            windows=[T.receipt_window(a,b,:aligned) for (a,b) in zip(frames,frames[2:end])]
            sample=(;event_id=string(i),before_id=string(i-1),action=id,before=first(frames),after=last(frames))
            push!(rows,(;sample,action=Dict("id"=>id),effects=(;pattern=(;windows,boundary=:continuous))))
            x=target
        end
        return T.response_timeline(rows,eachindex(rows),IdDict())
    end
    proposals(rows,n,ids=Set(1:5))=T.sweep_probes(rows[1:n],rows[n].after,rows[n].right,ids)
    for rotate in (false,true)
        rows=branches(;rotate)
        @test T.swept_track(rows[10]).count==3
        p=only(proposals(rows,10)[4])
        @test p.fork.target==(rotate ? (12,9) : (9,4))
        @test p.fork.event=="10" && (p.gap,p.remaining)==(1,0)
        @test [s.count for s in p.fork.sides]==[8,8]
        @test [s.gate.phase for s in p.fork.sides]==[16,14]
        @test p.landing.example=="1" && p.landing.inverse=="2"
        @test isempty(proposals(rows,10,Set(1:3)))
        next=only(proposals(rows,11)[5])
        @test isnothing(next.landing) && next.gap==0
        @test isempty(proposals(rows,12))
    end
    @test isempty(proposals(branches(delta=2),10))
    @test isempty(proposals(branches(omit=true),10))
    @test isempty(proposals(branches(restore=false),10))
end
