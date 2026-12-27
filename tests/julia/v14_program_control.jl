using Test, TddESCat
const V14Control = TddESCat

@testset "An observed program command is reusable across equivalent publications" begin
    T=V14Control
    old=(;publication="first",definition="program",step=1,parameter="1",scene="public",
        contract=(;denominator=2,offset=(1,1)),point=(4,5),support="observed")
    latest=merge(old,(;publication="second"))
    @test T.program_role_scope(old)!=T.program_role_scope(latest)
    @test T.program_role_identity(old)==T.program_role_identity(latest)
    @test all(T.program_role_identity(merge(latest,change))!=T.program_role_identity(old)
        for change in ((;point=(4,6)),(;step=2),(;scene="different"),(;parameter="2"),(;definition="different")))
    @test isnothing(T.program_role_observation(nothing,latest))
end

@testset "Program inputs retain the exact confirmed scalar output they read" begin
    T=V14Control
    port=(;family=:measurement,instance="meter",basis=49)
    value=T.program_input(port)
    previous=(;event="previous",step=1,response="advance",verified_outputs=Dict(1=>value))
    cursor=(;next_step=2,receipts=Dict("previous"=>previous),program=(;shared=[[(0,0),(0,1)]]))
    choice=(;fragments=[port])
    item=(;chosen=choice)
    @test only(T.program_shared_numeric_inputs(cursor,item,[1]))==
        (;event="previous",step=1,source_port=1,target_port=1,family=:measurement,value)
    wrong=merge(item,(;chosen=(;fragments=[merge(port,(basis=48,))])))
    @test isempty(T.program_shared_numeric_inputs(cursor,wrong,[1]))
    pending=merge(cursor,(;receipts=Dict("previous"=>merge(previous,(response="effect_query_unknown",)))))
    @test isempty(T.program_shared_numeric_inputs(pending,item,[1]))
end

@testset "A numeric program experiment shares only the measured command" begin
    T=V14Control
    action=Dict("id"=>6,"x"=>11,"y"=>12)
    base=(;action,reason="uncovered",chosen=nothing,unvisited=true)
    candidate=merge(base,(;reason="test_program_numeric_step",program_ports=[1],program_numeric_probe=(;),
        program_choice=(;fragments=[(;family=:measurement,instance="meter",basis=50,expected=49)])))
    offer=(;item=candidate,cursor=(;next_step=1,repair=nothing),forecast=nothing,
        note=Dict("purpose"=>"test_program_interface","use_scope"=>"measurement"))
    service=T.ServiceRound()
    propose(offers=())=T.task_arbitration(base,nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,program_offers=offers,service)
    original=propose()
    push!(service.remaining,original.choice.question)
    ticket=propose([offer])
    @test ticket.choice==original.choice && ticket.program_offer===offer
    other=merge(offer,(;item=merge(candidate,(;action=Dict("id"=>6,"x"=>10,"y"=>12)))))
    @test isnothing(propose([other]).program_offer)
    competing=merge(offer,(;item=merge(base,(;reason="revalidated_learned_program",)),
        note=Dict("purpose"=>"execute_program","use_scope"=>"control")))
    control=T.task_arbitration(base,nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,program_offers=[competing])
    control_question=only(p.question for p in control.candidates if p.source==:program)
    push!(service.remaining,control_question)
    @test propose([offer,competing]).program_offer===competing
    numeric=(;ports=[(;query="meter-49")])
    contracts=T.freeze_question_contracts(ticket,candidate,"before",(),nothing;program_numeric=numeric)
    contract=only(c for c in contracts if hasproperty(c,:program_numeric))
    @test contract.queries==["meter-49"]
    @test all(!p.control for p in ticket.candidates if p.question==contract.question)
    event=Dict("action"=>action,"event_id"=>"receipt","before_ref"=>"before","completion"=>"confirmed")
    row=(;query="meter-49",before="before",event="receipt",applicability=:experimental,result="refuted")
    @test T.question_result(contract,Dict(),(;program_numeric=[merge(row,(;event="other"))]);event="receipt") ==
        (:pending,:needs_observation)
    feedback=T.settle_service!(service,merge(ticket,(;contracts)),event;
        observations=(;program_numeric=[row]))
    observed=only(r for r in feedback.questions if r.question==contract.question)
    @test observed.status==:resolved && observed.reason==:checked_program_numeric_prediction
end

@testset "Ordinary public history and prospective tickets keep distinct arbitration identities" begin
    T=V14Control
    action=Dict("id"=>1)
    item=(;action,reason="base",chosen=nothing)
    offer(history)=(;action,intent=:test_preparation_omission,tests=NamedTuple[],reads=String[],
        obligation=(;context="published",history))
    inputs=[offer(()),offer(((1,-1,-1),))]
    chosen=T.task_arbitration(item,nothing,nothing,inputs,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=())
    relation=filter(x->x.source==:relation,chosen.candidates)
    @test length(relation)==2
    @test allunique(p.question for p in relation)
    @test Set(p.subject[5].history for p in relation)==Set(x.obligation.history for x in inputs)
    @test isnothing(T.prospective_history_ticket(first(inputs).obligation.history))
    @test T.prospective_history_ticket((;ticket="prospective",scope="scope",state="state"))=="prospective"
end

@testset "A matched history diagnosis gives an untried ordinary option its original rank" begin
    T=V14Control
    click(x,y)=Dict("id"=>6,"x"=>x,"y"=>y)
    base=(;action=click(63,63),reason="uncovered",chosen=nothing)
    novel=(;action=click(0,0),reason="probe_visible_object",goal=nothing)
    history=(;scope="history",ticket="matched",window=2,continuation=false,answer="unknown",state=nothing,
        probe=(;source="observed"))
    offer(h)=(;action=click(6,20),intent=:test_history_response,tests=(),obligation=(history=h,))
    window=(;request=Dict("id"=>"review","window"=>"completed-window","action_id"=>6),
        visited=Set([T.action_key(offer(history).action)]),routing_version=2)
    choose(review=nothing,h=history;service=T.ServiceRound())=T.task_arbitration(base,nothing,[novel],[offer(h)],nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,window_history=review,service)
    original=choose()
    reviewed=choose(window)
    waiting=merge(window,(routing_version=3,))
    ready=choose(waiting)
    @test ready.history_review==reviewed.history_review && isnothing(ready.history_release)
    without=T.task_arbitration(base,nothing,[novel],nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,window_history=waiting)
    @test without.history_wait.reason==:no_history_start && !without.history_release.allowed
    @test !without.history_release.selected && without.history_release.request==window.request["id"]
    @test original.choice.action==offer(history).action
    @test reviewed.choice.action==novel.action
    @test reviewed.history_review.original==original.choice
    @test reviewed.history_review.selected==reviewed.choice
    @test reviewed.ready==original.ready && reviewed.candidates==original.candidates
    @test isnothing(reviewed.history_wait)
    rotated=T.ServiceRound()
    push!(rotated.receipts,"previous-receipt")
    @test choose(merge(window,(;routing_version=1));service=rotated).history_wait.reason==:ordinary_not_intervention
    deferred=choose(window;service=rotated)
    @test deferred.choice==reviewed.choice && deferred.ready==original.ready
    @test deferred.history_review.deferred==(;ordinary=original.choice,starts=[original.choice.question])
    push!(window.visited,T.action_key(novel.action))
    held=choose(window)
    @test isnothing(held.history_review) && held.choice==original.choice
    @test held.history_wait.reason==:previously_confirmed && held.history_wait.candidate==novel.action
    @test choose(window;service=rotated).history_wait.reason==:previously_confirmed
    empty!(window.visited)
    controlled=choose(window,merge(history,(controlled_requirement=(;source="bound"),)))
    @test isnothing(controlled.history_review) && controlled.history_wait.reason==:incompatible_history_start
