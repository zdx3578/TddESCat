using Test, TddESCat
const T = TddESCat

@testset "A single confirmed command can serve several ready questions" begin
    act(id) = Dict("id"=>id)
    state = T.ServiceRound()
    base = (;action=act(1),reason="coverage")
    candidate = (;action=act(2),intent=:test_endpoint_transform,reads=["previous"],
        separation=1,tests=[],transitions=[])
    confirmation = (;action=act(2),origin="previous",ordinal=1)
    choose() = T.task_arbitration(base,nothing,nothing,candidate,nothing;
        confirmation,program=false,continuing_contact=false,conditional=false,object_probes=false,service=state)
    @test state.number == 0 && isempty(state.remaining)
    seen = Set{Int}()
    for i in 1:2
        ticket = choose()
        action = ticket.choice.action
        id = action["id"]
        @test id ∉ seen && ticket.round == 1
        push!(seen,id)
        @test Set(ticket.sources) == (id == 2 ? Set([:relation,:repeat_confirmation]) : Set([:base]))
        event = Dict("event_id"=>"e$i","before_ref"=>"prefix$i","action"=>action,"completion"=>"confirmed")
        @test_throws ErrorException T.settle_service!(state,ticket,merge(event,Dict("action"=>act(3-id))))
        contracts = T.freeze_question_contracts(ticket,(;action),event["before_ref"],[],nothing)
        frozen = merge(ticket,(;contracts))
        result = T.settle_service!(state,frozen,event)
        @test Set(r.question for r in result.questions) == Set(ticket.served)
        @test all(r->r.attempted && r.status==:pending,result.questions)
        remaining = copy(state.remaining)
        @test isempty(T.settle_service!(state,frozen,event).questions) && state.remaining == remaining
    end
    @test seen == Set([1,2]) && isempty(state.remaining) && length(state.receipts)==2
    @test length(state.pending)==3
end

@testset "Fresh exploratory rounds admit an unseen command before repeated effects" begin
    act(id)=Dict("id"=>id)
    base=(;action=act(2),reason="uncovered",unvisited=true)
    repeat=(;action=act(1),origin="previous",ordinal=1)
    endpoint=(;action=act(1),intent=:test_endpoint_transform,reads=["previous"],
        separation=1,tests=[],transitions=[])
    choose(service;policy=nothing)=T.task_arbitration(base,nothing,nothing,endpoint,nothing;
        confirmation=repeat,service,policy,coverage_service=true,program=false,continuing_contact=false,
        conditional=false,object_probes=false)
    state=T.ServiceRound()
    push!(state.receipts,"first")
    fresh=choose(state)
    @test fresh.coverage_start && fresh.choice.action==act(2)
    prior=only(p for p in fresh.candidates if p.source==:relation)
    push!(state.remaining,prior.question)
    continued=choose(state)
    @test !continued.coverage_start && continued.choice.action==act(1)
    empty!(state.remaining)
    @test !choose(state;policy=(action=act(1),obligation=:qualified)).coverage_start
end

@testset "Object and relation producers share one vote for the same bound question" begin
    act(id)=Dict("id"=>id)
    frame=zeros(UInt8,8,8)
    obs=T.PublicObservation("public","session",[frame],"NOT_FINISHED",0,1,act(0),[1,2,3],nothing)
    scope=(before_ref="before",cutoff=4,context=T.relation_context(obs))
    base=(;action=act(1),reason="coverage")
    function hypothesis(key,version;position=(2,2))
        step=key=="rival" ? (-1,0) : (0,1)
        part=(;family=:translation,basis=T.ColorCell[(position...,0x01)],value=position,expected=step)
        return (;key,scope=:bound,expected=Dict(T.scope_key(part)=>part.expected),relations=["move"],
            fragments=[part],conditions=[(;version)])
    end
    tests=[hypothesis("existing","v1"),hypothesis("rival","v3")]
    purpose=(;comparison=:distinguish_concrete_effects,producers=["rival","existing"],history=("same-history",))
    relation(id,tests=tests)=(;action=act(id),intent=:test_concrete_effect,tests,obligation=purpose)
    object(id,tests=tests)=(;action=act(id),goal=nothing,reason="extend_observed_object_effect",tests,effect_experiment=purpose)
    choose(rel,inter=nothing;service=T.ServiceRound(),science_scope=scope)=T.task_arbitration(base,nothing,inter,rel,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=true,service,science_scope,
        compatible_service_votes=true)
    relations=[relation(2),relation(3)]
    function question_round(rel,inter=nothing)
        first_round=choose(rel,inter)
        first_offer=first(p for p in first_round.candidates if p.source==:relation && p.action==act(2))
        domains=sort!(unique(getproperty.(first_round.candidates,:comparison_scope)))
        service=T.ServiceRound()
        union!(service.receipts,["prior-$n" for n in 1:(findfirst(==(first_offer.comparison_scope),domains)-1)])
        return choose(rel,inter;service)
    end
    single=question_round(relations)
    repeated=question_round(reverse(relations),[object(3,reverse(tests)),object(3)])
    @test single.choice.action==repeated.choice.action==act(2)
    @test single.scientific_questions==repeated.scientific_questions
    competing=[p for p in repeated.candidates if p.action==act(3)]
    @test Set(p.source for p in competing)==Set([:relation,:intervention])
    @test length(Set(T.question_vote(p) for p in competing))==1
    both=question_round(relations,[object(2),object(2,reverse(tests))])
    @test both.choice.source==:relation && both.choice.action==act(2)
    active_round=T.ServiceRound()
    object_reader=first(p for p in both.candidates if p.source==:intervention)
    push!(active_round.remaining,object_reader.question)
    joined=choose(relations,object(2);service=active_round)
    @test joined.choice==both.choice && joined.served==joined.ready==both.served
    contracts=T.freeze_question_contracts(both,(;action=act(2)),scope.before_ref,(),nothing)
    @test length(contracts)==2 && all(c->c.scientific_question==both.choice.scientific_question,contracts)
    event=Dict("event_id"=>"receipt","before_ref"=>scope.before_ref,"sequence"=>5,"action"=>act(2),"completion"=>"confirmed")
    state=T.ServiceRound()
    verdict=T.settle_service!(state,merge(both,(;contracts)),event)
    @test length(verdict.questions)==2 && all(r->r.scientific_question==both.choice.scientific_question,verdict.questions)
    @test isempty(T.settle_service!(state,merge(both,(;contracts)),event).questions)
    parts=[only(first(tests).fragments);only(hypothesis("additional","v1";position=(4,2)).fragments)]
    expanded=merge(first(tests),(;fragments=parts,expected=T.plan_channels(parts)))
    for changed in ([hypothesis("existing","v2"),last(tests)],
                    [hypothesis("existing","v1";position=(3,2)),last(tests)],[expanded,last(tests)])
        added=question_round(relations,[object(3,changed)])
        @test added.choice.action==act(3)
        @test length(added.scientific_questions)==3
    end
    later=choose(relations;science_scope=merge(scope,(cutoff=5,)))
    @test isempty(intersect(keys(single.scientific_questions),keys(later.scientific_questions)))
    if haskey(ENV,"TD_TEST_SCIENTIFIC_QUESTIONS")
        select_named_keys=(:choice,:baseline,:candidates,:round,:ready,:served,:blocked,:service_index,
            :history_continuations,:history_starts,:scientific_questions)
        records=[NamedTuple{select_named_keys}(Tuple(getproperty(r,k) for k in select_named_keys)) for r in (single,repeated,both,joined)]
        T.atomic_json(ENV["TD_TEST_SCIENTIFIC_QUESTIONS"],(;records,contracts,event,
            prior=(frame=[[[0 for _ in 1:8] for _ in 1:8]],levels_completed=0,available_actions=[1,2,3]),verdict))
    end
end

@testset "Only the plans that can share the selected command count in a tie" begin
    act(id)=Dict("id"=>id)
    base=(;action=act(1),reason="uncovered")
    observed=[(;action=act(id),intent=:compare_models,information=1.0,
        obligation=(comparison_scope="same-distribution",question_scope=("contrast",id))) for id in (2,3)]
    public_probe=(;action=act(2),round=1,cursor=1)
    function program(label)
        item=(;action=act(3),reason="revalidated_learned_program")
        return (;item,note=Dict("use_scope"=>label),cursor=(next_step=1,),forecast=nothing)
    end
    function goal(label;linked=false)
        item=(;action=act(3),reason="regress_public_goal")
        note=Dict{String,Any}("goal"=>Dict("definition"=>label),"operation"=>item.reason,"status"=>"ready")
        linked || return (;item,note)
        note["goal_plan"]=(previous=nothing,)
        return (;item,note,control_use=(scope=label,grant=nothing))
    end
    function choose(programs,goals=();service=T.ServiceRound(),compatible=true)
        T.task_arbitration(base,nothing,nothing,nothing,public_probe;program=false,continuing_contact=false,
            conditional=false,object_probes=false,circuit=observed,program_offers=programs,goal_offers=goals,
            service,compatible_service_votes=compatible)
    end
    function contest(programs,goals=();compatible=true)
        preview=choose(programs,goals;compatible)
        scopes=sort!(unique(getproperty.(preview.candidates,:comparison_scope)))
        domain=only(unique(p.comparison_scope for p in preview.candidates if p.source==:circuit))
        service=T.ServiceRound()
        union!(service.receipts,("prior-$i" for i in 1:(findfirst(==(domain),scopes)-1)))
        return choose(programs,goals;service,compatible),service
    end
    programs=[program("first"),program("backup")]
    legacy,_=contest(programs;compatible=false)
    @test legacy.choice.action==act(3) && length(legacy.served)==2
    baseline,_=contest(programs[1:1])
    repeated,_=contest(reverse(programs))
    @test baseline.choice.action==repeated.choice.action==act(2)
    @test baseline.service_vote_counts==repeated.service_vote_counts==Dict(T.action_key(act(2))=>2,T.action_key(act(3))=>2)

    queued,_=contest(programs,[goal("requires-its-own-dispatch";linked=true)])
    @test queued.choice.action==act(2) && queued.service_vote_counts==repeated.service_vote_counts
    duties,service=contest(programs,[goal("compatible"),goal("other-compatible")])
    @test duties.choice.action==act(3) && duties.service_vote_counts[T.action_key(act(3))]==3
    @test length(duties.served)==3 && Set(duties.sources)==Set([:circuit,:program,:public_goal])
    fact=(;root_command="root",state="reached",contract="projection",version="release")
    locked_choice=merge(duties.choice,(;receipt_goal=fact))
    group=filter(p->p.action==act(3),duties.candidates)
    @test isempty(T.planning_service(group,locked_choice,Set(duties.ranking_ready)).questions)

    event=Dict("event_id"=>"receipt","before_ref"=>"prefix","sequence"=>2,"action"=>act(3),"completion"=>"confirmed")
    contracts=T.freeze_question_contracts(duties,(;action=act(3)),event["before_ref"],(),nothing)
    checked=T.settle_service!(service,merge(duties,(;contracts)),event)
    @test Set(q.question for q in checked.questions)==Set(duties.served)
    @test count(q->q.source==:program,checked.questions)==count(q->q.source==:public_goal,checked.questions)==1
    @test count(p->p.source==:program && p.question in service.remaining,duties.candidates)==1

    designs=Dict(T.action_key(offer.action)=>(;comparison_domain="same-distribution",declared_model_information=1.0)
        for offer in observed)
    comparison=T.circuit_comparison_receipt(duties,designs)
    @test getproperty.(comparison.rows,:ready_questions)==[2,3]
    @test comparison.selection.action==act(3)
    path=get(ENV,"TD_TEST_SERVEABLE_PLAN_VOTES",nothing)
    if !isnothing(path)
        cases=map([legacy,baseline,repeated,queued,duties]) do a
            record=(;a.choice,a.baseline,a.candidates,a.ready,a.blocked,a.ranking_ready,a.served,a.round,
                a.service_index,a.history_continuations,a.history_starts)
            a.compatible_service_votes && (record=merge(record,(service_vote_version=1,)))
            (;arbitration=record,expected=[(;action=Dict("id"=>k[1]),count=v) for (k,v) in sort!(collect(a.service_vote_counts);by=first)])
        end
        receipt=(;event,contracts,settled=checked)
        T.atomic_json(path,(;cases,comparison,receipt,prior=(available_actions=[1,2,3],)))
    end
