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
    response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,o.available_actions,
        action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
    return (;entry.event,response)
end

function quantity_trace(knowledge,model,pair,context;ranked=false)
    prior,result=pair
    before=last(prior.observation.frames)
    after=last(result.observation.frames)
    meters=collect(values(context.bindings))
    output=T.observed_effects(prior,result;meters=context)
    groups=T.public_components(before)
    action=result.observation.action
    history=[prior.observation.action["id"]]
    predicted=T.candidate_evaluation(model,before,groups,T.enclosure_pairs(groups),action,history;
        meters,source=prior.event["event_id"],components=T.color_components(before))
    queries=T.frozen_effect_queries(model,predicted,before,history,T.relation_context(prior.observation),
        knowledge.query_feedback;source=prior.event["event_id"],transients=nothing,
        components=T.color_components(before),action,output_domain=T.trial_domain(prior.observation))
    forecasts=if ranked
        ranking=T.ranked_public_actions(knowledge,prior.observation,history,Dict(),0;
            meters,guard_source=prior.event["event_id"])
        item=only(r for r in ranking.ranked if r.action==action)
        filter(g->g.choice.model.id==model.rule.id,item.forecasts)
    else
        [(;choice=(;model=model.rule,fragments=predicted.fragments),claims=queries)]
    end
    queries=only(forecasts).claims
    @test !isempty(queries)
    boundary=T.receipt_query_boundary(prior.observation,result.observation)
    checks=T.settle_effect_queries!(knowledge,forecasts,after,output,T.public_components(after);
        boundary,sequence=result.event["sequence"])
    frozen=T.freeze_effect_values!(Dict{String,Any}(),forecasts)
    return (;before=prior.event["event_id"],event=result.event["event_id"],predicted=predicted.fragments,
        decision=(;adopted_proofs=NamedTuple[],effect_declarations=queries),
        prediction=(;predicted_values=frozen),check=(;effect_query_checks=checks))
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
        T.activate_constructed_schemas!(knowledge,corpus,sources,limits;library=base)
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
        records=[source_packet(x) for x in [collect(calibration);[p for pair in [sources;[held,missing]] for p in pair]]]
        return (;entry,packets=records,traces=[confirmed,unread])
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
        T.activate_constructed_schemas!(knowledge,corpus,sources,limits;library=base)
        @test length(knowledge.constructions.joint_problems)==1
        @test !any(r->any(e->!isnothing(T.typed_joint_proof(e)),r.effects),knowledge.rules)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        T.advance_output_constructions!(restored,3length(restored.constructions.queue),dir,limits;query_work=256)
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
        @test Set(composition.definitions) <= Set(e["stable_id"] for e in release.evidence if haskey(e,"typed_evidence"))
        @test all(s->length(s["output"])==2,certificate["sources"])
        source=first(certificate["sources"])
        altered=deepcopy(release.evidence)
        record=only(e for e in altered if e["stable_id"]==composition.definition && haskey(e,"joint_evidence"))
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
        contradicted=quantity_trace(restored,compound,wrong,context;ranked=true)
        @test all(r->r.joint_status==:refuted,contradicted.check.effect_query_checks)
        @test any(r->r.status==:supported && r.raw_value==2,contradicted.check.effect_query_checks)
        @test any(r->r.status==:refuted && r.raw_value==4,contradicted.check.effect_query_checks)
        if haskey(ENV,"TD_TEST_TYPED_JOINT")
            records=[source_packet(x) for x in [[full,calibrated];[p for pair in [sources;[partial,held,next,wrong]] for p in pair]]]
            published=[e for e in release.evidence if get(e,"stable_id",nothing) in composition.definitions]
            qualified=[q.query_ref for q in values(eligible.proofs)]
            selected=isnothing(item.chosen) ? nothing : item.chosen.model.rule.id
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            certificates=Dict(ref=>T.read_json(joinpath(dir,"joint-compositions",ref*".json"))
                for ref in [r["joint_evidence"]["certificate"] for r in release.evidence if haskey(r,"joint_evidence")])
            T.atomic_json(ENV["TD_TEST_TYPED_JOINT"],(;composition,certificate,certificates,published,packets=records,
                traces=[unread,confirmed,used,contradicted],qualified,selected,publication))
        end
    end
end
