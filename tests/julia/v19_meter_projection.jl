using TddESCat, Test

@testset "计量对象按数值和方向投影，保留外部同形对象" begin
    T=TddESCat
    for vertical in (false,true), reverse in (false,true), n in (0,3,7,10)
        b=vertical ? T.Window(2,2,2,10) : T.Window(2,2,10,2)
        binding=T.MeterBinding(T.MeterFace(b,0x05,0x00,"initial"),0x02,reverse,"calibrated")
        frame=zeros(UInt8,20,20)
        frame[b.y+1:b.y+b.height,b.x+1:b.x+b.width].=0x05
        @test T.render_meter!(frame,binding,n)
        if vertical
            frame[3:5,16:17].=0x05
        else
            frame[16:17,3:5].=0x05
        end
        groups=T.public_components(frame)
        language=Dict{String,NamedTuple}()
        for i in (1,3,7,10), ink in (0x05,0x02)
            w,h=vertical ? (2,i) : (i,2)
            template=T.ColorCell[(x,y,ink) for x in 0:w-1 for y in 0:h-1]
            language["$i-$ink"]=(;template)
        end
        language["alias"]=language["3-5"]
        action=Dict("id"=>1)
        meters=[binding]
        work=T.ScalarWork("current",2)
        run(w)=T.bound_numeric_state(n,:count,frame,groups,(),action;language,meters,work=w)
        original=run(nothing)
        @test run(work)==run(work)==original
        @test original.slots["alias"]==1+(n==3)
        proof=T.scalar_work_snapshot(work).projection
        @test proof.rejected==0 && proof.verified==8
        @test proof.covered==18 && proof.reused==10
        @test (proof.inputs,proof.scans,proof.meter_reads,proof.meter_reuses)==(2,1,1,1)
        other(w)=T.bound_numeric_state(n,:measurement,frame,groups,(),Dict("id"=>2);
            language,meters,work=w,history=[3])
        @test other(work)==other(nothing)
        @test run(work)==original
        @test T.scalar_work_snapshot(work).projection.scans==1
        copied=copy(frame)
        T.bound_numeric_state(n,:count,copied,groups,(),action;language,meters,work)
        @test T.scalar_work_snapshot(work).projection.scans==2
        # An incomplete component reader cannot invent a positive occurrence.
        @test last(T.project_meter_template(T.meter_role_projection(frame,(),meters),
            language[n==0 ? "10-2" : "$n-5"].template))==false
        frame[2,2]=0x03
        @test isempty(T.meter_role_projection(frame,groups,meters).displays)
    end
end

@testset "跨角色只共享纯算术，输入发生分歧时重新求值" begin
    T=TddESCat
    work=T.ScalarWork("before",2)
    binding=(;work,action=(1,-1,-1),version="model",channel="count",capacity=9,port=1)
    function apply(code,ports,slots,input=2)
        term=T.ScalarProgram(code,ports)
        reading=T.shared_scalar_value(binding,term,input,slots)
        @test isequal(reading,T.scalar_value(term,input,slots))
        return reading
    end
    @test apply(5,("a","b"),Dict("a"=>5,"b"=>2))==3
    @test apply(5,("x","y"),Dict("x"=>5,"y"=>2))==3 && work.rows[2].checked
    @test apply(5,("x","y"),Dict("x"=>2,"y"=>5)) == -3
    @test isnothing(apply(5,("a","absent"),Dict("a"=>5)))
    @test apply(5,("a","a"),Dict("a"=>5))==0
    @test apply(5,("a",),Dict("a"=>5))==3
    for i in 1:520
        apply(0,("v$i",),Dict("v$i"=>i%3))
    end
    s=T.scalar_work_snapshot(work)
    @test length(s.rows)==T.SCALAR_WORK_LIMIT && s.bypassed==14
    @test s.physical.calls==526 && s.physical.evaluations+s.physical.saved==526
    @test s.physical.checks==2 && s.physical.aliases>510
    @test s.rows[2].source==1 && isnothing(s.rows[3].source)
