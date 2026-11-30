using Test, TddESCat
const V14Control = TddESCat

@testset "Local program interfaces learn and settle only their required public outputs" begin
    T = V14Control
    action = Dict("id"=>1)
    frame = zeros(UInt8,12,12)
    frame[4:5,3:4] .= 3
    frame[9:10,8:9] .= 4
    final = zeros(UInt8,12,12)
    final[4:5,4:5] .= 3
    final[9:10,9:10] .= 4
    role(f,c) = only(g for g in T.public_components(f) if first(g)[3] == c)
    agent,other = role(frame,3),role(frame,4)
    after_agent,after_other = role(final,3),role(final,4)
    effect(a,b) = T.local_effect(:translation,a,b,[1,0],union(T.effect_points(a),T.effect_points(b)))
    local_effect,remote_effect = effect(agent,after_agent),effect(other,after_other)
    receipt(ref,items,residual) = T.PublicEffects(ref,"prior",action,1,1,items,residual,
        String[],Dict{String,Any}(),true,length(items),T.MeterBinding[],String[])
    observed = receipt("e1",[remote_effect,local_effect],[(11,11)])
    required = T.sequence_effect_record(local_effect)
    step = Dict{String,Any}("action"=>action,"effects"=>[required],"before_ref"=>"e0")
    program = T.LearnedProgram("publication","move",1,["train-a","train-b"],[step,step],[[(0,0)]],nothing)
    cursor = T.ProgramCursor(program,1,Any[])
    model(a) = T.EffectModel(:translation,T.shape_template(a),nothing,[1,0],T.ColorCell[],false)
    fragment(a) = (;family=:translation,basis=a,value=T.anchor(a),expected=(1,0))
    fragments = [fragment(other),fragment(agent)]
    choice = (model=(rule=(effects=[model(other),model(agent)],),),fragments=fragments)
    item = only([(action=action,chosen=choice)])
    selected = T.current_program_step(cursor,(ranked=[item],))
    @test selected.program_ports == [2]
    local_key,remote_key = T.scope_key(fragments[2]),T.scope_key(fragments[1])
    assessment = (assessments=Dict(local_key=>"supported",remote_key=>"refuted"),)
    first_result = T.program_receipt!(cursor,selected,assessment,observed)
    @test first_result.response == "advance"
    @test [c.query for c in first_result.checks] == [local_key]
    @test cursor.outputs == [after_agent] && cursor.next_step == 2
    @test T.program_receipt!(cursor,selected,assessment,observed) === first_result
    @test_throws ErrorException T.program_receipt!(cursor,merge(selected,(action=Dict("id"=>2),)),assessment,observed)
    @test cursor.next_step == 2
    @test isnothing(T.current_program_step(cursor,(ranked=[item],)))
    next_parts = [fragment(after_other),fragment(after_agent)]
    next_choice = merge(choice,(fragments=next_parts,))
    next = T.current_program_step(cursor,(ranked=[(action=action,chosen=next_choice)],))
    @test !isnothing(next)
    uncertain = T.program_receipt!(cursor,next,(assessments=Dict(),),receipt("e2",T.LocalEffect[],[(3,4)]))
    @test uncertain.response == "effect_query_unknown" && cursor.next_step == 2
    @test all(c->c.result == "unknown",uncertain.checks)
    # An untested compositional interface may predict a local output for
    # experiment while the ordinary mechanism abstains on its guard.
    rule = (id="move-rule",action_id=1,effects=[model(other),model(agent)])
    knowledge = (active=[(rule=rule,)],)
    forecast = (choice=(model=rule,fragments=next_parts),claims=[],qualification="learned_condition_unknown")
    abstain = (action=action,chosen=nothing,forecasts=[forecast])
    probe = T.program_interface_probe(cursor,(ranked=[abstain],),knowledge)
    @test isnothing(probe.chosen) && probe.program_ports == [2]
    claim = T.freeze_program_probe((before_ref="e2",),probe,["training"],nothing)
    key = T.program_query(probe,only(T.program_fragments(probe)))
    @test claim.payload["query_scope"] == [key] && claim.payload["guard_truth"] == "unknown"
    @test claim.payload["predicted_values"][key] == (1,0) && "e2" in claim.payload["event_reads"]
    seen = receipt("e3",T.LocalEffect[],T.Pixel[])
    negative = T.measure_program_probe(probe,final,seen,T.public_components(final))
    @test T.program_receipt!(cursor,probe,negative,seen).response == "effect_refuted"
    outside = merge(abstain,(forecasts=[merge(forecast,(qualification="learned_condition_false",))],))
    @test isnothing(T.program_interface_probe(cursor,(ranked=[outside],),knowledge))
    twin = [(x+5,y,c) for (x,y,c) in after_agent]
    xx,yy = T.anchor(twin)
    click = (action=Dict("id"=>6,"x"=>xx,"y"=>yy),reason="public_selection",forecasts=[])
    empty_click = merge(click,(action=Dict("id"=>6,"x"=>0,"y"=>0),))
    probes = T.program_binding_offers(cursor,(ranked=[click,empty_click],groups=[after_agent,twin]))
    @test length(probes)==1 && only(probes).item.action == click.action
    @test only(probes).note["observes_selection"] && isempty(only(probes).note["definitions"])
    @test cursor.next_step==2 && isnothing(cursor.repair)
    @test !T.suffix_reads_residual(observed,local_effect)
    @test T.suffix_reads_residual(receipt("r2",[local_effect],[(2,3)]),local_effect)
    inputs = [agent[1:2],agent[3:4]]
    @test T.program_interfaces_match([(0,0),(0,1)],[agent],inputs)
    @test !T.program_interfaces_match([(0,0),(0,1)],[agent],[agent[1:2],agent[2:3]])
    @test T.program_interfaces_match([(0,0),(1,0)],inputs,[agent])
    @test !T.program_interfaces_match([(0,0)],[(instance="a",value=3)],[(instance="b",value=3)])
    # Each confirmed prefix has its own place in the restored execution
    # frontier. Another program's dispatch cannot consume it.
    others = [T.ProgramCursor(program,1,Any[]) for _ in 1:2]
    pending = Dict{String,T.ProgramCursor}()
    for (i,c) in enumerate(others)
        e = receipt("source-$i",[local_effect],T.Pixel[])
        T.program_receipt!(c,selected,assessment,e)
        T.remember_program_prefix!(pending,c)
    end
    @test length(pending) == 2
    restored = T.unpack_cognition(T.JSON.parse(T.JSON.json(T.pack_cognition((;pending,current=first(others))))))
    @test restored.pending[T.program_execution_ref(restored.current)] === restored.current
    @test isempty(T.transport_program_frontier!(pending,first(others),seen,T.public_components(final);frame=final))
    @test length(T.transport_program_frontier!(pending,first(others),seen,[other])) == 1
    @test length(pending)==2 && isnothing(first(others).binding_gap) && last(others).binding_gap.event=="e3"
    @test isnothing(T.current_program_step(last(others),(ranked=[item],)))
    first(others).repair = (scope="withdrawn-here",reads=["failed"],conditions=[])
    failed = Dict{String,NamedTuple}("withdrawn-here"=>(event="failed",queries=["move"],suspended=first(others)))
    T.close_program_context!(pending,failed,"new-level")
    @test isempty(pending) && failed["withdrawn-here"].revision.scope == "withdrawn-here"
    @test !haskey(failed["withdrawn-here"],:suspended)
