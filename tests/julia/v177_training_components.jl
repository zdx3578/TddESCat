using Test
using TddESCat
const TC = TddESCat

@testset "Shared four-connected components during public effect training" begin
    action = Dict("id"=>2)
    function transition(ref,live,rival,color;move=true)
        function paint!(frame,position,pigment)
            x,y = position
            frame[y+1:y+2,x+1:x+2] .= pigment
        end
        frame = zeros(UInt8,32,32)
        for (position,selected) in ((live,true),(rival,false))
            isnothing(position) && continue
            x,y = position
            frame[y,x+1] = selected ? 8 : 9
            frame[y+1,x] = selected ? 10 : 11
            paint!(frame,position,color)
        end
        after = copy(frame)
        if move
            paint!(after,live,0)
            paint!(after,live .+ (3,0),color)
        end
        function entry(id,pixels,command,predecessor)
            observation = TC.PublicObservation("fixture","roles",[pixels],"NOT_FINISHED",0,2,
                command,[2,4],false)
            event = Dict{String,Any}("event_id"=>id,"before_ref"=>predecessor,
                "completion"=>"confirmed","frame_count"=>1)
            return (;observation,event)
        end
        previous = entry(ref * "-pre",frame,Dict("id"=>4),"")
        next = entry(ref,after,action,previous.event["event_id"])
        effects = TC.observed_effects(previous,next)
        trial = TC.PublicTrial(TC.motion_example(previous,next;history=[4]),action,effects)
        return (;previous,next,effects,trial,frame)
    end

    seed = transition("source",(3,3),nothing,4)
    first_example = transition("a",(5,6),(17,18),4)
    second_example = transition("b",(16,18),(5,6),7)
    rule = TC.observed_joint_model(seed.effects,seed.frame,last(seed.next.observation.frames))
    rows = [seed.trial,first_example.trial,second_example.trial]
    limits = (context_radii=(1,2),allow_full_frame=false,history_lengths=(1,))

    fresh(trial) = TC.PublicTrial(trial.sample,copy(trial.action),trial.effects)
    @testset "只共享本帧的有序候选，不共享可变规则模板或判定" begin
        r=TC.trial_component_reader()
        trial=seed.trial
        frame=trial.sample.before
        a=TC.evaluate_joint_trial(rule,fresh(trial);frame_components=r)
        b=TC.evaluate_joint_trial(deepcopy(rule),fresh(trial);frame_components=r)
        @test a.verdict==b.verdict==TC.proven
        @test length(r.role_postings)==2 && r.role_requests==4
        x=TC.trial_role_index(r,frame)
        y=TC.trial_role_index(r,frame)
        @test x.signatures===y.signatures && x.grids!==y.grids
        @test x.signatures!==TC.trial_role_index(r,copy(frame)).signatures
        @test x.signatures!==TC.trial_role_index(r,trial.sample.after).signatures
        @test isempty(TC.trial_component_reader().role_postings)
        @test isnothing(TC.trial_role_index(nothing,frame))
        parts=TC.trial_measurements(frame,r)
        for group in parts.groups
            key=TC.support_signature(group,:grid,nothing)
            @test TC.matching_supports(x,parts.groups,:grid,key)==
                TC.matching_supports(nothing,parts.groups,:grid,key)
        end
        altered=deepcopy(rule)
        pop!(first(altered.effects).template)
        @test isnothing(TC.evaluate_joint_trial(altered,fresh(trial);frame_components=r))==
            isnothing(TC.evaluate_joint_trial(altered,fresh(trial)))
    end
    function guard_snapshot(model)
        condition = model.condition
        role = TC.role_boundary_condition(condition)
        return (;version=TC.active_id(model),atoms=TC.predicate_record.(condition.atoms),
            condition.support,condition.excluded,condition.unresolved,condition.complete,condition.feasible,
            branch_reads=TC.guard_branch_reads(condition),role_reads=isnothing(role) ? String[] : role.reads,
            model.counterexamples,model.unknown)
    end

    @testset "Batch readers preserve effects, roles, guard reads, and component ownership" begin
        binding_read(binding) = isnothing(binding) ? nothing : TC.relation_binding_identity(binding)
        function snapshot(frame_components)
            trials = fresh.(rows)
            assessments = map(trials) do trial
                assessed = TC.evaluate_joint_trial(rule,trial;frame_components)
                isnothing(assessed) && return nothing
                roles = [(;support=binding_read(r.binding),relation=binding_read(r.relation_binding),r.delta)
                    for r in assessed.roles]
                return (;assessed.verdict,roles,assessed.meter_scope)
            end
            contrasts = [TC.role_contrasts(rule,trial;frame_components) for trial in trials]
            role = TC.fit_role_boundary(rule,trials;frame_components)
            boundary = isnothing(role) ? nothing :
                (;predicate=TC.predicate_record(role.predicate),reads=role.predicate.reads,role.support)
            model = TC.fit_joint_condition(rule,trials,limits;
                frame_components=something(frame_components,TC.color_components))
            return (;assessments,contrasts,boundary,guard=guard_snapshot(model))
        end

        reader = TC.trial_component_reader()
        direct,shared = snapshot(nothing),snapshot(reader)
        @test direct == shared
        @test first(shared.assessments).verdict == TC.proven
        @test all(!isempty(item.roles) for item in shared.assessments if !isnothing(item))
        @test any(!isempty,shared.contrasts)
        @test Set(shared.boundary.reads) == Set(["a-pre","a","b-pre","b"])
        @test Set(shared.boundary.support) == Set(["a","b"])

        stationary = transition("stationary",(3,3),nothing,4;move=false)
        direct_verdict = TC.evaluate_joint_trial(rule,fresh(stationary.trial)).verdict
        shared_verdict = TC.evaluate_joint_trial(rule,fresh(stationary.trial);frame_components=reader).verdict
        @test direct_verdict == shared_verdict == TC.disproven

        frame = first_example.frame
        raw = reader(frame)
        @test reader(frame) === raw
        same_pixels = reader(copy(frame))
        @test same_pixels == raw && same_pixels.owner !== raw.owner
        @test reader(second_example.frame) == TC.color_components(second_example.frame)
        @test reader(second_example.frame).groups != raw.groups

        first_role = TC.point_component(raw.groups,(5,6))
        second_role = TC.point_component(raw.groups,(17,18))
        composite = sort!([first_role;second_role])
        @test TC.support_features(frame,composite).composite
        owned = TC.trial_public_components(frame,reader)
        @test owned == TC.public_components(frame)
        reverse!(owned)
        push!(owned,composite)
        empty!(first(owned))
        @test reader(frame) == TC.color_components(frame)
    end

    @testset "Training geometry is valid only for the exact receipt predecessor" begin
        before,after = seed.previous.observation,seed.next.observation
        function archive(receipt,observation)
            knowledge = TC.OnlineKnowledge()
            knowledge.trial_scope = TC.trial_domain(observation)
            knowledge.receipt = receipt
            push!(knowledge.rules,rule)
            TC.update_trial_archive!(knowledge,fresh(seed.trial),observation,after,limits,();
                frozen=false,new_scene=false)
            return guard_snapshot(only(knowledge.active))
        end

        from_scratch = archive(nothing,before)
        exact_receipt = TC.receipt_regions(seed.previous)
        @test archive(exact_receipt,before) == from_scratch
        @test from_scratch.support == [seed.trial.sample.event_id]

        other_frame = zeros(UInt8,size(seed.frame))
        function foreign_receipt(event)
            return TC.ReceiptRegions(event,[TC.frame_regions(other_frame)],
                Union{Nothing,Int}[nothing],Union{Nothing,NamedTuple}[nothing])
        end
        @test archive(foreign_receipt("unrelated-predecessor"),before) == from_scratch
        other_observation = TC.PublicObservation("fixture","roles",[other_frame],"NOT_FINISHED",0,2,
            Dict("id"=>4),[2,4],false)
        @test archive(foreign_receipt(seed.trial.sample.before_id),other_observation) == from_scratch
    end
