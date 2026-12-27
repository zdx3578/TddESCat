using Test,TddESCat
const T=TddESCat

function quantity_snapshot(game,index,action,frame;previous=nothing)
    id=string(game,"-",index)
    event=Dict{String,Any}("event_id"=>id,"before_ref"=>previous,"sequence"=>index,
        "action"=>Dict("id"=>action),"completion"=>"confirmed")
    observation=T.PublicObservation(game,"scope-"*game,[frame],"NOT_FINISHED",0,1,event["action"],[1,2,3,4,5],false)
    return (;event,observation)
end

function quantity_pair(game,index,previous,before,after)
    prior=quantity_snapshot(game,2index,previous,before)
    return (prior,quantity_snapshot(game,2index+1,1,after;previous=prior.event["event_id"]))
end

# Only directly linked public actions can provide an observation's history.
# The intervening actions supply the prefix, not extra training examples.
function quantity_prefix(sources,calibration=())
    isempty(calibration) || return collect(calibration)
    start=first(first(sources))
    return [quantity_snapshot(start.observation.game_id,1,0,last(start.observation.frames))]
end

function quantity_history(sources,calibration=())
    previous=last(quantity_prefix(sources,calibration))
    history=eltype(sources)[]
    for (prior,result) in sources
        @test previous.event["sequence"]+1==prior.event["sequence"]
        prior.event["before_ref"]=previous.event["event_id"]
        push!(history,(previous,prior),(prior,result))
        previous=result
    end
    events=Dict(last(pair).event["event_id"]=>pair for pair in history)
    for (prior,result) in sources
        id=result.event["action"]["id"]
        @test T.numeric_receipt_predecessor(id,prior,events)==prior.event["action"]["id"]
        @test isnothing(T.numeric_receipt_predecessor(id,prior,Dict()))
    end
    return history
end

function count_frame(n)
    frame=zeros(UInt8,12,14)
    for (x,y) in ((2,2),(6,2),(10,2),(2,6),(6,6))[1:n]
        frame[y+1,x+1]=3
    end
    return frame
end

function meter_frame(n)
    frame=zeros(UInt8,12,14)
    frame[2:5,2:11].=8
    for i in 1:8
        frame[3:4,2+i].=i<=n ? 11 : 6
    end
    return frame
end

function source_packet(entry)
    o=entry.observation
    response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
        action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
    return (;entry.event,response)
end

function observation_closure(knowledge,prior,result,out,ar,contracts,settlement,gains,decision)
    event=result.event
    ref,before=event["event_id"],event["before_ref"]
    event["response_blob"]=T.content_hash(T.JSON.json(source_packet(result).response))
    check=(;event_ref=ref,action=event["action"],effect_query_checks=NamedTuple[],
        question_settlement=settlement,output_observation_gains=gains)
    fields=Dict{String,Any}(string(k)=>v for (k,v) in pairs(check))
    decision=merge(decision,(;action=event["action"],effect_declarations=NamedTuple[],adopted_proofs=NamedTuple[]))
    fit=T.intervention_fit(fields,(),(),ar.choice,contracts,event;frozen=false,compact=true,learning_changes=NamedTuple[])
    closure=T.InterventionClosure()
    state=(;knowledge,relations=(transitions=nothing,),intervention_closure=closure)
    run=(;state,ticket=(kind=:action,),enforce_ordinary_closure=true)
    source_semantics=T.consume_receipt_pattern(out.pattern,prior,result)
    knowledge.observations[ref]=out
    # Isolate scoped observation learning from the raw-pattern novelty path.
    signature=T.minimum_pattern_identity(event["action"],T.parse_json(T.JSON.json(source_semantics)))
    closure.source_index[signature]=before
    archive=mktempdir() do directory
        store=T.RunStore(directory)
        T.atomic_json(T.store_path(store,"grounding",ref*".json"),(;source_semantics))
        source=T.record_minimum_pattern!(store,state,event,(;frozen=false))
        @test !source.learned
        check_bytes,decision_bytes=T.JSON.json(check),T.JSON.json(decision)
        ticket=(decision_sha256=T.content_hash(decision_bytes),)
        work=(;event=ref,before,response=event["response_blob"],ticket,source,frozen=false,failure=nothing,
              stage=:source_semantics,fit=merge(fit,(check=T.content_hash(check_bytes),)),fit.required_endpoints)
        closure.unfinished[ref]=work
        initial=(;event=before,sequence=event["sequence"]-1,build="fixture",changes=(phase="dispatch",),
            cognitive_progress=(completed=before,counts=Dict(k=>0 for k in ("N","L","R","T","F","O")),
                                open=Dict{String,Any}(),latest=nothing))
        dispatch=T.JSON.json(initial)
        initial_ref=T.content_hash(dispatch)
        open=T.cognitive_progress(event,"source_semantics",T.parse_json(dispatch),initial_ref,run,work)
        work=merge(work,(;stage=:event_fit))
        closure.unfinished[ref]=work
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        replay_run=merge(run,(;state=restored))
        fit_epoch=(;event=ref,sequence=event["sequence"],build="fixture",parent=initial_ref,changes=(phase="event_fit",),
            cognitive_progress=T.cognitive_progress(event,"event_fit",
                Dict("cognitive_progress"=>T.parse_json(T.JSON.json(open))),initial_ref,replay_run,work))
        opening=T.JSON.json(fit_epoch)
        proof=T.adjudicate_intervention!(store,restored,event,restored.intervention_closure.unfinished[ref])
        @test proof.verdict==(isempty(gains) ? "F" : "L")
        @test get(proof,:output_observation_gains,NamedTuple[])==gains
        @test Set(r.evidence for r in proof.learning.changes)==Set(T.response_digest(g) for g in gains)
        completed=T.cognitive_progress(event,"settled",T.parse_json(opening),T.content_hash(opening),replay_run,nothing)
        completed_epoch=(;event=ref,sequence=event["sequence"],build="fixture",parent=T.content_hash(opening),
            changes=(phase="settled",),cognitive_progress=completed)
        dispatch_next()=T.cognitive_progress(event,"dispatch",T.parse_json(T.JSON.json(completed_epoch)),
            "settled",replay_run,nothing)
        if isempty(gains)
            @test_throws "failed confirmed intervention" dispatch_next()
        else
            @test dispatch_next().counts["L"]==1
        end
        proof_bytes=String(T.read_blob(store,completed.latest.proof))
        (;dispatch,opening,manifest=completed_epoch,proof=proof_bytes,source_semantics,check_bytes,decision_bytes)
    end
    return (;decision,check,archive)
end

function quantity_trace(knowledge,model,pair,context;ranked=false,service=nothing,learn=true)
    prior,result=pair
    before=last(prior.observation.frames)
    after=last(result.observation.frames)
    meters=collect(values(context.bindings))
    output=T.observed_effects(prior,result;meters=context)
    action=result.observation.action
    history=[prior.observation.action["id"]]
    ticket=nothing
    forecasts=if ranked
        ranking=T.ranked_public_actions(knowledge,prior.observation,history,Dict(),0;
            meters,guard_source=prior.event["event_id"])
        item=only(r for r in ranking.ranked if r.action==action)
        if !isnothing(service)
            options=filter(q->get(q,:reason,nothing)=="test_joint_effect_output",
                T.open_effect_questions(ranking,knowledge.query_feedback))
            arbitration=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,
                continuing_contact=false,conditional=false,object_probes=false,open_questions=options,service)
            @test arbitration.choice.action==action
            contracts=T.freeze_question_contracts(arbitration,item,prior.event["event_id"],NamedTuple[],nothing)
            @test any(c->c.reason=="test_joint_effect_output" && length(c.queries)==length(model.rule.effects),contracts)
            ticket=merge(arbitration,(;contracts))
        end
        filter(g->g.choice.model.id==model.rule.id,item.forecasts)
    else
        groups=T.public_components(before)
        components=T.color_components(before)
        predicted=T.candidate_evaluation(model,before,groups,T.enclosure_pairs(groups),action,history;
            meters,source=prior.event["event_id"],components)
        queries=T.frozen_effect_queries(model,predicted,before,history,T.relation_context(prior.observation),
            knowledge.query_feedback;source=prior.event["event_id"],transients=nothing,
            components,action,output_domain=T.trial_domain(prior.observation))
        [(;choice=(;model=model.rule,fragments=predicted.fragments),claims=queries)]
    end
    queries=only(forecasts).claims
    @test !isempty(queries)
    boundary=T.receipt_query_boundary(prior.observation,result.observation)
    joint_output_gains=NamedTuple[]
    settlement_forecasts=ranked ? T.receipt_action_item((;action,chosen=nothing,reason="published_joint_effects",forecasts)).forecasts : forecasts
    checks=T.settle_effect_queries!(knowledge,settlement_forecasts,after,output,T.public_components(after);
        learn,boundary,sequence=result.event["sequence"],joint_output_gains)
    frozen=T.freeze_effect_values!(Dict{String,Any}(),forecasts)
    decision=(;adopted_proofs=NamedTuple[],effect_declarations=queries,question_contracts=NamedTuple[])
    check=(;event_ref=result.event["event_id"],action,effect_query_checks=checks,
        question_settlement=(;event=result.event["event_id"],questions=NamedTuple[]))
    isempty(joint_output_gains) || (check=merge(check,(;joint_output_gains)))
    if !isnothing(ticket)
        settlement=T.settle_service!(service,ticket,result.event;checks)
        for c in ticket.contracts
            frozen["question-"*c.question]=c
        end
        decision=merge(decision,(;question_contracts=ticket.contracts,task_arbitration=(;ticket.choice)))
        check=merge(check,(;question_settlement=settlement))
    end
    return (;before=prior.event["event_id"],event=result.event["event_id"],predicted=only(forecasts).choice.fragments,
        decision,prediction=(;predicted_values=frozen),check)
end