end

@testset "计量读数覆盖的历史零角色只在当前一致时休眠" begin
    T=TddESCat
    b=T.Window(2,2,10,2)
    meter=T.MeterBinding(T.MeterFace(b,0x05,0x00,"init"),0x02,false,"calibrated")
    action=Dict("id"=>1)
    support=T.ColorCell[(2,2,0x03)]
    effect=T.EffectModel(:count,support,nothing,[1,2],T.ColorCell[],false)
    rule=T.JointMechanism("test",1,[effect],["definition"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    condition=T.GuardSearch(T.MotionPredicate[T.RecentAction(2)],["training"],String[],String[],true,true,1)
    model=T.ActiveMechanism(rule,condition,String[],String[])
    function generate(;level=7,conflict=false,missing=false,copy_elsewhere=false,activation=true,
            feedback=Dict(),duplicate=false,channels=1,reverse=false,version=1,mixed=false,
            paired=false,unreadable=false,unknown_guard=false,fast=false,digest="meaning")
        frame=zeros(UInt8,20,20)
        frame[3:4,3:12].=0x05
        @test T.render_meter!(frame,meter,level)
        copy_elsewhere && (frame[15:16,3:5].=0x05)
        missing && (frame[2,2]=0x03)
        groups=T.public_components(frame)
        plan=T.meter_role_projection(frame,groups,duplicate ? [meter,meter] : [meter])
        template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
        seen=T.projected_role_count!(plan,"old",template)
        state=(;slots=Dict("old"=>seen))
        images=[(;expression=(code=string(i),ports=i==1 ? () : ("old",),guard=()),value=Int(conflict && i==7))
            for i in 1:12]
        if mixed
            images=[(;expression=(code=string(i),ports=i==1 || paired && i==2 ? () :
                iseven(i) ? ("","old") : ("old",),guard=()),
                value=unreadable && i==3 ? nothing : Int(paired && i==2 || conflict && i==7),
                applicable=unreadable && i==4 ? T.unknown_truth : T.proven) for i in 1:12]
        end
        reverse && reverse!(images)
        part=(;family=:count,basis=1,instance="visible",token_support=support,expected=0,images,numeric_state=state)
        selected=(;fragments=[part],reason="published_joint_effects")
        digests=fast ? T.covered_feedback_digests(feedback,T.effect_definition_memo()) : nothing
        stats=T.MeterActivation(plan,Dict(T.scope_key(part)=>channels);version,digests)
        retired=NamedTuple[]
        attempted=Ref(0)
        claims=T.frozen_effect_queries(model,selected,frame,unknown_guard ? Int[] : [2],"scene",feedback;source="old",action,retired,attempted,
            transients=nothing,version="v",digest,project_declarations=true,
            activation=activation ? stats : nothing)
        ledger=NamedTuple[]
        T.record_attempt!(ledger,"v",claims,retired,stats,(0,0),attempted[])
        return (;claims,stats,retired,attempt=only(ledger))
    end
    full=generate(activation=false)
    reduced=generate()
    @test length(full.claims)==24
    @test collect(reduced.claims)==collect(full.claims)[1:2]
    @test (reduced.stats.ports,reduced.stats.candidates,reduced.stats.dormant)==(1,22,22)
    @test T.ranking_disagreement([full])==T.ranking_disagreement([reduced])==0
    for option in ((level=3,),(copy_elsewhere=true,),(missing=true,),(duplicate=true,),
            (conflict=true,),(channels=2,),(reverse=true,))
        @test collect(generate(;option...).claims)==collect(generate(;option...,activation=false).claims)
    end
    positive,negative=full.claims[5],full.claims[10]
    feedback=Dict((positive.definition,positive.qualification)=>(status=:supported,event="p"),
        (negative.definition,negative.qualification)=>(status=:refuted,event="n"))
    reviewed=generate(;feedback)
    @test collect(reviewed.claims)==[full.claims[1],full.claims[2],positive]
    @test only(reviewed.retired)==(;query=negative,cause="n")
    @test reviewed.stats.protected==2
    all_keys=Dict((c.definition,c.qualification)=>(status=:refuted,event="lost") for c in full.claims)
    gone=generate(version=3,feedback=all_keys)
    @test gone.attempt.active==gone.attempt.dormant==0 && gone.attempt.programs>0
    @test gone.attempt.protected==22 && gone.attempt.attempted==gone.attempt.withdrawn==24
    partial=generate(;version=3,feedback)
    @test partial.attempt.protected==2 && partial.attempt.withdrawn==1 && partial.attempt.dormant==20
    @test generate(version=3).attempt.active==2
    work=T.ScalarWork("audit",2)
    T.ranking_disagreement([];work,action,activation=gone.stats,attempts=[gone.attempt])
    @test !hasproperty(only(work.competition),:projection)
    @test only(work.competition).meter_activation.before_filter==24
    # A valid absent role and a later mismatched template under the same calibration.
    frame=zeros(UInt8,20,20)
    frame[3:4,3:12].=0x05
    @test T.render_meter!(frame,meter,7)
    ordinary=T.public_components(frame)
    absent=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    now=T.ColorCell[(x,y,0x05) for x in 0:6 for y in 0:1]
    roles=[("old",absent),("present",now)]
    for order in (roles,reverse(roles))
        plan=T.meter_role_projection(frame,filter(s->length(s)!=14,ordinary),[meter])
        T.freeze_role_projection!(plan,order)
        @test plan.rejected==1 && !T.uniquely_absent_meter_role(plan,"old")
        @test_throws ErrorException T.projected_role_count!(plan,"late",absent)
    end
    @test generate().stats.dormant==22

    v2=(;version=2,mixed=true)
    @testset "未展开的休眠公式不创建编码，反馈未决时恢复" begin
        memo=T.EffectDefinitionMemo()
        Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
            fast=generate(;v2...,fast=true)
            @test fast.stats.prefiltered==22 && length(memo.current.encodings)==1
            slow=generate(;v2...,fast=false)
            @test collect(fast.claims)==collect(slow.claims)
            @test length(memo.current.encodings)==12
        end
    end
    @testset "以端口、当前值和两种语义分别替代，不依赖枚举次序" begin
        for reverse in (false,true), fast in (false,true), unknown_guard in (false,true)
            compact=generate(;v2...,conflict=true,paired=true,reverse,fast,unknown_guard)
            @test length(compact.claims)==4
            @test Set(q.value for q in compact.claims)==Set([0,1])
            @test all(q->isempty(q.expression.ports),compact.claims)
            @test compact.stats.dormant==20 && compact.stats.mixed==10
            @test compact.stats.prefiltered==(fast ? 20 : 0)
            @test all(q->(q.guard=="unknown_truth")==unknown_guard,compact.claims)
        end
        # A unique contrary outcome and an unreadable program cannot be removed.
        compact=generate(;v2...,conflict=true,unreadable=true)
        @test length(compact.claims)==8
        @test Set(q.expression.code for q in compact.claims)==Set(["1","3","4","7"])
        for option in ((level=3,),(copy_elsewhere=true,),(missing=true,),(duplicate=true,),(channels=2,))
            @test collect(generate(;v2...,option...,fast=true).claims)==collect(generate(;v2...,option...,activation=false).claims)
        end
    end
    @testset "旧资格、单侧撤证、未纳入索引的历史和重新绑定" begin
        baseline=generate(;v2...,activation=false)
        memo=T.EffectDefinitionMemo()
        Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
            table=Dict{Tuple{String,String},NamedTuple}()
            for (index,status) in ((1,:refuted),(6,:supported),(10,:refuted))
                q=baseline.claims[index]
                key=(q.definition,q.qualification)
                table[key]=(;status,event="past")
                T.index_effect_feedback!(memo,key,q)
            end
            reviewed=generate(;v2...,feedback=table,fast=true)
            @test reviewed.stats.prefiltered==0
            @test count(q->q.semantics==:sufficient,reviewed.claims)==11
            @test count(q->q.semantics==:total,reviewed.claims)==2
            @test [r.query for r in reviewed.retired]==[baseline.claims[1],baseline.claims[10]]
            @test generate(;v2...,feedback=table,fast=true,digest="changed").stats.prefiltered==22
            foreign=copy(table)
            delete!(foreign,first(keys(foreign)))
            foreign[("unknown","key")]=(;status=:refuted,event="extra")
            @test isnothing(T.covered_feedback_digests(foreign,memo))
            @test generate(;v2...,feedback=foreign,fast=true,digest="changed").stats.prefiltered==0
            @test generate(;v2...,level=3,fast=true).stats.dormant==0
        end
    end
end

@testset "排名外补算独立计时并保持冻结判断" begin
    T=TddESCat
    frame=zeros(UInt8,8,8)
    frame[3,5]=0x03
    obs=T.PublicObservation("test","session",[frame],"NOT_FINISHED",0,1,Dict("id"=>1),[2,6],false)
    decision=T.ranked_public_actions(T.OnlineKnowledge(),obs,[1],Dict(),1;
        guard_source="prior",scalar_work_version=2,meter_activation=3)
    snapshot=deepcopy(decision.scalar_work)
    click=Dict("id"=>6,"x"=>5,"y"=>1)
    @test all(p->p.action!=click,decision.ranked)
    result=decision.supplement(click)
    @test result.item==decision.evaluate_action(click)
    @test result.record.elapsed_ns>0 && result.record.work.before=="prior"
    @test only(result.record.work.competition).action==T.action_key(click)
    @test decision.scalar_work==snapshot && isempty(only(result.record.work.competition).attempts)
end

@testset "目标菜单后加入的坐标在实发时独立补算，不覆盖原排名或重复追加" begin
    T=TddESCat
    frame=zeros(UInt8,8,8)
    frame[3,5]=0x03
    obs=T.PublicObservation("test","session",[frame],"NOT_FINISHED",0,1,Dict("id"=>1),[2,6],false)
    decision=T.ranked_public_actions(T.OnlineKnowledge(),obs,[1],Dict(),1;
        guard_source="prior",scalar_work_version=2,meter_activation=3)
    original=deepcopy(decision.scalar_work)
    normal=first(decision.ranked).action
    late=Dict("id"=>6,"x"=>5,"y"=>1)
    free=Dict("id"=>6,"x"=>5,"y"=>2)
    n=length(decision.ranked)
    @test all(p->p.action ∉ (late,free),decision.ranked)
    goal=(;definition="bound",outcome_action=late)
    T.bind_public_goal_menu!(decision,[goal],[2,6],nothing,nothing)
    @test length(decision.ranked)==n+1
    meter=Ref(0)
    function measured(action)
        meter[]+=1
        return decision.supplement(action)
    end
    tracked=merge(decision,(supplement=measured,))
    @test isnothing(T.selected_scalar_supplement!(tracked,normal)) && meter[]==0
    receipt=T.selected_scalar_supplement!(tracked,late)
    @test receipt.elapsed_ns>0 && receipt.work.before=="prior"
    @test only(receipt.work.competition).action==T.action_key(late)
    @test meter[]==1 && count(r->r.action==late,decision.ranked)==1 && length(decision.ranked)==n+1
    @test decision.scalar_work==original
    detached=merge(decision,(supplement=action->decision.supplement(late),))
    @test_throws ErrorException T.selected_scalar_supplement!(detached,free)
    @test length(decision.ranked)==n+1
    new=T.selected_scalar_supplement!(tracked,free)
    @test only(new.work.competition).action==T.action_key(free)
    @test meter[]==2 && length(decision.ranked)==n+2 && issorted(decision.ranked;by=p->p.rank)
end
