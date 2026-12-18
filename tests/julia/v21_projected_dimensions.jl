using Test, TddESCat

@testset "从实测反例绑定两角色距离，按完整命令倒推而不猜未读值" begin
    T=TddESCat
    action=(2,-1,-1)
    other=(1,-1,-1)
    act=Dict("id"=>2)
    function scene(x;extra=false)
        f=zeros(UInt8,6,10)
        f[3:4,x+1:x+2].=7
        f[2:4,8].=3
        extra && (f[5:6,6:7].=7)
        return f
    end
    obs(x,id=1)=T.PublicObservation("dimension","one",[scene(x)],"NOT_FINISHED",0,2,Dict("id"=>id),[1,2],false)
    input(x)=T.ProjectedState(scene(x),[1,2],[2])
    memory=T.ProjectionMemory()
    function trial(event)
        function comparison(before,after)
            return Dict{String,Any}("public_roles"=>T.projected_roles(scene(before)).roles,"history"=>[1],
                "before"=>T.frame_key(scene(before)),"domain"=>"proven","complete"=>true,
                "source_actions"=>[1,2],"source_history_version"=>nothing,"source_shape"=>size(scene(before)),
                "successors"=>[T.observable_successor(scene(after),[1,2])])
        end
        note=Dict("operation"=>"test_control_abstraction","phase"=>"intervention","command"=>action,
            "question"=>"does the projected action distinguish the scenes?",
            "comparisons"=>[comparison(4,5),comparison(1,2)],"observable_successor_version"=>1)
        return T.observe_abstraction_trial!(memory,note,act,event,obs(4),obs(5,2),[1])
    end
    row=trial("source")
    @test row["verdicts"]==["compatible","counterexample"]
    d=T.role_distance_dimension(row)
    @test !isnothing(d) && d.frame==:scene && d.uses==(:experiment,:plan)
    @test T.evaluate_dimension(d,input(2))===false
    @test T.evaluate_dimension(d,input(3))===true
    @test isnothing(T.evaluate_dimension(d,T.ProjectedState(scene(1;extra=true),[1],[1])))
    @test T.evaluate_dimension(d,T.ProjectedState(scene(3;extra=true),[1],[1]))===true
    @test isnothing(T.evaluate_dimension(d,T.ProjectedState(zeros(UInt8,6,10),[1],[1])))
    @test isnothing(T.evaluate_dimension(d,input(2);use=:recall))
    @test T.restore_dimension(T.parse_json(T.JSON.json(T.dimension_material(d))))==d
    states=input.([1,2,3,5])
    labels=Dict(i=>Set(["state$i"]) for i in eachindex(states))
    enabled=Dict(i=>Set(i<=2 ? [action,other] : T.ConcreteAction[]) for i in eachindex(states))
    edge(target)=T.SuccessorScope(Set([target]),T.proven,true,Set(["move"]))
    effects=Dict((i,a)=>edge(i+1) for a in (action,other) for i in (1,2))
    model=T.PlanningModel(Set(eachindex(states)),enabled,effects,labels,Dict("move"=>"v1"))
    projection=T.GoalProjection(model,states,Dict(),Set([3,4]),NamedTuple[],1,0)
    roles=Dict("state$i"=>T.projected_roles(s.frame) for (i,s) in pairs(states))
    function read(n=1;invalid=Set{String}())
        empty!(projection.gaps)
        T.abstraction_queries(memory,obs(1),states;projection,role_maps=roles,before_ref="now",
            sequences=Dict("source"=>n,"now"=>1),invalid)
    end
    @test isempty(read(2).dimensions)
    @test isempty(read(1;invalid=Set(["source"])).dimensions)
    result=read()
    @test !isempty(result.dimensions)
    if !isempty(result.dimensions)
        entry=only(result.dimensions)
        @test entry.inverse.split==(1,2)
        @test entry.inverse.unread==[3,4]
        @test entry.command==action && entry.event=="source"
        @test !isnothing(entry.index) && result.queries[entry.index][2]===false
        @test only(g for g in projection.gaps if g.reason=="abstract_intervention_disagreement").action==action
        @test only(g for g in projection.gaps if g.reason=="query_disagreement").query.scene_dimension.witness.kind==:preimage
        model.versions["source"]=T.semantic_hash(row)
        goal_query=Dict(i=>i in projection.goals for i in model.states)
        view=T.planning_abstractions(model,[goal_query,result.queries...],projection.roots,projection.goals,
            o->roles[o].observation,result.reads)
        @test view.status==:qualified
        @test view.task_scope.query_scope[entry.index+1][2]===false
        @test "source" in view.reads && view.certificate.truth==T.proven
        solved=T.solve_policy(model,projection.roots,projection.goals;queries=result.queries,query_reads=result.reads,
            observation=o->roles[o].observation)
        @test T.finite_policy_certificate(model,solved.policy,projection.roots,projection.goals)
        @test solved.policy.action in (action,other)
        # Keep the original absolute query, projection, intervention budget
        # and ranking identical. The only difference is the induced predicate.
        goal=T.PublicPreparation("goal",0,[1,2],act,(kind=:observed_context,context="scene"),String[],nothing)
        decision=(ranked=[(action=Dict("id"=>id),reason="ordinary") for id in (1,2)],)
        function contrast(excluded)
            empty!(projection.gaps)
            learned=T.abstraction_queries(memory,obs(1),states;projection,role_maps=roles,before_ref="now",
                sequences=Dict("source"=>1,"now"=>1),excluded)
            T.solve_policy(model,projection.roots,projection.goals;queries=learned.queries,query_reads=learned.reads,
                observation=o->roles[o].observation,on_revision=w->T.record_projection_abstraction_gap!(projection,roles,w))
            return T.abstraction_experiment(projection,decision,goal;obs=obs(1,2),observable_successors=true)
        end
        legacy=contrast((T.semantic_hash(T.dimension_material(d)),))
        directed=contrast(())
        @test !isnothing(legacy) && !isnothing(directed)
        if !isnothing(legacy) && !isnothing(directed)
            @test T.action_key(legacy.item.action)==other && T.action_key(directed.item.action)==action
            @test !haskey(legacy.note,"scene_distinction") && haskey(directed.note,"scene_distinction")
            @test legacy.note["question"]!=directed.note["question"]
            # The production proposer can attach an additional forecast,
            # never a command or a qualification. Verify it against a fresh
            # receipt, and revoke only its own sources.
            k=T.OnlineKnowledge()
            k.projections=memory
            function receipt(i,x,id)
                event=Dict("event_id"=>"r$i","before_ref"=>"r$(i-1)")
                return (;event,observation=obs(x,id))
            end
            function record!(before,current)
                sample=T.motion_example(before,current)
                push!(k.trials,T.PublicTrial(sample,current.observation.action,T.observed_effects(before,current)))
            end
            samples=[receipt(i,x,i<=4 ? 1 : 2) for (i,x) in enumerate([3,2,1,0,1])]
            for i in 2:5
                record!(samples[i-1],samples[i])
            end
            sequences=Dict("r$i"=>i for i in 1:5)
            function proposal()
                live=merge(decision,(;family_before="r5",projected_effect_evidence=(;sequence_by_event=sequences)))
                T.abstraction_experiment(projection,live,goal;knowledge=k,obs=obs(1,2),observable_successors=true)
            end
            bound=proposal()
            @test haskey(bound.note,"scene_method") && bound.item==directed.item
            @test bound.note["scene_method"].method.operator==:translate
            @test bound.note["scene_method"].intercept==1
            @test issubset(keys(sequences),bound.note["event_reads"])
            @test isnothing(T.goal_control_use(k.dependencies,bound,obs(1)))
            push!(k.dependencies.invalid,"r2")
            @test !haskey(proposal().note,"scene_method")
            empty!(k.dependencies.invalid)
            sequences["r2"]=6
            @test !haskey(proposal().note,"scene_method")
            sequences["r2"]=2
            method=T.observe_abstraction_trial!(deepcopy(memory),bound.note,act,"r6",obs(1,2),obs(2,2),[2])
            @test method["scene_method"].status=="supported"
            @test method["scene_method"].answer==bound.note["scene_method"].answer
            resized=obs(2,2)
            resized.frames[1]=vcat(first(resized.frames),zeros(UInt8,1,10))
            changed=T.observe_abstraction_trial!(deepcopy(memory),bound.note,act,"r6",obs(1,2),resized,[2])
            @test changed["scene_method"]==(value=nothing,answer=nothing,status="unread")
            for (slope,offset) in ((1,3),(-1,4),(0,5)), lower in (true,false)
                pre=T.scene_method_preimage(slope,offset,2,lower)
                @test all(-8:8) do x
                    y=pre.kind=="constant" ? pre.value : (x<=pre.threshold)==pre.lower
                    y==((slope*x+offset<=2)==lower)
                end
            end
            feedback(x)=T.observe_abstraction_trial!(memory,directed.note,act,"outcome$x",obs(1,2),obs(x,2),[2])
            support,refutation=feedback(2),feedback(3)
            @test support["scene_query"].status=="supported"
            @test refutation["scene_query"].status=="refuted"
            if haskey(ENV,"TD_TEST_SCENE_CHOICE")
                records=Dict{String,Any}()
                for (i,entry) in enumerate([samples;receipt(6,2,2)])
                    raw=entry.observation
                    event=merge(entry.event,Dict("sequence"=>i,"action"=>raw.action))
                    response=(;raw.game_id,raw.guid,raw.levels_completed,raw.state,raw.available_actions,
                        raw.full_reset,frame=[collect(eachrow(last(raw.frames)))])
                    records[event["event_id"]]=(;event,response)
                end
                T.atomic_json(ENV["TD_TEST_SCENE_CHOICE"],(;source=row,legacy=legacy.note,directed=directed.note,
                    records,frozen=bound.note,method,support,refutation,frames=[collect(eachrow(scene(x))) for x in (1,2,3)]))
            end
        end
    end
end
