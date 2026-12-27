using Test, TddESCat
const M = TddESCat

@testset "A projected distinction reads the complete public successor" begin
    key(a)=(a,-1,-1)
    raw_frame=[fill(UInt8(i),3,4) for i in 1:3]
    root=M.ProjectedState(raw_frame[1],[1],[0])
    left=M.ProjectedState(raw_frame[2],[2,5],[1])
    right=M.ProjectedState(raw_frame[2],[4,5],[1])
    first_result=M.ProjectedState(raw_frame[3],[1],[5])
    second_result=M.ProjectedState(raw_frame[3],[2],[5])
    role=M.ColorCell[(0,0,0x02)]
    paint=M.EffectModel(:pigment,M.shape_template(role),nothing,[2,3],M.ColorCell[],false)
    rule=M.JointMechanism("original-rule",5,[paint],String[],"left-witness",[(0,0)],[(0,0)],UInt8[0],nothing,nothing)
    guards=M.GuardSearch(M.MotionPredicate[],["left-witness"],String[],String[],true,true,1)
    active=M.ActiveMechanism(rule,guards,String[],String[])
    version=M.active_id(active)
    start_role=M.ColorCell[(0,0,0x01)]
    start_effect=M.EffectModel(:pigment,M.shape_template(start_role),nothing,[1,2],M.ColorCell[],false)
    start_rule=M.JointMechanism("prepare-rule",1,[start_effect],String[],"left-input",
        [(0,0)],[(0,0)],UInt8[0],nothing,nothing)
    start_model=M.ActiveMechanism(start_rule,guards,String[],String[])
    context=M.OnlineKnowledge()
    append!(context.active,[active,start_model])
    function projection(prepared;complete=true)
        offset=Int(prepared)
        states=prepared ? [root,left,right,first_result,second_result] : [left,right,first_result,second_result]
        enabled=Dict(i=>Set(key.(s.actions)) for (i,s) in enumerate(states))
        versions=Dict("left-witness"=>"left-witness","right-witness"=>"right-witness",
            "left-input"=>"left-input",rule.id=>version,start_rule.id=>M.active_id(start_model))
        scopes=Dict((1+offset,key(5))=>M.SuccessorScope(Set([3+offset]),M.proven,complete,Set(["left-witness",rule.id])),
            (2+offset,key(5))=>M.SuccessorScope(Set([4+offset]),M.proven,true,Set(["right-witness"])))
        if prepared
            scopes[(1,key(1))]=M.SuccessorScope(Set([2]),M.proven,true,Set(["left-input",start_rule.id]))
        end
        labels=Dict(i=>Set([M.frame_key(s.frame)]) for (i,s) in enumerate(states))
        model=M.PlanningModel(Set(eachindex(states)),enabled,scopes,labels,versions)
        gap=(state=1+offset,action=key(5),reason="abstract_intervention_disagreement",other=2+offset)
        return M.GoalProjection(model,states,Dict(),Set([1+offset]),[gap],0,0)
    end
    sem=M.ObservedGoal(0x01,[(0,0)],[(2,2,0x07)],nothing,0)
    function raw(state,a;level=0,guid="public-session")
        return (;game_id="observable",guid,levels_completed=level,full_reset=a==0,
            frames=[state.frame],available_actions=state.actions,state="NOT_FINISHED",action=Dict("id"=>a))
    end
    decision(a)=(;ranked=[(action=Dict("id"=>a),reason="ordinary")])
    @test isnothing(M.abstraction_experiment(projection(false),decision(5),sem))
    function packet(id,parent,state,a,seq;level=0,guid="public-session")
        observation=raw(state,a;level,guid)
        o=observation
        event=Dict("event_id"=>id,"before_ref"=>parent,"action"=>o.action,"sequence"=>seq,"completion"=>"confirmed")
        response=(;o.game_id,o.guid,o.levels_completed,o.state,o.full_reset,o.available_actions,action_input=o.action,
            frame=[collect.(eachrow(f)) for f in o.frames])
        event["response_blob"]=M.content_hash(M.JSON.json(response))
        return (;event,observation,response)
    end
    original=[packet("seed-left",nothing,root,0,1),packet("left-input","seed-left",left,1,2),
        packet("left-witness","left-input",first_result,5,3),packet("seed-right","left-witness",root,0,4),
        packet("right-input","seed-right",right,1,5),packet("right-witness","right-input",second_result,5,6)]
    function arbitrate(baseline,proposal,service;projected_predecessor=nothing)
        return M.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,goal_offers=[proposal],service,projected_predecessor)
    end
    function confirm!(memory,proposal,prior,current,history;baseline=proposal.item,service=M.ServiceRound(),
                      projected_predecessor=nothing)
        item=proposal.item
        arb=arbitrate(baseline,proposal,service;projected_predecessor)
        @test arb.goal_offer===proposal && arb.choice.action==current.event["action"]
        e=current.event
        contracts=M.freeze_question_contracts(arb,item,e["before_ref"],(),nothing)
        q=only(c for c in contracts if hasproperty(c,:projected_distinction))
        marker=q.projected_distinction
        feedback=if marker.phase=="preparation"
            M.settle_experiment_preparation!(memory,proposal.note,marker,e,prior.observation,current.observation,history)
        else
            M.observe_abstraction_trial!(memory,proposal.note,item.action,e["event_id"],prior.observation,
                current.observation,history;before_ref=e["before_ref"])
        end
        public=(;event=e["event_id"],window=:final,current.observation.state,current.observation.available_actions,advanced=false)
        result=M.settle_service!(service,merge(arb,(;contracts)),e;observations=(;abstraction=feedback,public))
        answer=only(x for x in result.questions if x.question==q.question)
        d=(;policy=proposal.note,question_contracts=contracts,
            task_arbitration=(;arb.choice,arb.candidates,arb.ready,arb.served,arb.branch_continuations))
        changes=NamedTuple[]
        projected_learning=M.projected_receipt_learning!(changes,memory,feedback,q,e)
        check=(;abstraction_feedback=feedback,question_settlement=result,projected_learning,
            event_ref=e["event_id"],action=e["action"],effect_query_checks=())
        fields=Dict(string(k)=>v for (k,v) in pairs(check))
        fit=M.intervention_fit(fields,(),(),arb.choice,contracts,e;frozen=false,compact=true,learning_changes=changes)
        proof=mktempdir() do dir
            store=M.RunStore(dir)
            state=(intervention_closure=M.InterventionClosure(),relations=(transitions=nothing,))
            work=(;fit=merge(fit,(check=M.content_hash(M.JSON.json(check)),)),fit.required_endpoints,
                source=(;learned=false),ticket=(decision_sha256=M.content_hash(M.JSON.json(d)),),frozen=false)
            restored=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(work))))
            M.adjudicate_intervention!(store,state,e,restored)
        end
        return (;decision=d,check,proof,prediction=(event_reads=proposal.note["event_reads"],),question=q.question),answer
    end
    origin=packet("fresh-root","right-witness",root,0,7)
    ready=packet("confirmed-preparation","fresh-root",left,1,8)
    prepared=packet("prepared-observation","confirmed-preparation",first_result,5,9)
    offer=M.abstraction_experiment(projection(true),decision(1),sem;knowledge=context,observable_successors=true)
    step1, answer=confirm!(context.projections,offer,origin,ready,[0])
    @test answer.reason==:experiment_preparation_confirmed
    @test step1.proof.verdict=="F" && isempty(step1.proof.learning.changes)
    context.projections=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(context.projections))))
    predecessor=ready.event["event_id"]
    next=M.abstraction_followup(context,decision(5),ready.observation,[0,1],predecessor)
    baseline=only(decision(5).ranked)
    queued=arbitrate(baseline,next,M.ServiceRound()).baseline.question
    ongoing=M.ServiceRound(1,Set([queued]),Dict{String,NamedTuple}(),Set([predecessor]))
    legacy=arbitrate(baseline,next,ongoing)
    @test isnothing(legacy.goal_offer) && isempty(legacy.branch_continuations)
    stale=arbitrate(baseline,next,ongoing;projected_predecessor="other-predecessor")
    @test isnothing(stale.goal_offer) && isempty(stale.branch_continuations)
    step2, answer=confirm!(context.projections,next,ready,prepared,[0,1];baseline,service=ongoing,
        projected_predecessor=predecessor)
    @test step2.decision.task_arbitration.branch_continuations==[step2.question]
    @test step2.question in step2.decision.task_arbitration.ready
    @test step2.question in step2.decision.task_arbitration.served
    @test answer.reason==:prepared_distinction_observed
    @test step2.check.abstraction_feedback["verdicts"]==["compatible","counterexample"]
    @test step2.check.abstraction_feedback["separator"]==Dict("kind"=>"legal_actions","value"=>[2,5])
    @test step2.proof.verdict=="L" && isempty(step2.proof.control)
    @test only(step2.proof.learning.changes).consumer=="projected_state_abstraction"
    @test only(M.abstraction_queries(context.projections,ready.observation,[left,right]).queries)==Dict(1=>true,2=>false)

    other_item=only(decision(2).ranked)
    queued_other=arbitrate(other_item,next,M.ServiceRound()).baseline.question
    alternatives=map((Set([predecessor]),Set(["earlier",predecessor]))) do receipts
        service=M.ServiceRound(1,Set([queued_other]),Dict{String,NamedTuple}(),receipts)
        arbitrate(other_item,next,service;projected_predecessor=predecessor)
    end
    unserved=only(a for a in alternatives if a.choice.action==other_item.action)
    @test unserved.branch_continuations==[step2.question] && step2.question in unserved.ready
    @test step2.question ∉ unserved.served && isnothing(unserved.goal_offer)
    other=packet("other-choice",predecessor,second_result,2,9)
    held_contracts=M.freeze_question_contracts(unserved,other_item,predecessor,(),nothing)
    @test all(c->!hasproperty(c,:projected_distinction),held_contracts)
    held=(;question_contracts=held_contracts,task_arbitration=(;unserved.choice,unserved.candidates,unserved.ready,
        unserved.served,unserved.branch_continuations))

    direct_start=M.abstraction_experiment(projection(false),decision(5),sem;observable_successors=true)
    @test isnothing(M.projected_distinction_marker(direct_start.note).digest)
    direct=packet("direct-observation","confirmed-preparation",second_result,5,9)
    isolated=M.ProjectionMemory()
    during, answer=confirm!(isolated,direct_start,ready,direct,[0,1])
    @test answer.reason==:direct_distinction_observed
    @test during.check.abstraction_feedback["verdicts"]==["counterexample","compatible"]
    @test during.proof.verdict=="L" && isempty(during.proof.control)
    @test only(during.proof.learning.changes).consumer=="projected_successor"
    gain=only(during.check.projected_learning)
    @test gain.scope.mechanism==version
    fact=M.projection_refutation(isolated,isolated.abstraction_trials["direct-observation"])
    more_history=merge(gain.scope,(history=[0,1],))
    narrow=merge(fact,(scopes=[merge(only(fact.scopes),(history=[0,1],))],))
    @test M.refutes_projected_scope(fact,more_history,rule.id,version,gain.successor)
    @test !M.refutes_projected_scope(narrow,gain.scope,rule.id,version,gain.successor)
    isolated=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(isolated))))
    @test M.disproved_projection(isolated,ready.observation,left,key(5),rule.id,version,first_result.frame;next_actions=[1])=="direct-observation"
    @test isnothing(M.disproved_projection(isolated,ready.observation,left,key(5),rule.id,version,second_result.frame;next_actions=[2]))
    @test isnothing(M.disproved_projection(isolated,ready.observation,right,key(5),rule.id,version,first_result.frame;next_actions=[1]))
    @test isnothing(M.disproved_projection(isolated,ready.observation,left,key(5),rule.id,version,reshape(first_result.frame,2,6);next_actions=[1]))

    other_rule=M.JointMechanism("independent-rule",5,[paint],String[],"right-witness",
        [(0,0)],[(0,0)],UInt8[0],nothing,nothing)
    independent=M.ActiveMechanism(other_rule,guards,String[],String[])
    action=Dict("id"=>5)
    function projection_choice(model,target,obs;reads=["left-input","left-witness"])
        coverage=(frame_complete=true,action_complete=true,next_actions=target.actions,
            known_pixels=M.Pixel[],reads,open_models=String[])
        receipt_successor=(;action,game=obs.game_id,context=M.relation_context(obs),
            before=M.frame_key(left.frame),history=[1])
        receipt_projection=(frame=target.frame,rule=model.rule.id,mechanism=M.active_id(model),
            status="witnessed_receipt",coverage,receipt_successor)
        return (;model,expected=Dict("effect"=>3),receipt_projection)
    end
    observation=ready.observation
    old=projection_choice(active,first_result,observation)
    alternative=projection_choice(independent,second_result,observation;reads=["independent-input","independent-support"])
    function review(choices;public_input=observation,recheck=true,forecasts=())
        M.compatible_frame_projection(choices,old.expected,left.frame;memory=isolated,history=[0,1],action,
            public_input,review_successors=recheck,forecasts)
    end
    @test !M.projection_allowed(review([old,alternative];recheck=false).contract;require_actions=true)
    @test M.projection_refutation_actions(isolated,observation)==Set([key(5)])
    retained=review([old,alternative])
    @test retained.choice===alternative && M.projection_allowed(retained.contract;require_actions=true)
    @test retained.contract.coverage.next_actions==[2] && M.projection_review_reads(retained.review)==["direct-observation"]
    @test only(filter(r->!isnothing(r.event),retained.review.outcomes)).rule==rule.id
    withdrawn=review([old])
    @test isnothing(withdrawn.contract) && isnothing(withdrawn.review.selected) && withdrawn.choice===old
    partial=Base.structdiff(alternative,(receipt_projection=nothing,))
    @test !M.projection_allowed(review([old,alternative,partial]).contract;require_actions=true)
    @test isnothing(review([projection_choice(active,first_result,raw(right,1))];public_input=raw(right,1)).review)

    reset_for_support=packet("independent-start","direct-observation",root,0,10)
    support_input=packet("independent-input","independent-start",left,1,11)
    support=packet("independent-support","independent-input",second_result,5,12)
    other_goal=M.ObservedGoal(0x02,[(0,0)],[(2,2,0x07)],nothing,0)
    repeated_probe=M.abstraction_experiment(projection(false),decision(5),other_goal;observable_successors=true)
    for alternative in repeated_probe.note["comparisons"]
        alternative["history"]=[0,1]
    end
    repeated_probe.note["question"]=M.semantic_hash([
        repeated_probe.note["goal"]["definition"],repeated_probe.note["command"],repeated_probe.note["comparisons"]])
    duplicate,_=confirm!(isolated,repeated_probe,support_input,support,[0,1])
    @test duplicate.question!=during.question && duplicate.check.abstraction_feedback["verdicts"]==["counterexample","compatible"]
    @test duplicate.proof.verdict=="F" && isempty(duplicate.proof.learning.changes)
    confirmed_reset=packet("separator-repeat-reset","prepared-observation",root,0,10)
    same_input=packet("separator-repeat-input","separator-repeat-reset",left,1,11)
    same_output=packet("separator-repeat","separator-repeat-input",first_result,5,12)
    duplicate_separator,_=confirm!(context.projections,repeated_probe,same_input,same_output,[0,1])
    @test duplicate_separator.proof.verdict=="F" && isempty(duplicate_separator.proof.learning.changes)
    restart=packet("restart","independent-support",root,0,13)
    next_input=packet("review-input","restart",left,1,14)
    used=packet("alternate-use","review-input",second_result,5,15)
    retained_claim=(;rule=retained.contract.rule,mechanism=retained.contract.mechanism,
        projected_sha256=M.frame_key(retained.frame),history=[0,1],retained.contract.coverage,successor_review=retained.review)
    reuse_evidence=(raw=[reset_for_support,support_input,support,restart,next_input,used],
        prediction=(event_reads=["direct-observation","independent-input","independent-support"],),
        decision=(projected_successor_reviews=[retained.review],projection=retained_claim))

    peer=M.ProjectedState(second_result.frame,[2,4],[5])
    end_left=M.ProjectedState(fill(0x04,3,4),[1],[2])
    end_right=M.ProjectedState(fill(0x05,3,4),[1],[2])
    target_witness=packet("target-witness","independent-support",end_left,2,13)
    peer_start=packet("peer-start","target-witness",root,0,14)
    peer_input=packet("peer-input","peer-start",right,1,15)
    peer_result=packet("peer-result","peer-input",peer,5,16)
    peer_witness=packet("peer-witness","peer-result",end_right,2,17)
    route_start=packet("route-start","peer-witness",root,0,18)
    route_first=packet("route-first","route-start",left,1,19)
    route_second=packet("route-second","route-first",second_result,5,20)
    route_final=packet("route-final","route-second",end_left,2,21)
    earlier=[original;origin;ready;direct;reset_for_support;support_input;support;target_witness;
        peer_start;peer_input;peer_result;peer_witness;route_start]
    counterexample="direct-observation"
    dependency=M.projected_refutation_dependency(counterexample)
    route_versions=Dict("left-input"=>"left-input",start_rule.id=>M.active_id(start_model),
        independent.rule.id=>M.active_id(independent),"target-witness"=>"target-witness","peer-witness"=>"peer-witness")
    reads=unique([retained.contract.coverage.reads;counterexample])
    use=merge(retained.contract,(coverage=merge(retained.contract.coverage,(;reads)),))
    dependencies=M.projected_edge_dependencies!(route_versions,isolated,independent.rule.id,use)
    @test Set([counterexample,dependency]) <= dependencies
    @test route_versions[counterexample]==counterexample
    @test route_versions[dependency]==M.semantic_hash(fact)
    route_states=[root,left,second_result,peer,end_left,end_right]
    route_actions=Dict(i=>Set(key.(s.actions)) for (i,s) in enumerate(route_states))
    route_labels=Dict(i=>Set([M.frame_key(s.frame)]) for (i,s) in enumerate(route_states))
    step_edge(t,refs)=M.SuccessorScope(Set([t]),M.proven,true,Set(refs))
    route_edges=Dict((1,key(1))=>step_edge(2,["left-input",start_rule.id]),
        (2,key(5))=>step_edge(3,dependencies),(3,key(2))=>step_edge(5,["target-witness"]),
        (4,key(2))=>step_edge(6,["peer-witness"]))
    route_model=M.PlanningModel(Set(eachindex(route_states)),route_actions,route_edges,route_labels,route_versions)
    route_projection=M.GoalProjection(route_model,route_states,Dict(),Set([3]),
        [(state=3,action=key(2),reason="abstract_intervention_disagreement",other=4)],0,0)
    route_knowledge=M.OnlineKnowledge()
    append!(route_knowledge.active,[active,start_model,independent])
    route_knowledge.projections=deepcopy(isolated)
    route_offer=M.abstraction_experiment(route_projection,decision(1),sem;
        knowledge=route_knowledge,obs=route_start.observation,observable_successors=true)
    @test counterexample in route_offer.note["event_reads"]
    route1,answer=confirm!(route_knowledge.projections,route_offer,route_start,route_first,[0])
    @test answer.reason==:experiment_preparation_confirmed
    route_knowledge.projections=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(route_knowledge.projections))))
    prepared_item=merge(only(decision(5).ranked),(projection_contract=retained.contract,))
    prepared_decision=(;ranked=[prepared_item])
    function continue_route()
        return M.abstraction_followup(route_knowledge,prepared_decision,route_first.observation,[0,1],"route-first")
    end
    # A stored counterexample is still visible during withdrawal propagation.
    # Neither its fact nor the direct event may restore the prior route.
    for source in (counterexample,dependency,"route-first")
        push!(route_knowledge.dependencies.invalid,source)
        @test isnothing(continue_route())
        delete!(route_knowledge.dependencies.invalid,source)
    end
    saved_counterexample=pop!(route_knowledge.projections.abstraction_trials,counterexample)
    @test isnothing(continue_route())
    changed_counterexample=deepcopy(saved_counterexample)
    changed_counterexample["comparisons"][1]["history"]=[2]
    route_knowledge.projections.abstraction_trials[counterexample]=changed_counterexample
    @test isnothing(continue_route())
    route_knowledge.projections.abstraction_trials[counterexample]=saved_counterexample
    next_route=continue_route()
    @test next_route.item.action==Dict("id"=>5) && counterexample in next_route.note["event_reads"]
    route2,answer=confirm!(route_knowledge.projections,next_route,route_first,route_second,[0,1];
        projected_predecessor="route-first")
    @test answer.reason==:experiment_preparation_confirmed
    last_route=M.abstraction_followup(route_knowledge,decision(2),route_second.observation,[0,1,5],"route-second")
    @test last_route.note["phase"]=="intervention" && last_route.note["question"]==route_offer.note["question"]
    route3,answer=confirm!(route_knowledge.projections,last_route,route_second,route_final,[0,1,5];
        projected_predecessor="route-second")
    @test answer.reason==:prepared_distinction_observed
    @test route3.check.abstraction_feedback["verdicts"]==["compatible","counterexample"]

    census_root=M.ProjectedState(fill(0x06,3,4),[1],[0])
    middle=M.ProjectedState(fill(0x07,3,4),[5],[2])
    seed=packet("census-seed","route-final",census_root,0,22)
    seen_first=packet("census-seed-first","census-seed",left,1,23)
    seen_middle=packet("census-seed-middle","census-seed-first",middle,2,24)
    seen_target=packet("census-seed-target","census-seed-middle",second_result,5,25)
    census_start=packet("census-start","census-seed-target",census_root,0,26)
    census_first=packet("census-first","census-start",left,1,27)
    census_second=packet("census-second","census-first",middle,2,28)
    census_third=packet("census-third","census-second",second_result,5,29)
    census_final=packet("census-final","census-third",end_left,2,30)
    census_prefix=[earlier;route_first;route_second;route_final;seed;seen_first;seen_middle;seen_target;census_start]
    census_packets=[census_prefix;census_first;census_second;census_third;census_final]
    agenda=M.RelationAgenda()
    by_ref=Dict{String,NamedTuple}()
    for row in census_packets
        r=row.observation
        observation=M.PublicObservation(r.game_id,r.guid,r.frames,r.state,r.levels_completed,1,
            r.action,r.available_actions,r.full_reset)
        entry=(;row.event,observation)
        by_ref[row.event["event_id"]]=entry
        if r.action["id"]==0
            M.begin_relation_attempt!(agenda,nothing)
        else
            prior=by_ref[row.event["before_ref"]]
            effects=M.observed_effects(prior,entry)
            M.observe_relations!(agenda,prior,entry,effects,nothing,NamedTuple[],nothing)
        end
    end
    readers(cutoff)=M.receipt_successor_readers(agenda,ref->by_ref[ref].event,
        event->by_ref[event["event_id"]],cutoff,2)
    census(cutoff)=readers(cutoff).preparation
    census_versions=merge(route_versions,Dict(ref=>ref for ref in
        ("census-seed-first","census-seed-middle","census-seed-target")))
    census_states=[census_root;route_states[2:end];middle]
    census_enabled=Dict(i=>Set(key.(s.actions)) for (i,s) in enumerate(census_states))
    census_labels=Dict(i=>Set([M.frame_key(s.frame)]) for (i,s) in enumerate(census_states))
    census_edges=merge(route_edges,Dict((1,key(1))=>step_edge(2,["census-seed-first",start_rule.id]),
        (2,key(2))=>step_edge(7,["census-seed-middle"]),(7,key(5))=>step_edge(3,["census-seed-target"])))
    census_model=M.PlanningModel(Set(eachindex(census_states)),census_enabled,census_edges,census_labels,census_versions)
    census_projection=M.GoalProjection(census_model,census_states,Dict(),Set([3]),route_projection.gaps,0,0)
    prior_route=M.experiment_reachability(census_projection,3)
    @test first(prior_route.proof["nodes"])["rank"]==2
    evidence=census(census_first.event["sequence"])
    function wire_state(i)
        return M.parse_json(M.canonical_bytes(M.experiment_state(census_projection,i)))
    end
    @test isnothing(evidence("observable",0,wire_state(2),key(5),[wire_state(3)]))
    observed_other=merge(wire_state(3),Dict("id"=>8,"actions"=>first_result.actions))
    all_branches=evidence("observable",0,wire_state(2),key(5),[wire_state(3),observed_other])
    @test Set(["left-witness","direct-observation"]) ⊆ Set(r.event for r in all_branches)
    left_context=M.relation_context(raw(left,1))
    agenda.history_scopes[left_context]=M.RelationHistoryScope(1,true)
    sample=only(s for s in agenda.samples if M.relation_ref(s)=="left-witness")
    cell=M.public_history_cell(agenda,left_context,sample.preceding)
    scope=merge(wire_state(2),Dict("history_version"=>M.semantic_hash((cell.definition,cell.value))))
    @test evidence("observable",0,scope,key(5),[wire_state(3),observed_other])==all_branches
    scope["history_version"]="unseen-history-version"
    @test isnothing(evidence("observable",0,scope,key(5),[wire_state(3),observed_other]))
    delete!(agenda.history_scopes,left_context)
    ordinary=readers(census_first.event["sequence"]).successor
    single=ordinary(census_start.observation,Dict("id"=>1),[0])
    @test single.frame==left.frame && single.actions==left.actions &&
        single.sources==[(before="census-seed",event="census-seed-first")]
    @test isnothing(ordinary(raw(left,1),Dict("id"=>5),[1]).frame)
    without_bypass=M.PlanningModel(census_model.states,census_model.enabled,
        filter(p->first(p)!=(2,key(2)),census_edges),census_labels,census_versions)
    blocked=M.GoalProjection(without_bypass,census_states,Dict(),Set([3]),route_projection.gaps,0,0)
    @test M.experiment_reachability(blocked,3;receipt_census=evidence,game="observable").status=="incomplete"
    census_knowledge=M.OnlineKnowledge()
    push!(census_knowledge.active,start_model)
    census_offer=M.abstraction_experiment(census_projection,decision(1),sem;knowledge=census_knowledge,
        obs=census_start.observation,observable_successors=true,receipt_census=evidence)
    census_proof=census_offer.note["preparation"]
    @test census_proof["receipt_transition_contract"]==3
    @test first(census_proof["nodes"])["rank"]==3 && "census-seed-middle" in census_offer.note["event_reads"]
    c1,c1_answer=confirm!(census_knowledge.projections,census_offer,census_start,census_first,[0])
    @test c1_answer.reason==:experiment_preparation_confirmed
    census_knowledge.projections=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(census_knowledge.projections))))
    function projected_item(action,after)
        contract=(status="witnessed_base",frame=last(after.observation.frames),
            coverage=(frame_complete=true,action_complete=true,next_actions=after.observation.available_actions))
        return (;ranked=[merge(only(decision(action).ranked),(;projection_contract=contract))])
    end
    c2_reader=census(census_second.event["sequence"])
    missing_future(game,level,state,a,targets)=Tuple(a)==key(5) ? nothing : c2_reader(game,level,state,a,targets)
    c2_item=projected_item(2,census_second)
    @test isnothing(M.abstraction_followup(census_knowledge,c2_item,census_first.observation,[0,1],"census-first";
        receipt_census=missing_future))
    c2_offer=M.abstraction_followup(census_knowledge,c2_item,census_first.observation,[0,1],"census-first";
        receipt_census=c2_reader)
    @test c2_offer.item.action==Dict("id"=>2) && c2_offer.note["question"]==census_offer.note["question"]
    c2,c2_answer=confirm!(census_knowledge.projections,c2_offer,census_first,census_second,[0,1];projected_predecessor="census-first")
    @test c2_answer.reason==:experiment_preparation_confirmed
    c3_offer=M.abstraction_followup(census_knowledge,projected_item(5,census_third),census_second.observation,[0,1,2],"census-second";
        receipt_census=census(census_third.event["sequence"]))
    c3,c3_answer=confirm!(census_knowledge.projections,c3_offer,census_second,census_third,[0,1,2];projected_predecessor="census-second")
    @test c3_answer.reason==:experiment_preparation_confirmed
    c4_offer=M.abstraction_followup(census_knowledge,decision(2),census_third.observation,[0,1,2,5],"census-third";
        receipt_census=census(census_final.event["sequence"]))
    c4,c4_answer=confirm!(census_knowledge.projections,c4_offer,census_third,census_final,[0,1,2,5];projected_predecessor="census-third")
    @test c4_answer.reason==:prepared_distinction_observed

    session_changed=packet("preparation-unread","fresh-root",left,1,8;guid="other-session")
    boundary_step,boundary_answer=confirm!(M.ProjectionMemory(),offer,origin,session_changed,[0])
    @test boundary_step.check.abstraction_feedback["boundary"]=="different_session"
    @test boundary_answer.reason==:experiment_preparation_unread
    @test boundary_step.proof.verdict=="F" && isempty(boundary_step.proof.learning.changes)
    failed_preparation=packet("prepare-outside-scope","fresh-root",first_result,1,8)
    failed_memory=M.ProjectionMemory()
    failed_step,failed_answer=confirm!(failed_memory,offer,origin,failed_preparation,[0])
    @test failed_answer.reason==:experiment_preparation_refuted
    @test failed_step.proof.verdict=="L" && only(failed_step.check.projected_learning).scope.rule==start_rule.id
    changed_level=packet("left-scene","confirmed-preparation",second_result,5,9;level=1)
    boundary, answer=confirm!(M.ProjectionMemory(),direct_start,ready,changed_level,[0,1])
    @test answer.reason==:direct_distinction_unread && isnothing(boundary.check.abstraction_feedback)
    open=M.abstraction_experiment(projection(false;complete=false),decision(5),sem;observable_successors=true)
    unread, answer=confirm!(M.ProjectionMemory(),open,ready,direct,[0,1])
    @test answer.reason==:direct_distinction_unread && unread.check.abstraction_feedback["verdicts"]==["unknown","compatible"]

    if haskey(ENV,"TD_TEST_OBSERVABLE_DISTINCTION")
        wire(p)=(;p.event,p.response)
        base=wire.([original;origin;ready])
        M.atomic_json(ENV["TD_TEST_OBSERVABLE_DISTINCTION"],(;
            prepared=(raw=[base;wire(prepared)],steps=[step1,step2]),
            unserved=(raw=wire(other),decision=held),continuation_readiness=true,learning_receipts=true,
            direct=(raw=[base;wire(direct)],steps=[during]),
            unread=(raw=[base;wire(direct)],steps=[unread]),
            boundary=(raw=[base;wire(changed_level)],steps=[boundary]),
            preparation_boundary=(raw=[wire.([original;origin]);wire(session_changed)],steps=[boundary_step]),
            failed_preparation=(raw=[wire.([original;origin]);wire(failed_preparation)],steps=[failed_step]),
            failed_preparation_version=M.projected_refutation_version(failed_memory,"prepare-outside-scope"),
            repeated_refutation=(raw=[base;wire.([direct,reset_for_support,support_input,support])],steps=[duplicate]),
            repeated_separator=(raw=[base;wire.([prepared,confirmed_reset,same_input,same_output])],steps=[duplicate_separator]),
            refutation_preparation=(raw=wire.([earlier;route_first;route_second;route_final]),steps=[route1,route2,route3]),
            preparation_census=(raw=wire.(census_packets),steps=[c1,c2,c3,c4]),
            successor_review=merge(reuse_evidence,(raw=wire.(reuse_evidence.raw),)),observable=true))
    end
