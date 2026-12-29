using Test,TddESCat
const T=TddESCat

@testset "Typed rows resume their exact derivation with the same frozen vocabulary" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"typed",
        "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    columns=[("Integer","before")]
    T.relation_atom!(sig,"open-role-pair",columns)
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    T.pure_scalar_operator!(sig,"true",String[])
    registry,_=T.registry_from(sig,[])
    doubled=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    rows=NamedTuple[(before="first",event="one",rows=[(3,)],expected=(6,),readable=true),
        (before="second",event="two",rows=[(4,)],expected=(8,),readable=true),
        (before="cropped",event="unknown",rows=Tuple[],expected=nothing,readable=false)]
    machine()=T.typed_relation_catalog("original",sig,[doubled],["open-role-pair"],[("Integer","after")],rows)
    run(f,n)=T.advance_relation_construction!(T.judge_constructed_output,f,n)
    uninterrupted=machine()
    full=run(uninterrupted,1200)
    @test !isempty(full) && all(row->!isempty(row.image.generation_paths),full)
    @test all(row->all(p->p.program==row.image.program && !isempty(p.sources),row.image.generation_paths),full)
    first=machine()
    left=run(first,490)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(first))))
    right=run(restored,710)
    @test [r.image.program for r in full]==[r.image.program for r in vcat(left,right)]
    @test restored.catalog==uninterrupted.catalog && restored.partition==uninterrupted.partition &&
        restored.operator==uninterrupted.operator && restored.arguments==uninterrupted.arguments
    compatible=filter(r->r.observation.supported==["one","two"],full)
    @test length(compatible)>=2 && all(x->x.observation.unknown==["unknown"],compatible)
    @test any(x->any(op->doubled["stable_id"] in get(get(op["descriptor"],"layout",Dict()),"scalar_dependencies",()),
        x.image.signature["operators"]),compatible)
    @test any(x->!isempty(x.observation.refuted),full)
end

function motion_source(id,distance;intermediate=false,residual=distance,marker=4,previous_action=0,offset=0,paint=nothing,
                       row=5,rise=0,action_id=1,available=[action_id])
    before=zeros(UInt8,20,24)
    x=3+offset
    before[row,x:x+1].=0x01
    before[row+rise:row+rise+2,x+distance].=UInt8(marker)
    after=copy(before)
    if isnothing(paint)
        after[row,x:x+1].=0
        target=x+distance+residual
        after[row+rise,target:target+1].=0x01
    else
        after[row,x:x+1].=UInt8(paint)
    end
    action=Dict("id"=>action_id)
    origin=(event=Dict{String,Any}("event_id"=>id*"-before","before_ref"=>nothing),
        observation=T.PublicObservation("game","guid",[before],"NOT_FINISHED",0,1,Dict("id"=>previous_action),available,false))
    origin.event["sequence"]=1
    frames=[after]
    if intermediate
        stage=copy(before)
        stage[row,x]=7
        frames=[stage,before,after]
    end
    result=(event=Dict("event_id"=>id,"before_ref"=>origin.event["event_id"],"sequence"=>2),
        observation=T.PublicObservation("game","guid",frames,"NOT_FINISHED",0,1,action,available,false))
    output=T.observed_effects(origin,result)
    family=isnothing(paint) ? :translation : :pigment
    e=only(e for e in output.effects if e.family==family && first(e.before)[3]==0x01)
    trial=T.PublicTrial(T.motion_example(origin,result;history=[previous_action]),action,output)
    model=T.observed_joint_model(output,before,after)
    example=(;event=id,before_ref=origin.event["event_id"],before,effect=e,pattern=output.pattern,command=action,prior=origin,result,previous_action,port=1)
    return (;example,trial,model,origin,result)
end

function check_heterogeneous_predictions(dir,limits,translation,earlier_sources,forecast)
    initial=T.current_learning_library(dir)
    translation_id=translation["stable_id"]
    selector=only(translation["typed_evidence"]["structure"]["selectors"])
    examples=[motion_source("heterogeneous-$color-$d",d;marker=color,previous_action=2,residual)
        for (color,residual,distances) in ((4,7,(5,7)),(6,12,(3,5))) for d in distances]
    held=motion_source("heterogeneous-held",7;marker=6,previous_action=2,residual=12)
    outside=motion_source("heterogeneous-other-color",6;marker=4,previous_action=3,residual=12)
    contrary=motion_source("heterogeneous-parent-refuted",7;marker=6,previous_action=2,paint=11)
    function task_for(samples,ref)
        k=T.OnlineKnowledge()
        append!(k.trials,getproperty.(samples,:trial))
        T.register_output_construction!(k,(;ref),getproperty.(samples,:example),first(samples).model,initial;new_roles=[selector])
        return k,only(k.constructions.queue)
    end
    later,key=task_for(examples,"heterogeneous-motion")
    original=later.constructions.tasks[key]
    probe=T.wire_text(T.wire_call(translation_id,[T.wire_slot(0)]))
    for _ in 1:50
        T.advance_output_constructions!(later,1,dir,limits;query_work=256)
        hasproperty(get(original.front.tested,probe,(;)),:forecasts) && break
    end
    @test length(original.front.tested[probe].forecasts)==length(examples)

    paints=[motion_source("heterogeneous-color-$marker-$action-$d",d;marker,previous_action=action,paint)
        for (marker,action,paint) in ((4,2,8),(6,2,9),(4,3,10)) for d in (3,5)]
    teacher,paint_key=task_for(paints,"heterogeneous-color")
    painted=T.advance_output_constructions!(teacher,4,dir,limits;query_work=256)
    pigment=only(p for p in painted if p.question==paint_key)
    parent=only(m for m in teacher.active if m.rule.id==pigment.model)
    current=T.current_learning_library(dir)
    color_source=only(e for e in current.evidence if e["stable_id"]==pigment.definition)
    @test color_source["typed_evidence"]["input_partition"]["version"]==2
    @test !any(e->e["stable_id"]==pigment.definition,original.front.library)
    @test only(forecast(parent,outside).fragments).expected==10

    # Restore a task whose vocabulary was frozen before predictions of this type were visible.
    legacy=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(later))))
    legacy.constructions.tasks[key]=merge(legacy.constructions.tasks[key],(;prediction_catalog_version=0))
    T.stage_relation_reinterpretations!(later,dir,Set([pigment.definition]))
    staged=only(k for k in later.constructions.queue if pigment.definition in later.constructions.tasks[k].inherited)
    T.advance_output_constructions!(legacy,1,dir,limits;query_work=1)
    @test haskey(legacy.constructions.tasks,staged)
    @test haskey(legacy.constructions.tasks[staged].front.tested,probe)
    before_cursor=T.construction_release(later.constructions)
    later=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(later))))
    @test T.construction_release(later.constructions)==before_cursor
    learned=T.advance_output_constructions!(later,28length(later.constructions.queue),dir,limits;query_work=256)
    parents=sort([translation_id,pigment.definition])
    entry=only(e for e in T.current_learning_library(dir).evidence if
        get(get(e,"typed_evidence",Dict()),"question",nothing)==key &&
        get(get(e["typed_evidence"],"prediction_parents",Dict()),"definitions",nothing)==parents)
    candidate=only(c for c in learned if c.definition==entry["stable_id"])
    active=only(m for m in later.active if m.rule.id==candidate.model)
    predicted=forecast(active,held)
    @test only(predicted.fragments).expected==(19,0)
    uncovered=forecast(active,outside)
    @test uncovered.truth!=T.proven && all(isnothing,uncovered.fragments)

    function declare(model,r)
        T.frozen_effect_queries(model,forecast(model,r),r.example.before,[r.example.previous_action],
            T.relation_context(r.origin.observation),later.query_feedback;source=r.example.before_ref,
            transients=nothing,components=T.color_components(r.example.before),action=r.example.command,
            output_domain=T.trial_domain(r.origin.observation))
    end
    function settle(model,r,declarations,sequence)
        group=(;choice=(model=model.rule,fragments=forecast(model,r).fragments),claims=declarations)
        after=last(r.result.observation.frames)
        boundary=T.receipt_query_boundary(r.origin.observation,r.result.observation)
        return T.settle_effect_queries!(later,[group],after,r.trial.effects,T.public_components(after);boundary,sequence)
    end
    frozen=declare(active,held)
    @test Set(r.definition for r in first(frozen).output_reads)==Set([entry["stable_id"];parents])
    @test any(r->r.status==:refuted && r.raw_value==11,settle(parent,contrary,declare(parent,contrary),3))
    pending=declare(active,held)
    @test any(q->any(d->d.definition==pigment.definition && d.event==contrary.example.event,q.output_revalidation),pending)
    @test any(r->r.status==:supported && r.raw_value==(19,0),settle(active,held,pending,4))
    @test all(q->isempty(q.output_revalidation),declare(active,held))
    if haskey(ENV,"TD_TEST_HETEROGENEOUS_PREDICTION")
        packets=map([p for r in [earlier_sources;paints;examples;held;outside;contrary] for p in (r.origin,r.result)]) do p
            o=p.observation
            event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
            response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
            (;event,response)
        end
        T.atomic_json(ENV["TD_TEST_HETEROGENEOUS_PREDICTION"],(;ancestors=[translation,color_source],entry,packets,
            held=held.example.event,outside=outside.example.event,query=first(pending)))
    end
end

