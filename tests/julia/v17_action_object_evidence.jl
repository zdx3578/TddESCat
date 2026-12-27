using TddESCat
using Test

const TC = TddESCat

function action_object_entry(sequence, action, frames; completed=0)
    previous=sequence==1 ? nothing : "receipt-$(sequence-1)"
    observation=TC.PublicObservation("test-action-object","constructed",frames,"NOT_FINISHED",
        completed,3,action,[1,2,3,4],false)
    event=Dict("event_id"=>"receipt-$sequence","before_ref"=>previous,"response_blob"=>"blob-$sequence",
        "command_ref"=>"command-$sequence","sequence"=>sequence,"action"=>action,"completion"=>"confirmed")
    return (;observation,event)
end

@testset "Phase readers retain the latest proof in their own interpretation scope" begin
    frame=fill(0x00,4,4)
    action=Dict("id"=>1)
    reset=action_object_entry(1,Dict("id"=>0),[frame])
    entries=[reset;[action_object_entry(seq,action,[frame]) for seq in 2:6]]
    index=TC.DependencyIndex()
    options=(;interpretation_reads=true,scoped_interpretations=true)
    sources=[(event="receipt-2",before="receipt-1")]
    alternatives=[(kind=:scene_invariant,version="scene-v1",expected=["unchanged"])]
    function record(seq;scope=nothing,history=(),refuted=false)
        before,after=entries[seq-1],entries[seq]
        pattern=TC.receipt_pattern(before,after)
        contracts,answers=if isnothing(scope)
            (),Dict()
        else
            before_ref=before.event["event_id"]
            query=(;kind=:phase_response_contrast,context="scene",scope,before_ref,action,sources,alternatives)
            read=TC.action_object_phase_read(index,query.context,scope,before_ref,action,sources,alternatives)
            observed=(;event=after.event["event_id"],before_ref,action,response_blob=after.event["response_blob"],
                values=[refuted ? "changed" : "unchanged"],
                verdicts=[(;kind=:scene_invariant,version="scene-v1",result=refuted ? :refuted : :supported)])
            ((;question="phase-$seq",public_query=query,action_object_read=read),),Dict(scope=>(;status=:resolved,observed))
        end
        return TC.record_action_object!(index,before,after,pattern,"decision-$seq",history,contracts,answers;options...)
    end
    record(2)
    early=first(record(3;scope="first").revisions)
    history=[(event="receipt-2",before="receipt-1",scope=(;transition="endpoint",definition="history-model"),
        reads=(before="receipt-1",prefix=["receipt-1"]),work="new-endpoint-history")]
    history_revision=only(record(4;history).revisions)
    @test history_revision.previous==early.version && !hasproperty(history_revision,:withdrawals)
    next_phase=first(record(5;scope="second").revisions)
    function view(scope)
        return TC.action_object_phase_read(index,"scene",scope,"receipt-5",action,sources,alternatives)
    end
    @test view("first").version==early.version
    @test view("second").version==next_phase.version
    @test early.version ∉ index.invalid

    result=record(6;scope="first",refuted=true)
    used=only(result.interpretation_uses)
    withdrawal=only(first(result.revisions).withdrawals)
    @test used.version==early.version && used.result=="refuted"
    @test withdrawal.consumer==used.consumer && withdrawal.version==early.version
    @test isnothing(view("first")) && early.version in index.invalid
    @test view("second").version==next_phase.version && next_phase.version ∉ index.invalid
end