end

@testset "Changing the legal menu retains independently observed frame coverage" begin
    before=zeros(UInt8,5,5)
    before[2,2:3].=0x02
    after=copy(before)
    after[2,2:3].=0x03
    action=Dict("id"=>1)
    function item(id,parent,frame,verb,available,sequence)
        o=M.PublicObservation("projection","session",[frame],"NOT_FINISHED",0,1,Dict("id"=>verb),available,verb==0)
        e=Dict("event_id"=>id,"before_ref"=>parent,"action"=>o.action,"sequence"=>sequence,"completion"=>"confirmed")
        return (;event=e,observation=o)
    end
    origin=item("first-before",nothing,before,0,[1],1)
    training=item("frame-source","first-before",after,1,[1],2)
    effects=M.observed_effects(origin,training)
    pigment=only(effects.effects)
    anchor=M.anchor(pigment.before)
    patch=M.frame_patch(effects,before,after,[anchor])
    @test !isnothing(patch)
    paint=M.EffectModel(:pigment,M.shape_template(pigment.before),anchor,pigment.values,M.ColorCell[],false)
    rule=M.JointMechanism("frame-rule",1,[paint],String[],"frame-source",[anchor],[(0,0)],UInt8[0],nothing,patch)
    guards=M.GuardSearch(M.MotionPredicate[],["frame-source"],String[],String[],true,true,1)
    active=M.ActiveMechanism(rule,guards,String[],String[])
    memory=M.ProjectionMemory()
    function check(prior,next)
        current=prior.observation
        groups=M.public_components(before)
        fragment=M.result_model(paint,before,groups,[],action)
        choice=(;model=active,fragments=[fragment])
        projection=M.projected_contract(memory,choice,before,[0];action,public_input=current)
        @test !isnothing(projection) && projection.frame==after
        contract=merge(projection,(observable_successor_version=1,))
        port=M.measure_joint((model=rule,fragments=[fragment]),after;effects=M.observed_effects(prior,next),
            boundary=M.receipt_query_boundary(current,next.observation))
        feedback=M.check_projection!(memory,contract,before,after,M.observed_effects(prior,next),port,[1];
            frozen=false,previous=current,next=next.observation)
        return (;claim=M.projection_record(contract,before),feedback)
    end
    prior=item("changing-before","frame-source",before,0,[1],3)
    changed=item("menu-witness","changing-before",after,1,[2],4)
    measured=check(prior,changed)
    @test !measured.claim["coverage"].action_complete && measured.feedback.outcome=="unchanged" && !measured.feedback.matching
    @test measured.feedback.public_changes==["available_actions"] && isnothing(measured.feedback.revision)
    again=item("reuse-before","menu-witness",before,0,[1],5)
    later=item("menu-adopted","reuse-before",after,1,[2],6)
    used=check(again,later)
    @test used.claim["coverage"].frame_complete && used.claim["coverage"].next_actions==[2] && used.feedback.matching
    other=item("other-before","menu-adopted",before,0,[1],7)
    contrary=item("menu-refuted","other-before",after,1,[3],8)
    knowledge=M.OnlineKnowledge()
    push!(knowledge.active,active)
    knowledge.projections=memory
    function compare(source_actions,successor_actions)
        return Dict("before"=>M.frame_key(before),"source_shape"=>size(before),"source_actions"=>source_actions,
            "source_history_version"=>nothing,"history"=>[0],"public_roles"=>Dict(),"complete"=>true,
            "domain"=>"proven","versions"=>Dict(rule.id=>M.active_id(active)),
            "successors"=>[M.observable_successor(after,successor_actions)])
    end
    note=Dict("operation"=>"test_control_abstraction","phase"=>"intervention","command"=>M.action_key(action),
        "question"=>"menu-effect","observable_successor_version"=>1,
        "comparisons"=>[compare([1],[2]),compare([1,2],[3])])
    rejected=M.observe_abstraction_trial!(memory,note,action,"menu-refuted",other.observation,contrary.observation,[0])
    @test rejected["verdicts"]==["counterexample","compatible"]
    function rank(obs;review_successors,composing=false)
        result=M.ranked_public_actions(knowledge,obs,[0],Dict{M.ConcreteAction,Int}(),0;review_successors,composing)
        return only(p for p in result.ranked if p.action==action)
    end
    ordinary=item("new-before","menu-refuted",before,0,[1],9).observation
    legacy=rank(ordinary;review_successors=false,composing=true)
    @test legacy.projection_contract.coverage.next_actions==[2]
    local_use=rank(ordinary;review_successors=true)
    @test local_use.chosen.expected==legacy.chosen.expected && isnothing(local_use.projection)
    @test local_use.successor_review.selected===nothing
    @test only(M.projection_review_reads(local_use.successor_review))=="menu-refuted"
    planned=rank(ordinary;review_successors=true,composing=true)
    @test isnothing(planned.projection_contract) && planned.successor_review==local_use.successor_review
    other_menu=item("another-input-menu","menu-refuted",before,0,[1,2],9).observation
    @test isnothing(rank(other_menu;review_successors=true).successor_review)
    failed=check(other,contrary)
    @test failed.claim["coverage"].next_actions==[2] && failed.feedback.outcome=="unchanged" && !failed.feedback.matching
    last_scope=check(item("last-before","menu-refuted",before,0,[1],9),
        item("last-response","last-before",after,1,[2],10)).claim["coverage"]
    @test last_scope.frame_complete && !last_scope.action_complete && isnothing(last_scope.next_actions)
    if haskey(ENV,"TD_TEST_PROJECTION_ACTION_ROSTER")
        function wire(x)
            o=x.observation
            raw=(;o.game_id,o.guid,o.levels_completed,o.win_levels,o.state,o.full_reset,o.available_actions,
                action_input=o.action,frame=[collect.(eachrow(f)) for f in o.frames])
            return (;x.event,raw)
        end
        M.atomic_json(ENV["TD_TEST_PROJECTION_ACTION_ROSTER"],(;projection_roster=true,
            events=wire.([origin,training,prior,changed,again,later,other,contrary]),
            steps=[(;ref="menu-witness",measured...), (;ref="menu-adopted",used...), (;ref="menu-refuted",failed...)]))
    end