end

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
    condition = (atoms=T.MotionPredicate[],)
    choice = (model=(rule=(effects=[model(other),model(agent)],),condition=condition),fragments=fragments)
    item = only([(action=action,chosen=choice)])
    selected = T.current_program_step(cursor,(ranked=[item],))
    @test selected.program_ports == [2]
    local_key,remote_key = T.scope_key(fragments[2]),T.scope_key(fragments[1])
    assessment = (actual=Dict(local_key=>(1,0),remote_key=>(0,0)),
        assessments=Dict(local_key=>"supported",remote_key=>"refuted"))
    # Explicitly migrate a publication-keyed failure with its archived
    # receipt. An ordinary lookup in the new domain must not search old keys.
    archive=deepcopy(cursor)
    roles=[(1,:translation,T.shape_template(agent),nothing,false,T.program_operands(model(agent),fragment(agent),action))]
    old_key=T.content_hash(T.JSON.json((program.publication,program.definition,1,action["id"],roles,[])))
    bad=(actual=Dict(local_key=>(0,0)),assessments=Dict(local_key=>"refuted"))
    result=T.program_receipt!(archive,selected,bad,observed)
    archive.receipts[observed.event_id]=merge(result,(interface=old_key,))
    archive.program.interfaces[old_key]=(interface=old_key,step=1,event=observed.event_id,version="old-version",
        failures=[observed.event_id],reads=[observed.before_id],confirmed=Dict())
    @test isnothing(T.program_interface_view(archive,selected.program_application,(;),selected))
    previous=(event=Dict("event_id"=>observed.before_id),)
    failed=(event=Dict("event_id"=>observed.event_id,"action"=>action,"before_ref"=>observed.before_id,
        "response_blob"=>T.content_hash("migration-fixture")),)
    @test_throws ErrorException T.migrate_program_interface!(archive,selected,[1],previous,failed,old_key)
    restored=T.migrate_program_interface!(archive,selected,[2],previous,failed,old_key)
    @test restored.interface==selected.program_application.interface && restored.parent=="old-version"
    @test restored.migration.response==failed.event["response_blob"] && restored.failures==[observed.event_id]
    @test Set(keys(archive.program.interfaces))==Set([restored.interface])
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
    # The current boundary can be rebound after an intervening observation.
    # A new position cannot claim the old output as a confirmed input.
    rebound=deepcopy(cursor)
    moved=[(x+2,y,c) for (x,y,c) in after_agent]
    rebound.outputs[1]=moved
    applications=NamedTuple[]
    @test isempty(T.program_port_maps(rebound,(action=action,chosen=next_choice);applications))
    @test isempty(applications)
    shifted=merge(next_choice,(fragments=[fragment(after_other),fragment(moved)],))
    displaced=T.current_program_step(rebound,(ranked=[(action=action,chosen=shifted)],))
    @test !isnothing(displaced) && displaced.program_ports==[2]
    @test isempty(get(displaced.program_application,:shared_roles,()))
    @test only(next.program_application.shared_roles).event=="e1"
    probe_cursor = deepcopy(cursor)
    uncertain = T.program_receipt!(cursor,next,(actual=Dict(),assessments=Dict()),receipt("e2",T.LocalEffect[],[(3,4)]))
    @test uncertain.response == "effect_query_unknown" && cursor.next_step == 2
    @test all(c->c.result == "unknown",uncertain.checks)
    # An untested compositional interface may predict a local output for
    # experiment while the ordinary mechanism abstains on its guard.
    rule = (id="move-rule",action_id=1,effects=[model(other),model(agent)])
    knowledge = (active=[(;rule,condition)],)
    forecast = (choice=(model=rule,fragments=next_parts),claims=[],qualification="learned_condition_unknown")
    abstain = (action=action,chosen=nothing,forecasts=[forecast])
    @test isnothing(T.program_interface_probe(cursor,(ranked=[abstain],),knowledge))
    probe = T.program_interface_probe(probe_cursor,(ranked=[abstain],),knowledge)
    @test isnothing(probe.chosen) && probe.program_ports == [2]
    claim = T.freeze_program_probe((before_ref="e2",),probe,["training"],nothing)
    key = T.program_query(probe,only(T.program_fragments(probe)))
    @test claim.payload["query_scope"] == [key] && claim.payload["guard_truth"] == "unknown"
    @test claim.payload["predicted_values"][key] == (1,0) && "e2" in claim.payload["event_reads"]
    seen = receipt("e3",T.LocalEffect[],T.Pixel[])
    negative = T.measure_program_probe(probe,final,seen,T.public_components(final))
    @test T.program_receipt!(probe_cursor,probe,negative,seen).response == "effect_refuted"
    outside = merge(abstain,(forecasts=[merge(forecast,(qualification="learned_condition_false",))],))
    @test isnothing(T.program_interface_probe(probe_cursor,(ranked=[outside],),knowledge))
    twin = [(x+5,y,c) for (x,y,c) in after_agent]
    xx,yy = T.anchor(twin)
    click = (action=Dict("id"=>6,"x"=>xx,"y"=>yy),reason="public_selection",forecasts=[])
    empty_click = merge(click,(action=Dict("id"=>6,"x"=>0,"y"=>0),))
    probes = T.program_binding_offers(cursor,(ranked=[click,empty_click],groups=[after_agent,twin]))
    @test length(probes)==1 && only(probes).item.action == click.action
    @test only(probes).note["observes_selection"] && isempty(only(probes).note["definitions"])
    @test cursor.next_step==2 && isnothing(cursor.repair)
    @test isempty(T.unresolved_sequence_reads(Dict((11,11)=>Set(["e1"])),[local_effect],nothing))
    @test T.unresolved_sequence_reads(Dict((2,3)=>Set(["r2"])),[local_effect],nothing) == ["r2"]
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
    shared = merge(offer,(note=Dict("use_scope"=>"different","service_question"=>"shared-output"),))
    equivalent = merge(offer,(note=Dict("use_scope"=>"other-program","service_question"=>"shared-output"),))
    joint_service = T.ServiceRound()
    choose_joint() = T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,goal_offers=(),
        program_offers=[shared,equivalent],conditional=false,continuing_contact=false,object_probes=false,
        service=joint_service)
    joint = choose_joint()
    if joint.choice.action == base.action
        T.settle_service!(joint_service,joint,Dict("completion"=>"confirmed","event_id"=>"joint-base","action"=>base.action))
        joint = choose_joint()
    end
    @test joint.choice.action == row(3).action
    @test length(intersect(joint.served,[p.question for p in joint.candidates if p.source == :program])) == 1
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
        "effects"=>[],"interface_inputs"=>T.program_shape_facts(f),
        "interface_observation"=>T.program_interface_snapshot(f))
    p = T.LearnedProgram("pub","d",1,["learned-after"],[step,step],[Tuple{Int,Int}[]],nothing)
    cursor = T.ProgramCursor(p,2,Any[])
    obs = (levels_completed=0,available_actions=[1,2,3],frames=[blocked])
    result = (response="effect_refuted",step=2,before="failed-before",event="failed",interface="fixture-interface",
        checks=[(query="bound-output",result="refuted",raw_effect=false)])
    gap = T.reopen_program_interface!(cursor,obs,result,"live-scope")
    @test gap.scope == "live-scope" && gap.step == 2 && gap.rejected_queries == ["bound-output"]
    @test any(c->c.kind==:interface_query && c.query["kind"]=="template_membership",
        Iterators.flatten(gap.alternatives))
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
    @test all(o->o.note["status"]=="experimental" && isnothing(o.cursor),options)
    @test all(o->"failed" in o.note["event_reads"] && "switch-witness" in o.note["event_reads"],options)
    @test all(o->o.repair_cursor === cursor,options) && cursor.next_step == 2
    changed = copy(blocked)
    changed[7:9,3:5] .= 0x00
    changed[7:9,6:8] .= 0x03
    again = merge(obs,(frames=[changed],))
    repeated = merge(result,(event="failed-again",))
    refined = T.reopen_program_interface!(cursor,again,repeated,"different-context")
    @test refined.scope=="live-scope" && refined.failures==["failed","failed-again"]
    @test !T.program_repair_ready(cursor,changed) && T.program_repair_ready(cursor,f)
    @test any(g->all(c->T.program_condition_value(c,T.program_interface_snapshot(f))==T.proven,g),refined.alternatives)
    next_offers = T.program_repair_offers(cursor,agenda,T.OnlineKnowledge(),again,[0,1],decision,32,(),3)
    @test !isempty(next_offers) && all(o->all(ref->ref in o.note["event_reads"],refined.failures),next_offers)
    varied = copy(changed)
    varied[2:3,8:9] .= 0x07
    second_step = merge(step,Dict("interface_inputs"=>T.program_shape_facts(varied),
        "interface_observation"=>T.program_interface_snapshot(varied),
        "before_ref"=>"different-before","event_ref"=>"different-success"))
    second = T.LearnedProgram("pub","d",1,["different-success"],[second_step,second_step],[Tuple{Int,Int}[]],nothing)
    fresh = T.ProgramCursor(p,2,Any[])
    many = T.reopen_program_interface!(fresh,obs,result,"shared-scope";programs=[p,second])
    @test all(ref->ref in many.reads,["learned-after","different-success","failed"])
    @test T.program_repair_ready(fresh,f) && T.program_repair_ready(fresh,varied)
    @test !T.program_repair_ready(fresh,blocked)
