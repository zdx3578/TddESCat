using Test, TddESCat
const OpenEffects = TddESCat

@testset "Effect dependencies preserve the eligible receipt for a control reader" begin
    T=OpenEffects
    reader=(query="chosen",definition="output",qualification="role",status=:supported,
        operands=[(definition="parent",scope="binding")])
    key=(reader.definition,reader.qualification)
    feedback=Dict{Tuple{String,String},NamedTuple}()
    same_group=(status=:supported,event="within-training",sequence=4,control_validation=nothing)
    feedback[key]=same_group
    @test T.surviving_effect_read(feedback,reader).event=="within-training"
    @test isnothing(T.surviving_effect_read(feedback,reader;control=true))

    heldout=(event="heldout",query="validated",sequence=5,group="outside")
    later=merge(same_group,(event="later-repeat",sequence=6,control_validation=heldout))
    feedback[key]=later
    @test T.surviving_effect_read(feedback,reader;control=true).event==heldout.event
    index=T.DependencyIndex()
    watch=T.effect_dependency_watch(key...)
    T.register_consumer!(index,"reader",(;kind=:effect_adjudication);watches=[watch])
    updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
    T.effect_feedback_changed!(updates,index,key,same_group,later)
    @test only(updates)==(watch.space=>watch.pattern)

    feedback[("parent","binding")]=(status=:refuted,event="counterexample",sequence=6,query="parent-query")
    @test isnothing(T.surviving_effect_read(feedback,reader;control=true))
    restored=(event="restored",query="again",sequence=7,group="revalidated")
    feedback[key]=merge(later,(event=restored.event,sequence=7,control_validation=restored))
    @test T.surviving_effect_read(feedback,reader;control=true).event==restored.event

    knowledge=T.OnlineKnowledge()
    knowledge.query_feedback[key]=later
    knowledge.query_feedback[("parent","binding")]=(status=:refuted,event="current",sequence=7,query="parent-query")
    alternative=(query="alternative",definition="other-definition",qualification="role",status=:supported,
        operands=[(definition="other-parent",scope="binding")])
    independent=(event="independent",query="other-confirmation",sequence=6,group="other-group")
    knowledge.query_feedback[(alternative.definition,alternative.qualification)]=merge(later,(control_validation=independent,))
    event=Dict("event_id"=>"current","sequence"=>7,"action"=>Dict("id"=>1),"before_ref"=>"before")
    scope=(context="context",channel="output",window=:final,phase=-1,binding="role")
    origin=(kind=:effect_adjudication,event="current",before="before",cutoff=7,action=event["action"],
        query=reader.query,version="version",scope,uses=[(;kind=:control)],choice=reader,equivalent=[alternative])
    reads=[(;id="new-control",origin,reads=["before"],watches=[T.effect_dependency_watch("parent","binding")]),
        (id="new-question",origin=merge(origin,(uses=[(;kind=:question)],)),reads=["before"],
            watches=[T.effect_dependency_watch("parent","binding")])]
    same=only(T.apply_effect_read_impacts!(knowledge,(),event;receipt_reads=reads))
    @test same.source=="new-control" && same.source_event==event["event_id"]
    @test same.status==:preserved && same.survivor==(query="alternative",event=independent.event)
    @test isempty(knowledge.dependencies.invalid)
    @test haskey(knowledge.dependencies.owners,"new-question")
end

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
    @test fitted.expression.row_program==relation.image.program
    @test fitted.expected_rows==[(11,)] && fitted.output_complete
    @test OpenEffects.measure_relation_effect(fitted,11)=="supported"
    @test OpenEffects.measure_relation_effect(fitted,4)=="refuted"
    @test OpenEffects.measure_relation_effect(fitted,nothing)=="unknown"
    @test OpenEffects.measure_relation_effect(merge(fitted,(;output_complete=false)),11)=="unknown"
    ambiguous=copy(held.before)
    ambiguous[8:10,3].=0x06
    @test isnothing(OpenEffects.open_effect_value(relation,held.effect.before,OpenEffects.public_components(ambiguous)))
end

