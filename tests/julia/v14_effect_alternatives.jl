using Test, TddESCat
const T = TddESCat

@testset "Independent complete effect proofs survive only as a whole" begin
    knowledge=T.OnlineKnowledge()
    action=Dict("id"=>1)
    frames=zeros(UInt8,5,7)
    frames[2,2]=0x01
    frames[2,4]=0x03
    frames[2,6]=0x01
    frames[4,2]=0x06
    result=copy(frames)
    result[2,2]=0x05
    result[2,4]=0x07
    result[2,6]=0x05
    result[4,2]=0x08
    groups=Dict("training"=>"training-group")
    rows=NamedTuple[]

    function query(version,port;kind="both",joint=true,heading=nothing,wrong_binding=false,
                   dependency=version*"-parent")
        x,y,color,target=((1,1,1,5),(3,1,3,7),(5,1,1,5))[port]
        if !isnothing(heading)
            x,y,color,target=1,3,6,9
        end
        channel=T.effect_channel(:pigment,(x,y))
        wrong_binding && (x=5)
        key=version*"-"*string(port)*"-"*kind
        head=isnothing(heading) ? (definition=key*"-output",scope=key*"-input") : heading
        ancestor=(definition=dependency,scope="scene-role")
        reads=isnothing(heading) ? [head,ancestor] : [head]
        composition=(version=2,definitions=(version*"-left",version*"-right"),widths=[1,1])
        expression=(kind="typed_before_rows",joint_output=joint ? composition : nothing)
        return (definition=key,definition_version=version,semantic_digest=key,predicate="visible-role",
            qualification=key*"-scope",action,context="scene",
            channel,operand=[(x,y,color)],port,window=:final,phase=-1,
            value=target,holds=true,semantics=:sufficient,guard="proven",expression,output_reads=reads,
            open_owner=version,output_revalidation=(),reads=["training"],qualification_origin=(read_count=1,))
    end

    offered(version;kwargs...)=[query(version,port;kwargs...) for port in 1:2]
    base,other=offered("base"),offered("other")
    clone=offered("clone";dependency="base-parent")
    split,partial=offered("split"),offered("partial")
    wrong=[query("wrong",1;wrong_binding=true),query("wrong",2)]

    function step(event_id, proposed;used=nothing,observe=result,consumer=:base,preserve_joint_ports=false,
                  include_planned_control=false)
        before="before-"*event_id
        sequence=length(rows)+2
        event=Dict("event_id"=>event_id,"before_ref"=>before,"sequence"=>sequence,"action"=>action)
        declarations=[merge(q,(;before_ref=before,query_ref=event_id*"-"*q.definition)) for q in proposed]
        use=map(filter(q->q.definition_version==used,declarations)) do q
            support=T.effect_control_support(get(knowledge.query_feedback,(q.definition,q.qualification),nothing))
            selected=(kind=:effect,q.query_ref,question="base-use",consumer)
            isnothing(support) ? selected : merge(selected,(control_validation=support,))
        end
        choice=(;action,source=consumer,question="base-use",control=!isempty(use))
        if include_planned_control && !isempty(use)
            chosen_queries=filter(q->q.definition_version==used,declarations)
            fragments=[(family=:pigment,basis=q.operand,expected=q.value) for q in chosen_queries]
            proofs=Dict(q.channel=>merge(q,(control_validation=p.control_validation,)) for (q,p) in zip(chosen_queries,use))
            baseline=(;action,chosen=nothing,reason="uncovered")
            goal=Dict("goal"=>Dict("definition"=>"typed-goal"),"operation"=>"regress_public_goal","status"=>"ready")
            service=T.ServiceRound()
            item,offers,identity=if consumer==:program
                item=(;action,chosen=(;fragments,proofs),reason="revalidated_learned_program")
                offer=(;item,note=Dict("use_scope"=>"typed-program"),cursor=(next_step=2,),forecast=nothing)
                item,(program_offers=[offer],),("typed-program",nothing)
            else
                item=(;action,chosen=(;fragments,proofs),reason=goal["operation"])
                item,(goal_offers=[(;item,note=goal)],),(goal["goal"]["definition"],goal["operation"],T.action_key(action))
            end
            push!(service.remaining,T.service_question_key(consumer,identity))
            arbitration=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;
                program=false,conditional=false,continuing_contact=false,object_probes=false,service,offers...)
            choice=arbitration.choice
            @test choice.source==consumer && choice.control
            use=T.adopted_control_proofs(choice,item,before,consumer==:public_goal ? goal : nothing,nothing)
        end
        frozen_bases=T.frozen_effect_alternatives(use,declarations,knowledge.query_feedback,groups;
            preserve_joint_ports,include_planned_control)
        primary=T.frozen_effect_primary(use,declarations)
        decision=(;effect_declarations=declarations,adopted_proofs=use,question_contracts=(),
            effect_control_alternatives=frozen_bases)
        isnothing(primary) || (decision=merge(decision,(effect_control_primary=primary,)))
        checks=map(declarations) do q
            x,y,_=only(q.operand)
            raw_value=Int(observe[y+1,x+1])
            raw_effect=raw_value==q.value
            status=raw_effect ? :supported : :refuted
            head=first(q.output_reads)
            typed_observation=(interface=head.definition,q.operand,value=raw_value,model=q.open_owner,
                q.port,query=q.query_ref,status)
            return (;q.query_ref,q.definition,q.qualification,q.channel,q.context,q.phase,q.window,status,
                event=event_id,observable=true,raw_value,raw_effect,typed_observation,independent=!T.joint_effect_proof(q),
                joint_status=:established)
        end
        updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
        for (q,c) in zip(declarations,checks)
            head=first(q.output_reads)
            c.status==:refuted && T.record_typed_output_refutation!(
                knowledge.query_feedback,head,event_id,q.query_ref,sequence;
                dependencies=knowledge.dependencies,updates)
            key=(q.definition,q.qualification)
            previous=get(knowledge.query_feedback,key,nothing)
            validation=c.status==:supported ? (event=event_id,query=q.query_ref,sequence,group=event_id) : nothing
            feedback=(;c.status,event=event_id,sequence,control_validation=validation,joint=T.joint_effect_proof(q))
            T.effect_feedback_changed!(updates,knowledge.dependencies,key,previous,feedback)
            knowledge.query_feedback[key]=feedback
        end
        digest=T.content_hash(T.JSON.json(Vector{UInt8},decision))
        record=Dict(string(k)=>v for (k,v) in pairs(decision))
        readback=T.receipt_dispatch_inputs(record,digest,before,nothing,choice)
        forecasts=[(;choice=nothing,qualification="fixture",claims=declarations)]
        compact=T.receipt_action_item((;action,chosen=nothing,reason="published_joint_effects",forecasts))
        receipt_claims=only(compact.forecasts).claims
        reads=T.receipt_effect_reads(receipt_claims,checks,use,(),event;
            alternatives=readback.decision_record["effect_control_alternatives"],
            primary=get(readback.decision_record,"effect_control_primary",nothing))
        impacts=T.apply_effect_read_impacts!(knowledge,updates,event;receipt_reads=reads)
        wire(f)=[collect(row) for row in eachrow(f)]
        check=(effect_query_checks=checks,effect_read_impacts=impacts)
        push!(rows,(;event,decision,check,reads,before=wire(frames),following=wire(observe)))
        groups[event_id]=event_id
        return (;decision,reads,impacts)
    end

    step("base-witness",base)
    step("clone-witness",clone)
    step("other-witness",other)
    isolated=[query("one-port",1;joint=false)]
    step("one-port-witness",isolated)
    step("split-left",[first(split),query("split",2;kind="another-input")])
    step("split-right",[query("split",1;kind="another-input"),last(split)])
    step("partial-witness",[first(partial),query("partial",2;kind="another-input")])
    step("different-binding",wrong)
    reused=offered("reused")
    step("reused-witness",reused)
    now_training=[merge(q,(reads=["reused-witness"],)) for q in reused]
    prior_feedback=copy(knowledge.query_feedback)
    original=step("original",[base;clone;other;split;partial;wrong;now_training];used="base")
    @test isempty(T.frozen_effect_alternatives(original.decision.adopted_proofs,
        original.decision.effect_declarations,prior_feedback,delete!(copy(groups),"training")))
    alternatives=original.decision.effect_control_alternatives
    @test [a.version for a in alternatives]==["clone","other"]
    @test all(a->a.joint && length(a.ports)==2,alternatives)
    @test length(original.reads)==2
    receipt=last(rows)
    primary=original.decision.effect_control_primary
    sole_basis=T.receipt_effect_reads(original.decision.effect_declarations,receipt.check.effect_query_checks,
        original.decision.adopted_proofs,(),receipt.event;primary)
    @test length(sole_basis)==2
    @test all(r->length(r.origin.control_bases)==1 && only(r.origin.control_bases).version=="base",sole_basis)
    @test sort!([r.origin.control_lane for r in sole_basis])==[1,2]
    @test all(r->length(r.origin.control_bases)==3,original.reads)
    @test all(r->first(r.origin.control_bases).joint_ports==[1,2],original.reads)
    @test Set(r.origin.control_lane for r in original.reads)==Set([1,2])
    @test all(r->any(w->w.space==("effect-qualification","other-parent"),r.watches),original.reads)
    @test isempty(original.impacts)
    adopted=copy(original.decision.adopted_proofs)
    validation=merge(adopted[1].control_validation,(event="other-witness",group="other-witness"))
    adopted[1]=merge(adopted[1],(;control_validation=validation))
    @test_throws ErrorException T.frozen_effect_primary(adopted,original.decision.effect_declarations)

    parent_probe(version)=query("validation-"*version,1;joint=false,
        heading=(definition=version*"-parent",scope="scene-role"))
    first_change=step("reject-base-parent",[parent_probe("base")])
    @test length(first_change.impacts)==2
    @test all(r->r.status==:preserved && r.survivor.basis.version=="other",first_change.impacts)
    @test Set(r.survivor.query for r in first_change.impacts)==Set(only.(last(alternatives).ports))
    @test all(r->length(r.survivor.basis.queries)==2,first_change.impacts)
    @test isempty(knowledge.dependencies.invalid)
    pending=only(values(T.pending_effect_choices(knowledge.dependencies,"scene")))
    current=map(filter(q->q.definition_version=="other",original.decision.effect_declarations)) do q
        proof=T.effect_control_support(knowledge.query_feedback[(q.definition,q.qualification)])
        merge(q,(control_validation=proof,))
    end
    selected(proofs)=(;proofs=Dict(q.channel=>q for q in proofs))
    check_basis(proofs)=only(T.effect_choice_rechecks(knowledge.dependencies,pending,NamedTuple[],selected(proofs);
        complete_uses=true)).use.basis
    @test length(check_basis(current))==2
    split_confirmation=[first(current),merge(last(current),(control_validation=merge(last(current).control_validation,
        (event="unrelated-confirmation",)),))]
    @test isnothing(check_basis(split_confirmation))

    knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    single=step("single-port-use",isolated;used="one-port")
    @test length(single.reads)==1 && !hasproperty(only(single.reads).origin,:control_bases)
    replacement=step("use-other",other;used="other")
    @test length(replacement.reads)==2 && isempty(replacement.impacts)
    second_change=step("reject-other-parent",[parent_probe("other")])
    @test length(second_change.impacts)==4
    @test all(r->r.status==:recheck && isnothing(r.survivor),second_change.impacts)
    @test knowledge.dependencies.invalid==Set(r.id for r in [original.reads;replacement.reads])

    solo=[query("solo",1;dependency="solo-left-parent"),query("solo",2;dependency="solo-right-parent")]
    step("sole-witness",solo)
    sole_use=step("sole-use",solo;used="solo")
    @test isempty(sole_use.decision.effect_control_alternatives)
    @test sole_use.decision.effect_control_primary.queries==[q.query_ref for q in sole_use.decision.adopted_proofs]
    @test all(r->length(r.origin.control_bases)==1 && length(only(r.origin.control_bases).ports)==2,sole_use.reads)
    @test all(r->any(w->w.space==("effect-qualification","solo-left-parent"),r.watches),sole_use.reads)
    knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    sole_failure=step("sole-counterexample",[parent_probe("solo-left")])
    @test Set(r.source for r in sole_failure.impacts)==Set(r.id for r in sole_use.reads)
    @test all(r->r.status==:recheck && isnothing(r.survivor),sole_failure.impacts)
    @test isempty(intersect(Set(r.id for r in single.reads),knowledge.dependencies.invalid))
    restored=step("sole-restored",solo)
    @test Set(r.source for r in restored.impacts)==Set(r.id for r in sole_use.reads)
    @test all(r->r.status==:preserved && length(r.survivor.basis.queries)==2,restored.impacts)
    @test isempty(intersect(Set(r.id for r in sole_use.reads),knowledge.dependencies.invalid))
    sole_reuse=step("sole-adopted-again",solo;used="solo")
    @test length(sole_reuse.reads)==2 && isempty(sole_reuse.impacts)
    @test all(p->p.control_validation.event=="sole-restored",sole_reuse.decision.adopted_proofs)

    mixed=[query("mixed",1),query("mixed",2;joint=false)]
    step("mixed-witness",mixed)
    mixed_use=step("mixed-use",mixed;used="mixed",consumer=:program)
    @test mixed_use.decision.effect_control_primary.joint_ports==[1]
    step("mixed-independent-support",[last(mixed)])
    lane=only(r.origin for r in mixed_use.reads if r.origin.control_lane==2)
    survivor=T.surviving_effect_basis(knowledge.query_feedback,lane.control_bases,2)
    @test survivor.event=="mixed-independent-support" && length(survivor.basis.queries)==2

    path=get(ENV,"TD_TEST_EFFECT_ALTERNATIVES",nothing)
    isnothing(path) || T.atomic_json(path,(;rows,groups,effect_read_dependencies_version=5))

    @testset "A replacement preserves the original joint ports with a separate independent confirmation" begin
        knowledge=T.OnlineKnowledge()
        empty!(rows)
        empty!(groups)
        groups["training"]="training-group"
        mixed_version(version)=[query(version,i;joint=i<=2) for i in 1:3]
        original=mixed_version("mixed-original")
        valid=mixed_version("mixed-valid")
        split=mixed_version("mixed-split")
        marginal=[query("mixed-marginal",i;joint=false) for i in 1:3]
        step("mixed-original-confirmation",original)
        step("mixed-joint-confirmation",valid[1:2])
        step("mixed-independent-confirmation",[last(valid)])
        step("mixed-split-first",[split[1],query("mixed-split",2;kind="different"),split[3]])
        step("mixed-split-second",[query("mixed-split",1;kind="different"),split[2],split[3]])
        for (i,q) in pairs(marginal)
            step("mixed-marginal-confirmation-$i",[q])
        end
        prior=copy(knowledge.query_feedback)
        original_use=step("mixed-complete-use",[original;valid;split;marginal];used="mixed-original",preserve_joint_ports=true)
        decision=original_use.decision
        legacy=T.frozen_effect_alternatives(decision.adopted_proofs,decision.effect_declarations,prior,groups)
        @test getproperty.(legacy,:version)==["mixed-marginal"]
        alternative=only(decision.effect_control_alternatives)
        @test alternative.version=="mixed-valid" && alternative.joint_ports==[1,2]
        @test all(r->last(r.origin.control_bases).joint_ports==[1,2],original_use.reads)

        step("mixed-independent-refresh",[last(valid)])
        failure=step("mixed-original-counterexample",[parent_probe("mixed-original")])
        @test Set(r.source for r in failure.impacts)==Set(r.id for r in original_use.reads)
        @test all(r->r.status==:preserved && r.survivor.basis.version=="mixed-valid",failure.impacts)
        @test Set(r.survivor.event for r in failure.impacts)==Set(["mixed-complete-use","mixed-independent-refresh"])

        knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
        pending=only(values(T.pending_effect_choices(knowledge.dependencies,"scene")))
        function recheck_decision(used)
            decision=used.decision
            q=Dict(q.query_ref=>q for q in decision.effect_declarations)
            proofs=Dict(q[p.query_ref].channel=>merge(q[p.query_ref],(;p.control_validation)) for p in decision.adopted_proofs)
            return only(T.effect_choice_rechecks(knowledge.dependencies,pending,NamedTuple[],(;proofs);complete_uses=true)).use.basis
        end
        partial_use=step("mixed-marginal-adopted",marginal;used="mixed-marginal",preserve_joint_ports=true)
        @test isnothing(recheck_decision(partial_use))
        replacement=step("mixed-complete-adopted",valid;used="mixed-valid",preserve_joint_ports=true)
        @test length(recheck_decision(replacement))==3

        path=get(ENV,"TD_TEST_SCOPED_ALTERNATIVE_EFFECTS",nothing)
        isnothing(path) || T.atomic_json(path,(;rows,groups,effect_read_dependencies_version=6))
    end

    @testset "Program and learned goal uses retain complete independently validated alternatives" begin
        sessions=NamedTuple[]
        for consumer in (:program,:public_goal)
            knowledge=T.OnlineKnowledge()
            empty!(rows)
            empty!(groups)
            groups["training"]="training-group"
            options=(;consumer,preserve_joint_ports=true,include_planned_control=true)
            step("confirm-original",base)
            step("confirm-dependent-copy",clone)
            step("confirm-independent",other)
            step("confirm-one-port",[first(partial),query("partial",2;kind="another-input")])
            step("confirm-other-binding",wrong)
            prior=copy(knowledge.query_feedback)
            original=step("planned-use",[base;clone;other;partial;wrong];used="base",options...)
            @test length(original.decision.adopted_proofs)==2
            @test all(p->p.consumer==consumer,original.decision.adopted_proofs)
            @test getproperty.(original.decision.effect_control_alternatives,:version)==["clone","other"]
            @test isempty(T.frozen_effect_alternatives(original.decision.adopted_proofs,
                original.decision.effect_declarations,prior,groups;preserve_joint_ports=true))

            failure=step("refute-original",[parent_probe("base")])
            @test Set(r.source for r in failure.impacts)==Set(r.id for r in original.reads)
            @test all(r->r.status==:preserved && r.survivor.basis.version=="other",failure.impacts)
            @test isempty(knowledge.dependencies.invalid)
            knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
            reused=step("planned-use-again",other;used="other",options...)
            @test length(reused.reads)==2 && isempty(reused.impacts)
            @test all(p->p.control_validation.event=="planned-use",reused.decision.adopted_proofs)
            last_change=step("refute-independent",[parent_probe("other")])
            @test Set(r.source for r in last_change.impacts)==Set(r.id for r in [original.reads;reused.reads])
            @test all(r->r.status==:recheck && isnothing(r.survivor),last_change.impacts)
            push!(sessions,(;consumer,rows=copy(rows),groups=copy(groups),effect_read_dependencies_version=7))
        end
        path=get(ENV,"TD_TEST_PLANNED_CONTROL_ALTERNATIVES",nothing)
        isnothing(path) || T.atomic_json(path,(;sessions))
    end