end

@testset "Preimages agree with independent per-input enumeration" begin
    states = Set(0:4)
    rows = [(0,2,["a"]), (0,3,["b"]), (1,3,["c"]), (2,1,["d"]), (4,3,["e"])]
    covered = Set([0,1,3,4])
    failed = Set([4])
    relation = M.finite_relation(states,states,rows;covered,failed)
    weights = Dict(0=>Dict(2=>1//4,3=>3//4),1=>Dict(3=>1//1),2=>Dict(1=>1//1),4=>Dict(3=>1//1))
    enabled = Dict(i=>Set([1]) for i in states)
    effects = Dict((s,1)=>M.transition_view(relation,s;weights=get(weights,s,nothing)) for s in states)
    model = M.PlanningModel(states,enabled,effects,Dict(s=>Set([s]) for s in states),Dict{String,String}())
    for n in 0:31
        goal = Set(s for s in states if !iszero(n & (1 << s)))
        outcomes(s) = [t for (p,t,_) in rows if p == s]
        possible = Set(s for s in states if any(in(goal),outcomes(s)))
        safe = Set(s for s in covered if s ∉ failed && !isempty(outcomes(s)) && all(in(goal),outcomes(s)))
        mass = Dict(s=>sum((p for (t,p) in weights[s] if t in goal);init=0//1) for s in intersect(covered,keys(weights)) if s ∉ failed)
        @test M.possible_precondition(relation,goal,states,states) == possible
        @test M.safe_precondition(relation,goal,states,states,states) == safe
        @test M.probability_precondition(relation,goal,states,states,states,weights).mass == mass
        observed = M.observable_successors(model,states,1;goal)
        @test (observed.possible,observed.guaranteed,observed.probabilities) == (possible,safe,mass)
        @test !observed.complete && observed.branches[1] == Set([1]) && "d" in observed.dependencies
    end
    second = M.finite_relation(states,states,[(2,4,["u"]),(3,4,["v"])])
    sequence = M.compose_relations(relation,second;max_work=20)
    @test Set(sequence.relation.proofs[(0,4)]) == Set([Set(["a","u"]),Set(["b","v"])])
    @test !(4 in M.safe_precondition(sequence,Set([4]),states,states,states))
end

@testset "A prepared distinction follows the confirmed branch and keeps its original question" begin
    key(a)=(a,-1,-1)
    frames=[fill(UInt8(i),3,4) for i in 1:9]
    available=[[1],[2],[3],[4],[4],[5],Int[],Int[],[5]]
    histories=[[0],[1],[1],[2],[3],[4],[5],[5],[3]]
    states=[M.ProjectedState(frames[i],available[i],histories[i]) for i in eachindex(frames)]
    enabled=Dict(i=>Set(key.(available[i])) for i in eachindex(states))
    labels=Dict(i=>Set([M.frame_key(f)]) for (i,f) in pairs(frames))
    effect(targets,refs;complete=true)=M.SuccessorScope(Set(targets),M.proven,complete,Set(refs))
    effects=Dict((1,key(1))=>effect([2,3],["ra1","rb1","root-rule"]),
        (2,key(2))=>effect([4],["ra2"]),(3,key(3))=>effect([5],["rb2"]),
        (4,key(4))=>effect([6],["ra3"]),(5,key(4))=>effect([6],["rb3"]),
        (6,key(5))=>effect([7],["ra4"]),(9,key(5))=>effect([8],["peer"]))
    versions=Dict(r=>r for s in values(effects) for r in s.dependencies)
    versions["root-rule"]="version-1"
    gap=(state=6,action=key(5),reason="abstract_intervention_disagreement",other=9)
    projection(e=effects)=M.GoalProjection(M.PlanningModel(Set(eachindex(states)),enabled,e,labels,versions),
        states,Dict(),Set([6]),[gap],0,0)
    sem=M.ObservedGoal(0x01,[(0,0)],[(2,2,0x07)],nothing,0)
    function raw(i,command;state="NOT_FINISHED",actions=available)
        return (game_id="fixture",guid="one-session",levels_completed=0,full_reset=command==0,
            frames=[frames[i]],available_actions=actions[i],state,action=Dict("id"=>command))
    end
    function decision(i;actions=available,transitions=effects)
        ranked=map(actions[i]) do a
            scope=get(transitions,(i,key(a)),nothing)
            contract=isnothing(scope) ? nothing : (status="witnessed_base",frame=frames[first(sort!(collect(scope.states)))],
                coverage=(frame_complete=true,action_complete=true,next_actions=actions[first(sort!(collect(scope.states)))]))
            (action=Dict("id"=>a),reason="ordinary",projection_contract=contract)
        end
        return (;ranked)
    end
    observations=NamedTuple[]
    offer=M.abstraction_experiment(projection(),decision(1),sem;obs=raw(1,0),reachability=observations)
    @test only(observations).status=="policy"
    proof=offer.note["preparation"]
    @test offer.item.action==Dict("id"=>1) && offer.note["command"]==key(5)
    @test first(proof["nodes"])["rank"]==3 && length(first(proof["nodes"])["branches"])==2
    open=merge(effects,Dict((3,key(3))=>effect([5],["rb2"];complete=false)))
    @test M.experiment_reachability(projection(open),6).status=="incomplete"
    loopy=merge(effects,Dict((3,key(3))=>effect([3],["rb2"])))
    @test M.experiment_reachability(projection(loopy),6).status=="no_guaranteed_policy"
    @test M.experiment_reachability(projection(),6;depth=2).status=="depth_limit"
    @test M.experiment_reachability(projection(),9).status=="unreachable_in_declared_model"
    @test M.experiment_reachability(projection(),1).status=="achieved"
    @test isnothing(M.abstraction_experiment(projection(),decision(1),sem;remaining=3))

    function event(ref,before,command,sequence)
        Dict{String,Any}("event_id"=>ref,"before_ref"=>before,"action"=>Dict("id"=>command),
            "sequence"=>sequence,"completion"=>"confirmed")
    end
    function packet(ref,before,i,a,sequence;actions=available)
        o=raw(i,a;actions)
        response=(;o.guid,o.game_id,o.levels_completed,o.state,o.full_reset,o.available_actions,
            action_input=o.action,frame=[[collect(line) for line in eachrow(f)] for f in o.frames])
        return (;event=event(ref,before,a,sequence),response)
    end
    prefix=[packet("r0",nothing,1,0,1),packet("ra1","r0",2,1,2),packet("ra2","ra1",4,2,3),
        packet("ra3","ra2",6,4,4),packet("ra4","ra3",7,5,5),packet("r1","ra4",1,0,6),
        packet("rb1","r1",3,1,7),packet("rb2","rb1",5,3,8),packet("rb3","rb2",6,4,9),
        packet("rb4","rb3",9,3,10),packet("peer","rb4",8,5,11),packet("r2","peer",1,0,12)]

    function confirm!(memory,service,proposal,row,previous,history)
        item=proposal.item
        picked=M.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,goal_offers=[proposal],service)
        @test picked.goal_offer===proposal
        e=row.event
        contracts=M.freeze_question_contracts(picked,item,e["before_ref"],(),nothing)
        c=only(x for x in contracts if hasproperty(x,:projected_distinction))
        p=row.response
        after=merge(raw(1,0),(frames=[reduce(vcat,permutedims.(f)) for f in p.frame],
            action=e["action"],available_actions=p.available_actions,full_reset=false))
        marker=c.projected_distinction
        feedback=if marker.phase=="preparation"
            M.settle_experiment_preparation!(memory,proposal.note,marker,e,previous,after,history)
        else
            M.observe_abstraction_trial!(memory,proposal.note,item.action,e["event_id"],previous,after,history;
                before_ref=e["before_ref"])
        end
        public=(;event=e["event_id"],window=:final,after.state,after.available_actions,advanced=false)
        result=M.settle_service!(service,merge(picked,(;contracts)),e;observations=(;abstraction=feedback,public))
        answer=only(x for x in result.questions if x.question==c.question)
        @test answer.status==:resolved
        d=(;policy=proposal.note,question_contracts=contracts,task_arbitration=(;picked.choice,picked.candidates,picked.served))
        return (;decision=d,check=(;abstraction_feedback=feedback,question_settlement=result),
            prediction=(event_reads=proposal.note["event_reads"],),question=c.question),answer
    end
    knowledge=M.OnlineKnowledge()
    service=M.ServiceRound()
    run=[packet("prepared-1","r2",2,1,13),packet("prepared-2","prepared-1",4,2,14),
        packet("prepared-3","prepared-2",6,4,15),packet("experiment","prepared-3",7,5,16)]
    first_step,answer=confirm!(knowledge.projections,service,offer,run[1],raw(1,0),[0])
    @test answer.reason==:experiment_preparation_confirmed
    knowledge.projections=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(knowledge.projections))))
    later=M.abstraction_followup(knowledge,decision(2),raw(2,1),[0,1],"prepared-1")
    @test later.item.action==Dict("id"=>2) && !haskey(later.note,"preparation")
    @test later.note["preparation_origin"]=="prepared-1" && later.note["question"]==offer.note["question"]
    second_step,_=confirm!(knowledge.projections,service,later,run[2],raw(2,1),[0,1])
    suffix=M.abstraction_followup(knowledge,decision(4),raw(4,2),[0,1,2],"prepared-2")
    third_step,_=confirm!(knowledge.projections,service,suffix,run[3],raw(4,2),[0,1,2])
    experiment=M.abstraction_followup(knowledge,decision(6),raw(6,4),[0,1,2,4],"prepared-3")
    @test experiment.note["phase"]=="intervention" && experiment.item.action==Dict("id"=>5)
    final,answer=confirm!(knowledge.projections,service,experiment,run[4],raw(6,4),[0,1,2,4])
    @test answer.reason==:prepared_distinction_observed
    @test final.check.abstraction_feedback["verdicts"]==["compatible","counterexample"]

    other=M.OnlineKnowledge()
    rejected=packet("prepare-refuted","r2",9,1,13)
    refuted,answer=confirm!(other.projections,M.ServiceRound(),offer,rejected,raw(1,0),[0])
    @test answer.reason==:experiment_preparation_refuted
    @test isnothing(M.abstraction_followup(other,decision(9),raw(9,1),[0,1],"prepare-refuted"))
    @test M.disproved_projection(other.projections,raw(1,0),states[1],key(1),"root-rule","version-1",frames[2])=="prepare-refuted"
    @test isnothing(M.disproved_projection(other.projections,raw(1,0),states[1],key(1),"root-rule","version-2",frames[2]))
    right=packet("prepare-right","r2",3,1,13)
    confirm!(other.projections,M.ServiceRound(),offer,right,raw(1,0),[0])
    @test M.abstraction_followup(other,decision(3),raw(3,1),[0,1],"prepare-right").item.action==Dict("id"=>3)

    # The projected observation groups states 2 and 3 under one label, with
    # a common action but different successors. The original frame selects 2.
    shared_actions=copy(available)
    shared_actions[3]=[2]
    shared_history=copy(histories)
    shared_history[5]=[2]
    shared_states=[M.ProjectedState(frames[i],shared_actions[i],shared_history[i]) for i in eachindex(frames)]
    shared_enabled=Dict(i=>Set(key.(shared_actions[i])) for i in eachindex(frames))
    shared_labels=merge(labels,Dict(2=>Set(["coarse"]),3=>Set(["coarse"])))
    shared_effects=copy(effects)
    delete!(shared_effects,(3,key(3)))
    shared_effects[(3,key(2))]=effect([5],["rb2","right-rule"])
    shared_versions=merge(versions,Dict("right-rule"=>"right-version"))
    model=M.PlanningModel(Set(eachindex(states)),shared_enabled,shared_effects,shared_labels,shared_versions)
    shared_projection=M.GoalProjection(model,shared_states,Dict(),Set([6]),[gap],0,0)
    shared=M.abstraction_experiment(shared_projection,decision(1),sem;obs=raw(1,0))
    shared_proof=shared.note["preparation"]
    shared_node=only(first(shared_proof["nodes"])["branches"])["next"]
    @test shared_proof["nodes"][shared_node]["belief"]==[2,3]
    updated_prefix=[prefix[1:6];[packet("rb1","r1",3,1,7;actions=shared_actions),
        packet("rb2","rb1",5,2,8;actions=shared_actions)];prefix[9:end]]
    restore=M.OnlineKnowledge()
    service=M.ServiceRound()
    shared_start=packet("shared-prepare-1","r2",2,1,13;actions=shared_actions)
    shared_first,_=confirm!(restore.projections,service,shared,shared_start,raw(1,0),[0])
    @test shared_first.check.abstraction_feedback["next_states"]==[2]
    restore.projections=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(restore.projections))))
    @test isnothing(M.abstraction_followup(restore,decision(3;actions=shared_actions,transitions=shared_effects),
        raw(3,1;actions=shared_actions),[0,1],"shared-prepare-1"))
    unrelated=merge(shared_effects,Dict((2,key(2))=>effect([5],["rb2"])))
    @test isnothing(M.abstraction_followup(restore,decision(2;actions=shared_actions,transitions=unrelated),
        raw(2,1),[0,1],"shared-prepare-1"))
    resume_branch()=M.abstraction_followup(restore,decision(2;actions=shared_actions,transitions=shared_effects),
        raw(2,1),[0,1],"shared-prepare-1")
    push!(restore.dependencies.invalid,"ra2")
    @test isnothing(resume_branch())
    delete!(restore.dependencies.invalid,"ra2")
    push!(restore.dependencies.invalid,"rb2")
    @test !isnothing(resume_branch())
    delete!(restore.dependencies.invalid,"rb2")
    correct=resume_branch()
    @test correct.item.action==Dict("id"=>2)
    foreign=packet("shared-refuted","shared-prepare-1",5,2,14;actions=shared_actions)
    refute_review=deepcopy(restore.projections)
    rejected_step,answer=confirm!(refute_review,deepcopy(service),correct,foreign,raw(2,1),[0,1])
    @test answer.reason==:experiment_preparation_refuted
    @test rejected_step.check.abstraction_feedback["inputs"]==[2]
    @test isempty(rejected_step.check.abstraction_feedback["next_states"])
    @test M.disproved_projection(refute_review,raw(2,1),shared_states[2],
        key(2),"ra2","ra2",frames[4])=="shared-refuted"
    @test isnothing(M.disproved_projection(refute_review,raw(3,1;actions=shared_actions),shared_states[3],
        key(2),"right-rule","right-version",frames[5]))
    ordinary=packet("shared-prepare-2","shared-prepare-1",4,2,14;actions=shared_actions)
    accepted_step,answer=confirm!(restore.projections,service,correct,ordinary,raw(2,1),[0,1])
    @test answer.reason==:experiment_preparation_confirmed
    @test accepted_step.check.abstraction_feedback["next_states"]==[4]
    unread_versions=merge(shared_versions,Dict(M.planning_history_dependency(2)=>"unread-history"))
    unread_projection=M.GoalProjection(M.PlanningModel(model.states,shared_enabled,shared_effects,shared_labels,
        unread_versions),shared_states,Dict(),Set([6]),[gap],0,0)
    unread=M.abstraction_experiment(unread_projection,decision(1),sem;obs=raw(1,0))
    unread_state=M.OnlineKnowledge()
    unread_feedback=M.settle_experiment_preparation!(unread_state.projections,unread.note,
        M.projected_distinction_marker(unread.note),shared_start.event,raw(1,0),raw(2,1),[0])
    @test unread_feedback["status"]=="unread" && isempty(unread_feedback["next_states"])
    @test isnothing(M.abstraction_followup(unread_state,decision(2),raw(2,1),[0,1],"shared-prepare-1"))
    if haskey(ENV,"TD_TEST_PROJECTED_DISTINCTION")
        M.atomic_json(ENV["TD_TEST_PROJECTED_DISTINCTION"],
            [(raw=[prefix;run],steps=[first_step,second_step,third_step,final]),
             (raw=[prefix;[rejected]],steps=[refuted]),
             (raw=[updated_prefix;shared_start;foreign],steps=[shared_first,rejected_step]),
             (raw=[updated_prefix;shared_start;ordinary],steps=[shared_first,accepted_step])])
    end