end

@testset "Bound questions settle their own ports on one confirmed response" begin
    a,b=T.ColorCell[(2,2,0x01)],T.ColorCell[(4,4,0x02),(5,4,0x02)]
    before_frame=zeros(UInt8,9,9)
    after_frame=copy(before_frame)
    partial_frame=copy(before_frame)
    for (x,y,c) in [a;b]
        before_frame[y+1,x+1]=c
        after_frame[y+2,x+1]=c
        c==0x01 && (partial_frame[y+2,x+1]=c)
    end
    action=Dict("id"=>2)
    function entry(ref,parent,sequence,action,frame)
        event=Dict("event_id"=>ref,"before_ref"=>parent,"sequence"=>sequence,"action"=>action,
            "completion"=>"confirmed","response_blob"=>ref * "-bytes")
        observation=T.PublicObservation("bound-questions","session",[frame],"NOT_FINISHED",0,1,action,[1,2],false)
        return (;event,observation)
    end
    before=entry("before",nothing,3,Dict("id"=>1),before_frame)
    function hypothesis(key,observations)
        fragments=[(;family=:translation,basis,value=T.anchor(basis),expected,joint_prediction=(;scope=:declared))
            for (basis,expected) in observations]
        models=[T.EffectModel(:translation,T.shape_template(basis),nothing,collect(expected),T.ColorCell[],false)
            for (basis,expected) in observations]
        rule=T.JointMechanism(key,2,models,["before"],"before",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        return (;key,rule,fragments,expected=T.plan_channels(fragments),scope=:bound,relations=["move"],reads=["before"])
    end
    correct=hypothesis("first",[(a,(0,1))])
    rival=hypothesis("rival",[(a,(1,0))])
    extra=hypothesis("first",[(a,(0,1)),(b,(0,1))])
    purpose=(;comparison=:distinguish_concrete_effects,producers=["first","rival"])
    relation(tests)=(;action,intent=:test_concrete_effect,tests,obligation=purpose,reads=String[])
    object=(;action,goal=nothing,reason="extend_observed_object_effect",tests=[rival,correct],effect_experiment=purpose)
    scope=(before_ref="before",cutoff=3,context=T.relation_context(before.observation))
    base=(action=Dict("id"=>1),reason="coverage")
    choose(service)=T.task_arbitration(base,nothing,object,[relation([correct,rival]),relation([rival,extra])],nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=true,service,science_scope=scope)
    state=T.ServiceRound()
    union!(state.remaining,[p.question for p in choose(state).candidates if hasproperty(p,:scientific_question)])
    arb=choose(state)
    @test arb.choice.action==action && length(arb.served)==3 && length(arb.scientific_readers)==2
    contracts=T.freeze_question_contracts(arb,(;action),"before",(),nothing)
    common=only(k for k in keys(arb.scientific_readers) if count(c->c.scientific_question==k,contracts)==2)
    expanded=only(setdiff(keys(arb.scientific_readers),[common]))
    ticket=(;arb.choice,arb.round,arb.ready,arb.served,arb.blocked,arb.scientific_readers,contracts)
    function settle(frame,ref)
        after=entry(ref,"before",4,action,frame)
        effects=T.observed_effects(before,after)
        groups=T.public_components(frame)
        boundary=T.receipt_query_boundary(before.observation,after.observation)
        read(t,e=after.event)=T.read_scientific_questions(t,before,e,effects,frame;groups,boundary)
        wire=T.parse_json(T.JSON.json(T.pack_cognition(ticket)))
        resumed=T.unpack_cognition(wire)
        observed=read(resumed)
        @test observed.responses==read(ticket).responses && length(observed.measurements)==3
        @test_throws ErrorException read(ticket,merge(after.event,Dict("sequence"=>3)))
        @test_throws ErrorException read(ticket,merge(after.event,Dict("before_ref"=>"other")))
        still=deepcopy(state)
        result=T.settle_service!(still,resumed,after.event;observations=(;scientific=observed.responses))
        @test length(result.questions)==3 && length(result.scientific_responses)==2
        ids=keys(resumed.scientific_readers)
        @test T.check_receipt_contracts((),(),result,contracts,after.event;scientific_questions=ids).pending==result.after
        incomplete=merge(result,(scientific_responses=Dict(common=>result.scientific_responses[common]),))
        @test_throws ErrorException T.check_receipt_contracts((),(),incomplete,contracts,after.event;scientific_questions=ids)
        @test all(r->r.status==:resolved && r.reason==:bound_effects_distinguished,
            filter(r->r.scientific_question==common,result.questions))
        @test isempty(T.settle_service!(still,resumed,after.event).questions) && length(still.receipts)==1
        agenda=T.RelationAgenda()
        T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing;after_groups=groups,scientific=observed)
        @test length(agenda.samples)==1 && length(agenda.checked_effects)==length(observed.checked)
        return (;after,result,observed)
    end
    full=settle(after_frame,"observed")
    @test full.result.scientific_responses[expanded].status==:resolved && length(full.observed.checked)==3
    missing=settle(partial_frame,"missing")
    @test missing.result.scientific_responses[expanded].reason==:unread_bound_effect_ports && length(missing.observed.checked)==2
    @test missing.result.after==[only(c.question for c in contracts if c.scientific_question==expanded)]
    if haskey(ENV,"TD_TEST_BOUND_EFFECT_RESPONSES")
        function public_response(entry)
            obs=entry.observation
            return (;obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.available_actions,
                frame=[[collect(row) for row in eachrow(f)] for f in obs.frames])
        end
        dispatch=(question_contracts=contracts,task_arbitration=(;arb.choice,arb.candidates,arb.scientific_questions),
            public_relation_task=T.relation_task_record(arb.relation_offer))
        cases=[(;event=s.after.event,response=public_response(s.after),question_settlement=s.result) for s in (full,missing)]
        T.atomic_json(ENV["TD_TEST_BOUND_EFFECT_RESPONSES"],(;dispatch,prior=public_response(before),cases,common,expanded))
    end
end