function check_scoped_prediction_revalidation(parent,child;training_proofs=(),training_directory=nothing)
    scoped_source(id;kwargs...)=motion_source(id,7;previous_action=2,available=[1,2],kwargs...)
    repeated=scoped_source("scope-repeat-training";marker=6,residual=5)
    ancestor_repeat=scoped_source("scope-repeat-parent-training";marker=6,residual=5)
    supporting=scoped_source("scope-support";marker=6,residual=5)
    later_use=scoped_source("scope-adopted";marker=6,residual=5)
    other=scoped_source("scope-other";marker=4,residual=3)
    contrary=scoped_source("scope-parent-refuted";marker=6,residual=3)
    switched=scoped_source("scope-changed-command";marker=6,residual=5,action_id=2)
    revisit=scoped_source("scope-revalidate";marker=6,residual=5)
    after_revalidation=scoped_source("scope-adopted-again";marker=6,residual=5)
    both=scoped_source("scope-independent-support";marker=6,residual=5)
    first_failure=scoped_source("scope-first-use-refuted";marker=6,residual=3)
    after_failure=scoped_source("scope-first-use-switched";marker=6,residual=5,action_id=2)
    samples=[repeated,ancestor_repeat,supporting,later_use,other,contrary,switched,revisit,after_revalidation,both,first_failure,after_failure]
    head_support=scoped_source("head-support";marker=6,residual=5)
    head_use=scoped_source("head-adopted";marker=6,residual=5)
    head_other=scoped_source("head-other-binding";marker=4,residual=3)
    head_other_guard=scoped_source("head-other-guard-support";marker=6,residual=5)
    head_failure=scoped_source("head-refuted";marker=6,residual=3)
    head_repeat=scoped_source("head-training-repeat";marker=6,residual=5)
    head_revalidated=scoped_source("head-revalidated";marker=6,residual=5)
    head_reused=scoped_source("head-adopted-again";marker=6,residual=5)
    head_samples=[head_support,head_use,head_other,head_other_guard,head_failure,head_repeat,head_revalidated,head_reused]
    sequences=Dict(source.example.event=>2i for (i,source) in enumerate([samples;head_samples]))
    training=first(only(child.rule.effects).output_relation.sources)
    parent_relation=only(parent.rule.effects).output_relation
    parent_source=first(parent_relation.sources)
    groups=Dict(ref=>ref for ref in keys(sequences))
    groups[repeated.example.event]=training
    groups[ancestor_repeat.example.event]=parent_source
    prediction_training=isnothing(training_directory) ? nothing : T.typed_prediction_training_reader(training_directory)
    if !isnothing(prediction_training)
        check_projected_effect_qualification(child,parent_source,prediction_training)
    end
    function decide(k,r;live=true,attempts=Dict(),ancestry=prediction_training)
        decision=T.ranked_public_actions(k,r.origin.observation,[r.example.previous_action],attempts,1;
            guard_source=r.example.before_ref,sequence_by_event=live ? sequences : nothing,
            confirmation_groups=live ? groups : nothing,prediction_training=live ? ancestry : nothing,trace_effect_choices=true)
        for item in decision.ranked, f in item.forecasts, q in f.claims, ref in q.reads
            get!(groups,ref,ref)
        end
        return decision
    end
    motion_item(decision)=only(r for r in decision.ranked if r.action==Dict("id"=>1))
    function claims(decision)
        return [q for f in motion_item(decision).forecasts for q in f.claims if q.semantics==:sufficient && q.holds===true]
    end
    function settle(k,r,decision)
        item=first(decision.ranked)
        isnothing(prediction_training) || (item=T.freeze_parent_predictions(item,prediction_training))
        arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false)
        @test arb.choice.action==r.result.observation.action
        choice=arb.choice
        adopted=T.adopted_control_proofs(choice,item,r.example.before_ref,nothing,nothing)
        declarations=[q for f in item.forecasts for q in f.claims]
        values=T.freeze_effect_values!(Dict{String,Any}(),item.forecasts)
        foreach(q->(values["control-proof-"*q.query_ref]=q),adopted)
        rechecks=sort!([row for p in decision.ranked for row in p.effect_rechecks];by=row->row.impact)
        wire=(;effect_declarations=declarations,adopted_proofs=adopted,question_contracts=(),
            decision.effect_choice_context,effect_choice_rechecks=rechecks,
            candidates=[(;p.action,p.rank) for p in decision.ranked],task_arbitration=(;choice,arb.candidates,
                arb.ready,arb.served,arb.blocked,arb.round,arb.service_index,arb.history_starts,arb.history_continuations))
        compact=T.receipt_action_item(item)
        after=last(r.result.observation.frames)
        boundary=T.receipt_query_boundary(r.origin.observation,r.result.observation)
        typed_control_gains=NamedTuple[]
        updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
        event=merge(r.result.event,Dict("sequence"=>sequences[r.example.event],"action"=>item.action))
        T.confirm_effect_choice_rechecks!(k.dependencies,rechecks)
        checks=T.settle_effect_queries!(k,compact.forecasts,after,r.trial.effects,T.public_components(after);
            sequence=sequences[r.example.event],boundary,confirmation_groups=groups,typed_control_gains,
            dependency_updates=updates)
        compact_claims=Iterators.flatten(f.claims for f in compact.forecasts)
        effect_reads=T.receipt_effect_reads(compact_claims,checks,adopted,(),event)
        effect_read_impacts=T.apply_effect_read_impacts!(k,updates,event;receipt_reads=effect_reads)
        refs=Set{String}(ref for q in declarations for ref in q.reads)
        union!(refs,(q.control_validation.event for q in adopted if hasproperty(q,:control_validation)))
        return (;event=r.example.event,decision=wire,effect_reads,
            check=(;item.action,effect_query_checks=checks,typed_control_gains,effect_read_impacts),
            prediction=(;predicted_values=values,event_reads=sort!(collect(refs))))
    end

    k=T.OnlineKnowledge()
    k.active=[child]
    shared_group=settle(k,repeated,decide(k,repeated))
    @test any(row->row.status==:supported,shared_group.check.effect_query_checks)
    @test isempty(shared_group.check.typed_control_gains)
    traces=NamedTuple[shared_group]
    if !isnothing(prediction_training)
        before=decide(k,ancestor_repeat)
        query=first(claims(before))
        definition=parent_relation.structure.definition["stable_id"]
        original=first(p for p in training_proofs if p["structure"]["definition"]["stable_id"]==definition)
        proof=(;definition,question=original["question"],evidence=original["evidence_ref"])
        @test query.qualification_origin.ancestor_evidence==[proof]
        @test all(in(T.control_training_reads(query)),parent_relation.sources)
        legacy=first(claims(decide(k,ancestor_repeat;ancestry=nothing)))
        @test parent_source ∉ T.control_training_reads(legacy)
        @test T.outside_confirmation_sources(groups,ancestor_repeat.example.event,T.control_training_reads(legacy))
        read=settle(k,ancestor_repeat,before)
        @test any(row->row.status==:supported,read.check.effect_query_checks)
        @test isempty(read.check.typed_control_gains) && isempty(read.decision.adopted_proofs)
        @test isnothing(motion_item(decide(k,ancestor_repeat)).chosen)
        declared=first(q for q in read.decision.effect_declarations if q.semantics==:sufficient && q.holds===true)
        observed=only(row for row in read.check.effect_query_checks if row.query_ref==declared.query_ref)
        parent_prediction=only(declared.parent_predictions)
        @test parent_prediction.definition==definition && parent_prediction.value==(11,0)
        @test declared.value==(12,0) && observed.parent_comparison.observed==declared.value
        @test !observed.parent_comparison.outside && only(observed.parent_comparison.comparisons).outcome==:derived_supported
        push!(traces,read)
    end
    @test isnothing(motion_item(decide(k,supporting)).chosen)
    first_validation=settle(k,supporting,decide(k,supporting))
    @test !isempty(first_validation.check.typed_control_gains) &&
        all(g->g.current.event==supporting.example.event,first_validation.check.typed_control_gains)
    @test !isnothing(motion_item(decide(k,supporting)).chosen)
    first_use=decide(k,later_use)
    confirmation=only(values(motion_item(first_use).chosen.proofs)).control_validation
    @test confirmation.event==supporting.example.event
    qualified=first(claims(first_use))
    shadowed=merge(qualified,(;definition="unavailable-alternative",output_revalidation=[(;event="counterexample")]))
    @test only(T.qualified_control_claims(child.rule,[shadowed,qualified],k.query_feedback;
        confirmation_groups=groups)).definition==qualified.definition
    actual_use=settle(k,later_use,first_use)
    @test only(actual_use.decision.adopted_proofs).control_validation==confirmation
    if !isnothing(prediction_training)
        definition=parent_relation.structure.definition["stable_id"]
        @test confirmation.parent_distinctions==[definition]
        grant=only(g for g in first_validation.check.typed_control_gains if g.query_ref==confirmation.query)
        @test grant.current==confirmation
        observed=only(row for row in actual_use.check.effect_query_checks
            if row.query_ref==only(actual_use.decision.adopted_proofs).query_ref)
        @test observed.parent_comparison.outside && only(observed.parent_comparison.comparisons).outcome==:derived_supported
    end
    @test isempty(actual_use.check.typed_control_gains)
    @test any(row->row.status==:supported,actual_use.check.effect_query_checks)
    append!(traces,(first_validation,actual_use,settle(k,other,decide(k,other))))
    @test !isnothing(motion_item(decide(k,other)).chosen)
    attempts=Dict(T.action_key(Dict("id"=>1))=>1)
    initial=decide(k,switched;attempts)
    @test first(initial.ranked).action==Dict("id"=>1) && !isnothing(first(initial.ranked).chosen)

    k.active=[parent]
    parent_decision=decide(k,contrary)
    root=first(first(claims(parent_decision)).output_reads)
    refutation=settle(k,contrary,parent_decision)
    impact=only(refutation.check.effect_read_impacts)
    @test impact.source==only(actual_use.effect_reads).id && impact.status==:recheck && isnothing(impact.survivor)
    push!(traces,refutation)
    @test k.query_feedback[(root.definition,root.scope)].event==contrary.example.event
    k.active=[child]
    resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    old_choice=decide(k,switched;attempts)
    sifted=decide(resumed,switched;attempts)
    @test first(sifted.ranked).action==Dict("id"=>2)
    looked=only(motion_item(sifted).effect_rechecks)
    @test looked==only(motion_item(old_choice).effect_rechecks)
    @test looked.impact==impact.id && isnothing(looked.basis) && looked.original.holds===true
    @test isempty(first(sifted.ranked).forecasts)
    changed=settle(resumed,switched,sifted)
    @test isempty(changed.decision.effect_declarations) && isempty(changed.decision.adopted_proofs)
    @test isempty(motion_item(decide(resumed,switched;attempts)).effect_rechecks)
    push!(traces,changed)
    blocked=decide(resumed,revisit)
    q=first(claims(blocked))
    @test length(q.output_reads)==2 && last(q.output_reads)==root
    @test only(q.output_revalidation).event==contrary.example.event && contrary.example.event in q.reads
    @test isnothing(motion_item(blocked).chosen)
    @test !isnothing(motion_item(decide(resumed,other)).chosen)
    @test any(r->r.definition==q.definition,T.open_effect_questions(blocked,resumed.query_feedback))

    recovery=settle(resumed,revisit,blocked)
    reopened=only(recovery.check.effect_read_impacts)
    @test reopened.source==impact.source && reopened.status==:preserved && reopened.survivor.event==revisit.example.event
    push!(traces,recovery)
    restored=decide(resumed,revisit)
    @test !isnothing(motion_item(restored).chosen)
    @test !isnothing(motion_item(decide(resumed,revisit;live=false)).chosen)
    q=first(claims(restored))
    @test isempty(q.output_revalidation) && all(in(q.reads),[contrary.example.event,revisit.example.event])
    @test only(values(motion_item(restored).chosen.proofs)).control_validation.event==revisit.example.event
    actual_use=settle(resumed,after_revalidation,decide(resumed,after_revalidation))
    @test only(actual_use.decision.adopted_proofs).control_validation.event==revisit.example.event
    push!(traces,actual_use)

    independent=T.OnlineKnowledge()
    independent.active=[parent,child]
    push!(traces,settle(independent,both,decide(independent,both)))
    independent.active=[child]
    @test !isnothing(motion_item(decide(independent,both)).chosen)
    @test all(q->isempty(q.output_revalidation),claims(decide(independent,both)))
    @test isempty(independent.dependencies.watches)
    failed=settle(independent,first_failure,decide(independent,first_failure))
    adopted=only(failed.decision.adopted_proofs)
    own=only(failed.effect_reads)
    own_impact=only(failed.check.effect_read_impacts)
    @test adopted.control_validation.event==both.example.event
    @test own.origin.choice.status==:refuted && own_impact.source==own.id
    @test own_impact.event==own_impact.source_event==first_failure.example.event
    @test own_impact.status==:recheck && isnothing(own_impact.survivor)
    if !isnothing(prediction_training)
        comparison=only(row.parent_comparison for row in failed.check.effect_query_checks if row.query_ref==adopted.query_ref)
        @test only(comparison.comparisons).outcome==:both_refuted
    end
    @test Set((c.space[2],only(c.values)) for c in own_impact.causes)==
        Set([(own.origin.choice.definition,own.origin.choice.qualification),
            (first(own.origin.choice.operands).definition,first(own.origin.choice.operands).scope)])
    @test own.id in independent.dependencies.invalid
    push!(traces,failed)
    independent=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(independent))))
    alternative=decide(independent,after_failure;attempts)
    candidate=only(motion_item(alternative).effect_rechecks)
    @test candidate.impact==own_impact.id && isnothing(candidate.basis) && candidate.original.holds===true
    @test first(alternative.ranked).action==after_failure.result.observation.action
    push!(traces,settle(independent,after_failure,alternative))
    @test !T.has_pending_effect_choices(independent.dependencies)

    # The two rules have different guarded qualifications and read the same
    # output interface on the same bound input. Only one makes the failed use.
    rule=child.rule
    alias=T.JointMechanism(rule.id*"-second-guard",rule.action_id,rule.effects,rule.references,rule.training_event,
        rule.anchors,rule.spacing,rule.entry_colors,rule.parent,rule.patch,rule.click)
    sibling=T.ActiveMechanism(alias,child.condition,child.counterexamples,child.unknown,child.meter_scopes)
    scoped=T.OnlineKnowledge()
    scoped.active=[sibling]
    groups[head_repeat.example.event]=rule.training_event
    head_traces=NamedTuple[]
    for reading in (head_support,head_use,head_other)
        push!(head_traces,settle(scoped,reading,decide(scoped,reading)))
    end
    used=head_traces[2]
    @test only(used.decision.adopted_proofs).control_validation.event==head_support.example.event
    earlier_reader=only(used.effect_reads)

    scoped.active=[child]
    push!(head_traces,settle(scoped,head_other_guard,decide(scoped,head_other_guard)))
    negative=settle(scoped,head_failure,decide(scoped,head_failure))
    push!(head_traces,negative)
    old=earlier_reader.origin.choice
    refuted=only(negative.decision.adopted_proofs)
    @test refuted.definition!=old.definition
    head=first(old.operands)
    contradiction=scoped.query_feedback[(head.definition,head.scope)]
    @test contradiction.event==head_failure.example.event
    @test any(r->r.query_ref==contradiction.query && r.status==:refuted,negative.check.effect_query_checks)
    @test scoped.query_feedback[(old.definition,old.qualification)].status==:supported
    affected=only(r for r in negative.check.effect_read_impacts if r.source==earlier_reader.id)
    @test affected.status==:recheck && isnothing(affected.survivor)

    scoped.active=[sibling]
    scoped=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(scoped))))
    legacy=Base.ScopedValues.with(T.REVALIDATE_TYPED_OUTPUT_HEAD=>false) do
        decide(scoped,head_repeat)
    end
    @test !isnothing(motion_item(legacy).chosen)
    blocked_head=decide(scoped,head_repeat)
    @test isnothing(motion_item(blocked_head).chosen)
    matched=only(q for q in claims(blocked_head) if q.definition==old.definition && q.qualification==old.qualification)
    @test first(matched.output_reads)==head
    @test only(matched.output_revalidation)==(;head...,contradiction.event,contradiction.query)
    @test head_failure.example.event in matched.reads
    @test !isnothing(motion_item(decide(scoped,head_other)).chosen)
    @test any(q->get(q,:reason,nothing)=="validate_typed_effect_control",
        T.open_effect_questions(blocked_head,scoped.query_feedback;control_validation=true,confirmation_groups=groups))
    repeated_head=settle(scoped,head_repeat,blocked_head)
    @test isempty(repeated_head.check.typed_control_gains) && isempty(repeated_head.decision.adopted_proofs)
    push!(head_traces,repeated_head)
    still_blocked=decide(scoped,head_revalidated)
    @test isnothing(motion_item(still_blocked).chosen)
    revalidated_head=settle(scoped,head_revalidated,still_blocked)
    @test any(g->g.qualification==old.qualification && !isnothing(g.current) && g.current.event==head_revalidated.example.event,
        revalidated_head.check.typed_control_gains)
    push!(head_traces,revalidated_head)
    again=settle(scoped,head_reused,decide(scoped,head_reused))
    @test only(again.decision.adopted_proofs).control_validation.event==head_revalidated.example.event
    push!(head_traces,again)

    function packets_for(readings)
        return map([p for r in readings for p in (r.origin,r.result)]) do p
            o=p.observation
            id=p.event["event_id"]
            sequence=get(sequences,id,0)
            event=merge(p.event,Dict("sequence"=>sequence,"action"=>o.action,"completion"=>"confirmed","command_ref"=>id))
            response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                frame=[[collect(row) for row in eachrow(f)] for f in o.frames],o.available_actions)
            (;event,response)
        end
    end
    if haskey(ENV,"TD_TEST_PREDICTION_REVALIDATION")
        T.atomic_json(ENV["TD_TEST_PREDICTION_REVALIDATION"],(;traces,packets=packets_for(samples),groups,training_proofs,effect_read_dependencies_version=3,
            typed_prediction_training_version=isnothing(prediction_training) ? 0 : 1,
            parent_prediction_comparison_version=isnothing(prediction_training) ? 0 : 1,
            restored=claims(restored),restored_proof=only(values(motion_item(restored).chosen.proofs))))
    end
    if haskey(ENV,"TD_TEST_SHARED_OUTPUT_HEAD")
        T.atomic_json(ENV["TD_TEST_SHARED_OUTPUT_HEAD"],(;traces=head_traces,packets=packets_for(head_samples),groups,training_proofs))
    end
end

function check_projected_effect_qualification(model,parent_source,prediction_training)
    sample(id;residual=5)=motion_source(id,7;marker=6,previous_action=2,residual)
    repeat=sample("projected-training-repeat")
    support=sample("projected-held-out")
    refutation=sample("projected-refuted";residual=3)
    before=repeat.example.before
    after=last(repeat.result.observation.frames)
    action=repeat.example.command
    observation=repeat.origin.observation
    history=[repeat.example.previous_action]
    source=T.GuardQueryFrame(repeat.example.before_ref,before)
    rule=model.rule
    patch=T.frame_patch(repeat.trial.effects,before,after,rule.anchors)
    @test !isnothing(patch)
    active=T.ActiveMechanism(T.JointMechanism(rule.id,rule.action_id,rule.effects,rule.references,rule.training_event,
        rule.anchors,rule.spacing,rule.entry_colors,rule.parent,patch,rule.click),
        model.condition,model.counterexamples,model.unknown,model.meter_scopes)
    knowledge=T.OnlineKnowledge()
    knowledge.active=[active]
    groups=Dict(repeat.example.event=>parent_source,support.example.event=>support.example.event,
        refutation.example.event=>refutation.example.event)
    sequences=Dict(repeat.example.event=>2,support.example.event=>4,refutation.example.event=>6)
    evidence=(;confirmation_groups=groups,sequence_by_event=sequences,prediction_training)
    rank(r,effect_evidence;composing=false)=T.ranked_public_actions(knowledge,r.origin.observation,history,Dict(),0;
        guard_source=T.GuardQueryFrame(r.example.before_ref,r.example.before),composing,effect_evidence...)
    function settle(r,effect_evidence)
        item=only(rank(r,effect_evidence).ranked)
        for g in item.forecasts, q in g.claims, ref in q.reads
            get!(groups,ref,ref)
        end
        boundary=T.receipt_query_boundary(r.origin.observation,r.result.observation)
        frame=last(r.result.observation.frames)
        T.settle_effect_queries!(knowledge,item.forecasts,frame,r.trial.effects,T.public_components(frame);
            boundary,confirmation_groups=groups,sequence=sequences[r.example.event])
        return item
    end
    # Old feedback had no recorded source qualification. It still has an exact
    # frame witness, which must not remove the newer source requirement.
    settle(repeat,(;))
    chosen=only(rank(repeat,(;)).ranked).chosen
    @test !isnothing(chosen)
    projection=T.projected_contract(knowledge.projections,chosen,before,history;action,public_input=observation)
    @test projection.frame==after
    measured=T.measure_joint((model=active.rule,fragments=chosen.fragments),after)
    checked=T.check_projection!(knowledge.projections,projection,before,after,repeat.trial.effects,measured,[1];
        frozen=false,previous=observation,next=repeat.result.observation)
    @test checked.matching && checked.hypothesis_complete
    point=T.anchor(repeat.example.effect.after)
    goal=T.PublicPreparation("projected-qualification",0,observation.available_actions,action,
        (kind=:role_output,role=repeat.example.effect.after),String[],nothing)
    @test only(T.observed_goal_relations(goal,after))==T.proven
    plan(effect_evidence)=T.search_observed_goal(knowledge,observation,history,goal,1,0,"projected-test";effect_evidence)
    step=Dict{String,Any}("action"=>action,"effects"=>[T.sequence_effect_record(repeat.example.effect)])
    program=T.LearnedProgram("publication","qualified-projected-program",1,[rule.training_event],[step],[],nothing)
    cursor=T.ProgramCursor(program,1,Any[])
    preview(effect_evidence;ranking_root=nothing,program_cursor=cursor,accept=true)=
        T.forecast_program(knowledge,observation,history,program_cursor,0,(),
            (_,_,_,_)->accept,(_,state)->state.frame==after,1;effect_evidence,guard_source=source,ranking_root)
    @test !isnothing(plan((;)).cursor) && !isnothing(preview((;)))
    @test isnothing(only(rank(repeat,evidence).ranked).chosen)
    @test isnothing(plan(evidence).cursor) && isnothing(preview(evidence))
    settle(support,evidence)
    authorized=plan(evidence)
    @test !isnothing(authorized.cursor)
    path=preview(evidence)
    @test length(path)==1
    # Same root, different cursors and consumers. Rejecting the first path
    # must not veto the second or authorize its action without a new check.
    @test 6 ∉ observation.available_actions
    ranking_root=T.ProgramRankingRoot()
    @test isnothing(preview(evidence;ranking_root,accept=false))
    @test !isnothing(ranking_root.decision) && ranking_root.reused==0
    twin=preview(evidence;ranking_root,program_cursor=T.ProgramCursor(program,1,Any[]))
    @test length(twin)==1 && ranking_root.reused==1
    encode(p)=T.goal_program_record((;contract="reaches_goal",target=point,role=nothing,path=p,continuation=nothing))
    @test encode(twin)==encode(path)
    @test isnothing(preview(evidence;ranking_root,accept=false)) && ranking_root.reused==2
    @test_throws ErrorException preview((;);ranking_root)
    close(ranking_root)
    @test isnothing(ranking_root.decision) && isnothing(ranking_root.inputs)
    @test_throws ErrorException preview(evidence;ranking_root)
    @test cursor.next_step==1 && isempty(cursor.outputs)
    proof=only(only(T.projected_trace(authorized.cursor))["control_proofs"])
    @test proof.control_validation.event==support.example.event
    @test only(T.goal_program_record((;contract="reaches_goal",target=point,role=nothing,path,continuation=nothing))["steps"])[
        "control_proofs"]==[proof]
    picked=(;action,control=true,source=:program,question="projected-test")
    dispatch=only(T.adopted_control_proofs(picked,first(path).item,repeat.example.before_ref,nothing,nothing))
    @test dispatch.before_ref==repeat.example.before_ref && dispatch.control_validation==proof.control_validation
    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(authorized.cursor))))
    decision=merge(rank(repeat,evidence;composing=true),(;projected_effect_evidence=evidence))
    @test T.live_goal_step(recovered,knowledge,decision,observation).reason=="ready"
    settle(refutation,evidence)
    next=merge(rank(repeat,evidence;composing=true),(;projected_effect_evidence=evidence))
    withdrawn=T.live_goal_step(recovered,knowledge,next,observation)
    @test withdrawn.reason=="projected_effect_qualification_changed"
    @test withdrawn.effect_change.withdrawal==refutation.example.event
    fresh=T.ProgramRankingRoot()
    @test isnothing(preview(evidence;ranking_root=fresh))
    @test isnothing(preview(evidence;ranking_root=fresh)) && fresh.reused==1
    close(fresh)
    @test isnothing(plan(evidence).cursor) && isnothing(preview(evidence))