end

@testset "Global bindings check independent ternary enumeration and scoped guards" begin
    pairs(name,l,r,allowed;complete=true) = (;ref=name,rows=[Dict(l=>x,r=>y) for (x,y) in allowed],complete)
    eq = [(0,0),(1,1)]
    ne = [(0,1),(1,0)]
    fs = [pairs("ab","a","b",eq),pairs("bc","b","c",eq),pairs("ca","c","a",ne)]
    @test all(!isempty(M.joint_bindings(fs[[i,j]]).rows) for i in 1:3 for j in i+1:3)
    @test !any(a==b && b==c && c!=a for a in 0:1 for b in 0:1 for c in 0:1)
    joined = M.joint_bindings(fs)
    @test joined.complete && isempty(joined.rows) && Set(joined.conflict.inputs) == Set(["ab","bc","ca"])
    @test !M.joint_bindings(fs;max_work=2).complete
    @test !M.joint_bindings([fs[1:2];pairs("ca","c","a",ne;complete=false)]).complete
    localrule = (ref="rule",guard=M.disproven,kind=:sufficient,query="bounded-effect",rows=[Dict("bounded-effect"=>true)],complete=true)
    @test M.joint_bindings([localrule]).rows == [Dict()]
    @test M.joint_bindings([merge(localrule,(kind=:total,))]).rows == [Dict("bounded-effect"=>false)]
    @test !M.joint_bindings([merge(localrule,(guard=M.unknown_truth,))]).complete