@testset "Confirmed open outputs support a program preparation with complete boundaries" begin
    T=OpenEffects
    action=Dict("id"=>1)
    next_action=Dict("id"=>2)
    function example(value,event;wrong_border=false)
        before=zeros(UInt8,8,12)
        before[2:4,1:3].=0x01
        before[3,5:6].=value
        after=copy(before)
        after[2:4,1:3].=before[2:4,6:8]
        wrong_border && (after[3,2]=value)
        make(frame)=T.PublicObservation("public","session",[frame],"NOT_FINISHED",0,1,action,[1,2],nothing)
        previous=(;event=Dict("event_id"=>"before-"*event),observation=make(before))
        current=(;event=Dict("event_id"=>event,"before_ref"=>previous.event["event_id"],"completion"=>"confirmed","action"=>action),
            observation=make(after))
        (;before,after,previous,current,event)
    end
    agenda=T.RelationAgenda()
    memory=agenda.transitions
    groups(frame)=T.public_components(frame)
    function observe(sample,trial=nothing)
        prev,next=sample.previous,sample.current
        return T.observe_transitions!(memory,prev.observation,next.observation,sample.event,prev.event["event_id"],trial,
            groups(sample.before),groups(sample.after);pattern=T.receipt_pattern(prev,next))
    end
    observe(example(0x02,"source-one"))
    observe(example(0x03,"source-two"))
    for _ in 1:32
        T.expand_support_transitions!(memory,1)
        isempty(memory.support_relations.proofs) || break
    end
    key=only(k for (k,p) in memory.support_relations.proofs if p.phase==0 && p.offset==(5,0))
    item=(;action,rank=(0,),reason="uncovered",projection=nothing,chosen=nothing)
    decision(sample)=(;ranked=[item],groups=groups(sample.before))
    function prepare(sample,value)
        target=T.semantic_hash([(0,0,value)])
        predicate=(;kind=:interface_query,query=Dict("kind"=>"template_membership","template"=>target),present=true)
        step=Dict{String,Any}("action"=>next_action,"effects"=>[],"event_ref"=>"step-after","before_ref"=>"step-before")
        program=T.LearnedProgram("publication","definition",1,["step-after"],[step],Vector[],nothing)
        cursor=T.ProgramCursor(program,1,Any[])
        cursor.repair=(;conditions=[predicate],scope="local-program-interface",step=1,reads=["step-before","step-after"])
        obs=sample.previous.observation
        offers=T.program_repair_offers(cursor,agenda,T.OnlineKnowledge(),obs,[0],decision(sample),32,(),1)
        return only(o for o in offers if haskey(o.note,"support_preparation")),cursor
    end
    validation=example(0x04,"source-external")
    before_validation,_=prepare(validation,0x04)
    @test before_validation.note["status"]=="experimental"
    initial=T.bind_transition_trials(agenda,nothing,validation.previous.observation,action,groups(validation.before);
        before_ref=validation.previous.event["event_id"],required_endpoint=true)
    @test any(t->t.key==key && !hasproperty(t,:support_validation),initial.transitions)
    @test only(r for r in observe(validation,initial).checks if r.key==key).status==:established

    future=example(0x05,"new-use")
    offer,cursor=prepare(future,0x05)
    @test offer.note["status"]=="ready" && offer.repair_cursor===cursor
    @test offer.note["operation"]=="repair_program_interface" && !T.program_repair_ready(cursor,future.before)
    @test length(only(offer.note["endpoint_queries"]).required_ports)==4
    base=merge(item,(;action=next_action))
    service=T.ServiceRound()
    arbitrate()=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,goal_offers=[offer],service)
    selection=arbitrate()
    if selection.choice.source==:base
        @test selection.choice.action==next_action
        T.settle_service!(service,selection,Dict("event_id"=>"previous-ordinary-question","completion"=>"confirmed","action"=>next_action))
        selection=arbitrate()
    end
    @test selection.choice.source==:public_goal && selection.choice.control
    before=future.previous.event["event_id"]
    frozen=T.bind_transition_trials(agenda,nothing,future.previous.observation,action,groups(future.before);
        before_ref=before,required_endpoint=true)
    task=T.relation_task_record(frozen)
    proofs=T.adopted_control_proofs(selection.choice,item,before,offer.note,task)
    @test length(proofs)==4 && Set(p.predicted_value for p in proofs)==Set([0,5])
    trial=only(t for t in frozen.transitions if t.key==key)
    @test trial.support_validation.event==validation.event && validation.event in trial.reads
    @test trial.support_validation.signature!=trial.signature

    competing=merge(trial,(;key="competing",expected=merge(trial.expected,(;cells=[(0,2,1,0)]))))
    target=offer.note["goal"]["preparation"]
    goal=T.PublicPreparation("program-repair",0,[1,2],next_action,target,["step-before"],nothing)
    @test T.support_preparation_offer(goal,item,future.before,[trial,competing]).note["status"]=="experimental"
    missing=merge(trial,(;expected=merge(trial.expected,(;cells=filter(c->c[1:2]!=(1,2),trial.expected.cells)))))
    @test isnothing(T.support_preparation_offer(goal,item,future.before,[missing]))

    satisfied=copy(offer.note)
    T.settle_public_goal!(satisfied,action,future.previous.observation,future.current.observation,future.event)
    @test satisfied["public_goal_feedback"].query_status==:preparation_observed && T.program_repair_ready(cursor,future.after)

    counterexample=example(0x05,"new-use";wrong_border=true)
    T.settle_public_goal!(offer.note,action,counterexample.previous.observation,counterexample.current.observation,counterexample.event)
    @test offer.note["public_goal_feedback"].query_status==:preparation_absent
    feedback=observe(counterexample,frozen)
    checks=only(row.queries for row in feedback.checks if row.key==key)
    @test count(q->q.agreement==:refuted,checks)==1
    @test T.required_endpoint_repairs(memory,feedback.checks,proofs,selection.choice,(),counterexample.event)==[key]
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
            "public","session",[before],"NOT_FINISHED",0,1,action,[1,2],nothing))
        post=(event=Dict("event_id"=>event,"before_ref"=>pre.event["event_id"]),observation=T.PublicObservation(
            "public","session",[after],"NOT_FINISHED",0,1,action,[1,2],nothing))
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
        semantic_digest=T.mechanism_digest(only(knowledge.active)),
        context=T.semantic_hash([T.relation_context(sample.pre.observation),[1],nothing]),
        channel=T.scope_key(fragment),value=11,guard="proven",
        semantics=:sufficient,holds=true,port=1,open_owner=rule.id,operand=T.program_input(fragment),
        before_ref=sample.before_ref,action,window=:final,phase=-1)
    prediction=(;choice=(;model=rule,fragments=[fragment]),claims=[output])
    effect=T.observed_effects(sample.pre,sample.post)
    measured=T.settle_effect_queries!(knowledge,[prediction],sample.after,effect,T.public_components(sample.after))
    @test only(measured).status==:refuted && only(measured).raw_value==2
    selected=(;source=:base,control=true,question="actual-control")
    required_open=T.required_open_effect_repairs(knowledge,[prediction],measured,[output],selected,(),sample.event)
    @test only(required_open).parent==parent && only(only(required_open).queries).query_ref==output.query_ref
    other_query=merge(output,(;query_ref="another-original-open-read"))
    other_measured=merge(only(measured),(;other_query.query_ref))
    unordered=merge(prediction,(claims=[output,other_query],))
    paired=only(T.required_open_effect_repairs(knowledge,[unordered],[measured...,other_measured],
        unordered.claims,selected,(),sample.event))
    @test getproperty.(paired.bindings,:query_ref)==getproperty.(paired.queries,:query_ref)==[other_query.query_ref,output.query_ref]
    T.archive_trial!(knowledge,T.PublicTrial(T.motion_example(sample.pre,sample.post),action,effect),limits;
        deferred_open_rules=(rule.id,))
    @test T.active_id(only(knowledge.active))==parent
    closure=T.InterventionClosure()
    state=(;knowledge,intervention_closure=closure,relations=(;transitions=T.TransitionMemory()))
    fit=(;roots=(),control=String[],check="original",required_endpoints=String[],required_open,open_limits=limits,
        learning_changes=NamedTuple[])
    work=(;fit,required_endpoints=String[],source=(;learned=false),frozen=false,ticket=(;decision_sha256="original"))
    closure.unfinished[sample.event]=work
    original=merge(sample.post.event,Dict("action"=>action,"sequence"=>3,"completion"=>"confirmed",
        "response_blob"=>"negative-response"))
    @testset "A refutation reaches only the matching frozen effect use" begin
        indexed=T.OnlineKnowledge()
        positive=first(sources)
        part=T.result_model(model,positive.before,T.public_components(positive.before),[],action)
        claim=merge(output,(;value=4,before_ref=positive.before_ref,operand=T.program_input(part)))
        alternative=merge(claim,(;definition="other-guard",query_ref="other-query"))
        different=merge(claim,(;definition="other-binding",qualification="unrelated",query_ref="different-query",
            operand=T.ColorCell[(7,4,0x04)]))
        pending=merge(claim,(;definition="empty-guard",query_ref="pending-query",holds=nothing))
        consider(sample,claims;updates=nothing,sequence=1)=T.settle_effect_queries!(indexed,
            [(;choice=(;model=rule,fragments=[part]),claims)],sample.after,T.observed_effects(sample.pre,sample.post),
            T.public_components(sample.after);sequence,dependency_updates=updates)
        claims=[claim,alternative,different,pending]
        checks=consider(positive,claims)
        original_use=merge(positive.post.event,Dict("action"=>action,"sequence"=>1))
        proofs=[(;kind=:effect,query_ref=claim.query_ref,question="control",consumer=:base)]
        contracts=[(;source=:effect_discrimination,question="experiment",queries=[pending.query_ref])]
        read=T.receipt_effect_reads(claims,checks,proofs,contracts,original_use)
        @test length(read)==2
        adopted=only(r for r in read if r.origin.query==claim.query_ref)
        empty_read=only(r for r in read if r.origin.query==pending.query_ref)
        @test only(adopted.origin.equivalent).query==alternative.query_ref
        @test empty_read.origin.choice.status==:unknown
        observed_use=(;source=:effect_discrimination,question="second-experiment",queries=[alternative.query_ref])
        shared=T.receipt_effect_reads(claims,checks,proofs,[contracts;[observed_use]],original_use)
        first_read=only(r for r in shared if r.origin.query==claim.query_ref)
        second_read=only(r for r in shared if r.origin.query==alternative.query_ref)
        @test first_read.origin.choice===only(second_read.origin.equivalent)
        @test second_read.origin.choice===only(first_read.origin.equivalent)
        mktempdir() do dir
            store=T.RunStore(dir)
            trace=T.effect_read_trace(store,shared)
            payload=T.parse_json(String(T.read_blob(store,trace.reads)))
            @test payload["format"]==trace.format && length(payload["rows"])==trace.count==length(shared)
            @test length(payload["proofs"])==length(shared)
            restore(x)=T.parse_json(T.JSON.json(x))
            for (packed,record) in zip(payload["rows"],shared)
                @test payload["proofs"][packed["origin"]["choice"]]==restore(record.origin.choice)
                @test payload["proofs"][packed["origin"]["equivalent"]]==restore(record.origin.equivalent)
                @test payload["references"][packed["reads"]]==record.reads
                @test payload["watches"][packed["watches"]]==restore(record.watches)
            end
            @test isnothing(T.effect_read_trace(store,()))
        end
        grouped_claims=[claim,alternative]
        grouped_contracts=(merge(observed_use,(queries=getproperty.(grouped_claims,:query_ref),)),)
        grouped=T.receipt_effect_reads(grouped_claims,checks,(),grouped_contracts,original_use;grouped=true)
        @test length(grouped)==2 && grouped[1].support===grouped[2].support
        @test grouped[1].origin.equivalent===grouped[2].origin.equivalent
        joint_reads=T.OnlineKnowledge()
        T.register_receipt_effect_reads!(joint_reads.dependencies,grouped)
        support=first(grouped).support.id
        @test joint_reads.dependencies.readers[support]==Set(r.id for r in grouped)
        @test all(isempty(joint_reads.dependencies.owners[r.id].watches) for r in grouped)
        mktempdir() do dir
            store=T.RunStore(dir)
            trace=T.effect_read_trace(store,grouped)
            payload=T.parse_json(String(T.read_blob(store,trace.reads)))
            @test trace.format==payload["format"]=="grouped-effect-adjudication/v2"
            @test length(payload["groups"])==1 && all(r->r["group"]==1,payload["rows"])
        end
        release=Dict("event_id"=>"new-receipt","sequence"=>2)
        change(q,status)=begin
            joint_reads.query_feedback[(q.definition,q.qualification)]=(;status,event=release["event_id"])
            update=T.effect_dependency_watch(q.definition,q.qualification)
            T.apply_effect_read_impacts!(joint_reads,[update.space=>update.pattern],release)
        end
        reserved=change(claim,:refuted)
        @test length(reserved)==2 && all(r->r.status==:preserved && r.survivor.query==alternative.query_ref,reserved)
        @test all(r->r.status==:recheck,change(alternative,:refuted))
        @test joint_reads.dependencies.invalid==Set([support;getproperty.(grouped,:id)])
        @test all(r->r.status==:preserved,change(claim,:supported))
        @test isempty(joint_reads.dependencies.invalid)
        T.register_receipt_effect_reads!(indexed.dependencies,read)
        outside=experience(4,2,"first-refutation")
        function apply_receipt(source,proposals,sequence)
            updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
            event=merge(source.post.event,Dict("action"=>action,"sequence"=>sequence))
            consider(source,[merge(q,(;before_ref=source.before_ref,query_ref=q.query_ref*source.event))
                for q in proposals];updates,sequence)
            return T.apply_effect_read_impacts!(indexed,updates,event)
        end
        @test isempty(apply_receipt(outside,[different],2))
        retained=only(apply_receipt(outside,[claim],2))
        @test retained.source==adopted.id && retained.source_event==original_use["event_id"]
        @test retained.status==:preserved && retained.survivor.query==alternative.query_ref
        @test isempty(indexed.dependencies.invalid)
        removed=only(apply_receipt(experience(4,2,"other-refutation"),[alternative],3))
        @test removed.status==:recheck && isnothing(removed.survivor)
        @test indexed.dependencies.invalid==Set([adopted.id])
        reopened=only(apply_receipt(experience(4,4,"missing-watch-is-filled"),[merge(pending,(holds=true,))],4))
        @test reopened.source==empty_read.id && reopened.status==:preserved
        saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;knowledge=indexed)))))
        @test saved.knowledge.dependencies.invalid==Set([adopted.id])
        @test saved.knowledge.dependencies.owners[adopted.id].origin==adopted.origin
    end
    mktempdir() do path
        store=T.RunStore(path)
        T.atomic_json(T.store_path(store,"learning","session.json"),Dict("open_query_rechecks_version"=>2))
        # A transferred model retains its original counterexample in a domain with no supporting trial.
        waiting=deepcopy(state)
        wk=waiting.knowledge
        wk.trial_scope=T.trial_domain(sample.pre.observation)
        filter!(t->t.sample.event_id==sample.event,wk.trials)
        proofs=[(;kind=:effect,output.query_ref,question=selected.question,consumer=selected.source)]
        read=T.receipt_effect_reads([output],measured,proofs,(),original)
        impact=only(T.apply_effect_read_impacts!(wk,(),original;receipt_reads=read))
        @test impact.source_event==sample.event && impact.status==:recheck
        T.track_reads!(wk.dependencies,"unregistered-plan-reader",[output.query_ref])
        function rank_recheck(k,committed)
            T.ranked_public_actions(k,sample.pre.observation,[1],Dict(T.action_key(action)=>1),0;
                guard_source="before-next-choice",trace_effect_choices=true,complete_effect_choices=true,
                committed_effect_refits=committed)
        end
        watched(ranking)=only(only(r for r in ranking.ranked if r.action==action).effect_rechecks)
        first_fit=T.adjudicate_intervention!(store,waiting,original,work)
        wait=only(first_fit.open_repairs)
        @test wait.status=="awaiting_supporting_response" && wait.next_query.event==sample.event
        @test only(wait.recomputed).status==:unresolved
        @test !hasproperty(watched(rank_recheck(wk,waiting.intervention_closure.verdicts)),:recomputation)
        duty=only(required_open)
        other_binding=merge(only(duty.bindings),(;other_query.query_ref))
        other_wait=T.record_open_query_rechecks!(wk,merge(duty,(bindings=[other_binding],)),wait,original;
            watch=true,frozen_guard=true)
        prior_read=only(other_wait.recomputed)
        scope=wk.trial_scope
        reader_id=T.semantic_hash(["open-refit-reader",rule.id,scope,sample.event,other_query.query_ref])
        @test wk.dependencies.owners[reader_id].origin.previous==prior_read.id
        @test isempty(T.wake_open_query_reads!(wk,only(wk.active),wait.domain,original))
        wk.trial_scope=(scope[1],scope[2]+1,scope[3])
        @test isempty(T.wake_open_query_reads!(wk,only(wk.active),merge(wait.domain,(version="another-level",)),original))
        wk.trial_scope=scope
        outside=experience(9,9,"support-after-request")
        observed=outside.pre.observation
        base=(;action,reason="uncovered")
        decide(obs)=T.open_repair_offers(wk,(ranked=[base],groups=T.public_components(last(obs.frames))),
            obs,Int[],(),outside.before_ref)
        dark=T.PublicObservation("public","session",[zeros(UInt8,12,12)],"NOT_FINISHED",0,1,action,[1],nothing)
        @test isnothing(only(decide(dark)).observation)
        packet=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
            continuing_contact=false,object_probes=false,repair_offers=decide(observed))
        contracts=T.freeze_question_contracts(packet,base,outside.before_ref,(),nothing)
        c=only(c for c in contracts if c.source==:open_repair)
        @test c.repair_probe.request==wait.next_query && !packet.choice.control
        fragments=packet.repair_bindings[c.question]
        effects=T.observed_effects(outside.pre,outside.post)
        event=merge(outside.post.event,Dict("action"=>action,"sequence"=>4,"completion"=>"confirmed",
            "response_blob"=>"supporting-response"))
        answer=T.read_open_repair(wk,c,fragments,event,effects,outside.after,T.public_components(outside.after),
            T.receipt_query_boundary(observed,outside.post.observation))
        @test answer.truth==T.proven && answer.origin==sample.event
        T.archive_trial!(wk,T.PublicTrial(T.motion_example(outside.pre,outside.post),action,effects),limits;
            deferred_open_rules=(rule.id,))
        later=merge(work,(fit=merge(fit,(;required_open=(),continuations=[(;answer,fragments)])),))
        waiting.intervention_closure.unfinished[outside.event]=later
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(waiting))))
        finished=T.adjudicate_intervention!(store,restored,event,restored.intervention_closure.unfinished[outside.event])
        resumed_fit=only(finished.continued_open)
        @test resumed_fit.result.status=="finite_scope_evaluated" && resumed_fit.origin==sample.event
        @test sample.event in resumed_fit.result.counterexamples && isempty(restored.knowledge.open_repairs)
        @test isempty(resumed_fit.result.gains)
        @test finished.verdict=="L" && resumed_fit.gain.consumer=="candidate_evaluation"
        @test only(finished.learning.changes).consumer=="candidate_evaluation"
        @test only(finished.learning.changes).event==outside.event
        @test !resumed_fit.gain.prior.feasible && resumed_fit.gain.revised.truth==T.proven
        @test resumed_fit.result.original_domain==wait.original_domain && resumed_fit.result.domain.support==[outside.event]
        @test resumed_fit.gain.revised.meaning==T.mechanism_digest(only(restored.knowledge.active))
        evaluation=resumed_fit.evaluation
        @test evaluation.before==outside.before_ref && evaluation.version==resumed_fit.gain.revised.version
        @test restored.knowledge.dependencies.owners[evaluation.id].origin.kind==:learning_evaluation
        recomputed=only(resumed_fit.result.recomputed)
        @test recomputed.query==output.query_ref && recomputed.before==sample.before_ref && recomputed.cutoff==4
        @test recomputed.previous_version==parent && recomputed.version==resumed_fit.result.replacement
        @test recomputed.scope.binding==T.semantic_hash(output.operand)
        @test recomputed.status==:inapplicable && isnothing(recomputed.value)
        @test restored.knowledge.dependencies.owners[recomputed.id].origin.kind==:original_query_recomputation
        missing=watched(rank_recheck(restored.knowledge,Dict(sample.event=>first_fit)))
        @test isnothing(missing.original) && isnothing(missing.basis) && !T.effect_choice_readable(missing)
        ranking=rank_recheck(restored.knowledge,restored.intervention_closure.verdicts)
        compared=watched(ranking)
        @test isnothing(compared.original) && isnothing(compared.basis) && T.effect_choice_readable(compared)
        @test compared.recomputation==(;recomputed.id,recomputed.event,recomputed.version,recomputed.status)
        arbitration=T.task_arbitration(first(ranking.ranked),nothing,nothing,nothing,nothing;
            program=false,conditional=false,continuing_contact=false,object_probes=false)
        @test arbitration.choice.action==Dict("id"=>2) && !arbitration.choice.control
        decision=(;ranking.effect_choice_context,effect_choice_rechecks=[compared],adopted_proofs=[],
            candidates=[(;r.action,r.rank) for r in ranking.ranked],
            task_arbitration=(;arbitration.choice,arbitration.candidates,arbitration.ready,arbitration.blocked,
                arbitration.served,arbitration.round,arbitration.service_index,arbitration.history_starts,
                arbitration.history_continuations))
        next_choice=(;decision,event=Dict("event_id"=>"changed-command","before_ref"=>"before-next-choice","sequence"=>6,
            "completion"=>"confirmed","action"=>arbitration.choice.action,"command_ref"=>"next-dispatch"),
            check=(;arbitration.choice.action),
            read=only(read),impact,event_reads=[recomputed.event])
        @test T.confirm_effect_choice_rechecks!(restored.knowledge.dependencies,[compared])
        @test !T.has_pending_effect_choices(restored.knowledge.dependencies)
        recheck=only(resumed_fit.result.rechecked_readers)
        @test recheck.reader==reader_id && recheck.prior==prior_read.id
        @test recheck.recomputed.previous_version==prior_read.version
        @test recheck.recomputed.source==sample.event && recheck.recomputed.before==sample.before_ref
        @test recheck.recomputed.status==:inapplicable && isnothing(recheck.recomputed.value)
        @test !haskey(restored.knowledge.dependencies.owners,reader_id)
        @test restored.knowledge.dependencies.owners[prior_read.id].origin.status==:unresolved
        original_trial=only(t for t in restored.knowledge.trials if t.sample.event_id==sample.event)
        revised=only(restored.knowledge.active)
        excluded=T.evaluate_open_query_input(revised,original_trial;frozen_guard=true)
        @test isempty(excluded.fragments) && excluded.recorded.truth==T.disproven
        total=merge(only(duty.bindings),(query_ref="total-on-original",semantics=:total))
        absent=T.record_open_query_read!(restored.knowledge,original_trial,total,excluded,parent,
            resumed_fit.result.domain,event)
        @test absent.status==:absent && absent.truth==T.disproven && isnothing(absent.value)
        unbound=merge(total,(query_ref="another-operand",binding="different-binding"))
        unread=T.record_open_query_read!(restored.knowledge,original_trial,unbound,excluded,parent,
            resumed_fit.result.domain,event)
        @test unread.status==:unresolved_binding && unread.truth==T.unknown_truth && isnothing(unread.value)
        forecast=T.evaluate_open_query_input(revised,only(t for t in restored.knowledge.trials if
            t.sample.event_id==outside.event);frozen_guard=true)
        @test forecast.recorded.truth==T.proven && only(forecast.fragments).expected==9
        branch=first(resumed_fit.result.branches)
        guard_input=T.read_json(T.store_path(store,"learning","guard-proofs",branch.scope,"input.json"))
        @test only(first(guard_input["operands"])["roles"])["query_input"]==
            Dict("channel"=>output.channel,"binding"=>T.semantic_hash(output.operand))
        information=guard_input["input_information"]
        @test [(f["event"],f["action"],f["output"]) for f in information["facts"]]==[
            (sample.event,[1,-1,-1],false),(outside.event,[1,-1,-1],true)]
        @test any(row->row["status"]=="measured" && isapprox(row["recovered"],log(2)),information["entries"])
        if haskey(ENV,"TD_TEST_OPEN_QUERY_READERS")
            exported=T.RunStore(ENV["TD_TEST_OPEN_QUERY_READERS"])
            function response_blob(item)
                o=item.observation
                payload=(;o.game_id,o.guid,o.state,o.levels_completed,o.win_levels,o.available_actions,
                    action_input=o.action,frame=[collect.(eachrow(f)) for f in o.frames])
                return T.write_blob(exported,codeunits(T.JSON.json(payload)))
            end
            predecessor=merge(sample.pre.event,Dict("before_ref"=>nothing,"response_blob"=>response_blob(sample.pre)))
            T.commit_event(exported,predecessor)
            source=merge(original,Dict("response_blob"=>response_blob(sample.post)))
            T.commit_event(exported,source)
            T.atomic_json(T.store_path(exported,"learning","guard-proofs",branch.scope,"input.json"),guard_input)
            T.atomic_json(T.store_path(exported,"cases.json"),(;source,event,output,other_query,wait,other_wait,
                resumed=resumed_fit.result,next_choice))
        end
        optimize_open=T.required_endpoint_optimizer(sample.event,1e-12;timing_scope="required_open_effect_optimization")
        @test_throws T.RequiredCognitionTimeout T.adjudicate_intervention!(store,state,original,work;optimize_open)
        @test isempty(closure.verdicts) && !only(knowledge.active).condition.complete
        resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state))))
        saved=resumed.intervention_closure.unfinished[sample.event]
        final=T.adjudicate_intervention!(store,resumed,original,saved)
        checked=only(final.open_repairs)
        @test final.necessary_complete && checked.counterexamples==[sample.event] && checked.status=="finite_scope_evaluated"
        @test final.verdict=="L" && only(checked.gains).after.event==sample.event
        @test only(final.learning.changes).evidence==T.response_digest(only(checked.gains))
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
    corpus=T.relation_corpus([(source.prior,source.receipt) for source in (first,second)];library=T.LibrarySnapshot())
    @test isempty(corpus.programs)
    registry,_=T.registry_from(corpus.signature,[])
    @test haskey(registry,"pigment") && !haskey(registry,"support_color_transfer")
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

    function dispatch(source,agenda,key)
        obs=source.prior.observation
        groups=T.public_components(source.before)
        ranking=[(;action,rank=(0,),reason="uncovered")]
        offers=T.transition_experiments(agenda,obs,(;groups,ranked=ranking),T.relation_context(obs))
        offer=only(o for o in offers if !isnothing(o.obligation) && hasproperty(o.obligation,:endpoint_variable) &&
            o.obligation.endpoint_variable==T.pixel_variable(2,2,1) && any(m->m.definition==key,o.obligation.models))
        frozen=T.bind_transition_trials(agenda,offer,obs,action,groups;before_ref=source.prior.event["event_id"])
        task=T.relation_task_record(frozen)
        prediction=T.relation_prediction((before_ref=source.prior.event["event_id"],),only(ranking),nothing,task)
        return (;frozen,task,prediction,offer)
    end
    held=experience((0x04,0x01),"source-external")
    dispatched=dispatch(held,agenda,key)
    trial=only(t for t in dispatched.task.transitions if t.key==key)
    altered=merge(dispatched.offer,(transitions=[t.key==key ? merge(t,(signature="stale",)) : t
        for t in dispatched.offer.transitions],))
    @test_throws "changed between its proposal" T.bind_transition_trials(agenda,altered,held.prior.observation,
        action,T.public_components(held.before);before_ref=held.prior.event["event_id"])
    @test dispatched.prediction.payload["predicted_values"]["endpoint-relation-"*key]==proof
    @test [r.predicted_value for r in trial.query_refs if hasproperty(r,:variable)]==[4,1]
    @test all(q->q.phase==1,[q for q in trial.query_refs if hasproperty(q,:variable)])
    feedback=observe(memory,held,dispatched.frozen)
    check=only(r for r in feedback.checks if r.key==key)
    @test check.status==:established && memory.candidates[key].supported
    @test [r.observed_value for r in check.queries if hasproperty(r,:variable)]==[4,1]
    @test all(q->q.agreement==:established,[q for q in check.queries if q.window==:recovery])

    conflict=experience((0x05,0x01),"counterexample";observed=(0x06,0x01))
    disagreed=dispatch(conflict,agenda,key)
    checks=observe(memory,conflict,disagreed.frozen).checks
    outcome=only(r for r in checks if r.key==key)
    @test outcome.status==:refuted && hasproperty(outcome,:revision)
    @test !memory.candidates[key].supported && !isempty(memory.candidates[key].condition.rows)
    @test only(q.observed_value for q in outcome.queries if q.agreement==:refuted)==6

    @testset "Typed composition of a relative read and a measured color relation" begin
        lookup_agenda=T.RelationAgenda()
        left=experience((0x02,0x03),"lookup-left";observed=(0x04,0x05))
        right=experience((0x03,0x02),"lookup-right";observed=(0x05,0x04))
        for source in (left,right)
            @test isempty(T.observed_effects(source.prior,source.receipt).effects)
            observe(lookup_agenda.transitions,source)
        end
        lookup_agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(lookup_agenda))))
        lookup_memory=lookup_agenda.transitions
        T.expand_transition_frontier!(lookup_memory,96)
        operation=("lookup",4,0,(2,4),(3,5))
        lookup_key=only(k for (k,p) in lookup_memory.support_relations.proofs if p.phase==2 &&
            lookup_memory.candidates[k].rule.operation==operation)
        compiled=lookup_memory.support_relations.proofs[lookup_key]
        @test occursin("(color_lookup (relative_color_read (confirmed_before_role ?#0) (vec i4 i0))",compiled.expression.body)
        @test compiled.extent==[left.event,right.event] && compiled.cells==["proven","proven"]
        @test !lookup_memory.candidates[lookup_key].supported
        lookup_agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(lookup_agenda))))
        lookup_memory=lookup_agenda.transitions
        rule=lookup_memory.candidates[lookup_key].rule
        @test rule.operation==operation

        unread=experience((0x02,0x06),"lookup-unmeasured";observed=(0x04,0x07))
        view=T.EndpointView(unread.before,T.public_components(unread.before))
        values=T.endpoint_input(rule,view,(0,0))
        partial=T.endpoint_expectation(rule,values,view,(0,0))
        @test partial.cells==[(2,2,1,4)] && partial.missing==[(3,2)] && partial.total==2
        joint=T.JointSupportTransform([rule])
        joined=T.endpoint_expectation(joint,[values],view,(0,0))
        @test (7,2) in joined.read_set && joined.pending==[1]

        later=experience((0x02,0x03),"lookup-later";observed=(0x04,0x05))
        later.before[1,1]=later.middle[1,1]=0x07
        frozen=dispatch(later,lookup_agenda,lookup_key)
        trial=only(t for t in frozen.task.transitions if t.key==lookup_key)
        @test [p.predicted_value for p in trial.query_refs if hasproperty(p,:variable)]==[4,5]
        @test frozen.prediction.payload["predicted_values"]["endpoint-relation-"*lookup_key]==compiled
        confirmed=only(r for r in observe(lookup_memory,later,frozen.frozen).checks if r.key==lookup_key)
        @test confirmed.status==:established && lookup_memory.candidates[lookup_key].supported

        counter=experience((0x03,0x02),"lookup-counter";observed=(0x05,0x06))
        counter.before[1,1]=counter.middle[1,1]=0x08
        counter.before[2,4]=counter.middle[2,4]=0x08
        counter.before[4,4]=counter.middle[4,4]=0x08
        ticket=dispatch(counter,lookup_agenda,lookup_key).frozen
        revised=only(r for r in observe(lookup_memory,counter,ticket).checks if r.key==lookup_key)
        @test revised.status==:refuted && hasproperty(revised,:revision) && !lookup_memory.candidates[lookup_key].supported

        pending=only(p for p in lookup_memory.support_relations.pairs if hasproperty(p,:refinement) && p.refinement.key==lookup_key)
        @test pending.refinement.queries==revised.revision.refuted_queries
        @test pending.events==[left.event,right.event,counter.event]
        lookup_agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(lookup_agenda))))
        lookup_memory=lookup_agenda.transitions
        staged(o)=!isnothing(get(o,:refinement,nothing)) && o.refinement.key==lookup_key
        for _ in 1:8
            T.expand_support_transitions!(lookup_memory,1)
            any(staged,lookup_memory.support_relations.offers) && break
        end
        uncompiled=filter(staged,lookup_memory.support_relations.offers)
        @test !isempty(uncompiled) && all(o->!hasproperty(o.proof,:expression),uncompiled)
        lookup_agenda=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(lookup_agenda))))
        lookup_memory=lookup_agenda.transitions
        @test filter(staged,lookup_memory.support_relations.offers)==uncompiled
        T.expand_support_transitions!(lookup_memory,256)
        replacement=("joint_lookup",4,0,(0,1),(2,0,4),(2,8,6),(3,0,5))
        new_key=only(k for (k,p) in lookup_memory.support_relations.proofs if p.phase==2 &&
            lookup_memory.candidates[k].rule.operation==replacement && p.refinement.key==lookup_key)
        proof=lookup_memory.support_relations.proofs[new_key]
        @test proof.extent==pending.events && proof.cells==fill("proven",3)
        @test length(proof.expression.inputs)==3
        @test !lookup_memory.candidates[new_key].supported
        rule=lookup_memory.candidates[new_key].rule

        outside=experience((0x03,0x02),"joint-unmeasured";observed=(0x05,0x07))
        outside.before[4,4]=outside.middle[4,4]=0x09
        view=T.EndpointView(outside.before,T.public_components(outside.before))
        values=T.support_image_input(rule,view,(0,0),proof,outside.prior.event["event_id"])
        @test values==T.endpoint_input(rule,view,(0,0))
        @test length(filter(isnothing∘last,values))==1
        joint=T.endpoint_expectation(T.JointSupportTransform([rule]),[values],view,(0,0))
        @test joint.claims[1].cells==[(2,2,1,5)] && joint.claims[1].missing==[(3,2)]
        @test Set([(7,2),(3,3)]) ⊆ Set(joint.read_set) && joint.pending==[1]

        external=experience((0x03,0x02),"joint-external";observed=(0x05,0x06))
        external.before[4,4]=external.middle[4,4]=0x08
        external.before[1,1]=external.middle[1,1]=0x09
        dispatched=dispatch(external,lookup_agenda,new_key)
        @test dispatched.prediction.payload["predicted_values"]["endpoint-relation-"*new_key]==proof
        feedback=only(r for r in observe(lookup_memory,external,dispatched.frozen).checks if r.key==new_key)
        @test feedback.status==:established && lookup_memory.candidates[new_key].supported
        @test [q.observed_value for q in feedback.queries if hasproperty(q,:variable)]==[5,6]
    end