@testset "Original phase observations and later interpretations have separate identities" begin
    static=fill(0x00,4,4)
    changed=copy(static)
    changed[2,3]=0x05
    reset=action_object_entry(1,Dict("id"=>0),[static])
    first=action_object_entry(2,Dict("id"=>1),[changed,static,static])
    second=action_object_entry(3,Dict("id"=>2),[static,changed])
    first_pattern=TC.receipt_pattern(reset,first)
    second_pattern=TC.receipt_pattern(first,second)
    index=TC.DependencyIndex()

    original=TC.record_action_object!(index,reset,first,first_pattern,"decision-2",(),(),Dict())
    @test original.source.before=="receipt-1"
    @test original.source.pre_action_cutoff==1 && original.source.observed_at==2
    @test [r.adjacent.changed for r in original.phases]==[1,1,0]
    @test [r.from_before.changed for r in original.phases]==[1,0,0]
    @test [r.from_before.held for r in original.phases]==[15,16,16]
    @test original.initial.object===nothing && original.initial.cause===nothing
    @test "preceding_command_or_delayed_effect" ∉ original.initial.alternatives
    @test isempty(original.revisions)

    scope=(;transition="end-a",definition="suffix-v2",context="finite-scene")
    old_reads=(;before="receipt-1",prefix=["receipt-1"])
    kind="endpoint_history_condition"
    work=TC.interpretation_work_id("receipt-2",kind,scope,old_reads)
    history=[(;event="receipt-2",before="receipt-1",scope,reads=old_reads,work)]
    query=(;kind=:phase_response_contrast,scope="phase-observation",sources=[(event="receipt-2",)])
    contracts=[(;question="phase-question",public_query=query)]
    verdict=(;kind=:scene_invariant,version="scene-v1",result=:supported)
    counterexample=(;kind=:current_command,version="command-v1",result=:refuted)
    observed=(;values=["00","05"],verdicts=[verdict,counterexample])
    answers=Dict("phase-observation"=>(;status=:resolved,observed))
    second_record=TC.record_action_object!(index,first,second,second_pattern,"decision-3",history,contracts,answers)
    @test "preceding_command_or_delayed_effect" in second_record.initial.alternatives
    @test length(second_record.revisions)==3
    revision, phase_revision, phase_current=second_record.revisions
    @test revision.source=="receipt-2" && revision.issued_at=="receipt-3"
    @test revision.pre_action_cutoff==1 && revision.source_reads==["receipt-1","receipt-2"]
    @test revision.unit==original.initial.unit && revision.previous==original.initial.version
    @test phase_revision.previous==revision.version && phase_revision.source=="receipt-2"
    @test phase_current.previous==second_record.initial.version && phase_current.source=="receipt-3"
    rebuilt=TC.action_object_observation(first_pattern,reset,first,"decision-2")
    @test all(k->getproperty(original,k)==getproperty(rebuilt,k),keys(rebuilt))
    affected=TC.affected_by(index;changed=("suffix-v2",))
    @test only(affected).origin.source==original.source
    @test only(affected).origin.version==phase_revision.version
    @test isnothing(TC.verify_action_object_source!(index,reset,first,
        (action_object_contract_version=1,decision_sha256="decision-2")))
    @test_throws ErrorException TC.verify_action_object_source!(index,reset,first,
        (action_object_contract_version=1,decision_sha256="altered"))
    @test_throws ErrorException TC.record_action_object!(index,reset,first,first_pattern,
        "decision-2",(),(),Dict())

    advanced=action_object_entry(4,Dict("id"=>3),[static,changed];completed=1)
    boundary=TC.action_object_observation(TC.receipt_pattern(second,advanced),second,advanced,"decision-4")
    @test boundary.boundary=="level_boundary"
    @test isnothing(boundary.phases[1].adjacent)
    @test boundary.phases[2].adjacent.changed==1
    @test all(r->isnothing(r.from_before),boundary.phases)
    @test "preceding_command_or_delayed_effect" ∉ boundary.initial.alternatives
end

@testset "A joint ordinary role read retains entire role bindings, including unread alternatives" begin
    frame=fill(0x00,8,8)
    reset=action_object_entry(1,Dict("id"=>0),[frame])
    training=action_object_entry(2,Dict("id"=>1),[frame])
    transfer=action_object_entry(3,Dict("id"=>1),[frame])
    index=TC.DependencyIndex()
    old=TC.record_action_object!(index,reset,training,TC.receipt_pattern(reset,training),
        "decision-origin",(),(),Dict())
    ports=[(cohort=1,offset=(0,0),delta=(1,0)),(cohort=2,offset=(0,1),delta=(0,1))]
    joint=(;ports,cohorts=[(;template=[(0,0,1)],anchors=[(1,1)]),
                         (;template=[(0,0,2)],anchors=[(1,2)])])
    yes=(origin=(1,1),forecast="predicted",changes=[(;removed=[(1,1)],added=[(2,1)]),
                                                  (;removed=[(1,2)],added=[(1,3)])])
    no=(origin=(3,3),forecast="predicted",changes=[(;removed=[(3,3)],added=[(4,3)]),
                                                 (;removed=[(3,4)],added=[(3,5)])])
    unread=(origin=(5,5),forecast="unread",changes=nothing)
    outside=(origin=(6,6),forecast="outside_entry_scope",changes=nothing)
    history=(definition="public-suffix",width=1,receipts=false,value=[1])
    p=(;joint,cases=[yes,no,unread,outside],history,version="observed-receipt-2",
        training="receipt-2",training_before="receipt-1",action=transfer.observation.action)
    probe=(;premise=p,scope="shared-roles",reads=["receipt-1","receipt-2"],validation=nothing)
    question=(;question="role-question",role_binding_probe=probe)
    role=(;event="receipt-3",scope=probe.scope,window=(readable=true,index=0),
        compatible=[yes.origin],refuted=[no.origin],anchors=[[(2,1)],[(1,3)]],status=:ambiguous)
    current=TC.record_action_object!(index,training,transfer,TC.receipt_pattern(training,transfer),
        "decision-reuse",(),[question],Dict();role_answers=Dict(question.question=>role))
    original_update, current_update=current.revisions
    @test original_update.unit==old.initial.unit
    @test current_update.unit==current.initial.unit
    @test original_update.evidence.kind=="joint_object_role_interpretation"
    @test original_update.evidence.history==history
    @test original_update.evidence.status=="ambiguous"
    cases=current_update.evidence.assignments
    @test [row.origin for row in cases]==[yes.origin,no.origin,unread.origin]
    @test [row.reading for row in cases]==["compatible","refuted","unread"]
    @test [a.anchor for a in cases[1].assignments]==[(1,1),(1,2)]
    @test [a.anchor for a in cases[2].assignments]==[(3,3),(3,4)]
    @test cases[1].changes==yes.changes && isnothing(cases[3].changes)
    @test Set(hit.origin.source.event for hit in TC.affected_by(index;changed=("observed-receipt-2",)))==
        Set(["receipt-2","receipt-3"])
