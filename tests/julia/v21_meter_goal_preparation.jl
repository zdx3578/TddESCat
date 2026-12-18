using Test, TddESCat

function meter_goal_fixture(required)
    T=TddESCat
    # Synthetic receipts. The failed control action at length 2, a meter
    # change and then progress are all observed before the new level.
    function scene(i,id,level,n)
        action=Dict("id"=>id)
        frame=zeros(UInt8,5,9)
        frame[2,2:7].=0x02
        frame[2,2:n+1].=0x05
        event=Dict{String,Any}("event_id"=>"e-$i","sequence"=>i,"before_ref"=>i==1 ? nothing : "e-$(i-1)",
            "action"=>action,"completion"=>"confirmed","response_blob"=>"blob-$i")
        observation=T.PublicObservation("g","s",[frame],"NOT_FINISHED",level,2,action,[1,2,3],false)
        return (;event,observation)
    end
    samples=[scene(i,p...) for (i,p) in enumerate([(0,0,6),(3,0,2),(2,0,2),(3,0,required),(2,1,6),
        (3,1,3),(1,1,4),(3,1,2)])]
    agenda=T.RelationAgenda()
    meters=T.MeterContext()
    for (before,after) in zip(samples,Iterators.drop(samples,1))
        T.meter_context!(meters,before.observation)
        effects=T.observed_effects(before,after;meters)
        T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing)
    end
    obs=last(samples).observation
    goals=T.public_preparations(agenda,obs,nothing,nothing)
    goal=only(g for g in goals if g.condition.kind==:joint_public_rows)
    @test goal.source_level==0 && goal.level==1 && goal.reads==["e-4","e-5","e-3"]
    @test goal.condition.rows==[(i,1,0x05) for i in 1:required]
    @test T.pending_meter_goals(goals,obs)==[goal]
    @test isempty(T.pending_meter_goals(goals,samples[7].observation))
    meter=only(values(meters.bindings))
    @test meter.face.source=="e-5" && meter.calibrated_at=="e-6"
    action=Dict("id"=>1)
    groups(o)=T.public_components(last(o.frames))
    function submit(i,uses;bindings=[meter],prime=false)
        batch=T.query_batch("e-$i",obs,T.relation_context(obs),false;goals=uses)
        condition_view=(;models=Dict(),history=[3],source=T.GuardQueryFrame(batch.before,last(obs.frames)))
        decision=(;groups=groups(obs),ranked=[(;action)],query_batch=batch,condition_view)
        if prime
            producer=only(p for p in values(agenda.producers)
                if p.rule.action_id==1 && first(p.rule.effects).family==:measurement)
            layout=T.query_binding!(agenda,obs,decision,bindings,action,producer.relations)
            @test length(batch.cache)==1
            @test all(!hasproperty(a.requirement,:goal) for r in layout.rejections
                if hasproperty(r,:plan) for a in r.plan.projection.answers)
        end
        tasks=T.query_experiments!(agenda,obs,decision,bindings)
        row=only(values(batch.attempts))
        b=only(row.bindings)
        return (;tasks,batch,row,b)
    end
    plain=submit(8,())
    pending=submit(8,goals;prime=true)
    @test pending.row==submit(8,goals).row
    @test plain.b.reason==pending.b.reason=="competing_channels"
    @test plain.b.readers==pending.b.readers && length(plain.b.duties)+1==length(pending.b.duties)
    @test issubset(goal.reads,only(pending.tasks).reads)
    @test all(d->d.status==:due,pending.b.duties)
    rejected=only(r for r in pending.b.rejections if first(r.evidence.effects).family=="measurement")
    @test rejected.reason=="competing_measurement_successors"
    answers=rejected.plan.projection.answers
    @test Set(only(r.values) for r in rejected.evidence.joint.rows)==Set([3,4,5])
    @test isnothing(first(answers).value) && rejected.evidence.truth=="unknown_truth"
    answer=last(answers)
    @test answer.complete
    lengths=[only(r.values) for r in rejected.evidence.joint.rows]
    if required==3
        @test answer.guarantee && answer.value && answer.requirement.reason=="goal_public_rows"
    else
        @test answer.guarantee===false && isnothing(answer.value) && answer.gap==:different_answers
        @test answer.requirement.reason=="distinguish_goal_rows"
        @test answer.requirement.satisfying==findall(>=(required),lengths)
        @test answer.failing==findall(<(required),lengths)
    end
    @test answer.requirement.goal==goal.definition && answer.requirement.lower==required &&
        answer.requirement.kind==:threshold && isnothing(answer.requirement.upper)
    function inverse(rows,e=rejected.evidence)
        uses=NamedTuple[]
        source=(;goal.reads,goal.definition,condition=(;rows))
        T.append_meter_goal_uses!(uses,String[],[source],e)
        return uses
    end
    @test only(inverse([(3,1,5),(6,1,2)])).upper==5
    @test only(inverse([(4,1,5)])).satisfying==findall(>=(4),lengths)
    @test only(inverse([(3,1,5),(5,1,2)])).satisfying==findall(<=(4),lengths)
    @test isempty(inverse([(6,1,5)]))
    @test isempty(inverse([(3,1,5),(0,1,0)])) && isempty(inverse([(3,1,0)]))
    @test isempty(inverse(goal.condition.rows,merge(rejected.evidence,(before_ref=nothing,))))
    unlinked=(complete=false,gap="unlinked_successors",rows=NamedTuple[])
    @test isempty(inverse(goal.condition.rows,merge(rejected.evidence,(joint=unlinked,))))
    @test T.meter_goal_bounds(((2,1,1,6),5,0,2,true),[(2,4,5),(2,1,2)])==(lower=3,upper=5)
    @test isempty(T.query_batch("e-8",obs,T.relation_context(obs),true;goals).meter_goals)
    @test all(!hasproperty(a.requirement,:goal) for r in submit(8,goals;bindings=[]).b.rejections
        if hasproperty(r,:plan) for a in r.plan.projection.answers)
    function response(o)
        return (;o.game_id,o.guid,o.state,o.levels_completed,o.win_levels,o.available_actions,o.full_reset,
            action_input=o.action,frame=[[collect(row) for row in eachrow(last(o.frames))]])
    end
    cases=NamedTuple[]
    function serve(order,after,uses)
        selection=T.task_arbitration((;action,reason="coverage"),nothing,nothing,order.tasks,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false)
        frozen=T.freeze_query_batch(order.batch,selection)
        @test frozen.meter_goal_version==2
        proposal=only(frozen.proposals)
        @test proposal.served && proposal.action==action
        candidate=only(p for p in selection.candidates if p.question==proposal.question)
        @test !candidate.control && candidate.reason=="probe_blocked_query"
        contract=(;candidate.question,action,candidate.reason,candidate.subject,source=:relation,queries=())
        after_obs=after.observation
        result=T.settle_query_batch!(agenda,frozen,[contract],obs,after_obs,after.event,groups(obs),
            groups(after_obs),T.receipt_query_boundary(obs,after_obs),nothing)
        arbitration=(;selection.choice,selection.baseline,selection.candidates,selection.round,
            selection.ready,selection.served,selection.history_continuations,selection.history_starts,selection.service_index)
        decision=(;before_ref=frozen.before,action,unified_cognition_version=1,query_batch=frozen,
            task_arbitration=arbitration,question_contracts=[contract])
        if !isempty(uses)
            producers=(before_ref=frozen.before,goals=T.goal_query_record.(uses),alternatives=[])
            decision=merge(decision,(goal_producers=producers,))
        end
        check=(;event_ref=after.event["event_id"],action,public_relation_feedback=nothing,query_results=result.results)
        push!(cases,(;decision,check,after.event,prior=response(obs),response=response(after_obs)))
        return only(only(result.results).outcomes)
    end
    # Isolate the change of use, with the original mechanism held fixed.
    # All generic duties were answered on a previous visit to this input.
    paid=scene(9,1,1,4)
    @test serve(plain,paid,()).complete
    agenda.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda.query_heads))))
    @test isempty(submit(10,()).tasks)
    wake=submit(10,goals)
    @test length(wake.tasks)==1 && length(wake.b.readers)==1
    @test count(d->d.status==:due,wake.b.duties)==1
    @test count(d->d.status==:resolved,wake.b.duties)==length(plain.b.duties)
    @test all(d->d.status==:due || d.rechecked.event=="e-9",wake.b.duties)
    if required==3
        denied=serve(wake,scene(11,1,1,2),goals)
        @test denied.complete && only(denied.checks).verdict==:refuted && !only(denied.checks).value
    else
        # Only the new discrimination is due. A missing sample cannot
        # inherit the old length 4, and length 2 fits no original branch.
        function settle(value,status)
            reading=(;id=only(wake.b.readers),value=[value],status,excluded=String[])
            return T.settle_effect_duties(wake.row,wake.b,[reading])
        end
        missing_read=settle(nothing,"unread")
        @test !missing_read.information && !missing_read.complete && length(missing_read.remaining)==1
        @test only(missing_read.joint).verdict==:unknown && isempty(only(missing_read.joint).known)
        unmatched=settle(2,"neither")
        @test only(unmatched.joint).verdict==:incompatible && isempty(only(unmatched.joint).matching)
        met=settle(5,"separated")
        @test only(met.checks).value && only(met.checks).verdict==:observed
        @test only(met.joint).matching==findall(==(5),lengths)
        missed=serve(wake,scene(11,1,1,3),goals)
        @test missed.complete && only(missed.checks).verdict==:observed && !only(missed.checks).value
        @test only(missed.joint).known==[1] && only(missed.joint).verdict==:compatible
        @test only(missed.joint).matching==findall(==(3),lengths)
    end
    @test isempty(submit(12,goals).tasks)
    @test isempty(submit(12,()).tasks)
    prefix=[(;r.event,response=response(r.observation)) for r in [samples;paid;scene(10,3,1,2)]]
    return (;prefix,cases)
end

@testset "公开进展行反求量表范围，独立唤醒准备与分歧实验" begin
    base=meter_goal_fixture(3)
    mixed=meter_goal_fixture(4)
    if haskey(ENV,"TDDE_METER_GOAL_CASES")
        write(ENV["TDDE_METER_GOAL_CASES"],TddESCat.JSON.json((;base...,mixed)))
    end
end