@testset "Literal counts select a distinguishable legal command and read its original port" begin
    basis=T.ColorCell[(2,2,0x01),(3,2,0x01)]
    frame=zeros(UInt8,8,9)
    after_frame=copy(frame)
    for (x,y,c) in basis
        frame[y+1,x+1]=c
        after_frame[y+1,x+2]=c
    end
    base=(action=Dict("id"=>1),reason="ordinary")
    weak=Dict("id"=>6,"x"=>2,"y"=>2)
    strong=Dict("id"=>6,"x"=>3,"y"=>2)
    function entry(ref,previous,seq,action,pixels)
        observation=T.PublicObservation("fixture","same-session",[pixels],"NOT_FINISHED",0,1,action,[1,6],nothing)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>previous,"sequence"=>seq,"action"=>action,
            "command_ref"=>"command-"*string(seq),"completion"=>"confirmed","response_blob"=>T.content_hash(ref))
        return (;event,observation)
    end
    before=entry("before",nothing,3,Dict("id"=>0),frame)
    after=entry("after","before",4,strong,after_frame)
    scope=(before_ref="before",cutoff=3,context=T.relation_context(before.observation))
    keys=["first","second","third","fourth"]
    order=sort(keys;by=k->T.response_digest((mechanism=k,definition=k,scope=:bound,conditions=())))
    function hypothesis(key,expected)
        part=(;family=:translation,basis,value=T.anchor(basis),expected,joint_prediction=(;scope=:declared))
        model=T.EffectModel(:translation,T.shape_template(basis),nothing,collect(expected),T.ColorCell[],false)
        rule=T.JointMechanism(key,6,[model],["before"],"before",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        return (;key,rule,scope=:bound,fragments=[part],expected=T.plan_channels([part]),relations=["move"],reads=["before"])
    end
    weak_cases=hypothesis.(order,[(1,0),(1,0),(1,0),(0,1)])
    strong_cases=hypothesis.(order,[(1,0),(0,1),(0,1),(0,1)])
    purpose=(;comparison=:distinguish_concrete_effects,producers=keys,history=(0,))
    relation(action,tests)=(;action,intent=:test_concrete_effect,tests,obligation=purpose,reads=String[])
    duplicate=(action=weak,goal=nothing,reason="extend_observed_object_effect",tests=reverse(weak_cases),effect_experiment=purpose)

    path=get(ENV,"TD_TEST_FACTOR_KERNEL",nothing)
    worker=isnothing(path) ? nothing : T.ComputeWorker(Cmd([path]))
    try
        isnothing(worker) || T.declare_compute_backend!(worker,"factor fixture","atddc",["count_literals"])
        function choose(service,other;literal_worker=worker,first_cases=weak_cases,action_comparison=false)
            side=merge(duplicate,(tests=reverse(first_cases),))
            T.task_arbitration(base,nothing,side,[relation(weak,first_cases),relation(strong,other)],nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=true,service,science_scope=scope,
                literal_worker,literal_available=before.observation.available_actions,action_comparison)
        end
        first_offer=choose(T.ServiceRound(),strong_cases)
        comparison_scope=only(unique(p.comparison_scope for p in first_offer.candidates if hasproperty(p,:literal_count)))
        scopes=sort!(unique(p.comparison_scope for p in first_offer.candidates))
        function ready_service()
            state=T.ServiceRound()
            union!(state.receipts,["earlier-$i" for i in 1:(findfirst(==(comparison_scope),scopes)-1)])
            return state
        end
        service=ready_service()
        arb=choose(service,strong_cases)
        @test arb.choice.action==strong && arb.choice.separation==3
        @test choose(ready_service(),weak_cases).choice.action==weak
        evaluations=arb.literal_comparisons
        @test length(evaluations)==2 && sort([v.separation for v in values(evaluations)])==[1,3]
        @test length(Set(p.scientific_question for p in arb.candidates if p.action==weak))==1
        @test all(v->v.backend==(isnothing(worker) ? "finite_rows" : "factor_kernel"),values(evaluations))
        native_rows=choose(ready_service(),strong_cases;literal_worker=nothing)
        @test all(p[2].values==native_rows.literal_comparisons[p[1]].values for p in evaluations)
        @test native_rows.choice.action==arb.choice.action
        balanced=hypothesis.(order,[(1,0),(1,0),(0,1),(0,1)])
        modern(s)=choose(s,strong_cases;literal_worker=nothing,first_cases=balanced,action_comparison=true)
        offers=modern(T.ServiceRound()).candidates
        domains=sort!(unique(p.comparison_scope for p in offers))
        science=only(unique(p.comparison_scope for p in offers if hasproperty(p,:scientific_question)))
        scheduled=T.ServiceRound()
        union!(scheduled.receipts,["ready-$i" for i in 1:(findfirst(==(science),domains)-1)])
        joint=modern(scheduled)
        @test joint.choice.action==weak
        @test joint.action_comparison_report.unit==:conditional_exclusions
        @test [r.science.conditional for r in joint.action_comparison_report.rows]==[2,1]
        @test all(r->r.science.guaranteed==0,joint.action_comparison_report.rows)
        contracts=T.freeze_question_contracts(arb,(action=strong,),"before",(),nothing)
        @test only(contracts).literal_count==arb.choice.literal_count
        ticket=merge(arb,(;contracts))
        effects=T.observed_effects(before,after)
        boundary=T.receipt_query_boundary(before.observation,after.observation)
        result=T.read_scientific_questions(ticket,before,after.event,effects,after_frame;
            groups=T.public_components(after_frame),boundary)
        measured=only(values(result.responses))
        @test measured.status==:resolved
        @test measured.literal_count.value==(1,0)
        @test measured.literal_count.truth==(arb.choice.literal_count.value==(1,0))
        verdict=T.settle_service!(service,ticket,after.event;observations=(;scientific=result.responses))
        @test only(verdict.questions).reason==:bound_effects_distinguished

        @test length(arb.literal_routes)==length(arb.literal_comparisons)
        @test all(info->info.status==:delivered,values(arb.literal_routes))
        @test all(info->info.route.reason==:local,values(native_rows.literal_routes))
        if !isnothing(worker)
            failures=Dict{String,NamedTuple}()
            py=get(ENV,"TD_TEST_PYTHON","python3")
            shim=joinpath(@__DIR__,"../bench/v21_literal_perturbation.py")
            for mode in ("interrupt","conflict")
                broken=T.ComputeWorker(`$py $shim $path $mode`)
                try
                    T.declare_compute_backend!(broken,"test failure","atddc",["count_literals"])
                    trial=choose(T.ServiceRound(),strong_cases;literal_worker=broken,action_comparison=true)
                    @test isempty(trial.literal_comparisons)
                    @test length(trial.literal_routes)==2
                    @test trial.choice.action==base.action
                    @test trial.choice.source==:base
                    @test all(p->!p.ready && p.unit==:unscored && isnothing(p.separation) &&
                        !hasproperty(p,:literal_count), filter(p->hasproperty(p,:scientific_question),trial.candidates))
                    for item in values(trial.literal_routes)
                        @test item.status==(mode=="interrupt" ? :unavailable : :disagreement)
                        @test item.owed==:literal_counts && item.route.backend=="factor_kernel"
                        @test item.elapsed_ns>=sum(c.elapsed_ns for c in item.calls)
                        if mode=="interrupt"
                            @test isnothing(item.reference) && isnothing(item.answer)
                        else
                            @test item.reference==native_rows.literal_comparisons[item.route.request].values
                            @test item.answer!=item.reference && item.stage=="verify"
                        end
                    end
                    failures[mode]=(;trial.choice,trial.candidates,trial.scientific_questions,
                        trial.literal_comparisons,trial.literal_routes,literal_routing_version=1)
                finally
                    close(broken)
                end
            end
            haskey(ENV,"TD_TEST_LITERAL_FAILURE") && T.atomic_json(ENV["TD_TEST_LITERAL_FAILURE"],failures)
        end
        if haskey(ENV,"TD_TEST_LITERAL_DESIGN")
            raw(e)=(;e.observation.game_id,e.observation.guid,e.observation.state,e.observation.levels_completed,
                e.observation.available_actions,full_reset=false,action_input=e.observation.action,
                frame=[[collect(row) for row in eachrow(f)] for f in e.observation.frames])
            task_arbitration=(;arb.choice,arb.candidates,arb.scientific_questions,arb.literal_comparisons,
                arb.literal_routes,literal_routing_version=1,arb.ready,arb.served,arb.blocked,arb.round,arb.service_index,arb.history_continuations,arb.history_starts)
            dispatch=(;task_arbitration,question_contracts=contracts)
            T.atomic_json(ENV["TD_TEST_LITERAL_DESIGN"],(;dispatch,event=after.event,
                before=raw(before),response=raw(after),settled=verdict))
        end
    finally
        isnothing(worker) || close(worker)
    end
end

@testset "Scoped spatial and public goal control validate before adoption and withdraw locally" begin
    action=Dict("id"=>2)
    function frame(x, color=2)
        pixels=zeros(UInt8,6,6)
        pixels[2,x+1]=0x01
        pixels[5,5]=color
        return pixels
    end
    function entry(ref,previous,sequence,action,pixels;level=0)
        event=Dict("event_id"=>ref,"before_ref"=>previous,"sequence"=>sequence,"action"=>action,
            "completion"=>"confirmed","response_blob"=>ref * "-raw")
        observation=T.PublicObservation("scoped-control","session",[pixels],"NOT_FINISHED",level,2,action,[1,2],false)
        return (;event,observation)
    end
    baseline=Dict("id"=>1)
    training=entry("training-start",nothing,1,baseline,frame(1))
    witness=entry("training-move","training-start",2,action,frame(2))
    before=entry("pre-validation","training-move",3,baseline,frame(1))
    first=entry("held-out","pre-validation",4,action,frame(2,4))
    later=entry("pre-adoption","held-out",5,baseline,frame(1))
    adopted=entry("adoption","pre-adoption",6,action,frame(2,4))
    again=entry("pre-refutation","adoption",7,baseline,frame(1))
    failed=entry("refutation","pre-refutation",8,action,frame(3,4))
    unattended=entry("unread","pre-refutation",8,action,zeros(UInt8,6,6))
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x01)]
    append!(spatial.role_reads,["training-start","training-move"])
    field=T.VisualField(T.Window(4,4,1,1),0x00,1)
    proposal=(id=2,reason="experiment_on_unknown_visual_effect",reads=copy(spatial.role_reads),role=(1,1),
        destination=(2,1),frontier=(2,1),expected=T.VisualValue(1,1,0x0000000000000001,0x04),effect_gain=1)
    index=T.DependencyIndex()
    candidate(e)=T.spatial_control_use(index,spatial,proposal,field,e.observation)
    function dispatch(e,use;offer=nothing,relation_task=nothing)
        put=(;action,reason=isnothing(offer) ? proposal.reason : offer.item.reason)
        base=(action=baseline,reason="coverage")
        service=T.ServiceRound()
        function choose()
            return T.task_arbitration(base,isnothing(offer) ? proposal : nothing,nothing,nothing,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,service,
                goal_offers=isnothing(offer) ? () : (merge(offer,(control_use=use,)),),
                spatial_use=isnothing(offer) ? use : nothing,qualify_control_uses=true)
        end
        initial=choose()
        pending=only(p.question for p in initial.candidates if hasproperty(p,:control_use))
        push!(service.remaining,pending)
        arbitration=choose()
        @test arbitration.choice.action==action
        frozen=T.freeze_control_use(arbitration.control_use,arbitration.choice,put,e.event["event_id"],e.event["sequence"],relation_task)
        contracts=T.freeze_question_contracts(arbitration,put,e.event["event_id"],(),relation_task;control_use=frozen)
        return (;arbitration,contracts,use=frozen)
    end
    function settle(e,next,t;groups=Dict(),owner=index,endpoints=())
        changes=NamedTuple[]
        sources=merge(Dict(r=>r for r in [t.use.training;next.event["event_id"]]),groups)
        response=T.settle_control_use!(owner,t.use,e.observation,next.observation,next.event,e.event["sequence"],sources;
            learning_changes=changes,endpoints)
        @test T.settle_service!(T.ServiceRound(),merge(t.arbitration,(;t.contracts)),next.event;
            observations=(;control_answer=response)).questions[1].reason==Symbol("control_use_",response.status)
        quality=Dict("control_qualification"=>response)
        control=T.confirmed_control_outputs(quality,(),t.arbitration.choice,())
        return (;response,changes,control)
    end
    validation=dispatch(before,candidate(before))
    @test !validation.arbitration.choice.control && validation.arbitration.choice.control_use.mode==:validate
    same_group=settle(before,first,validation;groups=Dict("held-out"=>"training-move"),owner=deepcopy(index))
    @test !same_group.response.source_outside && isnothing(same_group.response.admitted)
    denied=deepcopy(index)
    wrong=entry("first-refutation","pre-validation",4,action,frame(3,4))
    @test !isnothing(settle(before,wrong,validation;owner=denied).response.rejection)
    @test isnothing(settle(before,first,validation;owner=denied).response.admitted)
    qualified=settle(before,first,validation)
    grant=qualified.response.admitted
    @test grant.event=="held-out" && isempty(qualified.control) && length(qualified.changes)==1
    @test index.owners[grant.scope].origin.grant==grant
    index=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    execution=dispatch(later,candidate(later))
    @test execution.arbitration.choice.control && execution.use.grant==grant
    result=settle(later,adopted,execution)
    @test result.control==[grant.scope] && isempty(result.changes)
    repeat=dispatch(again,candidate(again))
    @test settle(again,unattended,repeat).response.status==:unread
    @test T.active_control_grant(index,grant.scope)==grant
    alternative=T.spatial_control_use(index,spatial,merge(proposal,(expected=nothing,)),field,again.observation)
    alternate_dispatch=dispatch(again,alternative)
    alternate=settle(again,entry("alternative","pre-refutation",8,action,frame(2)),alternate_dispatch).response.admitted
    counterexample=settle(again,failed,repeat)
    @test counterexample.response.withdrawal.grant==grant.id && isempty(counterexample.control)
    @test isnothing(T.active_control_grant(index,grant.scope))
    @test T.active_control_grant(index,alternate.scope)==alternate
    @test !dispatch(again,candidate(again)).arbitration.choice.control
    # The alternative grant was acquired at sequence 8. Revisit the same
    # public context later, without giving the sequence-7 command hindsight.
    revisited=entry("pre-reuse","alternative",9,baseline,frame(1))
    retained=T.spatial_control_use(index,spatial,merge(proposal,(expected=nothing,)),field,revisited.observation)
    @test_throws ErrorException dispatch(again,retained)
    @test dispatch(revisited,retained).arbitration.choice.control

    goal=Dict("relation"=>"public_advancement","definition"=>"advance","goal_action"=>action,
        "preparation"=>(kind=:role_output,role=T.ColorCell[(1,1,0x01)]))
    note=Dict("goal"=>goal,"operation"=>"apply_public_goal_producer","status"=>"ready","event_reads"=>["training-move"])
    offer=(;item=(;action,reason=note["operation"]),note,cursor=nothing)
    goal_use(e)=T.goal_control_use(index,offer,e.observation)
    goal_check=dispatch(before,goal_use(before);offer)
    @test !goal_check.arbitration.choice.control
    advanced=entry("progress","pre-validation",4,action,frame(2);level=1)
    learned=settle(before,advanced,goal_check)
    @test !isnothing(learned.response.admitted) && learned.response.result.advanced && isempty(learned.control)
    goal_adoption=dispatch(later,goal_use(later);offer)
    progressed=entry("adopt-progress","pre-adoption",6,action,frame(2);level=1)
    @test settle(later,progressed,goal_adoption).control==[learned.response.scope]

    ports=[("pixel",1,1,0,1),("pixel",2,1,1,1)]
    target=merge(goal,Dict("definition"=>"prepare","goal_action"=>baseline,
        "preparation"=>(kind=:role_output,role=T.ColorCell[(2,1,0x01)])))
    endpoint=(;key="placement",version="v1",signature="placement-input",expected=(destination=(2,1),),required_ports=ports)
    endpoint_note=Dict("goal"=>target,"operation"=>"regress_public_endpoint","status"=>"experimental",
        "event_reads"=>["training-move"],"endpoint_queries"=>[endpoint])
    endpoint_offer=(;item=(;action,reason=endpoint_note["operation"]),note=endpoint_note,cursor=nothing)
    endpoint_use=T.goal_control_use(index,endpoint_offer,before.observation)
    witnesses=[(;query_ref="pixel-$i",operand,window=:final,before_ref="pre-validation") for (i,operand) in enumerate(ports)]
    task=(;transitions=[merge(endpoint,(query_refs=witnesses,))],)
    precondition=dispatch(before,endpoint_use;offer=endpoint_offer,relation_task=task)
    rows=[(;q.query_ref,event=first.event["event_id"],status=:established,agreement=:established,
        observable=true,independent=true) for q in witnesses]
    incomplete=settle(before,first,precondition;endpoints=[(;queries=rows[1:1])])
    @test incomplete.response.result.preparation==T.proven && incomplete.response.status==:unread
    @test isnothing(incomplete.response.admitted)
    complete=settle(before,first,precondition;endpoints=[(;queries=rows)])
    @test length(complete.response.ports)==2 && !isnothing(complete.response.admitted) && isempty(complete.control)
    later_witnesses=[merge(q,(before_ref=later.event["event_id"],)) for q in witnesses]
    later_task=(;transitions=[merge(endpoint,(query_refs=later_witnesses,))],)
    later_use=T.goal_control_use(index,endpoint_offer,later.observation)
    later_preparation=dispatch(later,later_use;offer=endpoint_offer,relation_task=later_task)
    @test later_preparation.arbitration.choice.control
    @test isempty(T.adopted_control_proofs(later_preparation.arbitration.choice,endpoint_offer.item,
        later.event["event_id"],endpoint_note,later_task))
    stale=settle(later,adopted,later_preparation;endpoints=[(;queries=rows)])
    @test stale.response.status==:unread && isempty(stale.control)
    latest=[merge(r,(event=adopted.event["event_id"],)) for r in rows]
    actual=settle(later,adopted,later_preparation;endpoints=[(;queries=latest)])
    @test Set(actual.control)==Set([later_use.scope,"pixel-1","pixel-2"])

    if haskey(ENV,"TD_TEST_CONTROL_QUALIFICATION")
        function raw(e)
            o=e.observation
            return (;o.guid,o.game_id,o.state,o.levels_completed,o.available_actions,frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
        end
        function packet(e,d,t,r;policy=nothing)
            check=(;control_qualification=r.response,effect_query_checks=())
            read=sort!(unique([e.event["event_id"];t.use.training;isnothing(t.use.grant) ? [] : [t.use.grant.event]]))
            prediction=(event_reads=read,predicted_values=Dict("question-"*c.question=>c for c in t.contracts))
            decision=(task_arbitration=(;t.arbitration.choice),question_contracts=t.contracts,
                spatial_experiment=isnothing(policy) ? proposal : nothing,policy)
            return (;event=d.event,prior=raw(e),response=raw(d),check,decision,prediction)
        end
        entries=[(;e.event,response=raw(e)) for e in (training,witness,before,first,later,adopted,again,failed,advanced,progressed)]
        packets=[packet(before,first,validation,qualified),packet(later,adopted,execution,result),
            packet(again,failed,repeat,counterexample),packet(before,advanced,goal_check,learned;policy=note),
            packet(later,progressed,goal_adoption,settle(later,progressed,goal_adoption);policy=note)]
        T.atomic_json(ENV["TD_TEST_CONTROL_QUALIFICATION"],(;entries,packets))
    end
end

@testset "A public counterexample affects the next scoped control choice" begin
    command(id)=Dict("id"=>id)
    entries=NamedTuple[]
    packets=NamedTuple[]
    function enter(ref,id,x;level=0,color=2)
        pixels=zeros(UInt8,6,6)
        pixels[2,x+1]=0x01
        pixels[5,5]=color
        action=command(id)
        observation=T.PublicObservation("scoped-choice","one-session",[pixels],
            "NOT_FINISHED",level,2,action,[1,2],false)
        raw=(;observation.game_id,observation.guid,observation.state,observation.levels_completed,
            observation.available_actions,observation.full_reset,action_input=action,
            frame=[[collect(row) for row in eachrow(pixels)]])
        before=isempty(entries) ? nothing : last(entries).event["event_id"]
        descriptor=Dict("event_id"=>ref,"command_ref"=>"command-"*ref,"before_ref"=>before,"action"=>action,
            "sequence"=>length(entries)+1,"completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(raw)))
        row=(event=descriptor,response=raw,observation=observation)
        push!(entries,row)
        return row
    end
    enter("start",0,1)
    enter("formation",2,2)
    index=T.DependencyIndex()
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x01)]
    append!(spatial.role_reads,["start","formation"])
    field=T.VisualField(T.Window(4,4,1,1),0x00,1)
    spatial_offer=(id=2,reason="experiment_on_unknown_visual_effect",reads=copy(spatial.role_reads),
        role=(1,1),destination=(2,1),frontier=(2,1),expected=T.VisualValue(1,1,0x0000000000000001,0x04))
    goal=Dict("relation"=>"public_advancement","definition"=>"advance","goal_action"=>command(2),
        "preparation"=>(kind=:role_output,role=T.ColorCell[(1,1,0x01)]))
    note=Dict("goal"=>goal,"operation"=>"apply_public_goal_producer","status"=>"ready","event_reads"=>["formation"])

    function intervene(ref,which,x;show_spatial=which==:spatial,show_goal=which==:public_goal,level=0,color=4)
        prior=last(entries)
        obs=prior.observation
        service=T.ServiceRound()
        spatial_use=show_spatial ? T.spatial_control_use(index,spatial,spatial_offer,field,obs) : nothing
        item=(action=command(2),reason=note["operation"])
        offer=(;item,note,cursor=nothing)
        goal_use=show_goal ? T.goal_control_use(index,offer,obs) : nothing
        baseline=(action=command(1),reason="uncovered")
        function choose()
            T.task_arbitration(baseline,show_spatial ? spatial_offer : nothing,nothing,nothing,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,service,
                goal_offers=show_goal ? (merge(offer,(control_use=goal_use,)),) : (),
                qualify_control_uses=true,spatial_use,control_index=index)
        end
        available=choose().candidates
        refuted=[p.question for p in available if hasproperty(p,:control_refutation)]
        selected=only(p for p in available if p.source==which && p.ready)
        union!(service.remaining,[selected.question;refuted])
        for q in refuted
            service.pending[q]=(;source=:spatial,reason=:needs_observation)
            service.blocked[q]=(;reason=:preconditions_unavailable)
        end
        arbitration=choose()
        @test arbitration.choice==selected
        actual=merge(item,(reason=selected.reason,))
        use=T.freeze_control_use(arbitration.control_use,selected,actual,prior.event["event_id"],
            prior.event["sequence"],nothing)
        contracts=T.freeze_question_contracts(arbitration,actual,prior.event["event_id"],(),nothing;control_use=use)
        after=enter(ref,2,x;level,color)
        groups=Dict(r=>"source-$r" for r in [use.training;ref])
        measured=T.settle_control_use!(index,use,obs,after.observation,after.event,prior.event["sequence"],groups)
        settlement=T.settle_service!(service,merge(arbitration,(;contracts)),after.event;
            observations=(;control_answer=measured))
        coverage=(;domain=(available=obs.available_actions,level=obs.levels_completed,parameter_count=2),
            intervention=ref,before=prior.event["event_id"],action=command(2),
            ordered_frames=[(ordinal=0,blob=after.event["response_blob"],shape=[6,6])],
            unexplained_pixels=0,role_alternatives=[],queries=[])
        check=(action=command(2),control_qualification=measured,effect_query_checks=(),question_settlement=settlement,
            coverage,evidence=(;alternatives=[],residual=[]))
        prediction=(event_reads=sort!(union([prior.event["event_id"]],use.training,arbitration.control_rank_reads)),
            predicted_values=Dict("question-"*c.question=>c for c in contracts))
        decision=(task_arbitration=(;arbitration.choice,arbitration.candidates,arbitration.round,arbitration.ready,
            arbitration.served,arbitration.blocked,arbitration.retired_controls,arbitration.ranking_ready,arbitration.service_index,
            arbitration.scientific_questions),
            question_contracts=contracts,pending_before=settlement.before,
            spatial_experiment=show_spatial ? spatial_offer : nothing,
            policy=show_goal ? note : nothing)
        push!(packets,(;event=after.event,prior=prior.response,response=after.response,decision,check,prediction))
        return (;measured,arbitration,settlement,service,
            control=T.confirmed_control_outputs(Dict("control_qualification"=>measured),(),selected,()))
    end

    enter("before-first",1,1)
    first=intervene("first-grant",:spatial,2)
    @test first.measured.admitted.event=="first-grant" && isempty(first.control)
    enter("before-adoption",1,1)
    adopted=intervene("adopted",:spatial,2)
    @test adopted.measured.grant==first.measured.admitted && adopted.control==[first.measured.scope]
    enter("before-alternative-grant",1,1)
    other=intervene("alternate-grant",:public_goal,2;level=1)
    @test other.measured.admitted.event=="alternate-grant" && isempty(other.control)
    enter("reset",0,1)
    enter("before-refutation",1,1)
    bad=intervene("counterexample",:spatial,3)
    @test bad.measured.withdrawal.grant==first.measured.admitted.id && isempty(bad.control)
    index=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    enter("next-before",1,1)
    next=intervene("next-confirmed",:public_goal,2;show_spatial=true,level=1)
    retired=only(p for p in next.arbitration.candidates if hasproperty(p,:control_refutation))
    @test retired.action==next.arbitration.choice.action && retired.question!=next.arbitration.choice.question
    @test !retired.ready && !retired.control && next.arbitration.retired_controls==[retired.question]
    @test retired.control_refutation.refutation==bad.measured.withdrawal
    @test retired.question in next.settlement.before && retired.question ∉ next.settlement.after
    @test !haskey(next.service.blocked,retired.question) && retired.question ∉ next.service.remaining
    @test Set(next.arbitration.control_rank_reads)==Set(["counterexample","alternate-grant"])
    @test next.measured.grant==other.measured.admitted && next.control==[other.measured.scope]
    path=get(ENV,"TD_TEST_SCOPED_CONTROL_RANKING",nothing)
    if !isnothing(path)
        T.atomic_json(path,(;entries=[(;e.event,e.response) for e in entries],packets))
    end