end

@testset "A clicked split or merge supplies reusable member selectors" begin
    T=OpenEffects
    full=zeros(UInt8,3,8)
    full[2,2:6].=0x03
    cut=copy(full)
    cut[2,4]=0x00
    click=Dict("id"=>6,"x"=>2,"y"=>1)
    function entry(ref,before,frames;action=click,reset=false)
        observation=T.PublicObservation("partition","session",frames,"NOT_FINISHED",0,1,action,[6],reset)
        return (;observation,event=Dict("event_id"=>ref,"before_ref"=>before,"frame_count"=>length(frames),
            "completion"=>"confirmed","action"=>action))
    end
    for (direction,first_frame,last_frame) in (("split",full,cut),("merge",cut,full))
        prev=entry("before",nothing,[first_frame])
        after=entry(direction,"before",[first_frame,last_frame])
        regions=T.receipt_regions(after;previous=prev)
        memory=T.TransitionMemory()
        T.observe_transitions!(memory,prev.observation,after.observation,direction,"before",nothing,
            T.public_components(first_frame),T.public_components(last_frame);after_regions=regions,pattern=regions.pattern)
        roles=memory.role_language
        @test length(roles)==3
        ref,role=only(r for r in roles if last(r).members==[(0,0),(1,0)])
        @test role.reads==["before",direction] && role.witness.side==direction && role.witness.phase==1
        translated=circshift(full,(0,1))
        view=T.EndpointView(translated,T.public_components(translated))
        term=T.support_role_selector(ref,role,T.canonical_bytes(role.template))
        rule=T.SupportTransform(3,4,[term],("constant",0,0),false)
        @test first(T.support_selection(rule,view,(0,0)))==Set([(2,1),(3,1)])
        @test isempty(first(T.support_selection(rule,T.EndpointView(cut,T.public_components(cut)),(0,0))))
        outcome=copy(translated)
        outcome[2,3:4].=0x04
        offered=T.support_frontiers(view,T.EndpointView(outcome,T.public_components(outcome)),(0,1,"1"),0,
            (0,0),"later","new-before","context";language=roles)
        @test any(f->term in f.atoms,offered)
        reset=entry("reset","before",[last_frame];reset=true)
        @test isempty(T.clicked_partition_roles(prev.observation,reset.observation,regions,"before"))
    end
end