end

@testset "Goal regression and different first commands all reach common arbitration" begin
    T = V14Control
    frame = zeros(UInt8,10,10)
    frame[4:5,4:6] .= 7
    obs = (levels_completed=0,frames=[frame],available_actions=[1,2,3])
    exact = T.PublicPreparation("goal",0,[1,2,3],Dict("id"=>2),
        (kind=:observed_context,context=T.relation_context(obs)),["success"],nothing)
    @test T.goal_truth(exact,frame,[0]) == T.proven
    @test T.goal_truth(exact,zeros(UInt8,10,10),[0]) == T.disproven
    function row(action)
        (;action=Dict("id"=>action),reason="prepared",projection=nothing)
    end
    base = row(1)
    decision = (ranked=[base,row(2),row(3)],groups=T.public_components(frame))
    goals = T.public_goal_offers([exact],T.RelationAgenda(),T.OnlineKnowledge(),obs,[0],decision,16,[],4)
    @test only(goals).item.action == row(2).action
    @test only(goals).note["event_reads"] == ["success"]
    offer = (item=row(3),cursor=(next_step=2,),forecast=nothing,note=Dict("use_scope"=>"different"),attempt=nothing)
    prior = T.ServiceRound()
    function arbitrate()
        T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,goal_offers=goals,
            program_offers=[offer],continuing_contact=false,conditional=false,object_probes=false,service=prior)
    end
    served = Set{Int}()
    for i in 1:3
        a = arbitrate()
        @test Set(get.([p.action for p in a.candidates],"id",0)) == Set(1:3)
        push!(served,a.choice.action["id"])
        @test !isnothing(a.program_offer) == (a.choice.action["id"] == 3)
        @test !isnothing(a.goal_offer) == (a.choice.action["id"] == 2)
        T.settle_service!(prior,a,Dict("completion"=>"confirmed","event_id"=>"r$i","action"=>a.choice.action))
    end
    @test served == Set(1:3)
    equivalent = merge(offer,(note=Dict("use_scope"=>"other-program","purpose"=>"execute_program"),))
    joint = T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,goal_offers=(),
        program_offers=[offer,equivalent],conditional=false,continuing_contact=false,object_probes=false)
    @test joint.choice.action == row(3).action
    @test length(intersect(joint.served,[p.question for p in joint.candidates if p.source == :program])) == 1
    repaired = merge(offer,(cursor=(next_step=2,repair=(scope="counterexample",)),note=Dict(
        "use_scope"=>"bound-at-current-site","service_question"=>"open-prefix","purpose"=>"test_program_interface")))
    contested = T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,goal_offers=(),
        program_offers=[offer,repaired],conditional=false,continuing_contact=false,object_probes=false)
    @test contested.program_offer === repaired
    q = last(contested.candidates).question
    repaired.note["use_scope"] = "rebased-under-current-history"
    rebased = T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,goal_offers=(),
        program_offers=[repaired],conditional=false,continuing_contact=false,object_probes=false)
    @test last(rebased.candidates).question == q
