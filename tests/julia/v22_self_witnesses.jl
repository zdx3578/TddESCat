module SelfWitnessTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
raw(x)=T.parse_json(T.JSON.json(x))

function fixture()
    generator=T.original_lineage().generator.definition
    action=Dict("id"=>1)
    command=(1,-1,-1)
    planned=(0,1,0,1,2)
    expected=(0,0,1,2)
    function record(i;empty=false,ready="forecast",path=[[(1,0,1,2)]],source="origin")
        before="e$(i-1)"
        forecast=(;command,edits=empty ? [] : [planned])
        adjacent=(;before,forecast,generation=(;ordered=(windows=path,)))
        op=(;before,command,sources=[source],scope=[],status=ready,parts=[(;kind="strip",writes=[expected])])
        Dict{String,Any}("before_ref"=>before,"command_id"=>"cmd$i","action"=>action,
            "adjacent_effect"=>adjacent,"response_operator"=>op)
    end
    groups=Dict("origin"=>"origin")
    inputs=Dict{String,Any}()
    info=(;before=Dict("levels_completed"=>0),after=Dict("levels_completed"=>0))
    items=[(;event="e$i",sequence=i+1,action,public_observation=info,check="check$i",verdict="L") for i=1:5]
    window=(;phase="settled",frozen=false,final=false,cognition=(;open=Dict()),source_sequence=6,
          start_step=1,end_step=5,id="w1",game="fixture",interventions=items)
    function apply(r;model=nothing,status="read",invalid=Set{String}())
        base=T.self_scope(r,0;version=2)
        rules=[(;task="missed_change",rule="old",warn=false)]
        view=(;base...,status,epoch="epoch",record="proof",generator,excluded=["training"],rules)
        T.self_gap_application(view,r,model,()->generator,groups,invalid)
    end
    function settle(i,view;group="e$i",wrong=false)
        receipt=Dict("event_ref"=>"e$i","source_independence"=>(;group),
            "adjacent_effect"=>(;status="settled",predicted=1,wrong=0,changed=1,missed=1,
                ordered=(;status=:scored,exact=false),operational=[]),
            "response_operator"=>(;event="e$i",status="refuted",parts=[(;correct=Int(!wrong))]))
        raw(T.settle_self_forecast(view,receipt))
    end
    function publish(invalid=Set{String}())
        raw(T.self_forecast_publication(window,inputs,groups,invalid,generator;version=2))
    end
    blank=raw((;challenges=[]))
    for i=1:5
        groups["e$i"]="e$i"
        readout=apply(record(i;empty=i==1);model=blank,status=i==1 ? "untrained" : "read")
        @test all(c.status=="probe" for c in readout.candidates)
        inputs["e$i"]=settle(i,readout;wrong=i==5)
    end
    model=publish()
    @test count(r->r["admitted"],model["challenges"])==3
    mktempdir() do path
        store=T.RunStore(path)
        ref=T.save_circuit_blob(store,merge(window,(self_forecast=model,)))
        epoch(n)=T.save_circuit_blob(store,(;event="e5",sequence=n+1,
            cognitive_progress=(;counts=Dict("N"=>n),open=Dict()),self_diagnosis=(;record=ref,window="w1")))
        state=(;generator=Dict(),knowledge=(dependencies=(invalid=Set{String}(),),),confirmations=(;seen=groups))
        obs=(;levels_completed=0,game_id="fixture")
        function issued(n;version=2)
            draft=record(6)
            T.bind_self_forecast!(draft,Dict("self_forecast_version"=>version),store,n,state,obs)
            draft["self_application"]
        end
        @test issued(epoch(5)).status=="read" && length(issued(epoch(5)).candidates)==2
        @test issued(epoch(10)).status=="expired"
        @test issued(nothing).status=="interleaved"
        @test_throws ErrorException issued(epoch(5);version=1)
    end
    live=apply(record(6);model)
    @test length(live.rules)==2 && all(r->r.warn,live.rules)
    @test only(live.baseline).warn===false && !live.control
    @test raw(live)==raw(apply(raw(record(6));model))
    @test only(apply(record(6;empty=true);model).rules).warn
    @test isempty(apply(record(6;ready="partial");model).candidates)
    @test only(apply(record(6;path=[[expected]]);model).candidates).task=="missed_change"
    @test isempty(apply(record(6);model,status="pending").candidates)
    @test all(c.status=="unbound" for c in apply(record(6;source="foreign");model).candidates)
    @test all(c.status=="withdrawn" for c in apply(record(6);model,invalid=Set(["origin"])).candidates)
    @test only(publish(Set(["origin"]))["challenges"])["kind"]=="empty_endpoint"
    @test all(isnothing(t["support"]) for t in settle(6,live;group="training")["trials"])
    @test all(isnothing(t["support"]) for t in settle(6,live;group=nothing)["trials"])
    @test all(t["support"]===false for t in settle(6,live;wrong=true)["trials"])
    @test all(t["support"]===true for t in settle(6,live)["trials"])
    broken=raw(record(6))
    broken["response_operator"]["command"][1]=3
    @test_throws ErrorException apply(broken;model)
    for i in (2,3)
        inputs["e$i"]=settle(i,apply(record(i);model=blank);wrong=true)
    end
    revoked=apply(record(6);model=publish())
    @test all(c.status=="probe" for c in revoked.candidates) && revoked.rules==revoked.baseline
    model
end

@testset "冻结端点与时序见证。独立后继、反证与撤回" begin
    reference=fixture()
    N.with_backend(N.contract()) do
        @test reference==fixture()
    end
end
end