function quantity_control_validation!(knowledge,model,pair,context,groups;confirmation=nothing,
                                      offer=true,joint_control_receipt=true,record=false)
    prior,result=pair
    before_ref=prior.event["event_id"]
    action=result.observation.action
    event=result.event["event_id"]
    ranking=T.ranked_public_actions(knowledge,prior.observation,[prior.observation.action["id"]],Dict(),0;
        meters=collect(values(context.bindings)),guard_source=before_ref,confirmation_groups=groups)
    item=only(r for r in ranking.ranked if r.action==action)
    refs=Set(q.query_ref for f in item.forecasts if f.choice.model.id==model.rule.id for q in f.claims)
    offers(other_confirmation)=filter(T.open_effect_questions(ranking,knowledge.query_feedback;
            control_validation=true,confirmation_groups=groups,confirmation=other_confirmation)) do q
        get(q,:reason,nothing)=="validate_typed_effect_control" && all(in(refs),q.validation_queries)
    end
    options=offer ? offers(nothing) : NamedTuple[]
    if !isnothing(confirmation)
        @test length(options)==1 && isempty(offers(confirmation))
    end
    service=T.ServiceRound()
    arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,open_questions=options,service)
    @test arb.choice.action==action
    contracts=T.freeze_question_contracts(arb,item,before_ref,NamedTuple[],nothing)
    proofs=T.adopted_control_proofs(arb.choice,item,before_ref,nothing,nothing)
    compact=T.receipt_action_item(item;contracts)
    after=last(result.observation.frames)
    effects=T.observed_effects(prior,result;meters=context)
    gains=NamedTuple[]
    checks=T.settle_effect_queries!(knowledge,compact.forecasts,after,effects,T.public_components(after);
        boundary=T.receipt_query_boundary(prior.observation,result.observation),sequence=result.event["sequence"],
        confirmation_groups=groups,typed_control_gains=gains,joint_control_receipt)
    answers=T.settle_typed_control_validations(contracts,compact.forecasts,checks,knowledge.query_feedback,groups,event)
    settlement=T.settle_service!(service,merge(arb,(;contracts)),result.event;checks,
        observations=(;typed_control_validations=answers))
    question=findfirst(c->c.reason=="validate_typed_effect_control",contracts)
    if !isnothing(question)
        contract=contracts[question]
        @test length(contract.queries)==length(model.rule.effects) && Set(contract.queries)⊆refs
        @test isempty(proofs) && !only(p.control for p in arb.candidates if p.question==contract.question)
        @test only((r.status,r.reason) for r in settlement.questions if r.question==contract.question)==answers[contract.question]
    end
    base=(;event,proofs,gains,answers)
    record || return base
    claims=[q for f in item.forecasts for q in f.claims]
    frozen_values=T.freeze_effect_values!(Dict{String,Any}(),item.forecasts)
    foreach(p->(frozen_values["control-proof-"*p.query_ref]=p),proofs)
    foreach(c->(frozen_values["question-"*c.question]=c),contracts)
    reads=sort!(unique([String[r for q in claims for r in q.reads];
        String[p.control_validation.event for p in proofs if hasproperty(p,:control_validation)]]))
    decision=(;adopted_proofs=proofs,effect_declarations=claims,question_contracts=contracts,
        task_arbitration=(;arb.choice,arb.baseline,arb.candidates,arb.ready,arb.served,arb.blocked,arb.round))
    check=(;action,effect_query_checks=checks,typed_control_gains=gains,question_settlement=settlement)
    return merge(base,(;decision,check,prediction=(;predicted_values=frozen_values,event_reads=reads)))
end

function check_new_quantity_class(knowledge,entry,frame,context,directory,limits,game)
    malformed=game=="count" ? copy(frame(3)[1:end-1,:]) : copy(frame(3))
    game=="measurement" && (malformed[3,3]=13)
    missing=quantity_pair(game,9,4,frame(1),malformed)
    observed=quantity_pair(game,10,4,frame(1),frame(3))
    repeated=quantity_pair(game,11,4,frame(2),frame(4))
    held=quantity_pair(game,12,4,frame(3),frame(5))
    pairs=[missing,observed,repeated,held]
    original=Set(keys(knowledge.constructions.tasks))
    meters=collect(values(context.bindings))
    function measure(k,service,pair)
        prior,result=pair
        before=prior.event["event_id"]
        result.event["command_ref"]="observe-quantity-"*result.event["event_id"]
        ranked=T.ranked_public_actions(k,prior.observation,[4],Dict(),0;guard_source=before,meters)
        item=only(r for r in ranked.ranked if r.action==result.observation.action)
        offers=[q for q in T.open_effect_questions(ranked,k.query_feedback)
            if get(q,:reason,nothing)=="observe_unseen_output_class" && q.definition==entry["stable_id"] &&
                q.output_observation.evidence==entry["typed_evidence"]["evidence_ref"]]
        @test length(offers)==1 && hasproperty(only(offers).output_observation,:numeric_scope)
        ar=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,
            continuing_contact=false,conditional=false,object_probes=false,open_questions=offers,service)
        contracts=T.freeze_question_contracts(ar,item,before,NamedTuple[],nothing)
        c=only(c for c in contracts if hasproperty(c,:output_observation))
        @test c.question in ar.served && any(p->p.question==c.question && p.ready && !p.control,ar.candidates)
        out=T.observed_effects(prior,result;meters=deepcopy(context))
        sample=T.motion_example(prior,result;history=[4])
        push!(k.trials,T.PublicTrial(sample,out.action,out))
        boundary=T.receipt_query_boundary(prior.observation,result.observation)
        compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(T.receipt_action_item(item;contracts)))))
        groups=T.public_components(last(result.observation.frames))
        gains=NamedTuple[]
        frozen=T.settle_output_observations!(k,compact,contracts,prior,result,out,groups,boundary,directory;learn=false,gains)
        @test isempty(gains)
        answers=T.settle_output_observations!(k,compact,contracts,prior,result,out,groups,boundary,directory;gains)
        @test frozen==answers
        duplicate=NamedTuple[]
        T.settle_output_observations!(k,compact,contracts,prior,result,out,groups,boundary,directory;gains=duplicate)
        @test isempty(duplicate)
        settlement=T.settle_service!(service,merge(ar,(;contracts)),result.event;observations=(;output_observations=answers))
        answer=only(q for q in settlement.questions if q.question==c.question)
        decision=(;task_arbitration=(;ar.choice,ar.candidates,ar.served),question_contracts=contracts)
        prediction=(;predicted_values=Dict("question-"*r.question=>r for r in contracts),
            event_reads=unique([before;c.output_observation.reads]))
        closure=observation_closure(k,prior,result,out,ar,contracts,settlement,gains,decision)
        return (;probe=c.output_observation,answer,prediction,closure...)
    end
    service=T.ServiceRound()
    none=measure(knowledge,service,missing)
    @test none.answer.status==:pending && isnothing(none.answer.output_answer.value)
    @test isempty(knowledge.constructions.output_observations)
    first=measure(knowledge,service,observed)
    @test first.answer.status==:resolved && first.answer.output_answer.value==3
    @test none.probe.scope==first.probe.scope && Set(keys(knowledge.constructions.tasks))==original
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;knowledge,service)))))
    second=measure(restored.knowledge,restored.service,repeated)
    @test second.answer.status==:resolved && second.answer.output_answer.value==4
    @test first.probe.scope==second.probe.scope && second.probe.previous==[first.answer.event]
    if game=="count"
        zero=frame(0)
        scope=first.probe.numeric_scope
        source=merge(scope.source,(visibility=T.ColorCell[],))
        probe=merge(first.probe,(numeric_scope=merge(scope,(before=0,source=source)),))
        reading=T.read_output_observation(probe,zero,zero,T.public_components(zero))
        @test reading.value==0 && length(reading.points)==length(zero)
    end
    learned=restored.knowledge
    extended=only(setdiff(Set(keys(learned.constructions.tasks)),original))
    task=learned.constructions.tasks[extended]
    @test task.extended_sources[end-1:end]==[first.answer.event,second.answer.event]
    added=T.advance_output_constructions!(learned,6length(learned.constructions.queue),directory,limits;query_work=256)
    candidate=Base.first(c for c in added if c.question==extended)
    model=only(m for m in learned.active if m.rule.id==candidate.model)
    trace=quantity_trace(learned,model,held,context;ranked=true)
    @test only(trace.predicted).expected==5
    @test any(c->c.status==:supported && c.raw_value==5,trace.check.effect_query_checks)
    release=T.current_learning_library(directory)
    proof=only(e for e in release.evidence if e["stable_id"]==candidate.definition && e["typed_evidence"]["question"]==extended)
    publication=(;schema_version=1,release.signature,entries=release.snapshot.entries,release.evidence)
    packets=[source_packet(p) for pair in pairs for p in pair]
    return (;proof,publication,packets,attempts=[none,first,second],trace)
end

