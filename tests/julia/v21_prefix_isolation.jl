using Test, TddESCat

@testset "第七指令独立服务且不能参与连续前缀对照" begin
    T=TddESCat
    menu=[1,4,5,6,7]
    action(id)=Dict("id"=>id)
    schedule=T.ExperimentSchedule()
    record(history,id,event;cell=nothing)=T.record_experiment_prefix!(schedule,0,menu,history,action(id),event;cell)
    mixed(history;cell=nothing)=T.mixed_prefix_experiments(schedule,0,menu,history;cell)
    record([0],5,"empty-after-reset")
    record([0,6,7],5,"invalid-history")
    record([0,6],7,"invalid-baseline")
    @test isempty(schedule.prefixes)
    record([0,6],5,"ordinary")
    @test [p.action["id"] for p in mixed([0,6])]==[1,4]
    @test isempty(mixed([0,6,7]))
    offers=T.scheduled_experiments(schedule,[(;action=action(5))],menu,"before";history=[0,6],level=0)
    @test [p.action["id"] for p in offers]==[1,4,5]
    @test all(p->!hasproperty(p,:obligation) || p.obligation.baseline==action(5),offers)
    isolated=only(T.scheduled_experiments(schedule,[(;action=action(7))],menu,"before";history=[0,6],level=0))
    @test isolated.action==action(7) && !hasproperty(isolated,:obligation)
    @test isnothing(T.experiment_prefix_key(0,menu,[0]))
    @test T.experiment_prefix_key(0,menu,[0,4])==T.experiment_prefix_key(0,menu,[4])
    @test T.experiment_prefix_key(0,menu,[6,7,4])==T.experiment_prefix_key(0,menu,[1,7,4])
    @test T.experiment_prefix_key(0,menu,[6,7,4])!=T.experiment_prefix_key(0,menu,[6,4])
    @test T.experiment_prefix_key(0,menu,[6,7,4,5])==T.experiment_prefix_key(0,menu,[4,5])
    # A typed history may be wider than the default suffix.
    cell=(;definition="typed",qualification=:observed_public_prefix,value=((7,-1,-1),(1,-1,-1),(4,-1,-1)))
    @test isnothing(T.experiment_prefix_key(0,menu,[6,7,1,4],cell))
    @test isnothing(T.experiment_prefix_key(0,menu,[1,2,4],merge(cell,(;qualification=:unknown_update))))
    valid=merge(cell,(;value=(((4,-1,-1),"receipt"),)))
    record([0,7,4],5,"typed-baseline";cell=valid)
    typed=first(mixed([0,7,4];cell=valid))
    @test isnothing(T.check_prefix_duty(typed.obligation,typed.action))
    for entry in ((7,-1,-1),((7,-1,-1),"receipt"))
        @test_throws ErrorException T.check_prefix_duty(merge(typed.obligation,(;prefix=("typed",(entry,)))),typed.action)
    end
    mktempdir() do path
        store=T.RunStore(path)
        served=(id,ref,prev)->Dict("action"=>action(id),"event_id"=>ref,"before_ref"=>prev)
        T.record_experiment_service!(schedule,store,isolated,served(7,"a","before"))
        @test schedule.queue[schedule.cursor-1]==(7,-1,-1)
        result=T.read_json(T.store_path(store,"experiments","service-a.json"))
        @test isnothing(result["prefix_obligation"]) && result["action"]==action(7)
        # Two independent occurrences of one new input after the barrier
        # allow the prefix [4], without reusing the earlier [7,4].
        function emit(id,ref,previous;level=0)
            response=(;game_id="game",guid="episode",frame=[[[2,0],[0,0]]],state="NOT_FINISHED",
                levels_completed=level,win_levels=2,available_actions=menu,action_input=(;id))
            blob=T.write_blob(store,T.JSON.json(Vector{UInt8},response))
            event=merge(served(id,ref,previous),Dict("completion"=>"confirmed","response_blob"=>blob,
                "version_refs"=>Dict("game"=>"game"),"intervention_group"=>"episode"))
            T.atomic_json(T.store_path(store,"events",ref*".json"),event)
            return T.experiment_entry(store,event)
        end
        emit(7,"a","before")
        emit(4,"b","a")
        emit(5,"c","b")
        emit(7,"d","c")
        latest=emit(4,"e","d")
        reply=emit(1,"f","e")
        emit(4,"change","f";level=1)
        emit(5,"next","change";level=1)
        emit(0,"reset","next")
        emit(4,"restart","reset")
        @test isempty(T.primitive_experiment_history(store,"change").reads)
        @test T.primitive_experiment_history(store,"next").reads==["next"]
        @test T.primitive_experiment_history(store,"restart").reads==["restart"]
        @test T.primitive_experiment_history(store,"d")==(;value=(),reads=String[])
        @test T.primitive_experiment_history(store,"e")==(;value=(4,),reads=["e"])
        @test_throws ErrorException T.check_prefix_sources(store,"e",["c","e"])
        @test_throws ErrorException T.check_prefix_sources(store,"e",["d","e"])
        @test_throws ErrorException T.check_prefix_sources(store,"d",String[])
        record([0,7,4],5,"c")
        offer=first(mixed([0,7,4,5,7,4]))
        @test offer.obligation.prefix==(4,) && offer.action==action(1)
        experiment(p)=merge(p,(;duties=[(;proposal=p,question="pair")]))
        freeze(p)=T.freeze_prefix_responses(store,nothing,experiment(p),p,latest.observation,"e")
        query=freeze(offer)["pair"]
        @test query.prefix_history_version==2 && query.current_history==["e"] && query.baseline_history==["b"]
        @test Set(query.reads)==Set(["b","c","e"])
        pattern=T.receipt_pattern(latest,reply)
        readback(q)=T.prefix_response_readings(store,[(;public_query=q,action=offer.action,question="pair")],pattern)
        @test readback(query)["pair"].same_public_input
        @test_throws ErrorException readback(merge(query,(;current_history=["d","e"])))
        for change in ((;prefix=(0,4)),(;prefix=(7,4)),(;baseline=action(7)),(;prefix_history_version=1))
            bad=merge(offer,(;obligation=merge(offer.obligation,change)))
            @test_throws ErrorException freeze(bad)
            @test_throws ErrorException T.record_experiment_service!(schedule,store,experiment(bad),reply.event)
        end
        @test !isfile(T.store_path(store,"experiments","service-f.json"))
        T.record_experiment_service!(schedule,store,experiment(offer),reply.event)
        settled=T.read_json(T.store_path(store,"experiments","service-f.json"))
        @test only(settled["questions"])["obligation"]["prefix"]==[4]
    end
