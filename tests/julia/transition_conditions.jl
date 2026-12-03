using Test, TddESCat
const T=TddESCat
const COMMAND=Dict("id"=>3)

function board(a,b;extra=0,width=16)
    frame=zeros(UInt8,12,width)
    frame[3:4,3:6].=3
    a && (frame[8,3]=4)
    b && (frame[8,8]=5)
    extra>0 && (frame[10,10]=extra)
    return frame
end

function screen(frame,action=COMMAND)
    T.PublicObservation("public","session",[frame],"NOT_FINISHED",0,3,action,[3],nothing)
end

view(frame)=T.EndpointView(frame,T.public_components(frame))
snapshot(frame,history=T.EMPTY_ENDPOINT_HISTORY)=T.transition_condition_observation(view(frame),(0,0),history)
function result(outcome)
    state=Dict(:supported=>:established,:refuted=>:refuted,:unknown=>:unresolved)[outcome]
    q=(observable=outcome!=:unknown,raw_effect=outcome==:unknown ? nothing : outcome==:supported)
    return T.condition_outcome(state,(q,))
end
function finish!(condition,work=512)
    for _ in 1:10000
        step=T.advance_transition_condition!(condition,work)
        step.complete && return
    end
    error("The finite condition proof did not finish")
end

@testset "Scoped conjunctions keep all confirmed rows and resume the same frontier" begin
    c=T.TransitionCondition()
    function record(frame,event,outcome)
        T.observe_condition!(c,snapshot(frame),result(outcome),event,("before-"*event,event),"definition","version",0)
    end
    record(board(true,true),"p1",:supported)
    record(board(true,true;extra=7),"p2",:supported)
    record(board(false,false;extra=8),"other-positive",:supported)
    record(board(true,false),"n1",:refuted)
    record(board(false,true),"n2",:refuted)
    @test !record(board(false,true),"n2",:refuted)
    @test_throws ErrorException record(board(false,true),"n2",:supported)
    step=T.advance_transition_condition!(c,1)
    @test step.visited==1 && !step.complete
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(c))))
    @test T.advance_transition_condition!(restored,2)==T.advance_transition_condition!(c,2)
    finish!(c)
    finish!(restored)
    @test restored.construction.solutions==c.construction.solutions
    a=("rectangle",(2,7,2,7),0x04)
    b=("rectangle",(7,7,7,7),0x05)
    solution=only(g for g in values(c.construction.solutions) if
        Set((p.atom,p.required) for p in g.terms)==Set([(a,true),(b,true)]))
    @test solution.support==["p1","p2"] && solution.excluded==["n1","n2"]
    @test solution.qualified
    covered=T.applicable_condition(c,snapshot(board(true,true;extra=9)))
    @test covered.truth==T.proven && covered.qualified && "p1" in covered.reads
    @test !T.applicable_condition(c,snapshot(board(true,false))).qualified
    facts=T.factored_transition_guards(c,256)
    compact=deepcopy(c)
    compact.construction=merge(compact.construction,(;solutions=Dict{String,NamedTuple}(),factored=facts.proofs))
    compact=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(compact))))
    clause_proofs=T.factored_transition_guards(c,0;clause_families=true).proofs
    implicit=deepcopy(compact)
    implicit.construction=merge(implicit.construction,(;factored=clause_proofs))
    for (left,right) in Iterators.product((true,false),(true,false))
        live=snapshot(board(left,right;extra=9))
        @test T.applicable_condition(compact,live)==T.applicable_condition(c,live)
        @test T.applicable_condition(implicit,live)==T.applicable_condition(c,live)
    end
    record(board(true,true;extra=9),"unknown",:unknown)
    compact.rows["unknown"]=c.rows["unknown"]
    implicit.rows["unknown"]=c.rows["unknown"]
    @test c.rows["unknown"].outcome.truth==:unknown && !c.rows["unknown"].outcome.observable
    heldout=T.applicable_condition(c,snapshot(board(true,true;extra=9)))
    @test T.applicable_condition(compact,snapshot(board(true,true;extra=9)))==heldout
    @test T.applicable_condition(implicit,snapshot(board(true,true;extra=9)))==heldout
    @test heldout.truth==T.proven && !heldout.qualified && heldout.guard.unresolved==["unknown"]
    record(board(true,true),"n3",:refuted)
    compact.rows["n3"]=c.rows["n3"]
    @test T.applicable_condition(compact,snapshot(board(true,true)))==T.applicable_condition(c,snapshot(board(true,true)))
    @test T.applicable_condition(c,snapshot(board(true,true)))===nothing ||
        T.applicable_condition(c,snapshot(board(true,true))).truth!=T.proven
