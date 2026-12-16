using Test, TddESCat
const T = TddESCat

@testset "Same-looking motion roles use their own confirmed intervention" begin
    scene(origins...;width=14) = begin
        frame = zeros(UInt8,12,width)
        for (x,y) in origins
            frame[y+1:y+2,x+1:x+2] .= 0x04
        end
        frame
    end
    action = Dict("id"=>2)
    rows = NamedTuple[]
    previous = nothing
    function entry(ref,pixels;command=Dict("id"=>0),level=0)
        observation = T.PublicObservation("roles","fixture-session",[pixels],"NOT_FINISHED",level,2,command,[1,2],false)
        event = Dict{String,Any}("event_id"=>ref,"before_ref"=>previous,"sequence"=>length(rows)+1,
            "action"=>command,"completion"=>"confirmed","response_blob"=>T.content_hash(ref))
        previous = ref
        return (;event,observation)
    end
    function save(entry;decision=(;),check=(;),prediction=(;))
        obs = entry.observation
        response = (;obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.available_actions,obs.full_reset,
            frame=[[collect(row) for row in eachrow(f)] for f in obs.frames])
        push!(rows,(;entry.event,response,decision,check,prediction))
    end
    agenda = T.RelationAgenda()
    left,right = (2,2),(8,7)
    moved_left,moved_right = (4,2),(10,7)
    training_before = entry("training-before",scene(left))
    save(training_before)
    training = entry("training",scene(moved_left);command=action)
    T.begin_relation_attempt!(agenda,nothing;observation=training_before.observation)
    trained = T.observe_relations!(agenda,training_before,training,T.observed_effects(training_before,training),
        nothing,NamedTuple[],nothing)
    @test !isnothing(trained.producer)
    save(training;check=(public_relation_feedback=trained,))
    mixed = T.OnlineKnowledge()
    train_rule = agenda.producers[trained.producer.key].rule
    push!(mixed.rules,train_rule)
    role_scene = scene(left,right)
    @test T.evaluate_joint_rule(train_rule,role_scene,T.public_components(role_scene),[],action).truth == T.unknown_truth

    function observed_case(ref,pixels;group="batch-"*ref,before_frame=role_scene,level=0,expect_offer=true,refine=false)
        before = entry(ref*"-before",before_frame)
        save(before)
        obs = before.observation
        T.begin_relation_attempt!(agenda,nothing;observation=obs)
        ranked = T.ranked_public_actions(mixed,obs,[0],Dict(),16)
        refine && (ranked=merge(ranked,(role_binding_version=4,discovery_obligations=NamedTuple[])))
        offers = [t for t in T.relation_experiments(agenda,obs,ranked,nothing,T.relation_context(obs))
            if hasproperty(t,:role_binding_probe) && t.role_binding_probe.premise.training=="training"]
        @test length(offers) == Int(expect_offer)
        if !expect_offer
            return nothing
        end
        offer = only(offers)
        item = only(x for x in ranked.ranked if x.action==action)
        service = T.ServiceRound()
        arb = T.task_arbitration(item,nothing,nothing,offers,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service)
        @test isnothing(arb.relation_offer)
        # The ordinary coverage route may own the same command.
        arb = merge(arb,(;choice=arb.baseline))
        contracts = T.freeze_question_contracts(arb,item,before.event["event_id"],(),nothing)
        contract = only(c for c in contracts if hasproperty(c,:role_binding_probe))
        @test contract.role_binding_probe == offer.role_binding_probe
        @test contract.question in arb.served
        after = entry(ref,pixels;command=action,level)
        changes = NamedTuple[]
        feedback = T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],
            nothing;confirmation_group=group,role_binding_contracts=contracts,learning_changes=changes)
        public_results = (;event=ref,window=:final,advanced=level>0,level,after.observation.available_actions,
            after.observation.state)
        result = T.settle_service!(service,merge(arb,(;contracts)),after.event;
            observations=(;role_bindings=feedback.role_bindings,public=public_results))
        measured = only(r for r in result.questions if r.question==contract.question)
        @test measured.role_binding_answer == feedback.role_bindings[contract.question]
        @test length(changes) == Int(measured.role_binding_answer.previous!=measured.role_binding_answer.current)
        @test all(c->c.consumer=="motion_role_binding",changes)
        decision = (task_arbitration=(;arb.choice,arb.candidates,arb.served),question_contracts=contracts,
            repeat_confirmation=isnothing(group) ? nothing : (;group))
        if refine
            obligations=ranked.discovery_obligations
            scopes=T.route_role_readouts!(obligations,arb)
            @test only(scopes)==contract.role_binding_probe.scope
            @test only(r.service for r in obligations if r.kind==:role_readout).stage==:scheduled
            decision=merge(decision,(discovery_obligations=obligations,role_readout_scopes=scopes))
        end
        check = (public_relation_feedback=feedback,coverage=(confirmation_group=group,),
            question_settlement=result,role_changes=changes)
        save(after;decision,check,prediction=(event_reads=offer.reads,))
        return (;measured,offer,answer=measured.role_binding_answer)
    end

    unread = observed_case("unread",scene(left,moved_right);level=1)
    @test unread.measured.reason == :role_binding_unread
    @test unread.answer.window.reason == :level_boundary && isempty(unread.answer.refuted)
    @test unread.answer.possible == [left,right]
    @test unread.answer.current.status == :unobserved

    distinguished = observed_case("first",scene(moved_left,right))
    @test distinguished.measured.reason == :role_binding_distinguished
    @test distinguished.answer.compatible == [left] && distinguished.answer.refuted == [right]
    @test distinguished.answer.current == (status=:distinguished,possible=[left],distinct_groups=false)

    agenda = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
    repeated = observed_case("same-group",scene(moved_left,right);group="batch-first")
    @test repeated.offer.role_binding_probe.validation.reads == ["first"]
    @test repeated.measured.reason == :awaiting_distinct_role_confirmation
    @test repeated.answer.previous == repeated.answer.current
    confirmed = observed_case("other-group",scene(moved_left,right))
    @test confirmed.offer.role_binding_probe.validation.reads == ["first"]
    @test confirmed.measured.reason == :role_binding_confirmed
    @test confirmed.answer.current.distinct_groups
    observed_case("already-confirmed",role_scene;expect_offer=false)

    wider = scene(left,right;width=15)
    opposite = observed_case("another-context",scene(moved_left,right;width=15);before_frame=wider)
    conflicted = observed_case("conflict",scene(left,moved_right;width=15);before_frame=wider)
    @test opposite.answer.scope == conflicted.answer.scope != confirmed.answer.scope
    @test conflicted.measured.reason == :role_binding_conflicted
    @test conflicted.answer.current == (status=:conflicted,possible=[left,right],distinct_groups=false)
    observed_case("already-conflicted",wider;before_frame=wider,expect_offer=false)

    outside = (13,9)
    other = scene(left,right,outside;width=15)
    ambiguous = observed_case("out-of-frame",scene(moved_left,right,outside;width=15);before_frame=other)
    @test ambiguous.measured.reason == :role_binding_ambiguous
    @test ambiguous.answer.compatible == [left] && ambiguous.answer.refuted == [right]
    @test ambiguous.answer.possible == [left,outside]
    observed_case("no-hidden-read",other;before_frame=other,expect_offer=false)

    adjacent = (11,7)
    merging = scene(left,right,adjacent;width=17)
    measured = observed_case("merged-target",scene(moved_left,right,adjacent;width=17);before_frame=merging)
    @test measured.measured.reason == :role_binding_ambiguous
    @test measured.answer.possible == [left,right]
    @test only(c for c in measured.offer.role_binding_probe.premise.cases if c.origin==right).forecast == "unread"

    # The other object would merge with its neighbor, but the vacated
    # support of each candidate remains publicly observable.
    neighbor=(12,7)
    near=scene(left,right,neighbor;width=18)
    moved=scene(moved_left,right,neighbor;width=18)
    parent=observed_case("prior-ambiguous",moved;before_frame=near)
    @test parent.answer.possible==[left,right]
    result=observed_case("measure-vacancy",moved;before_frame=near)
    child=result.offer.role_binding_probe.residual
    @test child.material.parent==parent.answer.scope && child.material.parents==["prior-ambiguous"]
    @test child.material.origins==[left,right] && child.material.cover.selected==[1]
    @test result.answer.residual.actual==[true,false] && result.answer.current.possible==[left]
    @test !result.answer.current.distinct_groups && !hasproperty(result.offer,:control_use)
    @test result.answer.current.status==:distinguished
    agenda = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
    same=observed_case("same-vacancy",moved;before_frame=near,group="batch-measure-vacancy")
    @test same.measured.reason==:awaiting_distinct_role_confirmation
    @test same.offer.role_binding_probe.validation.reads==["measure-vacancy"]
    @test same.offer.role_binding_probe.residual==child && !same.answer.current.distinct_groups
    fresh=observed_case("fresh-vacancy",moved;before_frame=near)
    @test fresh.measured.reason==:role_binding_confirmed && fresh.answer.current.distinct_groups
    probe=fresh.offer.role_binding_probe
    target=T.role_control_target(probe)
    @test target.residual==fresh.answer.residual
    @test T.role_control_result(target,fresh.answer).status==:supported
    wrong=merge(fresh.answer,(;residual=(;child.definition,actual=[false,true])))
    @test T.role_control_result(target,wrong).status==:refuted
    observed_case("role-confirmed",moved;before_frame=near,expect_offer=false)

    stationary = scene(left,right;width=16)
    rejected = observed_case("no-motion",stationary;before_frame=stationary)
    @test rejected.measured.reason == :role_motion_refuted
    @test isempty(rejected.answer.possible)

    # Both arrivals would merge. The first visible loss can be measured
    # even though neither full component forecast is readable.
    blocked=scene(left,right;width=19)
    outcome=scene(moved_left,right;width=19)
    for frame in (blocked,outcome)
        frame[3,7]=frame[8,13]=0x04
    end
    start=observed_case("zero-separation",outcome;before_frame=blocked,refine=true)
    actual=start.offer.role_binding_probe
    @test actual.separation<=0 && actual.residual.material.version==3
    @test start.answer.possible==[left] && start.answer.current.status==:ambiguous
    agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
    again=observed_case("single-unread",outcome;before_frame=blocked,refine=true)
    child=again.offer.role_binding_probe.residual.material
    @test child.stationary && child.origins==[left] && child.parents==["zero-separation"]
    @test child.locations!=actual.residual.material.locations
    @test !hasproperty(again.offer,:control_use) && !again.answer.current.distinct_groups
    later=observed_case("still-unread",outcome;before_frame=blocked,refine=true)
    @test later.offer.role_binding_probe.residual.material.locations!=child.locations
    @test later.answer.current.status==:ambiguous
    path = get(ENV,"TD_TEST_ROLE_BINDING",nothing)
    isnothing(path) || write(path,T.JSON.json(rows))
end