end

function check_prepared_residual(knowledge,held,examples,proof;branching=false)
    state=T.RelationAgenda()
    search=T.PublicFrontier()
    target=last(held.origin.observation.frames)
    start=zeros(UInt8,size(target))
    middle=copy(start)
    alternate=copy(start)
    start[1,1]=0x09
    middle[1,2]=0x09
    alternate[1,3]=0x09
    rows=NamedTuple[]
    function entry(frame,action,available,seq,before;name="route-$seq",earlier=Matrix{UInt8}[])
        command=Dict("id"=>action)
        observation=T.PublicObservation("game","guid",[earlier;[frame]],"NOT_FINISHED",0,1,command,available,false)
        event=Dict{String,Any}("event_id"=>name,"before_ref"=>before,"sequence"=>seq,
            "action"=>command,"completion"=>"confirmed")
        return (;event,observation)
    end
    push!(rows,entry(start,0,[2],4,nothing))
    function bring(prior,after,agenda,frontier)
        obs=prior.observation
        ranking=[(action=Dict("id"=>i),) for i in obs.available_actions]
        T.frontier_options!(frontier,T.relation_context(obs),ranking,nothing)
        T.observe_relations!(agenda,prior,after,T.observed_effects(prior,after),nothing,NamedTuple[],nothing)
        T.frontier_observe!(frontier,agenda)
        return after
    end
    function observe!(frame,action,available)
        prior=last(rows)
        new_entry=entry(frame,action,available,prior.event["sequence"]+1,prior.event["event_id"])
        push!(rows,bring(prior,new_entry,state,search))
        return new_entry
    end
    function reset!()
        latest=last(rows)
        reset=entry(start,0,[2],latest.event["sequence"]+1,latest.event["event_id"])
        T.begin_relation_attempt!(state,nothing;observation=reset.observation)
        push!(rows,reset)
    end
    function choose(;want=true,queued=false,ordinary_winner=false)
        now=last(rows)
        obs=now.observation
        before=now.event["event_id"]
        reset=findlast(r->r.observation.action["id"]==0,rows)
        history=[rows[i].observation.action["id"] for i in reset:length(rows)]
        decision=T.ranked_public_actions(knowledge,obs,history,Dict(),0;
            guard_source=T.GuardQueryFrame(before,last(obs.frames)),confirmation_groups=Dict(),
            compare_residual_omissions=true,observe_unseen_outputs=false)
        prepared_residual=T.terminal_residual_omission_route(search,state,obs,before)
        residual_observations=knowledge.constructions.residual_omission_observations
        questions=T.open_effect_questions(decision,knowledge.query_feedback;residual_observations,prepared_residual)
        read(ref)=only(r for r in rows if r.event["event_id"]==ref)
        current=Set(q.residual_omission_probe.scope for q in questions if hasproperty(q,:residual_omission_probe))
        residual_search=(;knowledge,read,history,current,before,cutoff=now.event["sequence"],groups=Dict(),sequences=nothing,branching)
        frontier=(;search,agenda=state,observation=obs,decision,context=T.relation_context(obs),residual_search)
        service=T.ServiceRound()
        baseline=last(decision.ranked)
        picks()=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;frontier,open_questions=questions,service,
            receipt_frontier_routes=true,
            program=false,continuing_contact=false,conditional=false,object_probes=false)
        candidates=picks().candidates
        residuals=[p for p in candidates if hasproperty(p,:prepared_residual_omission) ||
            hasproperty(get(get(p,:frontier_preparation,(;)),:question,(;)),:residual)]
        if !want
            @test isempty(residuals)
            return nothing
        end
        desired=isnothing(prepared_residual) ? only(residuals) :
            only(p for p in residuals if hasproperty(p,:prepared_residual_omission))
        alternatives=[p for p in candidates if p.question!=desired.question &&
            hasproperty(p,:frontier_preparation) && p.action==desired.action]
        winner=ordinary_winner ? first(alternatives) : queued ? only(p for p in candidates if p.source==:base) : desired
        if queued
            @test !isempty(alternatives)
            union!(service.remaining,[winner.question;getproperty.(alternatives,:question)])
        end
        waiting=sort!(collect(service.remaining))
        ready=picks().ready
        scopes=sort!(unique(p.comparison_scope for p in candidates if p.ready && p.question in ready))
        union!(service.receipts,["prior-$n" for n in 1:(findfirst(==(winner.comparison_scope),scopes)-1)])
        routing=picks()
        @test routing.choice==winner && desired.question in routing.served
        if queued
            @test desired.question in routing.branch_continuations
            if ordinary_winner
                @test routing.frontier_task.preparation==winner.frontier_preparation
                @test first(routing.frontier_routes).question==winner.question
            else
                @test routing.frontier_task.route isa T.FrontierBranchRoute
            end
        end
        item=only(r for r in decision.ranked if r.action==routing.choice.action)
        contracts=T.freeze_question_contracts(routing,item,before,(),nothing)
        contract=only(c for c in contracts if c.question==desired.question)
        arbitration=(;routing.choice,routing.candidates,routing.ready,routing.served,routing.service_index,routing.round,
            routing.blocked,routing.branch_continuations,frontier_route_questions=getproperty.(routing.frontier_routes,:question))
        frozen=(;task_arbitration=arbitration,question_contracts=contracts,adopted_proofs=(),
            effect_declarations=[q for f in item.forecasts for q in f.claims])
        return (;contract,frozen,item,service,waiting,ticket=merge(routing,(;contracts)))
    end
    public_result(row)=(;event=row.event["event_id"],window=:final,row.observation.state,
        row.observation.available_actions,advanced=false)
    function settle(chosen,agenda,frontier,after)
        event=after.event
        frontier_preparations=T.settle_frontier_preparations(agenda,chosen.ticket.contracts,event)
        settlement=T.settle_service!(chosen.service,chosen.ticket,event;
            observations=(;frontier_preparations,public=public_result(after)))
        answer=only(r for r in settlement.questions if r.question==chosen.contract.question)
        routes=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(chosen.ticket.frontier_routes))))
        next=T.confirm_frontier_routes!(frontier,routes,frontier_preparations,event["event_id"])
        return (;settlement,answer,next,frontier_preparations)
    end

    if branching
        observe!(middle,2,[3])
        observe!(target,3,[1,2])
        observe!(target,2,[1,2])
        reset!()
        observe!(alternate,2,[3])
        reset!()
        choose(;want=false)
        observe!(alternate,2,[3])
        observe!(target,3,[1,2])
        reset!()
    else
        for _ in 1:2
            observe!(middle,2,[3])
            observe!(target,3,[1,2])
            observe!(start,2,[2])
        end
    end
    initial=choose()
    prep=initial.contract.frontier_preparation
    @test isempty(prep.executed)
    if branching
        @test prep.successor_scope==:open && prep.policy_sha256==T.semantic_hash(prep.policy)
        @test prep.policy.nodes[string(prep.node)].rank==2 && length(prep.branches)==2
    else
        @test length(prep.steps)==2 && [step.action["id"] for step in prep.steps]==[2,3]
    end
    @test prep.question.residual.comparison.baseline==(7,0)
    @test prep.question.residual.history==(3,)
    @test prep.question.residual.output==(11,0)
    for (frame,status,reason) in ((start,:withdrawn,:frontier_step_refuted),
                                 (zeros(UInt8,19,24),:unread,:frontier_step_unread))
        other,frontier=deepcopy(state),deepcopy(search)
        now=last(rows)
        result=entry(frame,2,[3],now.event["sequence"]+1,now.event["event_id"];name=string(status))
        reading=settle(deepcopy(initial),other,frontier,bring(now,result,other,frontier))
        @test reading.answer.reason==reason && reading.next.status==status && isnothing(frontier.route)
    end
    observed=observe!(branching ? alternate : middle,2,[3])
    observed_first=settle(initial,state,search,observed)
    @test observed_first.next.status==:confirmed
    snapshot=T.parse_json(T.JSON.json(T.pack_cognition(search)))
    search=T.unpack_cognition(snapshot)
    @test search.route.executed==[observed.event["event_id"]]
    second=choose(;queued=branching)
    @test second.contract.frontier_preparation.executed==search.route.executed
    alternative_receipts=NamedTuple[]
    if branching
        step=second.contract.frontier_preparation
        @test step.policy===nothing && step.policy_sha256==prep.policy_sha256
        @test step.node==observed_first.answer.frontier_preparation_answer.next_node
        ordinary=choose(;queued=true,ordinary_winner=true)
        now=last(rows)
        for (chosen,name,earlier) in ((ordinary,"selected-ordinary",Matrix{UInt8}[]),
                (second,"unread-branch",[zeros(UInt8,size(target,1)-1,size(target,2))]))
            agenda,frontier=deepcopy(state),deepcopy(search)
            result=entry(target,3,[1,2],now.event["sequence"]+1,now.event["event_id"];name,earlier)
            reading=settle(deepcopy(chosen),agenda,frontier,bring(now,result,agenda,frontier))
            @test reading.next.question==ordinary.ticket.choice.question
            @test reading.next.status==:confirmed && frontier.route isa T.FrontierRoute
            @test reading.frontier_preparations[second.contract.question].status==
                (name=="unread-branch" ? :unread : :confirmed)
            push!(alternative_receipts,(;result,decision=chosen.frozen,reading.settlement,continuation=reading.next))
        end
    end
    after=observe!(target,3,[1,2])
    observed_second=settle(second,state,search,after)
    @test observed_second.next.status==:confirmed
    terminal=choose()
    @test terminal.contract.prepared_residual_omission.executed==[observed.event["event_id"],after.event["event_id"]]
    @test terminal.contract.residual_omission_probe.scope==prep.question.residual.scope
    values=T.freeze_effect_values!(Dict{String,Any}(),terminal.item.forecasts)
    for contract in terminal.ticket.contracts
        values["question-"*contract.question]=contract
    end
    final=observe!(last(held.result.observation.frames),1,[1,2])
    effects=T.observed_effects(after,final)
    source_groups=Dict(ref=>ref for g in terminal.item.forecasts for q in g.claims for ref in q.reads)
    source_groups[effects.event_id]="terminal-confirmed"
    checks=T.settle_effect_queries!(knowledge,terminal.item.forecasts,last(final.observation.frames),effects,
        T.public_components(last(final.observation.frames));boundary=T.receipt_query_boundary(after.observation,final.observation),
        before_frame=target,confirmation_groups=source_groups,residual_omission_queries=Set(terminal.contract.queries),learn=false)
    settlement=T.settle_service!(terminal.service,terminal.ticket,final.event;checks,observations=(;public=public_result(final)))
    @test only(r for r in settlement.questions if r.question==terminal.contract.question).reason==:residual_omission_observed
    packet=get(ENV,branching ? "TD_TEST_BRANCHED_RESIDUAL" : "TD_TEST_PREPARED_RESIDUAL",nothing)
    if !isnothing(packet)
        wire(p)=begin
            o=p.observation
            event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
            response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,o.available_actions,action_input=o.action,
                frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
            (;event,response)
        end
        preps=[(;event=result.event["event_id"],decision=dispatch.frozen,dispatch.waiting,settlement=reading.settlement,
            continuation=reading.next) for
            (result,dispatch,reading) in ((observed,initial,observed_first),(after,second,observed_second))]
        completed=(;event=final.event["event_id"],decision=terminal.frozen,terminal.waiting,checks,values,settlement)
        training=[wire(r) for ex in examples for r in (ex.origin,ex.result)]
        alternatives=[(;row=wire(r.result),r.decision,r.settlement,r.continuation) for r in alternative_receipts]
        T.atomic_json(packet,(;proof,training,rows=wire.(rows),preps,completed,alternatives))
    end
end

