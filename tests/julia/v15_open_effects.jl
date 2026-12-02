using Test, TddESCat
const OpenEffects = TddESCat

@testset "An open color output reads an executable before-role relation" begin
    function example(color,event)
        frame=zeros(UInt8,12,12)
        frame[3,3:4].=0x01
        frame[5:7,8].=color
        role=OpenEffects.ColorCell[(2,2,0x01),(3,2,0x01)]
        effect=OpenEffects.LocalEffect(:pigment,role,[(x,y,color) for (x,y,_) in role],
            [1,Int(color)],[(2,2),(3,2)],(;))
        return (;before=frame,before_ref="before-"*event,effect,event)
    end
    relation=OpenEffects.compile_open_effect_relation([example(0x04,"one"),example(0x07,"two")])
    @test !isnothing(relation)
    @test relation.certificate.rank>0
    held=example(0x0b,"third")
    groups=OpenEffects.public_components(held.before)
    output=OpenEffects.open_effect_value(relation,held.effect.before,groups)
    @test output.value==0x0b
    model=OpenEffects.EffectModel(:pigment,OpenEffects.shape_template(held.effect.before),(2,2),[1,4],
        OpenEffects.ColorCell[],false,nothing,OpenEffects.CountDomain(),[],nothing,relation)
    fitted=OpenEffects.result_model(model,held.before,groups,[],Dict("id"=>1))
    @test fitted.expected==0x0b
    @test fitted.reads==["before-one","before-two","one","two"]
    @test fitted.expression.kind=="unique_before_role_color"
    ambiguous=copy(held.before)
    ambiguous[8:10,3].=0x06
    @test isnothing(OpenEffects.open_effect_value(relation,held.effect.before,OpenEffects.public_components(ambiguous)))
end

@testset "A compound open effect preserves its shared output role" begin
    color=OpenEffects.ColorCell[(2,2,0x01),(3,2,0x01)]
    read=(;structure=(;joint_links=[(;phase="after",left=1,right=2)]))
    m=(;output_relation=read)
    rule=(;effects=[m,(;output_relation=nothing)])
    paint=(;family=:pigment,basis=color,expected=4)
    @test OpenEffects.open_joint_bindings_agree(rule,[paint,paint])
    @test !OpenEffects.open_joint_bindings_agree(rule,[paint,merge(paint,(;expected=7))])
    translated=(;family=:translation,basis=color,expected=(5,-2))
    @test OpenEffects.open_joint_output(translated)==OpenEffects.ColorCell[(7,0,0x01),(8,0,0x01)]
end