end

@testset "A co-served base forecast freezes all its own ports without control credit" begin
    action=Dict("id"=>2)
    parts=[(;family=:translation,value=(x,2),expected=(0,1)) for x in (3,5)]
    qs=[(;port=i,channel=T.scope_key(part),definition="def-$i",definition_version="v1",semantic_digest="joint",
        query_ref="ref-$i",value=part.expected,holds=true,before_ref="before",action) for (i,part) in pairs(parts)]
    proofs=Dict(q.channel=>q for q in qs)
    item=(;action,reason="published_joint_effects",chosen=(;fragments=parts,proofs),forecasts=[(;claims=qs)])
    spatial=(id=2,reason="inspect_unseen_neighborhood")
    ticket=T.task_arbitration(item,spatial,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false)
    @test ticket.choice.source==:spatial && :base in ticket.sources
    adopted=T.adopted_control_proofs(ticket.choice,item,"before",nothing,nothing)
    @test isempty(adopted)
    contracts=T.freeze_question_contracts(ticket,item,"before",adopted,nothing)
    contract=only(c for c in contracts if c.source==:base)
    @test contract.queries==["ref-1","ref-2"]
    checks=Dict(q.query_ref=>(status=v,) for (q,v) in zip(qs,(:supported,:refuted)))
    @test T.question_result(contract,checks,(;))==(:resolved,:declared_action_outputs_checked)
    delete!(checks,"ref-2")
    @test T.question_result(contract,checks,(;))==(:pending,:requires_further_evidence)
    @test_throws "lost a necessary" T.freeze_question_contracts(ticket,merge(item,(forecasts=[(;claims=qs[1:1])],)),
        "before",adopted,nothing)
    @test_throws "lost a necessary" T.freeze_question_contracts(ticket,item,"other",adopted,nothing)
