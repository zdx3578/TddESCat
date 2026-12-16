using Test, TddESCat
const T = TddESCat

@testset "Role distinction reaches ordinary validation, use and withdrawal (joint=$joint)" for joint in (false,true)
    scene(origins...;secondary=[(x,y+4) for (x,y) in origins]) = begin
        frame = joint ? zeros(UInt8,18,25) : zeros(UInt8,12,14)
        for (x,y) in origins
            frame[y+1:y+2,x+1:x+2] .= 0x04
        end
        if joint
            for (x,y) in secondary
                frame[y+1:y+2,x+1:x+2] .= 0x09
            end
            frame[3:4,23:24] .= 0x0c
        end
        frame
    end
    agenda, knowledge, index = T.RelationAgenda(), T.OnlineKnowledge(), T.DependencyIndex()
    groups = Dict{String,Union{Nothing,String}}()
    action(id) = Dict("id"=>id)
    left,right = (2,2),(8,7)
    initial = scene(left,right)
    matched = scene((4,2),right;secondary=[(2,8),(8,11)])
    contrary = joint ? scene((4,2),right;secondary=[(2,6),(8,13)]) : scene(left,(10,7))
    rows = NamedTuple[]
    function entry(ref,pixels;id=0,level=0)
        command = action(id)
        observation = T.PublicObservation("roles","one-session",[pixels],"NOT_FINISHED",level,2,command,[1,2],false)
        event = Dict{String,Any}("event_id"=>ref,"before_ref"=>isempty(rows) ? nothing : last(rows).event["event_id"],
            "sequence"=>length(rows)+1,"action"=>command,"completion"=>"confirmed","response_blob"=>T.content_hash(ref))
        return (;event,observation)
    end
    function save(entry;decision=(;),check=(;),prediction=(;))
        obs = entry.observation
        response = (;obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.available_actions,obs.full_reset,
            frame=[[collect(row) for row in eachrow(f)] for f in obs.frames])
        push!(rows,(;entry.event,response,decision,check,prediction))
    end
    function begin_attempt(ref,frame)
        before = entry(ref * "-before",frame)
        groups[before.event["event_id"]] = "input-$ref"
        save(before)
        T.begin_relation_attempt!(agenda,nothing;observation=before.observation)
        return before
    end
    for id in (1,2)
        before = begin_attempt("train-$id",scene(left))
        after = entry("train-$id",scene((4,2);secondary=[(2,8)]);id)
        effects = T.observed_effects(before,after)
        trained = T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing;confirmation_group=after.event["event_id"])
        rule = agenda.producers[trained.producer.key].rule
        @test length(rule.effects)==(joint ? 2 : 1)
        push!(knowledge.rules,rule)
        groups[after.event["event_id"]] = after.event["event_id"]
        save(after;check=(public_relation_feedback=trained,evidence=T.public_effect_record(effects)))
    end

    function dispatch(ref,pixels;wanted=nothing,group=nothing,level=0,base=2,service=T.ServiceRound(),before_frame=initial)
        before = begin_attempt(ref,before_frame)
        obs = before.observation
        ranked = T.ranked_public_actions(knowledge,obs,[0],Dict(),16)
        offers = [offer for offer in T.relation_experiments(agenda,obs,ranked,nothing,T.relation_context(obs);
            role_control_index=index,joint_roles=joint) if hasproperty(offer,:role_binding_probe)]
        item = only(p for p in ranked.ranked if p.action==action(base))
        arbitrate() = T.task_arbitration(item,nothing,nothing,offers,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service)
        requested(p) = wanted[1]=="base" ? p.source==:base :
            p.reason==wanted[1] && (wanted[2]==0 || p.action==action(wanted[2]))
        if !isnothing(wanted)
            open = arbitrate()
            eligible = [p.question for p in open.candidates if requested(p)]
            @test !isempty(eligible)
            # Exercise a service round that already owes these ready questions.
            union!(service.remaining,eligible)
        end
        arb = arbitrate()
        chosen = arb.choice
        isnothing(wanted) || @test requested(chosen)
        item = only(p for p in ranked.ranked if p.action==chosen.action)
        use = T.freeze_control_use(arb.control_use,chosen,item,before.event["event_id"],before.event["sequence"],nothing)
        contracts = T.freeze_question_contracts(arb,item,before.event["event_id"],(),nothing;control_use=use)
        after = entry(ref,pixels;id=item.action["id"],level)
        group_id = isnothing(group) ? ref : group
        groups[ref] = group_id
        changes = NamedTuple[]
        relation = T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing;
            confirmation_group=group_id,role_binding_contracts=[c for c in contracts if hasproperty(c,:role_binding_probe)],
            learning_changes=changes)
        answers = get(relation,:role_bindings,Dict())
        control = T.settle_control_use!(index,use,obs,after.observation,after.event,before.event["sequence"],
            groups;role_bindings=answers,learning_changes=changes)
        withdrawals = T.settle_shared_role_control!(index,contracts,answers;changes)
        public_results = (;event=ref,window=:final,advanced=level>0,after.observation.available_actions,
            after.observation.state)
        settlement = T.settle_service!(service,merge(arb,(;contracts)),after.event;
            observations=(;role_bindings=answers,public=public_results,control_answer=control))
        reads = String[before.event["event_id"]]
        for contract in contracts
            if hasproperty(contract,:role_binding_probe)
                probe = contract.role_binding_probe
                union!(reads,probe.reads)
                isnothing(probe.validation) || union!(reads,probe.validation.reads)
            end
        end
        if !isnothing(use)
            union!(reads,use.training)
            isnothing(use.grant) || push!(reads,use.grant.event)
        end
        prediction=(event_reads=unique(reads),predicted_values=Dict("question-"*c.question=>c for c in contracts))
        decision = (task_arbitration=(;arb.choice,arb.candidates,arb.ready,arb.served,arb.service_index,arb.shared_role_controls),
            question_contracts=contracts,repeat_confirmation=isnothing(group) ? nothing : (;group))
        check = Dict("public_relation_feedback"=>relation,"coverage"=>(confirmation_group=group,),
            "question_settlement"=>settlement,"role_changes"=>changes,"role_control_withdrawals"=>withdrawals,
            "effect_query_checks"=>[])
        isnothing(control) || (check["control_qualification"]=control)
        output = T.confirmed_control_outputs(check,(),chosen,())
        check["confirmed_control_outputs"] = output
        save(after;decision,check,prediction)
        return (;chosen,control,withdrawals,output,changes,contracts,offers,answers)
    end
    first_grants = Dict{Int,NamedTuple}()
    for id in (1,2)
        first = dispatch("first-$id",matched;wanted=("distinguish_role_bindings",id))
        second = dispatch("second-$id",matched;wanted=("revalidate_role_binding",id))
        @test isnothing(first.control) && isnothing(second.control)
        if id==2
            same_group = dispatch("validate-same-group",matched;
                wanted=("validate_role_control",id),group="first-2")
            @test same_group.control.status==:supported && !same_group.control.source_outside
            @test isnothing(same_group.control.admitted) && isempty(same_group.output)
            missing = dispatch("validate-unread",matched;wanted=("validate_role_control",id),level=1)
            @test missing.control.status==:unread && isnothing(missing.control.admitted) && isempty(missing.output)
        end
        admitted = dispatch("grant-$id",matched;wanted=("validate_role_control",id))
        @test admitted.control.status==:supported && !isnothing(admitted.control.admitted)
        @test !admitted.chosen.control && isempty(admitted.output)
        @test only(admitted.changes).consumer=="control_qualification"
        first_grants[id] = admitted.control.admitted
    end

    agenda,index = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((agenda,index)))))
    missing = dispatch("apply-unread",matched;wanted=("apply_role_control",2),level=1)
    @test missing.chosen.control && missing.control.status==:unread && isempty(missing.output)
    @test T.active_control_grant(index,first_grants[2].scope)==first_grants[2]
    applied = dispatch("apply-before-counterexample",matched;wanted=("apply_role_control",2))
    @test applied.control.grant==first_grants[2] && applied.output==[first_grants[2].scope]
    @test isempty(applied.changes)

    service = T.ServiceRound()
    counter = dispatch("refute-selected",contrary;wanted=("apply_role_control",0),service)
    lost = counter.chosen.action["id"]
    alternative = 3-lost
    @test counter.control.withdrawal.grant==first_grants[lost].id && isempty(counter.output)
    if joint
        answer = counter.answers[counter.chosen.question]
        @test answer.status==:refuted && isempty(answer.compatible)
        @test answer.refuted==[left,right] && answer.current.status==:conflicted
    end
    @test T.active_control_grant(index,first_grants[lost].scope)===nothing
    @test T.active_control_grant(index,first_grants[alternative].scope)==first_grants[alternative]
    again = dispatch("choose-alternative",matched;service)
    @test again.chosen.action==action(alternative) && again.control.grant==first_grants[alternative]
    @test again.output==[first_grants[alternative].scope]
    @test all(p->p.action!=action(lost),again.offers)

    passive = dispatch("refute-shared",contrary;wanted=("base",0),base=alternative)
    @test isnothing(passive.control) && isempty(passive.output)
    @test only(passive.withdrawals).withdrawal.grant==first_grants[alternative].id
    @test T.active_control_grant(index,first_grants[alternative].scope)===nothing
    next = dispatch("after-both",initial;wanted=("base",0))
    @test isempty(next.offers) && isempty(next.output)

    if joint
        edge = (19,12)
        partial = dispatch("partly-unread",scene((4,2),right,edge;secondary=[(2,8),(8,11),(19,16)]);
            wanted=("distinguish_role_bindings",2),before_frame=scene(left,right,edge))
        answer = partial.answers[partial.chosen.question]
        @test answer.status==:ambiguous && answer.compatible==[left]
        @test answer.possible==[left,edge] && answer.refuted==[right]
        @test isnothing(partial.control) && isempty(partial.output)
    end
    if !joint
        neighbor=(12,7)
        broad(points...)=hcat(scene(points...,neighbor),zeros(UInt8,12,4))
        before_frame=broad(left,right)
        moved=broad((4,2),right)
        parent=dispatch("vacancy-parent",moved;wanted=("distinguish_role_bindings",2),before_frame)
        @test only(values(parent.answers)).status==:ambiguous
        child=dispatch("vacancy-first",moved;wanted=("distinguish_role_bindings",2),before_frame)
        @test !only(values(child.answers)).current.distinct_groups
        sibling=dispatch("vacancy-repeat",moved;wanted=("revalidate_role_binding",2),before_frame,group="vacancy-parent")
        @test !only(values(sibling.answers)).current.distinct_groups
        fresh=dispatch("vacancy-second",moved;wanted=("revalidate_role_binding",2),before_frame)
        @test only(values(fresh.answers)).current.distinct_groups && isnothing(fresh.control)
        validation=dispatch("vacancy-grant",moved;wanted=("validate_role_control",2),before_frame)
        grant=validation.control.admitted
        @test !isnothing(grant) && isempty(validation.output)
        use=dispatch("vacancy-use",moved;wanted=("apply_role_control",2),before_frame)
        @test use.output==[grant.scope]
        counter=dispatch("vacancy-refute",before_frame;wanted=("apply_role_control",2),before_frame)
        @test counter.control.withdrawal.grant==grant.id && isempty(counter.output)
        @test isnothing(T.active_control_grant(index,grant.scope))
    else
        neighbor=(12,7)
        before_frame=scene(left,right,neighbor)
        moved=scene((4,2),right,neighbor;secondary=[(2,8),(8,11),(12,11)])
        parent=dispatch("vacancy-parent",moved;wanted=("distinguish_role_bindings",2),before_frame)
        @test only(values(parent.answers)).possible==[left,right]
        child=dispatch("vacancy-first",moved;wanted=("distinguish_role_bindings",2),before_frame)
        probe=only(c.role_binding_probe for c in child.contracts if hasproperty(c,:role_binding_probe))
        m=probe.residual.material
        @test m.bindings==[(left,(2,6)),(right,(8,11))]
        @test m.cover.selected==[1] && only(m.cover.deletion).source==(1,2)
        @test isnothing(T.joint_vacancy_reader(probe.premise,m.origins,before_frame;max_work=1))
        @test only(values(child.answers)).current.possible==[left] && isnothing(child.control)
        fresh=dispatch("vacancy-second",moved;wanted=("revalidate_role_binding",2),before_frame)
        @test only(values(fresh.answers)).current.distinct_groups
        qualified=dispatch("vacancy-grant",moved;wanted=("validate_role_control",2),before_frame)
        grant=qualified.control.admitted
        @test !isnothing(grant) && isempty(qualified.output)
        use=dispatch("vacancy-use",moved;wanted=("apply_role_control",2),before_frame)
        @test use.output==[grant.scope]
        counter=dispatch("vacancy-refute",before_frame;wanted=("apply_role_control",2),before_frame)
        @test counter.control.withdrawal.grant==grant.id && isempty(counter.output)
    end
    path = get(ENV,joint ? "TD_TEST_JOINT_ROLE_CONTROL" : "TD_TEST_ROLE_CONTROL",nothing)
    isnothing(path) || write(path,T.JSON.json(rows))
end
