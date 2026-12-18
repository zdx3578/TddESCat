using Test, TddESCat

@testset "结算只看实读，计划历史在保存后才更新" begin
    T=TddESCat
    memo=T.EffectDefinitionMemo(plan_version=1)
    memory=memo.planner
    shape=(1,3,4,1,6,false)
    function computation(id,restored;selected=false)
        prior=get(memory.history,shape,())
        physical=merge(T.mixed_identity_schedule(shape,prior,false),(direct_reads=false,planning_ns=1))
        partition=physical.reason=="on_demand" ? Dict("postponed"=>20,"restored"=>restored,
            "restore_ns"=>2restored,"definition_ns"=>3) : nothing
        demand=(;channel="count",forms=3,guards=4,separated=1,generation_ns=10,physical,partition,
            forecast=(attempted=24,preparation_ns=4))
        group=(;version="reader",attempted=24,active=24,demand)
        vote=(;action=(1,-1,-1),attempts=[group,group])
        return Dict{String,Any}("scalar_work"=>(;competition=[vote]),"action"=>Dict("id"=>selected ? 1 : 2),
            "command_id"=>id,"before_ref"=>"prefix-"*id)
    end
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
        a=computation("a",20;selected=true)
        result=T.settle_computation_plan!(a)
        @test isempty(memory.history)
        @test all(x->x.first_shape,result.ledger.rows)
        delivery=first(result.ledger.rows).delivery
        @test delivery.recovery==(restored=20,postponed=20)
        @test delivery.costs.total_ns==57
        @test isnothing(delivery.identity_error) && isnothing(result.ledger.first_deviation)
        @test isnothing(result.ledger.comparison.equivalent) && isnothing(result.ledger.comparison.net_ns)
        @test T.settle_computation_plan!(a)===result
        T.record_count_plan!(a)
        @test T.settle_computation_plan!(a)===result
        T.record_count_plan!(a)
        @test memory.history[shape]==[(true,53)]
        b=computation("b",0)
        second=T.settle_computation_plan!(b)
        @test !any(x->x.first_shape,second.ledger.rows)
        @test second.previous_maintenance.command=="a" && second.previous_maintenance.history_ns>=0
        @test second.ledger.first_deviation.reason=="unused_at_delivery"
        @test first(second.ledger.rows).delivery.identity_error == -20
        T.record_count_plan!(b)
        c=T.settle_computation_plan!(computation("c",20))
        @test c.ledger.first_deviation.reason=="restore"
        @test first(c.ledger.rows).delivery.time_error_ns==40
        @test_throws ErrorException T.settle_computation_plan!(computation("missing",0;selected=true))
        b["scalar_work"].competition[1].attempts[1].demand.partition["restored"]=20
        @test_throws ErrorException T.settle_computation_plan!(b)
        memory.history[shape]=[(true,15),(true,30)]
        d=computation("direct",0)
        forced=T.settle_computation_plan!(d)
        @test first(forced.ledger.rows).reason=="prior_full"
        @test isnothing(first(forced.ledger.rows).delivery.recovery)
        T.record_count_plan!(d)
        fresh=T.settle_computation_plan!(computation("reopen",0))
        @test !first(fresh.ledger.rows).first_shape && isnothing(first(fresh.ledger.rows).expected)
    end
end

@testset "相同冻结读者分开核验答案、来源、撤销和维护成本" begin
    T=TddESCat
    direct=(;input="same",reader="group",answers=[nothing,0],claims=[("v1","read")],
        sources=["s"],withdrawals=String[],elapsed_ns=10,maintenance_ns=1)
    optimized=merge(direct,(elapsed_ns=6,maintenance_ns=6))
    compare(changes)=T.compare_count_deliveries(direct,merge(optimized,changes))
    @test compare((;)).equivalent && compare((;)).gross_ns==4 && compare((;)).net_ns == -1
    @test isnothing(compare((maintenance_ns=nothing,)).net_ns)
    for edit in ((;input="other"),(;reader="other"))
        @test isnothing(compare(edit).equivalent) && isnothing(compare(edit).gross_ns)
    end
    for edit in ((;answers=[0,0]),(;claims=[("v2","read")]),(;sources=["other"]),(;withdrawals=["s"]))
        @test !compare(edit).equivalent && isnothing(compare(edit).net_ns)
        @test compare(edit).first_difference==String(only(keys(edit)))
    end
end