end

@testset "Frozen clicks share only physical profiles across scope tests" begin
    frame=zeros(UInt8,8,12)
    frame[2:4,2:4].=3
    frame[2:4,7:9].=3
    frame[6:8,7:9].=5
    scope=TC.ClickBinding(TC.point_component(TC.public_components(frame),(2,2)),(2,2),false)
    reader=TC.trial_component_reader()
    trial(a,p)=(sample=(before=a,),action=Dict("id"=>6,"x"=>p[1],"y"=>p[2]))
    for p in ((2,2),(7,2),(6,2),(7,6),(0,0),(-1,0),(12,1))
        row=trial(frame,p)
        expected=TC.trial_click_matches(nothing,scope,row)
        @test expected==(p in ((2,2),(7,2)))
        @test TC.trial_click_matches(reader,scope,row)==expected
        @test TC.trial_click_matches(reader,scope,row)==expected
    end
    @test reader.click_requests==20
    @test sum(length,values(reader.clicks))==6
    @test !TC.trial_click_matches(reader,nothing,trial(frame,(7,2)))
    @test TC.trial_click_matches(reader,scope,trial(copy(frame),(7,2)))
    @test sum(length,values(reader.clicks))==7
    changed=copy(frame)
    changed[3,8]=4
    @test !TC.trial_click_matches(reader,scope,trial(changed,(7,2)))
    @test TC.trial_click_matches(reader,scope,trial(frame,(7,2)))
    @test isempty(TC.trial_component_reader().clicks)
end

