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
            feedback=Dict(),duplicate=false,channels=1,reverse=false)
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
        reverse && reverse!(images)
        part=(;family=:count,basis=1,instance="visible",token_support=support,expected=0,images,numeric_state=state)
        selected=(;fragments=[part],reason="published_joint_effects")
        stats=T.MeterActivation(plan,Dict(T.scope_key(part)=>channels))
        retired=NamedTuple[]
        claims=T.frozen_effect_queries(model,selected,frame,[2],"scene",feedback;source="old",action,retired,
            transients=nothing,version="v",digest="meaning",project_declarations=true,
            activation=activation ? stats : nothing)
        return (;claims,stats,retired)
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
    @test generate().stats.dormant==22
end