end

if haskey(ENV,"TDDE_AR25_PREFIX")
    @testset "从旧 AR25 原件复算 c52 的两段越界前缀" begin
        T=TddESCat
        store=T.RunStore(ENV["TDDE_AR25_PREFIX"])
        id(n)="e-ff3dd39b6eace367-"*T.command_id(n)
        read_event=ref->T.experiment_event(store,ref)
        @test read_event(id(52))["action"]["id"]==1 && read_event(id(24))["action"]["id"]==5
        for n in (23,51)
            legacy=T.receipt_action_history(read_event,id(n),2)
            current=T.primitive_experiment_history(store,id(n))
            @test legacy.value==(6,7) && current.value==() && isempty(current.reads)
            @test_throws ErrorException T.check_prefix_sources(store,id(n),legacy.reads)
            println("AR25 ",id(n)," legacy=",legacy," current=",current)
        end
    end
end

@testset "第七指令仅保留发前覆盖，端点重释不会丢失此前的普通命令" begin
    T=TddESCat
    @test T.OnlineDriver.ENDPOINT_HISTORY_VERSION===T.ENDPOINT_HISTORY_VERSION===1
    function scene(n,id,x)
        frame=zeros(UInt8,8,10)
        frame[3:4,3:x].=3
        action=Dict("id"=>id)
        observation=T.PublicObservation("game","episode",[frame],"NOT_FINISHED",0,1,action,[1,3,7],false)
        event=Dict("sequence"=>n+1,"event_id"=>"e$n","before_ref"=>n==0 ? nothing : "e$(n-1)",
            "response_blob"=>"r$n","completion"=>"confirmed","action"=>action,"command_ref"=>T.command_id(n+1))
        return (;event,observation)
    end
    agenda=T.RelationAgenda()
    frontier=T.PublicFrontier()
    before=scene(0,0,4)
    for (n,(id,x)) in enumerate(((1,4),(7,5),(3,4),(1,4),(7,6)))
        after=scene(n,id,x)
        effects=T.observed_effects(before,after)
        feedback=T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing)
        if id==7
            @test isnothing(feedback.prior) && feedback.coverage_prior=="e$(n-1)"
            rows=[c.condition.rows["e$n"] for c in values(agenda.transitions.candidates)
                if !isnothing(c.condition.rows) && haskey(c.condition.rows,"e$n")]
            @test !isempty(rows) && all(r->r.observation.history==T.EMPTY_ENDPOINT_HISTORY,rows)
            @test any(r->r.outcome.truth==:supported,rows)
            @test all(t->first(t.atom) ∉ ("public_action_suffix","public_receipt_suffix"),T.transition_condition_pool(rows))
            @test agenda.transitions.support_observations[((0,7,"7"),0)]["e$n"].condition_before.history==T.EMPTY_ENDPOINT_HISTORY
        end
        refined=T.frontier_observe!(frontier,agenda;dynamic_interpretations=true,minimal_history=true,project_history=true)
        if n==5
            @test refined.status=="refined" && refined.evidence==["e2","e5"]
            @test isempty(T.reinterpret_endpoint_history!(agenda,refined))
            restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
            @test isempty(T.reinterpret_endpoint_history!(restored,refined))
        end
        before=after
    end