end

@testset "A required refutation keeps its dispatched ticket through condition fitting" begin
    memory=T.TransitionMemory()
    rule=T.EdgeDisplacement(0x03,3,(2,2,0,3),1)
    candidate=T.TransitionCandidate(rule,T.TransitionCondition(),0,"producer-version",["source"],
        Dict(),Dict(),Dict(),Set(),false,Set(),false)
    memory.candidates["rule"]=candidate
    T.record_transition_condition!(memory,"rule",candidate,snapshot(board(true,true)),result(:supported),
        "p",("before-p","p");ticket="supported-ticket")
    T.record_transition_condition!(memory,"rule",candidate,snapshot(board(true,false)),result(:refuted),
        "n",("before-n","n");ticket="refuted-ticket")
    prepared=Ref(0)
    optimize=T.required_endpoint_optimizer("n",1e-12)
    fit=T.fit_revised_endpoint!(memory,"rule","n",()->(prepared[]+=1);optimize)
    @test fit.version=="refuted-ticket" && fit.refutation=="n"
    @test fit.status=="finite_scope_evaluated" && fit.negatives==["n"] && prepared[]>0
    @test hasproperty(only(fit.frontiers),:factors) && isempty(memory.condition_queue)
    @test T.applicable_condition(candidate.condition,snapshot(board(true,false))).truth==T.disproven
    called=Ref(false)
    expiration=try
        optimize(()->(called[]=true))
        nothing
    catch ex
        ex
    end
    @test expiration isa T.RequiredCognitionTimeout && !called[]
    @test expiration.event=="n" && expiration.completed_slices==1 &&
        expiration.elapsed_seconds>=expiration.limit_seconds>0
end