end


@testset "A public counterexample creates a scoped, experimentally restorable program interface" begin
    T = V14Control
    f = zeros(UInt8,12,12)
    f[7:9,3:5] .= 0x03
    f[2:3,8:9] .= 0x07
    blocked = copy(f)
    blocked[2:3,8:9] .= 0x06
    good = only(g for g in T.public_components(f) if first(g)[3] == 7)
    bad = only(g for g in T.public_components(blocked) if first(g)[3] == 6)
    act(id) = Dict("id"=>id)
    step = Dict{String,Any}("action"=>act(2),"before_ref"=>"learned-before","event_ref"=>"learned-after",
        "effects"=>[],"interface_inputs"=>T.program_shape_facts(f))
    p = T.LearnedProgram("pub","d",1,["learned-after"],[step,step],[Tuple{Int,Int}[]],nothing)
    cursor = T.ProgramCursor(p,2,Any[])
    obs = (levels_completed=0,available_actions=[1,2,3],frames=[blocked])
    result = (response="effect_refuted",step=2,event="failed",checks=[(query="bound-output",result="refuted")])
    gap = T.reopen_program_interface!(cursor,obs,result,"live-scope")
    @test gap.scope == "live-scope" && gap.step == 2 && gap.rejected_queries == ["bound-output"]
    @test !T.program_repair_ready(cursor,blocked) && T.program_repair_ready(cursor,f)
    e = T.local_effect(:pigment,bad,good,[6,7],union(T.effect_points(bad),T.effect_points(good)))
    sample = T.PublicEffects("switch-witness","source",act(3),1,1,[e],T.Pixel[],String[],
        Dict{String,Any}(),true,1,T.MeterBinding[],String[])
    agenda = T.RelationAgenda()
    push!(agenda.samples,T.RelationSample(sample,0,1,"a","b","r",0,0,"NOT_FINISHED",false,false,
        [1,2,3],nothing,nothing,nothing,NamedTuple[]))
    decision = (ranked=[(action=act(i),reason="ordinary",projection=nothing) for i in 1:3],groups=T.public_components(blocked))
    options = T.program_repair_offers(cursor,agenda,T.OnlineKnowledge(),obs,[0],decision,32,(),3)
    @test !isempty(options) && all(o->o.item.action == act(3),options)
    @test all(o->"failed" in o.note["event_reads"] && "switch-witness" in o.note["event_reads"],options)
    @test all(o->o.repair_cursor === cursor,options) && cursor.next_step == 2
    repeated_action = T.PublicEffects("same-action-prepares","other-source",act(2),1,1,[e],T.Pixel[],String[],
        Dict{String,Any}(),true,1,T.MeterBinding[],String[])
    pool = T.OnlineKnowledge()
    pool.observations["same-action-prepares"] = repeated_action
    purposes = T.program_repair_offers(cursor,agenda,pool,obs,[0],decision,32,(),3)
    @test any(o->o.item.action==act(2) && "same-action-prepares" in o.note["event_reads"],purposes)
    changed = copy(blocked)
    changed[7:9,3:5] .= 0x00
    changed[7:9,6:8] .= 0x03
    again = merge(obs,(frames=[changed],))
    repeated = merge(result,(event="failed-again",))
    refined = T.reopen_program_interface!(cursor,again,repeated,"different-context")
    @test refined.scope=="live-scope" && refined.failures==["failed","failed-again"]
    @test all(c->(c.template in T.program_shape_facts(changed)) != c.present,refined.conditions)
    @test all(c->c in gap.conditions,refined.conditions)
    next_offers = T.program_repair_offers(cursor,agenda,T.OnlineKnowledge(),again,[0,1],decision,32,(),3)
    @test !isempty(next_offers) && all(o->all(ref->ref in o.note["event_reads"],refined.failures),next_offers)
    varied = copy(changed)
    varied[2:3,8:9] .= 0x07
    second_step = merge(step,Dict("interface_inputs"=>T.program_shape_facts(varied),
        "before_ref"=>"different-before","event_ref"=>"different-success"))
    second = T.LearnedProgram("pub","d",1,["different-success"],[second_step,second_step],[Tuple{Int,Int}[]],nothing)
    fresh = T.ProgramCursor(p,2,Any[])
    many = T.reopen_program_interface!(fresh,obs,result,"shared-scope";programs=[p,second])
    @test all(ref->ref in many.reads,["learned-after","different-success","failed"])
    @test all(c->(c.template in T.program_shape_facts(varied))==c.present,many.conditions)