end

@testset "Source substitutions preserve variable sharing, sorts and phase" begin
    op = M.Call
    sig = M.evidence_signature()
    n(i) = M.Literal("Integer",i)
    r = M.anti_unify(op("vec",n(2),n(2)),op("vec",n(4),n(4)),sig)
    @test M.render_term(r.pattern) == "(vec ?#0 ?#0)" && r.sorts == ["Integer"]
    @test M.render_term(M.instantiate_term(r.pattern,r.left_args)) == "(vec i2 i2)"
    @test M.render_term(M.instantiate_term(r.pattern,r.right_args)) == "(vec i4 i4)"
    mixed = M.anti_unify(op("vec",n(2),n(2)),op("vec",n(4),n(5)),sig)
    @test M.render_term(mixed.pattern) == "(vec ?#0 ?#1)"
    @test isnothing(M.anti_unify(M.Slot(0),M.Slot(0),sig;left_slots=["RoleBefore"],right_slots=["RoleAfter"]))
end

@testset "Induced abstract interventions are refined to executable public commands" begin
    states = Set(1:4)
    a,b = (6,2,1),(6,5,1)
    enabled = Dict(1=>Set([a]),2=>Set([b]),3=>Set{typeof(a)}(),4=>Set{typeof(a)}())
    effects = Dict((1,a)=>M.SuccessorScope(Set([3]),M.proven,true,Set(["r1"])),
        (2,b)=>M.SuccessorScope(Set([4]),M.proven,true,Set(["r2"])))
    obs = Dict(s=>Set([s<3 ? :start : :goal]) for s in states)
    model = M.PlanningModel(states,enabled,effects,obs,Dict("r1"=>"1","r2"=>"1"))
    goal = Set([3,4])
    query = Dict(s=>(s in goal) for s in states)
    view = M.induce_control_abstraction(model,[query])
    @test view.status == :qualified && all(x->x.sufficient,view.facts) && length(view.quotient.states)==2
    for s in (1,2)
        result = M.solve_policy(model,Set([s]),goal)
        @test result.backend == "validated_quotient" && result.policy.action == only(enabled[s])
        @test M.revalidate_policy(model,result.policy,Set([s])) == "ready"
    end
    @test isnothing(M.solve_policy(model,Set([1,2]),goal).policy)
    bad = M.PlanningModel(states,enabled,merge(effects,Dict((2,b)=>M.SuccessorScope(Set([2]),M.proven,true,Set(["r2"])))),obs,model.versions)
    broken = M.induce_control_abstraction(bad,[query])
    @test broken.alpha[1] != broken.alpha[2] && !isempty(broken.revisions)
    pending = M.PlanningModel(states,enabled,merge(effects,Dict((2,b)=>M.SuccessorScope(Set([4]),M.proven,false,Set(["r2"])))),obs,model.versions)
    blocked = M.induce_control_abstraction(pending,[query])
    @test blocked.status == :unknown && 2 in blocked.unresolved && "r2" in blocked.reads