@testset "A confirmed support refutation has to complete its condition owner" begin
    memory=T.TransitionMemory()
    selector=T.support_selector("color")
    paint(a,b)=T.SupportTransform(a,b,[selector],("paint",0,0),false)
    rule=paint(3,6)
    joint=T.JointSupportTransform([rule,paint(4,8)])
    for (key,owner) in (("joint",joint),("support",rule))
        memory.candidates[key]=T.TransitionCandidate(owner,T.TransitionCondition(),0,"ticket-"*key,
            ["source"],Dict(),Dict(),Dict(),Set(),false,Set(),true)
    end
    keys_in_scope=["joint","support"]
    function measure(frame,changed,event)
        target=copy(frame)
        if changed
            target[frame.==3].=6
            target[frame.==4].=8
        end
        before,next=screen(frame),screen(target)
        context=T.relation_context(before)
        view_before=view(frame)
        trials=map(keys_in_scope) do key
            candidate=memory.candidates[key]
            input=T.endpoint_input(candidate.rule,view_before,(0,0))
            expected=T.endpoint_expectation(candidate.rule,input,view_before,(0,0))
            candidate_trial=(;key,candidate.version,signature=T.semantic_hash(input),expected,
                contrast=true,scope=:hypothesis,reads=["source"],clauses=nothing,transfer=nothing,
                supported_here=true,numeric_applicability=T.proven,edge=0)
            T.freeze_endpoint_trial(memory,candidate_trial,context,"before-"*event,COMMAND)
        end
        checks=T.observe_transitions!(memory,before,next,event,"before-"*event,(transitions=trials,),
            view_before.groups,view(target).groups;context).checks
        return trials,checks
    end
    measure(board(true,true;extra=9),true,"positive")
    trials,refuted=measure(board(true,true),false,"negative")
    refs=[first(r.queries).query_ref for r in refuted]
    @test length(refs)==2 && all(r->r.status==:refuted,refuted)
    for (trial,observation) in zip(trials,refuted)
        revision=observation.revision
        @test trial.domain_ref==T.semantic_hash(trial.domain_definition)==revision.withdrawn
        @test revision.parent_meaning==trial.domain_definition && revision.withdrawn_ticket==trial.version
        @test all(q->q.domain_ref==trial.domain_ref,trial.query_refs)
        @test revision.refuted_queries==[q.query_ref for q in trial.query_refs]
        @test length(revision.replacement_meaning.excluded)==1 &&
            first(only(revision.replacement_meaning.excluded))==trial.signature
    end
    choice=(;question="actual-use",source=:public_goal,control=true)
    adopted=[(;query_ref=first(refs))]
    selected=[(;question=choice.question,source=choice.source,queries=[last(refs)])]
    @test T.required_endpoint_repairs(memory,refuted,adopted,choice,selected,"negative")==keys_in_scope
    @test isempty(T.required_endpoint_repairs(memory,refuted,(),choice,(),"negative"))

    closure=T.InterventionClosure()
    state=(;intervention_closure=closure,relations=(;transitions=memory))
    event=Dict("event_id"=>"negative")
    fit=(;roots=(),control=String[],check="original",required_endpoints=keys_in_scope)
    work=(;fit,required_endpoints=keys_in_scope,source=(;learned=false),
        frozen=false,ticket=(;decision_sha256="original"))
    closure.unfinished["negative"]=work
    function remember(change)
        work=merge(work,change)
        closure.unfinished["negative"]=work
    end
    mktempdir() do path
        store=T.RunStore(path)
        @test_throws T.RequiredCognitionTimeout T.adjudicate_intervention!(store,state,event,work;
            optimize=T.required_endpoint_optimizer("negative",1e-12),remember)
        @test isempty(closure.verdicts) && only(work.completed_repairs).scope=="joint"
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        result=T.adjudicate_intervention!(store,restored,event,restored.intervention_closure.unfinished["negative"])
        @test result.necessary_complete && getproperty.(result.repairs,:scope)==keys_in_scope
        @test result.verdict=="F"
        @test all(r->r.status=="finite_scope_evaluated",result.repairs) && isempty(restored.intervention_closure.unfinished)
    end
end

