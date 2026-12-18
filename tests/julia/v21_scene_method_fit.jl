using Test, TddESCat

@testset "前两步选择场景方法，第三步只验证，重绑不带源参数" begin
    T=TddESCat
    role(ink)=T.semantic_hash([(0,0,ink)])
    left,right=sort(UInt8[3,7];by=role)
    function scene(x,y;other=nothing)
        frame=zeros(UInt8,12,16)
        frame[11,14]=9
        isnothing(x) || (frame[y+1,x+1]=left)
        isnothing(other) || (frame[9,other+1]=right)
        return frame
    end
    function receipt(i,frame)
        action=Dict("id"=>i==0 ? 0 : i<=3 ? 1 : 2)
        event=Dict("event_id"=>"v$i","before_ref"=>i==0 ? nothing : "v$(i-1)","action"=>action,"sequence"=>i+1)
        observation=T.PublicObservation("scene","session",[frame],"NOT_FINISHED",0,2,action,[1,2],false)
        return (;event,observation)
    end
    function samples(rows)
        [T.scene_method_sample(T.motion_example(a,b),b.observation.action,T.receipt_pattern(a,b))
            for (a,b) in zip(rows,Iterators.drop(rows,1))]
    end
    function source(xs,ys;other=fill(nothing,4))
        return samples([receipt(i-1,scene(xs[i],ys[i];other=other[i])) for i in 1:4])
    end
    # The first displacement (2,1) followed by (1,1) rules out x only.
    rows=[receipt(i-1,scene(x,y)) for (i,(x,y)) in enumerate(((1,1),(3,2),(4,3),(5,4),(8,4),(11,4)))]
    steps=samples(rows)
    prefix=steps[1:3]
    fit=T.discover_scene_method(prefix)
    @test fit.method.version==2 && fit.method.operator==:translate && fit.method.use==:experiment
    @test fit.calibration.code["axis"]==2 && fit.calibration.intercept==1
    @test fit.calibration.code["reference"]==role(9)
    @test fit.heldout==(input=-7,answer=-6)
    @test isnothing(T.discover_scene_method(prefix[1:2]))
    @test T.discover_scene_method(source([1,3,4,5],[1,2,1,2])).method.operator==:reflect
    @test T.discover_scene_method(source([1,3,4,5],[1,2,2,2])).method.operator==:constant
    @test isnothing(T.discover_scene_method(source([1,3,4,5],[1,3,4,5])))
    # A later role is available when the first cannot fit, including a
    # missing second read. Once fitted, neither v1 nor v2 can be rescued.
    other=[2,4,6,8]
    for xs in ([1,3,4,5],[1,3,nothing,5])
        learned=T.discover_scene_method(source(xs,fill(1,4);other))
        @test learned.method.version==2 && learned.calibration.code["subject"]==role(right)
        @test learned.calibration.intercept==2 && learned.calibration.code["axis"]==1
    end
    @test T.discover_scene_method(source(1:4,1:4;other)).method.version==1
    @test isnothing(T.discover_scene_method(source([1,2,3,5],1:4;other)))
    @test isnothing(T.discover_scene_method(source([1,3,4,5],[1,2,3,5];other)))
    @test isnothing(T.discover_scene_method(source([1,3,4,nothing],1:4;other)))
    local_run=steps[4:4]
    bound=T.transfer_scene_method(prefix,local_run)
    @test bound.method==fit.method && bound.definition.program["axis"]==1 && bound.intercept==3
    @test bound.expected==-2 && bound.definition.program["threshold"]==-7
    @test T.scene_method_feedback(bound,rows[5].observation,last(rows).observation,true).status=="supported"
    for enlarged in (vcat(scene(11,4),zeros(UInt8,1,16)),hcat(scene(10,4),zeros(UInt8,12,1)))
        changed=receipt(5,enlarged)
        @test T.scene_method_feedback(bound,rows[5].observation,changed.observation,true)==
            (value=nothing,answer=nothing,status="unread")
        @test isnothing(only(samples([rows[5],changed])))
        push!(changed.observation.frames,scene(11,4))
        @test T.scene_method_feedback(bound,rows[5].observation,changed.observation,true).status=="unread"
        @test isnothing(only(samples([rows[5],changed])))
    end
    @test isnothing(T.rebind_scene_method(Base.structdiff(fit.method,(version=nothing,)),local_run))
    @test isnothing(T.rebind_scene_method(merge(fit.method,(version=true,)),local_run))
    @test isnothing(T.rebind_scene_method(merge(fit.method,(version=3,)),local_run))
    @test isnothing(T.rebind_scene_method(merge(fit.method,(use=:control,)),local_run))
    @test isnothing(T.rebind_scene_method(merge(fit.method,(axis=2,)),local_run))
    @test isnothing(T.transfer_scene_method(prefix,local_run;invalid=["v2"]))
    # Local y would work, but local x is already fixed by the first target step.
    bad=samples([rows[4],receipt(4,scene(8,5)),receipt(5,scene(10,6))])
    @test isnothing(T.rebind_scene_method(fit.method,bad))

    knowledge=T.OnlineKnowledge()
    for i in 2:5
        a,b=rows[i-1],rows[i]
        push!(knowledge.trials,T.PublicTrial(T.motion_example(a,b),b.observation.action,T.observed_effects(a,b)))
    end
    sequences=Dict("v$i"=>i+1 for i in 0:4)
    decision=(family_before="v4",projected_effect_evidence=(;sequence_by_event=sequences))
    note=Dict{String,Any}("operation"=>"test_control_abstraction","phase"=>"intervention",
        "observable_successor_version"=>1,"command"=>(2,-1,-1),"event_reads"=>String[],"status"=>"experimental")
    T.attach_scene_method!(note,knowledge,decision,rows[5].observation)
    @test note["scene_method"]==bound && Set(note["event_reads"])==Set(keys(sequences))
    @test isnothing(T.goal_control_use(knowledge.dependencies,(;note),rows[5].observation))
    if haskey(ENV,"TD_TEST_SCENE_FALLBACK")
        records=Dict{String,Any}()
        for (;event,observation) in rows
            o=observation
            response=(;o.game_id,o.guid,o.levels_completed,o.state,o.available_actions,o.full_reset,
                frame=[collect(eachrow(last(o.frames)))])
            records[event["event_id"]]=(;event,response)
        end
        T.atomic_json(ENV["TD_TEST_SCENE_FALLBACK"],(;note,records))
    end
end