end

@testset "Multiple public failures can require a conjunction of interface predicates" begin
    T=V14Control
    frame(a,b) = begin
        f=zeros(UInt8,10,12)
        f[2:3,2:3] .= a
        f[7:8,8:9] .= b
        f
    end
    positive = frame(3,7)
    left_failed, right_failed = frame(4,7), frame(3,8)
    step = Dict{String,Any}("action"=>Dict("id"=>2),"event_ref"=>"training-after","before_ref"=>"training-before",
        "interface_inputs"=>T.program_shape_facts(positive),"effects"=>[])
    p = T.LearnedProgram("publication","interface",1,["training-after"],[step,step],[Tuple{Int,Int}[]],nothing)
    cursor = T.ProgramCursor(p,2,Any[])
    reject(ref) = (response="effect_refuted",step=2,event=ref,checks=[(query="required-output",result="refuted")])
    T.reopen_program_interface!(cursor,(frames=[left_failed],),reject("missing-left"),"scope")
    revision=T.reopen_program_interface!(cursor,(frames=[right_failed],),reject("missing-right"),"latest-use")
    @test isempty(revision.conditions) && length(revision.alternatives)==4
    @test all(terms->length(terms)==2,revision.alternatives) && Set(keys(revision.failure_inputs))==Set(revision.failures)
    @test revision.scope == "scope" && T.program_repair_ready(cursor,positive)
    @test !T.program_repair_ready(cursor,left_failed) && !T.program_repair_ready(cursor,right_failed)
    @test !T.program_repair_ready(cursor,frame(4,8))
    # A missing valuation in a previous snapshot cannot license a new guard.
    cursor.repair=Base.structdiff(revision,(;failure_inputs=nothing))
    resumed=T.reopen_program_interface!(cursor,(frames=[positive],),reject("same-context"),"again")
    @test isempty(resumed.alternatives) && !T.program_repair_ready(cursor,positive)