@testset "Shared before classes construct a guarded residual on the original typed output" begin
    examples=[motion_source("residual-$marker-$d",d;marker,residual=marker-2) for marker in (4,6) for d in (3,5)]
    held=motion_source("residual-held",7;marker=6,residual=4,available=[1,2])
    repeated=motion_source("residual-held-repeat",7;marker=6,residual=4,available=[1,2])
    unknown=motion_source("residual-unknown",7;marker=5,residual=2)
    contrary=motion_source("residual-contrary",6;marker=6,residual=3,available=[1,2])
    rival=motion_source("residual-rival",8;marker=6,residual=2,available=[1,2])
    k=T.OnlineKnowledge()
    append!(k.trials,[r.trial for r in examples])
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    pairs=[(r.origin,r.result) for r in examples]
    corpus=T.relation_corpus(pairs;library=T.LibrarySnapshot())
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(k,corpus,pairs,limits;library)
        @test !isempty(k.constructions.queue)
        q=first(filter(k.constructions.queue) do key
            task=k.constructions.tasks[key]
            task.family==:translation && !isempty(T.residual_output_seeds(task.front,task.family))
        end)
        task=k.constructions.tasks[q]
        candidate=only(T.residual_output_seeds(task.front,:translation))
        split=candidate.input_partition
        @test split.attribute==(atom="open-role-pair",column=4,sort="Color")
        @test split.cases==[(value=4,residual=(2,0)),(value=6,residual=(4,0))]
        @test only(split.minimality.omissions).same_action
        @test parse(Float64,split.information.recovered)≈log(2)
        @test iszero(parse(Float64,split.information.after))
        history_sources=map(task.front.sources) do s
            x,y,u,v,marker=only(s.rows)
            merge(s,(;rows=[(x,y,u,v,4)],previous_action=marker==4 ? 2 : 3))
        end
        history=only(T.residual_output_seeds((;sources=history_sources,task.front.output),:translation))
        @test history.input_partition.attribute==(atom="before-public-action",column=0,sort="Integer")
        inputs=[(0,0,7,0,4)]
        @test collect(keys(T.evaluate_relation_effect(history,inputs,"history-before";previous_action=3).rows))==[(11,0)]
        @test isempty(T.evaluate_relation_effect(history,inputs,"history-before";previous_action=1).rows)
        @test !T.evaluate_relation_effect(history,inputs,"history-before").domain_complete
        checkpoint=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        results=T.advance_output_constructions!(checkpoint,4length(checkpoint.constructions.queue),dir,limits)
        current=T.current_learning_library(dir)
        published=filter(current.evidence) do e
            haskey(get(e,"typed_evidence",Dict()),"input_partition") &&
                e["typed_evidence"]["question"]==q
        end
        proof=only(published)
        @test proof["typed_evidence"]["version"]==3
        @test proof["typed_evidence"]["input_partition"]["minimality"]==T.parse_json(T.JSON.json(split.minimality))
        adoption=only(r for r in results if r.definition==proof["stable_id"] && r.question==q)
        @test length(adoption.evidence.supported)==4
        @test !any(e->get(get(e,"derived_head",Dict()),"output",nothing)==adoption.definition,current.evidence)
        active=only(m for m in checkpoint.active if m.rule.id==adoption.model)
        experiments=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(checkpoint))))
        experiments.active=[active]
        empty!(experiments.observed_conditions)
        saved_bank=T.parse_json(T.JSON.json(T.pack_cognition(T.RelationConstructionBank())))
        fields=saved_bank["nodes"][saved_bank["root"][2]][3]
        # The two phase-program maps were introduced together. A one-field
        # truncation is corrupt, not the pre-omission seven-field format.
        resize!(fields,9)
        @test_throws ErrorException T.unpack_cognition(saved_bank)
        resize!(fields,8)
        migrated=T.unpack_cognition(saved_bank)
        @test isempty(migrated.effect_images) && isempty(migrated.effect_seeds)
        resize!(fields,7)
        @test isempty(T.unpack_cognition(saved_bank).residual_omission_observations)
        function forecast(r)
            before=r.example.before
            components=T.public_components(before)
            return T.candidate_evaluation(active,before,components,T.enclosure_pairs(components),r.example.command,[0];
                source=r.example.before_ref,components=T.color_components(before))
        end
        function fixture_sources(forecasts,r,aliases)
            groups=Dict(ref=>ref for g in forecasts for q in g.claims for ref in q.reads)
            groups[r.example.event]=r.example.event
            return merge(groups,aliases)
        end
        function feedback(r;confirmation_groups=Dict(),learn=true,readable=true)
            predicted=forecast(r)
            before=r.example.before
            groups=T.public_components(before)
            action=r.example.command
            declarations=T.frozen_effect_queries(active,predicted,r.example.before,[0],
                T.relation_context(r.origin.observation),Dict();source=r.example.before_ref,transients=nothing,
                components=T.color_components(before),action,output_domain=T.trial_domain(r.origin.observation),
                typed_control_sources=true)
            initial=(;choice=(model=active.rule,fragments=predicted.fragments),claims=declarations,
                qualification="published_joint_effects")
            original=(;action,chosen=nothing,reason="ordinary",forecasts=[initial])
            item=T.freeze_residual_omissions(original,checkpoint,r.origin.observation,groups)
            if r === held
                @test all(q->!hasproperty(q,:residual_omissions),initial.claims)
                @test getproperty.(only(item.forecasts).claims,:query_ref)==getproperty.(initial.claims,:query_ref)
                @test T.freeze_residual_omissions(item,checkpoint,r.origin.observation,groups)===item
                other=merge(original,(action=Dict("id"=>2),))
                @test T.freeze_residual_omissions(other,checkpoint,r.origin.observation,groups)===other
            end
            group=only(item.forecasts)
            values=T.freeze_effect_values!(Dict{String,Any}(),item.forecasts)
            compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(T.receipt_action_item(item)))))
            @test all(q->!hasproperty(q,:expression),only(compact.forecasts).claims)
            response=r.result.observation
            boundary=T.receipt_query_boundary(r.origin.observation,response)
            readable || (boundary=merge(boundary,(reason=:level_boundary,)))
            confirmation_groups=fixture_sources(compact.forecasts,r,confirmation_groups)
            checks=T.settle_effect_queries!(checkpoint,compact.forecasts,last(response.frames),r.trial.effects,
                T.public_components(last(response.frames));boundary,before_frame=before,confirmation_groups,learn)
            return (;predicted,group,checks,values)
        end
        comparison(r)=only(unique([row.residual_omissions for row in r.checks if hasproperty(row,:residual_omissions)]))
        replay=feedback(held)
        predicted=replay.predicted
        @test only(predicted.fragments).expected==(11,0)
        @test forecast(unknown).truth!=T.proven && all(isnothing,forecast(unknown).fragments)
        @test any(r->r.status==:supported && r.raw_value==(11,0),replay.checks)
        frozen=only(unique([q.residual_omissions for q in replay.group.claims if hasproperty(q,:residual_omissions)]))
        @test frozen.baseline==(7,0)
        @test only(frozen.rivals).expected==(9,0)
        @test only(comparison(replay).results).status==:retained_supported
        outside=feedback(rival;learn=false)
        @test comparison(outside).actual==(10,0)
        @test only(comparison(outside).results).status==:omitted_supported
        training_group=first(only(split.minimality.omissions).events)
        duplicate=feedback(held;confirmation_groups=Dict(held.example.event=>training_group),learn=false)
        @test isnothing(comparison(duplicate).actual)
        @test only(comparison(duplicate).results).status==:training_group
        unread=feedback(held;learn=false,readable=false)
        @test isnothing(comparison(unread).actual)
        @test only(comparison(unread).results).status==:unread
        counterexample=feedback(contrary)
        @test any(r->r.status==:refuted && r.raw_value==(9,0),counterexample.checks)
        @test only(comparison(counterexample).results).status==:both_refuted
        choice=(;source=:base,control=true,question="residual-control")
        repairs=T.required_open_effect_repairs(checkpoint,[counterexample.group],counterexample.checks,
            counterexample.group.claims,choice,(),contrary.example.event)
        @test only(repairs).parent==T.active_id(active)

        function eligible(r)
            decision=T.ranked_public_actions(experiments,r.origin.observation,[0],Dict(),2;
                guard_source=r.example.before_ref,confirmation_groups=Dict(),compare_residual_omissions=true,
                observe_unseen_outputs=false)
            readings=experiments.constructions.residual_omission_observations
            questions=T.open_effect_questions(decision,experiments.query_feedback;residual_observations=readings)
            repeated_candidates=merge(decision,(ranked=[decision.ranked;reverse(decision.ranked)],))
            @test T.open_effect_questions(repeated_candidates,experiments.query_feedback;residual_observations=readings)==questions
            return (;decision,questions)
        end
        function experiment(r;groups=Dict(),readable=true)
            before,after=r.origin.observation,r.result.observation
            (;decision,questions)=eligible(r)
            offer=only(filter(q->get(q,:reason,nothing)=="test_residual_omission",questions))
            baseline=only(row for row in decision.ranked if row.action==Dict("id"=>2))
            choose(questions,service)=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,open_questions=questions,service)
            @test choose((),T.ServiceRound()).choice.action==baseline.action
            service=T.ServiceRound()
            initial=choose(questions,service)
            proposal=only(p for p in initial.candidates if hasproperty(p,:residual_omission_probe))
            domains=sort!(unique(getproperty.(initial.candidates,:comparison_scope)))
            union!(service.receipts,["prior-$n" for n in 1:(findfirst(==(proposal.comparison_scope),domains)-1)])
            routing=choose(questions,service)
            @test routing.choice==proposal && !routing.choice.control && routing.choice.action==r.example.command
            item=only(row for row in decision.ranked if row.action==routing.choice.action)
            contracts=T.freeze_question_contracts(routing,item,r.example.before_ref,(),nothing)
            contract=only(contracts)
            @test contract.residual_omission_probe==offer.residual_omission_probe
            @test contract.queries==[offer.residual_omission_probe.query]
            values=T.freeze_effect_values!(Dict{String,Any}(),item.forecasts)
            values["question-"*contract.question]=contract
            dispatch=(;service,routing=merge(routing,(;contracts)),item=T.receipt_action_item(item;contracts))
            recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(dispatch))))
            boundary=T.receipt_query_boundary(before,after)
            readable || (boundary=merge(boundary,(reason=:level_boundary,)))
            groups=fixture_sources(recovered.item.forecasts,r,groups)
            checks=T.settle_effect_queries!(experiments,recovered.item.forecasts,last(after.frames),r.trial.effects,
                T.public_components(last(after.frames));boundary,before_frame=last(before.frames),
                residual_omission_queries=Set(contract.queries),remember_residual_omissions=true,confirmation_groups=groups)
            event=merge(r.result.event,Dict("action"=>r.example.command,"completion"=>"confirmed"))
            settlement=T.settle_service!(recovered.service,recovered.routing,event;checks)
            @test isempty(T.settle_service!(recovered.service,recovered.routing,event;checks).questions)
            answer=only(settlement.questions)
            query=only(q for q in checks if q.query_ref in contract.queries)
            duties=T.required_open_effect_repairs(experiments,recovered.item.forecasts,checks,(),routing.choice,contracts,r.example.event)
            count_before=length(experiments.constructions.residual_omission_observations)
            experiments=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(experiments))))
            @test length(experiments.constructions.residual_omission_observations)==count_before
            arbitration=(;routing.choice,routing.candidates,routing.ready,routing.served)
            decision=(;task_arbitration=arbitration,question_contracts=contracts,adopted_proofs=(),
                effect_declarations=[q for f in item.forecasts for q in f.claims])
            return (;contract,answer,query,duties,decision,values,checks,settlement,event=r.example.event)
        end
        check_prepared_residual(deepcopy(experiments),held,examples,proof)
        check_prepared_residual(deepcopy(experiments),held,examples,proof;branching=true)
        same_group=experiment(repeated;groups=Dict(repeated.example.event=>training_group))
        @test same_group.answer.reason==:residual_omission_training_group
        @test isempty(same_group.duties) && isempty(experiments.constructions.residual_omission_observations)
        unsupported=experiment(held;readable=false)
        @test unsupported.answer.reason==:residual_omission_unread
        @test isempty(experiments.constructions.residual_omission_observations)
        retained=experiment(held)
        @test retained.answer.reason==:residual_omission_observed
        @test retained.contract.residual_omission_probe.scope==same_group.contract.residual_omission_probe.scope
        @test retained.query.observation_reason==:residual_omission_observation && retained.query.status==:supported
        @test all(q->get(q,:reason,nothing)!="test_residual_omission",eligible(repeated).questions)
        replaced=experiment(rival)
        @test replaced.answer.reason==:residual_omission_observed && replaced.query.status==:refuted
        @test only(replaced.query.residual_omissions.results).status==:omitted_supported
        @test only(replaced.duties).parent==T.active_id(active)
        rejected=experiment(contrary)
        @test only(rejected.query.residual_omissions.results).status==:both_refuted
        @test only(rejected.duties).parent==T.active_id(active)
        if haskey(ENV,"TD_TEST_RESIDUAL_PARTITION") || haskey(ENV,"TD_TEST_RESIDUAL_OMISSIONS")
            packets=map([p for r in [examples;held;unknown;contrary;rival;repeated] for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,o.available_actions,action_input=o.action,
                    frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            haskey(ENV,"TD_TEST_RESIDUAL_PARTITION") && T.atomic_json(ENV["TD_TEST_RESIDUAL_PARTITION"],
                (;proof,packets,held=held.example.event,unseen=unknown.example.event))
            if haskey(ENV,"TD_TEST_RESIDUAL_OMISSIONS")
                records=map(zip((held,rival,contrary,held),(replay,outside,counterexample,duplicate))) do (r,f)
                    (;event=r.example.event,f.group.claims,f.values,f.checks)
                end
                T.atomic_json(ENV["TD_TEST_RESIDUAL_OMISSIONS"],(;proof,packets,records,training_group,
                    experiments=[(;f.event,f.decision,f.values,f.checks,f.settlement)
                        for f in (same_group,retained,replaced,rejected)]))
            end
        end
    end
end

function check_joint_predicted_outputs(dir,limits,ancestors,parent_library,earlier_sources,forecast)
    _,left,right=ancestors
    examples=[motion_source("joint-output-$color-$action-$d",d;marker=color,previous_action=action,residual=d+8)
        for (color,action) in ((4,2),(4,3),(6,2)) for d in (3,5)]
    held=motion_source("joint-output-held",6;marker=6,previous_action=2,residual=14)
    outside=motion_source("joint-output-outside",6;marker=6,previous_action=3,residual=14)
    k=T.OnlineKnowledge()
    append!(k.trials,[r.trial for r in examples])
    selector=only(right["typed_evidence"]["structure"]["selectors"])
    T.register_output_construction!(k,(;ref="joint-output-sources"),getproperty.(examples,:example),
        first(examples).model,parent_library;new_roles=[selector])
    q=only(k.constructions.queue)
    front=k.constructions.tasks[q].front
    old=left["stable_id"]
    fresh=right["stable_id"]
    prior=T.wire_text(T.wire_call(old,[T.wire_slot(0)]))
    @test !any(e->e["stable_id"]==fresh,front.library)
    for _ in 1:50
        T.advance_output_constructions!(k,1,dir,limits;query_work=256)
        hasproperty(get(front.tested,prior,(;)),:forecasts) && break
    end
    @test length(front.tested[prior].forecasts)==length(examples)
    T.stage_relation_reinterpretations!(k,dir,Set([fresh]))
    staged=only(key for key in k.constructions.queue if fresh in k.constructions.tasks[key].inherited)
    @test k.constructions.tasks[staged].front.tested[prior].forecasts==front.tested[prior].forecasts
    k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    learned=T.advance_output_constructions!(k,60length(k.constructions.queue),dir,limits;query_work=256)
    current=T.current_learning_library(dir)
    parents=sort([old,fresh])
    entry=first(e for e in current.evidence if get(get(e,"typed_evidence",Dict()),"question",nothing)==q &&
        get(get(e["typed_evidence"],"prediction_parents",Dict()),"definitions",nothing)==parents)
    proof=entry["typed_evidence"]
    evidence=proof["prediction_parents"]
    @test Set(entry["events"])==Set(r.example.event for r in examples)
    @test proof["structure"]["definition"]["definition"]["body"]["args"]==
        [T.wire_call(ref,[T.wire_parameter(0)]) for ref in parents]
    @test [r["definition"] for r in evidence["distinctions"]]==parents
    candidate=only(c for c in learned if c.definition==entry["stable_id"] && c.question==q)
    model=only(m for m in k.active if m.rule.id==candidate.model)
    predicted=forecast(model,held)
    @test only(predicted.fragments).expected==(20,0)
    missing=forecast(model,outside)
    @test missing.truth!=T.proven && all(isnothing,missing.fragments)
    declarations=T.frozen_effect_queries(model,predicted,held.example.before,[2],T.relation_context(held.origin.observation),
        k.query_feedback;source=held.example.before_ref,transients=nothing,components=T.color_components(held.example.before),
        action=held.example.command,output_domain=T.trial_domain(held.origin.observation))
    @test Set(r.definition for r in first(declarations).output_reads)==Set([entry["stable_id"];getindex.(ancestors,"stable_id")])
    group=(;choice=(model=model.rule,fragments=predicted.fragments),claims=declarations)
    after=last(held.result.observation.frames)
    boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation)
    checks=T.settle_effect_queries!(k,[group],after,held.trial.effects,T.public_components(after);boundary)
    @test any(c->c.status==:supported && c.raw_value==(20,0),checks)
    structure=proof["structure"]
    altered=deepcopy(entry)
    pop!(altered["typed_evidence"]["prediction_parents"]["distinctions"])
    @test_throws ErrorException T.verify_constructed_sources([ancestors;altered],structure["signature"],
        [structure["library"];[structure["definition"]]])
    if haskey(ENV,"TD_TEST_JOINT_PREDICTION")
        packets=map([p for r in [earlier_sources;examples;held;outside] for p in (r.origin,r.result)]) do p
            o=p.observation
            event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
            response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
            (;event,response)
        end
        T.atomic_json(ENV["TD_TEST_JOINT_PREDICTION"],(;ancestors,entry,packets,
            held=held.example.event,outside=outside.example.event))
    end
end

function check_recursive_residual_refinement(dir,limits,ancestor,parent,earlier_library,earlier_sources,forecast)
    parent_library=T.current_learning_library(dir)
    sources=[motion_source("refinement-$color-$action-$d",d;marker=color,previous_action=action,residual)
        for (color,action,residual) in ((4,2,5),(4,3,3),(6,2,3)) for d in (3,4)]
    held=motion_source("refinement-held",7;marker=6,previous_action=2,residual=3)
    transferred=motion_source("refinement-transferred",4;marker=6,previous_action=2,residual=3,offset=2)
    k=T.OnlineKnowledge()
    append!(k.trials,[r.trial for r in sources])
    pairs=[(r.origin,r.result) for r in sources]
    corpus=T.relation_corpus(pairs;library=T.LibrarySnapshot())
    T.activate_constructed_schemas!(k,corpus,pairs,limits;library=earlier_library)
    selector=only(parent["typed_evidence"]["structure"]["selectors"])
    expected=Set(r.example.event for r in sources)
    q=first(q for q in k.constructions.queue if k.constructions.tasks[q].selector==selector &&
        k.constructions.tasks[q].family==:translation &&
        Set(s.event for s in k.constructions.tasks[q].front.sources)==expected)
    ref=parent["stable_id"]
    @test !any(e->e["stable_id"]==ref,k.constructions.tasks[q].front.library)
    T.stage_relation_reinterpretations!(k,dir,Set([ref]))
    key=only(key for key in k.constructions.queue if ref in k.constructions.tasks[key].inherited &&
        k.constructions.tasks[key].base_question==q)
    T.advance_output_constructions!(k,length(k.constructions.queue),dir,limits;query_work=1)
    @test k.constructions.evaluations[key].image.prediction_probe==ref
    k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    learned=T.advance_output_constructions!(k,30length(k.constructions.queue),dir,limits)
    current=T.current_learning_library(dir)
    choices=filter(current.evidence) do e
        proof=get(e,"typed_evidence",Dict())
        get(proof,"question",nothing)==q && get(get(proof,"prediction_parent",Dict()),"definition",nothing)==ref &&
            get(get(proof,"input_partition",Dict()),"version",nothing)==3
    end
    attributes(e)=e["typed_evidence"]["input_partition"]["attributes"]
    joint=only(e for e in choices if attributes(e)==[Dict("atom"=>"open-role-pair","column"=>4,"sort"=>"Color"),
        Dict("atom"=>"before-public-action","column"=>0,"sort"=>"Integer")])
    reduced=only(e for e in choices if attributes(e)==[Dict("definition"=>ref,"column"=>0,"sort"=>"Integer")])
    for (entry,r,displacement) in ((joint,held,(10,0)),(reduced,transferred,(7,0)))
        proof=entry["typed_evidence"]
        @test Set(entry["events"])==expected
        @test any(a->a==T.wire_call(ref,[T.wire_parameter(0)]),proof["structure"]["definition"]["definition"]["body"]["args"])
        @test isempty(intersect(entry["events"],parent["events"]))
        @test parse(Float64,proof["input_partition"]["information"]["recovered"])≈log(3)-2log(2)/3
        candidate=only(a for a in learned if a.definition==entry["stable_id"] && a.question==q)
        model=only(m for m in k.active if m.rule.id==candidate.model)
        predicted=forecast(model,r)
        @test only(predicted.fragments).expected==displacement
        structure=only(model.rule.effects).output_relation.structure
        @test Set(p.definition for p in T.typed_output_read_plan(structure))==
            Set([ancestor["stable_id"],ref,entry["stable_id"]])
        declarations=T.frozen_effect_queries(model,predicted,r.example.before,[r.example.previous_action],
            T.relation_context(r.origin.observation),Dict();source=r.example.before_ref,transients=nothing,
            components=T.color_components(r.example.before),action=r.example.command)
        group=(;choice=(model=model.rule,fragments=predicted.fragments),claims=declarations)
        after=last(r.result.observation.frames)
        boundary=T.receipt_query_boundary(r.origin.observation,r.result.observation)
        checks=T.settle_effect_queries!(k,[group],after,r.trial.effects,T.public_components(after);boundary)
        @test any(c->c.status==:supported && c.raw_value==displacement,checks)
        if entry==reduced
            outside=forecast(model,held)
            @test outside.truth!=T.proven && all(isnothing,outside.fragments)
        end
    end
    altered=deepcopy(joint)
    altered["typed_evidence"]["input_partition"]["cases"][1]["residual"][1]+=1
    structure=joint["typed_evidence"]["structure"]
    @test_throws ErrorException T.verify_constructed_sources([ancestor,parent,altered],structure["signature"],
        [structure["library"];[structure["definition"]]])
    check_joint_predicted_outputs(dir,limits,[ancestor,parent,joint],parent_library,[earlier_sources;sources],forecast)
    if haskey(ENV,"TD_TEST_RECURSIVE_RESIDUAL")
        packets=map([p for r in [earlier_sources;sources;held;transferred] for p in (r.origin,r.result)]) do p
            o=p.observation
            event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
            response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
            (;event,response)
        end
        T.atomic_json(ENV["TD_TEST_RECURSIVE_RESIDUAL"],(;ancestor,parent,joint,reduced,packets,
            held=held.example.event,transferred=transferred.example.event))
    end
end

function measure_visual_class(knowledge,service,example,definition,directory)
    prior,result=example.origin,example.result
    before=prior.event["event_id"]
    out=T.observed_effects(prior,result)
    boundary=T.receipt_query_boundary(prior.observation,result.observation)
    ranked=T.ranked_public_actions(knowledge,prior.observation,[example.example.previous_action],Dict(),0;guard_source=before)
    item=only(ranked.ranked)
    options=[q for q in T.open_effect_questions(ranked,knowledge.query_feedback)
        if q.reason=="observe_unseen_output_class" && q.definition==definition]
    @test length(options)==1
    ar=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,open_questions=options,service)
    @test ar.choice.action==item.action && !ar.choice.control
    contracts=T.freeze_question_contracts(ar,item,before,NamedTuple[],nothing)
    c=only(c for c in contracts if hasproperty(c,:output_observation))
    @test isempty(c.queries)
    push!(knowledge.trials,T.PublicTrial(example.trial.sample,c.action,out))
    compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(T.receipt_action_item(item;contracts)))))
    gains=NamedTuple[]
    readings=T.settle_output_observations!(knowledge,compact,contracts,prior,result,out,
        T.public_components(last(result.observation.frames)),boundary,directory;gains)
    settlement=T.settle_service!(service,merge(ar,(;contracts)),result.event;observations=(;output_observations=readings))
    answer=only(q for q in settlement.questions if q.question==c.question)
    decision=(;task_arbitration=(;ar.choice,ar.candidates,ar.served),question_contracts=contracts)
    values=Dict("question-"*t.question=>t for t in contracts)
    prediction=(;predicted_values=values,event_reads=unique([before;c.output_observation.reads]))
    return (;probe=c.output_observation,answer,decision,prediction,
        check=(;question_settlement=settlement,output_observation_gains=gains))