end

@testset "Irreducible noise and unknown predictions earn no separation" begin
    @test T.model_information([0.5,0.5],[[0.5,0.5],[0.5,0.5]]) == 0
    @test T.model_information([0.5,0.5],[[1.,0.],[0.,1.]]) ≈ log(2)
    @test_throws ArgumentError T.model_information([0.4,0.4],[[1.],[1.]])
    claim(v,h) = (;channel="effect",value=v,holds=h)
    @test T.query_disagreement([claim(1,true),claim(1,false),claim(1,nothing)]) == 1
    @test T.query_disagreement([claim(1,true),claim(1,nothing)]) == 0
end

@testset "Construction holds freeze competitors and read every response phase" begin
    action=Dict("id"=>1)
    points=[(0,0),(1,1)]
    scope=(;window="final",phase=-1,points)
    expected=[(;query_ref="q1",definition="d1",value=3),(;query_ref="q2",definition="d2",value=4)]
    claims=[merge(q,(;before_ref="before",action,guard="proven",holds=true,scope.window,scope.phase,
        operand=[(0,0,1),(1,1,3)])) for q in expected]
    probe=(;version=1,origin="original-hold",before_ref="before",action,scope,expected,binding=(;colors=[1,3]),
        source_group="source")
    question=(;question="observe",source=:effect_discrimination,subject="same-hold",
        reason="observe_construction_source",action,construction_probe=probe)
    arb=(;choice=question,candidates=[question],served=[question.question])
    item=(;action,forecasts=[(;claims)])
    contract=only(T.freeze_question_contracts(arb,item,"before",(),nothing))
    @test contract.queries==["q1","q2"] && contract.construction_probe==probe
    incomplete=merge(item,(forecasts=[(;claims=claims[1:1])],))
    @test_throws ErrorException T.freeze_question_contracts(arb,incomplete,"before",(),nothing)

    before=UInt8[1 0; 0 3]
    changed=UInt8[1 0; 0 4]
    obs(frames)=T.PublicObservation("game","session",frames,"NOT_FINISHED",0,1,action,[1],false)
    prior=(;event=Dict("event_id"=>"before","sequence"=>3),observation=obs([before]))
    event=Dict("event_id"=>"new","before_ref"=>"before","action"=>action,"sequence"=>4)
    result=(;event,observation=obs([changed,before]))
    probe_at(groups)=T.construction_probe_answer(probe,prior,result,T.receipt_pattern(prior,result),item.forecasts,groups)
    @test !probe_at(Dict()).independent
    @test !probe_at(Dict("new"=>"source")).independent
    reading=probe_at(Dict("new"=>"new-group"))
    @test reading.status==:changed && reading.independent && reading.phases==[0,1]
    @test reading.reads==["101b6df5304ea1859544218e7cef4dfb421b0c9957dab738f840b1da934fa4cc",
        "57d38e1db350d677891defd4c55c595531d583d18f4194834705832a3683b61d"]
end

@testset "An independent construction counterexample retains its original sources" begin
    knowledge=T.OnlineKnowledge()
    training=[(;event="train",before="old",response="old-blob",cutoff=2,group="training")]
    published=(;definition="published",proof="certificate")
    origin=(;kind=:construction_residual,key="original",source_set="source-set",receipts=training,
        publications=[published],status=:awaiting_independent_receipt,uses=NamedTuple[])
    T.register_consumer!(knowledge.dependencies,"original-conflict",origin;reads=["published"])
    action=Dict("id"=>1)
    event=Dict("event_id"=>"later","before_ref"=>"outside","response_blob"=>"new-blob","action"=>action,"sequence"=>4)
    claim=(;query_ref="bound-query",before_ref="outside",action,definition_version="published-version",
        output_reads=[(;definition="published")],qualification_origin=(;question="original",evidence="certificate"),
        reads=["train"],holds=true,guard="proven")
    checks=[(;query_ref=claim.query_ref,status=:refuted)]
    decision=Dict("adopted_proofs"=>NamedTuple[])
    settle()=T.settle_construction_consumers!(knowledge,[(;claims=[claim])],checks,event,"new",decision,();
        groups=Dict("train"=>"training","later"=>"new"))
    for groups in (Dict("later"=>"new"),Dict("later"=>"wrong","train"=>"training"),
                   Dict("later"=>"new","train"=>"renamed"))
        probe=deepcopy(knowledge)
        row=only(T.settle_construction_consumers!(probe,[(;claims=[claim])],checks,event,"new",decision,();groups))
        @test !row.independent && probe.dependencies.owners["original-conflict"].origin.status==:awaiting_independent_receipt
    end
    use=only(settle())
    @test use.independent && use.purpose==:prediction && use.status==:refuted
    registered=knowledge.dependencies.owners["original-conflict"].origin
    @test registered.status==:externally_limited && registered.receipts==training
    @test isempty(settle()) && registered.uses==[use]
end

@testset "A qualified preparation explains one complete pigment condition" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        action=Dict("id"=>1)
        origin=Dict("event_id"=>"before","command_ref"=>"c000000003")
        event=Dict("event_id"=>"prep","before_ref"=>"before","command_ref"=>"c000000004","action"=>action)
        response=(;game_id="game",guid="episode",frame=[[[1,0],[0,0]]],state="NOT_FINISHED",
            levels_completed=0,win_levels=1,available_actions=[1,2],action_input=(;id=1))
        blob=T.write_blob(store,T.JSON.json(Vector{UInt8},response))
        before_command=(;kind="action",path="/api/cmd/ACTION1",expected_game_id="game",expected_guid="episode",
            http_status=200,response_blob=blob)
        T.atomic_json(T.store_path(store,"commands","c000000003.json"),before_command)
        T.atomic_json(T.store_path(store,"events","before.json"),origin)
        port=(;query="color-query",status="supported")
        used=(;event="prep",participation="dispatch",status="supported",grant="prior-grant",
            source_outside=true,scope="scope",ports=[port])
        claim=(;action,before_ref="before",window="final",definition_version="color-version",query_ref=port.query,
            channel="pigment-0-0",operand=[[0,0,1]],value=2,reads=["training"])
        T.atomic_json(T.store_path(store,"checks","c000000004.json"),(;control_qualifications=[used]))
        T.atomic_json(T.store_path(store,"decisions","c000000004.json"),(;effect_declarations=[claim],
            adopted_proofs=[(;kind="effect",query_ref=port.query)]))
        obs(frames)=T.PublicObservation("game","episode",frames,"NOT_FINISHED",0,1,action,[1,2],false)
        final=UInt8[2 0; 0 0]
        accepted=T.certified_condition_change(store,(;event,observation=obs([final])))
        @test accepted.proof.query==port.query && accepted.proof.reads==["before","prep","training"]
        other=UInt8[2 4; 0 0]
        @test isnothing(T.certified_condition_change(store,(;event,observation=obs([other,final]))))
    end
end

@testset "Control uses settle by frozen scope and replay the same change once" begin
    before=zeros(UInt8,5,5)
    before[2,2]=0x01
    after=copy(before)
    after[2,2]=0x00
    after[2,3]=0x01
    action=Dict("id"=>2)
    obs(pixels,a)=T.PublicObservation("test","session",[pixels],"NOT_FINISHED",0,1,a,[1,2],false)
    prior,result=obs(before,Dict("id"=>1)),obs(after,action)
    event=Dict("event_id"=>"event","before_ref"=>"before","response_blob"=>"response",
        "sequence"=>4,"completion"=>"confirmed","action"=>action)
    role=T.ColorCell[(0,0,0x01)]
    binding=T.spatial_binding(before,role,())
    @test binding isa NamedTuple
    target=(;binding,role,orientations=(),destination=(2,1),orientation=nothing,signal=nothing)
    control=(owner=:spatial,context=T.control_use_context(prior),action,target,ports=())
    contrary=merge(control,(target=merge(target,(destination=(3,1),)),))
    index=T.DependencyIndex()
    start(d,q,p)=merge(T.proposed_control_use(index,d,["training","witness"]),
        (question=q,participation=p,before_ref="before",cutoff=3,ports=NamedTuple[]))
    primary=start(control,"main",:dispatch)
    alias_use=merge(start(control,"also",:accompanying_validation),(training=["independent","witness"],))
    other=start(contrary,"other",:accompanying_validation)
    changes=NamedTuple[]
    groups=Dict(r=>"source-$r" for r in ("event","training","witness","independent"))
    blocked=T.settle_control_uses!(deepcopy(index),[alias_use,primary],prior,result,event,3,
        merge(groups,Dict("independent"=>"source-event"));learning_changes=NamedTuple[])
    @test !blocked["main"].source_outside && isnothing(blocked["main"].admitted)
    first=T.settle_control_uses!(index,[other,alias_use,primary],prior,result,event,3,groups;learning_changes=changes)
    @test first["main"].status==first["also"].status==:supported
    @test first["other"].status==:refuted
    @test first["main"].aliases==["also","main"]
    @test first["main"].qualification_change_ref==first["also"].qualification_change_ref
    @test !isnothing(first["main"].admitted) && isnothing(first["also"].admitted)
    @test !isnothing(first["other"].rejection) && length(changes)==1
    @test first==T.settle_control_uses!(index,[primary,alias_use,other],prior,result,event,3,groups;learning_changes=changes)
    @test length(changes)==1
    T.track_reads!(index,"next-plan",[primary.scope])
    shared=deepcopy(index)
    @test "next-plan" in T.invalidate_dependents!(shared,["witness"])
    @test primary.scope in T.invalidate_dependents!(deepcopy(index),["event"])
    @test primary.scope in T.invalidate_dependents!(deepcopy(index),["training","independent"])
    @test primary.scope ∉ T.invalidate_dependents!(index,["training"])
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    @test T.active_control_grant(restored,primary.scope)==first["main"].admitted
    @test "next-plan" in T.invalidate_dependents!(restored,["independent"])
    @test isnothing(T.active_control_grant(restored,primary.scope))
