using Test, TddESCat

@testset "受阻命令只借用同一终帧端口的独立竞争预测" begin
    T=TddESCat
    action=Dict("id"=>1)
    other=Dict("id"=>2)
    scene(a)=T.PublicObservation("g","s",[UInt8[4 4 0]],"NOT_FINISHED",0,1,a,[1,2],false)
    obs=scene(action)
    context=T.relation_context(obs)
    groups=T.public_components(last(obs.frames))
    agenda=T.RelationAgenda()
    service=T.ServiceRound()
    make(before;transfer=false)=(;groups,ranked=[(;action)],query_batch=T.query_batch(before,obs,context,transfer))
    function offer(;variable=T.edge_variable((0,0,1,0),4,3,-1),values=(0,2),before="e2",
                   source="e1",transfer=nothing,ready=true,act=action)
        models=[(;definition="d$i",version="v$i",value) for (i,value) in enumerate(values)]
        obligation=(;endpoint_variable=variable,predicate=:distinguish,models,context)
        predictions=[(;query_ref="q$i-"*before,m...) for (i,m) in enumerate(models)]
        endpoint_observation=(;variable,obligation.predicate,context,predictions,reads=[source],
            attempt=T.endpoint_question_attempt(obligation))
        transitions=[(;key=m.definition,transfer,contrast=true) for m in models]
        return (;action=act,intent=:test_endpoint_transform,obligation,transitions,reads=[source],tests=NamedTuple[],
            separation=1,endpoint_ready=ready,endpoint_observation)
    end
    orders(d,endpoint)=T.query_experiments!(agenda,obs,d,();endpoint,service)
    opening=make("e1")
    @test isempty(orders(opening,[offer()]))
    @test isempty(agenda.query_heads) && isempty(opening.query_batch.readers)
    first_batch=opening.query_batch
    event=(id,before)->Dict("event_id"=>id,"before_ref"=>before,"action"=>action,"completion"=>"confirmed")
    stub=(;first_batch.before,first_batch.context,attempts=collect(values(first_batch.attempts)),proposals=(),readers=())
    continuous=(history=:continuous,)
    T.settle_query_batch!(agenda,stub,(),obs,obs,event("e2","e1"),groups,groups,continuous,nothing)
    agenda.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda.query_heads))))
    @test isempty(orders(make("e2";transfer=true),[offer()]))
    for blocked in (offer(ready=false),offer(transfer=(source="elsewhere",)),offer(act=other),
                    offer(values=(1,1)),offer(variable=T.edge_variable((0,0,1,0),4,3,0)))
        @test isempty(orders(make("e2"),[blocked]))
    end
    d=make("e2")
    offers=orders(d,[offer(),offer()])
    proposal=only(offers)
    batch=d.query_batch
    request=only(values(batch.attempts))
    reader=only(values(batch.readers))
    binding=only(request.bindings)
    @test request.reason==binding.reason=="missing_target_producer" && request.pending_since=="e1"
    @test isempty(binding.producers) && isempty(binding.rejections) && binding.reads==["e1"]
    @test reader.probe.kind=="endpoint" && reader.action==action
    @test proposal.obligation.requests==proposal.obligation.reopened==[request.id]
    @test proposal.obligation.readers==binding.readers==[reader.id]
    service.pending[reader.probe.question]=(observation=reader.probe.observation,)
    @test isempty(orders(make("e2"),[offer()]))
    empty!(service.pending)
    selection=T.task_arbitration((;action=other,reason="coverage"),nothing,nothing,offers,nothing;
        endpoint=[offer()],program=false,continuing_contact=false,conditional=false,object_probes=false,service)
    @test selection.choice.reason=="probe_blocked_query" && !selection.choice.control
    @test T.query_requires_endpoint(batch,selection)
    @test !T.query_requires_endpoint(batch,merge(selection,(served=String[],)))
    @test any(p->p.source==:endpoint && p.question==reader.probe.question,selection.candidates)
    frozen=T.freeze_query_batch(batch,selection)
    p=only(frozen.proposals)
    @test p.served && p.selected
    contract=(;selection.choice.question,action,selection.choice.reason,selection.choice.subject)
    function readings(value)
        return [(;p.query_ref,semantic_digest=p.definition,definition_version=p.version,context,before_ref="e2",
            event="e3",window=:final,phase=-1,independent=true,applicability=:applicable,observable=!isnothing(value),
            reader.probe.observation.variable,predicted_value=p.value,observed_value=value,
            agreement=p.value==value ? :established : :refuted) for p in reader.probe.observation.predictions]
    end
    result(rows)=T.read_query_endpoint(reader.probe,Dict(q.query_ref=>q for q in rows),"e2","e3",continuous)
    @test result(readings(0))==(;status="separated",value=0,excluded=["d2"])
    @test result(readings(1))==(;status="neither",value=1,excluded=["d1","d2"])
    @test result(readings(nothing)).status=="unread"
    @test result([first(readings(nothing)),last(readings(0))]).status=="unread"
    @test_throws ErrorException result([first(readings(nothing)),merge(last(readings(0)),(event="other",))])
    support=offer(variable=T.support_variable(1,0,4,-1),values=(false,true))
    support_batch=make("e2")
    @test length(orders(support_batch,[support]))==1
    probe=only(values(support_batch.query_batch.readers)).probe
    projected=[merge(q,(operand=("pixel",1,0,i-1,4),expected=4,raw_value=0))
        for (i,q) in enumerate(readings(0))]
    @test T.read_query_endpoint(probe,Dict(q.query_ref=>q for q in projected),"e2","e3",continuous)==
        (;status="separated",value=false,excluded=["d2"])
    @test T.read_query_endpoint(reader.probe,Dict(),"e2","e3",(history=:isolated,)).status=="interrupted"
    @test_throws ErrorException result(readings(0)[1:1])
    for changed in ((before_ref="wrong",),(window=:indexed,),(independent=false,),(semantic_digest="other",),
                    (definition_version="other",),(event="wrong",),(predicted_value=99,))
        @test_throws ErrorException result([merge(q,changed) for q in readings(0)])
    end
    feedback=(producer=nothing,feedback=(transition_checks=[(queries=readings(0),)],))
    @testset "同命令未服务端点复用原回执，缺失和跨界不补写" begin
        chosen=merge(p,(served=false,selected=false))
        unpaid=merge(frozen,(proposals=[chosen],))
        current=merge(event("e3","e2"),Dict("intervention_group"=>"group"))
        function side!(store;at=unpaid,packet=current,boundary=continuous,rows=readings(0))
            evidence=(producer=nothing,feedback=(transition_checks=[(queries=rows,)],))
            T.settle_query_batch!(store,at,(),obs,obs,packet,groups,groups,boundary,evidence)
        end
        snap=deepcopy(agenda)
        observed=side!(snap)
        saved=only(observed.endpoint_evidence)
        @test isempty(observed.answers) && isempty(observed.results)
        @test !chosen.served && !chosen.selected && saved.intervention_group=="group"
        @test saved.event=="e3" && saved.request==request.id && saved.reader==reader.id
        @test saved.status=="separated" && saved.value==0 && saved.excluded==["d2"]
        snap.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(snap.query_heads))))
        old=snap.query_heads[request.id]
        @test old.endpoint_answer==saved && old.pending_since=="e1" && isempty(old.tested)
        @test isempty(snap.producers)
        @test isempty(side!(deepcopy(agenda);rows=readings(nothing)).endpoint_evidence)
        @test isempty(side!(deepcopy(agenda);rows=readings(0)[1:1]).endpoint_evidence)
        @test isempty(side!(deepcopy(agenda);packet=merge(current,Dict("action"=>other))).endpoint_evidence)
        @test isempty(side!(deepcopy(agenda);boundary=(history=:level_boundary,)).endpoint_evidence)
        @test_throws ErrorException side!(deepcopy(agenda);rows=[readings(0);readings(1)])
        @test_throws ErrorException side!(deepcopy(agenda);rows=[merge(q,(event="future",)) for q in readings(0)])
        again=make("e3")
        replay(d,offers)=T.query_experiments!(snap,obs,d,();endpoint=offers,service)
        @test isempty(replay(again,[offer(before="e3")]))
        rebound=only(only(values(again.query_batch.attempts)).bindings)
        @test isempty(rebound.readers) && rebound.endpoint_recheck.answer==saved
        @test rebound.reads==["e1","e3"] && rebound.endpoint_recheck.reader!=reader.id
        # A second live interpretation remains a distinct question.
        second=make("e3")
        @test length(replay(second,[offer(before="e3"),offer(before="e3",values=(0,1))]))==1
        distinct=only(only(values(second.query_batch.attempts)).bindings)
        @test distinct.endpoint_recheck.reader ∉ distinct.readers && length(distinct.readers)==1
        for changed in (offer(before="e3",source="e2"),offer(before="e3",values=(0,1)))
            @test length(replay(make("e3"),[changed]))==1
        end
        @test length(replay(make("e4"),[offer(before="e4")]))==1
        snap.query_heads[request.id]=merge(old,(endpoint_answer=merge(saved,(value=1,)),))
        @test_throws ErrorException replay(make("e3"),[offer(before="e3")])
        snap.query_heads[request.id]=old
        # A later command must not revive this answer on the same pixels.
        batch=again.query_batch
        next=(;batch.before,batch.context,attempts=collect(values(batch.attempts)),proposals=(),readers=())
        T.settle_query_batch!(snap,next,(),obs,obs,event("e4","e3"),groups,groups,continuous,nothing)
        @test !hasproperty(snap.query_heads[request.id],:endpoint_answer)
        @test length(replay(make("e4"),[offer(before="e4")]))==1
    end
    receipt=T.settle_query_batch!(agenda,frozen,[contract],obs,obs,event("e3","e2"),groups,groups,continuous,feedback)
    @test only(only(receipt.results).outcomes).status==:separated && isempty(agenda.producers)
    head=agenda.query_heads[request.id]
    @test isnothing(head.pending_since) && head.reason=="missing_target_producer"
    @test isempty(orders(make("e3"),[offer(before="e3")]))
    # A new event identifier alone must not reopen an already paid contrast.
    @test isempty(T.query_endpoint_source!(T.query_batch("e3",obs,context,false),
        merge(binding,(readers=String[],reads=String[])),merge(head,(pending_since="e1",)),
        [offer(before="e3")],service).readers)
end