@testset "A joint conflict retains separate observed negative condition evidence" begin
    memory=T.TransitionMemory()
    paint(points,color)=T.SupportTransform(3,color,
        [T.support_selector("coordinate";dx=x,dy=1) for x in points],("paint",0,0),false)
    joint=T.JointSupportTransform([paint(1:2,6),paint(2:3,8)])
    candidate=T.TransitionCandidate(joint,T.TransitionCondition(),0,"joint-ticket",
        ["source"],Dict(),Dict(),Dict(),Set(),false,Set(),true)
    key="joint"
    memory.candidates[key]=candidate
    function settle(frame,output,event)
        before,next=screen(frame),screen(output)
        views=view(frame),view(output)
        input=T.endpoint_input(joint,views[1],(0,0))
        expected=T.endpoint_expectation(joint,input,views[1],(0,0))
        context=T.relation_context(before)
        trial=(;key,candidate.version,signature=T.semantic_hash(input),expected,
            contrast=true,scope=:hypothesis,reads=["source"],clauses=nothing,transfer=nothing,
            supported_here=true,numeric_applicability=T.proven,edge=0)
        trial=T.freeze_endpoint_trial(memory,trial,context,"before-"*event,COMMAND)
        row=only(T.observe_transitions!(memory,before,next,event,"before-"*event,(transitions=[trial],),
            views[1].groups,views[2].groups;context).checks)
        return trial,row
    end
    frame=zeros(UInt8,6,6)
    frame[2,2:4].=3
    anchor=copy(frame)
    anchor[2,3]=0
    supported=copy(anchor)
    supported[2,2],supported[2,4]=6,8
    @test last(settle(anchor,supported,"anchor")).status==:established

    matched=copy(frame)
    matched[2,2],matched[2,3],matched[2,4]=6,6,8
    _,ambiguous=settle(frame,matched,"conflict-only")
    @test ambiguous.status==:inconsistent && !hasproperty(ambiguous,:revision)
    @test candidate.condition.rows["conflict-only"].outcome.truth==:unknown

    refuted=copy(matched)
    refuted[2,2]=3
    trial,observed=settle(frame,refuted,"refutation")
    @test observed.status==observed.query_status==:inconsistent
    negative=only(q for q in observed.queries if q.independent && q.agreement==:refuted)
    @test observed.revision.refuted_queries==[negative.query_ref] && observed.revision.withdrawn_ticket==trial.version
    @test candidate.condition.rows["refutation"].outcome.truth==:refuted
    chosen=(;source=:endpoint,question="selected")
    contracts=[(;chosen.source,chosen.question,queries=[negative.query_ref])]
    @test T.required_endpoint_repairs(memory,[observed],(),chosen,contracts,"refutation")==[key]
    fit=T.fit_revised_endpoint!(memory,key,"refutation",()->nothing)
    @test fit.status=="finite_scope_evaluated" && fit.refutation=="refutation"

    mktempdir() do path
        store=T.RunStore(path)
        receipt_name="confirmed.json"
        event=Dict("event_id"=>"refutation","command_ref"=>"confirmed")
        check=T.store_path(store,"checks",receipt_name)
        T.atomic_json(check,(;event="refutation",transition_checks=[observed]))
        T.atomic_json(T.store_path(store,"decisions",receipt_name),
            Dict("public_relation_task"=>Dict("transitions"=>[trial])))
        state=(;relations=(;transitions=memory))
        work=(;event="refutation",stage=:event_fit,required_endpoints=[key],failure=nothing,
            fit=(;check=T.content_hash_file(check)),ticket=(;item=(;action=COMMAND)),endpoint_fit_memory=T.isolated_endpoint_fits(memory,[key]))
        optimizer=T.isolated_endpoint_optimizer(run->run(),key)
        problem=try
            optimizer(()->error("condition computation failed"))
        catch ex
            ex
        end
        @test problem isa T.RequiredEndpointFitFailure
        failed=T.record_endpoint_fit_failure(store,state,event,work,problem)
        @test T.intervention_work_status(failed)=="F"
        @test only(failed.endpoint_failure.withdrawals).ticket==trial.version
        @test T.independent_of_endpoint_fit(failed,Dict("id"=>2))
        @test !T.independent_of_endpoint_fit(failed,COMMAND)
        @test T.independent_of_endpoint_fit(merge(failed,(;failure=nothing)),Dict("id"=>2))
        @test !T.independent_of_endpoint_fit(merge(failed,(failure=(;owner="event_fit",error="unscoped"),)),Dict("id"=>2))
        empty!(candidate.contradicted_contexts)
        unsafe=T.record_endpoint_fit_failure(store,state,event,work,problem)
        @test !T.independent_of_endpoint_fit(unsafe,Dict("id"=>2))
    end
end

@testset "Large guard families complete implicitly and recorded queues still resume" begin
    memory=T.TransitionMemory()
    rule=T.EdgeDisplacement(0x03,3,(2,2,0,3),1)
    condition=T.TransitionCondition()
    candidate=T.TransitionCandidate(rule,condition,0,"version",["source"],
        Dict(),Dict(),Dict(),Set(),false,Set(),false)
    memory.candidates["rule"]=candidate
    count=24
    frame=zeros(UInt8,1,2*count+1)
    frame[1,2:2:2*count].=3
    T.record_transition_condition!(memory,"rule",candidate,snapshot(frame),result(:supported),"p",("before-p","p"))
    for i in 1:count
        negative=copy(frame)
        negative[1,[2*i,2*mod1(i+1,count)]].=0
        event=string("n",i)
        T.record_transition_condition!(memory,"rule",candidate,snapshot(negative),result(:refuted),
            event,("before-"*event,event))
    end
    checkpoint()=nothing
    limit=1e-12
    @test T.factored_transition_guards(condition,256)===nothing
    legacy=deepcopy(memory)
    @test_throws T.RequiredCognitionTimeout T.fit_revised_endpoint!(legacy,"rule","n1",checkpoint;
        explicit_search=true,optimize=T.required_endpoint_optimizer("n1",limit))
    saved=T.pack_cognition((;memory=legacy,explicit_search=true))
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(saved)))
    wrong_path()=error("The saved explicit search attempted the factorization again")
    @test_throws T.RequiredCognitionTimeout T.fit_revised_endpoint!(restored.memory,"rule","n1",checkpoint;
        optimize=T.required_endpoint_optimizer("n1",limit),restored.explicit_search,start_explicit_search=wrong_path)
    frontier=restored.memory.candidates["rule"].condition.construction.frontiers["p"]
    @test frontier.cursor==513 && length(frontier.queue)>=frontier.cursor

    fitted=T.fit_revised_endpoint!(memory,"rule","n1",checkpoint;start_explicit_search=wrong_path)
    proof=only(fitted.frontiers)
    @test fitted.status=="finite_scope_evaluated" && proof.negatives==fitted.negatives
    @test length(proof.clauses)==count && isempty(condition.construction.frontiers)
    @test T.applicable_condition(condition,condition.rows["n1"].observation).truth==T.disproven
    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    saved_condition=recovered.candidates["rule"].condition
    @test T.applicable_condition(saved_condition,saved_condition.rows["n1"].observation).truth==T.disproven
