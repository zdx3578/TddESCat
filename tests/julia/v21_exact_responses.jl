using Test, TddESCat

@testset "按确认根冻结条件响应，缺读边缘化与撤证重算" begin
    T=TddESCat
    obs(cmd,frame;level=0,session="s",state="NOT_FINISHED",full=false)=T.PublicObservation(
        "g",session,frame isa Vector ? frame : [frame],state,level,4,cmd,[1,2,6],full)
    one=Dict("id"=>1)
    two=Dict("id"=>2)
    click=Dict("id"=>6,"x"=>1,"y"=>1)
    raw=UInt8[0 0 0; 0 2 2; 0 0 0]
    edited=copy(raw)
    edited[2,3]=4
    outside=copy(raw)
    outside[1,3]=1
    original=obs(Dict("id"=>0),raw)
    readings=[original,obs(one,raw),obs(two,edited),obs(click,[raw,edited]),obs(click,edited),
        obs(one,raw),obs(click,outside),obs(two,raw;level=1),obs(one,edited;level=1)]
    event(n)=Dict{String,Any}("sequence"=>n,"event_id"=>"e$n","before_ref"=>"e$(n-1)",
        "completion"=>"confirmed","response_blob"=>"r$n","action"=>readings[n+1].action)
    groups=Dict("e$i"=>"e$i" for i in 1:8)
    function predict(index,n;frame=readings[n])
        return T.freeze_exact_response(index,frame,"e$(n-1)",readings[n+1].action)
    end
    function pay(index,n,f;response=readings[n+1],g=groups,ev=event(n),isolated=false)
        return T.settle_exact_response!(index,readings[n],response,ev,g,f;isolated)
    end
    wire(x)=T.parse_json(T.JSON.json(x))
    fresh=T.DependencyIndex()
    cold=predict(fresh,1)
    @test cold.prediction.masses==("1","1","1","1")
    @test cold.reads==["e0"] && cold.prediction.samples==0
    @test_throws ErrorException pay(fresh,1,nothing)
    @test_throws ErrorException pay(fresh,1,cold.prediction;ev=merge(event(1),Dict("action"=>two)))
    @test_throws ErrorException pay(fresh,1,cold.prediction;ev=merge(event(1),Dict("completion"=>"staged")))
    @test_throws ErrorException T.freeze_exact_response(fresh,original,"e0",Dict("id"=>3))
    @test_throws ErrorException T.freeze_exact_response(fresh,original,"e0",merge(click,Dict("y"=>3)))
    @test isnothing(T.freeze_exact_response(fresh,original,"e0",Dict("id"=>7)))
    @test isnothing(T.freeze_exact_response(fresh,original,"e0",one;isolated=true))
    @test pay(deepcopy(fresh),1,nothing;isolated=true).status=="isolated"
    @test pay(deepcopy(fresh),1,cold.prediction;response=obs(one,raw;session="another")).status=="boundary"
    @test pay(deepcopy(fresh),1,cold.prediction;response=obs(one,raw;full=true)).status=="boundary"
    @test pay(deepcopy(fresh),1,cold.prediction;g=Dict()).status=="unconfirmed"
    @test pay(deepcopy(fresh),1,cold.prediction;response=obs(one,raw;state="GAME_OVER")).label==3
    history=T.member_history()
    payments=Any[]
    for n in 1:8
        contract=predict(fresh,n)
        f=contract.prediction
        ev=event(n)
        record=Dict{String,Any}("exact_response"=>f,"exact_response_version"=>1,"unclaimed_version"=>9)
        @test T.check_exact_permissions(fresh,readings[n],"e$(n-1)",readings[n+1].action,record)==f
        @test_throws ErrorException T.check_exact_permissions(fresh,readings[n],"e$(n-1)",readings[n+1].action,
            merge(record,Dict("exact_response_version"=>0)))
        @test_throws ErrorException pay(fresh,n,merge(f,(;weights=("3","2","1"))))
        if 1<n<=7
            @test f.weights==last(payments).weights && f.version==last(payments).version && f.samples==n-1
            @test contract.reads==["e$i" for i in 0:n-1]
        end
        if n==2
            peer=deepcopy(fresh)
            duplicate=pay(peer,n,f;g=merge(groups,Dict("e2"=>"e1")))
            @test duplicate.status=="same_group" && duplicate.version==f.version
            @test predict(peer,3).prediction.samples==1
            @test_throws ErrorException predict(fresh,n;frame=obs(one,edited))
        elseif n==3
            @test f.context.role.size==1
            @test length(f.masses)==5
            @test isnothing(pay(deepcopy(fresh),n,f;response=obs(click,zeros(UInt8,4,4))).overlap)
        elseif n==6
            @test f.context.role.size==2 && f.context.role.parent==4
        elseif n==8
            @test f.samples==0 && isnothing(f.previous)
        end
        result=pay(fresh,n,f)
        @test pay(fresh,n,f)==result
        @test_throws ErrorException pay(fresh,n,f;g=Dict())
        @test_throws ErrorException pay(fresh,n,f;response=obs(readings[n+1].action,zeros(UInt8,2,2)))
        @test result.status==(n in (1,8) ? "initial" : "scored")
        @test result.label==(0,1,1,0,1,1,2,1)[n]
        @test result.overlap===(n in (3,6) ? false : nothing)
        push!(payments,result)
        history.groups["e$n"]="e$n"
        paid=Dict("exact_response"=>wire(result))
        if n==3
            bad=deepcopy(paid)
            bad["exact_response"]["label"]=2
            @test_throws ErrorException T.verify_exact_record!(deepcopy(history),readings[n],readings[n+1],ev,wire(record),bad)
        end
        T.verify_exact_record!(history,readings[n],readings[n+1],ev,wire(record),paid)
        @test T.verify_member_index(fresh,history)===nothing
        if n==6
            peer=deepcopy(fresh)
            before=predict(fresh,n+1)
            T.invalidate_dependents!(peer,["e2"])
            after=predict(peer,n+1)
            @test after.prediction.samples==4
            @test "e2" ∉ after.reads
            @test !isdisjoint([payments[2].id,payments[3].id],peer.invalid)
            @test_throws ErrorException pay(peer,n+1,before.prediction)
            @test pay(peer,n+1,after.prediction).status=="scored"
            restored=T.unpack_cognition(wire(T.pack_cognition(fresh)))
            @test T.verify_member_index(restored,history)===nothing
            @test predict(restored,n+1)==before
        end
    end
    @test payments[2].weights!=payments[1].weights
    @test_throws ErrorException pay(fresh,1,cold.prediction)
    @test_throws ErrorException T.verify_member_index(fresh,nothing)
    @test T.response_marginal(T.exact_leaf((2,4,6,1,2,1),true))==(40,72,104,24)
    @test T.exact_observed_mass((1,2,3,4,5),1,nothing)==5
    @test T.exact_observed_mass((1,2,3,4,5),1,true)==3
    @test_throws ErrorException T.exact_observed_mass((1,2,3,4,5),3,true)
    @test T.exact_observation(original,obs(click,[edited,raw]),T.exact_context(original,click)).overlap===true
    config=(;execution=Dict("max_ordinary_actions"=>8))
    @test T.exact_response_version(config,false)==1
    @test T.exact_response_version(config,true)==0
    @test T.exact_response_version((;execution=Dict()),false)==0
    @test_throws ErrorException T.cognitive_run_protocol(Dict("exact_response_version"=>1),false)
    session=Dict("exact_response_version"=>1,"unclaimed_version"=>9,"paid_check_version"=>1,
        "source_capability_version"=>1,"scoped_use_version"=>4,"dispatch_inventory_version"=>1,
        "metered_motion_version"=>1,"motion_experiment_version"=>2,"source_route_version"=>1)
    @test T.cognitive_run_protocol(session,false).exact_response_version==1
    @test_throws ErrorException T.cognitive_run_protocol(session,true)
end