end

@testset "Two required effect ports need one confirmed joint response" begin
    frame = zeros(UInt8,5,5)
    frame[2,2] = 0x01
    other = copy(frame)
    other[2,2] = 0x00
    other[2,3] = 0x01
    action = Dict("id"=>2)
    obs(pixels,a) = T.PublicObservation("test","session",[pixels],"NOT_FINISHED",0,1,a,[1,2],false)
    before,after = obs(frame,Dict("id"=>1)),obs(other,action)
    event = Dict("event_id"=>"response","before_ref"=>"prefix","response_blob"=>"blob",
        "sequence"=>4,"completion"=>"confirmed","action"=>action)
    role = T.ColorCell[(0,0,0x01)]
    binding = T.spatial_binding(frame,role,())
    target = (;binding,role,orientations=(),destination=(2,1),orientation=nothing,signal=nothing)
    definition = (owner=:spatial,context=T.control_use_context(before),action,target,ports=())
    ports = [(kind=:effect,query="one"),(kind=:effect,query="two")]
    use = merge(T.proposed_control_use(T.DependencyIndex(),definition,["training"]),
        (question="question",before_ref="prefix",cutoff=3,ports=ports))
    checked(query,event,joint_status;status=:supported) =
        (;query_ref=query,event,observable=true,independent=true,applicability=:applicable,status,joint_status)
    first = checked("one","response",:established)
    read(effects;strict_joint_receipt=true) =
        T.evaluate_control_use(use,before,after,event,3,Dict();effects,strict_joint_receipt)
    @test read([first,checked("two","response",:established)]).status == :supported
    @test read([first,checked("two","earlier-response",:established)]).status == :unread
    @test read([first,checked("two","response",:unresolved)]).status == :unread
    @test read([first,checked("two","response",:unresolved;status=:refuted)]).status == :refuted
    @test read([first,checked("two","response",:refuted)]).status == :refuted
    @test read([first,checked("two","response",:unresolved)];strict_joint_receipt=false).status == :supported
end

@testset "Endpoint offers freeze a numeric observable and settle its final reading" begin
    action=Dict("id"=>1)
    function observation(frame,command;intermediate=[],level=0)
        return T.PublicObservation("numeric-game","session",[intermediate;[frame]],"NOT_FINISHED",
            level,2,command,[1],false)
    end
    frame=fill(0x00,5,7)
    frame[1,1]=0x09
    frame[2,2]=0x03
    before=observation(frame,Dict("id"=>0))
    groups=T.public_components(frame)
    model=T.EffectModel(:count,[(0,0,0x03)],(0,0),[1],[(0,0,0x09)],false)
    part=T.result_model(model,frame,groups,(),action)
    images=[(;value,expression=Dict("code"=>string(value)),applicable=T.proven) for value in (1,2)]
    rule=(;id="numeric-rule",training_event="prior-source",effects=[model])
    meter_predictions=T.measurement_trials(rule,[merge(part,(;images,reads=["prior-source"]))];freeze_read=true)
    @test only(meter_predictions).binding.before==1
    item=(;action,reason="ordinary",meter_predictions)
    service=T.ServiceRound()
    context=T.relation_context(before)
    offers=T.transition_experiments(T.RelationAgenda(),before,(;ranked=[item],groups),context;service)
    @test length(offers)==1 && first(only(offers).obligation.endpoint_variable)=="reading"
    arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;endpoint=offers,
        program=false,continuing_contact=false,conditional=false,object_probes=false,service)
    contracts=T.freeze_question_contracts(arb,item,"before",(),only(offers))
    contract=only(c for c in contracts if c.source==:endpoint)
    @test contract.observation.reads==["prior-source"] && length(contract.queries)==2
    event=Dict("event_id"=>"after","before_ref"=>"before","action"=>action,"completion"=>"confirmed")
    after=copy(frame)
    after[4,5]=0x03
    response=observation(after,action;intermediate=[frame])
    checks=T.endpoint_reading_checks(contracts,before,response,"after";groups=(groups,T.public_components(after)))
    @test Set(c.agreement for c in checks)==Set([:established,:refuted])
    settled=T.settle_service!(service,merge(arb,(;contracts)),event;checks)
    answer=only(q for q in settled.questions if q.source==:endpoint)
    @test answer.status==:resolved && answer.reason==:distinguished_predictions && answer.observed_value==2

    obscured=copy(after)
    obscured[1,1]=0x00
    for unknown in (observation(obscured,action),observation(after,action;level=1))
        rows=T.endpoint_reading_checks(contracts,before,unknown,"after")
        @test all(r->!r.observable && isnothing(r.observed_value),rows)
        result=T.endpoint_question_feedback(contract.observation,Dict(r.query_ref=>r for r in rows),"after")
        @test result.status==:pending && result.reason==:endpoint_unobserved
    end
end

@testset "Future history tests read only their model's frozen output definitions" begin
    memory=T.ResponseLearning()
    root=T.response_digest(["controlled-history-prefix","origin"])
    records=Dict("scene-a"=>(width=2,receipts=true),"scene-b"=>(width=1,receipts=false))
    source=Dict("counterexample"=>"observed-row","prefix"=>root)
    memory.spectral=Dict("origin"=>"origin","prefix_root"=>root,"output_scopes"=>records,
        "output_scope_digest"=>T.response_digest(records),"training_events"=>["observed-row"],
        "validation_events"=>String[],"tests"=>[Dict("source"=>source,"steps"=>[["1:-1:-1","old"]])],
        "status"=>"unresolved","matrix"=>[Dict("prefix_id"=>root,"completely_observed_first_actions"=>String[])])
    memory.spectral_ref="history-model"
    prefix=(origin="origin",steps=NamedTuple[])
    current=Dict("scene-a"=>(width=2,receipts=true),"unread"=>(width=3,receipts=true))
    get_test(scopes)=T.frozen_future_tests(memory,prefix,nothing,"current-receipt",scopes)
    selected=only(get_test(current))
    @test selected.scopes==records
    @test selected==only(get_test(Dict("scene-a"=>current["scene-a"])))
    @test T.spectral_history_state(memory.spectral,prefix;scopes=current).obligations==["1:-1:-1"]
    changed=merge(current,Dict("scene-b"=>(width=2,receipts=true)))
    @test isempty(get_test(changed))
    @test isnothing(T.spectral_history_state(memory.spectral,prefix;scopes=changed))
    memory.history.test_sources[memory.spectral_ref]=T.history_test_source(memory.spectral)
    old=memory.spectral_ref
    independent=(origin=prefix.origin,steps=[(;input="2:-1:-1",output="known",event="fresh-prefix")])
    branch=T.response_digest([root,"2:-1:-1","known"])
    test=only(memory.spectral["tests"])
    original=merge(memory.spectral,Dict("tests"=>[merge(test,Dict("source"=>merge(source,Dict("prefix"=>branch))))]))
    memory.history.test_sources[old]=T.history_test_source(original)
    memory.spectral=merge(original,Dict("training_events"=>["observed-row","fresh-prefix"]))
    memory.spectral_ref="new-context-model"
    pending=T.frozen_future_tests(memory,independent,nothing,"future",current)
    @test only(pending).model_ref==old
    @test only(pending).source=="observed-row"
    @test isempty(T.frozen_future_tests(memory,independent,nothing,"future",changed))
    @test T.response_artifact_refs(memory).history_test_models==[old]
    @test isempty(T.frozen_future_tests(memory,merge(independent,(steps=[merge(only(independent.steps),
        (event="observed-row",))],)),nothing,"future",current))
    memory.history.future_tests[selected.id]=selected
    @test only(get_test(changed))==selected
end

@testset "A follow-up question observes the two consecutive response windows" begin
    function entry(ref,parent,id,frames;level=0)
        event=Dict("event_id"=>ref,"before_ref"=>parent,"action"=>Dict("id"=>id),"completion"=>"confirmed")
        observation=T.PublicObservation("followup","session",frames,"NOT_FINISHED",level,2,event["action"],[1,2],false)
        return (;event,observation)
    end
    start=fill(0x00,3,4)
    altered=copy(start)
    altered[2,2]=0x04
    initial=entry("initial",nothing,0,[start])
    hold=entry("hold","initial",1,[start])
    next=entry("next","hold",2,[altered,start])
    agenda=T.RelationAgenda()
    T.observe_relations!(agenda,initial,hold,T.observed_effects(initial,hold),nothing,NamedTuple[],nothing)
    item=(;action=next.event["action"],reason="ordinary",rank=(0,))
    decision=(;ranked=[item],groups=T.public_components(start))
    context=T.relation_context(hold.observation)
    offer=only(t for t in T.relation_experiments(agenda,hold.observation,decision,nothing,context) if t.intent==:test_delayed_effect)
    arb=T.task_arbitration(item,nothing,nothing,[offer],nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false)
    contracts=T.freeze_question_contracts(arb,item,"hold",(),nothing)
    query=only(c.public_query for c in contracts if c.source==:relation)
    @test query.prefix_before=="initial" && query.prefix=="hold" && query.input==Dict("id"=>1)
    function observed(followup)
        return (;initial_action=hold.event["action"],followup_action=followup.event["action"],
            initial=T.receipt_window_counts(T.receipt_pattern(initial,hold)),
            followup=T.receipt_window_counts(T.receipt_pattern(hold,followup)))
    end
    receipt_data=(;event="next",window=:final,delayed_response=observed(next))
    result=T.settle_service!(T.ServiceRound(),merge(arb,(;contracts)),next.event;observations=(;public=receipt_data))
    row=only(r for r in result.questions if r.source==:relation)
    @test row.status==:resolved && row.reason==:ordered_followup_observed
    @test row.observed.initial.changes==[0] && row.observed.followup.changes==[1,1]
    @test row.observed.followup.final_changes==0
    boundary=observed(entry("next","hold",2,[altered];level=1))
    result=T.public_relation_answer(query,merge(receipt_data,(;delayed_response=boundary)),"next")
    @test result.status==:pending && result.observed.followup.boundary==:level_boundary
    changed=merge(receipt_data,(;delayed_response=merge(receipt_data.delayed_response,(;initial_action=Dict("id"=>2)))))
    @test_throws ErrorException T.public_relation_answer(query,changed,"next")