end

function check_new_output_class(knowledge,definition,sample,directory,limits,last_sequence)
    unread=sample("output-class-ambiguous",6,3,9,9)
    last(unread.result.observation.frames)[11,3:4].=0x01
    observed=sample("output-class-first",6,3,9,9)
    repeated=sample("output-class-second",6,3,10,9)
    held=sample("output-class-held",6,3,7,9)
    examples=[unread,observed,repeated,held]
    for (i,example) in pairs(examples)
        example.origin.event["sequence"]=last_sequence+2i-1
        example.result.event["sequence"]=last_sequence+2i
        example.result.event["command_ref"]="observe-output-$i"
        example.result.event["action"]=example.result.observation.action
        example.result.event["completion"]="confirmed"
    end
    service=T.ServiceRound()
    original=Set(keys(knowledge.constructions.tasks))
    disabled=T.ranked_public_actions(knowledge,unread.origin.observation,[3],Dict(),0;
        guard_source=unread.example.before_ref,observe_unseen_outputs=false)
    @test isempty(only(disabled.ranked).output_observations)
    measure(k,s,e)=measure_visual_class(k,s,e,definition,directory)

    missing=measure(knowledge,service,unread)
    @test missing.decision.task_arbitration.choice.question==missing.answer.question
    @test missing.answer.status==:pending && isnothing(missing.answer.output_answer.value)
    @test isempty(missing.check.output_observation_gains)
    @test isempty(knowledge.constructions.output_observations)
    a=measure(knowledge,service,observed)
    @test a.decision.task_arbitration.choice.source==:base
    @test a.answer.status==:resolved && a.answer.output_answer.value==(18,0)
    @test Set(keys(knowledge.constructions.tasks))==original
    @test missing.probe.scope==a.probe.scope && isempty(a.probe.previous)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;knowledge,service)))))
    b=measure(restored.knowledge,restored.service,repeated)
    @test b.decision.task_arbitration.choice.question==b.answer.question
    @test b.answer.status==:resolved && b.answer.output_answer.value==(19,0)
    @test b.probe.scope==a.probe.scope && b.probe.previous==[observed.example.event]
    @test only(a.check.output_observation_gains).consumer.question==b.answer.question
    learned=restored.knowledge
    @test length(learned.constructions.output_observations[b.probe.scope])==2
    extended=only(setdiff(Set(keys(learned.constructions.tasks)),original))
    task=learned.constructions.tasks[extended]
    @test task.extended_sources[end-1:end]==[observed.example.event,repeated.example.event]
    gain=only(b.check.output_observation_gains)
    @test gain.consumer.task==extended && [r.value for r in gain.observations]==[(18,0),(19,0)]

    added=T.advance_output_constructions!(learned,5length(learned.constructions.queue),directory,limits;query_work=256)
    candidate=first(c for c in added if c.question==extended)
    chosen=only(m for m in learned.active if m.rule.id==candidate.model)
    ranked=T.ranked_public_actions(learned,held.origin.observation,[3],Dict(),0;guard_source=held.example.before_ref)
    item=only(ranked.ranked)
    @test !any(o->o.probe.scope==b.probe.scope,item.output_observations)
    predicted=only(f for f in item.forecasts if f.choice.model.id==chosen.rule.id)
    @test only(predicted.choice.fragments).expected==(16,0)
    boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation)
    after=last(held.result.observation.frames)
    checks=T.settle_effect_queries!(learned,[predicted],after,held.trial.effects,T.public_components(after);boundary)
    @test any(c->c.status==:supported && c.raw_value==(16,0),checks)
    @test !any(s->s.model.rule.id==chosen.rule.id,item.effect_sources)
    release=T.current_learning_library(directory)
    proof=only(e for e in release.evidence if e["stable_id"]==candidate.definition && e["typed_evidence"]["question"]==extended)
    return (;release,proof,examples,attempts=[missing,a,b])
end