end

@testset "Several calibrated measurements can acquire distinct movement-use evidence" begin
    T = V14Control
    ctrl = T.VisualControl()
    frame = zeros(UInt8,18,18)
    function met(x,y)
        b = T.Window(x,y,4,1)
        frame[y:y+2,x:x+5] .= 8
        frame[y+1,x+1:x+4] .= 6
        frame[y+1,x+1:x+2] .= 11
        return T.MeterBinding(T.MeterFace(b,0x0b,0x08,"face-$x"),0x06,false,"cal-$x")
    end
    bindings = [met(2,2),met(9,8)]
    for (i,b) in enumerate(bindings)
        id = T.meter_identity(b)
        use = ctrl.meters[id] = T.VisualMeterUse(b)
        here = ((2,3),())
        t = Dict{String,NamedTuple}()
        use.contrasts[(1,here)] = t
        t["spend-$i"] = (before=3,after=2,moved=true,event="spend-$i")
        @test isempty(T.meter_control_actions(use))
        t["zero-$i"] = (before=0,after=0,moved=false,event="zero-$i")
        @test T.meter_control_actions(use)[1] == ["spend-$i","zero-$i"]
        T.record_meter_transition!(use.dynamics,1,(),false,true,3,2,"spend-$i")
    end
    model = T.visual_meter_model(ctrl)
    @test length(model.scopes) == 2
    live = T.resource_readings(model,frame)
    possible = T.visual_meter_prediction(ctrl,model,1,(),live,false)
    @test length(possible.value) == 2 && all(x->(1 in last(x) && 2 in last(x)),possible.value)
    @test all(ref->ref in possible.reads,["spend-1","spend-2","zero-1","zero-2"])
    @test !T.visual_exhaustion_proven(ctrl,(available_actions=[1],frames=[frame]))
    p = T.LearnedProgram("pub","meter",1,["train"],[Dict(),Dict()],[[(0,0)]],nothing)
    c = T.ProgramCursor(p,2,[(instance=T.meter_identity(first(bindings)),value=3)])
    unchanged = T.PublicEffects("other","prior",Dict("id"=>1),0,0,T.LocalEffect[],T.Pixel[],
        String[],Dict{String,Any}(),true,0,bindings,String[])
    @test T.transport_program_outputs!(c,unchanged,T.public_components(frame);frame) == :observed
    @test only(c.outputs).value == 2
    push!(unchanged.uncertain_meters,T.meter_identity(first(bindings)))
    @test T.transport_program_outputs!(c,unchanged,T.public_components(frame);frame) == :unresolved
    confounded = T.VisualMeterUse(first(bindings))
    confounded.contrasts[(1,((2,3),()))] = Dict{String,NamedTuple}(
        "a"=>(before=3,after=2,moved=true,event="a",other_values=(("second",3),)),
        "b"=>(before=0,after=0,moved=false,event="b",other_values=(("second",0),)))
    @test isempty(T.meter_control_actions(confounded))
    use = ctrl.meters[T.meter_identity(first(bindings))]
    only(values(use.contrasts))["zero-moved"] = (before=0,after=0,moved=true,event="zero-moved")
    @test length(T.visual_meter_model(ctrl).scopes) == 1