end

@testset "A new relational predicate binds an intermediate role and transfers" begin
    function example(colors,id,verdict)
        frame = repeat(reshape(UInt8.(colors),1,:),3,1)
        groups = M.color_components(frame).groups
        support = only(g for g in groups if first(g)[3] == 4)
        sample = M.MotionExample(id,"before-"*id,1,frame,frame,[0])
        return M.AssociationExample(sample,M.MotionBinding(support,M.anchor(support)),verdict)
    end
    pos = example([4,2,9,3,7],"chain+",M.proven)
    neg = example([4,2,3,9,7],"chain-",M.disproven)
    held = example([7,3,9,2,4],"chain-held",M.proven)
    before = [M.observed_relation_context(x.sample.before,x.binding,x.sample.before_id) for x in (pos,neg)]
    @test M.observed_neighbor_counts(before[1],4) == M.observed_neighbor_counts(before[2],4)
    condition = M.construct_relation([pos,neg])
    @test !isnothing(condition) && all(r->r["path_length"] > 1,condition.certificate["candidates"])
    @test M.evaluate_predicate(condition,held.sample.before,held.binding,(0,0),[0]) == M.proven
    @test M.evaluate_predicate(condition,neg.sample.before,neg.binding,(0,0),[0]) == M.disproven
end

@testset "Catlab preserves explicit typed incidence and checks a joint binding" begin
    function span(name,pre,post,bindings)
        ports = [(ref="event",sort="Event",phase="event"),(ref=pre,sort="RoleBefore",phase="before"),
            (ref=post,sort="RoleAfter",phase="after")]
        (;ref=name,event="event",before=pre,after=post,ports,incidence=[("event",pre),(pre,post)],rows=bindings,complete=true)
    end
    split = [span("one","input","left",[Dict("input"=>1,"left"=>2)]),
        span("two","input","right",[Dict("input"=>1,"right"=>3)]),
        span("three","second","right",[Dict("second"=>1,"right"=>3)])]
    result = M.join_effect_roles(split)
    @test result.status == :bound && result.roles[1][1] == result.roles[2][1]
    @test result.roles[3][2] == result.roles[2][2] && result.roles[1][1] != result.roles[3][1]
    @test all(x->length(x) == 2,result.roles)
    bad = copy(split)
    bad[2] = span("conflict","input","right",[Dict("input"=>0,"right"=>3)])
    conflict = M.join_effect_roles(bad)
    @test conflict.status == :conflict && conflict.conflict.factor == "conflict"
    @test M.join_effect_roles(split;max_work=1).status == :unknown
    @test M.join_effect_roles(split;distinct=[("input","second")]).status == :conflict