end

@testset "Repaired program interfaces require a fresh receipt for each version" begin
    T=V14Control
    action=Dict("id"=>2)
    before=fill(UInt8(0),12,12)
    before[3:4,3:4].=3
    before[8:9,8:9].=4
    before[3:4,8:9].=7
    before[8:9,3:4].=8
    first_failure=copy(before)
    first_failure[3:4,8:9].=0
    second_failure=copy(before)
    second_failure[8:9,3:4].=0
    role(color)=only(g for g in T.public_components(before) if first(g)[3]==color)
    agents=[role(3),role(4)]
    paint(a,c)=map(((x,y,_),)->(x,y,UInt8(c)),a)
    effect(a,c)=T.local_effect(:pigment,a,paint(a,c),[Int(first(a)[3]),c],T.effect_points(a))
    changes=[effect(agents[1],5),effect(agents[2],6)]
    fragments=[(;family=:pigment,basis=a,value=Int(first(a)[3]),expected=c)
        for (a,c) in zip(agents,(5,6))]
    models=[T.EffectModel(:pigment,T.shape_template(e.before),nothing,e.values,T.ColorCell[],false) for e in changes]
    chosen=(;model=(;rule=(;effects=models),condition=(;atoms=T.MotionPredicate[])),fragments)
    base=(;action,chosen,reason="ordinary",forecasts=(),projection_contract=(;version="local"))
    step=Dict{String,Any}("action"=>action,"before_ref"=>"learned-before","event_ref"=>"learned-after",
        "effects"=>T.sequence_effect_record.(changes),"interface_inputs"=>T.program_shape_facts(before),
        "interface_observation"=>T.program_interface_snapshot(before;previous_action=1))
    program=T.LearnedProgram("original","paint",1,["learned-after"],[step],Vector{Tuple{Int,Int}}[],nothing)
    equivalent=T.LearnedProgram("equivalent","paint",1,["other-training"],[step],Vector{Tuple{Int,Int}}[],nothing)
    cursor(p=program)=T.ProgramCursor(p,1,Any[])
    decision(frame=before)=(;ranked=[base],public_observation=T.PublicObservation("fixture","guid",[frame],
        "NOT_FINISHED",0,1,Dict("id"=>1),[1,2],false))
    experiment(c,d)=T.current_program_step(c,d;inspect_interface=true)
    keys=T.scope_key.(fragments)
    assessment=(;actual=Dict(zip(keys,[5,6])),assessments=Dict(k=>"supported" for k in keys))
    function read(c,d,event,items=changes; purpose="test_program_interface",measured=assessment,item=experiment(c,d))
        prior="before-"*event
        packet=T.PublicEffects(event,prior,action,0,0,items,T.Pixel[],String[],
            Dict{String,Any}(),true,length(items),T.MeterBinding[],String[])
        stamp=(;before=prior,event,command="command-"*event,action,decision_sha256="frozen-"*event,
            response="raw-"*event,before_response="raw-"*prior,window=:final,phase=0)
        result=T.program_receipt!(c,item,measured,packet;dispatch=stamp)
        view=get(item,:program_interface,nothing)
        note=Dict("purpose"=>purpose,"interface_read"=>isnothing(view) ? nothing : T.program_interface_read(view))
        proof=T.confirm_program_interface!(c,T.receipt_action_item(item),result,stamp,note,d.public_observation;
            programs=[equivalent])
        return (;item,result,stamp,note,proof)
    end
    bad=merge(assessment,(;actual=Dict(zip(keys,[9,6])),
        assessments=Dict(keys[1]=>"refuted",keys[2]=>"supported")))
    failed=read(cursor(),decision(first_failure),"failed",[effect(agents[1],9),changes[2]];measured=bad)
    opening=cursor()
    revision=T.reopen_program_interface!(opening,decision(first_failure).public_observation,failed.result,"scope";
        programs=[equivalent])
    @test isnothing(T.current_program_step(opening,decision()))
    @test !experiment(opening,decision(first_failure)).program_interface.ready
    @test experiment(opening,decision()).program_interface.ready
    incomplete=read(cursor(),decision(),"one-port",changes[1:1])
    @test incomplete.result.response=="output_binding_unproved" && isnothing(incomplete.proof)
    source=read(cursor(),decision(),"learned-after")
    @test source.result.response=="completed" && isnothing(source.proof)
    @test isnothing(T.current_program_step(cursor(),decision()))
    legacy=(; event="legacy",interface=revision.interface,domain=experiment(cursor(),decision()).program_interface.domain,
        facts=T.program_decision_snapshot(decision(),base))
    revision.confirmed[legacy.event]=legacy
    @test isnothing(T.current_program_step(cursor(),decision()))
    candidate=merge(experiment(cursor(),decision()),(;reason="test_repaired_program_interface"))
    function offer(item,c;purpose="test_program_interface")
        p=(;item,cursor=c,forecast=nothing,note=Dict("use_scope"=>"fixed","purpose"=>purpose))
        service=T.ServiceRound()
        propose()=T.task_arbitration(base,nothing,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,program_offers=[p],service)
        initial=propose()
        questions=[q.question for q in initial.candidates if q.source==:program]
        isempty(questions) && return initial
        push!(service.remaining,only(questions))
        return propose()
    end
    blocked=offer(candidate,cursor();purpose="execute_program")
    @test isnothing(blocked.program_offer)
    selected=offer(candidate,cursor())
    @test !isnothing(selected.program_offer)
    positive=read(cursor(),decision(),"source-out-positive")
    @test positive.result.response=="completed" && length(positive.proof.ports)==2
    contracts=T.freeze_question_contracts(selected,candidate,positive.proof.before,(),nothing)
    contract=only(c for c in contracts if hasproperty(c,:program_validation))
    @test T.question_result(contract,Dict(),(;program_interface=positive.proof);event=positive.proof.event)==
        (:resolved,:confirmed_repaired_program_interface)
    @test T.question_result(contract,Dict(),(;program_interface=positive.proof);event="some-other-event") ==
        (:pending,:awaiting_repaired_program_observation)
    c=positive.proof
    learning_changes=NamedTuple[]
    gain=T.program_interface_learning!(learning_changes,c)
    raw=Dict("event_id"=>c.event,"before_ref"=>c.before,"action"=>action,"completion"=>"confirmed","sequence"=>3,
        "response_blob"=>positive.stamp.response)
    settlement=T.settle_service!(T.ServiceRound(),merge(selected,(;contracts)),raw;
        observations=(;program_interface=c))
    check=Dict("event_ref"=>c.event,"action"=>action,"effect_query_checks"=>[],
        "question_settlement"=>settlement,"program_interface_gain"=>gain)
    fit=T.intervention_fit(check,(),(),selected.choice,contracts,raw;frozen=false,compact=true,learning_changes)
    @test fit.program_interface_gain==gain && isempty(fit.control)
    mktempdir() do dir
        store=T.RunStore(dir)
        state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
        work=(;fit=merge(fit,(;check="original")),fit.required_endpoints,source=(;learned=false),
            ticket=(;positive.stamp.decision_sha256),frozen=false)
        proof=T.adjudicate_intervention!(store,state,raw,work)
        @test proof.verdict=="L" && proof.program_interface_gain==gain
        @test only(proof.learning.changes).consumer=="program_interface_view"
    end
    control=T.current_program_step(cursor(equivalent),decision())
    @test control.program_interface.confirmation==(;positive.proof.event,positive.proof.digest)
    @test T.program_attempt_key(cursor(),candidate,"scope","state";experimental=true)!=
        T.program_attempt_key(cursor(),control,"scope","state";experimental=false)
    applied=offer(control,cursor(equivalent);purpose="execute_program")
    @test applied.choice.control && applied.choice.question!=contract.question
    ordinary=read(cursor(equivalent),decision(),"ordinary-use";purpose="execute_program")
    @test ordinary.result.response=="completed" && isnothing(ordinary.proof)
    @test ordinary.note["interface_read"].confirmation.event==positive.proof.event
    claims=[(;query_ref=k) for k in keys]
    checked=[merge(c,(;status=:supported)) for c in claims]
    control_check=Dict("effect_query_checks"=>checked,
        "program"=>merge(ordinary.note,Dict("feedback"=>ordinary.result.response)))
    @test T.confirmed_control_outputs(control_check,claims,applied.choice,())==sort(keys)
    control_check["program"]["interface_read"]=T.program_interface_read(candidate.program_interface)
    @test isempty(T.confirmed_control_outputs(control_check,claims,applied.choice,()))
    trained=T.LearnedProgram("used-in-fitting","paint",1,[positive.proof.event],[step],Vector{Tuple{Int,Int}}[],nothing)
    trained.interfaces[revision.interface]=revision
    @test isnothing(T.current_program_step(cursor(trained),decision()))

    adjusted=cursor()
    rejected=read(adjusted,decision(second_failure),"new-refutation",[effect(agents[1],9),changes[2]];
        purpose="execute_program",measured=bad)
    new=T.reopen_program_interface!(adjusted,decision(second_failure).public_observation,rejected.result,"again";
        programs=[equivalent])
    @test new.version!=revision.version && new.parent==revision.version
    @test new.confirmed[positive.proof.event].digest==positive.proof.digest
    @test !hasproperty(new.confirmed[positive.proof.event],:ports)
    @test experiment(cursor(equivalent),decision()).program_interface.ready
    @test isnothing(T.current_program_step(cursor(equivalent),decision()))
    @test isnothing(T.confirm_program_interface!(cursor(),T.receipt_action_item(positive.item),positive.result,
        positive.stamp,positive.note,decision().public_observation))
    reconfirmed=read(cursor(),decision(),"another-source-out-positive")
    @test reconfirmed.proof.version==new.version
    @test reconfirmed.proof.digest!=positive.proof.digest
    saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(cursor(equivalent)))))
    @test T.current_program_step(saved,decision()).program_interface.confirmation==
        (;reconfirmed.proof.event,reconfirmed.proof.digest)

    leading=[effect(paint(agents[i],i),i+2) for i in 1:2]
    before_step=merge(step,Dict("effects"=>T.sequence_effect_record.(leading),"event_ref"=>"earlier-training"))
    chain=T.LearnedProgram("chain","two-colors",1,["earlier-training","learned-after"],
        [before_step,step],[[(0,0),(1,1)]],nothing)
    prefixes=[(;family=:pigment,basis=e.before,value=i,expected=i+2) for (i,e) in enumerate(leading)]
    producer_models=[T.EffectModel(:pigment,T.shape_template(e.before),nothing,e.values,T.ColorCell[],false) for e in leading]
    producer=merge(base,(;chosen=(;model=merge(chosen.model,(;rule=(;effects=producer_models))),fragments=prefixes)))
    function advance(ref)
        c=cursor(chain)
        item=T.current_program_step(c,(;ranked=[producer]))
        asked=T.scope_key.(prefixes)
        measured=(;actual=Dict(zip(asked,[3,4])),assessments=Dict(k=>"supported" for k in asked))
        packet=T.PublicEffects(ref,"prefix-before-"*ref,action,0,0,leading,T.Pixel[],String[],
            Dict{String,Any}(),true,length(leading),T.MeterBinding[],String[])
        @test T.program_receipt!(c,item,measured,packet).response=="advance"
        return c
    end
    failed_chain=advance("past-prefix")
    rejected=read(failed_chain,decision(first_failure),"cross-step-rejection",
        [effect(agents[1],9),changes[2]];measured=bad)
    T.reopen_program_interface!(failed_chain,decision(first_failure).public_observation,rejected.result,"cross-step")
    partial=advance("partial-prefix")
    ready=experiment(partial,decision())
    application=merge(ready.program_application,(;shared_roles=ready.program_application.shared_roles[1:1]))
    partial_receipt=read(partial,decision(),"partial-chain";item=merge(ready,(;program_application=application)))
    @test partial_receipt.result.response=="completed" && isnothing(partial_receipt.proof)
    verified=read(advance("held-out-prefix"),decision(),"held-out-chain")
    @test length(verified.proof.shared)==2
    @test all(r->r.event=="held-out-prefix" && r.step==1,verified.proof.shared)