end

@testset "An original joint role interpretation is consumed by ordinary revalidation" begin
    left,right=(2,2),(8,7)
    shape(x,y)=[(x,y),(x+1,y),(x,y+1),(x+1,y+1)]
    function scene(primary,secondary)
        frame=zeros(UInt8,18,25)
        for (pigment,rows) in ((0x04,primary),(0x09,secondary),(0x0c,[(22,2)])), (x,y) in rows
            for (a,b) in shape(x,y)
                frame[b+1,a+1]=pigment
            end
        end
        return frame
    end
    init=scene((left,right),((2,6),(8,11)))
    matched=scene(((4,2),right),((2,8),(8,11)))
    contrary=scene(((4,2),right),((2,6),(8,13)))
    options=(;interpretation_reads=true,scoped_interpretations=true,dynamic_interpretations=true)
    agenda,knowledge,index=TC.RelationAgenda(),TC.OnlineKnowledge(),TC.DependencyIndex()
    function record(before,after,contracts=(),answers=Dict();dependencies=index)
        return TC.record_action_object!(dependencies,before,after,TC.receipt_pattern(before,after),
            after.event["command_ref"],(),contracts,Dict();role_answers=answers,options...)
    end
    function assess(before,after,contracts)
        return TC.observe_relations!(agenda,before,after,TC.observed_effects(before,after),nothing,NamedTuple[],
            nothing;role_binding_contracts=contracts,confirmation_group=after.event["event_id"])
    end
    reset=action_object_entry(1,Dict("id"=>0),[scene((left,),((2,6),))])
    trained=action_object_entry(2,Dict("id"=>1),[scene(((4,2),),((2,8),))])
    original=assess(reset,trained,())
    push!(knowledge.rules,agenda.producers[original.producer.key].rule)
    source=record(reset,trained).source

    function dispatch(seq,frame)
        before=action_object_entry(seq,Dict("id"=>0),[init])
        obs=before.observation
        TC.begin_relation_attempt!(agenda,nothing;observation=obs)
        decision=TC.ranked_public_actions(knowledge,obs,[0],Dict(),16)
        offers=filter(x->hasproperty(x,:role_binding_probe),
            TC.relation_experiments(agenda,obs,decision,nothing,TC.relation_context(obs);
                joint_roles=true,role_control_index=index,role_interpretation_index=index,before_ref=before.event["event_id"]))
        @test length(offers)==1
        if seq==7
            missing=only(TC.role_binding_offers(agenda,obs,decision;control_index=index,joint_roles=true,
                interpretation_index=TC.DependencyIndex(),before_ref=before.event["event_id"]))
            @test missing.intent==:revalidate_role_binding && !hasproperty(missing,:control_use)
        end
        item=only(r for r in decision.ranked if r.action==Dict("id"=>2))
        service=TC.ServiceRound()
        arbitrate()=TC.task_arbitration(item,nothing,nothing,offers,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service)
        candidate=only(p for p in arbitrate().candidates if hasproperty(p,:role_binding_probe))
        push!(service.remaining,candidate.question)
        routing=arbitrate()
        @test routing.choice.question==candidate.question
        chosen=only(r for r in decision.ranked if r.action==routing.choice.action)
        use=TC.freeze_control_use(routing.control_use,routing.choice,chosen,before.event["event_id"],seq,nothing)
        contracts=TC.freeze_question_contracts(routing,chosen,before.event["event_id"],(),nothing;control_use=use)
        contract=only(c for c in contracts if hasproperty(c,:role_binding_probe))
        after=action_object_entry(seq+1,chosen.action,[frame])
        answers=assess(before,after,[contract]).role_bindings
        aocu=contract.role_binding_probe.action_object
        changed=merge(aocu.distinction,(command=Dict("id"=>2),))
        broken=merge(contract.role_binding_probe,(action_object=merge(aocu,(distinction=changed,)),))
        @test_throws ErrorException record(before,after,[merge(contract,(role_binding_probe=broken,))],answers;
            dependencies=deepcopy(index))
        result=record(before,after,contracts,answers)
        return (;aocu,result,chosen=routing.choice)
    end

    first=dispatch(3,matched)
    @test isnothing(first.aocu.read)
    @test first.aocu.distinction.command==Dict("id"=>1)
    @test first.aocu.distinction.origins==[left,right]
    established=only(r for r in first.result.revisions if r.source==source.event)
    second=dispatch(5,matched)
    @test second.chosen.reason=="revalidate_role_binding"
    @test second.aocu.read.version==established.version
    @test only(second.result.interpretation_uses).result=="supported"
    @test all(r->!hasproperty(r,:withdrawals),second.result.revisions)
    rejected=dispatch(7,contrary)
    @test rejected.chosen.reason=="validate_role_control"
    read=only(rejected.result.interpretation_uses)
    @test read.version==established.version && read.result=="refuted"
    withdrawals=[w for r in rejected.result.revisions for w in get(r,:withdrawals,())]
    @test Set(w.consumer for w in withdrawals)==Set([read.consumer,only(second.result.interpretation_uses).consumer])
    @test established.version in index.invalid
    @test index.owners[TC.action_object_owner(source.event)].origin.source==source
