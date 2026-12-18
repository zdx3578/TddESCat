using Test, TddESCat

@testset "受阻联合后继按用途结算，在新历史上只重入缺读" begin
    T=TddESCat
    action=Dict("id"=>1)
    reset=Dict("id"=>0)
    frame=zeros(UInt8,5,9)
    frame[2,2:6].=0x05
    frame[4,3]=0x03
    meter=T.MeterBinding(T.MeterFace(T.Window(1,1,5,1),0x05,0x00,"meter"),0x02,false,"scale")
    shape=T.shape_template(T.ColorCell[(2,3,3)])
    motion=T.EffectModel(:translation,shape,nothing,[1,0],T.ColorCell[],false)
    quantity=T.EffectModel(:measurement,T.ColorCell[],nothing,Int[],T.ColorCell[],false,meter)
    rule=T.JointMechanism("observed-e-training",1,[motion,quantity],String[],"e-training",
        [(2,3)],[(0,0)],UInt8[0],nothing,nothing)
    agenda=T.RelationAgenda()
    agenda.by_action[T.primitive_profile(1)]=["p"]
    agenda.producers["p"]=T.RelationProducer(rule,["effect"],Int[],Int[])
    function scene(a,frames)
        T.PublicObservation("g","s",frames,"NOT_FINISHED",0,1,a,[1,2],false)
    end
    groups(o)=T.public_components(last(o.frames))
    function submit(before,obs;history=Int[])
        batch=T.query_batch(before,obs,T.relation_context(obs),false)
        condition_view=(;models=Dict(),history,source=T.GuardQueryFrame(before,last(obs.frames)))
        decision=(;groups=groups(obs),ranked=[(;action)],query_batch=batch,condition_view)
        tasks=T.query_experiments!(agenda,obs,decision,[meter])
        row=only(values(batch.attempts))
        binding=only(row.bindings)
        @test binding.reason=="competing_measurement_successors"
        return (;tasks,batch,row,binding)
    end
    cases=NamedTuple[]
    function service(order,obs,after,ref)
        batch=order.batch
        selection=T.task_arbitration((;action,reason="coverage"),nothing,nothing,order.tasks,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false)
        frozen=T.freeze_query_batch(batch,selection)
        proposal=only(frozen.proposals)
        @test proposal.served
        candidate=only(p for p in selection.candidates if p.question==proposal.question)
        @test !candidate.control && candidate.reason=="probe_blocked_query"
        contract=(;candidate.question,action,candidate.reason,candidate.subject,source=:relation,queries=())
        event=Dict("action"=>action,"event_id"=>ref,"before_ref"=>batch.before,"completion"=>"confirmed","sequence"=>length(cases)+2)
        settle()=T.settle_query_batch!(agenda,frozen,[contract],obs,after,event,groups(obs),groups(after),
            T.receipt_query_boundary(obs,after),nothing)
        response=settle()
        @test response==settle()
        resolution=T.question_result(contract,Dict(),(query_feedback=response,);event=ref)
        convert_obs(o)=(;o.game_id,o.guid,o.available_actions,o.levels_completed,o.state,
            frame=[[collect(row) for row in eachrow(f)] for f in o.frames],action_input=o.action)
        arbitration=(;selection.choice,selection.baseline,selection.candidates,selection.round,
            selection.ready,selection.served,selection.history_continuations,selection.history_starts,selection.service_index)
        decision=(;before_ref=batch.before,action,unified_cognition_version=1,query_batch=frozen,
            task_arbitration=arbitration,question_contracts=[contract])
        check=(;event_ref=ref,action,public_relation_feedback=nothing,query_results=response.results)
        push!(cases,(;decision,check,event,prior=convert_obs(obs),response=convert_obs(after)))
        return (;outcome=only(only(response.results).outcomes),resolution)
    end
    before=scene(reset,[frame])
    order=submit("e1",before)
    @test length(order.binding.readers)==2 && length(order.binding.duties)==5
    @test length(order.tasks)==1 && all(t->t.status==:due,order.binding.duties)
    closed=copy(frame)
    closed[2,2:6].=0x02
    changed=copy(frame)
    changed[4,3]=0
    changed[4,4]=3
    unread=copy(changed)
    unread[2,4]=0x01
    new_history=scene(action,[unread,frame])
    first_try=service(order,before,new_history,"e2")
    @test first_try.resolution==(:pending,:partial)
    @test first_try.outcome.information && !first_try.outcome.complete
    @test first_try.outcome.remaining==[5]
    @test first(first_try.outcome.checks).verdict==:refuted
    @test isnothing(last(first_try.outcome.checks).value)
    @test last(first_try.outcome.checks).absent==[0]
    @test agenda.query_heads[order.row.id].pending_since=="e1"
    agenda.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda.query_heads))))
    asleep=submit("e2",before)
    @test isempty(asleep.tasks) && isempty(asleep.binding.readers)
    @test getproperty.(asleep.binding.duties,:status)==[:resolved,:resolved,:resolved,:resolved,:waiting]
    history=Int[]
    T.append_command_history!(history,(observation=before,),(observation=new_history,))
    wake=submit("e2",new_history;history)
    features(order)=last(only(order.binding.rejections).evidence.effects).contract["state"]["features"]
    @test !haskey(features(order),"previous-public-action")
    @test features(wake)["previous-public-action"]==1
    @test !haskey(features(submit("e2",new_history;history=[7])),"previous-public-action")
    @test !haskey(features(submit("e2",new_history;history=[2])),"previous-public-action")
    @test getproperty.(wake.binding.duties,:status)==[:resolved,:resolved,:resolved,:resolved,:due]
    @test length(wake.binding.readers)==1 && only(wake.tasks).obligation.reopened==[order.row.id]
    @test all(t->t.rechecked.event=="e2",wake.binding.duties[1:4])
    @test [t.rechecked.value for t in wake.binding.duties[1:4]]==getproperty.(first_try.outcome.checks[1:4],:value)
    @test "e2" in only(wake.tasks).reads
    saved=agenda.query_heads[order.row.id].effect_answers
    k=first(wake.binding.duties).key
    original=pop!(saved,k)
    @test first(submit("e2",new_history;history).binding.duties).status==:due
    saved[k]=merge(original,(value=true,))
    @test_throws ErrorException submit("e2",new_history;history)
    saved[k]=original
    paid=service(wake,new_history,scene(action,[closed,unread]),"e3")
    @test paid.resolution==(:resolved,:observed) && paid.outcome.complete
    @test getproperty.(paid.outcome.checks,:duty)==[5]
    @test only(paid.outcome.checks).value===false && only(paid.outcome.checks).failing==[0]
    @test only(paid.outcome.checks).absent==[1]
    @test isnothing(agenda.query_heads[order.row.id].pending_since)
    @test isempty(submit("e3",before).tasks)
    if haskey(ENV,"TDDE_EFFECT_CASES")
        initial=Dict("event_id"=>"e1","sequence"=>1,"action"=>reset,"before_ref"=>nothing,"completion"=>"confirmed")
        cases[1]=merge(first(cases),(;initial))
        write(ENV["TDDE_EFFECT_CASES"],T.JSON.json(cases))
    end
end