end


@testset "Local output qualifications preserve role, scene and receipt phase" begin
    T = V14Control
    f0 = zeros(UInt8,12,12)
    f0[3:4,3:4] .= 2
    f1 = copy(f0)
    f1[3:4,3:4] .= 4
    f2 = copy(f0)
    f2[3:4,3:4] .= 7
    function receipt(id,prior,action,frames)
        obs = T.PublicObservation("test","run",frames,"NOT_FINISHED",0,1,Dict("id"=>action),[1],false)
        return (;observation=obs,event=Dict("event_id"=>id,"before_ref"=>prior,"sequence"=>action+1,"response_blob"=>id))
    end
    sample = T.observed_effects(receipt("before",nothing,0,[f0]),receipt("after","before",1,[f1,f2]))
    e = only(filter(e->e.family == :pigment,sample.effects))
    @test T.local_query_observation(sample,e,0)==4 && T.local_query_observation(sample,e,1)==7
    function alternative(alt,extra=Dict())
        T.PublicEffects(sample.event_id,sample.before_id,sample.action,sample.frame_before,sample.frame_after,
            sample.effects,sample.residual,[alt],merge(sample.public_delta,extra),false,0,T.MeterBinding[],String[])
    end
    @test T.local_output_observed(alternative("ambiguous_selection_binding"),e)
    outside = [[(10,10,0x06)]]
    @test T.local_output_observed(alternative("competing_support_correspondences",Dict("competing_supports"=>outside)),e)
    @test !T.local_output_observed(alternative("competing_support_correspondences",Dict("competing_supports"=>[e.before])),e)
    @test !T.local_output_observed(alternative("different_frame_domains"),e)
    @test !T.local_output_observed(alternative("unregistered_observer_conflict"),e)
end

@testset "Semantic rows retain independent contact, boundary and visual witnesses" begin
    T = V14Control
    first_value = T.VisualValue(1,1,0x01,0x03)
    later_value = T.VisualValue(1,1,0x01,0x04)
    field = T.VisualField(T.Window(1,1,1,1),0x00,1)
    site = T.VisualSite(field,first_value,"site")
    facts = T.ContactFacts([((2,2),site)],1)
    row(i) = T.ContactSample(0,(2,2),first_value,site,field,(1,2),1,:entered,
        "prior-$i","event-$i",[(0,0,0x03)],"origin-$i",facts,"NOT_FINISHED")
    ten = [row(i) for i in 1:10]
    fit = T.fit_contact_guards([ten;ten[1];ten[1]])
    view = T.contact_conditions(fit,T.contact_signature(first_value,first_value),facts,1)
    @test length(fit.examples) == 1 && length(view.sample_events) == length(view.occurrences) == 10
    @test all("event-$i" in view.reads for i in 1:10)
    second = T.ContactSample(0,(4,2),first_value,site,field,(1,2),2,:entered,
        "prior-1","event-1",[(0,0,0x03)],"origin-1",T.ContactFacts([((2,2),site),((4,2),site)],2),"NOT_FINISHED")
    both = [first(ten),second]
    @test T.joint_progress_values((:remaining_sites,:previous_action),both,T.progress_witnesses.(both)) ==
        [(1,1),(2,2)]
    revised = T.fit_contact_guards(ten[2:end])
    @test revised.judgments == fit.judgments && "event-1" ∉ revised.reads && "event-2" in revised.reads

    control,spatial = T.VisualControl(),T.SpatialLearning()
    spatial.role = [(0,0,0x03)]
    spatial.floors[0x00] = 1
    frame = zeros(UInt8,8,8)
    frame[3,4] = 7
    patch = (0x00,0x07)
    for i in [1:10;1;1]
        event = "event-$i"
        T.observe_boundary_motion!(control.boundary_rules,spatial,frame,
            (first_landing=(2,2),after=(3,2),event=event))
        push!(control.contacts,T.VisualContact((2,2),0,0,patch,T.VisualTransition(first_value,later_value,event)))
    end
    b = T.boundary_projection(control.boundary_rules,spatial,frame,(2,2))
    @test Set(b.reads) == Set(view.sample_events) && length(control.boundary_rules[0x07]) == 10
    vis = T.learned_visual_transitions(control,(moving=Dict(),action_offset=0),spatial)
    @test Set(T.visual_prediction(vis,patch,first_value).reads) == Set(view.sample_events) && length(vis[patch]) == 10
    filter!(r->r.event!="event-1",control.boundary_rules[0x07])
    @test length(T.boundary_projection(control.boundary_rules,spatial,frame,(2,2)).reads) == 9