end

@testset "Adopted program conditions resume against the original public predecessor" begin
    T=V14Control
    good=zeros(UInt8,12,12)
    good[4:5,4:5].=3
    good[8:9,9:10].=7
    bad=copy(good)
    bad[8:9,9:10].=6
    success=copy(good)
    success[4:5,4:5].=5
    failure=copy(bad)
    failure[4:5,4:5].=4
    mktempdir() do temp
        store=T.RunStore(temp)
        function recorded(sequence,id,frame,before)
            action=Dict("id"=>id)
            packet=Dict("game_id"=>"program-fixture","guid"=>"original-guid","state"=>"NOT_FINISHED",
                "levels_completed"=>0,"win_levels"=>1,"action_input"=>action,"available_actions"=>[1,2],
                "frame"=>[[collect(row) for row in eachrow(frame)]])
            raw=codeunits(T.JSON.json(packet))
            response=T.write_blob(store,raw)
            command=Dict{String,Any}("command_id"=>T.command_id(sequence),"sequence"=>sequence,
                "path"=>"/api/cmd/ACTION"*string(id),"request_body"=>"{}","request_sha256"=>T.content_hash("{}"),
                "before_ref"=>before,"kind"=>"action","prediction_ref"=>T.command_id(sequence),
                "response_blob"=>response,"expected_game_id"=>packet["game_id"],"expected_guid"=>packet["guid"],"http_status"=>200)
            observation=T.decode_receipt(command,raw)
            event=T.finalize_receipt(store,command,observation)
            return (;event,observation)
        end
        pre=recorded(1,1,good,nothing)
        train=recorded(2,2,success,pre.event["event_id"])
        before=recorded(3,1,bad,train.event["event_id"])
        after=recorded(4,2,failure,before.event["event_id"])
        id=after.event["event_id"]
        step=Dict{String,Any}("action"=>Dict("id"=>2),"before_ref"=>pre.event["event_id"],
            "event_ref"=>train.event["event_id"],"effects"=>[],
            "interface_inputs"=>T.program_shape_facts(good),
            "interface_observation"=>T.program_interface_snapshot(good;previous_action=1))
        program=T.LearnedProgram("original-publication","program",1,[step["event_ref"]],[step],
            Vector{Tuple{Int,Int}}[],nothing)
        observed=T.observed_effects(before,after)
        counterexample=only(e for e in observed.effects if e.family==:pigment && first(e.values)==3)
        @test T.local_query_observation(observed,counterexample)==4
        # The ordinary segment cache has no readings for these ports. Only the
        # first port is directly recoverable in the original receipt.
        masked=T.PublicEffects(observed.event_id,observed.before_id,observed.action,observed.frame_before,
            observed.frame_after,empty(observed.effects),observed.residual,observed.alternatives,
            observed.public_delta,false,observed.candidate_roles,observed.live_meters,observed.uncertain_meters)
        groups=T.public_components(failure)
        other=only(g for g in T.public_components(bad) if first(g)[3]==6)
        state=(knowledge=T.OnlineKnowledge(),intervention_closure=T.InterventionClosure(),
            relations=(;transitions=T.TransitionMemory()),program_refutations=Dict{String,NamedTuple}())
        function settle_adoption(color; other_port=false)
            action=observed.action
            cursor=T.ProgramCursor(program,1,Any[])
            fragments=[(family=:pigment,basis=counterexample.before,value=3,expected=color)]
            other_port && push!(fragments,(family=:pigment,basis=other,value=6,expected=8))
            choice=(;source=:program,control=true,question="execute",action)
            claims=map(eachindex(fragments)) do port
                part=fragments[port]
                (;query_ref="port-$port",channel=T.scope_key(part),operand=T.program_input(part),
                    port,window=:final,phase=-1,before_ref=observed.before_id,action,context="here",
                    qualification="scope-$port",definition="def-$port",definition_version="version",
                    semantic_digest="meaning",guard="proven",holds=true,value=part.expected,
                    semantics=:sufficient)
            end
            proofs=[merge(Base.structdiff(q,(;guard=nothing,holds=nothing,value=nothing,semantics=nothing)),
                (;kind=:effect,consumer=:program,choice.question)) for q in claims]
            effects=[T.EffectModel(:pigment,T.shape_template(part.basis),nothing,[part.value,part.expected],
                T.ColorCell[],false) for part in fragments]
            owner=(;effects)
            chosen=(;model=(;rule=owner),fragments)
            forecasts=[(;choice=(;model=owner,fragments),claims,qualification="published_joint_effects")]
            application=(;stage=1,interface="original-interface",
                inputs=Dict{String,NamedTuple}(),outputs=Dict{String,NamedTuple}(),
                output_roles=Dict{String,Vector{Int}}())
            item=(;action,chosen,program_ports=eachindex(fragments),program_application=application)
            use_scope="original-scope"
            note=Dict("purpose"=>"execute_program","definition"=>program.definition,"publication"=>program.publication,
                "training_events"=>program.sources,"index"=>1,"use_scope"=>use_scope,"parameter_binding"=>application)
            before_ref=before.event["event_id"]
            cmd=after.event["command_ref"]
            record=Dict("command_id"=>cmd,"before_ref"=>before_ref,"action"=>action,"program"=>note,
                "task_arbitration"=>(;choice),"effect_declarations"=>claims,"adopted_proofs"=>proofs)
            sha=T.atomic_json(T.store_path(store,"decisions",cmd*".json"),record;digest=true)
            original=T.frozen_step_confirmation(before,after,(;before=before_ref,decision_record=record,decision_sha256=sha))
            assessment=T.measure_joint(only(forecasts).choice,failure;effects=masked,groups)
            @test all(==("unknown"),values(assessment.assessments))
            reread=T.read_adopted_program_outputs(store,cursor,item,assessment,masked,original,proofs,choice,use_scope)
            @test only(keys(reread))=="port-1" && only(values(reread)).phase==0
            @test isempty(T.read_adopted_program_outputs(store,cursor,item,assessment,masked,
                merge(original,(decision_sha256="other-decision",)),proofs,choice,use_scope))
            checks=T.settle_effect_queries!(state.knowledge,forecasts,failure,masked,groups;original_program_outputs=reread)
            original_ports=Dict(r.port=>r for r in values(reread))
            judgment=T.program_receipt!(cursor,item,assessment,masked;dispatch=original,use_scope,original_ports)
            note["feedback"]=judgment.response
            check=Dict("effect_query_checks"=>checks,"program"=>note)
            control=T.confirmed_control_outputs(check,proofs,choice,())
            return (;original,judgment,application,cursor,choice,proofs,checks,control)
        end
        success_case=settle_adoption(4)
        @test success_case.judgment.response=="completed" && success_case.control==["port-1"]
        unobserved_case=settle_adoption(4;other_port=true)
        @test unobserved_case.checks[2].status==:unknown && isempty(unobserved_case.control)
        @test unobserved_case.judgment.response=="effect_query_unknown"
        (;original,judgment,application,cursor,choice,proofs,checks,control)=settle_adoption(5;other_port=true)
        @test judgment.response=="effect_refuted" && isempty(control) && checks[2].status==:unknown
        @test checks[1].observation_reason==:original_program_output && checks[1].raw_value==4
        adopted=T.adopted_program_counterexamples(checks,proofs,choice,id)
        @test only(adopted).query_ref=="port-1"
        contract=(;choice.source,choice.question,reason="revalidated_learned_program",
            before_ref=original.before,choice.action,
            queries=getproperty.(proofs,:query_ref))
        refutation=(;event=id,choice.question,queries=adopted)
        @test T.question_result(contract,Dict(r.query_ref=>r for r in checks),
            (;program=judgment.response,program_refutation=refutation);event=id)==(:resolved,:required_step_output_refuted)
        root=(;event=id,program=program.definition,publication=program.publication,step=1,application.interface,
            use_scope="original-scope",training_event=step["event_ref"],queries=adopted)
        required_program=(;root,cursor,judgment,original,application,state_history=nothing)
        push!(state.knowledge.programs,program)
        fit=(;roots=(),check="check",control=String[],required_endpoints=String[],required_program,open_limits=(;guard_work=1),
            learning_changes=NamedTuple[])
        work=(;fit,event=id,original.before,original.response,fit.required_endpoints,source=(;learned=false),frozen=false,
            ticket=(;original.decision_sha256))
        state.intervention_closure.unfinished[id]=work
        function remember(change)
            work=merge(work,change)
            state.intervention_closure.unfinished[id]=work
        end
        optimize_program=T.required_endpoint_optimizer(id,1e-12;timing_scope="required_program_optimization")
        @test_throws T.RequiredCognitionTimeout T.adjudicate_intervention!(
            store,state,after.event,work;optimize_program,remember)
        @test hasproperty(work,:program_condition_frontier) && isempty(state.intervention_closure.verdicts)
        @test isempty(program.interfaces) && length(T.records(store,"commands"))==4
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        saved=restored.intervention_closure.unfinished[id]
        fit=T.adjudicate_intervention!(store,restored,after.event,saved)
        @test fit.verdict=="L" && fit.program_condition.root==root
        @test only(fit.learning.changes).evidence==T.response_digest(fit.program_condition)
        @test !fit.program_condition.consumer.ready && !fit.program_condition.consumer.qualified
        @test restored.program_refutations[root.use_scope].suspended.repair.version==fit.program_condition.version
        @test length(T.records(store,"commands"))==4
    end