function check_quantity_output(family,frame;calibration=())
    game=String(family)
    sources=[quantity_pair(game,i,previous,frame(n),frame(n+delta))
        for (i,(previous,delta,n)) in enumerate(((2,1,1),(2,1,2),(3,-1,1),(3,-1,2)))]
    held=family==:count ? quantity_pair(game,7,2,frame(0),frame(1)) :
        quantity_pair(game,7,3,frame(5),frame(4))
    # A different visible extent and a broken meter profile exercise two forms of missing feedback.
    reduced=copy(frame(2)[1:end-1,:])
    dirty=frame(3)
    dirty[3,3]=13
    missing=quantity_pair(game,8,2,frame(2),family==:count ? reduced : dirty)
    context=T.MeterContext()
    if !isempty(calibration)
        T.observed_effects(calibration...;meters=context)
    end
    outputs=Dict{String,T.PublicEffects}()
    knowledge=T.OnlineKnowledge()
    for (prior,result) in sources
        output=T.observed_effects(prior,result;meters=context)
        @test any(e->e.family==family && T.local_output_observed(output,e),output.effects)
        outputs[output.event_id]=output
        sample=T.motion_example(prior,result;history=[prior.observation.action["id"]])
        push!(knowledge.trials,T.PublicTrial(sample,result.observation.action,output))
    end
    corpus=T.relation_corpus(sources;observations=outputs)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        base=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(knowledge,corpus,quantity_history(sources,calibration),limits;library=base)
        @test any(task->task.family==family,values(knowledge.constructions.tasks))
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        learned=T.advance_output_constructions!(restored,3length(restored.constructions.queue),dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        entry=first(row for row in release.evidence if get(get(get(row,"typed_evidence",Dict()),"structure",Dict()),"family",nothing)==game)
        proof=entry["typed_evidence"]
        @test length(proof["samples"])==4
        @test proof["input_partition"]["attribute"]["atom"]=="before-public-action"
        @test parse(Float64,proof["input_partition"]["information"]["recovered"]) ≈ log(2)
        @test any(row->row["expected"]==[0],proof["samples"])
        activated=first(r for r in learned if r.definition==entry["stable_id"])
        model=only(m for m in restored.active if m.rule.id==activated.model)
        @test isnothing(only(model.rule.effects).numeric)
        confirmed=quantity_trace(restored,model,held,context)
        value=family==:count ? 1 : 4
        part=only(confirmed.predicted)
        @test part.expected==value
        delta=[value-part.basis]
        @test T.producer_values(only(model.rule.effects),model.rule,part)==delta
        @test T.program_operands(only(model.rule.effects),part,last(held).observation.action)==delta
        @test any(row->row.status==:supported && row.raw_value==value,confirmed.check.effect_query_checks)
        proof_query=first(q for q in confirmed.decision.effect_declarations if q.semantics==:sufficient && q.holds===true)
        @test T.open_outputs_confirmed(model.rule,confirmed.predicted,Dict(proof_query.channel=>proof_query),restored.query_feedback)
        unread=quantity_trace(restored,model,missing,context)
        @test all(r->r.status==:unknown && isnothing(r.raw_value),unread.check.effect_query_checks)
        frame_before=last(first(held).observation.frames)
        groups=T.public_components(frame_before)
        observation=last(held).observation
        meters=collect(values(context.bindings))
        @test isnothing(T.result_model(only(model.rule.effects),frame_before,groups,T.enclosure_pairs(groups),
            observation.action;meters,history=[4],before_ref=first(held).event["event_id"]))
        refined=check_new_quantity_class(restored,entry,frame,context,dir,limits,game)
        records=[source_packet(x) for x in [quantity_prefix(sources,calibration);[p for pair in [sources;[held,missing]] for p in pair]]]
        return (;entry,packets=records,traces=[confirmed,unread],refined)
    end
end

@testset "Equal numbers in distinct operand scopes do not share a relation reading" begin
    bank=T.RelationConstructionBank()
    for (family,instance) in ((:count,"tokens"),(:measurement,"meter"),(:count,"blocks"))
        compiled=T.compile_relation_effect(family)
        image=merge(compiled,(;library=Dict{String,Any}[]))
        source=(;before="same-frame",event="same-receipt",rows=[(2,)],expected=(2,),readable=true,
            numeric_scope=(;family=string(family),instance))
        front=(;image.signature,sources=[source],tested=Dict())
        candidate=T.advance_output_judgment!(bank,instance,(;front,family),image,64)
        @test candidate.observation.supported==["same-receipt"]
    end
    @test length(bank.scenes)==3
end

@testset "Count and calibrated meter effects publish and settle typed quantity predictions" begin
    count=check_quantity_output(:count,count_frame)
    full=quantity_snapshot("measurement",0,0,meter_frame(8))
    calibrated=quantity_snapshot("measurement",1,5,meter_frame(6);previous=full.event["event_id"])
    display=check_quantity_output(:measurement,meter_frame;calibration=(full,calibrated))
    if haskey(ENV,"TD_TEST_TYPED_QUANTITIES")
        T.atomic_json(ENV["TD_TEST_TYPED_QUANTITIES"],(;count,display))
    end
end

function joint_quantity_frame(count,meter)
    frame=meter_frame(meter)
    for (x,y) in ((2,7),(6,7),(10,7),(2,10),(6,10))[1:count]
        frame[y+1,x+1]=3
    end
    return frame
end

function check_receipt_goal_use(knowledge,plan,chosen,before,after,context,program,cursor)
    item=merge(chosen,(reason="observed_goal_policy",))
    marker=T.projected_receipt_goal(plan.cursor,item)
    forecast=(contract="observed_route_waypoint",target=nothing,path=program)
    program_offer=(;item=first(program).item,note=Dict("use_scope"=>"same-action"),cursor,forecast)
    service=T.ServiceRound()
    arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=true,object_probes=false,service,receipt_goal=marker,program_offers=[program_offer])
    @test arb.choice.source==:base && arb.choice.receipt_goal==marker
    @test any(p->p.source==:program && p.action==arb.choice.action,arb.candidates)
    @test isnothing(arb.program_offer)
    prior=before.observation
    origin=before.event["event_id"]
    action=after.observation.action
    steps=T.projected_trace(plan.cursor)
    policy=Dict{String,Any}("operation"=>"freeze_observed_goal_policy","status"=>"ready",
        "receipt_goal"=>marker,"projected_state"=>plan.cursor.state,"projected_steps_sha256"=>T.semantic_hash(steps))
    proofs=T.adopted_control_proofs(arb.choice,item,origin,policy,nothing)
    @test length(proofs)==2 && Set(p.port for p in proofs)==Set([1,2])
    contracts=T.freeze_question_contracts(arb,item,origin,proofs,nothing)
    @test only(contracts).queries==sort(getproperty.(proofs,:query_ref))
    claims=[q for f in item.forecasts for q in f.claims]
    projected=item.projection_contract
    projection=T.projection_record(projected,last(prior.frames))
    decision=Dict{String,Any}("command_id"=>marker.root_command,"before_ref"=>origin,"action"=>action,
        "effect_declarations"=>claims,"policy"=>policy,"projection"=>projection,"adopted_proofs"=>proofs,
        "question_contracts"=>contracts,"task_arbitration"=>(;arb.choice,arb.baseline,arb.candidates))
    frozen=T.receipt_dispatch_inputs(decision,T.content_hash(T.JSON.json(Vector{UInt8},decision)),origin,nothing,arb.choice)
    portable=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(frozen.choice))))
    @test portable.receipt_goal==marker

    function settle(outcome)
        next=outcome.observation
        final=last(next.frames)
        boundary=T.receipt_query_boundary(prior,next)
        effects=T.observed_effects(before,outcome;meters=context)
        measured=T.measure_joint((model=item.chosen.model.rule,fragments=item.chosen.fragments),final;effects,boundary)
        checks=T.settle_effect_queries!(knowledge,T.receipt_action_item(item;contracts).forecasts,
            final,effects,T.public_components(final);learn=false,boundary,sequence=outcome.event["sequence"])
        settled=T.confirm_goal_step(plan.cursor,next,measured)
        reread=T.check_projection!(knowledge.projections,projected,last(prior.frames),final,effects,measured,();
            frozen=false,previous=prior,next)
        result=merge(policy,Dict("feedback"=>settled.status))
        service_result=T.settle_service!(deepcopy(service),merge(arb,(;contracts)),outcome.event;checks)
        check=Dict("policy"=>result,"projection"=>reread,"action"=>action,"event_ref"=>effects.event_id,
            "effect_query_checks"=>checks,"question_settlement"=>service_result)
        @test all(p->any(q->q.query_ref==p.query_ref && q.status==:supported,checks),proofs)
        fit=T.intervention_fit(check,claims,proofs,portable,contracts,outcome.event;frozen=false,compact=true)
        return (;check,confirmation=fit.control)
    end
    positive=settle(after)
    @test positive.check["policy"]["feedback"]=="achieved"
    @test positive.confirmation==sort(getproperty.(proofs,:query_ref))
    contradicted=deepcopy(after)
    pop!(contradicted.observation.available_actions)
    negative=settle(contradicted)
    @test negative.check["policy"]["feedback"]=="withdrawn_public_transition"
    @test !negative.check["projection"].matching && isempty(negative.confirmation)
    claims=T.freeze_effect_values!(Dict{String,Any}(),item.forecasts)
    for proof in proofs
        claims["control-proof-"*proof.query_ref]=proof
    end
    reads=projection["coverage"].reads
    return (;decision=merge(decision,Dict("policy"=>merge(policy,Dict("steps"=>steps)))),
        prior=source_packet(before).response,actual=source_packet(after).response,
        counterexample=source_packet(contradicted).response,positive,negative,
        prediction=(;event_reads=reads,predicted_values=claims))
end

function check_qualified_joint_successor(knowledge,model,supported,current,context,groups;validation=nothing)
    knowledge=deepcopy(knowledge)
    knowledge.active=[model]
    @test isnothing(model.rule.patch)
    agenda=T.RelationAgenda()
    packets=Dict{String,Any}()
    function record_input!(packet)
        prior=deepcopy(packet)
        root=quantity_snapshot(prior.observation.game_id,prior.event["sequence"]-1,0,last(prior.observation.frames))
        prior.event["before_ref"]=root.event["event_id"]
        packets[root.event["event_id"]]=root
        packets[prior.event["event_id"]]=prior
        return prior
    end
    function add_observation!(pair)
        origin=record_input!(pair[1])
        observed=pair[2]
        packets[observed.event["event_id"]]=observed
        delta=T.observed_effects(origin,observed;meters=context)
        T.observe_relations!(agenda,origin,observed,delta,nothing,NamedTuple[],nothing)
        return delta
    end
    effects=add_observation!(supported)
    before,after=record_input!(current[1]),current[2]
    after.event["command_ref"]=T.command_id(after.event["sequence"])
    observation=before.observation
    history=[2]
    reads(from,cutoff=after.event["sequence"])=T.receipt_successor_reader(
        from,ref->packets[ref].event,e->packets[e["event_id"]],cutoff,1)
    ranking(reader;composing=true)=T.ranked_public_actions(knowledge,observation,history,Dict(),0;
        composing,meters=collect(values(context.bindings)),guard_source=before.event["event_id"],
        confirmation_groups=groups,receipt_successors=reader)
    action=after.observation.action
    item(decision)=only(r for r in decision.ranked if r.action==action)
    @test isnothing(item(ranking(nothing)).projection)
    different_history=quantity_pair(observation.game_id,13,3,copy(last(observation.frames)),copy(last(after.observation.frames)))
    last(different_history[2].observation.frames)[1,1]=13
    add_observation!(different_history)
    reader=reads(agenda)
    ranked=ranking(reader)
    selected=item(ranked)
    @test selected.projection==last(after.observation.frames)
    proof=T.projection_record(selected.projection_contract,last(observation.frames))
    @test proof["receipt_successor"].source==effects.event_id
    @test length(proof["receipt_successor"].sources)==1
    @test length(proof["receipt_control_proofs"])==2
    @test proof["coverage"].next_actions==after.observation.available_actions
    witness=T.parse_json(T.JSON.json(proof["receipt_successor"]))
    @test isnothing(T.replay_receipt_successor(witness,ref->packets[ref],before,after,selected.projection))
    goal=T.PublicPreparation("published-joint-successor",0,observation.available_actions,action,
        (kind=:observed_context,context=T.relation_context(after.observation)),String[],nothing)
    planning_evidence=(;confirmation_groups=groups,receipt_successors=reader)
    plan=T.search_observed_goal(knowledge,observation,history,goal,1,0,after.event["command_ref"];
        meters=collect(values(context.bindings)),effect_evidence=planning_evidence)
    @test !isnothing(plan.cursor)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(plan.cursor))))
    actual=merge(ranked,(;projected_effect_evidence=planning_evidence))
    @test T.live_goal_step(restored,knowledge,actual,observation).reason=="ready"
    step=Dict{String,Any}("action"=>action,"effects"=>T.sequence_effect_record.(effects.effects))
    program=T.LearnedProgram("joint-library","joint-receipt-program",1,[effects.event_id],[step],[],nothing)
    cursor=T.ProgramCursor(program,1,Any[])
    forecast=T.forecast_program(knowledge,observation,history,cursor,0,collect(values(context.bindings)),
        (_,_,_,_)->true,(_,state)->state.frame==last(after.observation.frames),1;
        effect_evidence=planning_evidence,guard_source=before.event["event_id"])
    @test !isnothing(forecast) && length(forecast)==1 &&
        first(forecast).successor.available_actions==after.observation.available_actions
    live=T.live_goal_step(restored,knowledge,actual,observation)
    goal_use=check_receipt_goal_use(knowledge,plan,live.item,before,after,context,forecast,cursor)

    agreed=deepcopy(agenda)
    menu=quantity_pair(observation.game_id,21,2,last(observation.frames),last(after.observation.frames))
    pop!(menu[2].observation.available_actions)
    add_observation!(menu)
    after_menu=reads(agenda,menu[2].event["sequence"]+1)
    @test isnothing(item(ranking(after_menu)).projection)
    @test !isnothing(item(ranking(after_menu;composing=false)).chosen)
    changed=merge(ranking(after_menu),(;projected_effect_evidence=(;receipt_successors=after_menu)))
    @test T.live_goal_step(restored,knowledge,changed,observation).reason=="projected_receipt_successor_changed"
    agenda=agreed
    pixels=quantity_pair(observation.game_id,24,2,copy(last(observation.frames)),copy(last(after.observation.frames)))
    last(pixels[2].observation.frames)[1,1]=13
    add_observation!(pixels)
    @test isnothing(item(ranking(reads(agenda,pixels[2].event["sequence"]+1))).projection)

    if haskey(ENV,"TD_TEST_RECEIPT_SUCCESSOR")
        witnesses=[s for s in values(packets)]
        frozen=T.goal_program_record((;contract="observed_joint_successor",target=nothing,role=nothing,path=forecast,
            continuation=nothing))
        T.atomic_json(ENV["TD_TEST_RECEIPT_SUCCESSOR"],(;proof,frozen,packets=source_packet.(witnesses),
            dispatch=after.event,goal_use,validation))
    end