end

@testset "A live guard reads exactly the minimal covers in its proven slice" begin
    clauses=T.minimal_guard_clauses([BitSet([1,2]),BitSet([2,3]),BitSet([1,2,3])])
    @test collect.(clauses)==[[1,2],[2,3]]
    negatives=["a","b","redundant"]
    proof=(;negatives,literals=["one","two","three"],clauses=collect.(clauses))
    live=[T.proven,T.disproven,T.proven]
    slice=T.live_guard_family(proof,negatives,i->live[i])
    @test collect.(slice.clauses)==[[1],[3]]
    live[3]=T.unknown_truth
    @test Set(T.live_guard_family(proof,negatives,i->live[i]).possibilities)==Set([T.unknown_truth,T.disproven])
    live[3]=T.disproven
    @test T.live_guard_family(proof,negatives,i->live[i]).possibilities==[T.disproven]
    @test isempty(T.live_guard_family(proof,[negatives;"new"],i->live[i]).possibilities)
    available=(BitSet(1:3),)
    original=BitSet.([[1,2],[1,3]])
    @test T.shortest_guard_cover(original,BitSet[],available,proof.literals).indices==[1]
    @test T.shortest_guard_cover(original,[BitSet([2,3])],available,proof.literals).indices==[2,3]
    @test isnothing(T.shortest_guard_cover(original,BitSet.([[1],[2]]),available,proof.literals))
    ties=[T.content_hash(T.JSON.json([literal])) for literal in proof.literals]
    @test T.shortest_guard_cover([BitSet(1:3)],BitSet[],available,proof.literals).id==minimum(ties)
    names=["换", "quoted \"value\"", "line\nbreak"]
    @test T.shortest_guard_cover(BitSet.([[1],[2],[3]]),BitSet[],available,names).id==
        T.content_hash(T.JSON.json(sort(names)))
    memo=Dict{String,Union{Nothing,NamedTuple}}()
    extra=[BitSet([2,3])]
    left=T.shared_guard_cover(original,extra,available,proof.literals,memo)
    right=T.shared_guard_cover(BitSet.([[1,2],[2,3]]),[BitSet([1,3])],available,
        proof.literals[[3,1,2]],memo)
    @test left.indices==[2,3] && right.indices==[1,3] && left.id==right.id && length(memo)==1
end

@testset "Public typed inputs keep absent roles and unavailable history unknown" begin
    f=board(true,true)
    f[5:6,12].=8
    f[6,13]=8
    h=(actions=(4,3),reads=("older","former"))
    s=snapshot(f,h)
    at,template,box=only(k for k in keys(s.objects) if first(k)==(11,4))
    member=("component_member",s.extent,template)
    appearance=("object",at,template,box)
    adjacency=("adjacent_color",at,template,box,0x00)
    zero=("color_count",s.extent,0x09,0)
    history=("public_action_suffix",(4,3))
    @test all(p->T.condition_value(p,s)==T.proven,[member,appearance,adjacency,zero,history])
    absent=snapshot(board(true,true))
    @test T.condition_value(adjacency,absent)==T.unknown_truth
    @test T.condition_term((atom=adjacency,required=false),absent)==T.unknown_truth
    @test T.condition_value(member,absent)==T.disproven
    @test T.condition_value(history,absent)==T.unknown_truth
    @test T.condition_value(zero,snapshot(board(true,true;width=15)))==T.unknown_truth
