using TddESCat, Test

@testset "旧计量目标按需生成，证据独立且两种语义可分" begin
    T=TddESCat
    meter=T.MeterBinding(T.MeterFace(T.Window(2,2,10,2),0x05,0x00,"init"),0x02,false,"calibrated")
    template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    effect=T.EffectModel(:count,template,nothing,[1,2],T.ColorCell[],false)
    rule=T.JointMechanism("test",1,[effect],["definition"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    predicate=T.ComponentColor((15,16),[(0,0)],0x07)
    branch=T.MotionPredicate[predicate]
    function run(;enabled=true,guard_work=nothing,ink=0x07,level=7,conflict=false,other=false,unreadable=false,feedback=Dict(),extra=false,duplicate=false,mixed=false,required=false,extra_reads=false)
        guards=[T.MotionPredicate[],branch]
        if mixed
            for x in (13,10,8,6)
                push!(guards,T.MotionPredicate[T.ComponentColor((x,16),[(0,0)],0x07)])
            end
        end
        condition=T.GuardSearch(T.pack_guards(guards),["training"],String[],String[],true,true,1)
        extra && (condition.local_support[T.guard_identity(branch)]=["distinct"])
        model=T.ActiveMechanism(rule,condition,String[],String[])
        frame=zeros(UInt8,20,20)
        frame[3:4,3:12].=0x05
        T.render_meter!(frame,meter,level)
        frame[17,16]=ink
        mixed && (frame[17,[14,9]].=0x07)
        other && (frame[15:16,3:5].=0x05)
        plan=T.meter_role_projection(frame,T.public_components(frame),duplicate ? [meter,meter] : [meter])
        images=[(;expression=(code=string(i),ports=(),guard=()),value=unreadable ? nothing : Int(conflict && i==3)) for i in 1:8]
        if extra_reads
            images=[merge(o,(;reads=["e-$i"],definitions=["p-$i"])) for (i,o) in enumerate(images)]
        end
        part=(;family=:count,basis=0,instance="visible",token_support=template,expected=0,images)
        selected=(;fragments=[part],reason="published_joint_effects")
        stats=T.MeterActivation(plan,Dict(T.scope_key(part)=>1);version=3,digests=T.covered_feedback_digests(feedback,nothing))
        retired=NamedTuple[]
        attempted=Ref(0)
        demand=enabled ? Ref{Any}(nothing) : nothing
        claims=Base.ScopedValues.with(T.COUNT_BRANCH_DEMAND=>enabled) do
            T.frozen_effect_queries(model,selected,frame,[2],"scene",feedback;source="old",action=Dict("id"=>1),
                retired,attempted,components=T.color_components(frame),transients=nothing,version="v",digest="meaning",
                project_declarations=true,activation=stats,demand,guard_work,required)
        end
        return (;claims,retired,attempted=attempted[],demand=enabled ? demand[] : nothing)
    end
    cache=T.CountGuardWork()
    first_seen=run(guard_work=cache)
    two=run(guard_work=cache)
    @test first_seen.demand.forecast.raw==32
    @test first_seen.demand.forecast.attempted==two.attempted==16
    @test first_seen.demand.forecast.probes==two.demand.forecast.probes==1
    @test first_seen.demand.forecast.physical==1 && two.demand.forecast.physical==0
    @test collect(first_seen.claims)==collect(two.claims)
    @test two.demand.generation_ns>0 && two.demand.forecast.preparation_ns>0
    changed=run(ink=0x06,guard_work=cache)
    @test changed.demand.forecast.physical==1
    @test changed.demand.forecast.attempted==changed.attempted==32
    @test collect(changed.claims)==collect(run(ink=0x06,enabled=false).claims)
    @test run(guard_work=cache).demand.forecast.physical==1
    raw=run(enabled=false)
    reduced=run()
    @test raw.attempted==32 && reduced.attempted==16
    @test collect(reduced.claims)==collect(raw.claims)[1:16]
    @test length(reduced.claims.bodies)==1
    @test reduced.demand.deferred==[raw.claims[17].predicate]
    @test reduced.demand.representative==raw.claims[1].predicate
    @test T.ranking_disagreement([reduced])==T.ranking_disagreement([raw])
    for args in ((ink=0x06,),(ink=0x00,),(level=3,),(conflict=true,),(other=true,),(duplicate=true,),(extra=true,))
        full=run(;args...,enabled=false)
        now=run(;args...)
        @test now.attempted==full.attempted
        @test collect(now.claims)==collect(full.claims)
    end
    q=raw.claims[17]
    feedback=Dict((q.definition,q.qualification)=>(status=:refuted,event="counterexample"))
    @test only(run(;feedback).retired).query==q
    @test collect(run(;feedback).claims)==collect(run(;feedback,enabled=false).claims)
    negative=run(ink=0x06)
    @test isnothing(negative.claims[17].holds) && negative.claims[18].holds===false
    @test length(negative.claims.bodies)==3
    # A total rule with an unknown premise or a missing value must still
    # prevent positive control. A sufficient rule may abstain on its own.
    for option in ((ink=0x00,), (unreadable=true,))
        old=run(;enabled=false,option...)
        new=run(;option...)
        channel=first(old.claims).channel
        supports=[(;expected=Dict(channel=>0))]
        @test collect(new.claims)==collect(old.claims)
        @test T.disputed_control_channels(supports,[old])==T.disputed_control_channels(supports,[new])==Set([channel])
        @test any(q->isnothing(q.holds) && q.semantics===:total,T.comparison_bodies(new.claims))
    end
    operands=Dict()
    @test collect(T.projected_receipt_claims(reduced.claims,operands))==
        [T.receipt_claim(q,operands) for q in raw.claims[1:16]]
    @testset "条件分歧只建立必要列，取回每个原身份" begin
        mixed(;lazy=true,kwargs...)=Base.ScopedValues.with(T.COUNT_PARTITION=>lazy) do
            run(;mixed=true,guard_work=T.CountGuardWork(),kwargs...)
        end
        full=mixed(lazy=false)
        trial=mixed()
        c=trial.claims
        @test T.has_pending_count(c)
        @test length(c)==length(full.claims)==96
        @test length(c.slots)==32
        @test length(T.pending_count_predicates(c))==4
        @test trial.demand.partition["postponed"]==64
        channel=first(c.bodies).channel
        @test T.disputed_control_channels([(;expected=Dict(channel=>0))],[trial])==Set([channel])
        @test T.ranking_disagreement([trial])==T.ranking_disagreement([full])
        @test isempty(collect(T.contested_claims(c,Set(["other"]))))
        # Unrelated disputes must not request pending count identities. When
        # the actual channel is contested, restore exactly before the first read.
        record=mixed()
        for (name,needed) in (("other",false),(channel,true),(channel,true))
            domains=Dict(name=>Dict{String,Union{Nothing,Tuple{Any,Any}}}())
            n=T.record_disputed_claims!(domains,record.claims)
            expected=empty(domains[name])
            for q in full.claims
                q.channel==name && T.record_statement!(expected,q.definition,q)
            end
            @test isequal(domains[name],expected)
            @test n==count(q->q.channel==name,full.claims)
            @test T.has_pending_count(record.claims)==!needed
            @test record.demand.partition["restored"]==(needed ? 64 : 0)
        end
        @test collect(record.claims)==collect(full.claims)
        ids=sort!(unique(String[q.definition for q in full.claims if !isnothing(q.holds)]))
        @test T.discrimination_definitions([trial])==ids
        @test T.discrimination_definitions([trial,trial])==ids
        @test T.discrimination_definitions([full])==ids
        @test trial.demand.partition["definition_reads"]==48
        @test T.has_pending_count(c) && trial.demand.partition["restored"]==0
        for v in (c,full.claims)
            T.add_history_reads!(v,["history"])
        end
        @test T.claim_identity(c,40).definition==full.claims[40].definition
        @test !T.has_pending_count(c) && trial.demand.partition["restored"]==64
        @test collect(c)==collect(full.claims)
        @test T.JSON.json(c)==T.JSON.json(full.claims)
        @test collect(T.projected_receipt_claims(mixed().claims,Dict()))==
              collect(T.projected_receipt_claims(mixed(lazy=false).claims,Dict()))
        @test collect(T.contested_claims(mixed().claims,Set([channel])))==
              collect(T.contested_claims(mixed(lazy=false).claims,Set([channel])))
        @test !T.has_pending_count(mixed(extra=true).claims)
        @test !T.has_pending_count(mixed(ink=0x06).claims)
        @test !T.has_pending_count(mixed(duplicate=true).claims)
        @test !T.has_pending_count(mixed(conflict=true).claims)
        victim=full.claims[40]
        bans=Dict((victim.definition,victim.qualification)=>(;event="failure",status=:refuted))
        excluded=mixed(feedback=bans)
        @test !T.has_pending_count(excluded.claims) && length(excluded.retired)==1
        @test collect(excluded.claims)==collect(mixed(lazy=false,feedback=bans).claims)
    end

    @testset "V20 两类首对、按读者恢复、时间向前的物理计划" begin
        function session(r)
            d=r.demand
            g=(;demand=d,active=length(r.claims))
            vote=(;action=(1,-1,-1),attempts=[g])
            Dict("scalar_work"=>(;competition=[vote]))
        end
        memo=T.EffectDefinitionMemo(plan_version=1)
        Base.ScopedValues.with(T.COUNT_PARTITION=>true,T.EFFECT_DEFINITION_MEMO=>memo) do
            staged(;kwargs...)=run(;mixed=true,guard_work=T.CountGuardWork(),kwargs...)
            @test isnothing(T.record_count_plan!(Dict()))
            @test isnothing(staged(conflict=true).demand.physical)
            @test isnothing(staged(extra=true).demand.physical)
            @test isnothing(staged(ink=0x06).demand.physical)
            a=staged(extra_reads=true)
            d=a.demand
            @test d.physical.samples==0 && isnothing(d.physical.expected)
            @test (d.physical.lower,d.physical.upper)==(4,96)
            @test d.partition["postponed"]==92
            @test length(a.claims.slots)==4 && length(a.claims)==96
            full=staged(required=true,extra_reads=true)
            @test full.demand.physical.reason=="selected" && isnothing(full.demand.partition)
            for r in (a,full)
                T.add_history_reads!(r.claims,["fresh"])
            end
            @test T.frozen_response_features("e",[a],())==T.frozen_response_features("e",[full],())
            @test T.discrimination_definitions([a,a])==T.discrimination_definitions([full])
            @test d.partition["definition_reads"]==62 && d.partition["restored"]==0
            @test T.ranking_disagreement([a])==T.ranking_disagreement([full])
            @test T.has_pending_count(a.claims)
            @test collect(a.claims)==collect(full.claims)
            @test d.partition["restored"]==92
            @test T.JSON.json(a.claims)==T.JSON.json(full.claims)
            @test staged().demand.physical.samples==0
            T.record_count_plan!(session(a))
            b=staged()
            @test b.demand.physical.samples==1 && b.demand.physical.expected==96
            @test isnothing(b.demand.physical.expected_ns)
            expected=staged(required=true)
            @test collect(T.projected_receipt_claims(b.claims,Dict()))==
                collect(T.projected_receipt_claims(expected.claims,Dict()))
            T.record_count_plan!(session(b))
            c=staged()
            @test c.demand.physical.reason=="prior_full" && isnothing(c.demand.partition)
            @test collect(c.claims)==collect(expected.claims)
            T.record_count_plan!(session(c))
            d=staged()
            @test d.demand.physical.samples==0 && T.has_pending_count(d.claims)
            T.record_count_plan!(session(d))
            e=staged()
            @test e.demand.physical.expected==4
            T.record_count_plan!(session(e))
            @test staged().demand.physical.expected_ns==e.demand.generation_ns
            victim=expected.claims[53]
            bans=Dict((victim.definition,victim.qualification)=>(;event="fail",status=:refuted))
            check=staged(feedback=bans)
            @test isnothing(check.demand.physical) && length(check.retired)==1
            T.withdraw_capability!(memo.planner.schedule.catalog,:mixed_identity_schedule,1)
            retired=staged()
            @test retired.demand.physical.reason=="withdrawn"
            @test isnothing(retired.demand.partition) && collect(retired.claims)==collect(expected.claims)
            snapshot=deepcopy(memo.planner.history)
            T.record_count_plan!(session(retired))
            @test snapshot==memo.planner.history
            T.record_count_plan!(Dict("scalar_work"=>(;competition=[(;total=0)])))
            @test snapshot==memo.planner.history
        end
    end
end