end

function record_quantity_source!(store,state,pair,context)
    effects=T.observed_effects(pair...;meters=context)
    state.knowledge.observations[effects.event_id]=effects
    source_semantics=T.consume_receipt_pattern(effects.pattern,pair...)
    T.atomic_json(T.store_path(store,"grounding",effects.event_id*".json"),(;source_semantics))
    return T.record_minimum_pattern!(store,state,last(pair).event,(;frozen=false))
end

function adjudicate_quantity_trace!(store,state,pair,trace,source)
    event=last(pair).event
    check=Dict{String,Any}(string(k)=>v for (k,v) in pairs(trace.check))
    decision=trace.decision
    choice=get(get(decision,:task_arbitration,(;)),:choice,(;source=:base,question="unadopted",control=false))
    fit=T.intervention_fit(check,decision.effect_declarations,decision.adopted_proofs,
        choice,get(decision,:question_contracts,()),event;frozen=false,compact=true)
    check_path=T.store_path(store,"checks",trace.event*".json")
    decision_path=T.store_path(store,"decisions",trace.event*".json")
    digest=T.atomic_json(check_path,check;digest=true)
    decision_sha256=T.atomic_json(decision_path,decision;digest=true)
    work=(;fit=merge(fit,(;check=digest)),fit.required_endpoints,source,
        ticket=(;decision_sha256),frozen=false)
    state.intervention_closure.unfinished[trace.event]=work
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state.intervention_closure))))
    restored_work=restored.unfinished[trace.event]
    proof=T.adjudicate_intervention!(store,merge(state,(intervention_closure=restored,)),event,restored_work)
    @test !haskey(restored.unfinished,trace.event) && restored.verdicts[trace.event].verdict==proof.verdict
    return (;proof,check=read(check_path,String),decision=read(decision_path,String),
        grounding=T.read_json(T.store_path(store,"grounding",trace.event*".json"))["source_semantics"])
end

function joint_quantity_withdrawals(knowledge,compound,certificate,dir,limits)
    # Start from a separate frozen snapshot; re-publication must not change
    # the subsequent control test's library, feedback or training set.
    local_copy=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    index=local_copy.dependencies
    id=compound.rule.id
    registration=index.owners[id].origin
    owner=local_copy.constructions.joint_problems[registration.key]
    others=setdiff(owner.joint_consumers,[id])
    @test !isempty(others)
    alternatives=[p["origin"] for p in certificate["selection"]["lineage"]
        if any(peer->p["origin"] ∉ index.owners[peer].reads,others)]
    @test !isempty(alternatives)
    root=first(alternatives)
    T.invalidate_dependents!(index,[root])
    live()=Set(m.rule.id for models in values(first(T.public_model_catalog(local_copy))) for m in models)
    @test id ∉ live() && !isdisjoint(live(),others)
    T.withdraw_joint_publications!(local_copy)
    @test all(m->m.rule.id!=id,local_copy.active)
    @test id ∉ owner.joint_consumers
    remaining=copy(owner.joint_consumers)
    @test !isempty(remaining)
    lost=certificate["compiled"]["definition"]["stable_id"]
    T.invalidate_dependents!(index,[lost])
    same=Set(r for r in remaining if lost in index.owners[r].reads)
    @test !isempty(same) && isdisjoint(same,live())
    T.withdraw_joint_publications!(local_copy)
    @test isdisjoint(owner.joint_consumers,same)
    # Restoring inputs opens a new search, never the old qualification.
    delete!(index.invalid,root)
    delete!(index.invalid,lost)
    mktempdir() do tmp
        second=joinpath(tmp,"rebuild")
        cp(dir,second)
        T.advance_typed_joint_sources!(local_copy,second,limits,256)
        rebuilt=only(m for m in local_copy.active if haskey(index.owners,m.rule.id) &&
            get(index.owners[m.rule.id].origin,:ids,nothing)==registration.ids)
        @test rebuilt.rule.id!=id && rebuilt.rule.id in live() && id in index.invalid
        @test T.active_id(rebuilt)!=T.active_id(compound)
        @test T.mechanism_digest(rebuilt)!=T.mechanism_digest(compound)
        fresh=T.typed_joint_proof(first(rebuilt.rule.effects))
        proof=T.read_json(joinpath(second,"joint-compositions",fresh.certificate*".json"))
        @test proof["selection"]["replaces"]==Dict("owner"=>id,"certificate"=>registration.certificate)
    end
end

