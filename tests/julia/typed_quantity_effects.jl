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

function quantity_trace(knowledge,model,pair,context)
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
    @test !isempty(queries)
    forecasts=[(;choice=(;model=model.rule,fragments=predicted.fragments),claims=queries)]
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