end

@testset "Ordinary re-arbitration reads every port of the affected use" begin
    action=Dict("id"=>1)
    previous=Dict("id"=>2)
    before=zeros(UInt8,7,7)
    before[2,2:3].=0x01
    before[5,2:3].=0x03
    before[4,5:6].=0x04
    expected=copy(before)
    expected[2,2:3].=0x05
    expected[5,2:3].=0x07
    counter=copy(expected)
    counter[5,2:3].=0x09
    broad_after=copy(counter)
    broad_after[4,5:6].=0x08
    roles=Dict(Int(first(role)[3])=>role for role in T.public_components(before))
    function model(id,outputs)
        supports=[roles[c] for (c,_) in outputs]
        parts=[T.EffectModel(:pigment,T.shape_template(roles[c]),T.anchor(roles[c]),[c,target],
            T.ColorCell[],false) for (c,target) in outputs]
        anchors=T.anchor.(supports)
        rule=T.JointMechanism(id,1,parts,String[],"training-"*id,anchors,
            [p .- first(anchors) for p in anchors],zeros(UInt8,length(parts)),nothing,nothing)
        guards=T.GuardSearch(T.MotionPredicate[],[rule.training_event],String[],String[],true,true,1)
        return T.ActiveMechanism(rule,guards,String[],String[])
    end
    earlier=model("whole-use",[(1,5),(3,7)])
    smaller=model("one-output",[(1,5)])
    revised=model("revised-use",[(1,5),(3,9)])
    wider=model("wider-use",[(1,5),(3,9),(4,8)])
    knowledge=T.OnlineKnowledge()
    traces=NamedTuple[]
    groups=Dict{String,String}()
    history=[2]
    observation(frame,action)=T.PublicObservation("choice","session",[frame],"NOT_FINISHED",0,1,action,[1,2],false)
    prior=observation(before,previous)
    program_prior=(event=Dict("event_id"=>"program-input"),observation=prior)
    program_receipt=(event=Dict("event_id"=>"two-output-sample","before_ref"=>"program-input"),
        observation=observation(counter,action))
    ports=T.sequence_effect_record.(T.observed_effects(program_prior,program_receipt).effects)
    program=T.LearnedProgram("publication","two-output-program",1,["two-output-sample"],
        [Dict{String,Any}("action"=>action,"effects"=>ports)],[],"two-output-sample")
    function rank(event;complete=true,attempts=Dict())
        return T.ranked_public_actions(knowledge,prior,history,attempts,0;guard_source="before-"*event,
            trace_effect_choices=true,complete_effect_choices=complete)
    end
    function step(event_id,after;adopt=true,attempts=Dict(),expected_action=action,consumer=:base,
                  match_adopted_choices=false)
        sequence=2*length(traces)+2
        before_ref="before-"*event_id
        ranking=rank(event_id;attempts)
        baseline=first(ranking.ranked)
        item=baseline
        goal=nothing
        offers=(;)
        service=T.ServiceRound()
        if consumer != :base
            if consumer==:program
                cursor=T.ProgramCursor(program,1,[])
                item=T.current_program_step(cursor,ranking)
                @test item.chosen.model.rule.id==wider.rule.id && length(item.program_ports)==2
                offer=(;item,note=Dict("use_scope"=>"two-output-program"),cursor,forecast=nothing)
                offers=(program_offers=[offer],)
                identity=("two-output-program",nothing)
            else
                item=merge(baseline,(reason="regress_public_goal",))
                @test item.chosen.model.rule.id==revised.rule.id
                goal=Dict("goal"=>Dict("definition"=>"two-output-goal"),"operation"=>item.reason,"status"=>"ready")
                offers=(goal_offers=[(;item,note=goal)],)
                identity=("two-output-goal",item.reason,T.action_key(item.action))
            end
            push!(service.remaining,T.service_question_key(consumer,identity))
        end
        arbitration=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,conditional=false,
            continuing_contact=false,object_probes=false,service,offers...)
        selected=arbitration.choice
        @test selected.action==expected_action && selected.source==consumer
        specs=adopt ? T.adopted_control_proofs(selected,item,before_ref,goal,nothing) : NamedTuple[]
        claims=[q for f in item.forecasts for q in f.claims]
        primary=T.frozen_effect_primary(specs,claims)
        alternatives=T.frozen_effect_alternatives(specs,claims,knowledge.query_feedback,groups)
        rechecks=sort!([r for candidate in ranking.ranked for r in candidate.effect_rechecks];by=r->r.impact)
        if match_adopted_choices
            rechecks=T.freeze_effect_choice_adoptions(knowledge.dependencies,rechecks,item.action,specs,claims)
        end
        decision=(;effect_declarations=claims,adopted_proofs=specs,question_contracts=(),
            effect_control_primary=primary,effect_control_alternatives=alternatives,
            effect_choice_context=ranking.effect_choice_context,effect_choice_rechecks=rechecks,
            candidates=[(;p.action,p.rank) for p in ranking.ranked],task_arbitration=(;choice=selected,
                arbitration.candidates,arbitration.ready,arbitration.served,arbitration.blocked,arbitration.round,
                arbitration.service_index,arbitration.history_starts,arbitration.history_continuations))
        descriptor=Dict("event_id"=>event_id,"before_ref"=>before_ref,"command_ref"=>event_id,
            "sequence"=>sequence,"action"=>item.action,"completion"=>"confirmed")
        first_state=(event=Dict("event_id"=>before_ref),observation=prior)
        second_state=(event=descriptor,observation=observation(after,item.action))
        effects=T.observed_effects(first_state,second_state)
        changed=T.confirm_effect_choice_rechecks!(knowledge.dependencies,rechecks)
        updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
        checks=T.settle_effect_queries!(knowledge,item.forecasts,after,effects,T.public_components(after);
            sequence,boundary=T.receipt_query_boundary(prior,second_state.observation),dependency_updates=updates)
        reads=T.receipt_effect_reads(claims,checks,specs,(),descriptor;primary,alternatives)
        impacts=T.apply_effect_read_impacts!(knowledge,updates,descriptor;receipt_reads=reads)
        wire(o)=(;o.game_id,o.guid,o.levels_completed,o.state,o.full_reset,o.available_actions,
            action_input=o.action,frame=[collect.(eachrow(f)) for f in o.frames])
        check=(;item.action,effect_query_checks=checks,effect_read_impacts=impacts)
        push!(traces,(;event=descriptor,decision,check,reads,before=wire(prior),following=wire(second_state.observation)))
        groups[event_id]=event_id
        return (;decision,reads,impacts,changed)
    end

    knowledge.active=[wider,revised]
    step("validate-replacement",broad_after;adopt=false)
    knowledge.active=[earlier]
    adopted=step("original-whole-use",expected)
    @test length(adopted.reads)==2
    failure=step("counterexample-to-second-output",counter;adopt=false)
    @test length(failure.impacts)==2
    @test all(row->row.status==:recheck && isnothing(row.survivor),failure.impacts)
    knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    knowledge.active=[smaller]
    legacy=first(rank("only-one-output";complete=false).ranked)
    @test count(T.effect_choice_readable,legacy.effect_rechecks)==1
    partial=step("only-one-output",counter)
    incomplete=only(partial.decision.effect_choice_rechecks)
    @test length(partial.decision.adopted_proofs)==1 && length(incomplete.use.impacts)==2
    @test isnothing(incomplete.use.basis) && !T.effect_choice_readable(incomplete) && !partial.changed
    @test T.has_pending_effect_choices(knowledge.dependencies)

    # Keep the same binding and both original queries after the checkpoint.
    knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    knowledge.active=[earlier]
    old=only(r for r in rank("reread-original").ranked if r.action==action)
    original=only(old.effect_rechecks)
    @test all(q->q.holds===true,original.use.original)
    @test isnothing(original.use.basis) && T.effect_choice_readable(original)
    branch=deepcopy(knowledge)
    switched=step("later-different-action",before;adopt=false,attempts=Dict(T.action_key(action)=>2),expected_action=previous)
    @test switched.changed && !T.has_pending_effect_choices(knowledge.dependencies)
    switched_trace=pop!(traces)
    knowledge=branch
    checkpoint=deepcopy(branch)

    knowledge.active=[revised]
    complete=step("later-complete-use",counter)
    recheck=only(complete.decision.effect_choice_rechecks)
    @test complete.changed && !T.has_pending_effect_choices(knowledge.dependencies)
    @test recheck.use.impacts==sort(getproperty.(failure.impacts,:id))
    @test Set(q.query_ref for q in recheck.use.basis)==Set(q.query_ref for q in complete.decision.adopted_proofs)
    @test Set(q.value for q in recheck.use.basis)==Set([5,9])
    path=get(ENV,"TD_TEST_COMPLETE_EFFECT_CHOICES",nothing)
    isnothing(path) || T.atomic_json(path,(;traces,groups,history,switched_trace))

    @testset "The actually selected program or goal settles the complete original use" begin
        planned=NamedTuple[]
        for consumer in (:program,:public_goal)
            knowledge=deepcopy(checkpoint)
            knowledge.active=consumer==:program ? [wider,revised] : [revised]
            adopted=step(string(consumer)*"-complete-use",counter;consumer,match_adopted_choices=true)
            row=only(adopted.decision.effect_choice_rechecks)
            @test isnothing(row.use.basis)==(consumer==:program) && all(isnothing,row.use.original)
            @test length(adopted.decision.adopted_proofs)==2
            @test Set(row.adopted_queries)==Set(p.query_ref for p in adopted.decision.adopted_proofs)
            @test adopted.changed && !T.has_pending_effect_choices(knowledge.dependencies)
            push!(planned,pop!(traces))
        end
        knowledge=deepcopy(checkpoint)
        knowledge.active=[wider,revised]
        broad=step("wider-control",broad_after;match_adopted_choices=true)
        row=only(broad.decision.effect_choice_rechecks)
        @test length(broad.decision.adopted_proofs)==3 && !hasproperty(row,:adopted_queries)
        @test !broad.changed && T.has_pending_effect_choices(knowledge.dependencies)
        broad_trace=pop!(traces)
        path=get(ENV,"TD_TEST_ADOPTED_EFFECT_CHOICES",nothing)
        isnothing(path) || T.atomic_json(path,(;traces=traces[1:end-1],groups,history,planned,broad_trace,switched_trace))
    end