@testset "A compound action needs both learned quantities on the same receipt" begin
    game="joint-quantities"
    full=quantity_snapshot(game,0,0,joint_quantity_frame(1,8))
    calibrated=quantity_snapshot(game,1,5,joint_quantity_frame(1,6);previous=full.event["event_id"])
    context=T.MeterContext()
    T.observed_effects(full,calibrated;meters=context)
    sources=[quantity_pair(game,i,previous,joint_quantity_frame(n,5+n),joint_quantity_frame(n+delta,5+n-delta))
        for (i,(previous,delta,n)) in enumerate(((2,1,1),(2,1,2),(3,-1,1),(3,-1,2)))]
    knowledge=T.OnlineKnowledge()
    outputs=Dict{String,T.PublicEffects}()
    for (prior,result) in sources
        output=T.observed_effects(prior,result;meters=context)
        @test output.complete && Set(e.family for e in output.effects)==Set([:count,:measurement])
        outputs[output.event_id]=output
        sample=T.motion_example(prior,result;history=[prior.observation.action["id"]])
        push!(knowledge.trials,T.PublicTrial(sample,output.action,output))
    end
    merge!(knowledge.observations,outputs)
    corpus=T.relation_corpus(sources;observations=outputs)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        base=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(knowledge,corpus,quantity_history(sources,(full,calibrated)),limits;library=base)
        @test length(knowledge.constructions.joint_problems)==1
        @test !any(r->any(e->!isnothing(T.typed_joint_proof(e)),r.effects),knowledge.rules)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        work=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>work) do
            T.advance_output_constructions!(restored,3length(restored.constructions.queue),dir,limits;query_work=256)
        end
        @test 0<work.counters["joint_parent_compilations"]<=work.counters["joint_parent_assignments"]
        @test work.counters["joint_parent_receipt_checks"]==4*work.counters["joint_parent_assignments"]
        println("joint_parent_work=",T.JSON.json(Dict(k=>v for (k,v) in work.counters if startswith(k,"joint_parent"))))
        flush(stdout)
        release=T.current_learning_library(dir)
        compound=first(m for m in restored.active if any(e->!isnothing(T.typed_joint_proof(e)),m.rule.effects))
        composition=T.typed_joint_proof(first(compound.rule.effects))
        certificate=T.read_json(joinpath(dir,"joint-compositions",composition.certificate*".json"))
        @test composition.definitions==Tuple(T.typed_output_interface.(compound.rule.effects))
        @test composition.version==2
        compiled=only(e for e in release.snapshot.entries if e["stable_id"]==composition.definition)
        @test T.typed_joint_image(compound.rule).program==T.render_term(T.Call(composition.definition,T.Slot(0)))
        @test compiled["definition"]["dependencies"]==sort!(collect(composition.definitions))
        @test any(e->e["stable_id"]==composition.definition &&
            e["joint_evidence"]["certificate"]==composition.certificate,release.evidence)
        @test length(composition.sources)==2
        selection=certificate["selection"]
        owner=restored.constructions.joint_problems[selection["problem"]]
        @test selection["eligible"]==owner.order && length(owner.order)==4
        @test selection["compared"][1:2]==getproperty.(composition.sources,:event)
        @test [parent["port"] for parent in selection["lineage"]]==[1,2]
        @test all(p->p["origin"] in getproperty.(restored.rules,:id),selection["lineage"])
        @test all(e->issubset(owner.order,e.output_relation.reads),compound.rule.effects)
        @test all(!isempty(owner.roles[ref]) for ref in owner.order)
        joint_quantity_withdrawals(restored,compound,certificate,dir,limits)
        @test Set(composition.definitions) <= Set(e["stable_id"] for e in release.evidence if haskey(e,"typed_evidence"))
        @test all(s->length(s["output"])==2,certificate["sources"])
        source=first(certificate["sources"])
        altered=deepcopy(release.evidence)
        aliases=filter(e->e["stable_id"]==composition.definition && haskey(e,"joint_evidence"),altered)
        @test length(aliases)>1 && allunique(e["joint_evidence"]["certificate"] for e in aliases)
        # A repeated mathematical replay must not hide a changed certificate,
        # source tuple or program in a later occurrence.
        replay=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>replay) do
            T.verify_constructed_sources(altered,release.signature,release.snapshot.entries)
        end
        @test replay.counters["joint_source_replays"]==1
        @test replay.counters["joint_source_reuses"]==length(aliases)-1
        record=last(aliases)
        ref=record["joint_evidence"]["certificate"]
        record["joint_evidence"]["certificate"]="invalid"
        @test_throws ErrorException T.verify_constructed_sources(altered,release.signature,release.snapshot.entries)
        record["joint_evidence"]["certificate"]=ref
        record["ports"][1]=1
        @test_throws ErrorException T.verify_constructed_sources(altered,release.signature,release.snapshot.entries)
        record["ports"][1]=0
        record["joint_evidence"]["samples"][1]["row"]=reverse(source["row"])
        @test_throws ErrorException T.verify_constructed_sources(altered,release.signature,release.snapshot.entries)
        # The published callable can supply a projected relation without an EffectModel.
        signature=deepcopy(release.signature)
        registry,_=T.registry_from(signature,release.snapshot.entries)
        call=(term=T.Call(composition.definition,T.Slot(0)),sort=registry[composition.definition]["output"])
        projection=T.relation_project!(signature,call,[1])
        image=(;signature,program=T.render_term(projection.term),library=release.snapshot.entries)
        inputs=[(;name=r["name"],rows=Tuple.(r["rows"]),complete=r["complete"]) for r in source["inputs"]]
        projected=T.execute_joint_output(image,inputs,source["before"])
        @test projected.role==:prediction && T.singleton_output_row(projected)==(last(source["row"]),)

        dirty=joint_quantity_frame(2,5)
        dirty[3,3]=13
        partial=quantity_pair(game,7,2,joint_quantity_frame(1,6),dirty)
        held=quantity_pair(game,8,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        next=quantity_pair(game,9,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        validated=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(restored))))
        held_ref=last(held).event["event_id"]
        training_group=compound.rule.training_event
        training=Dict(entry.event["event_id"]=>entry.event["event_id"]
            for pair in [(full,calibrated);sources] for entry in pair)
        validation_groups=copy(training)
        for pair in (held,partial,next), entry in pair
            validation_groups[entry.event["event_id"]]=entry.event["event_id"]
        end
        check_event=last(next).event["event_id"]
        @test T.outside_confirmation_sources(validation_groups,check_event,keys(training))
        incomplete=delete!(copy(validation_groups),training_group)
        @test !T.outside_confirmation_sources(incomplete,check_event,keys(training))
        validation_groups[held_ref]=training_group
        @test !T.outside_confirmation_sources(validation_groups,held_ref,keys(training))
        training_repeat=quantity_control_validation!(validated,compound,held,context,validation_groups;
            confirmation=(group=training_group,action=Dict("id"=>1)))
        @test isempty(training_repeat.gains) && isempty(training_repeat.proofs)
        @test only(values(training_repeat.answers))==(:pending,:effect_control_training_group)
        unread_validation=quantity_control_validation!(validated,compound,partial,context,validation_groups)
        @test isempty(unread_validation.gains) && isempty(unread_validation.proofs)
        @test only(values(unread_validation.answers))==(:pending,:effect_control_unread)
        record_successor=haskey(ENV,"TD_TEST_RECEIPT_SUCCESSOR")
        independent_validation=quantity_control_validation!(validated,compound,next,context,validation_groups;record=record_successor)
        @test isempty(independent_validation.proofs)
        @test only(values(independent_validation.answers))==(:resolved,:effect_control_validated)
        @test count(g->!isnothing(g.current) && g.current.event==independent_validation.event,
            independent_validation.gains)>=2
        following=quantity_pair(game,17,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        for entry in following
            validation_groups[entry.event["event_id"]]=entry.event["event_id"]
        end
        check_qualified_joint_successor(validated,compound,next,following,context,validation_groups;
            validation=record_successor ? independent_validation.decision : nothing)
        adopted=quantity_control_validation!(validated,compound,following,context,validation_groups)
        @test isempty(adopted.answers) && length(adopted.proofs)==2
        @test all(p->p.control_validation.event==independent_validation.event,adopted.proofs)

        # An earlier public receipt is in the training provenance of the meter
        # port alone. A matching repeat must keep the earlier common grant.
        one_source=quantity_pair(game,5,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        one_ref=last(one_source).event["event_id"]
        with_local_reads=map(compound.rule.effects) do effect
            effect.family==:measurement || return effect
            relation=effect.output_relation
            T.bind_open_output(effect,merge(relation,(reads=union(relation.reads,[one_ref]),)))
        end
        local_rule=T.replace_open_outputs(compound.rule,with_local_reads)
        local_model=T.ActiveMechanism(local_rule,compound.condition,compound.counterexamples,compound.unknown,compound.meter_scopes)
        local_memory=deepcopy(restored)
        local_memory.active=[local_model]
        mixed=quantity_pair(game,18,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        renewed=quantity_pair(game,19,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        used_after=quantity_pair(game,20,2,joint_quantity_frame(1,6),joint_quantity_frame(2,5))
        joint_groups=copy(training)
        for pair in (one_source,next,mixed,renewed,used_after), entry in pair
            joint_groups[entry.event["event_id"]]=entry.event["event_id"]
        end
        joint_groups[last(mixed).event["event_id"]]=one_ref
        grant=quantity_control_validation!(local_memory,local_model,next,context,joint_groups;offer=false,record=true)
        @test isempty(grant.proofs) && length(grant.gains)>=2
        old_memory=deepcopy(local_memory)
        good=quantity_control_validation!(local_memory,local_model,mixed,context,joint_groups;offer=false,record=true)
        old=quantity_control_validation!(old_memory,local_model,mixed,context,joint_groups;
            offer=false,record=true,joint_control_receipt=false)
        actual_queries=Set(p.query_ref for p in good.proofs)
        check_queries=[q for q in good.decision.effect_declarations if q.query_ref in actual_queries]
        @test length(check_queries)==2
        @test count(q->T.outside_confirmation_sources(joint_groups,good.event,T.control_training_reads(q)),check_queries)==1
        @test all(r->r.status==:supported,(r for r in good.check.effect_query_checks if r.query_ref in actual_queries))
        function grants(memory)
            return Set(memory.query_feedback[(q.definition,q.qualification)].control_validation.event for q in check_queries)
        end
        @test grants(local_memory)==Set([grant.event]) && grants(old_memory)==Set([grant.event,old.event])
        local_memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(local_memory))))
        persisted=quantity_control_validation!(local_memory,local_model,renewed,context,joint_groups;offer=false,record=true)
        @test length(persisted.proofs)==2 && all(p->p.control_validation.event==grant.event,persisted.proofs)
        @test grants(local_memory)==Set([persisted.event])
        later_use=quantity_control_validation!(local_memory,local_model,used_after,context,joint_groups;offer=false,record=true)
        @test length(later_use.proofs)==2 && all(p->p.control_validation.event==persisted.event,later_use.proofs)
        @test isempty(persisted.gains) && isempty(later_use.gains)
        blocked=joint_quantity_frame(1,6)
        blocked[3,3]=13
        groups=T.public_components(blocked)
        unresolved=T.evaluate_joint_rule(compound.rule,blocked,groups,T.enclosure_pairs(groups),Dict("id"=>1);
            meters=collect(values(context.bindings)),history=[2],before_ref="joint-before-unread")
        @test unresolved.truth==T.unknown_truth
        @test all(p->!hasproperty(p,:joint_prediction),unresolved.fragments)
        unread=quantity_trace(restored,compound,partial,context;ranked=true)
        @test all(r->r.joint_status==:unresolved,unread.check.effect_query_checks)
        @test all(q->!haskey(restored.query_feedback,(q.definition,q.qualification)),unread.decision.effect_declarations)
        confirmed=quantity_trace(restored,compound,held,context;ranked=true)
        @test all(r->r.joint_status==:established,confirmed.check.effect_query_checks)
        @test Set(r.channel for r in confirmed.check.effect_query_checks if r.status==:supported)==Set(T.scope_key.(confirmed.predicted))
        @test Dict(p.family=>p.expected for p in confirmed.predicted)==Dict(:measurement=>5,:count=>2)
        for part in confirmed.predicted
            @test T.effect_role_query(part.family,T.effect_role(part))==
                (channel=T.scope_key(part),binding=T.semantic_hash(T.program_input(part)))
        end
        declared=confirmed.decision.effect_declarations
        @test all(q->q.joint_prediction.definition==composition.definition,declared)
        @test all(r->r.joint_row==first(declared).joint_prediction.row,confirmed.check.effect_query_checks)
        prior=first(next)
        # Leave the original compound model in the normal action ranking with all its qualifications.
        item=only(r for r in T.ranked_public_actions(restored,prior.observation,[2],Dict(),0;
            meters=collect(values(context.bindings)),guard_source=prior.event["event_id"]).ranked if r.action["id"]==1)
        eligible=only(s for s in item.effect_sources if s.model.rule.id==compound.rule.id)
        @test Set(keys(eligible.proofs))==Set(T.scope_key.(confirmed.predicted))
        @test all(q->confirmed.event in q.reads,values(eligible.proofs))
        used=quantity_trace(restored,compound,next,context;ranked=true)
        wrong=quantity_pair(game,10,2,joint_quantity_frame(1,6),joint_quantity_frame(2,4))
        # The third comparison has exactly the first positive's before
        # state and predecessor but a different result. A forecast cannot
        # erase an applicable counterexample by excluding it from training.
        prior,bad=wrong
        sample=T.motion_example(prior,bad;history=[2])
        effects=T.observed_effects(prior,bad;meters=deepcopy(context))
        conflicting=T.PublicTrial(sample,effects.action,effects)
        reviewed=T.fit_joint_condition(compound.rule,[restored.trials[1:2];conflicting],limits)
        @test sample.event_id in reviewed.counterexamples
        @test !T.joint_condition_covers(reviewed)
        contradicted=quantity_trace(restored,compound,wrong,context;ranked=true)
        @test all(r->r.joint_status==:refuted,contradicted.check.effect_query_checks)
        @test any(r->r.status==:supported && r.raw_value==2,contradicted.check.effect_query_checks)
        @test any(r->r.status==:refuted && r.raw_value==4,contradicted.check.effect_query_checks)
        @test only(contradicted.check.joint_output_gains).row==(4,2)
        incomplete=quantity_pair(game,11,2,joint_quantity_frame(1,6),dirty)
        alternative=quantity_pair(game,12,2,joint_quantity_frame(1,6),joint_quantity_frame(2,4))
        separate=quantity_pair(game,13,2,joint_quantity_frame(1,6),joint_quantity_frame(3,4))
        crossed=quantity_pair(game,14,2,joint_quantity_frame(1,6),joint_quantity_frame(3,5))
        repeat=quantity_pair(game,15,2,joint_quantity_frame(1,6),joint_quantity_frame(3,5))
        unrelated=quantity_pair(game,16,3,joint_quantity_frame(1,6),joint_quantity_frame(0,7))
        seen_pixels=quantity_pair(game,6,3,joint_quantity_frame(1,6),joint_quantity_frame(3,5))
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(restored))))
        compound=only(m for m in restored.active if m.rule.id==compound.rule.id)
        function rank_before(pair)
            prior=first(pair)
            T.ranked_public_actions(restored,prior.observation,[2],Dict(),0;
                meters=collect(values(context.bindings)),guard_source=prior.event["event_id"])
        end
        rank=rank_before(incomplete)
        offer=only(q for q in T.open_effect_questions(rank,restored.query_feedback)
            if get(q,:reason,nothing)=="test_joint_effect_output")
        @test offer.definition==composition.definition
        incomplete_item=only(r for r in rank.ranked if r.action["id"]==1)
        contested=Set(q.channel for f in incomplete_item.forecasts if f.choice.model.id==compound.rule.id for q in f.claims)
        @test length(contested)==2
        @test isnothing(incomplete_item.chosen) || (incomplete_item.chosen.model.rule.id!=compound.rule.id &&
            isdisjoint(keys(incomplete_item.chosen.expected),contested))
        service=T.ServiceRound()
        partial_joint=quantity_trace(restored,compound,incomplete,context;ranked=true,service)
        @test all(r->r.joint_status==:unresolved && isnothing(r.joint_row),partial_joint.check.effect_query_checks)
        @test any(q->q.status==:pending && q.reason==:requires_further_evidence,
            partial_joint.check.question_settlement.questions)
        @test any(q->get(q,:identity,nothing)==offer.identity,T.open_effect_questions(rank_before(alternative),restored.query_feedback))
        supported_joint=quantity_trace(restored,compound,alternative,context;ranked=true,service)
        @test all(r->r.joint_status==:established && r.joint_port_status==:supported && r.status==:unknown,
            supported_joint.check.effect_query_checks)
        @test any(q->q.status==:resolved && q.reason==:joint_output_observed,supported_joint.check.question_settlement.questions)
        @test !any(q->get(q,:identity,nothing)==offer.identity,T.open_effect_questions(rank_before(separate),restored.query_feedback))

        # Update one tuple at a time. The new row qualifies both marginal values of the crossed outcome.
        fresh_joint=quantity_trace(restored,compound,separate,context;ranked=true)
        @test all(r->r.joint_status==:refuted,fresh_joint.check.effect_query_checks)
        frozen_joint=quantity_trace(restored,compound,crossed,context;ranked=true,learn=false)
        @test !hasproperty(frozen_joint.check,:joint_output_gains)
        final_joint=quantity_trace(restored,compound,crossed,context;ranked=true,service)
        before_crossed=first(final_joint.decision.effect_declarations).joint_prediction
        @test getproperty.(before_crossed.alternatives,:row)==[(4,2),(4,3),(5,2)]
        @test all(r->r.joint_status==:refuted && r.joint_port_status==:supported && r.joint_row==(5,3),
            final_joint.check.effect_query_checks)
        @test any(q->q.status==:resolved && q.reason==:joint_output_refuted,final_joint.check.question_settlement.questions)
        @test Set(r.event for r in before_crossed.alternatives)==Set([confirmed.event,contradicted.event,fresh_joint.event])
        confirmed_new=quantity_trace(restored,compound,repeat,context;ranked=true)
        @test all(r->r.joint_status==:established,confirmed_new.check.effect_query_checks)
        @test length(first(confirmed_new.decision.effect_declarations).joint_prediction.alternatives)==4
        @test all(t->!hasproperty(t.check,:joint_output_gains),
            [unread,confirmed,used,partial_joint,supported_joint,confirmed_new])
        gain=only(final_joint.check.joint_output_gains)
        @test gain.previous==before_crossed.revision && gain.row==(5,3)
        @test gain.revision==first(confirmed_new.decision.effect_declarations).joint_prediction.revision
        @test gain.queries==sort!([q.query_ref for q in final_joint.decision.effect_declarations])
        @test Set(only(c.queries for c in final_joint.decision.question_contracts if c.reason=="test_joint_effect_output"))<=Set(gain.queries)
        independent=quantity_trace(restored,compound,unrelated,context;ranked=true)
        @test all(q->!hasproperty(q.joint_prediction,:alternatives),independent.decision.effect_declarations)
        @test first(independent.decision.effect_declarations).joint_prediction.scope!=before_crossed.scope
        store=T.RunStore(joinpath(dir,"closure"))
        state=(;knowledge=restored,relations=(;transitions=T.TransitionMemory()),intervention_closure=T.InterventionClosure())
        seed=record_quantity_source!(store,state,seen_pixels,context)
        @test seed.learned
        source=record_quantity_source!(store,state,crossed,context)
        @test !source.learned && source.prior==last(seen_pixels).event["event_id"]
        learned=adjudicate_quantity_trace!(store,state,crossed,final_joint,source)
        @test learned.proof.verdict=="L" && learned.proof.joint_output_gains==[gain] && isempty(learned.proof.control)
        source=record_quantity_source!(store,state,repeat,context)
        repeated=adjudicate_quantity_trace!(store,state,repeat,confirmed_new,source)
        @test !source.learned && repeated.proof.verdict=="F" && !hasproperty(repeated.proof,:joint_output_gains)
        if haskey(ENV,"TD_TEST_TYPED_JOINT")
            pairs=[sources;[seen_pixels,partial,held,next,wrong,incomplete,alternative,separate,crossed,repeat,unrelated]]
            records=[source_packet(x) for x in [[full,calibrated];[p for pair in pairs for p in pair]]]
            published=[e for e in release.evidence if get(e,"stable_id",nothing) in composition.definitions]
            qualified=[q.query_ref for q in values(eligible.proofs)]
            selected=isnothing(item.chosen) ? nothing : item.chosen.model.rule.id
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            certificates=Dict(ref=>T.read_json(joinpath(dir,"joint-compositions",ref*".json"))
                for ref in [r["joint_evidence"]["certificate"] for r in release.evidence if haskey(r,"joint_evidence")])
            joint_control=(;groups=joint_groups,traces=[grant,good,persisted,later_use],
                packets=[source_packet(p) for pair in [one_source,mixed,renewed,used_after] for p in pair])
            @test allunique(r.event["event_id"] for r in [records;joint_control.packets])
            T.atomic_json(ENV["TD_TEST_TYPED_JOINT"],(;composition,certificate,certificates,published,packets=records,
                traces=[unread,confirmed,used,contradicted],qualified,selected,publication,
                alternatives=[partial_joint,supported_joint,fresh_joint,final_joint,confirmed_new,independent],
                frozen_joint,closures=[learned,repeated],joint_control,
                seed_grounding=T.read_json(T.store_path(store,"grounding",last(seen_pixels).event["event_id"]*".json"))["source_semantics"]))
        end
    end