end

@testset "Ordinary history refinement witnesses the same complete command and old history" begin
    frame=zeros(UInt8,6,6)
    first_output=copy(frame)
    first_output[2,2]=3
    second_output=copy(frame)
    second_output[2,2]=5
    actions=[0,1,2,3,1,2]
    frames=[frame,frame,first_output,frame,frame,second_output]
    rows=[action_object_entry(i,Dict("id"=>id),[pixels]) for (i,(id,pixels)) in enumerate(zip(actions,frames))]
    agenda,frontier=TC.RelationAgenda(),TC.PublicFrontier()
    result=nothing
    for (before,after) in zip(rows[1:end-1],rows[2:end])
        TC.observe_relations!(agenda,before,after,TC.observed_effects(before,after),nothing,NamedTuple[],nothing)
        result=TC.frontier_observe!(frontier,agenda;dynamic_interpretations=true)
    end
    @test result.status=="refined"
    @test result.distinction.command==Dict("id"=>2)
    @test result.distinction.history==((1,-1,-1),)
    @test result.distinction.left.event==rows[3].event["event_id"]
    @test result.distinction.right.event==rows[6].event["event_id"]
    @test result.distinction.left.output!=result.distinction.right.output
    @test TC.history_scope(agenda,result.context).width>result.distinction.scope.width
end

@testset "Endpoint history preserves individual source references on action revision" begin
    frame=zeros(UInt8,4,4)
    entries=[action_object_entry(i,Dict("id"=>i==1 ? 0 : 1),[frame]) for i in 1:5]
    # Match the tuple returned by endpoint_history_from and the vector form
    # retained in archived tests. Prefix order is still part of the work ID.
    function revision(prefix)
        index=TC.DependencyIndex()
        before,observed,current=entries[3:5]
        source=TC.record_action_object!(index,before,observed,TC.receipt_pattern(before,observed),
            "decision-4",(),(),Dict()).source
        reads=(;before=source.before,prefix)
        scope=(;transition="end-a",definition="suffix-v2",context="scene")
        work=TC.interpretation_work_id(source.event,"endpoint_history_condition",scope,reads)
        row=(;source.event,source.before,scope,reads,work)
        run()=TC.action_object_revisions!(index,current.event,[row],(),Dict(),(;))
        local item=only(run())
        @test isempty(run())
        @test item.pre_action_cutoff==3 && item.source==source.event
        @test index.owners[TC.action_object_owner(source.event)].origin.source==source
        @test all(ref->ref in index.owners[TC.action_object_owner(source.event)].reads,item.source_reads)
        return item
    end
    pair=("receipt-1","receipt-2")
    item=revision(pair)
    @test item.source_reads==["receipt-1","receipt-2","receipt-3","receipt-4"]
    @test revision(collect(pair)).version==item.version
    @test revision(reverse(pair)).evidence.work!=item.evidence.work
    @test revision((pair...,"receipt-2","receipt-3")).source_reads==item.source_reads
    @test revision(("receipt-1",)).source_reads==["receipt-1","receipt-3","receipt-4"]
    @test revision(()).source_reads==["receipt-3","receipt-4"]
end