end

@testset "A completed measured probe is shared by compatible history publications" begin
    agenda=T.RelationAgenda()
    frame=fill(0x00,3,4)
    frame[2,2]=0x05
    function receipt(ref,parent,id)
        event=Dict("event_id"=>ref,"before_ref"=>parent)
        observation=T.PublicObservation("history-probe","session",[frame],"NOT_FINISHED",0,2,
            Dict("id"=>id),[1,2,3],false)
        return (;event,observation)
    end
    rows=[receipt("root",nothing,0),receipt("one","root",1),receipt("two","one",2),receipt("three","two",3)]
    groups=T.public_components(frame)
    for (before,after) in zip(rows,rows[2:end])
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing;
            groups,after_groups=groups)
    end
    context=T.relation_context(last(rows).observation)
    live=T.recorded_history_prefix(agenda,context)
    scopes=Dict{String,NamedTuple}()
    root=T.response_digest(["controlled-history-prefix",context])
    shifted=T.response_digest([root,first(live.steps).input,first(live.steps).output])
    function probe(column,at,prefix)
        steps=[[s.input,s.output] for s in live.steps[at:at+1]]
        events=[s.event for s in live.steps[at:at+1]]
        return (;column,source=first(events),events,prefix,steps)
    end
    first_probe,other_probe=probe(0,1,root),probe(1,2,shifted)
    memory=T.ResponseLearning()
    memory.level=0
    memory.spectral_ref="new-publication"
    memory.history.test_sources[memory.spectral_ref]=(;origin=context,root,cases=(),required=(),
        probes=[first_probe,other_probe],occupied=Set(s.event for s in live.steps),
        output=Dict("output_scopes"=>scopes))
    offered()=T.history_test_candidates(memory,live,scopes;agenda,context)
    @test [p.steps for p in offered()]==[first_probe.steps,other_probe.steps]
    measured=Dict("status"=>"completed","origin"=>context,"context"=>context,"scopes"=>scopes,
        "steps"=>first_probe.steps,"probe"=>true,"model_ref"=>"original-publication","column"=>0)
    memory.history.protocols["original-protocol"]=(;record=measured)
    @test only(offered()).steps==other_probe.steps
    measured["status"]="deviated"
    @test [p.steps for p in offered()]==[first_probe.steps,other_probe.steps]
    measured["status"]="completed"
    measured["scopes"]=Dict(context=>(width=2,receipts=true))
    @test [p.steps for p in offered()]==[first_probe.steps,other_probe.steps]
end

@testset "A shared rebound question retains its confounded paired observation" begin
    start=fill(0x00,3,4)
    prepared=copy(start)
    prepared[2,2]=0x03
    late=copy(start)
    late[3,4]=0x08
    function entry(ref,parent,id,frame)
        action=Dict("id"=>id)
        event=Dict("event_id"=>ref,"before_ref"=>parent,"action"=>action,"completion"=>"confirmed")
        observation=T.PublicObservation("rebound","session",[frame],"NOT_FINISHED",0,2,action,[1,2],false)
        return (;event,observation)
    end
    entries=[entry("reset",nothing,0,start),entry("source","reset",2,start),
        entry("writer","source",1,prepared),entry("original","writer",2,start),
        entry("current","original",2,late),entry("measured","current",2,late)]
    agenda=T.RelationAgenda()
    for (before,after) in zip(entries,entries[2:end])
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
    end
    before,after=entries[end-1:end]
    action=after.event["action"]
    context=T.relation_context(before.observation)
    uncontrolled=(;observed_before="source",prepared_before="current",available_added=Int[],available_removed=Int[],
        pixel_spans=[(2,3,3,0,8)])
    reads=["source","writer","original","current"]
    obligation=(;writer=2,consumer=3,source_event="source",writer_event="writer",consumer_event="original",
        consumer_before="writer",before="current",comparison_context=context,source_context=T.relation_context(entries[2].observation),
        uncontrolled,reads,history_width=1,history_receipts=false,paired_scope=:confounded_rebinding,isolated=false)
    task=(;action,intent=:test_rebound_omission,tests=NamedTuple[],reads,obligation)
    item=(;action,reason="ordinary")
    arb=T.task_arbitration(item,nothing,nothing,[task],nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false)
    arb=merge(arb,(;choice=arb.baseline))
    contracts=T.freeze_question_contracts(arb,item,"current",(),nothing)
    response=T.rebound_response_readings(agenda,contracts,T.receipt_pattern(before,after))
    public_result=(;event="measured",window=:final,rebound_responses=response)
    settled=T.settle_service!(T.ServiceRound(),merge(arb,(;contracts)),after.event;observations=(;public=public_result))
    result=only(row for row in settled.questions if row.source==:relation)
    @test result.status==:resolved && result.reason==:rebound_windows_observed
    @test result.observed.source.final_changes==1 && result.observed.response.final_changes==0
    @test result.observed.scope==:confounded_rebinding && !result.observed.isolated
    @test isempty(agenda.uses.rebound_receipts)
end

@testset "Circuit credit uses the other ready sources on the same round" begin
    act(i) = Dict("id"=>i)
    base = (;action=act(1),reason="coverage")
    for proposed in (1,2)
        service = T.ServiceRound()
        seen = false
        for i in 1:2
            circuit = (;action=act(proposed),intent=:test_model,information=0.5,
                obligation=(;comparison_scope="structure",question_scope="observed_members"))
            a = T.task_arbitration(base,nothing,nothing,nothing,nothing;
                circuit,program=false,continuing_contact=false,conditional=false,object_probes=false,service)
            @test a.without_circuit.action == base.action
            if :circuit in a.sources
                @test a.choice.action == act(proposed)
                @test (a.without_circuit.action != a.choice.action) == (proposed != 1)
                seen = true
            end
            T.settle_service!(service,a,Dict("event_id"=>string(i),"action"=>a.choice.action,"completion"=>"confirmed"))
        end
        @test seen
    end
end

@testset "False sufficient guard abstains, total negative is scoped and independently tested" begin
    before = zeros(UInt8,8,8)
    before[4:5,3:4] .= 3
    motion = only(s for s in T.public_components(before) if first(s)[3] == 3)
    effect = T.EffectModel(:translation,T.shape_template(motion),nothing,[1,0],T.ColorCell[],false)
    rule = T.JointMechanism("test",1,[effect],String[],"e0",[T.anchor(motion)],[(0,0)],UInt8[0],nothing,nothing)
    guards = T.GuardSearch(T.MotionPredicate[T.RecentAction(2)],["e0"],["excluded"],["unobserved"],true,true,1)
    active = T.ActiveMechanism(rule,guards,["excluded"],["unobserved"])
    selected = T.evaluate_joint_rule(rule,before,[motion],[],Dict("id"=>1))
    queries = T.frozen_effect_queries(active,selected,before,[3],"s",Dict();source=nothing,transients=nothing)
    @test only(q for q in queries if q.semantics == :sufficient).holds === nothing
    @test only(q for q in queries if q.semantics == :total).holds === false
    @test all(q->q.reads==["e0","excluded"],queries)
    @test T.guard_witnesses(guards,guards.atoms)==["e0"]
    choice = (;model=rule,fragments=selected.fragments)
    effects = T.PublicEffects("e1","e0",Dict("id"=>1),1,1,T.LocalEffect[],T.Pixel[],
        String[],Dict{String,Any}(),true,1,T.MeterBinding[],String[])
    k = T.OnlineKnowledge()
    result = T.settle_effect_queries!(k,[(;choice,claims=queries)],before,effects,[motion])
    @test Set(row.status for row in result) == Set([:inapplicable,:supported])
end


@testset "Suspended service and out-of-order receipt replay" begin
    state = T.ServiceRound()
    act(i) = Dict("id"=>i)
    ticket(round,ready,served,blocked,i) = (;round,ready,served,blocked,choice=(action=act(i),))
    event(id,i) = Dict("event_id"=>id,"action"=>act(i),"completion"=>"confirmed")
    first = ticket(1,["a","b","c"],["a"],String[],1)
    T.settle_service!(state,first,event("1",1))
    T.settle_service!(state,ticket(1,["b"],["b"],["c"],2),event("2",2))
    @test state.blocked["c"].resume == :producer_ready
    T.settle_service!(state,first,event("1",1))
    @test isempty(state.remaining) && haskey(state.blocked,"c")
    T.settle_service!(state,ticket(2,["c"],["c"],String[],3),event("3",3))
    @test isempty(state.blocked) && length(state.receipts)==3
end
@testset "One receipt settles distinct public relation questions" begin
    action = Dict("id"=>2)
    proposal(id,reason,obligation) = (;question=id,source=:relation,reason,
        subject=(Symbol(reason),(2,-1,-1),String[],String[],obligation),action)
    advances = proposal("advances","continue_outcome_relation",nothing)
    enables = proposal("enables","prepare_public_outcome",(action=5,))
    arbitration = (;choice=advances,served=[advances.question,enables.question],candidates=[advances,enables])
    contracts = T.freeze_question_contracts(arbitration,(;action),"before",(),nothing)
    @test length(contracts) == 2
    @test contracts[1].public_query.kind == :advancement
    @test contracts[2].public_query.action == 5
    ticket = merge(arbitration,(;round=1,ready=arbitration.served,blocked=String[],contracts))
    event = Dict("event_id"=>"after","before_ref"=>"before","action"=>action,"completion"=>"confirmed")
    receipt = (;event="after",window=:final,advanced=false,state="NOT_FINISHED",available_actions=[5])
    service = T.ServiceRound()
    result = T.settle_service!(service,ticket,event;observations=(;public=receipt))
    @test [(q.status,q.observed) for q in result.questions] == [(:resolved,false),(:resolved,true)]
    @test isempty(result.after)
    @test isempty(T.settle_service!(service,ticket,event).questions)
    absent = T.settle_service!(T.ServiceRound(),ticket,event)
    @test all(q->q.status==:pending && isnothing(q.observed),absent.questions)
end

@testset "An uncovered baseline observes the binding of its confirmed command" begin
    action=T.click_action((11,1))
    item=(;action,reason="uncovered")
    service=T.ServiceRound()
    choice=T.task_arbitration(item,nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=true,service)
    contracts=T.freeze_question_contracts(choice,item,"before",(),nothing)
    query=only(contracts).public_query
    @test query == (;kind=:visited_public_binding,window=:final,action)
    event=Dict("event_id"=>"observed","before_ref"=>"before","action"=>action,"completion"=>"confirmed")
    result=T.settle_service!(service,merge(choice,(;contracts)),event;
        observations=(;public=(;event="observed",window=:final)))
    row=only(result.questions)
    @test (row.status,row.reason,row.observed)==(:resolved,:visited_declared_public_binding,true)
    @test isempty(result.after) && length(service.receipts)==1
    @test T.public_relation_answer(query,(;event="old",window=:final),"observed").status==:pending