end

function mixed_joint_frame(count,span,rise,marker;shift=(0,0),pigment=1,unread=false)
    frame=zeros(UInt8,16,24)
    x,y=3,5
    dx,dy=shift
    frame[y+dy,x+dx:x+dx+1].=pigment
    frame[y+rise:y+rise+2,x+span].=marker
    for (xx,yy) in ((2,12),(6,12),(10,12),(2,15))[1:count]
        frame[yy,xx]=3
    end
    if unread
        if shift==(0,0)
            frame[y,x+1]=12
        else
            frame[9,17:18].=pigment
        end
    end
    return frame
end

function check_mixed_joint_output(family)
    game="joint-"*String(family)
    action_before=2
    model_output(span,rise,marker)=family==:translation ? (span+(marker==4 ? 2 : 4),rise) : marker
    render(n,span,rise,marker,value;unread=false)=family==:translation ?
        mixed_joint_frame(n,span,rise,marker;shift=value,unread) : mixed_joint_frame(n,span,rise,marker;pigment=value,unread)
    sources=[quantity_pair(game,i,previous,mixed_joint_frame(n,span,rise,marker),
        render(n+delta,span,rise,marker,model_output(span,rise,marker)))
        for (i,(n,span,rise,marker,previous,delta)) in enumerate(((1,4,1,4,2,1),(2,5,2,6,2,1),
            (1,5,2,6,3,-1),(2,4,1,4,3,-1)))]
    knowledge=T.OnlineKnowledge()
    context=T.MeterContext()
    for (prior,result) in sources
        output=T.observed_effects(prior,result;meters=context)
        @test output.complete && Set(e.family for e in output.effects)==Set([family,:count])
        sample=T.motion_example(prior,result;history=[prior.observation.action["id"]])
        knowledge.observations[output.event_id]=output
        push!(knowledge.trials,T.PublicTrial(sample,output.action,output))
    end
    corpus=T.relation_corpus(sources;observations=knowledge.observations)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(knowledge,corpus,quantity_history(sources),limits;library)
        @test length(knowledge.constructions.joint_problems)==1
        T.advance_output_constructions!(knowledge,4length(knowledge.constructions.queue),dir,limits;query_work=256)
        parents=Set(only(r.effects).family for r in knowledge.rules if length(r.effects)==1 &&
            !isnothing(T.typed_output_interface(only(r.effects))))
        @test Set([family,:count]) ⊆ parents
        compound=first(m for m in knowledge.active if !isnothing(T.typed_joint_image(m.rule)))
        composition=T.typed_joint_proof(first(compound.rule.effects))
        widths=[m.family==:translation ? 2 : 1 for m in compound.rule.effects]
        @test composition.widths==widths
        span,rise,marker=4,1,4
        expected=model_output(span,rise,marker)
        alternative=family==:translation ? (8,2) : 9
        before=mixed_joint_frame(1,span,rise,marker)
        pair(i,n,value;unread=false)=quantity_pair(game,i,action_before,before,
            render(n,span,rise,marker,value;unread))
        first_pair=pair(5,2,expected)
        second_pair=pair(6,3,alternative)
        incomplete_pair=pair(7,3,alternative;unread=true)
        crossed_pair=pair(8,3,expected)
        repeated_pair=pair(9,3,expected)
        control=quantity_trace(knowledge,compound,first_pair,context;ranked=true)
        @test all(r->r.joint_status==:established,control.check.effect_query_checks)
        first_forecast=first(control.decision.effect_declarations).joint_prediction
        @test length(first_forecast.row)==sum(widths) && hasproperty(first_forecast,:scope)
        observed=quantity_trace(knowledge,compound,second_pair,context;ranked=true)
        @test all(r->r.joint_status==:refuted,observed.check.effect_query_checks)
        @test hasproperty(observed.check,:joint_output_gains)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        compound=only(m for m in restored.active if m.rule.id==compound.rule.id)
        missing=quantity_trace(restored,compound,incomplete_pair,context;ranked=true)
        @test all(r->r.joint_status==:unresolved && isnothing(r.joint_row),missing.check.effect_query_checks)
        @test any(r->startswith(r.channel,string(family,"-")) && !r.observable,missing.check.effect_query_checks)
        @test !hasproperty(missing.check,:joint_output_gains)
        crossed=quantity_trace(restored,compound,crossed_pair,context;ranked=true,service=T.ServiceRound())
        @test all(r->r.joint_status==:refuted && r.joint_port_status==:supported,crossed.check.effect_query_checks)
        @test any(q->q.status==:resolved && q.reason==:joint_output_refuted,crossed.check.question_settlement.questions)
        crossed_prediction=first(crossed.decision.effect_declarations).joint_prediction
        @test length(crossed_prediction.alternatives)==2 && crossed_prediction.scope==first_forecast.scope
        gain=only(crossed.check.joint_output_gains)
        @test gain.previous==crossed_prediction.revision
        repeated=quantity_trace(restored,compound,repeated_pair,context;ranked=true)
        @test all(r->r.joint_status==:established,repeated.check.effect_query_checks)
        @test !hasproperty(repeated.check,:joint_output_gains)
        @test first(repeated.decision.effect_declarations).joint_prediction.revision==gain.revision
        pairs=[first_pair,second_pair,incomplete_pair,crossed_pair,repeated_pair]
        traces=[control,observed,missing,crossed,repeated]
        if family==:translation
            third=pair(10,2,(first(expected),last(alternative)))
            crossed_coordinates=quantity_trace(restored,compound,third,context;ranked=true)
            @test all(r->r.joint_status==:refuted,crossed_coordinates.check.effect_query_checks)
            @test all(r->r.joint_port_status==:refuted && r.raw_value==(first(expected),last(alternative)),
                filter(r->startswith(r.channel,"translation-"),crossed_coordinates.check.effect_query_checks))
            push!(pairs,third)
            push!(traces,crossed_coordinates)
        end
        release=T.current_learning_library(dir)
        publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
        certificate=T.read_json(joinpath(dir,"joint-compositions",composition.certificate*".json"))
        packets=source_packet.([quantity_prefix(sources);[p for pair in [sources;pairs] for p in pair]])
        certificates=Dict(ref=>T.read_json(joinpath(dir,"joint-compositions",ref*".json"))
            for ref in [e["joint_evidence"]["certificate"] for e in release.evidence if haskey(e,"joint_evidence")])
        @test certificates[composition.certificate]==certificate
        return (;family,composition,certificate,certificates,publication,packets,traces)
    end