end

@testset "Mixed control ports preserve each dependency and its original value type" begin
    action=Dict("id"=>2)
    event=Dict("event_id"=>"receipt","before_ref"=>"before","sequence"=>3,"action"=>action)
    function mixed(ref,port,value;version="rule")
        channel=port==1 ? "translation" : "pigment"
        (;definition="def-"*ref,definition_version=version,context="input",
            query_ref=ref,before_ref="before",qualification="scope-"*ref,
            port,channel,action,window=:final,phase=-1,value,holds=true,semantics=:sufficient,
            operand_digest="bind-"*channel,reads=["source-"*ref],definition_reads=["parent-"*ref],
            output_reads=[(definition="reader-"*ref,scope="role-"*ref)])
    end
    for values in (((-2,0),0),(0,(-2,0)),(1,1.5)), with_alternate in (false,true)
        claims=NamedTuple[mixed("a",1,values[1]),mixed("b",2,values[2]),
            mixed("a2",1,values[1]),mixed("b2",2,values[2])]
        alternatives=NamedTuple[]
        if with_alternate
            push!(claims,mixed("c",1,values[1];version="other"),mixed("d",2,values[2];version="other"))
            push!(alternatives,(version="other",joint=false,ports=[["c"],["d"]]))
        end
        unrelated=mixed("unused",2,values[2];version="unused")
        selected=copy(claims)
        push!(claims,unrelated)
        proofs=[(kind=:effect,query_ref=r,question="Q",consumer=:base) for r in ["b","a"]]
        checks=[(;q.query_ref,status=q.query_ref=="b" ? :counterexample : :supported) for q in claims]
        primary=T.frozen_effect_primary(proofs,claims)
        @test primary.queries==["a","b"]
        for grouped in (false,true)
            uses=T.receipt_effect_reads(claims,checks,proofs,(),event;alternatives,primary,grouped)
            @test [r.origin.query for r in uses]==["a","b"]
            @test [r.origin.control_lane for r in uses]==[1,2]
            @test last(uses).origin.choice.status==:counterexample
            for r in uses
                @test length(r.origin.control_bases)==1+with_alternate
                @test Set(v.query for b in r.origin.control_bases for p in b.ports for v in p)==Set(q.query_ref for q in selected)
                @test all(q->all(in(r.reads),[q.reads;q.definition_reads;q.definition_version]),selected)
                @test all(q->T.effect_dependency_watch(q.definition,q.qualification) in r.watches,selected)
                @test all(q->T.effect_dependency_watch("reader-"*q.query_ref,"role-"*q.query_ref) in r.watches,selected)
                @test "source-unused" ∉ r.reads
                @test allunique(r.watches) && issorted(r.reads) && allunique(r.reads)
            end
            @test_throws KeyError T.receipt_effect_reads(claims,checks[2:end],proofs,(),event;alternatives,primary,grouped)
        end
    end
end
