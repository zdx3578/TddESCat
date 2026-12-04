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

function motion_source(id,distance;intermediate=false)
    before=zeros(UInt8,20,24)
    before[5,3:4].=0x01
    before[5:7,3+distance].=0x04
    after=copy(before)
    after[5,3:4].=0
    after[5,3+2distance:4+2distance].=0x01
    action=Dict("id"=>1)
    origin=(event=Dict{String,Any}("event_id"=>id*"-before","before_ref"=>nothing),
        observation=T.PublicObservation("game","guid",[before],"NOT_FINISHED",0,1,Dict("id"=>0),[1],false))
    origin.event["sequence"]=1
    frames=[after]
    if intermediate
        stage=copy(before)
        stage[5,3]=7
        frames=[stage,before,after]
    end
    result=(event=Dict("event_id"=>id,"before_ref"=>origin.event["event_id"],"sequence"=>2),
        observation=T.PublicObservation("game","guid",frames,"NOT_FINISHED",0,1,action,[1],false))
    output=T.observed_effects(origin,result)
    e=only(e for e in output.effects if e.family==:translation && first(e.before)[3]==0x01)
    trial=T.PublicTrial(T.motion_example(origin,result;history=[0]),action,output)
    model=T.observed_joint_model(output,before,after)
    example=(;event=id,before_ref=origin.event["event_id"],before,effect=e,pattern=output.pattern,command=action,prior=origin,result,previous_action=0,port=1)
    return (;example,trial,model,origin,result)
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