end

@testset "Mixed joint outcomes retain whole typed port projections" begin
    motion=check_mixed_joint_output(:translation)
    pigment=check_mixed_joint_output(:pigment)
    if haskey(ENV,"TD_TEST_MIXED_JOINT")
        T.atomic_json(ENV["TD_TEST_MIXED_JOINT"],(;motion,pigment))
    end
end

function bound_visual_frame(span,rise,marker,paint_marker;shift=(0,0),pigment=2)
    frame=zeros(UInt8,18,27)
    dx,dy=shift
    frame[5+dy,3+dx:4+dx].=1
    frame[5+rise:7+rise,3+span].=marker
    frame[12:13,4].=pigment
    frame[13,9:11].=paint_marker
    return frame
end

@testset "Published visual parents read distinct roles of one scene" begin
    game="joint-visual-roles"
    sources=[quantity_pair(game,i,previous,bound_visual_frame(span,rise,marker,paint_marker),
                 bound_visual_frame(span,rise,marker,paint_marker;shift=(span+(marker==4 ? 2 : 4),rise),pigment=paint_marker))
             for (i,(span,rise,marker,paint_marker,previous)) in enumerate(((4,1,4,7,2),(5,2,6,7,3),
                 (4,1,4,9,3),(5,2,6,9,2)))]
    knowledge=T.OnlineKnowledge()
    context=T.MeterContext()
    for (prior,result) in sources
        output=T.observed_effects(prior,result;meters=context)
        @test output.complete && Set(e.family for e in output.effects)==Set([:translation,:pigment])
        sample=T.motion_example(prior,result;history=[prior.observation.action["id"]])
        knowledge.observations[output.event_id]=output
        push!(knowledge.trials,T.PublicTrial(sample,output.action,output))
    end
    corpus=T.relation_corpus(sources;observations=knowledge.observations)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(knowledge,corpus,quantity_history(sources),limits;library)
        @test length(knowledge.constructions.joint_problems)==1
        T.advance_output_constructions!(knowledge,4length(knowledge.constructions.queue),dir,limits;query_work=256)
        compound=first(m for m in knowledge.active if !isnothing(T.typed_joint_image(m.rule)))
        composition=T.typed_joint_proof(first(compound.rule.effects))
        @test composition.version==3
        image=T.typed_joint_image(compound.rule)
        @test image.definition["definition"]["parameter_sorts"]==["SceneBefore","SceneBefore"]
        @test [arg["args"] for arg in image.definition["definition"]["body"]["args"]]==[[T.wire_parameter(0)],[T.wire_parameter(1)]]

        certificate=T.read_json(joinpath(dir,"joint-compositions",composition.certificate*".json"))
        source=first(certificate["sources"])
        inputs=[(;slot=r["slot"],name=r["name"],rows=Tuple.(r["rows"]),complete=r["complete"]) for r in source["inputs"]]
        operands=filter(r->r.name=="open-role-pair",inputs)
        @test getproperty.(operands,:slot)==[0,1] && operands[1].rows!=operands[2].rows
        before_ref=source["before"]
        direct=T.execute_joint_output(image,inputs,before_ref)
        @test T.singleton_output_row(direct)==Tuple(source["row"])
        @test !T.execute_joint_output(image,filter(r->r.slot==0,inputs),before_ref).domain_complete
        outside=[merge(first(inputs),(slot=2,));inputs[2:end]]
        @test_throws ErrorException T.execute_joint_output(image,outside,before_ref)
        evaluation=T.RelationEvaluation(direct.scope,Dict(before_ref=>0),1;role_slots=2)
        for r in inputs
            T.bind_prediction_input!(evaluation,image,r.name,r.rows;public_ref=before_ref,complete=r.complete,slot=r.slot)
        end
        run=T.relation_execution(image.program,evaluation,image.signature;slots=["SceneBefore","SceneBefore"],
            library=image.library,purpose=:prediction)
        @test T.advance_relation_execution!(run,evaluation,1).status==:incomplete
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;run,evaluation)))))
        resumed=T.advance_relation_execution!(restored.run,restored.evaluation,256).table
        @test T.singleton_output_row(resumed)==Tuple(source["row"])
        @test T.relation_support(restored.evaluation,resumed.rows[Tuple(source["row"])]).events==Set([before_ref])

        before=bound_visual_frame(4,1,4,7)
        pair(i,shift,pigment)=quantity_pair(game,i,2,before,bound_visual_frame(4,1,4,7;shift,pigment))
        held=pair(5,(6,1),7)
        alternative=pair(6,(8,2),9)
        crossed=pair(7,(6,1),9)
        repeated=pair(8,(6,1),9)
        first_read=quantity_trace(knowledge,compound,held,context;ranked=true)
        @test all(r->r.joint_status==:established,first_read.check.effect_query_checks)
        second_read=quantity_trace(knowledge,compound,alternative,context;ranked=true)
        @test all(r->r.joint_status==:refuted,second_read.check.effect_query_checks)
        @test length(second_read.check.joint_output_gains)==1
        crossed_read=quantity_trace(knowledge,compound,crossed,context;ranked=true,service=T.ServiceRound())
        @test all(r->r.joint_status==:refuted && r.joint_port_status==:supported,crossed_read.check.effect_query_checks)
        @test any(r->r.reason==:joint_output_refuted,crossed_read.check.question_settlement.questions)
        revisited=quantity_trace(knowledge,compound,repeated,context;ranked=true)
        @test all(r->r.joint_status==:established,revisited.check.effect_query_checks)
        @test first(revisited.decision.effect_declarations).joint_prediction.revision==only(crossed_read.check.joint_output_gains).revision
        if haskey(ENV,"TD_TEST_BOUND_JOINT")
            release=T.current_learning_library(dir)
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            certificates=Dict(ref=>T.read_json(joinpath(dir,"joint-compositions",ref*".json"))
                for ref in [r["joint_evidence"]["certificate"] for r in release.evidence if haskey(r,"joint_evidence")])
            packets=source_packet.([quantity_prefix(sources);
                [p for pair in [sources;[held,alternative,crossed,repeated]] for p in pair]])
            T.atomic_json(ENV["TD_TEST_BOUND_JOINT"],(;composition,certificate,certificates,publication,packets,
                traces=[first_read,second_read,crossed_read,revisited]))
        end
    end
end

function many_port_frame(count,span,rise,marker,paint_marker;shift=(0,0),pigment=2,meter=nothing,split=false)
    frame=bound_visual_frame(span,rise,marker,paint_marker;shift,pigment)
    for (x,y) in ((2,16),(6,16),(10,16),(14,16),(18,16))[1:count]
        frame[y,x]=3
    end
    if !isnothing(meter)
        frame[2:5,16:25].=8
        for i in 1:8
            frame[3:4,16+i].=i<=meter ? 11 : 6
        end
    end
    split && (frame[13,4]=12)
    return frame
end