@testset "历史点击仅复用物理格点，逐次重绑实际点和角色" begin
    frame=zeros(UInt8,10,14)
    frame[2:5,2:5].=3
    frame[2:5,8:11].=3
    groups=TC.public_components(frame)
    trained=copy(TC.point_component(groups,(1,1)))
    scope=TC.ClickBinding(trained,(1,1),false)
    rule=(;click=scope,action_id=6,effects=[(;family=:count)])
    reader=TC.trial_component_reader()
    function verify(point)
        action=Dict("id"=>6,"x"=>point[1],"y"=>point[2])
        actual,expected=TC.trial_click_inputs(reader,rule,groups,action)
        @test actual==TC.role_at_click(groups,point)
        if isnothing(actual.support)
            @test isnothing(expected)
        else
            @test expected==TC.click_role_signature(TC.click_support_signature(trained),scope.point)
            @test actual.support===TC.point_component(groups,point)
            @test expected.support===trained
        end
        @test TC.trial_click_inputs(nothing,rule,groups,action)==(nothing,nothing)
    end
    for point in ((1,1),(2,1),(7,1),(8,2),(0,0),(-1,1),(14,1))
        verify(point)
    end
    @test (reader.support_requests,reader.support_builds)==(10,4)
    trained[1]=(1,1,UInt8(6))
    verify((1,1))
    @test reader.support_builds==5
    actual=TC.point_component(groups,(1,1))
    actual[end]=(4,4,UInt8(9))
    verify((1,1))
    @test reader.support_builds==6
    for fields in ((;action_id=2),(;click=nothing),(;effects=[(;family=:selection)]))
        @test TC.trial_click_inputs(reader,merge(rule,fields),groups,Dict("id"=>6))==(nothing,nothing)
    end
    @test isempty(TC.trial_component_reader().supports)
end

@testset "历史点击先检查实际所属位置，显式干预仍优先" begin
    T=TddESCat
    frame=zeros(UInt8,12,14)
    frame[2:4,2:4].=0x03
    frame[2:4,8:10].=0x03
    frame[8:9,8:11].=0x05
    groups=T.public_components(frame)
    support=copy(T.point_component(groups,(1,1)))
    scope=T.ClickBinding(support,(1,1),false)
    readings=[(before=2,after=2,event=e) for e in ("original","seen")]
    effect=T.EffectModel(:count,T.shape_template(support),nothing,[2,2],T.ColorCell[],false,
        nothing,T.CountDomain(),readings)
    rule=T.JointMechanism("count",6,[effect],String[],"original",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing,scope)
    reader=T.trial_component_reader()
    for x in -1:size(frame,2), y in -1:size(frame,1)
        action=Dict("id"=>6,"x"=>x,"y"=>y)
        direct=T.trial_click_inputs(reader,rule,nothing,action;frame)
        @test direct==T.trial_click_inputs(reader,rule,groups,action)
    end
    function observation(id,x,y)
        row=T.MotionExample(id,"before-"*id,6,frame,copy(frame),Int[])
        T.PublicTrial(row,Dict("id"=>6,"x"=>x,"y"=>y))
    end
    rows=[observation("original",1,1),observation("seen",7,1)]
    trace=T.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace,T.NUMERIC_GUARD_COVER=>false) do
        @test T.refine_measurement_scope(rule,rows;frame_components=reader)===rule
        @test reader.click_requests==0
        @test trace.counters["trial_scope_unchanged"]==2
        pending=observation("outside",7,7)
        @test T.refine_measurement_scope(rule,[rows;pending];frame_components=reader)===rule
        @test reader.click_requests==2
        for (x,y) in ((7,7),(-1,1),(14,2),(1,12),(0,0))
            trial=observation("different",x,y)
            @test isnothing(T.evaluate_joint_trial(rule,trial;frame_components=reader))
            @test isempty(trial.cache_inputs) && isempty(trial.assessments)
            @test isnothing(T.evaluate_joint_trial(rule,observation("different",x,y)))
        end
        @test trace.counters["trial_click_outside"]==5
        @test isempty(reader.measured) && isempty(reader.scenes)
        label=T.JointTrialAssessment(T.disproven,NamedTuple[],nothing)
        T.record_trial_assessment!(pending,rule,label)
        @test T.evaluate_joint_trial(rule,pending;frame_components=reader)===label
        @test trace.counters["trial_click_outside"]==5
        # A previous derived reading cannot veto a later rejection. Restore
        # the original click and verify the rule is eligible for a fresh fit.
        change=observation("changing",1,1)
        T.evaluate_joint_trial(rule,change;frame_components=reader)
        @test haskey(change.cache_inputs,rule)
        change.action["x"]=-1
        @test isnothing(T.evaluate_joint_trial(rule,change;frame_components=reader))
        @test isempty(change.cache_inputs) && isempty(change.assessments)
        change.action["x"]=1
        T.evaluate_joint_trial(rule,change;frame_components=reader)
        @test haskey(change.cache_inputs,rule)
        @test trace.counters["trial_click_outside"]==6
    end
end