end

@testset "Worlds compete after internal context and simultaneous constraints" begin
    guard(kind,verdict) = (ref="guard",kind,query="effect",guard=verdict,
        rows=[Dict("effect"=>true)],complete=true)
    out = (ref="observed",rows=[Dict("identity"=>1)],complete=true)
    worlds = [(ref="A",factors=[out,guard(:total,M.proven)]),
        (ref="B",factors=[out,guard(:total,M.disproven)]),
        (ref="C",factors=[out,guard(:sufficient,M.disproven)])]
    choices = M.competing_query(worlds,"effect")
    @test choices.consensus == M.unknown_truth
    @test [choices.answers[id].truth for id in ("A","B","C")] == [M.proven,M.disproven,M.unknown_truth]
    @test all(!isempty(a.local_result.rows) for a in values(choices.answers))
    @test M.competing_query(worlds[1:1],"effect").consensus == M.proven
    @test all(a.truth == M.unknown_truth for a in values(M.competing_query(worlds,"remote").answers))
    p = (ref="p",rows=[Dict("x"=>1),Dict("x"=>2),Dict("x"=>3)],complete=true)
    q = (ref="q",rows=[Dict("x"=>1,"y"=>4),Dict("x"=>2,"y"=>5)],complete=true)
    result = M.joint_bindings([p,q];max_work=2)
    saved = M.parse_json(M.canonical_bytes(result.cursor))
    resumed = M.joint_bindings([p,q];max_work=2,cursor=saved)
    while !isnothing(resumed.cursor)
        resumed = M.joint_bindings([p,q];max_work=2,cursor=M.parse_json(M.canonical_bytes(resumed.cursor)))
    end
    @test resumed.rows == [Dict("x"=>1,"y"=>4),Dict("x"=>2,"y"=>5)]
    altered = merge(q,(rows=[Dict("x"=>1,"y"=>7)],))
    @test M.joint_bindings([p,altered];max_work=2,cursor=saved).remainder.reason == :invalidated
end

@testset "Observable abstraction failure returns a real experiment and refines a subsequent decision" begin
    frames = [fill(UInt8(0),4,6) for _ in 1:4]
    frames[1][2,2] = frames[2][2,2] = 4
    frames[3][2,3] = frames[4][2,4] = 7
    action = (1,-1,-1)
    act = Dict("id"=>1)
    states = [M.ProjectedState(f,[1],[i]) for (i,f) in enumerate(frames)]
    domain = Set(1:4)
    controls = Dict(s=>(s<3 ? Set([action]) : Set{typeof(action)}()) for s in domain)
    effects = Dict((1,action)=>M.SuccessorScope(Set([3]),M.proven,true,Set(["r"])),
        (2,action)=>M.SuccessorScope(Set([4]),M.proven,true,Set(["s"])))
    model = M.PlanningModel(domain,controls,effects,Dict(s=>Set([M.frame_key(frames[s])]) for s in domain),
        Dict("r"=>"r-v1","s"=>"s-v1"))
    gaps = NamedTuple[]
    function revision(w)
        peer = w.left==w.source ? w.right : w.left
        for cmd in w.actions
            push!(gaps,(state=w.source,action=cmd,reason="abstract_intervention_disagreement",other=peer))
        end
    end
    goal = Set([3])
    M.solve_policy(model,Set([1]),goal;on_revision=revision)
    @test isempty(gaps)
    belief = Set([1,2])
    M.solve_policy(model,belief,goal;on_revision=revision)
    @test !isempty(gaps)
    sort!(gaps;by=w->w.state)
    decision = (ranked=[(action=act,reason="ordinary")],)
    sem = M.ObservedGoal(0x04,[(0,0)],[(2,2,0x07)],nothing,0)
    projection = M.GoalProjection(model,states,Dict(),goal,gaps,0,0)
    knowledge = M.OnlineKnowledge()
    receipt(i) = (game_id="held-independent",levels_completed=0,frames=[frames[i]])
    offer = M.abstraction_experiment(projection,decision,sem;knowledge,obs=receipt(1))
    @test !isnothing(offer) && offer.item.action==act && offer.note["phase"]=="intervention"
    snapshot = M.parse_json(M.canonical_bytes(offer.note))
    feedback = M.observe_abstraction_trial!(knowledge.projections,snapshot,act,"e-observed",receipt(1),receipt(3),[1])
    @test feedback["verdicts"]==["compatible","counterexample"] && feedback["separator"]["kind"]=="history_suffix"
    @test M.observe_abstraction_trial!(knowledge.projections,snapshot,act,"e-observed",receipt(1),receipt(3),[1]) === feedback
    @test isnothing(M.abstraction_experiment(projection,decision,sem;knowledge,obs=receipt(1)))
    refined = M.abstraction_queries(knowledge.projections,receipt(1),states)
    @test refined.reads == ["e-observed"] && only(refined.queries)[1] && !only(refined.queries)[2]
    empty!(gaps)
    M.solve_policy(model,belief,goal;on_revision=revision,queries=refined.queries)
    @test isempty(gaps)
    counter = M.observe_abstraction_trial!(knowledge.projections,snapshot,act,"e-disputed",receipt(1),receipt(4),[1])
    @test counter["verdicts"] == ["counterexample","compatible"]
    @test M.disproved_projection(knowledge.projections,receipt(1),states[1],action,"r","r-v1",frames[3]) == "e-disputed"
    @test isnothing(M.disproved_projection(knowledge.projections,receipt(1),states[2],action,"s","s-v1",frames[4]))
    @test isnothing(M.disproved_projection(knowledge.projections,receipt(1),states[1],action,"r","r-v2",frames[3]))
end

@testset "P13 six separately typed orders match independent finite enumerators" begin
    subsets = [[i for i in 1:3 if !iszero(bits & (1<<(i-1)))] for bits in 0:7]
    symbols(axis,i) = axis==:object ? ("piece",i,"whole") : axis==:mechanism ? (1,"public-effect",i) : i
    for axis in (:set,:attribute,:condition,:object,:mechanism)
        for a in subsets,b in subsets
            x,y = (M.order_value(axis,"declared-model",[symbols(axis,c) for c in v]) for v in (a,b))
            # Another enumerator checks violations directly over the domain.
            expected = !any(t->t in a && t ∉ b,1:3)
            @test (M.order_truth(x,y)==M.proven)==expected
        end
    end
    sequences = [Int[],[1],[2],[1,1],[1,2],[2,1],[1,2,1]]
    for a in sequences,b in sequences
        x,y=(M.order_value(:time,"acknowledged",v) for v in (a,b))
        @test (M.order_truth(x,y)==M.proven)==(length(a)<=length(b) && a==b[1:length(a)])
        words = [[b[j] for j in eachindex(b) if !iszero(mask & (1<<(j-1)))] for mask in 0:(1<<length(b))-1]
        @test (M.order_truth(x,y;mode=:subsequence)==M.proven)==(a in words)
    end
    x = M.order_value(:condition,"frameA",[1];possible=[1,2])
    @test M.order_truth(x,M.order_value(:condition,"frameA",[1]))==M.unknown_truth
    @test M.order_truth(x,M.order_value(:condition,"frameA",[1,2]))==M.proven
    @test M.order_truth(x,M.order_value(:condition,"frameB",[1,2]))==M.unknown_truth
end

@testset "P14 shared-variable search with unindexed, certified and unresolved ranges" begin
    idx=M.AssociationOrders()
    values = [M.order_value(a,"world",[1]) for a in (:set,:object,:mechanism)]
    for (v,bindings) in zip(values,([Dict("x"=>1,"y"=>1),Dict("x"=>2,"y"=>2)],
            [Dict("y"=>1,"h"=>1),Dict("y"=>2,"h"=>2)],[Dict("h"=>1,"x"=>2),Dict("h"=>2,"x"=>1)]))
        for (i,row) in pairs(bindings)
            M.revise_order!(idx,string(v.axis,i),v,row;indexed=i!=2,reads=["event"*string(i)])
        end
        M.close_order_domain!(idx,v.axis,v.domain)
    end
    clauses = [(value=v,) for v in values]
    result=M.query_orders(idx,clauses)
    @test isempty(result.rows) && result.complete
    @test result.conflict.reason==:no_shared_assignment && result.conflict.failed==3
    @test result.conflict.variables==["h","x","y"]
    @test all(!isempty(M.query_orders(idx,clauses[[i,j]]).rows) for i in 1:3 for j in i+1:3)
    vague = M.order_value(:mechanism,"world",[];possible=nothing)
    M.revise_order!(idx,"maybe",vague,Dict("x"=>1,"h"=>1);indexed=false)
    partial = M.query_orders(idx,clauses)
    @test !partial.complete && partial.unknown == [Dict("x"=>1,"y"=>1,"h"=>1)]
    @test isnothing(partial.conflict)
    M.revise_order!(idx,"maybe",last(values),Dict("x"=>1,"h"=>1);indexed=false)
    answer = M.query_orders(idx,clauses)
    @test answer.complete && answer.rows == [Dict("x"=>1,"y"=>1,"h"=>1)]
    @test !M.query_orders(idx,[(value=M.order_value(:object,"unindexed-domain",[]),)]).complete
end