function check_unseen_joint_class(knowledge,compound,context,directory,limits,game,include_meter)
    meter(n)=include_meter ? n : nothing
    example(i,n;split=false)=quantity_pair(game,i,4,many_port_frame(n,4,1,4,7;meter=meter(5+n)),
        many_port_frame(n+2,4,1,4,7;shift=(6,1),pigment=7,meter=meter(3+n),split))
    partial=example(14,1;split=true)
    first_pair,second_pair,held=example(15,1),example(16,2),example(17,3)
    original=T.typed_joint_proof(first(compound.rule.effects))
    old_tasks=Set(keys(knowledge.constructions.tasks))
    old_joint=Set(keys(knowledge.constructions.joint_problems))
    meters=collect(values(context.bindings))
    function measure(k,service,pair)
        prior,result=pair
        before=prior.event["event_id"]
        result.event["command_ref"]="observe-joint-"*result.event["event_id"]
        ranking=T.ranked_public_actions(k,prior.observation,[4],Dict(),0;guard_source=before,meters)
        item=only(r for r in ranking.ranked if r.action==result.observation.action)
        offers=[q for q in T.open_effect_questions(ranking,k.query_feedback)
            if get(q,:reason,nothing)=="observe_unseen_joint_output_class" && q.output_observation.certificate==original.certificate]
        probe=only(offers).output_observation
        @test length(probe.ports)==length(original.definitions)
        @test Set(p.family for p in probe.ports if !isnothing(p.cell))==(include_meter ? Set([:count,:measurement]) : Set([:count]))
        ar=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,open_questions=offers,service)
        contracts=T.freeze_question_contracts(ar,item,before,NamedTuple[],nothing)
        c=only(c for c in contracts if hasproperty(c,:output_observation))
        @test c.question in ar.served && any(p->p.question==c.question && p.ready && !p.control,ar.candidates)
        out=T.observed_effects(prior,result;meters=deepcopy(context))
        sample=T.motion_example(prior,result;history=[4])
        push!(k.trials,T.PublicTrial(sample,out.action,out))
        boundary=T.receipt_query_boundary(prior.observation,result.observation)
        compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(T.receipt_action_item(item;contracts)))))
        gains=NamedTuple[]
        answers=T.settle_output_observations!(k,compact,contracts,prior,result,out,
            T.public_components(last(result.observation.frames)),boundary,directory;gains)
        settlement=T.settle_service!(service,merge(ar,(;contracts)),result.event;observations=(;output_observations=answers))
        answer=only(q for q in settlement.questions if q.question==c.question)
        decision=(;task_arbitration=(;ar.choice,ar.candidates,ar.served),question_contracts=contracts)
        prediction=(;predicted_values=Dict("question-"*r.question=>r for r in contracts),event_reads=unique([before;probe.reads]))
        closure=observation_closure(k,prior,result,out,ar,contracts,settlement,gains,decision)
        return (;probe,answer,prediction,closure...)
    end
    service=T.ServiceRound()
    absent=measure(knowledge,service,partial)
    @test absent.answer.status==:pending && isnothing(absent.answer.output_answer.value)
    @test [p.family for (p,v) in zip(absent.probe.ports,absent.answer.output_answer.ports) if isnothing(v)]==[:pigment]
    @test isempty(knowledge.constructions.output_observations)
    a=measure(knowledge,service,first_pair)
    @test a.answer.status==:resolved && !any(isnothing,a.answer.output_answer.ports)
    @test Set(keys(knowledge.constructions.tasks))==old_tasks && Set(keys(knowledge.constructions.joint_problems))==old_joint
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;knowledge,service)))))
    b=measure(restored.knowledge,restored.service,second_pair)
    @test b.answer.status==:resolved && b.probe.scope==a.probe.scope && b.probe.previous==[a.answer.event]
    learned=restored.knowledge
    key=only(setdiff(Set(keys(learned.constructions.joint_problems)),old_joint))
    owner=learned.constructions.joint_problems[key]
    @test owner.order==[getproperty.(original.sources,:event);a.answer.event;b.answer.event]
    @test count(p->!isnothing(p.task),owner.refinement.parents)==(include_meter ? 2 : 1)
    T.advance_output_constructions!(learned,7length(learned.constructions.queue),directory,limits;query_work=256)
    updated=first(m for m in learned.active if get(something(T.typed_joint_proof(first(m.rule.effects)),(;)),:problem,nothing)==key)
    composition=T.typed_joint_proof(first(updated.rule.effects))
    @test getproperty.(composition.sources,:event)==owner.order
    trace=quantity_trace(learned,updated,held,context;ranked=true)
    @test all(r->r.joint_status==:established,trace.check.effect_query_checks)
    @test only(p.expected for p in trace.predicted if p.family==:count)==5
    include_meter && (@test only(p.expected for p in trace.predicted if p.family==:measurement)==6)
    return (;composition,attempts=[absent,a,b],trace,packets=[source_packet(p) for pair in [partial,first_pair,second_pair,held] for p in pair])
end

function check_many_joint_ports(nports)
    game="joint-$(nports)-ports"
    include_meter=nports==4
    displayed(value)=include_meter ? value : nothing
    context=T.MeterContext()
    calibration=if include_meter
        full=quantity_snapshot(game,0,0,many_port_frame(1,4,1,4,7;meter=8))
        calibrated=quantity_snapshot(game,1,5,many_port_frame(1,4,1,4,7;meter=6);previous=full.event["event_id"])
        T.observed_effects(full,calibrated;meters=context)
        (full,calibrated)
    else
        ()
    end
    sources=[quantity_pair(game,i,previous,many_port_frame(n,span,rise,marker,paint;meter=displayed(5+n)),
        many_port_frame(n+delta,span,rise,marker,paint;shift=(span+(marker==4 ? 2 : 4),rise),
            pigment=paint,meter=displayed(5+n-delta)))
        for (i,(n,span,rise,marker,paint,previous,delta)) in enumerate(((1,4,1,4,7,2,1),
            (2,5,2,6,7,3,-1),(1,4,1,4,9,3,-1),(2,5,2,6,9,2,1)))]
    families=Set([:translation,:pigment,:count])
    include_meter && push!(families,:measurement)
    knowledge=T.OnlineKnowledge()
    for (prior,result) in sources
        output=T.observed_effects(prior,result;meters=context)
        @test output.complete && Set(e.family for e in output.effects)==families
        sample=T.motion_example(prior,result;history=[prior.observation.action["id"]])
        knowledge.observations[output.event_id]=output
        push!(knowledge.trials,T.PublicTrial(sample,output.action,output))
    end
    corpus=T.relation_corpus(sources;observations=knowledge.observations)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        base=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(knowledge,corpus,quantity_history(sources,calibration),limits;library=base)
        @test length(knowledge.constructions.joint_problems)==1
        T.advance_output_constructions!(knowledge,4length(knowledge.constructions.queue),dir,limits;query_work=256)
        parents=Set(only(r.effects).family for r in knowledge.rules if length(r.effects)==1 &&
            !isnothing(T.typed_output_interface(only(r.effects))))
        @test families ⊆ parents
        compound=first(m for m in knowledge.active if length(m.rule.effects)==nports && !isnothing(T.typed_joint_image(m.rule)))
        composition=T.typed_joint_proof(first(compound.rule.effects))
        @test composition.version==3 && length(composition.definitions)==nports && sum(composition.widths)==nports+1
        before=many_port_frame(1,4,1,4,7;meter=displayed(6))
        pair(i,n,shift,pigment,meter;split=false)=quantity_pair(game,i,2,before,
            many_port_frame(n,4,1,4,7;shift,pigment,meter=displayed(meter),split))
        held=pair(5,2,(6,1),7,5)
        repeated_baseline=pair(6,2,(6,1),7,5)
        alternative=pair(7,3,(8,2),9,4)
        covers=[pair(8,3,(6,1),7,4),pair(9,2,(6,1),9,4)]
        include_meter && push!(covers,pair(10,3,(6,1),9,5))
        incomplete=pair(11,3,(6,1),9,4;split=true)
        crossed=pair(12,3,(6,1),9,4)
        next=pair(13,3,(6,1),9,4)
        confirmed=quantity_trace(knowledge,compound,held,context;ranked=true)
        confirmed_again=quantity_trace(knowledge,compound,repeated_baseline,context;ranked=true)
        @test all(r->r.joint_status==:established,confirmed.check.effect_query_checks)
        @test !hasproperty(confirmed_again.check,:joint_output_gains)
        prior=first(alternative)
        item=only(r for r in T.ranked_public_actions(knowledge,prior.observation,[2],Dict(),0;
            meters=collect(values(context.bindings)),guard_source=prior.event["event_id"]).ranked if r.action["id"]==1)
        eligible=only(s for s in item.effect_sources if s.model.rule.id==compound.rule.id)
        @test length(eligible.proofs)==nports && all(q->confirmed_again.event in q.reads,values(eligible.proofs))

        changed=quantity_trace(knowledge,compound,alternative,context;ranked=true)
        @test all(r->r.joint_status==:refuted,changed.check.effect_query_checks)
        @test length(changed.check.joint_output_gains)==1
        coverage=[quantity_trace(knowledge,compound,pair,context;ranked=true) for pair in covers]
        @test all(t->length(t.check.joint_output_gains)==1,coverage)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        compound=only(m for m in restored.active if m.rule.id==compound.rule.id)
        service=T.ServiceRound()
        missing=quantity_trace(restored,compound,incomplete,context;ranked=true,service)
        @test all(r->r.joint_status==:unresolved && isnothing(r.joint_row),missing.check.effect_query_checks)
        @test all(r->r.observable==!startswith(r.channel,"pigment-"),missing.check.effect_query_checks)
        @test any(q->q.status==:pending && q.reason==:requires_further_evidence,missing.check.question_settlement.questions)
        @test !hasproperty(missing.check,:joint_output_gains)
        conflict=quantity_trace(restored,compound,crossed,context;ranked=true,service)
        @test all(r->r.joint_status==:refuted && r.joint_port_status==:supported,conflict.check.effect_query_checks)
        @test any(q->q.status==:resolved && q.reason==:joint_output_refuted,conflict.check.question_settlement.questions)
        question=only(c for c in conflict.decision.question_contracts if c.reason=="test_joint_effect_output")
        @test length(question.queries)==nports
        predicted=first(conflict.decision.effect_declarations).joint_prediction
        target=first(conflict.check.effect_query_checks).joint_row
        ends=cumsum(composition.widths)
        for p in eachindex(ends)
            omitted=(ends[p]-composition.widths[p]+1):ends[p]
            @test any(r->all(i->i in omitted || r.row[i]==target[i],eachindex(target)),predicted.alternatives)
        end
        reopened=quantity_trace(restored,compound,next,context;ranked=true)
        @test all(r->r.joint_status==:established,reopened.check.effect_query_checks)
        @test first(reopened.decision.effect_declarations).joint_prediction.revision==only(conflict.check.joint_output_gains).revision
        @test !hasproperty(reopened.check,:joint_output_gains)

        refinement=check_unseen_joint_class(restored,compound,context,dir,limits,game,include_meter)
        release=T.current_learning_library(dir)
        publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
        certificates=Dict(ref=>T.read_json(joinpath(dir,"joint-compositions",ref*".json"))
            for ref in [e["joint_evidence"]["certificate"] for e in release.evidence if haskey(e,"joint_evidence")])
        packets=[source_packet(p) for p in [quantity_prefix(sources,calibration);
            [p for pair in [sources;[held,repeated_baseline,alternative];covers;[incomplete,crossed,next]] for p in pair]]]
        return (;composition,certificates,publication,packets=[packets;refinement.packets],refinement,qualified=[q.query_ref for q in values(eligible.proofs)],
            traces=[confirmed,confirmed_again,changed,coverage...,missing,conflict,reopened])
    end
end

@testset "Complete joint outcomes require every declared port" begin
    three=check_many_joint_ports(3)
    four=check_many_joint_ports(4)
    if haskey(ENV,"TD_TEST_MANY_JOINT")
        T.atomic_json(ENV["TD_TEST_MANY_JOINT"],(;three,four))
    end
end