end

@testset "Observed endpoint outcomes drive the continued queue and a frozen guard" begin
    a=T.RelationAgenda()
    memory=a.transitions
    rule=T.EdgeDisplacement(0x03,3,(2,2,0,3),1)
    candidate=T.TransitionCandidate(rule,T.TransitionCondition(),0,"version",["source"],
        Dict(),Dict(),Dict(),Set(),false,Set(),false)
    memory.candidates["rule"]=candidate
    T.index_transition!(memory,(0,3,"3"),"rule")
    push!(get!(Set{T.PublicActionKey},memory.actions,0),T.action_key(COMMAND))
    function measure(frame,event,increases;prior_action=increases ? 4 : 5)
        after=copy(frame)
        increases && (after[3:4,7].=3)
        source=screen(frame,Dict("id"=>0))
        sequel=screen(after)
        context=T.relation_context(source)
        input=T.endpoint_input(rule,view(frame),(0,0))
        expected=T.endpoint_expectation(rule,input,view(frame),(0,0))
        before_ref="before-"*event
        trial=(;key="rule",version="version",signature=T.semantic_hash(input),
            expected,contrast=true,scope=:hypothesis,reads=["source"],clauses=nothing,
            transfer=nothing,supported_here=false,numeric_applicability=T.proven,edge=3)
        trial=T.freeze_endpoint_trial(memory,trial,context,before_ref,COMMAND)
        proof=(;transitions=[trial])
        history=(actions=(prior_action,),reads=("prior-"*event,))
        return T.observe_transitions!(memory,source,sequel,event,before_ref,proof,view(frame).groups,view(after).groups;context,history)
    end
    @test only(measure(board(true,true),"live-p1",true).checks).status==:established
    @test only(measure(board(true,true;extra=7),"live-p2",true).checks).status==:established
    @test only(measure(board(true,false),"live-n1",false).checks).status==:refuted
    @test only(measure(board(false,true),"live-n2",false).checks).status==:refuted
    @test "rule" in memory.condition_queue
    @test all(r->!isempty(r.queries),values(candidate.condition.rows))
    resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @test resumed.condition_queue==memory.condition_queue &&
        resumed.condition_cursor==memory.condition_cursor
    @test T.expand_condition_frontier!(resumed,12)==T.expand_condition_frontier!(memory,12)
    for n in 1:2400
        T.expand_condition_frontier!(memory,12)
        isnothing(candidate.condition.construction) && continue
        any(g->g.qualified,values(candidate.condition.construction.solutions)) && break
    end
    current=screen(board(true,true;extra=6))
    proposal=T.bind_transition_trials(a,nothing,current,COMMAND,view(last(current.frames)).groups;
        before_ref="held-out",required_endpoint=true)
    t=only(r for r in proposal.transitions if r.key=="rule")
    @test t.supported_here && t.scope==:inferred_context && t.condition_proof.qualified
    @test Set(t.condition_proof.support)==Set(["live-p1","live-p2"])
    @test Set(t.condition_proof.excluded)==Set(["live-n1","live-n2"])
    task=T.relation_task_record(proposal)
    predicted=T.relation_prediction((before_ref="held-out",),proposal,nothing,task)
    @test predicted.payload["predicted_values"]["transition-condition-rule"]==t.condition_proof

    same=board(true,true)
    @test only(measure(same,"live-n3",false).checks).status==:refuted
    finish!(candidate.condition)
    current=screen(same)
    context=T.relation_context(current)
    attempts(history)=T.transition_trials(memory,current,COMMAND,view(same),context;history)
    known=only(r for r in attempts((actions=(4,),reads=("real-predecessor",))) if r.key=="rule")
    @test known.supported_here && known.scope==:inferred_context
    @test any(t->first(t.atom)=="public_action_suffix",known.condition_proof.terms)
    @test "live-n3" in known.condition_proof.excluded
    @test !any(r->r.key=="rule",attempts((actions=(5,),reads=("real-predecessor",))))
    @test !any(r->r.key=="rule",attempts(T.EMPTY_ENDPOINT_HISTORY))