@testset "An adopted open-output counterexample keeps its condition search resumable" begin
    T=OpenEffects
    action=Dict("id"=>1)
    function experience(color,paint,event)
        before=zeros(UInt8,12,12)
        before[3,3:4].=0x01
        before[5:7,8].=color
        after=copy(before)
        after[3,3:4].=paint
        role=T.ColorCell[(2,2,0x01),(3,2,0x01)]
        effect=T.LocalEffect(:pigment,role,[(x,y,paint) for (x,y,_) in role],[1,Int(paint)],[(2,2),(3,2)],(;))
        pre=(event=Dict("event_id"=>"before-"*event),observation=T.PublicObservation(
            "public","session",[before],"NOT_FINISHED",0,1,action,[1],nothing))
        post=(event=Dict("event_id"=>event,"before_ref"=>pre.event["event_id"]),observation=T.PublicObservation(
            "public","session",[after],"NOT_FINISHED",0,1,action,[1],nothing))
        return (;before,after,pre,post,before_ref=pre.event["event_id"],effect,event)
    end
    sources=[experience(4,4,"first"),experience(7,7,"second")]
    relation=T.compile_open_effect_relation(sources)
    sample=experience(11,2,"negative")
    role=sample.effect.before
    model=T.EffectModel(:pigment,T.shape_template(role),(2,2),[1,4],T.ColorCell[],false,
        nothing,T.CountDomain(),[],nothing,relation)
    rule=T.JointMechanism("open-color",1,[model],String[],"first",[(2,2)],[(0,0)],UInt8[0],nothing,nothing)
    knowledge=T.OnlineKnowledge()
    push!(knowledge.rules,rule)
    limits=(;guard_work=1)
    for source in sources
        effects=T.observed_effects(source.pre,source.post)
        T.archive_trial!(knowledge,T.PublicTrial(T.motion_example(source.pre,source.post),action,effects),limits)
    end
    parent=T.active_id(only(knowledge.active))
    groups=T.public_components(sample.before)
    fragment=T.result_model(model,sample.before,groups,[],action)
    output=(;query_ref="frozen-open",definition="effect",qualification="bound-role",definition_version=parent,
        semantic_digest="scope",context="input",channel=T.scope_key(fragment),value=11,guard="proven",
        semantics=:sufficient,holds=true,port=1,open_owner=rule.id)
    prediction=(;choice=(;model=rule,fragments=[fragment]),claims=[output])
    effect=T.observed_effects(sample.pre,sample.post)
    measured=T.settle_effect_queries!(knowledge,[prediction],sample.after,effect,T.public_components(sample.after))
    @test only(measured).status==:refuted && only(measured).raw_value==2
    selected=(;source=:base,control=true,question="actual-control")
    required_open=T.required_open_effect_repairs([prediction],measured,[output],selected,(),sample.event)
    @test only(required_open).parent==parent && only(only(required_open).queries).query_ref==output.query_ref
    T.archive_trial!(knowledge,T.PublicTrial(T.motion_example(sample.pre,sample.post),action,effect),limits;
        deferred_open_rules=(rule.id,))
    @test T.active_id(only(knowledge.active))==parent
    closure=T.InterventionClosure()
    state=(;knowledge,intervention_closure=closure,relations=(;transitions=T.TransitionMemory()))
    fit=(;roots=(),control=String[],check="original",required_endpoints=String[],required_open,open_limits=limits)
    work=(;fit,required_endpoints=String[],source=(;learned=true),frozen=false,ticket=(;decision_sha256="original"))
    closure.unfinished[sample.event]=work
    mktempdir() do path
        store=T.RunStore(path)
        optimize_open=T.required_endpoint_optimizer(sample.event,1e-12;timing_scope="required_open_effect_optimization")
        @test_throws T.RequiredCognitionTimeout T.adjudicate_intervention!(store,state,sample.post.event,work;optimize_open)
        @test isempty(closure.verdicts) && !only(knowledge.active).condition.complete
        resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        saved=resumed.intervention_closure.unfinished[sample.event]
        final=T.adjudicate_intervention!(store,resumed,sample.post.event,saved)
        checked=only(final.open_repairs)
        @test final.necessary_complete && checked.counterexamples==[sample.event] && checked.status=="finite_scope_evaluated"
        @test length(checked.branches)>=2 && only(resumed.knowledge.active).condition.complete
        @test all(b->T.read_json(T.store_path(store,"learning","guard-proofs",b.scope,b.proof*".json"))["complete"],checked.branches)
    end
end

@testset "Exact rank separates nonrectangular legality and unknown cells" begin
    declared=[0 2 2;1 -2 -1;2 5 7]
    rank=OpenEffects.rational_cut(declared)
    @test rank.status==:rectangular
    @test rank.factor.rank==2
    @test rank.factor.left*rank.factor.right==declared
    mask=Bool[1 0;0 1]
    @test OpenEffects.rational_cut([2 nothing;nothing 3];legal=mask).status==:nonrectangular_legal_domain
    @test OpenEffects.rational_cut([2 nothing;nothing 3]).status==:unknown_legal_cell
    extended=OpenEffects.rational_cut([2 nothing;nothing 3];legal=mask,zero_extend=true)
    @test extended.legality.rank==extended.factor.rank==2
end