end

@testset "Waiting repairs qualify the frozen original receipt and preserve when it became readable" begin
    T=V14Control
    action=Dict("id"=>2)
    scene=zeros(UInt8,12,12)
    scene[3:4,3:4].=3
    scene[8:9,8:9].=7
    repaired=copy(scene)
    repaired[3:4,3:4].=5
    failed=copy(scene)
    failed[8:9,8:9].=0
    continued=copy(scene)
    continued[3:4,3:4].=9
    effect(frame,after,from,to)=let
        part(f,c)=only(s for s in T.public_components(f) if first(s)[3]==c)
        a,b=part(frame,from),part(after,to)
        T.local_effect(:pigment,a,b,[from,to],T.effect_points(a))
    end
    effects=(effect(scene,repaired,3,5),effect(repaired,continued,5,9))
    function step(e,i)
        Dict{String,Any}("action"=>action,"before_ref"=>"train-before-$i","event_ref"=>"train-$i",
            "effects"=>[T.sequence_effect_record(e)],"interface_inputs"=>T.program_shape_facts(scene),
            "interface_observation"=>T.program_interface_snapshot(scene;previous_action=1))
    end
    observation(frame)=T.PublicObservation("program-fixture","original-guid",[frame],"NOT_FINISHED",0,1,
        Dict("id"=>1),[1,2],false)
    function candidate(effect)
        part=(;family=:pigment,basis=effect.before,value=first(effect.values),expected=last(effect.values))
        model=T.EffectModel(:pigment,T.shape_template(effect.before),nothing,effect.values,T.ColorCell[],false)
        chosen=(;model=(;rule=(;effects=[model]),condition=(;atoms=T.MotionPredicate[])),fragments=[part])
        return (;action,chosen,reason="test_repaired_program_interface",forecasts=())
    end
    decision(frame,e)= (;ranked=[candidate(e)],public_observation=observation(frame))
    function waiting_case(root,supported; prior_confirmations=nothing,alternate=false)
        store=T.RunStore(root)
        refuted=!isnothing(prior_confirmations)
        inputs=copy(scene)
        (refuted || alternate) && (inputs[3:4,8:9].=8)
        reply=copy(inputs)
        refuted ? (reply[3:4,3:4].=6) : supported && (reply[3:4,3:4].=5)
        guid="recorded-"*basename(root)
        function confirmed(sequence,id,frame,before)
            cmd=T.command_id(sequence)
            packet=Dict("game_id"=>"program-fixture","guid"=>guid,"state"=>"NOT_FINISHED",
                "levels_completed"=>0,"win_levels"=>1,"action_input"=>Dict("id"=>id),"available_actions"=>[1,2],
                "frame"=>[[collect(row) for row in eachrow(frame)]])
            raw=codeunits(T.JSON.json(packet))
            response=T.write_blob(store,raw)
            command=Dict{String,Any}("command_id"=>cmd,"sequence"=>sequence,"path"=>"/api/cmd/ACTION"*string(id),
                "request_body"=>"{}","request_sha256"=>T.content_hash("{}"),"before_ref"=>before,"kind"=>"action",
                "prediction_ref"=>cmd,"response_blob"=>response,"expected_game_id"=>packet["game_id"],
                "expected_guid"=>packet["guid"],"http_status"=>200)
            obs=T.decode_receipt(command,raw)
            return (;event=T.finalize_receipt(store,command,obs),observation=obs)
        end
        source=confirmed(1,1,inputs,nothing)
        original=confirmed(2,2,reply,source.event["event_id"])
        later=confirmed(3,1,repaired,original.event["event_id"])
        program=T.LearnedProgram("fixture","color-chain",1,["train-1","train-2"],
            [step(e,i) for (i,e) in enumerate(effects)],[[(0,0)]],nothing)
        program.parameters[1]=merge(program.parameters[1],(;roles=[(before=nothing,after="painted")]))
        cursor=T.ProgramCursor(program,1,Any[])
        d=decision(inputs,effects[1])
        original_item=T.current_program_step(cursor,d)
        application=original_item.program_application
        rejected=(;response="effect_refuted",step=1,before="failed-before",event="independent-counterexample",
            application.interface,checks=[(query="paint",result="refuted",raw_effect=false)])
        revision=T.reopen_program_interface!(cursor,observation(failed),rejected,"failed-scope")
        if refuted
            merge!(revision.confirmed,prior_confirmations)
            cursor.repair=nothing
        end
        trial=T.current_program_step(cursor,d;inspect_interface=true)
        view=T.program_interface_read(trial.program_interface)
        @test view.qualified==refuted
        prior=source.event["event_id"]
        cmd=original.event["command_ref"]
        scope=(;program.definition,view.interface,view.version,view.domain,view.cell)
        note=Dict("purpose"=>refuted ? "execute_program" : "test_program_interface","interface_read"=>view,
            "publication"=>program.publication,"definition"=>program.definition,"training_events"=>program.sources,
            "parameter_binding"=>application,"index"=>1,"use_scope"=>"repair-use",
            "service_question"=>[program.publication,program.definition,nothing,1,view.version])
        contract=(;source=:program,question="validate",before_ref=prior,action,program_validation=scope)
        record=Dict("command_id"=>cmd,"before_ref"=>prior,"action"=>action,"program"=>note,
            "question_contracts"=>[contract],"task_arbitration"=>(;served=[contract.question]))
        if refuted
            record["task_arbitration"]=(;served=[contract.question],
                choice=(source="program",question=contract.question,control=true,action))
            channel=only(application.domains).effect
            record["adopted_proofs"]=[(kind="effect",consumer="program",question=contract.question,query_ref="paint",channel)]
        end
        sha=T.atomic_json(T.store_path(store,"decisions",cmd*".json"),record;digest=true)
        dispatch=T.frozen_step_confirmation(source,original,(;before=prior,decision_record=record,decision_sha256=sha))
        measured=(;actual=Dict(),assessments=Dict())
        deferred=T.program_receipt!(cursor,T.receipt_action_item(trial),measured,T.observed_effects(source,original);
            dispatch,use_scope="repair-use")
        answer=(;contract.question,contract.source,contract.before_ref,action,event=deferred.event,status=:pending)
        T.atomic_json(T.store_path(store,"checks",cmd*".json"),(;question_settlement=(;questions=[answer])))
        @test deferred.response=="effect_query_unknown" && cursor.next_step==1
        @test cursor.repair==(refuted ? nothing : revision)
        frontier=Dict{String,T.ProgramCursor}()
        T.remember_program_prefix!(frontier,cursor)
        @test only(values(frontier))===cursor
        return (;store,program,cursor,frontier,trial,original,later,source,dispatch,deferred,note,d)
    end

    mktempdir() do root
        same=waiting_case(joinpath(root,"same"),true)
        checked=T.recheck_repaired_program!(same.store,same.cursor,same.deferred)
        @test checked.response=="advance" && checked.event==same.original.event["event_id"]
        proof=T.confirm_program_interface!(same.cursor,same.trial,checked,same.dispatch,same.note,same.source.observation)
        @test proof.event==checked.event && !hasproperty(proof,:recovered_at)

        delayed=waiting_case(joinpath(root,"delayed"),true)
        frontier=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(delayed.frontier))))
        resumed=only(values(frontier))
        cursor=T.ProgramCursor(resumed.program,1,Any[])
        @test isnothing(T.current_program_step(cursor,delayed.d))
        effects_after=T.observed_effects(delayed.original,delayed.later)
        roles=T.public_components(last(delayed.later.observation.frames))
        recovered=only(T.recover_program_steps!(frontier,nothing,delayed.store,delayed.original,delayed.later,
                                                effects_after,roles))
        @test recovered.status==:settled && resumed.binding_gap===nothing && resumed.repair===nothing
        receipt=recovered.validation.proof
        @test receipt.event==delayed.original.event["event_id"] && receipt.dispatch==delayed.dispatch
        @test receipt.recovered_at==delayed.later.event["event_id"]
        ordinary=T.current_program_step(cursor,delayed.d)
        @test ordinary.program_interface.confirmation == (;receipt.event,receipt.digest,receipt.recovered_at)
        next=T.current_program_step(resumed,decision(repaired,effects[2]))
        @test only(next.program_application.shared_roles).recovered_at==receipt.recovered_at
        @test next.program_application.inputs["painted"].confirmation==receipt.digest
        @test resumed.receipts[receipt.event].verified_outputs[1]==effects[1].after
        @test isempty(T.recover_program_steps!(frontier,nothing,delayed.store,delayed.original,delayed.later,
                                               effects_after,roles))
        service=T.ServiceRound()
        service.pending["validate"]=(;source=:program,receipt.event,before_ref=receipt.before,action)
        service.pending["other"]=(;source=:program,event="another-event")
        later=delayed.later.event
        settlement=T.settle_service!(service,(;choice=(;action=later["action"]),round=0,ready=[],blocked=[],served=[]),
            later;recovered_validations=[recovered.validation])
        @test settlement.after==["other"] && only(settlement.recovered).event==receipt.event

        wrong=waiting_case(joinpath(root,"wrong"),false)
        recovered=only(T.recover_program_steps!(wrong.frontier,nothing,wrong.store,wrong.original,wrong.later,
            T.observed_effects(wrong.original,wrong.later),roles))
        @test recovered.reason==:original_queries_unobservable && !hasproperty(recovered,:validation)
        @test isnothing(T.current_program_step(T.ProgramCursor(wrong.program,1,Any[]),wrong.d))

        alternate=waiting_case(joinpath(root,"supported-alternate"),true;alternate=true)
        prior_receipt=T.recheck_repaired_program!(alternate.store,alternate.cursor,alternate.deferred)
        prior_proof=T.confirm_program_interface!(alternate.cursor,alternate.trial,prior_receipt,
            alternate.dispatch,alternate.note,alternate.source.observation)
        @test prior_proof.event==prior_receipt.event
        prior=alternate.cursor.program.interfaces[alternate.trial.program_application.interface]
        counter=waiting_case(joinpath(root,"counterexample"),false;prior_confirmations=prior.confirmed)
        duties=NamedTuple[]
        refuted=only(T.recover_program_steps!(counter.frontier,nothing,counter.store,counter.original,counter.later;
            refutations=duties))
        duty=only(duties)
        @test refuted.reason==:original_result_refuted && refuted.refutation==duty.refutation
        @test duty.root.event==counter.original.event["event_id"] && duty.root.recovered_at==counter.later.event["event_id"]
        @test only(duty.root.queries).query_ref=="paint"
        @test only(duty.refutation.ports).value==6
        @test duty.refutation.question=="validate"
        @test !hasproperty(refuted,:validation)
        negative_service=T.ServiceRound()
        negative_service.pending["validate"]=(;source=:program,duty.root.event,before_ref=duty.original.before,action)
        later=counter.later.event
        negative_answer=T.settle_service!(negative_service,(;choice=(;action=later["action"]),
            round=0,ready=[],blocked=[],served=[]),later;recovered_refutations=[duty.refutation])
        @test isempty(negative_answer.after) && only(negative_answer.recovered).refutation==duty.refutation.digest
        state=(knowledge=T.OnlineKnowledge(),intervention_closure=T.InterventionClosure(),
            relations=(;transitions=T.TransitionMemory()),program_refutations=Dict{String,NamedTuple}())
        push!(state.knowledge.programs,counter.program)
        fit=(;roots=(),check="check",control=String[],required_endpoints=String[],open_limits=(;guard_work=1),
            required_recovered_programs=duties,learning_changes=NamedTuple[])
        work=(;fit,fit.required_endpoints,event=duty.root.recovered_at,before=duty.root.event,
            response=counter.later.event["response_blob"],source=(;learned=false),frozen=false,
            ticket=(decision_sha256="later-decision",))
        state.intervention_closure.unfinished[work.event]=work
        @test !T.required_other_fits_complete(work)
        function remember(change)
            work=merge(work,change)
            state.intervention_closure.unfinished[work.event]=work
        end
        optimize=T.required_endpoint_optimizer(work.event,nothing;slice_limit=1,timing_scope="required_program_optimization")
        @test_throws T.RequiredCognitionSlice T.adjudicate_intervention!(
            counter.store,state,counter.later.event,work;optimize_program=optimize,remember)
        @test !T.required_other_fits_complete(work) && hasproperty(work,:program_condition_frontier)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        saved=restored.intervention_closure.unfinished[work.event]
        proof=T.adjudicate_intervention!(counter.store,restored,counter.later.event,saved)
        revision=only(only(restored.knowledge.programs).interfaces).second
        @test proof.verdict=="F" && !hasproperty(proof,:program_condition)
        @test isempty(proof.learning.changes)
        @test only(proof.recovered_program_conditions).root==duty.root
        @test revision.parent==prior.version && revision.origin.recovered_at==duty.root.recovered_at
        @test duty.root.recovered_at in revision.reads && duty.root.event in revision.failures
        @test !T.program_interface_view(T.ProgramCursor(only(restored.knowledge.programs),1,Any[]),
            counter.trial.program_application,counter.d,counter.trial).ready
    end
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
        t["zero-$i"] = (before=0,after=0,moved=false,motion=:stationary,event="zero-$i")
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
    step = Dict{String,Any}("action"=>Dict("id"=>1),"effects"=>[])
    p = T.LearnedProgram("pub","meter",1,["train"],[step,step],[[(0,0)]],nothing)
    c = T.ProgramCursor(p,2,[(instance=T.meter_identity(first(bindings)),value=3)])
    unchanged = T.PublicEffects("other","prior",Dict("id"=>1),0,0,T.LocalEffect[],T.Pixel[],
        String[],Dict{String,Any}(),true,0,bindings,String[])
    meter=first(bindings)
    part=(;family=:measurement,binding=meter,instance=T.meter_identity(meter),basis=2,expected=2)
    old=(;observation=(;frames=[frame]))
    evidence=(;source=old,original=old,effects=unchanged,phase=0)
    @test T.waiting_step_port(evidence,part;numeric_probe=true).output==(;part.instance,value=2)
    @test T.transport_program_outputs!(c,unchanged,T.public_components(frame);frame) == :observed
    @test only(c.outputs).value == 2
    push!(unchanged.uncertain_meters,T.meter_identity(first(bindings)))
    @test isnothing(T.waiting_step_port(evidence,part;numeric_probe=true))
    @test T.transport_program_outputs!(c,unchanged,T.public_components(frame);frame) == :unresolved
    confounded = T.VisualMeterUse(first(bindings))
    confounded.contrasts[(1,((2,3),()))] = Dict{String,NamedTuple}(
        "a"=>(before=3,after=2,moved=true,event="a",other_values=(("second",3),)),
        "b"=>(before=0,after=0,moved=false,motion=:stationary,event="b",other_values=(("second",0),)))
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
