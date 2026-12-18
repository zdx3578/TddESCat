using Test, TddESCat

@testset "混合恢复按不同读者合并，每个封存前缀等权" begin
    T=TddESCat
    memo=T.EffectDefinitionMemo(plan_version=1)
    memory=memo.planner
    shape=(1,3,4,1,6,false)
    plan(required=false)=T.execute_capability(memory.schedule,
        (;shape,prior=get(memory.history,shape,()),required))
    function decision(id,requests)
        physical=merge(plan(),(;direct_reads=false,planning_ns=1))
        attempts=map(requests) do (version,restored)
            partition=Dict("postponed"=>20,"restored"=>restored,"restore_ns"=>2restored,"definition_ns"=>3)
            demand=(;channel="count",forms=3,guards=4,separated=1,generation_ns=10,physical,partition,
                forecast=(attempted=24,preparation_ns=4))
            (;version,active=24,attempted=24,demand)
        end
        vote=(;action=(1,-1,-1),attempts)
        Dict{String,Any}("scalar_work"=>(;competition=[vote]),"action"=>Dict("id"=>2),
            "command_id"=>id,"before_ref"=>"input-"*id)
    end
    function commit!(d)
        answer=T.settle_computation_plan!(d)
        T.record_count_plan!(d)
        T.record_count_plan!(d)
        answer.ledger
    end
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
        @test !hasproperty(plan(),:recovery_mix) && isnothing(plan().expected)
        @test_throws ErrorException T.settle_computation_plan!(decision("bad",[("x",5)]))
        a=decision("a",[("x",20),("y",0),("x",20)])
        ledger=T.settle_computation_plan!(a).ledger
        @test ledger.version==2 && all(r->isnothing(r.expected),ledger.rows)
        # Training reads the frozen ledger even if a raw work counter changes.
        a["scalar_work"].competition[1].attempts[2].demand.partition["restored"]=20
        T.record_count_plan!(a)
        T.record_count_plan!(a)
        @test memory.history[shape]==[((restored=1,readers=2),39)]
        @test plan().expected==14 && plan().complete==0 && isnothing(plan().expected_ns)
        @test plan().recovery_mix==[(sample=1,restored=1,readers=2)]
        b=decision("b",[("a",0),("b",0),("c",20),("d",0),("e",0)])
        rows=commit!(b).rows
        @test [r.delivery.identity_error for r in rows]==[-10,-10,10,-10,-10]
        # 4 + floor(20 * (1/2 + 1/5) / 2), not 4 + floor(20 * 2/7).
        @test plan().reason=="on_demand" && plan().expected==11 && plan().expected_ns==21
        @test plan().recovery_mix==[(sample=1,restored=1,readers=2),(sample=2,restored=1,readers=5)]
        @test plan(true).reason=="selected" && plan(true).expected==24 && isnothing(plan(true).expected_ns)
        for edit in ((;expected=12),(;expected_ns=39),(;complete=1),(;recovery_mix=reverse(plan().recovery_mix)),
                     (;recovery_mix=[(sample=1,restored=1,readers=2)]))
            @test !T.verify_identity_schedule(merge(plan(),edit),shape,memory.history[shape],false)
        end
        for i in 1:8
            commit!(decision(string(i),[("x",0)]))
        end
        @test !T.verify_identity_schedule(merge(plan(),(;recovery_mix=T.CountRecoveryRow[])),shape,memory.history[shape],false)
        @test length(memory.history[shape])==8 && plan().expected==4 && !hasproperty(plan(),:recovery_mix)
        # A duplicated reader with conflicting requests recovers a distinct
        # identity once. This is not evidence that every invocation read it.
        for id in ("u","v")
            commit!(decision(id,[("x",0),("x",20)]))
        end
        @test plan().complete==0 && plan().expected==9 && plan().reason=="on_demand"
        @test plan().recovery_mix==[(sample=7,restored=1,readers=1),(sample=8,restored=1,readers=1)]
    end
end

@testset "先累加精确比例，最后对预估身份数取整" begin
    T=TddESCat
    shape=(1,3,4,1,6,false)
    for a in 1:7, b in 1:9
        past=T.CountSamples([((;restored=a,readers=8),20),((;restored=b,readers=10),10)])
        plan=T.mixed_identity_schedule(shape,past,false)
        @test plan.expected==4+div(20*(10a+8b),160)
        @test T.verify_identity_schedule(plan,shape,past,false)
        @test !T.verify_identity_schedule(merge(plan,(;expected=plan.expected+1)),shape,past,false)
    end
    past=T.CountSamples([((;restored=typemax(Int)-1,readers=typemax(Int)),1),
                         ((;restored=typemax(Int)-3,readers=typemax(Int)-2),2)])
    plan=T.mixed_identity_schedule(shape,past,false)
    @test plan.expected==23 && T.verify_identity_schedule(plan,shape,past,false)
end