end

@testset "An unchanged receipt can resolve a frozen changed-context comparison" begin
    T=TddESCat
    query=(;kind=:changed_context_response,window=:ordered_receipt,prior="earlier",previous_context="before",
        context="after",appearance="bound-role",prior_confirmed_tests=0)
    comparison=(;query.prior,query.previous_context,query.context,query.appearance,
        previous_comparison=nothing,confirmed_tests=1,response_changed=false)
    receipt=(;event="measured",window=:final,context_comparison=comparison)
    measured=T.public_relation_answer(query,receipt,receipt.event)
    @test measured == (;status=:resolved,reason=:context_response_observed,observed=false)
    @test T.public_relation_answer(query,receipt,"different-receipt").status==:pending
    @test T.public_relation_answer(merge(query,(;appearance="different-role")),receipt,receipt.event).status==:pending
    @test T.public_relation_answer(merge(query,(;prior_confirmed_tests=1)),receipt,receipt.event).status==:pending
end

@testset "A waiting context query reads its matching command before the opportunity closes" begin
    action=T.click_action((9,11))
    base=(;action,reason="visit")
    other=(;action=Dict("id"=>2),intent=:probe_observed_advancement,tests=[],reads=[])
    obligation=(;prior="old",previous_context="old-scope",context="current-scope",appearance="role",
        prior_confirmed_tests=0,reads=["old","before"])
    context=(;action,intent=:distinguish_changed_context,tests=[],reads=obligation.reads,obligation)
    state=T.ServiceRound()
    choose(offers)=T.task_arbitration(base,nothing,nothing,offers,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=true,service=state)
    initial=choose([other,context])
    key(source,reason)=only(p.question for p in initial.candidates if p.source==source && p.reason==reason)
    baseline=key(:base,"visit")
    advancement=key(:relation,"probe_observed_advancement")
    changed=key(:relation,"distinguish_changed_context")
    union!(state.remaining,(baseline,advancement))
    ticket=choose([other,context])
    @test ticket.choice==choose([other]).choice
    @test ticket.shared_context_questions==(ticket.choice.action==action ? [changed] : String[])
    delete!(state.remaining,advancement)
    ticket=choose([other,context])
    @test ticket.choice.question==baseline && ticket.shared_context_questions==[changed]
    @test ticket.relation_offer===nothing
    contracts=T.freeze_question_contracts(ticket,(;action),"before",(),nothing)
    @test only(c.public_query.kind for c in contracts if c.question==changed)==:changed_context_response
    review=T.settle_service!(state,merge(ticket,(;contracts)),
        Dict("event_id"=>"observed","before_ref"=>"before","action"=>action,"completion"=>"confirmed");
        observations=(;public=(;event="observed",window=:final,context_comparison=(;obligation.prior,
            obligation.previous_context,obligation.context,obligation.appearance,confirmed_tests=1,response_changed=false))))
    @test only(q.observed for q in review.questions if q.question==changed)===false
    @test changed ∉ review.after && length(state.receipts)==1
end

@testset "A confirmed history continuation retains its legal public action" begin
    T=TddESCat
    base=(;action=Dict("id"=>1),reason="base",rank=1)
    decision=(;ranked=[base])
    step=(;ticket="frozen-test",scope="model",column=0,source="older-witness",
        prefix="prefix",window=2,before_ref="first-result",events=["first-result"],
        action="6:17:33",continuation=true)
    offers=actions->T.history_test_proposals((;next_tests=[step]),decision,actions)
    @test only(offers([1,6])).action==Dict("id"=>6,"x"=>17,"y"=>33)
    @test isempty(offers([1]))
    invalid=merge(step,(;action="6:64:33"))
    @test isempty(T.history_test_proposals((;next_tests=[invalid]),decision,[1,6]))
    state=T.ServiceRound()
    choose(tasks)=T.task_arbitration(base,nothing,nothing,tasks,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,service=state)
    initial=choose(offers([1,6]))
    history=only(p for p in initial.candidates if p.source==:relation)
    baseline=only(p for p in initial.candidates if p.source==:base)
    @test isempty(initial.history_continuations)
    push!(state.remaining,baseline.question)
    state.pending[history.question]=(;source=:relation,reason=:awaiting_next_input)
    next=choose(offers([1,6]))
    @test next.choice==history
    @test next.history_continuations==[history.question]
    @test history.question in next.ready && history.question in next.served
    unavailable=choose(offers([1]))
    @test unavailable.choice==baseline && isempty(unavailable.history_continuations)
end

@testset "A legal command serves a scoped program role without replacing its selected purpose" begin
    action=T.click_action((19,14))
    base=(;action,reason="visit")
    binding(scope) = (;item=merge(base,(reason="observe_program_binding",)),cursor=nothing,
        note=Dict("operation"=>"observe_program_binding","status"=>"experimental","goal"=>Dict("definition"=>"goal"),
            "publication"=>"publication","program"=>"definition","step"=>1,"event_reads"=>["source"],
            "command_role_query"=>(;scope)))
    offers=[binding("scene:first-role"),binding("scene:second-role")]
    service=T.ServiceRound()
    choose(offers)=T.task_arbitration(base,nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=true,service,goal_offers=offers)
    old=choose([])
    push!(service.remaining,old.choice.question)
    ticket=choose(offers)
    @test ticket.choice==old.choice && ticket.goal_offer===nothing
    @test length(ticket.program_binding_offers)==2 && length(ticket.served)==3
    contracts=T.freeze_question_contracts(ticket,base,"before",(),nothing)
    scoped=[c for c in contracts if hasproperty(c,:program_binding)]
    @test Set(c.program_binding.query.scope for c in scoped)==Set(["scene:first-role","scene:second-role"])
    first,second=scoped
    observed=(;scope="goal",before="before",event="new",action,query_status=:command_role_observed)
    review=T.settle_service!(service,merge(ticket,(;contracts)),
        Dict("event_id"=>"new","before_ref"=>"before","action"=>action,"completion"=>"confirmed");
        observations=(;goal=nothing,program_bindings=Dict(first.question=>observed,second.question=>merge(observed,(event="old",)))))
    answers=Dict(q.question=>q for q in review.questions)
    @test answers[first.question].status==:resolved && answers[first.question].reason==:command_role_observed
    @test answers[second.question].status==:pending && length(service.receipts)==1
end

@testset "Control evidence keeps its goal and program owner across a blocked round" begin
    action=Dict("id"=>2)
    base=(;action,reason="uncovered")
    part=(;family=:measurement,instance="gauge",basis=4,expected=3,reads=["calibration"])
    channel=T.scope_key(part)
    q=(;port=1,channel,definition="delta",definition_version="version",semantic_digest="meter",
        query_ref="meter-output",value=3,holds=true,before_ref="prior",action)
    choice=(;fragments=[part],proofs=Dict(channel=>q))
    item=(;action,reason="ready",chosen=choice,forecasts=[(;claims=[q])])
    goal=(;item,note=Dict("goal"=>Dict("definition"=>"goal"),"status"=>"ready","operation"=>"regress_public_goal"))
    program=(;item,forecast=nothing,note=Dict("use_scope"=>"step"),cursor=(next_step=1,))
    service=T.ServiceRound()
    decide(assess)=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
        object_probes=false,continuing_contact=false,program_offers=[program],goal_offers=[goal],service,assess_use=assess)
    blocked=decide(_->false)
    @test length(blocked.blocked)==2 && isempty(intersect(blocked.served,blocked.blocked))
    @test isnothing(blocked.program_offer) && isnothing(blocked.goal_offer)
    event=Dict("event_id"=>"read-1","before_ref"=>"prior","action"=>action,"completion"=>"confirmed")
    freeze(t)=T.freeze_question_contracts(t,item,"prior",(),nothing)
    T.settle_service!(service,merge(blocked,(contracts=freeze(blocked),)),event)
    @test all(id->only(service.blocked[id].evidence.ports).channel==channel,blocked.blocked)
    active=decide(_->(admitted=false,role=nothing,resource=(status=:refuted,)))
    @test active.blocked==blocked.blocked && isempty(intersect(active.blocked,active.served))
    contracts=freeze(active)
    @test Set([c.evidence.owner for c in contracts if hasproperty(c,:evidence)])==Set([:public_goal,:program])
    @test isnothing(active.program_offer) && isnothing(active.goal_offer) && !active.choice.control
    for c in contracts
        hasproperty(c,:evidence) || continue
        @test c.queries==["meter-output"] && c.source==:control_observation && c.evidence.original in active.blocked
        @test T.question_result(c,Dict(),(;))==(:pending,:awaiting_required_public_outputs)
        @test T.question_result(c,Dict(q.query_ref=>(status=:refuted,)),(;))==(:resolved,:required_public_outputs_observed)
    end
    next=merge(event,Dict("event_id"=>"read-2"))
    @test_throws "Frozen contracts" T.settle_service!(service,merge(active,(contracts=contracts[1:1],)),next)
    @test !("read-2" in service.receipts)
    settled=T.settle_service!(service,merge(active,(;contracts)),next;checks=[(;q.query_ref,status=:supported)])
    @test all(r->r.reason==:required_public_outputs_observed,filter(r->hasproperty(r,:evidence),settled.questions))
    @test all(r->r.receipt.event=="read-2",values(service.blocked))
    again=decide(_->(admitted=false,role=nothing,resource=(status=:refuted,)))
    @test all(p->p.source!=:control_observation,again.candidates)
    qualified=decide(_->true)
    @test isempty(qualified.blocked) && Set(blocked.blocked) ⊆ Set(qualified.ready)
end

@testset "Role evidence reads the confirmed public window and preserves a scene boundary" begin
    action=Dict("id"=>2)
    frame=zeros(UInt8,4,5)
    frame[2,3]=0x04
    part=(;family=:pigment,basis=T.ColorCell[(2,1,0x03)],expected=5)
    chosen=(;fragments=[part])
    base=(;action,reason="uncovered")
    item=(;action,chosen,reason="attempt_step",forecasts=[])
    offer=(;item,note=Dict("use_scope"=>"role"),cursor=(next_step=1,),forecast=nothing)
    role=(execution_status="incomplete",)
    a=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,program_offers=[offer],evidence_frame=frame,
        assess_use=_->(;admitted=false,role,resource=nothing))
    contract=only(c for c in T.freeze_question_contracts(a,item,"root",(),nothing) if c.source==:control_observation)
    obs(grid,level)=T.PublicObservation("game","session",[grid],"NOT_FINISHED",level,2,action,[2],false)
    final=copy(frame)
    final[2,3]=0x03
    check(level)=T.control_role_reading(contract.evidence,obs(frame,0),obs(final,level))
    @test only(check(0)).values==[3] && isnothing(only(check(1)).values)
    @test T.question_result(contract,Dict(),(;role_readings=Dict(contract.question=>check(0))))==(:resolved,:required_role_observed)
    @test T.question_result(contract,Dict(),(;role_readings=Dict(contract.question=>check(1))))==(:pending,:awaiting_required_role)
    @test a.control_blocked[contract.evidence.original].ports==contract.evidence.ports
end