function check_joint_residual_before_relation(directory,earlier,parents,teachers,sample,task,limits)
    correction(m,a)=(m==6)==(a==2) ? 2 : 5
    positions=[(m,a,base) for m in (4,6) for a in (2,3) for base in (6,8)]
    sources=[sample("joint-before-$i",m,a,base,correction(m,a);shift=i-1)
        for (i,(m,a,base)) in enumerate(positions)]
    held=sample("joint-before-held",6,4,9,correction(6,4);shift=2)
    cutoff=maximum(r.result.event["sequence"] for r in teachers)
    for (i,s) in enumerate([sources;held])
        s.origin.event["sequence"]=cutoff+2i-1
        s.result.event["sequence"]=cutoff+2i
    end
    mktempdir() do dir
        release_name="construction-"*earlier.ref*".json"
        cp(joinpath(directory,release_name),joinpath(dir,release_name))
        T.atomic_json(joinpath(dir,"current.json"),Dict("construction"=>earlier.ref))
        knowledge,original=task(sources,"joint-before-original",T.current_learning_library(dir))
        program(id)=T.wire_text(T.wire_call(id,[T.wire_slot(0)]))
        front=knowledge.constructions.tasks[original].front
        measured(id)=length(get(get(front.tested,program(id),(;)),:forecasts,()))==length(sources)
        for _ in 1:30
            T.advance_output_constructions!(knowledge,1,dir,limits;query_work=256)
            all(measured,parents) && break
        end
        @test all(measured,parents)
        @test isempty(T.joint_prediction_seeds(front))

        # The relation returns an unused anchor coordinate as well as its witnessed predicate.
        sig=deepcopy(earlier.signature)
        history=T.relation_atom!(sig,"before-public-action",[("Integer","before")])
        filtered=T.relation_operator!(sig,"SelectEqual",[history.sort],history.sort;
            layout=Dict("left"=>0,"value"=>2))
        selected=(term=T.Call(filtered,history.term),sort=history.sort)
        domain=T.relation_project!(sig,history,Int[])
        count=T.relation_count_distinct!(sig,selected,domain;groups=Int[],distinct=[0])
        role=T.relation_atom!(sig,"open-role-pair",T.output_input_columns(:translation))
        x=T.relation_project!(sig,role,[0])
        before=T.relation_join!(sig,x,count;shared=Tuple{Int,Int}[],output=[0,1])
        entry=T.relation_definition(T.render_term(before.term),sig)
        relation=entry["stable_id"]
        observed=[sources[i].example.event for i in (1,3)]
        schema=T.construction_source_schema(entry,entry["definition"]["body"],observed,["SceneBefore"],1)
        T.publish_constructed_definitions!(dir,[schema],sig)
        T.stage_relation_reinterpretations!(knowledge,dir,Set([relation]))
        stage=only(q for q in knowledge.constructions.queue if relation in knowledge.constructions.tasks[q].inherited)
        T.advance_output_constructions!(knowledge,length(knowledge.constructions.queue),dir,limits;query_work=1)
        pending=knowledge.constructions.evaluations[stage]
        @test pending.image.attribute_probe==relation && pending.run.purpose==:observation
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        @test restored.constructions.evaluations[stage].run.position==pending.run.position
        adopted=T.advance_output_constructions!(restored,24length(restored.constructions.queue),dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        child=only(e for e in release.evidence if
            get(get(e,"typed_evidence",Dict()),"question",nothing)==original &&
            get(get(e["typed_evidence"],"input_partition",Dict()),"version",0)==7 &&
            get(get(e["typed_evidence"],"prediction_parents",Dict()),"definitions",nothing)==parents)
        proof=child["typed_evidence"]
        before_columns=[a for a in proof["input_partition"]["attributes"] if haskey(a,"relation")]
        @test before_columns==[Dict("relation"=>relation,"column"=>1,"sort"=>"Integer")]
        @test proof["structure"]["before_relations"]==[relation]
        comparisons=proof["prediction_parents"]
        @test length(comparisons["distinctions"])==2 && length(comparisons["before_distinctions"])==1
        @test parse(Float64,comparisons["before_information"]["recovered"])≈log(2)
        @test [row["values"] for row in comparisons["before_readings"]]==[[s.example.previous_action==2 ? 1 : 0] for s in sources]
        acceptance=only(a for a in adopted if a.definition==child["stable_id"])
        item=only(T.ranked_public_actions(restored,held.origin.observation,[4],Dict(),0;
            guard_source=held.example.before_ref).ranked)
        forecast=only(f for f in item.forecasts if f.choice.model.id==acceptance.model)
        @test only(forecast.choice.fragments).expected==(14,0)
        @test any(q->Set(read.definition for read in q.output_reads)==Set([child["stable_id"];parents;relation]),forecast.claims)
        after=last(held.result.observation.frames)
        checks=T.settle_effect_queries!(restored,[forecast],after,held.trial.effects,T.public_components(after);
            boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation))
        @test any(c->c.status==:supported && c.raw_value==(14,0),checks)
        expression=proof["structure"]
        image=(signature=expression["signature"],library=expression["library"],program=expression["row_program"])
        raw=only(forecast.choice.fragments).output_inputs
        unread=T.evaluate_relation_effect(image,raw.bindings,held.example.before_ref;interface_rows=raw.counts)
        @test !unread.domain_complete && isempty(unread.rows)

        altered=deepcopy(child)
        altered["typed_evidence"]["prediction_parents"]["before_readings"][1]["values"]=[0]
        @test_throws ErrorException T.verify_constructed_sources([filter(e->e["stable_id"]!=child["stable_id"],release.evidence);altered],
            release.signature,release.snapshot.entries)
        if haskey(ENV,"TD_TEST_JOINT_BEFORE_RESIDUAL")
            packets=map([p for s in [teachers;sources;held] for p in (s.origin,s.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                    action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            frozen=T.freeze_effect_values!(Dict{String,Any}(),[forecast])
            T.atomic_json(ENV["TD_TEST_JOINT_BEFORE_RESIDUAL"],(;child,relation,parents,publication,packets,
                held=held.example.event,claims=forecast.claims,checks,frozen))
        end
    end
end

function check_joint_residual_parents()
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    offset(marker)=marker==4 ? 1 : 2
    distance(marker,base)=base-offset(marker)
    displacement=[motion_source("parent-distance-$m-$base",distance(m,base);marker=m,residual=offset(m))
        for m in (4,6) for base in (6,8)]
    color=[motion_source("parent-color-$m-$a-$d",d;marker=m,previous_action=a,paint=m==4 ? 7 : 8)
        for m in (4,6) for a in (2,3) for d in (3,5)]
    history=[motion_source("parent-history-$m-$a-$d",d;marker=m,previous_action=a,paint=a==2 ? 9 : 10)
        for m in (4,6) for a in (2,3) for d in (3,5)]
    sample(name,m,a,base,correction;shift=0)=motion_source(name,distance(m,base);marker=m,previous_action=a,offset=shift,
        residual=offset(m)+correction)
    sources=[sample("joint-residual-$m-$a-$base",m,a,base,correction)
        for (m,a,correction) in ((4,2,2),(4,3,5),(6,2,7)) for base in (6,8)]
    held=sample("joint-residual-held",6,2,9,7)
    unseen=sample("joint-residual-missing",6,3,9,9)
    for (i,s) in enumerate([displacement;color;sources;history;held;unseen])
        s.origin.event["sequence"]=2i-1
        s.result.event["sequence"]=2i
    end
    start=first(sources).example
    groups=T.public_components(start.before)
    marker_group=only(g for g in groups if length(g)==3 && first(g)[3]==0x04)
    selector=T.open_role_geometry(marker_group)
    function task(examples,label,library)
        k=T.OnlineKnowledge()
        append!(k.trials,getproperty.(examples,:trial))
        T.register_output_construction!(k,(;ref=label),getproperty.(examples,:example),
            first(examples).model,library;new_roles=[selector])
        return k,only(k.constructions.queue)
    end
    return mktempdir() do dir
        initial=T.current_learning_library(dir)
        function teacher(examples,label,atom)
            teacher_knowledge,teacher_key=task(examples,label,initial)
            T.advance_output_constructions!(teacher_knowledge,6,dir,limits;query_work=256)
            return only(filter(T.current_learning_library(dir).evidence) do e
                proof=get(e,"typed_evidence",Dict())
                partition=get(proof,"input_partition",Dict())
                get(proof,"question",nothing)==teacher_key && get(partition,"version",nothing)==1 &&
                    partition["attribute"]["atom"]==atom
            end)
        end
        distance_parent=teacher(displacement,"unrefined-displacement","open-role-pair")
        color_parent=teacher(color,"color-response","open-role-pair")
        earlier=T.current_learning_library(dir)
        k,original=task(sources,"partially-explained-displacement",earlier)
        parents=[distance_parent["stable_id"],color_parent["stable_id"]]
        program(id)=T.wire_text(T.wire_call(id,[T.wire_slot(0)]))
        measured(front,id)=length(get(get(front.tested,program(id),(;)),:forecasts,()))==length(sources)
        for _ in 1:28
            T.advance_output_constructions!(k,1,dir,limits;query_work=256)
            all(id->measured(k.constructions.tasks[original].front,id),parents) && break
        end
        @test all(id->measured(k.constructions.tasks[original].front,id),parents)
        @test isempty(T.joint_prediction_seeds(k.constructions.tasks[original].front))

        history_parent=teacher(history,"history-dependent-color-response","before-public-action")
        history_id=history_parent["stable_id"]
        push!(parents,history_id)
        sort!(parents)
        T.stage_relation_reinterpretations!(k,dir,Set([history_id]))
        staged=only(key for key in k.constructions.queue if history_id in k.constructions.tasks[key].inherited)
        T.advance_output_constructions!(k,length(k.constructions.queue),dir,limits;query_work=1)
        @test k.constructions.evaluations[staged].image.prediction_probe==history_id
        k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        for _ in 1:20
            T.advance_output_constructions!(k,1,dir,limits;query_work=128)
            measured(k.constructions.tasks[staged].front,history_id) && break
        end
        owner=k.constructions.tasks[staged]
        @test all(id->measured(owner.front,id),parents)
        candidate=first(T.joint_prediction_seeds(owner.front;required=history_id))
        @test candidate.input_partition.version==4
        @test parse(Float64,candidate.input_partition.information.recovered)≈log(3)
        @test iszero(parse(Float64,candidate.input_partition.information.after))

        # A checkpoint from the pair-only catalog already has all the parent readings.
        filter!(s->get(get(s,:input_partition,(;)),:version,0)!=4,owner.seeds)
        k.constructions.tasks[staged]=merge(owner,(;prediction_catalog_version=2))
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        learned=T.advance_output_constructions!(restored,24length(restored.constructions.queue),dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        child=only(filter(release.evidence) do e
            proof=get(e,"typed_evidence",Dict())
            get(proof,"question",nothing)==original &&
                get(get(proof,"prediction_parents",Dict()),"definitions",nothing)==parents
        end)
        proof=child["typed_evidence"]
        @test proof["input_partition"]["baseline"]==distance_parent["stable_id"]
        @test Set(a["definition"] for a in proof["input_partition"]["attributes"])==
            Set([color_parent["stable_id"],history_id])
        @test [r["definition"] for r in proof["prediction_parents"]["distinctions"]]==parents
        @test parse(Float64,proof["input_partition"]["information"]["recovered"])≈log(3)
        gain=only(c for c in learned if c.definition==child["stable_id"] && c.question==original)
        model=only(m for m in restored.active if m.rule.id==gain.model)
        item=only(T.ranked_public_actions(restored,held.origin.observation,[2],Dict(),0;
            guard_source=held.example.before_ref).ranked)
        forecast=only(f for f in item.forecasts if f.choice.model.id==model.rule.id)
        @test only(forecast.choice.fragments).expected==(16,0)
        @test any(q->Set(r.definition for r in q.output_reads)==Set([child["stable_id"];parents]),forecast.claims)
        frame=last(held.result.observation.frames)
        boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation)
        checks=T.settle_effect_queries!(restored,[forecast],frame,held.trial.effects,T.public_components(frame);boundary)
        @test any(r->r.status==:supported && r.raw_value==(16,0),checks)
        missing=only(T.ranked_public_actions(restored,unseen.origin.observation,[3],Dict(),0;
            guard_source=unseen.example.before_ref).ranked)
        @test !any(f->f.choice.model.id==model.rule.id &&
            any(q->q.guard=="proven" && q.holds===true,f.claims),missing.forecasts)

        altered=deepcopy(child)
        altered["typed_evidence"]["input_partition"]["information"]["recovered"]="0.1"
        parents_source=[distance_parent,color_parent,history_parent]
        @test_throws ErrorException T.verify_constructed_sources([parents_source;altered],release.signature,release.snapshot.entries)
        if haskey(ENV,"TD_TEST_JOINT_RESIDUAL_PARENTS")
            packets=map([p for r in [displacement;color;history;sources;held;unseen] for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                    action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            frozen=T.freeze_effect_values!(Dict{String,Any}(),[forecast])
            T.atomic_json(ENV["TD_TEST_JOINT_RESIDUAL_PARENTS"],(;child,parents=parents_source,publication,packets,
                held=held.example.event,unseen=unseen.example.event,claims=forecast.claims,checks,frozen))
        end
        extension=check_new_output_class(restored,child["stable_id"],sample,dir,limits,unseen.result.event["sequence"])
        if haskey(ENV,"TD_TEST_UNSEEN_OUTPUT_CLASS")
            packets=map([p for r in [displacement;color;sources;history;held;unseen;extension.examples]
                 for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                    action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            publication=(;extension.release.signature,entries=extension.release.snapshot.entries,
                evidence=extension.release.evidence)
            T.atomic_json(ENV["TD_TEST_UNSEEN_OUTPUT_CLASS"],(;publication,packets,original=child,
                extension.proof,extension.attempts,held=last(extension.examples).example.event))
        end
        check_joint_residual_before_relation(dir,earlier,sort([distance_parent["stable_id"],color_parent["stable_id"]]),
            [displacement;color],sample,task,limits)
    end
end

@testset "Three published predictions are necessary for a shared residual" begin
    check_joint_residual_parents()
end

@testset "Relative role order explains residuals across translated bindings" begin
    function relation_source(id,x,other;row=5,rise=0)
        correction=other<x ? 2 : other>x ? 3 : 5
        return motion_source(id,other-x;residual=correction,offset=x-3,row,rise)
    end
    pairs=[(7,3),(11,7),(15,11),(3,7),(7,11),(11,15)]
    training=[relation_source("order-source-$i",x,y) for (i,(x,y)) in enumerate(pairs)]
    held=[relation_source("order-held-left",13,8;row=8),relation_source("order-held-right",5,12;row=7)]
    observed=[relation_source("order-observed-one",8,8;rise=4),relation_source("order-observed-two",11,11;row=6,rise=7)]
    equal_held=relation_source("order-held-equal",14,14;row=9,rise=6)
    examples=[training;held;observed;equal_held]
    for (i,r) in enumerate(examples)
        r.origin.event["sequence"]=2i-1
        r.result.event["sequence"]=2i
        r.result.event["action"]=r.result.observation.action
        r.result.event["command_ref"]="order-command-$i"
        r.result.event["completion"]="confirmed"
    end
    k=T.OnlineKnowledge()
    append!(k.trials,getproperty.(training,:trial))
    example=first(training).example
    marker=only(g for g in T.public_components(example.before) if first(g)[3]==0x04)
    selector=T.open_role_geometry(marker)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        library=T.current_learning_library(dir)
        T.register_output_construction!(k,(;ref="relative-order-source"),getproperty.(training,:example),
            first(training).model,library;new_roles=[selector])
        key=only(k.constructions.queue)
        task=k.constructions.tasks[key]
        seed=only(T.residual_output_seeds(task.front,task.family))
        partition=seed.input_partition
        @test partition.version==5
        @test partition.attributes==[(atom="before-role-order",column=0,sort="Integer")]
        @test partition.cases==[(values=(-1,),residual=(2,0)),(values=(1,),residual=(3,0))]
        @test parse(Float64,partition.information.recovered)≈log(2)
        @test !any(op->get(get(get(op,"descriptor",Dict()),"layout",Dict()),"name",nothing)=="before-role-order",
            task.front.signature["operators"])
        k.constructions.tasks[key]=merge(task,(;residual_seeded=2))
        T.advance_output_constructions!(k,1,dir,limits;query_work=1)
        @test k.constructions.tasks[key].residual_seeded==T.RESIDUAL_OUTPUT_SEED_VERSION
        @test k.constructions.evaluations[key].image.program==seed.program
        learner=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        activated=T.advance_output_constructions!(learner,4,dir,limits;query_work=256)
        accepted=only(a for a in activated if a.question==key)
        first_release=T.current_learning_library(dir)
        original=only(e for e in first_release.evidence if e["stable_id"]==accepted.definition)
        @test Set(accepted.evidence.supported)==Set(r.example.event for r in training)
        altered=deepcopy(original)
        altered["typed_evidence"]["input_partition"]["attributes"][1]["column"]=1
        @test_throws ErrorException T.verify_constructed_sources([altered],first_release.signature,first_release.snapshot.entries)
        ambiguous=T.evaluate_relation_effect(seed,[(7,5,3,5,4),(7,5,11,5,4)],"ambiguous")
        @test !ambiguous.domain_complete && isempty(ambiguous.rows)

        function predict(knowledge,candidate,r,value)
            item=only(T.ranked_public_actions(knowledge,r.origin.observation,[0],Dict(),0;
                guard_source=r.example.before_ref).ranked)
            forecast=only(f for f in item.forecasts if f.choice.model.id==candidate.model)
            @test only(forecast.choice.fragments).expected==value
            @test any(q->any(d->d.definition==candidate.definition,q.output_reads),forecast.claims)
            after=last(r.result.observation.frames)
            boundary=T.receipt_query_boundary(r.origin.observation,r.result.observation)
            checks=T.settle_effect_queries!(knowledge,[forecast],after,r.trial.effects,T.public_components(after);boundary)
            @test any(c->c.status==:supported && c.raw_value==value,checks)
            frozen=T.freeze_effect_values!(Dict{String,Any}(),[forecast])
            return (;event=r.example.event,claims=forecast.claims,checks,frozen,value)
        end
        predictions=[predict(learner,accepted,r,value) for (r,value) in zip(held,[(-3,0),(10,0)])]
        service=T.ServiceRound()
        a=measure_visual_class(learner,service,first(observed),accepted.definition,dir)
        @test a.answer.status==:resolved && a.answer.output_answer.value==(5,4)
        @test a.probe.cell.values==[0] && isempty(a.probe.previous)
        recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;learner,service)))))
        learned=recovered.learner
        b=measure_visual_class(learned,recovered.service,last(observed),accepted.definition,dir)
        @test b.answer.status==:resolved && b.answer.output_answer.value==(5,7)
        @test a.probe.scope==b.probe.scope && a.probe.operand!=b.probe.operand
        @test b.probe.previous==[first(observed).example.event]
        @test only(a.check.output_observation_gains).consumer.question==b.answer.question
        extension=only(b.check.output_observation_gains).consumer.task
        added=T.advance_output_constructions!(learned,8length(learned.constructions.queue),dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        child=only(e for e in release.evidence if
            get(get(e,"typed_evidence",Dict()),"question",nothing)==extension &&
            get(get(e["typed_evidence"],"input_partition",Dict()),"version",nothing)==5)
        candidate=only(a for a in added if a.definition==child["stable_id"] && a.question==extension)
        @test child["events"]==[r.example.event for r in [training;observed]]
        @test child["typed_evidence"]["input_partition"]["cases"][2]==Dict("values"=>[0],"residual"=>[5,0])
        push!(predictions,predict(learned,candidate,equal_held,(5,6)))
        if haskey(ENV,"TD_TEST_ROLE_ORDER_RESIDUAL")
            packets=map([p for r in examples for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                    action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            T.atomic_json(ENV["TD_TEST_ROLE_ORDER_RESIDUAL"],(;publication,original,child,packets,predictions,attempts=[a,b]))
        end
    end
end

@testset "Published before relations reclassify the original residuals" begin
    function source(id,x,other,row,rise;aligned=2,diagonal=5)
        correction=x==other || rise==0 ? aligned : diagonal
        return motion_source(id,other-x;residual=correction,offset=x-3,row,rise)
    end
    positions=[(8,8,6,4),(11,11,8,-3),(5,10,8,0),(7,13,6,0),
        (6,12,5,4),(12,7,9,-3),(8,13,7,-4),(13,8,8,3)]
    training=[source("before-relation-$i",p...) for (i,p) in enumerate(positions)]
    held=source("before-relation-held",14,9,10,0)
    newer=[source("before-correction-$i",p...;aligned=3,diagonal=8) for (i,p) in enumerate(positions)]
    corrected_held=source("before-correction-held",14,9,10,0;aligned=3,diagonal=8)
    examples=[training;held;newer;corrected_held]
    for (i,r) in enumerate(examples)
        r.origin.event["sequence"]=2i-1
        r.result.event["sequence"]=2i
        r.result.event["action"]=r.result.observation.action
        r.result.event["completion"]="confirmed"
    end
    knowledge=T.OnlineKnowledge()
    append!(knowledge.trials,getproperty.(training,:trial))
    example=first(training).example
    marker=only(g for g in T.public_components(example.before) if first(g)[3]==0x04)
    selector=T.open_role_geometry(marker)
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        initial=T.current_learning_library(dir)
        T.register_output_construction!(knowledge,(;ref="before-relation-job"),getproperty.(training,:example),
            first(training).model,initial;new_roles=[selector])
        key=only(knowledge.constructions.queue)
        task=knowledge.constructions.tasks[key]
        older=only(s for s in T.residual_output_seeds(task.front,task.family) if
            s.input_partition.version==5 && all(a->a.atom=="before-role-order",s.input_partition.attributes))
        hx,hy=T.anchor(held.example.effect.before)
        bx,by=T.anchor(only(g for g in T.public_components(held.example.before) if first(g)[3]==0x04))
        bound=[(hx,hy,bx,by,4)]
        original=T.evaluate_relation_effect(older,bound,held.example.before_ref)
        @test original.domain_complete && isempty(original.rows)

        sig=deepcopy(task.front.signature)
        roles=T.relation_atom!(sig,"open-role-pair",T.output_input_columns(:translation))
        matches=[T.Call(T.relation_operator!(sig,"SelectEqual",[roles.sort],roles.sort;
            layout=Dict("left"=>i,"right"=>i+2)),roles.term) for i in 0:1]
        either=T.relation_operator!(sig,"Union",[roles.sort,roles.sort],roles.sort)
        aligned=(term=T.Call(either,matches...),sort=roles.sort)
        active_binding=T.relation_project!(sig,roles,Int[])
        indicator=T.relation_count_distinct!(sig,aligned,active_binding;groups=Int[],distinct=collect(0:4))
        entry=T.relation_definition(T.render_term(indicator.term),sig)
        definition=entry["stable_id"]
        @test !any(e->e["stable_id"]==definition,task.front.library)
        previous=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        previous.constructions.tasks[key]=merge(previous.constructions.tasks[key],(;prediction_catalog_version=3))
        T.forget_consumer!(previous.dependencies,"construction/"*key)

        sources=[training[i].example.event for i in (1,5)]
        source_schema=T.construction_source_schema(entry,entry["definition"]["body"],sources,["SceneBefore"],1)
        T.publish_constructed_definitions!(dir,[source_schema],sig)
        T.stage_relation_reinterpretations!(knowledge,dir,Set([definition]))
        stage=only(q for q in knowledge.constructions.queue if q!=key)
        @test knowledge.constructions.tasks[stage].inherited==Set([definition])
        @test knowledge.constructions.tasks[stage].front.sources==task.front.sources
        @test knowledge.constructions.tasks[stage].front.tested===task.front.tested
        T.advance_output_constructions!(previous,1,dir,limits;query_work=1)
        @test haskey(previous.constructions.tasks,stage)
        T.advance_output_constructions!(knowledge,length(knowledge.constructions.queue),dir,limits;query_work=1)
        pending=knowledge.constructions.evaluations[stage]
        @test pending.image.attribute_probe==definition && pending.run.purpose==:observation
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        @test restored.constructions.evaluations[stage].run.position==pending.run.position
        adopted=T.advance_output_constructions!(restored,14length(restored.constructions.queue),dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        child=only(e for e in release.evidence if get(get(e,"typed_evidence",Dict()),"question",nothing)==key &&
            get(get(e["typed_evidence"],"input_partition",Dict()),"version",0)==6)
        proof=child["typed_evidence"]
        @test proof["structure"]["before_relations"]==[definition]
        @test proof["input_partition"]["attributes"]==[Dict("relation"=>definition,"column"=>0,"sort"=>"Integer")]
        @test proof["input_partition"]["cases"]==[
            Dict("values"=>[0],"residual"=>[5,0]),Dict("values"=>[1],"residual"=>[2,0])]
        @test parse(Float64,proof["input_partition"]["information"]["recovered"])≈log(2)
        @test Set(child["events"])==Set(getproperty.(getproperty.(training,:example),:event))
        accepted=only(a for a in adopted if a.definition==child["stable_id"])
        item=only(T.ranked_public_actions(restored,held.origin.observation,[0],Dict(),0;
            guard_source=held.example.before_ref).ranked)
        forecast=only(f for f in item.forecasts if f.choice.model.id==accepted.model)
        @test only(forecast.choice.fragments).expected==(-3,0)
        @test any(q->Set(r.definition for r in q.output_reads)==Set([child["stable_id"],definition]),forecast.claims)
        checks=T.settle_effect_queries!(restored,[forecast],last(held.result.observation.frames),held.trial.effects,
            T.public_components(last(held.result.observation.frames));
            boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation))
        @test any(r->r.status==:supported && r.raw_value==(-3,0),checks)
        expr=proof["structure"]
        image=(signature=expr["signature"],library=expr["library"],program=expr["row_program"])
        ambiguous=T.evaluate_relation_effect(image,[bound;[(hx,hy,bx,by+1,4)]],"ambiguous-role")
        @test !ambiguous.domain_complete && isempty(ambiguous.rows)
        altered=deepcopy(child)
        empty!(altered["typed_evidence"]["structure"]["before_relations"])
        @test_throws ErrorException T.verify_constructed_sources([altered],release.signature,release.snapshot.entries)

        later=T.OnlineKnowledge()
        append!(later.trials,getproperty.(newer,:trial))
        T.register_output_construction!(later,(;ref="before-relation-correction"),getproperty.(newer,:example),
            first(newer).model,release;new_roles=[selector])
        later_key=only(later.constructions.queue)
        corrections=T.advance_output_constructions!(later,28,dir,limits;query_work=256)
        release=T.current_learning_library(dir)
        revised=only(e for e in release.evidence if
            get(get(e,"typed_evidence",Dict()),"question",nothing)==later_key &&
            get(get(e["typed_evidence"],"input_partition",Dict()),"version",0)==6 &&
            get(get(e["typed_evidence"],"prediction_parent",Dict()),"definition",nothing)==child["stable_id"])
        @test revised["typed_evidence"]["input_partition"]["cases"]==[
            Dict("values"=>[0],"residual"=>[3,0]),Dict("values"=>[1],"residual"=>[1,0])]
        amended=only(a for a in corrections if a.definition==revised["stable_id"])
        next_item=only(T.ranked_public_actions(later,corrected_held.origin.observation,[0],Dict(),0;
            guard_source=corrected_held.example.before_ref).ranked)
        next_prediction=only(f for f in next_item.forecasts if f.choice.model.id==amended.model)
        @test only(next_prediction.choice.fragments).expected==(-2,0)
        @test any(q->Set(r.definition for r in q.output_reads)==Set([revised["stable_id"],child["stable_id"],definition]),
            next_prediction.claims)
        next_frame=last(corrected_held.result.observation.frames)
        next_checks=T.settle_effect_queries!(later,[next_prediction],next_frame,corrected_held.trial.effects,
            T.public_components(next_frame);
            boundary=T.receipt_query_boundary(corrected_held.origin.observation,corrected_held.result.observation))
        @test any(r->r.status==:supported && r.raw_value==(-2,0),next_checks)
        if haskey(ENV,"TD_TEST_BEFORE_RELATION_RESIDUAL")
            packets=map([p for r in examples for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                    action_input=o.action,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            publication=(;release.signature,entries=release.snapshot.entries,evidence=release.evidence)
            frozen=T.freeze_effect_values!(Dict{String,Any}(),[forecast])
            correction=(;held=corrected_held.example.event,claims=next_prediction.claims,checks=next_checks,
                frozen=T.freeze_effect_values!(Dict{String,Any}(),[next_prediction]))
            T.atomic_json(ENV["TD_TEST_BEFORE_RELATION_RESIDUAL"],(;publication,definition,child,revised,packets,
                held=held.example.event,claims=forecast.claims,checks,frozen,correction))
        end
    end
end

@testset "Joint before attributes separate residuals without filling an unobserved combination" begin
    # Each complete input has two original receipts. Neither role color nor
    # preceding command alone determines its displacement correction.
    examples=[motion_source("joint-$color-$action-$d",d;marker=color,previous_action=action,residual)
        for (color,action,residual) in ((4,2,2),(4,3,4),(6,2,4)) for d in (3,5)]
    held=motion_source("joint-held",7;marker=6,previous_action=2,residual=4)
    absent=motion_source("joint-absent",7;marker=6,previous_action=3,residual=2)
    revised=[motion_source("composed-$color-$action-$d",d;marker=color,previous_action=action,residual=residual+1)
        for (color,action,residual) in ((4,2,2),(4,3,4),(6,2,4)) for d in (4,6)]
    composed_held=motion_source("composed-held",7;marker=6,previous_action=2,residual=5)
    k=T.OnlineKnowledge()
    append!(k.trials,[r.trial for r in examples])
    corpus_pairs=[(r.origin,r.result) for r in examples]
    corpus=T.relation_corpus(corpus_pairs;library=T.LibrarySnapshot())
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        later=T.OnlineKnowledge()
        append!(later.trials,[r.trial for r in revised])
        later_pairs=[(r.origin,r.result) for r in revised]
        later_corpus=T.relation_corpus(later_pairs;library=T.LibrarySnapshot())
        T.activate_constructed_schemas!(later,later_corpus,later_pairs,limits;library)
        T.activate_constructed_schemas!(k,corpus,corpus_pairs,limits;library)
        tasks=filter(k.constructions.queue) do key
            task=k.constructions.tasks[key]
            task.family==:translation && any(s->s.input_partition.version==2,
                T.residual_output_seeds(task.front,task.family))
        end
        @test !isempty(tasks)
        key=first(tasks)
        task=k.constructions.tasks[key]
        candidate=only(T.residual_output_seeds(task.front,task.family))
        part=candidate.input_partition
        @test part.version==2
        @test part.attributes==[(atom="open-role-pair",column=4,sort="Color"),
            (atom="before-public-action",column=0,sort="Integer")]
        @test part.cases==[(values=(4,2),residual=(2,0)),(values=(4,3),residual=(4,0)),
            (values=(6,2),residual=(4,0))]
        @test [r.column for r in part.minimality.omissions]==[0,1]
        @test all(r->r.same_action && length(unique(r.events))==2,part.minimality.omissions)
        @test parse(Float64,part.information.recovered)≈log(3)-2log(2)/3
        @test iszero(parse(Float64,part.information.after))
        ids=getproperty.(task.front.sources,:event)
        incomplete=(;image=candidate,observation=(supported=ids[1:end-1],refuted=(),errors=()))
        @test isnothing(T.accept_constructed_output!(k,task,incomplete,dir,limits))
        old_partition=Base.structdiff(part,(;minimality=nothing))
        old_candidate=merge(candidate,(;input_partition=old_partition))
        task.front.seed_next=true
        k.constructions.tasks[key]=merge(task,(;residual_seeded=T.RESIDUAL_OUTPUT_SEED_VERSION,
            seeds=NamedTuple[old_candidate;task.seeds]))
        focused=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        adopted=T.advance_output_constructions!(focused,4length(focused.constructions.queue),dir,limits)
        @test focused.constructions.tasks[key].residual_seeded==T.RESIDUAL_OUTPUT_SEED_VERSION
        current=T.current_learning_library(dir)
        earlier_library=current
        record=only(e for e in current.evidence if get(get(e,"typed_evidence",Dict()),"question",nothing)==key &&
            get(get(e["typed_evidence"],"input_partition",Dict()),"version",nothing)==2)
        @test record["typed_evidence"]["version"]==3
        @test record["typed_evidence"]["input_partition"]["minimality"]==T.parse_json(T.JSON.json(part.minimality))
        function verify_replacement(other)
            rows=[e===record ? other : e for e in current.evidence]
            T.verify_constructed_sources(rows,current.signature,current.snapshot.entries)
        end
        old_record=deepcopy(record)
        delete!(old_record["typed_evidence"]["input_partition"],"rewrite")
        @test_throws ErrorException verify_replacement(old_record)
        old_record["typed_evidence"]["version"]=2
        @test verify_replacement(old_record)
        delete!(old_record["typed_evidence"]["input_partition"],"minimality")
        @test_throws ErrorException verify_replacement(old_record)
        old_record["typed_evidence"]["version"]=1
        @test verify_replacement(old_record)
        forged=deepcopy(record)
        forged["typed_evidence"]["input_partition"]["minimality"]["omissions"][1]["events"][2]=ids[1]
        @test_throws ErrorException verify_replacement(forged)
        accepted=only(a for a in adopted if a.definition==record["stable_id"] && a.question==key)
        @test Set(accepted.evidence.supported)==Set(r.example.event for r in examples)
        @test !any(e->get(get(e,"derived_head",Dict()),"output",nothing)==accepted.definition,current.evidence)
        active=only(m for m in focused.active if m.rule.id==accepted.model)
        function forecast(model,r)
            before=r.example.before
            groups=T.public_components(before)
            T.candidate_evaluation(model,before,groups,T.enclosure_pairs(groups),r.example.command,
                [r.example.previous_action];source=r.example.before_ref,components=T.color_components(before))
        end
        predicted=forecast(active,held)
        @test only(predicted.fragments).expected==(11,0)
        outside=forecast(active,absent)
        @test outside.truth!=T.proven && all(isnothing,outside.fragments)
        boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation)
        declarations=T.frozen_effect_queries(active,predicted,held.example.before,[held.example.previous_action],
            T.relation_context(held.origin.observation),Dict();source=held.example.before_ref,transients=nothing,
            components=T.color_components(held.example.before),action=held.example.command)
        group=(;choice=(model=active.rule,fragments=predicted.fragments),claims=declarations)
        after=last(held.result.observation.frames)
        checks=T.settle_effect_queries!(focused,[group],after,held.trial.effects,T.public_components(after);boundary)
        @test any(r->r.status==:supported && r.raw_value==(11,0),checks)

        parent=record["stable_id"]
        revised_events=Set(r.example.event for r in revised)
        old_key=first(q for q in later.constructions.queue if later.constructions.tasks[q].selector==task.selector &&
            later.constructions.tasks[q].family==:translation &&
            Set(s.event for s in later.constructions.tasks[q].front.sources)==revised_events)
        old=later.constructions.tasks[old_key]
        @test !any(e->e["stable_id"]==parent,old.front.library)
        legacy=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(later))))
        legacy.constructions.tasks[old_key]=merge(legacy.constructions.tasks[old_key],(;prediction_catalog_version=0))
        T.advance_output_constructions!(legacy,length(legacy.constructions.queue),dir,limits;query_work=1)
        T.stage_relation_reinterpretations!(later,dir,Set([parent]))
        compose_key=only(q for q in later.constructions.queue if
            parent in later.constructions.tasks[q].inherited && later.constructions.tasks[q].base_question==old_key)
        @test haskey(legacy.constructions.tasks,compose_key)
        @test later.constructions.tasks[compose_key].front.sources==old.front.sources
        T.advance_output_constructions!(later,length(later.constructions.queue),dir,limits;query_work=1)
        pending=later.constructions.evaluations[compose_key]
        @test pending.image.prediction_probe==parent && !isnothing(pending.run)
        later=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(later))))
        adopted=T.advance_output_constructions!(later,18length(later.constructions.queue),dir,limits)
        current=T.current_learning_library(dir)
        child=only(e for e in current.evidence if
            get(get(get(e,"typed_evidence",Dict()),"prediction_parent",Dict()),"definition",nothing)==parent &&
            e["typed_evidence"]["question"]==old_key)
        proof=child["typed_evidence"]
        @test only(proof["structure"]["definition"]["definition"]["body"]["args"])==
            T.wire_call(parent,[T.wire_parameter(0)])
        @test Set(c["event"] for c in proof["prediction_parent"]["changed"])==Set(child["events"])
        @test isempty(intersect(child["events"],record["events"]))
        @test !any(e->get(get(e,"derived_head",Dict()),"output",nothing)==child["stable_id"],current.evidence)
        expression=proof["structure"]
        image=(signature=expression["signature"],library=expression["library"],program=expression["row_program"])
        source=first(proof["samples"])
        rows=Tuple.(source["rows"])
        table=T.evaluate_relation_effect(image,rows,source["before"];previous_action=source["previous_action"])
        @test table.role==:prediction && table.domain_complete
        missing=T.evaluate_relation_effect(image,rows,source["before"])
        @test missing.role==:prediction && !missing.domain_complete && isempty(missing.rows)
        input=T.relation_effect_inputs(image,rows,source["before"];previous_action=source["previous_action"])
        @test_throws ErrorException T.relation_execution(image.program,input,image.signature;
            slots=["SceneBefore"],library=image.library,purpose=:observation)
        language=T.output_construction_language(:translation,current)
        @test any(e->e["stable_id"]==child["stable_id"],language.entries)
        learned=only(a for a in adopted if a.definition==child["stable_id"] && a.question==old_key)
        model=only(m for m in later.active if m.rule.id==learned.model)
        predicted=forecast(model,composed_held)
        @test only(predicted.fragments).expected==(12,0)
        outside=forecast(model,absent)
        @test outside.truth!=T.proven && all(isnothing,outside.fragments)
        declarations=T.frozen_effect_queries(model,predicted,composed_held.example.before,[2],
            T.relation_context(composed_held.origin.observation),Dict();source=composed_held.example.before_ref,
            transients=nothing,components=T.color_components(composed_held.example.before),action=composed_held.example.command)
        group=(;choice=(model=model.rule,fragments=predicted.fragments),claims=declarations)
        after=last(composed_held.result.observation.frames)
        boundary=T.receipt_query_boundary(composed_held.origin.observation,composed_held.result.observation)
        checks=T.settle_effect_queries!(later,[group],after,composed_held.trial.effects,T.public_components(after);boundary)
        @test any(r->r.status==:supported && r.raw_value==(12,0),checks)
        check_scoped_prediction_revalidation(active,model;training_directory=dir,training_proofs=[
            e["typed_evidence"] for e in T.current_learning_library(dir).evidence if
            haskey(e,"typed_evidence") && e["stable_id"] in T.typed_output_interface.([only(active.rule.effects),only(model.rule.effects)])])
        check_recursive_residual_refinement(dir,limits,record,child,earlier_library,[examples;revised],forecast)
        check_heterogeneous_predictions(dir,limits,record,examples,forecast)

        if haskey(ENV,"TD_TEST_COMPOSED_PREDICTION")
            packets=map([p for r in [examples;revised;composed_held;absent] for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                    frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            T.atomic_json(ENV["TD_TEST_COMPOSED_PREDICTION"],(;parent=record,child,packets,
                held=composed_held.example.event,unseen=absent.example.event))
        end
        if haskey(ENV,"TD_TEST_JOINT_RESIDUAL")
            packets=map([p for r in [examples;held;absent] for p in (r.origin,r.result)]) do p
                o=p.observation
                event=merge(p.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                    frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            T.atomic_json(ENV["TD_TEST_JOINT_RESIDUAL"],(;proof=record,packets,held=held.example.event,unseen=absent.example.event))
        end
    end

    # A wider finite scope still searches exact minimal projections.
    full=[(a,b,c) for a in (0,1) for b in (0,1) for c in (0,1)]
    inputs=vcat(full,full)
    parity=[(sum(row)%2,) for row in inputs]
    separate=T.residual_input_partitions(inputs,parity)
    @test only(separate.partitions).columns==BitSet([1,2,3])
    @test isempty(separate.collisions)
    contradictory=copy(parity)
    contradictory[end]=(1-only(contradictory[end]),)
    collided=T.residual_input_partitions(inputs,contradictory)
    @test isempty(collided.partitions)
    conflict=only(collided.collisions)
    @test conflict.input==last(full)
    @test conflict.outcomes==Dict((1,)=>[length(full)],(0,)=>[length(inputs)])
    @test T.residual_input_partitions(Tuple[],Tuple[])==(;partitions=NamedTuple[],collisions=NamedTuple[])
    @test_throws ArgumentError T.residual_input_partitions(inputs,contradictory[1:end-1])
    @test_throws ArgumentError T.residual_input_partitions([(1,),(1,1)],[(0,),(1,)])

    events=["a","other-click","b","same-click"]
    readings=[(0,0),(1,0),(0,1),(1,0)]
    outputs=[(0,),(1,),(1,),(1,)]
    actions=[(6,1,1),(6,1,2),(6,1,1),(6,1,1)]
    pooled=T.residual_omission_witnesses(events[1:3],readings[1:3],outputs[1:3],actions[1:3])
    @test T.legacy_residual_minimality(pooled).omissions==[(column=0,events=["a","other-click"],same_action=false),
        (column=1,events=["a","b"],same_action=true)]
    @test isnothing(pooled.omissions[1].action)
    matched=T.residual_omission_witnesses(events,readings,outputs,actions)
    @test matched.omissions[1]==(column=0,events=["a","same-click"],same_action=true,cases=[0,2],action=(6,1,1))
end

@testset "A learned scalar predicts source-external motion through the ordinary joint model" begin
    examples=[motion_source("first",3;intermediate=true),motion_source("second",4)]
    src=[r.example for r in examples]
    held=motion_source("outside",5)
    k=T.OnlineKnowledge()
    append!(k.trials,[r.trial for r in examples])
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"numeric",
        "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    registry,_=T.registry_from(sig,[])
    twice=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    schema=T.construction_source_schema(twice,twice["definition"]["body"],["arithmetic-a","arithmetic-b"],["Integer"],1)
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,[schema],sig)
        limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
        corpus_pairs=[(r.origin,r.result) for r in examples]
        corpus=T.relation_corpus(corpus_pairs;library=T.LibrarySnapshot())
        ordinary=T.OnlineKnowledge()
        append!(ordinary.trials,[r.trial for r in examples])
        T.activate_constructed_schemas!(ordinary,corpus,corpus_pairs,limits;library)
        @test !isempty(ordinary.constructions.tasks)
        @test all(s->s.before==s.pattern.before,[s for t in values(ordinary.constructions.tasks) for s in t.front.sources])
        model=first(examples).model
        @test length(model.effects)==1
        T.register_output_construction!(k,(ref="original-motion",),src,model,library)
        @test !isempty(k.constructions.tasks)
        row=first(first(values(k.constructions.tasks)).front.sources)
        @test getproperty.(row.observed_windows,:phase)==[0,1,2]
        @test (2,4,1,7) in row.observed_windows[1].rows && (2,4,7,1) in row.observed_windows[2].rows
        count=length(k.constructions.queue)
        adopted=T.advance_output_constructions!(k,6count,dir,limits)
        @test !isempty(adopted)
        current=T.current_learning_library(dir)
        @test all(a->a.definition in [e["stable_id"] for e in current.snapshot.entries],adopted)
        @test all(a->a.evidence.supported==["first","second"],adopted)
        groups=T.public_components(held.example.before)
        rule=first(k.rules)
        effect=only(rule.effects)
        pred=T.result_model(effect,held.example.before,groups,[],held.example.command;before_ref=held.example.before_ref)
        @test pred.expected==(10,0)
        @test pred.expression.kind=="typed_before_rows"
        @test twice["stable_id"] in rule.references
        # Use the learned numerical relation as the preparation itself. No frame
        # renderer supplies its joint output or its goal witness.
        active=only(m for m in k.active if m.rule.id==rule.id)
        choice=(;model=active,fragments=[pred],proofs=Dict("output"=>(reads=[rule.training_event],)))
        goal_rows=[(interface=T.typed_output_interface(effect),operand=T.program_input(pred),value=(10,0))]
        condition=(kind=:joint_effect_values,rows=goal_rows,phase=:final,producer=rule.id)
        target=T.PublicPreparation("typed-goal",0,[1],Dict("id"=>1),condition,["first","second"],nothing)
        item=(action=held.example.command,chosen=choice,effect_sources=[choice],forecasts=(),projection=nothing)
        witness=T.projected_preparation(target,item,Int[];observation=held.origin.observation,memory=k.projections)
        @test witness.control && witness.preimage.answer.guaranteed==T.proven && !witness.full_frame
        @test only(witness.preimage.contracts).rows[1].interface==pred.expression.definition["stable_id"]
        offers=T.public_goal_offers([target],T.RelationAgenda(),k,held.origin.observation,Int[],(ranked=[item],),1,(),2)
        @test any(o->o.note["operation"]=="regress_public_goal" && o.note["status"]=="ready",offers)
        o=only(filter(o->o.note["operation"]=="regress_public_goal",offers))
        before=held.example.before
        action=held.example.command
        selected=T.candidate_evaluation(active,before,groups,T.enclosure_pairs(groups),action,[0])
        declarations=T.frozen_effect_queries(active,selected,before,[0],T.relation_context(held.origin.observation),Dict();
            source=held.example.before_ref,transients=nothing,components=T.color_components(before),action)
        dispatch=merge(item,(;reason="regress_public_goal",forecasts=[(choice=(model=rule,fragments=selected.fragments),
            claims=declarations,qualification="published_joint_effects")]))
        compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(T.receipt_action_item(dispatch)))))
        @test all(q->!hasproperty(q,:expression),only(compact.forecasts).claims)
        checks=T.settle_effect_queries!(k,compact.forecasts,
            last(held.result.observation.frames),held.trial.effects,T.public_components(last(held.result.observation.frames));
            boundary=T.receipt_query_boundary(held.origin.observation,held.result.observation))
        observed=[r.typed_observation for r in checks if hasproperty(r,:typed_observation)]
        @test !isempty(observed) && T.confirmed_output_membership(goal_rows,observed)==T.proven
        @test T.confirmed_output_membership(goal_rows,k.access.output_events["outside"])==T.proven
        selected=(source=:public_goal,question="prepare",action=action,control=true)
        preparation=(;goal=o.note["goal"],operation=o.note["operation"],preimage=witness)
        control=(;choice=selected,proofs=(),program=nothing,preparation)
        target_definitions=[Dict("kind"=>"effect","id"=>T.scope_key(pred),"domain"=>["[i0;i0;]","[i10;i0;]"])]
        view=only(T.control_output_views(target_definitions,compact.forecasts,held.example.before_ref,action,control))
        @test view.owner.definition==target.definition && view.owner.producer==rule.id
        @test T.output_partition_classes([2],view.mapping)==[0,1]
        @test only(T.control_output_checks([view],checks,["[i10;i0;]"])).value==1
        @test isnothing(only(T.control_output_checks([view],checks,["[i10;i0;]"];readable=false)).value)
        goal_offer=merge(o,(;item=dispatch))
        prepare=controls->(;offers=NamedTuple[],sources=[T.control_experiment_source(p.proposal,p.ticket,
            held.example.before_ref) for p in controls])
        arb=T.task_arbitration(dispatch,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,goal_offers=[goal_offer],distinguish_outputs=prepare)
        source=only(arb.output_distinctions.sources)
        @test isempty(source.proofs) && source.choice.source==:public_goal
        saved=T.saved_effect_declarations(Dict("effect_declarations"=>T.parse_json(T.JSON.json(declarations))))
        experiment=only(T.experiment_control_views(target_definitions,saved,held.example.before_ref,action,
            T.parse_json(T.JSON.json([source]))))
        @test experiment.mapping==view.mapping && experiment.owner.producer==rule.id
        r=T.control_output_checks([experiment],T.parse_json(T.JSON.json(checks)),["[i10;i0;]"];event="outside")
        @test only(r).value==1
        bindings=T.effect_refinement_bindings([],compact.forecasts,held.example.before_ref,action;
            experiment_views=[experiment])
        @test T.confirmed_control_bindings(bindings,[experiment],r)==Set([T.effect_view_identity(only(bindings))])
        if haskey(ENV,"TD_TEST_PREIMAGE_EVIDENCE")
            T.atomic_json(ENV["TD_TEST_PREIMAGE_EVIDENCE"],(;witness,goal=o.note["goal"],action,declarations,checks,
                before=collect.(eachrow(before)),after=collect.(eachrow(last(held.result.observation.frames)))))
        end
        T.settle_public_goal!(o.note,held.example.command,held.origin.observation,held.result.observation,
            "outside";typed_observations=observed)
        @test o.note["public_goal_feedback"].query_status==:preparation_observed
        scalar=only([e for e in current.snapshot.entries if e["definition"]["result_sort"]=="Integer" &&
            twice["stable_id"] in e["definition"]["dependencies"]])
        # A genuinely new callable is read by the original posted type interest.
        base=copy(k.constructions.queue)
        T.stage_output_catalogs!(k,current,Set([scalar["stable_id"]]))
        delta=setdiff(k.constructions.queue,base)
        @test !isempty(delta)
        @test all(id->k.constructions.tasks[id].front.tested===k.constructions.tasks[k.constructions.tasks[id].base_question].front.tested,delta)
        @test all(id->scalar["stable_id"] in k.constructions.tasks[id].inherited,delta)
        # A later real click splits the second shape. Reopen only sources which contain the parent.
        old=first(examples).origin
        clicked=copy(last(old.observation.frames))
        clicked[6,6]=0
        split=(event=Dict("event_id"=>"click-feedback","before_ref"=>old.event["event_id"],"completion"=>"confirmed","frame_count"=>1),
            observation=T.PublicObservation("game","guid",[clicked],"NOT_FINISHED",0,1,Dict("id"=>6,"x"=>5,"y"=>5),[1,6],false))
        regions=T.receipt_regions(split;previous=old)
        roles=T.clicked_partition_roles(old.observation,split.observation,regions,old.event["event_id"])
        @test !isempty(roles)
        prior_tasks=length(k.constructions.tasks)
        T.admit_partition_roles!(k,roles,dir)
        @test length(k.constructions.tasks)>prior_tasks
        part=first(t for t in values(k.constructions.tasks) if !isnothing(t.role_layout))
        @test part.role_layout.witness.event=="click-feedback"
        @test length(T.selected_before_role(part.selector,src[1].effect.before,T.public_components(src[1].before);layout=part.role_layout))==length(part.role_layout.members)
        # The catalog, queue and original positional continuation survive native packing.
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k.constructions))))
        @test T.construction_release(k.constructions)==T.construction_release(restored)
        @test "outside" ∉ effect.output_relation.sources
        @test T.measure_relation_effect(pred,(10,0))=="supported"
        @test T.measure_relation_effect(pred,(5,0))=="refuted"
        if !isempty(ARGS)
            evidence=only(e for e in current.evidence if get(e,"typed_evidence",nothing)!==nothing &&
                e["typed_evidence"]["structure"]["definition"]["stable_id"]==pred.expression.definition["stable_id"] &&
                e["typed_evidence"]["structure"]["selectors"]==pred.expression.selectors)
            packets=map([x for r in examples for x in (r.origin,r.result)]) do x
                o=x.observation
                event=merge(x.event,Dict("action"=>o.action,"completion"=>"confirmed"))
                response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,action_input=o.action,
                    frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
                (;event,response)
            end
            T.atomic_json(only(ARGS),(;expression=pred.expression,operand=held.example.effect.before,
                before=[collect(r) for r in eachrow(held.example.before)],pred.expected,evidence,packets))
        end
    end