end

@testset "共同原点缓存不会把普通后缀借给第七指令" begin
    T=TddESCat
    frame=zeros(UInt8,8,10)
    frame[3:4,3:4].=3
    obs=T.PublicObservation("game","episode",[frame],"NOT_FINISHED",0,1,Dict("id"=>1),[1,7],false)
    view=T.EndpointView(frame,T.public_components(frame))
    memory=T.TransitionMemory()
    rule=T.EdgeDisplacement(0x03,3,(2,2,0,3),1)
    prior=(actions=(1,),reads=("before",),receipt_keys=(((1,-1,-1),"image"),))
    # Exercise an existing conditional model at the cache boundary. A live
    # isolated command must not be inferred from the ordinary command's view.
    for id in (1,7)
        key="key$id"
        c=T.TransitionCandidate(rule,T.TransitionCondition(),0,key,["source"],
            Dict(),Dict(),Dict(),Set(),true,Set(),false)
        memory.candidates[key]=c
        T.index_transition!(memory,(0,id,string(id)),key)
        for (n,positive) in enumerate((true,true,false))
            img=copy(frame)
            n==2 && (img[7,8]=4)
            scene=T.EndpointView(img,T.public_components(img))
            history=(actions=(positive ? 1 : 3,),reads=("b$n",))
            snapshot=T.transition_condition_observation(scene,(0,0),history)
            status=positive ? :established : :refuted
            result=T.condition_outcome(status,[(observable=true,raw_effect=positive)])
            T.observe_condition!(c.condition,snapshot,result,T.frame_key(img),("b$n","r$n"),key,key,0)
        end
        for _ in 1:8
            T.advance_transition_condition!(c.condition,100).complete && break
        end
    end
    for order in ((1,7),(7,1))
        cache=Dict{T.Pixel,NamedTuple}()
        for id in order
            trials=T.transition_trials(memory,obs,Dict("id"=>id),view,T.relation_context(obs);
                history=prior,condition_views=cache)
            inferred=any(t->t.scope==:inferred_context && hasproperty(t,:condition_proof),trials)
            @test inferred==(id==1)
            @test id!=7 || all(t->!t.supported_here,trials)
        end
        @test cache[(0,0)].history==prior
    end
end