@testset "Six dimensions require one complete command on the same binding" begin
    index = M.AssociationOrders()
    left,right,up = ((6,5,7),(6,7,5),(6,7,7))
    menus = ((left,right),(right,up),(up,left),(left,right,up),(left,right,up),(left,right,up))
    requests = NamedTuple[]
    for (axis,menu) in zip(M.ASSOCIATION_AXES,menus)
        value=M.order_value(axis,"original-binding",[1])
        push!(requests,(;value))
        for (i,action) in enumerate(menu)
            M.revise_order!(index,"$axis/$i",value,Dict("role"=>"same-role","command"=>action);
                indexed=i!=2,reads=["source-$i"])
        end
        axis==:time || M.close_order_domain!(index,axis,value.domain)
    end
    @test isnothing(M.query_orders(index,requests).conflict)
    M.close_order_domain!(index,:time,"original-binding")
    @test all(!isempty(M.query_orders(index,requests[[i,j]]).rows)
        for i in 1:6 for j in i+1:6)
    result=M.query_orders(index,requests)
    @test result.complete && isempty(result.rows)
    @test result.conflict.failed==3 && result.conflict.reason==:no_shared_assignment
    @test result.conflict.variables==["command","role"]
    @test getproperty.(result.conflict.axes,:axis)==[:set,:attribute,:condition]
    @test getproperty.(result.conflict.axes,:candidates)==[2,2,2]
    partial=M.query_orders(index,requests;max_work=1)
    @test !partial.complete && isnothing(partial.conflict)
    resumed=M.query_orders(index,requests;cursor=partial.cursor)
    @test resumed.conflict==result.conflict
end

@testset "P15 content collisions, versioned work, concurrent updates and four physical plans" begin
    idx=M.AssociationOrders()
    collide=M.AssociationOrders(digest=_ -> "same")
    probes=[M.order_value(:set,"scope",[j]) for j in 1:3]
    for (i,x) in pairs(repeat(probes,12)),index in (idx,collide)
        M.revise_order!(index,string(i),x,Dict("item"=>i);reads=[string(i)])
    end
    for index in (idx,collide)
        M.close_order_domain!(index,:set,"scope")
    end
    qs=[(value=first(probes),)]
    oracle=Set(1:3:36)
    work=Dict()
    timings=NamedTuple[]
    for indexed in (false,true),compressed in (false,true)
        result=M.query_orders(idx,qs;indexed,compressed)
        @test result.complete && Set(row["item"] for row in result.rows)==oracle
        work[(indexed,compressed)]=result.work
        seconds=sort!([@elapsed(M.query_orders(idx,qs;indexed,compressed)) for _ in 1:7])
        bytes=@allocated M.query_orders(idx,qs;indexed,compressed)
        push!(timings,(;indexed,compressed,comparisons=result.work,median_seconds=seconds[4],allocated_bytes=bytes))
    end
    println("order_index_compression_2x2 = ",M.JSON.json(timings))
    @test work[(false,false)]==36 && work[(false,true)]==3 && work[(true,false)]==12 && work[(true,true)]==1
    collision = M.query_orders(collide,qs;compressed=false)
    @test collision.work==36 && Set(r["item"] for r in collision.rows)==oracle
    page = M.query_orders(collide,qs;max_work=1,compressed=false)
    @test !page.complete && only(page.rows)["item"]==1
    saved = M.parse_json(M.canonical_bytes(page.cursor))
    # A definition in an unrelated universe does not revoke a live subscription.
    M.revise_order!(collide,"outside",M.order_value(:set,"other",[1]),Dict("item"=>37))
    clone=M.restore_orders(M.parse_json(M.canonical_bytes(M.order_checkpoint(collide)));digest=_ -> "same")
    resumed=M.query_orders(clone,qs;max_work=100,compressed=false,cursor=saved)
    other_plan=M.restore_orders(M.order_checkpoint(clone))
    @test M.query_orders(other_plan,qs;max_work=100,compressed=false,cursor=saved).status==:invalidated
    @test resumed.complete && Set(r["item"] for r in resumed.rows)==oracle
    @sync begin
        Threads.@spawn M.revise_order!(collide,"1",probes[2],Dict("item"=>1))
        Threads.@spawn M.revise_order!(collide,"2",probes[1],Dict("item"=>2))
    end
    @test M.query_orders(collide,qs;max_work=100,compressed=false,cursor=saved).status==:invalidated
    @test Set(r["item"] for r in M.query_orders(collide,qs).rows)==union(setdiff(oracle,[1]),[2])
end

@testset "Order-backed production recall retains cross-shape effects, evidence weights and missing dependencies" begin
    function example(id,support,history,act=1)
        frame = zeros(UInt8,8,8)
        for (x,y) in support
            frame[y+1,x+1] = 3
        end
        changed = copy(frame)
        for (x,y) in support
            changed[y+1,x+1] = 7
        end
        shape = only(s for s in M.public_components(frame) if first(s)[3]==3)
        return M.AssociationExample(M.MotionExample(id,"pre-"*id,act,frame,changed,history),
            M.MotionBinding(shape,M.anchor(shape)),M.proven)
    end
    square=example("square",[(1,1),(1,2),(2,1),(2,2)],[1,2])
    line=example("line",[(3,4),(4,4),(5,4)],[2])
    other=example("other",[(1,1),(1,2)],[2],3)
    idx=M.AssociationIndex()
    for e in (line,other,square,square)
        M.index_association!(idx,e)
    end
    rows=M.recall_associations(idx,square)
    @test Set(v.sample.event_id for v in rows)==Set(["square","line"]) && length(rows)==2
    value=M.observed_orders(square,M.support_features(square.sample.before,square.binding.support)).mechanism
    matches=M.query_orders(idx.orders,[(value=value,)])
    @test Set(row["event"] for row in matches.rows)==Set(["line","square"])
    @test M.orders_current(idx.orders,matches)
    touched=M.invalidate_order_read!(idx.orders,"pre-line")
    @test length(touched)==6 && !M.orders_current(idx.orders,matches)
    revised=M.query_orders(idx.orders,[(value=value,)])
    @test only(revised.rows)["event"]=="square" && only(revised.unknown)["event"]=="line"
end

@testset "First receipt synthesizes competing compound supports, separates by dispatch and revises" begin
    click(x,y)=Dict("id"=>6,"x"=>x,"y"=>y)
    function scene(extra=false)
        f=zeros(UInt8,9,15)
        f[2,2]=2
        extra && (f[2,11]=2)
        f[4,4]=f[4,6]=3
        return f
    end
    obs(f,a)=M.PublicObservation("role-scope","session",[f],"NOT_FINISHED",0,3,a,[6],nothing)
    left,right=click(1,1),click(10,1)
    source=scene()
    after=copy(source)
    after[source.==3].=7
    agenda=M.RelationAgenda()
    prev,next=obs(source,left),obs(after,left)
    groups(o)=M.public_components(last(o.frames))
    M.observe_transitions!(agenda.transitions,prev,next,"e1","e0",nothing,groups(prev),groups(next))
    search=M.expand_transition_frontier!(agenda.transitions,24)
    @test !isnothing(search) && length(search.added)>=3
    rules=[c.rule for c in values(agenda.transitions.candidates) if c.rule isa M.SupportTransform]
    @test any(r->length(r.selectors)>1,rules) && any(r->r.total,rules)
    ground=M.EndpointView(source,groups(prev))
    replay=M.EndpointView(after,groups(next))
    for r in rules
        x=M.endpoint_input(r,ground,(1,1))
        @test M.endpoint_agreement(r,M.endpoint_expectation(r,x,ground,(1,1)),ground,replay).status==:established
    end
    frame=scene(true)
    teststate=obs(frame,left)
    decision=(groups=groups(teststate),ranked=[(action=left,reason="base"),(action=right,reason="base")])
    context=M.relation_context(teststate)
    proposal=M.transition_experiment(agenda,teststate,decision,context)
    @test proposal.action==right && proposal.separation>0
    service=M.ServiceRound()
    arbitrate()=M.task_arbitration(first(decision.ranked),nothing,nothing,nothing,nothing;
        endpoint=[proposal],program=false,continuing_contact=false,conditional=false,object_probes=true,service)
    question=only(p.question for p in arbitrate().candidates if p.source==:endpoint)
    push!(service.remaining,question)
    offer=arbitrate()
    @test offer.choice.action==right
    frozen=M.bind_transition_trials(agenda,offer.relation_offer,teststate,right,groups(teststate);context,before_ref="e1")
    returned=obs(copy(frame),right)
    checked=M.observe_transitions!(agenda.transitions,teststate,returned,"e2","e1",frozen,
        groups(teststate),groups(returned);context)
    @test any(c->c.status==:refuted,checked.checks) && any(c->c.status==:established,checked.checks)
    revised=M.transition_experiment(agenda,returned,decision,context)
    @test !isnothing(revised) && revised.action==left
    @test all(t->agenda.transitions.candidates[t.key].rule isa M.SupportTransform,
        filter(t->t.expected.kind==:support_transform,revised.transitions))
end

@testset "A replayable search combines heterogeneous input roles and preserves its unfinished frontier" begin
    source=zeros(UInt8,7,9)
    source[2,2]=source[2,4]=2
    source[2,3]=3
    dest=copy(source)
    dest[2,2:4].=6
    before=M.EndpointView(source,M.public_components(source))
    after=M.EndpointView(dest,M.public_components(dest))
    memory=M.TransitionMemory()
    trigger=(0,1,M.primitive_profile(1))
    M.queue_supports!(memory,before,after,trigger,0,(0,0),"joint-source","reset","ctx")
    M.expand_transition_frontier!(memory,5)
    restored=M.unpack_cognition(M.parse_json(M.JSON.json(M.pack_cognition(memory))))
    l,r=M.expand_transition_frontier!(memory,35),M.expand_transition_frontier!(restored,35)
    @test l.added==r.added && Set(keys(memory.candidates))==Set(keys(restored.candidates))
    worlds=[c.rule for c in values(memory.candidates) if c.rule isa M.JointSupportTransform &&
        Set(p.input_color for p in c.rule.parts)==Set([2,3])]
    @test !isempty(worlds)
    for rule in worlds[1:1]
        input=M.endpoint_input(rule,before,(0,0))
        claim=M.endpoint_expectation(rule,input,before,(0,0))
        checked=M.endpoint_agreement(rule,claim,before,after)
        @test checked.status==:established && all(c->!isempty(c.ports),checked.actual.parts)
        # A single after-component can be the output of several input parts.
        incidence=unique(vcat([c.ports for c in checked.actual.parts]...))
        @test length(unique(first.(incidence)))>length(unique(last.(incidence)))
        bad=copy(dest)
        bad[2,3]=5
        @test M.endpoint_agreement(rule,claim,before,M.EndpointView(bad,M.public_components(bad))).status==:refuted
    end
end
