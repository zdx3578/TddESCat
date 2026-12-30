using TddESCat, Test, Random

@testset "先排除交付结果相同的数值，再逐项核对其余状态、缺测与撤证" begin
    T=TddESCat
    f=T.ScalarFrontier()
    function record(id,x,y,state)
        haskey(f.rows,id) || push!(f.order,id)
        f.rows[id]=(;before=x,after=y,state)
        @test T.numeric_obligations(f)==T.canonical_numeric_obligations(f)
    end
    state=(;slots=Dict("a"=>1,"b"=>2),features=Dict("command"=>3))
    reordered=(;slots=Dict("b"=>2,"a"=>1),features=Dict("command"=>3))
    record("missing-2",nothing,0,state)
    record("before",4,9,state)
    record("missing-1",4,nothing,state)
    record("after",4,5,reordered)
    record("duplicate",4,5,state)
    record("slot",4,6,(;slots=Dict("b"=>1,"a"=>2),state.features))
    record("command",4,6,(;state.slots,features=Dict("command"=>4)))
    record("value",5,9,state)
    @test T.numeric_obligations(f)==(;indistinguishable=[["after","before","duplicate"]],
        missing=["missing-2","missing-1"])
    record("before",4,5,state)
    @test isempty(T.numeric_obligations(f).indistinguishable)
    record("legacy",4,8,(;state.features,state.slots))
    @test only(T.numeric_obligations(f).indistinguishable)==["after","before","duplicate","legacy"]
    record("legacy",4,5,state)
    state.features["command"]=9
    @test T.numeric_obligations(f)==T.canonical_numeric_obligations(f)
    rng=MersenneTwister(417)
    for i in 1:96
        x=rand(rng,(nothing,0,1,2,3))
        y=rand(rng,(nothing,0,1,2,3))
        record(string(rand(rng,1:40)),x,y,(;slots=Dict("量"=>rand(rng,0:1)),features=Dict("类"=>rand(rng,0:1))))
    end
    f.rows["before"]=(;before=4,after=1,state=(;unsupported=0.5))
    @test_throws ErrorException T.numeric_obligations(f)
end

@testset "关系提议复用同幅观测的物理读数，行动和历史逐次计算" begin
    T=TddESCat
    meter=T.MeterBinding(T.MeterFace(T.Window(2,2,10,2),0x05,0x00,"initial"),0x02,false,"calibrated")
    frame=zeros(UInt8,20,20)
    frame[3:4,3:12].=0x05
    @test T.render_meter!(frame,meter,3)
    frame[16:17,3:5].=0x05
    groups=T.public_components(frame)
    meters=[meter]
    cache=T.RelationNumericInputs()
    read_scene()=T.relation_numeric_scene!(cache,frame,groups,meters)
    scene=read_scene()
    @test scene===read_scene()
    @test scene.observed==T.group_by_shape(groups)
    template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    language=Dict("shape"=>(;template))
    for domain in (T.CountDomain(),T.CountDomain(meters),T.CountDomain(T.MeterBinding[],true))
        for key in (template,T.ColorCell[(0,0,0x03)])
            fresh()=T.discrete_members(domain,key,frame,groups,meters)
            actual=T.discrete_members(domain,key,frame,groups,meters;observed=scene.observed)
            @test actual==fresh()
            isnothing(actual) && continue
            @test actual!==get(scene.observed,key,nothing)
            for family in (:count,:measurement), command in (1,6), history in ([2],[3])
                action=Dict("id"=>command,"x"=>2,"y"=>15)
                state(s)=T.bound_numeric_state(3,family,frame,groups,actual,action;
                    meters,history,language,relation_scene=s)
                @test state(scene)==state(nothing)
                @test state(scene).features!==state(scene).features
            end
        end
    end
    for change in (() -> (groups[1]=copy(groups[1])),() -> reverse!(groups),
                   () -> (groups[1][1]=(1,1,0x04)),() -> (frame[1,1]=0x03),() -> empty!(meters))
        previous=read_scene()
        change()
        updated=read_scene()
        @test updated!==previous
        @test updated===read_scene()
        @test updated.observed==T.group_by_shape(groups)
        @test updated.readings==T.meter_role_projection(frame,groups,meters).readings
    end
end

@testset "相同表达式仅复用排序文本，保留每次证据和稳定次序" begin
    T=TddESCat
    spellings=T.RelationNumericInputs().spellings
    makeimage(port,guard,id)=(;expression=(;code="f",ports=(port,),guard),reads=[id])
    images=[makeimage("a",(),1),makeimage("b",(),2),makeimage("a",(),3),
        makeimage("a",(("quoted \"word\"",1),),4),makeimage("“b”",(),5)]
    for original in (images,reverse(images))
        sorted=T.sort_numeric_images(original,nothing,spellings)
        @test sorted==T.sort_numeric_images(original)
        @test length(spellings)==4
        @test all(row->any(r->r.reads===row.reads,original),sorted)
    end
end

@testset "历史试验只共用同一帧的测量，当前端口和程序资格独立" begin
    T=TddESCat
    meter=T.MeterBinding(T.MeterFace(T.Window(2,2,10,2),0x05,0x00,"initial"),0x02,false,"calibrated")
    frame=zeros(UInt8,20,20)
    frame[3:4,3:12].=0x05
    @test T.render_meter!(frame,meter,3)
    frame[16:17,3:5].=0x05
    groups=T.public_components(frame)
    enclosure=T.enclosure_pairs(groups)
    template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    scene=T.RelationNumericInputs()
    trace=T.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
    function compare(reading,domain,key,action,history,meters)
        effect=T.EffectModel(:count,key,nothing,[1,reading],T.ColorCell[],false,
            nothing,domain,[(before=1,after=reading,event="a")])
        effect.numeric.role_language["other"]=(;template)
        T.advance_numeric!(effect.numeric,3)
        function run(inputs)
            T.result_model(effect,frame,groups,enclosure,action;meters,history,
                trial_consensus_only=true,numeric_cache=inputs)
        end
        actual=run(T.TrialNumericInputs(T.TrialProgramCache(),scene))
        expected=run(T.TrialProgramCache())
        @test isequal(actual,expected)
        if !isnothing(actual)
            @test actual.operand.members!==expected.operand.members
        end
    end
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        for domain in (T.CountDomain(),T.CountDomain([meter]),T.CountDomain(T.MeterBinding[],true)),
                reading in (0,2), key in (template,T.ColorCell[(0,0,0x03)]),
                x in (2,7), history in ([2],[3])
            compare(reading,domain,key,Dict("id"=>6,"x"=>x,"y"=>15),history,[meter])
        end
        @test trace.counters["trial_numeric_scene_builds"]==1
        @test trace.counters["trial_numeric_scene_reuses"]==47
        @test get(trace.counters,"relation_numeric_scene_builds",0)==0
        for change in (() -> reverse!(groups),() -> (frame[1,1]=0x02),
                       () -> (groups[1]=copy(groups[1])),() -> (groups[end][1]=(1,1,0x08)))
            last_scene=scene.scene
            change()
            compare(1,T.CountDomain(),template,Dict("id"=>1),[3],[meter])
            @test scene.scene!==last_scene
        end
        compare(1,T.CountDomain(),template,Dict("id"=>1),[3],T.MeterBinding[])
        @test trace.counters["trial_numeric_scene_builds"]==6
        @test isempty(scene.profiles) && isempty(scene.spellings)
    end
end
