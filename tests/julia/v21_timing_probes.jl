using Test,TddESCat

function trigger_fixture(;lengthen=0,change_context=0,split=0,dirty=false)
    T=TddESCat
    frames=Matrix{UInt8}[]
    trials=NamedTuple[]
    entries=NamedTuple[]
    groups=Dict{String,String}()
    for (i,id) in enumerate((0,1,3,2,1))
        f=zeros(UInt8,6,13)
        f[1,1:12].=4
        f[1,1:13-i].=2
        i==4 && (f[5,4]=8)
        dirty && i==5 && (f[3,12]=9)
        push!(frames,f)
        action=Dict("id"=>id)
        event=Dict("event_id"=>"s$i","before_ref"=>i==1 ? nothing : "s$(i-1)",
            "action"=>action,"sequence"=>i,"completion"=>"confirmed")
        groups["s$i"]="g$i"
        available=i==change_context ? [1,3] : [1,2,3]
        obs=T.PublicObservation("g","s",i==lengthen ? [f,f] : [f],"NOT_FINISHED",0,2,action,available,false)
        e=(;event,observation=obs)
        if i>1
            pattern=T.receipt_pattern(last(entries),e)
            sample=(;event_id="s$i",before_id=i==split ? "other" : "s$(i-1)",action=id,
                before=frames[i-1],after=f)
            push!(trials,(;sample,action,effects=(;pattern)))
        end
        push!(entries,e)
    end
    return (;trials,frames,entries,groups)
end

function offer_trigger(data;menu=[1,2,3],defer=false,timing=true)
    T=TddESCat
    memory=T.InterventionMemory()
    defer && (memory.primitive_schedule[(0,2)]=(1,12))
    ranked=[(;action=Dict("id"=>id),rank=id) for id in menu]
    obs=(;available_actions=menu,levels_completed=0,frames=[last(data.frames)])
    return T.primitive_experiments(memory,T.OperatorMonitor(),obs,ranked,Dict(),4,
        data.trials,"s5",IdDict();timing)
end

function frozen_trigger(data;primary=false)
    T=TddESCat
    menu=offer_trigger(data)
    ticket=only(p for p in menu.options if hasproperty(p,:operator_probe) && hasproperty(p.operator_probe,:timing))
    @test ticket.action==Dict("id"=>2) && ticket.operator_probe.version==5
    test=ticket.operator_probe.timing
    @test test.reads==["s1","s2","s3","s4","s5"]
    @test test.direct.writes=="03040008" && isempty(test.lag.writes)
    @test only(test.direct.sources).antecedent=="s3" && only(test.lag.sources).antecedent=="s2"
    p=merge(ticket,(;control=false,source=:intervention,question="new"))
    choice=primary ? p : (;action=p.action,question="other")
    @test isnothing(T.timing_experiment([p],choice,String[]))
    @test_throws ErrorException T.timing_experiment([merge(p,(control=true,))],choice,["new"])
    @test_throws ErrorException T.timing_experiment([p],merge(choice,(;action=Dict("id"=>1))),["new"])
    return T.timing_experiment([p],choice,["new"])
end

function settled_trigger(data,ticket;clock=true,direct=true,long=false,group="g6",id=2)
    T=TddESCat
    f=copy(last(data.frames))
    clock && (f[1,8]=4)
    direct && (f[5,4]=8)
    action=Dict("id"=>id)
    event=Dict("event_id"=>"s6","before_ref"=>"s5","action"=>action,"completion"=>"confirmed","sequence"=>6)
    after=T.PublicObservation("g","s",long ? [f,f] : [f],"NOT_FINISHED",0,2,action,[1,2,3],false)
    prior=last(data.entries)
    pattern=T.receipt_pattern(prior,(;event,observation=after))
    groups=copy(data.groups)
    isnothing(group) || (groups["s6"]=group)
    return T.settle_timing_experiment(ticket,event,pattern,prior.observation,after,groups)
end

@testset "同画面不同触发的缺失组合只向原定合法动作提问" begin
    data=trigger_fixture()
    measured=offer_trigger(data)
    @test measured.evidence.version==2 && 2 in measured.evidence.presented
    for x in (offer_trigger(data;timing=false),offer_trigger(data;defer=true),
            offer_trigger(data;menu=[1,3]),offer_trigger(trigger_fixture(;lengthen=3)),
            offer_trigger(trigger_fixture(;change_context=3)),offer_trigger(trigger_fixture(;dirty=true)),
            offer_trigger(trigger_fixture(;split=4)))
        @test all(p->!hasproperty(p,:operator_probe) || !hasproperty(p.operator_probe,:timing),x.options)
    end
    @test isnothing(TddESCat.stable_timing_readings([(;residual=[]),(;residual=nothing)]))
    for primary in (true,false)
        ticket=frozen_trigger(data;primary)
        answer=settled_trigger(data,ticket)
        @test answer.primary==primary && !answer.control && answer.origin=="separate"
        @test answer.matches==["direct"] && answer.excluded==["cadence","lag"]
        @test answer.comparison.observed==2 && answer.comparison.unexplained==0
        @test settled_trigger(data,ticket;direct=false).matches==["cadence","lag"]
        @test settled_trigger(data,ticket;long=true).status=="unread"
        @test isempty(settled_trigger(data,ticket;clock=false).excluded)
        for (group,origin) in ((nothing,"unknown"),("g1","overlap"),("g4","overlap"))
            x=settled_trigger(data,ticket;group)
            @test x.origin==origin && isempty(x.excluded)
        end
        @test_throws ErrorException settled_trigger(data,ticket;id=3)
    end
end