end

@testset "A typed support image returns each source residual to its own color and window" begin
    k=T.TransitionMemory()
    before=zeros(UInt8,4,4)
    view=T.EndpointView(before,T.public_components(before))
    rule=T.SupportTransform(0,0,[T.support_selector("color")],("copy",1,0),false)
    phase=(;old=0,new=2,points=[(0,0)],window="indexed",phase=0)
    k.residual_problems["flash"]=phase
    k.residual_problems["other"]=merge(phase,(;new=3,points=[(1,0)]))
    image=(;cells=[(0,0,1,2),(1,0,1,3),(2,0,1,0)],missing=[])
    T.bind_residual_image!(k,"typed",rule,(residuals=["flash","other"],),view,image)
    @test k.residual_claims["typed"]==Set(["flash","other"])
    T.bind_residual_image!(k,"incomplete",rule,(residuals=["flash"],),view,merge(image,(missing=[(0,1)],)))
    @test !haskey(k.residual_claims,"incomplete")
end

@testset "同一构造定义补充完整证明，重复证明不增加模型和世界证据" begin
    limits=(context_radii=(1,2),history_lengths=(0,1),allow_full_frame=false,association=false,guard_work=nothing)
    k=T.OnlineKnowledge()
    examples=[motion_source("proof-$marker-$d",d;marker,residual=marker-2) for marker in (4,6) for d in (3,5)]
    append!(k.trials,[r.trial for r in examples])
    pairs=[(r.origin,r.result) for r in examples]
    corpus=T.relation_corpus(pairs;library=T.LibrarySnapshot())
    mktempdir() do dir
        library=T.publish_constructed_definitions!(dir,corpus.schemas,corpus.signature)
        T.activate_constructed_schemas!(k,corpus,pairs,limits;library)
        q=first(filter(k.constructions.queue) do key
            task=k.constructions.tasks[key]
            task.family==:translation && !isempty(T.residual_output_seeds(task.front,task.family))
        end)
        task=k.constructions.tasks[q]
        image=only(T.residual_output_seeds(task.front,:translation))
        ids=getproperty.(task.front.sources,:event)
        submit(t,sources)=T.accept_constructed_output!(k,t,(;image,observation=(supported=sources,refuted=(),errors=())),dir,limits)
        @test isnothing(submit(task,[ids;"not-a-source"]))
        one=submit(task,ids)
        @test one.model_added && one.definition_added && one.new_evidence>0
        old=T.current_learning_library(dir)
        n=length(k.rules)
        @test isnothing(submit(task,ids))
        @test T.current_learning_library(dir).ref==old.ref
        # The same samples in a later catalog give a new derivation, not new receipts.
        other=deepcopy(task)
        other.front.catalog=T.semantic_hash([task.front.catalog,"next"])
        two=submit(other,ids)
        @test two.definition==one.definition && two.model==one.model && length(k.rules)==n
        @test !two.model_added && !two.definition_added && two.new_evidence==1
        later=T.current_learning_library(dir)
        @test later.snapshot.version==old.snapshot.version && later.ref!=old.ref
        @test length(later.evidence)==length(old.evidence)+1
        @test two.evidence.supported==one.evidence.supported
        @test isnothing(submit(other,ids))
    end
end