end

@testset "A refutation without an anchor survives recovery and measures a new legal binding" begin
    agenda=T.RelationAgenda()
    memory=agenda.transitions
    key="support-owner"
    rule=T.SupportTransform(3,6,[T.support_selector("color")],("paint",0,0),false)
    candidate=T.TransitionCandidate(rule,T.TransitionCondition(),0,"original-ticket",["training"],
        Dict(),Dict(),Dict(),Set(),false,Set(),false)
    memory.candidates[key]=candidate
    T.index_transition!(memory,(0,3,T.primitive_profile(3)),key)
    memory.actions[0]=Set([T.action_key(COMMAND)])
    frame=board(true,false)
    obs=screen(frame)
    original=T.bind_transition_trials(agenda,nothing,obs,COMMAND,view(frame).groups;before_ref="before-negative")
    trial=only(original.transitions)
    negative=only(T.observe_transitions!(memory,obs,obs,"negative","before-negative",original,
        view(frame).groups,view(frame).groups).checks)
    @test negative.status==:refuted && negative.revision.withdrawn_ticket==trial.version
    closure=T.InterventionClosure()
    fit=(;roots=(),control=String[],check="checked",required_endpoints=[key])
    work=(;fit,fit.required_endpoints,source=(;learned=true),frozen=false,ticket=(;decision_sha256="decision"),
        endpoint_fit_memory=T.isolated_endpoint_fits(memory,[key]))
    closure.unfinished["negative"]=work
    state=(;intervention_closure=closure,relations=(;transitions=memory))
    mktempdir() do path
        result=T.adjudicate_intervention!(T.RunStore(path),state,Dict("event_id"=>"negative"),work)
        request=only(result.repairs).next_query
        @test request==(;kind="supporting_endpoint_response",scope=key,event="negative",
            before_ref="before-negative",ticket=trial.version,window="final",phase=-1)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
        current=restored.transitions.candidates[key]
        @test current.condition.rows["negative"].support_request==request
        @test isnothing(T.bind_transition_trials(restored,nothing,obs,COMMAND,view(frame).groups))
        fresh=board(true,true)
        next_obs=screen(fresh)
        offer=T.transition_experiment(restored,next_obs,(groups=view(fresh).groups,ranked=[]),T.relation_context(next_obs))
        @test offer.intent==:test_endpoint_transform && offer.action==COMMAND
        bound=T.bind_transition_trials(restored,offer,next_obs,COMMAND,view(fresh).groups;before_ref="before-positive")
        follow=only(bound.transitions)
        @test follow.scope==:support_experiment && follow.contrast && !follow.supported_here
        @test follow.support_requests==[request] && Set(["negative","before-negative"]) ⊆ Set(bound.reads)
        @test all(p->!T.endpoint_port_qualified(follow,p),follow.query_refs)
        predicted=T.relation_prediction((before_ref="before-positive",),(action=COMMAND,),nothing,T.relation_task_record(bound))
        @test predicted.payload["predicted_values"]["endpoint-support-requests-"*key]==[request]
        target=copy(fresh)
        target[fresh.==3].=6
        again=only(T.observe_transitions!(restored.transitions,next_obs,screen(target),"positive","before-positive",
            bound,view(fresh).groups,view(target).groups).checks)
        @test again.status==:established && current.condition.rows["positive"].ticket==follow.version
        @test key in restored.transitions.condition_queue
        @test T.fit_revised_endpoint!(restored.transitions,key,"negative",()->nothing).anchors==["positive"]
        later=board(true,true;extra=9)
        @test all(t->!hasproperty(t,:support_requests),T.transition_trials(restored.transitions,screen(later),
            COMMAND,view(later),T.relation_context(screen(later))))
    end
end
