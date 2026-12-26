using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory

Base.include(@__MODULE__,joinpath(@__DIR__,"../bench/v21_service_reference.jl"))

@testset "按命令和排他资格先求商，保留每个领用者的义务和来源" begin
    base(q,x=3)=(;question=q,action=T.click_action((x,4)),source=:base,control=false)
    receipt=merge(base("r"),(;receipt_goal=true))
    goal(q,linked,binding)=merge(base(q),(;source=:public_goal,unit=:nats,information=1.,
                                           planning_service=(;linked,binding),goal_continuation=true))
    program(q,step)=merge(base(q),(;source=:program,unit=:nats,information=1.,reason="test_program",
                                    planning_service=(;step,repair=false,forecast_length=2)))
    offers=NamedTuple[base("h"),receipt,base("same"),base("r"),goal("x",true,false),goal("y",false,false),
                      goal("z",false,true),program("a",1),program("b",2),base("other",5),base("h",5)]
    append!(offers,[base("o$i",3+2*(i%2)) for i in 1:250])
    groups=T.command_groups(offers)
    inputs=(;history=Set(["h"]),branches=Set(["x","y"]),joint_service=true,service_projection=N.projection)
    ready=Set(p.question for p in offers)
    labels=Dict("l1"=>["x"],"l2"=>["z"],"l3"=>["r","b"],"l4"=>["h"],"l5"=>["h","a","other"])
    duties=sort!(collect(keys(labels)))
    exclusive=Set(["h","r"])
    @test_throws ErrorException T.continuation_opportunities(offers,groups,ready,inputs)
    N.with_backend(N.contract()) do
        N.begin_dispatch!()
        for domain in (ready,setdiff(ready,["x","b"]),setdiff(ready,["r","h"]),Set(["h","r","a"]))
            expected=explicit_incidence(offers,groups,domain,inputs,labels,duties)
            actual=T.service_obligations(offers,groups,domain,inputs,labels,duties,exclusive)
            @test expected==actual
            owners=T.service_owners(offers,actual.leaders,exclusive,N.projection)
            @test all(i->actual.missing[i]===actual.missing[owners[i]],eachindex(owners))
            if domain===ready
                @test length(unique(owners))<=12
                @test owners[1]!=owners[3]!=owners[4] && owners[2]!=owners[4]
            end
            complete=T.continuation_opportunities(offers,groups,domain,inputs)
            @test complete==T.continuation_opportunities(offers,groups,domain,merge(inputs,(service_projection=nothing,)))
        end
        @test N.CHANNEL[].counts[7]>N.CHANNEL[].counts[8]>0

        # One action carries every duty. Do not send the other action's
        # candidates to GAP, including those with unrelated tickets.
        filtered=Dict("l"=>["other"])
        sizes=Int[]
        function review(a,b,c)
            push!(sizes,length(a))
            N.projection(a,b,c)
        end
        narrowed=merge(inputs,(;service_projection=review))
        answer=T.service_obligations(offers,groups,ready,narrowed,filtered,["l"],exclusive)
        @test answer==explicit_incidence(offers,groups,ready,narrowed,filtered,["l"])
        @test sizes==[length(groups[(6,5,4)])]
        @test answer.missing[3]===answer.missing[5]
        changed=filter(p->p.question!="other",offers)
        empty!(sizes)
        none=T.service_obligations(changed,T.command_groups(changed),ready,narrowed,filtered,["l"],exclusive)
        @test isempty(sizes) && all(==(BitSet([1])),none.missing)
    end
end

@testset "同轮计量读数只展开一次，端口、值、命令与发令前态仍分别校验" begin
    action=Dict("id"=>2)
    option(k,v)=(;definition=k,applicable=T.proven,value=v)
    meter=(;id="v",binding=(;source=1),instance="m",input=3,reads=["i"],
        alternatives=[option("a",4),option("b",8)])
    index=T.endpoint_reading_index([meter],"r0",action)
    ask(models;instance="m")=(;endpoint_variable=("reading",instance,3,-1),predicate=:distinguish,models,context="scope")
    model(k,v)=(;definition=k,version="v",value=v)
    a,b=model("a",4),model("b",8)
    request=ask([a,b])
    first_read=T.endpoint_reading_observation(request,index)
    again=T.endpoint_reading_observation(ask([b]),index)
    @test first_read.predictions[2]==only(again.predictions)
    @test length(index.alternatives)==1 && length(index.references)==2
    @test isnothing(T.endpoint_reading_observation(ask([model("b",3)]),index))
    @test isnothing(T.endpoint_reading_observation(ask([a];instance="other"),index))
    @test isnothing(T.endpoint_reading_observation(ask([merge(b,(version="v2",))]),index))
    for changed in (T.endpoint_reading_index([meter],"r1",action),
                    T.endpoint_reading_index([meter],"r0",Dict("id"=>1)))
        @test T.endpoint_reading_observation(request,changed).predictions!=first_read.predictions
    end
    @test T.endpoint_separation(Any[])==0
    @test T.endpoint_separation([-0.,0.,1.])==1
    for seq in (Any[true,1,"x"],[1,1,2,2,2,3],["red","green","red"],collect(1:500))
        @test T.endpoint_separation(seq)==length(seq)-maximum(count(==(v),seq) for v in unique(seq))
    end
end