end

@testset "A stationary witness allows local endpoints into the mechanism corpus" begin
    T = V14Control
    function scene(shift;fixed)
        frame = zeros(UInt8,18,28)
        for (x,y,color) in ((3,3,0x03),(11,3,0x05),(4,10,0x08),(20,10,0x0c))
            left = fixed && color==0x0c ? x : x+shift
            frame[y:y+1,left:left+1] .= color
        end
        return frame
    end
    function entry(ref,prior,id,frame)
        obs=T.PublicObservation("test","session",[frame],"NOT_FINISHED",0,1,Dict("id"=>id),[2],false)
        return (event=Dict("event_id"=>ref,"before_ref"=>prior),observation=obs)
    end
    a=entry("a",nothing,0,scene(0;fixed=true))
    b=entry("b","a",2,scene(2;fixed=true))
    c=entry("c","a",2,scene(2;fixed=false))
    corpus=T.relation_corpus([(a,b),(a,c)])
    @test !only(corpus.compiled).output.complete
    @test corpus.dispositions["b"]=="compiled_with_unresolved_interpretation"
    @test length(only(values(corpus.bindings))["qualified_queries"])==3
    @test corpus.dispositions["c"]=="ambiguous_scene_transform"
end


@testset "Deferred search retains its immutable consumer and search identity" begin
    T=V14Control
    mktempdir() do root
        store=T.RunStore(root)
        job=joinpath(root,"learning","job-000001")
        path=joinpath(job,"input","manifest.json")
        T.atomic_json(path,Dict("evidence_snapshot_id"=>"frozen-program-source"))
        frozen=(kind=:policy,agenda=T.RelationAgenda(),sources=["command-1"])
        T.save_learning_input(store,joinpath(job,"frozen-consumer.json"),frozen)
        recovered=T.load_learning_input(store,joinpath(job,"frozen-consumer.json"))
        @test recovered.kind==:policy && recovered.sources==frozen.sources
        work=only(T.pending_learning_work(store))
        @test work.manifest==T.content_hash(read(path)) && work.source=="frozen-program-source"
        @test work.frontier==joinpath("job-000001","output","search-state")
        T.atomic_json(joinpath(job,"assessment.json"),Dict("complete"=>true))
        @test isempty(T.pending_learning_work(store))
        scope = Dict("events"=>["a","b"],"steps"=>[Dict("effects"=>[]),Dict("effects"=>[])])
        corpus = (programs=["sequence"],slots=[[]],scopes=[scope])
        key = T.program_corpus_key(corpus)
        ledger = T.program_cohort_ledger(store,corpus)
        @test ledger["unsubmitted"]==1 && only(ledger["groups"])["id"]==key
        T.atomic_json(joinpath(job,"program-submission.json"),Dict("key"=>key,"cohort"=>nothing,
            "snapshot"=>"sequence-"*key,"evidence"=>scope["events"]))
        @test T.program_cohort_ledger(store,corpus)["search_incomplete"]==1
        T.atomic_json(joinpath(job,"assessment.json"),Dict("search_complete"=>true))
        complete = T.program_cohort_ledger(store,corpus)
        @test complete["unsubmitted"]==0 && complete["search_complete"]==1
    end
end