@testset "Phased residuals construct a typed open support prediction" begin
    T=OpenEffects
    action=Dict("id"=>1)
    function experience(colors,event; observed=colors)
        before=zeros(UInt8,10,12)
        before[3,3:4].=0x01
        before[3,7:8].=colors
        middle=copy(before)
        middle[3,3:4].=observed
        observation(frames)=T.PublicObservation("public","session",frames,"NOT_FINISHED",0,1,action,[1],nothing)
        prior=(event=Dict("event_id"=>"before-"*event),observation=observation([before]))
        receipt=(event=Dict("event_id"=>event,"before_ref"=>prior.event["event_id"]),
            observation=observation([before,middle,before]))
        (;prior,receipt,before,middle,event)
    end
    agenda=T.RelationAgenda()
    memory=agenda.transitions
    function observe(memory,source,proposal=nothing)
        pre,post=source.prior,source.receipt
        T.observe_transitions!(memory,pre.observation,post.observation,source.event,pre.event["event_id"],proposal,
            T.public_components(source.before),T.public_components(last(post.observation.frames));pattern=T.receipt_pattern(pre,post))
    end
    first,second=experience((0x02,0x01),"one"),experience((0x03,0x01),"two")
    for source in (first,second)
        @test isempty(T.observed_effects(source.prior,source.receipt).effects)
        observe(memory,source)
    end
    for phase in (0,1,3)
        row=memory.support_observations[((0,1,"1"),phase)][second.event]
        @test row.aligned && row.before==row.after
    end
    @test !isempty(memory.support_relations.pairs)
    agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
    memory=agenda.transitions
    T.expand_transition_frontier!(memory,96)
    key=only(k for (k,p) in memory.support_relations.proofs if p.phase==2 && p.offset==(4,0))
    proof=memory.support_relations.proofs[key]
    @test proof.expression.body=="(support_color_transfer (confirmed_before_role ?#0) (confirmed_output_role ?#1) (relative_color_read (confirmed_before_role ?#0) (vec i4 i0)))"
    @test proof.expression.inputs[1].arguments!=proof.expression.inputs[2].arguments
    @test proof.cells==["proven","proven"] && proof.rank>=1 && (4,0) in proof.pivots
    @test proof.extent==[first.event,second.event] && proof.possible==proof.extent
    @test !memory.candidates[key].supported

    function dispatch(source)
        obs=source.prior.observation
        groups=T.public_components(source.before)
        ranking=[(;action,rank=(0,),reason="uncovered")]
        offers=T.transition_experiments(agenda,obs,(;groups,ranked=ranking),T.relation_context(obs))
        offer=only(o for o in offers if !isnothing(o.obligation) && hasproperty(o.obligation,:endpoint_variable) &&
            o.obligation.endpoint_variable==T.pixel_variable(2,2,1) && any(m->m.definition==key,o.obligation.models))
        frozen=T.bind_transition_trials(agenda,offer,obs,action,groups;before_ref=source.prior.event["event_id"])
        task=T.relation_task_record(frozen)
        prediction=T.relation_prediction((before_ref=source.prior.event["event_id"],),only(ranking),nothing,task)
        return (;frozen,task,prediction)
    end
    held=experience((0x04,0x01),"source-external")
    dispatched=dispatch(held)
    trial=only(t for t in dispatched.task.transitions if t.key==key)
    @test dispatched.prediction.payload["predicted_values"]["endpoint-relation-"*key]==proof
    @test [r.predicted_value for r in trial.query_refs if hasproperty(r,:variable)]==[4,1]
    @test all(q->q.phase==1,[q for q in trial.query_refs if hasproperty(q,:variable)])
    feedback=observe(memory,held,dispatched.frozen)
    check=only(r for r in feedback.checks if r.key==key)
    @test check.status==:established && memory.candidates[key].supported
    @test [r.observed_value for r in check.queries if hasproperty(r,:variable)]==[4,1]
    @test all(q->q.agreement==:established,[q for q in check.queries if q.window==:recovery])

    conflict=experience((0x05,0x01),"counterexample";observed=(0x06,0x01))
    disagreed=dispatch(conflict)
    checks=observe(memory,conflict,disagreed.frozen).checks
    outcome=only(r for r in checks if r.key==key)
    @test outcome.status==:refuted && hasproperty(outcome,:revision)
    @test !memory.candidates[key].supported && !isempty(memory.candidates[key].condition.rows)
    @test only(q.observed_value for q in outcome.queries if q.agreement==:refuted)==6
end
