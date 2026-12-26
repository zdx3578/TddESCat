using TddESCat, Test

@testset "原命令的控制承诺只由主选后继结清，验证和采用分别计量" begin
    T=TddESCat
    click=Dict("id"=>6,"x"=>7,"y"=>2)
    action=Dict("id"=>1)
    cmd(n)="c"*lpad(string(n),9,'0')
    function step(ref,before,n,action)
        Dict{String,Any}("completion"=>"confirmed","event_id"=>ref,"before_ref"=>before,"sequence"=>n,
            "command_ref"=>cmd(n),"response_blob"=>"pixels-"*ref,"action"=>action)
    end
    groups=Dict("training"=>"train","grant"=>"earlier","head"=>"one","tail"=>"two","more"=>"three")
    base=T.OnlineKnowledge()
    function contract(name,action,before;continuation=true,grant=nothing)
        target=(;goal="g",goal_action=click,operation=continuation ? "regress_public_goal" : "apply_public_goal_producer")
        definition=(;owner=:public_goal,target,action,ports=())
        use=(;before_ref=before,question=name,definition,scope=T.response_digest(definition),grant,training=["training"],
            participation=:dispatch,ports=continuation ? [(query="q",)] : NamedTuple[])
        return (;question=name,source=:public_goal,action,before_ref=before,control_use=use,queries=continuation ? ["q"] : String[])
    end
    grant_root=step("grant","before",4,action)
    test=contract("initial",action,"before").control_use
    path=(sources=["training"],reads=["training","grant"])
    auth=(;event="grant",group="earlier",test.scope,question="initial",status=:supported,source_outside=true,
        proof_paths=[path])
    grant=T.apply_control_evidence!(base.dependencies,test,auth,grant_root;changes=nothing,learn=true).admitted
    @test T.active_control_grant(base.dependencies,test.scope)==grant
    query=(query_ref="q",definition="rule",definition_version="v",qualification="qualification",
        before_ref="b",action,window=:final,phase=-1,port=1,semantics=:sufficient,holds=true,
        guard="proven",reads=["training","b"],qualification_origin=(question="task",evidence="proof"),
        output_reads=[(definition="expr",)])
    controls(c,event;status=:supported,progress=:unchanged,planned=nothing,group=groups[event["event_id"]],
        outside=true,binding=:not_required,joint=:not_required)=begin
        u=c.control_use
        common=(;event=event["event_id"],c.question,u.scope,participation=:dispatch,group)
        answer=(;common...,u.grant,scope_conflict=false,source_outside=outside,status,proof_paths=outside ? [path] : NamedTuple[],
            result=(advanced=progress==:advanced,))
        part=(;common...,progress,binding,joint,ports=[(;p.query,status) for p in u.ports],continuation=planned,
            request=isnothing(planned) ? nothing : (planned=planned,kind=:single,available=true),
            continuation_status=isnothing(planned) ? :not_requested : :pending)
        return answer,part
    end
    function receipt(k,e,c,a,part;claim=nothing,offer=nothing,paid=nothing,link=nothing,g=groups,withdrawal=nothing)
        name=c.question
        claims=isnothing(claim) ? NamedTuple[] : [claim]
        checks=isnothing(claim) ? NamedTuple[] : [(query_ref=claim.query_ref,event=a.event,status=:supported)]
        uses=T.freeze_scoped_uses(claims,[c],[],[])
        decision=Dict{String,Any}("scoped_uses"=>uses,"scoped_use_version"=>3,"adopted_proofs"=>[],
            "action"=>e["action"],"before_ref"=>e["before_ref"],"question_contracts"=>[c],"task_arbitration"=>(choice=(question=name,),),
            "effect_declarations"=>claims,"command_id"=>e["command_ref"])
        if !isnothing(link)
            decision["policy"]=Dict("goal_plan"=>(root_command=link.root_command,),"projected_state"=>link.state,
                "goal"=>Dict("definition"=>link.goal,"goal_action"=>click))
        end
        if !isnothing(offer)
            decision["goal_offer"]=offer
            decision["public_goal_recheck"]=(;offer.link,offer.reason)
        end
        questions=(event=a.event,questions=[(;question=name,event=a.event,queries=c.queries,status=:resolved,reason=:read)])
        result=T.settle_scoped_uses!(k,decision,[c],claims,checks,e,g,questions,Dict(name=>a),[part];
            continuation=link,followup=paid,withdrawal)
        check=Dict{String,Any}("question_settlement"=>questions,"effect_query_checks"=>checks,"control_components"=>[part],
            "scoped_settlement"=>result,"control_qualifications"=>[a],"event_ref"=>a.event)
        isnothing(paid) || (check["control_followup"]=paid)
        isnothing(link) || (check["policy"]=(feedback=link.feedback,))
        return (;event=e,decision,check,result)
    end
    head=step("head","b",7,action)
    tail=step("tail","head",8,click)
    first_contract=contract("one",action,"b";grant)
    original=(;event="head",root_command=cmd(7),state=1,goal="g",scope=first_contract.control_use.scope,
        status=:supported,feedback="achieved",next_action=click)
    function start(k,c=first_contract;link=original,withdrawal=nothing)
        a,b=controls(c,head;planned=link.next_action)
        receipt(k,head,c,a,b;claim=query,link,withdrawal)
    end
    function payment(k,mode;link=original,e=tail,next=nothing,g=groups,c=nothing,outside=true,binding=:not_required)
        q=mode in (:switched,:suspended,:withdrawn) ? "other" : "follow"
        offer=mode==:withdrawn ? nothing : (question="follow",action=link.next_action,ready=true,voting=mode!=:suspended)
        ticket=(;link,offer,reason=mode==:withdrawn ? "goal_permission_withdrawn" :
            isnothing(next) ? "offer_goal_action" : "offer_next_step")
        choice=(;question=q,action=e["action"],source=:public_goal)
        progress=mode==:unread ? :unread : mode==:refuted || !isnothing(next) ? :unchanged : :advanced
        paid=T.settle_goal_offer(ticket,link,choice,e,progress)
        target=isnothing(c) ? contract(q,e["action"],e["before_ref"];continuation=!isnothing(next)) : c
        a,b=controls(target,e;progress,status=mode in (:unread,:refuted) ? mode : :supported,
            planned=isnothing(next) ? nothing : next.next_action,group=g[e["event_id"]],outside,binding)
        receipt(k,e,target,a,b;link=next,offer=ticket,paid,g)
    end
    examples=NamedTuple[]
    for mode in (:supported,:refuted,:unread,:switched,:suspended,:withdrawn)
        k=deepcopy(base)
        d=k.dependencies
        first_step=start(k)
        request=first_step.result.request
        @test length(request.edges)==2
        @test T.current_goal_permission(d,"head")
        waiting=filter(f->f.id in request.edges,first_step.result.facts)
        @test all(r->r.outcome==:awaiting_successor,waiting)
        @test all(r->T.current_scoped_claim(d,r.scope).status==:unresolved,waiting)
        if mode==:withdrawn
            T.invalidate_dependents!(d,[grant.id])
            @test !T.current_goal_permission(d,"head")
        end
        next=payment(k,mode)
        @test next.result.payment.result==mode
        @test T.scoped_verdict(next.result,tail).goal.result==mode
        @test T.scoped_verdict(first_step.result,head).goal.pending==request.id
        @test length(next.result.facts)==2
        @test T.scoped_receipt(d,"head").result==first_step.result
        status=mode in (:supported,:refuted) ? mode : :unresolved
        for r in waiting
            after=T.current_scoped_claim(d,r.scope)
            @test after.status==status && r.id ∉ after.unread
            f=only(x for x in next.result.facts if x.resolves==r.id)
            @test T.reduce_scoped_facts([r,f,f])==T.reduce_scoped_facts([f,r])==after
            @test_throws ErrorException T.reduce_scoped_facts([r,f,merge(f,(id="double",))])
        end
        @test T.scoped_qualified(d,query)
        @test isnothing(T.active_control_grant(d,test.scope))==(mode in (:refuted,:withdrawn))
        if mode==:refuted
            retired=T.control_refutation(d,first_contract.control_use)
            @test retired.refutation.event=="tail" && retired.refutation.grant==grant.id
            @test retired.refutation.evidence==T.response_digest(next.result.payment)
        end
        generation=d.generation
        @test payment(k,mode).result==next.result
        @test d.generation==generation
        @test_throws ErrorException payment(k,mode==:supported ? :refuted : :supported)
        @test_throws ErrorException payment(k,mode;link=merge(original,(goal="stolen",)))
        @test_throws ErrorException payment(k,mode;link=merge(original,(root_command=cmd(6),)))
        @test_throws ErrorException payment(k,mode;e=merge(tail,Dict("event_id"=>"head")))
        @test_throws ErrorException payment(k,mode;e=merge(tail,Dict("before_ref"=>"other")))
        @test T.scoped_receipt(d,"head").result.request==request
        @test_throws ErrorException payment(k,mode;e=merge(tail,Dict("event_id"=>"more","sequence"=>9)))
        if mode in (:suspended,:switched,:withdrawn,:unread)
            @test all(u->u.revision.cause==mode && u.revision.since==8,next.result.updates)
        end
        recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(d))))
        @test T.scoped_prior_reads(recovered,first_step.decision["scoped_uses"])==
            T.scoped_prior_reads(d,first_step.decision["scoped_uses"])
        @test isnothing(T.active_control_grant(recovered,test.scope))==(mode in (:refuted,:withdrawn))
        history=T.scoped_prior_reads(d,first_step.decision["scoped_uses"])
        @test count(r->r.status==status,history)>=2
        retirement=T.control_refutation(d,first_contract.control_use)
        push!(examples,(;mode,first_step,next,history,retirement))
    end
    for (g,independent) in ((merge(groups,Dict("tail"=>"one")),true),(groups,false))
        k=deepcopy(base)
        start(k)
        result=payment(k,:supported;g,outside=independent).result
        @test !result.payment.independent
        @test all(r->r.outcome==:dependent && !r.eligible,result.facts)
    end
    k=deepcopy(base)
    a,b=controls(first_contract,head;planned=click)
    alternative=merge(b,(ports=[(query="q",status=:outside_branch)],))
    only_service=receipt(k,head,first_contract,a,alternative;claim=query,link=original)
    @test length(only_service.result.request.edges)==1
    @test only(f for f in only_service.result.facts if f.purpose=="control" && f.proof=="proof").outcome==:unread
    @test length(payment(k,:supported).result.facts)==1
    k=deepcopy(base)
    start(k)
    @test payment(k,:supported;binding=:unread).result.payment.result==:unread
    k=deepcopy(base)
    start(k,contract("one",action,"b"))
    @test isempty(payment(k,:supported).result.payment.resolutions)
    k=deepcopy(base)
    head_step=start(k;link=merge(original,(feedback="supported",next_action=action)))
    link=head_step.result.request.link
    endpoint_link=merge(original,(event="tail",state=2))
    intermediate=payment(k,:supported;link,e=step("tail","head",8,action),next=endpoint_link)
    @test intermediate.result.payment.result==:continued && isempty(intermediate.result.payment.resolutions)
    @test T.current_goal_permission(k.dependencies,"tail")
    isolated=deepcopy(k)
    T.invalidate_dependents!(isolated.dependencies,[grant.id])
    @test !T.current_goal_permission(isolated.dependencies,"tail")
    @test T.blocked_goal_reason(isolated.dependencies,"tail")=="goal_permission_withdrawn"
    @test isnothing(T.blocked_goal_reason(k.dependencies,"tail"))
    resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(isolated.dependencies))))
    @test T.blocked_goal_reason(resumed,"tail")=="goal_permission_withdrawn"
    final=payment(k,:supported;link=endpoint_link,e=step("more","tail",9,click))
    @test only(final.result.payment.resolutions).event=="head"
    @test all(x->x.event=="more" && x.outcome==:supported,final.result.facts)
    # The event seals are made before settlement. Reopening a public
    # prefix must retain the head reader and the payment's exact postings.
    mktempdir() do directory
        T.with_run(joinpath(directory,"scope")) do store
            first_case=only(r for r in examples if r.mode==:refuted)
            archive=deepcopy(base)
            entries=NamedTuple[]
            recorded=Set{String}()
            closure=(verdicts=Dict{String,Any}(),unfinished=Dict{String,Bool}())
            state=(knowledge=archive,service=(receipts=recorded,),intervention_closure=closure)
            function verify()
                T.verify_scoped_prefix(store,state,entries,8;frozen=false,version=3)
            end
            for item in (first_case.first_step,first_case.next)
                event=item.event
                name=event["command_ref"]*".json"
                decision_path=T.store_path(store,"decisions",name)
                T.atomic_json(decision_path,item.decision)
                event=merge(event,Dict("dispatch"=>Dict("decision_sha256"=>T.content_hash_file(decision_path))))
                row=if event["event_id"]=="head"
                    a,b=controls(first_contract,event;planned=click)
                    receipt(archive,event,first_contract,a,b;claim=query,link=original)
                else
                    payment(archive,:refuted;e=event)
                end
                T.atomic_json(T.store_path(store,"checks",name),row.check)
                push!(entries,(;event))
                push!(recorded,event["event_id"])
                closure.unfinished[event["event_id"]]=true
                @test verify()==length(entries)
                pending=length(entries)==1 ? (;link=original) : nothing
                @test T.verify_scoped_prefix(store,merge(state,(goal_pending=pending,)),entries,8;frozen=false,version=3)==length(entries)
                wrong=length(entries)==1 ? nothing : (;link=original)
                @test_throws ErrorException T.verify_scoped_prefix(store,merge(state,(goal_pending=wrong,)),entries,8;frozen=false,version=3)
            end
            token=T.scoped_payment_key(first_case.first_step.result.request.id)
            stored_request=T.scoped_receipt(archive.dependencies,"head").result.request
            @test token!=T.scoped_payment_key(stored_request.id)
            index=archive.dependencies
            marker=T.scoped_payment_key(stored_request.id)
            delete!(index.readers["head"],marker)
            @test_throws ErrorException verify()
            push!(index.readers["head"],marker)
            @test verify()==2
            delete!(index.invalid,grant.id)
            @test_throws ErrorException verify()
        end
    end
    reset=step("reset","head",8,Dict("id"=>0))
    resetcase=deepcopy(base)
    before_reset=start(resetcase)
    interrupted=T.interrupt_scoped_goal!(resetcase,reset,(;link=original))
    @test length(interrupted.boundary.facts)==2
    @test all(f->!f.eligible && isnothing(f.group) && f.outcome==:interrupted,interrupted.boundary.facts)
    @test all(u->u.revision.wake==:rebind_new_attempt && u.revision.since==8,interrupted.updates)
    @test T.interrupt_scoped_goal!(resetcase,reset,(;link=original))==interrupted
    @test T.active_control_grant(resetcase.dependencies,test.scope)==grant
    @test_throws ErrorException T.interrupt_scoped_goal!(resetcase,reset,nothing)
    @test_throws ErrorException T.interrupt_scoped_goal!(resetcase,merge(reset,Dict("completion"=>"uncertain")),(;link=original))
    @test_throws ErrorException T.interrupt_scoped_goal!(resetcase,merge(reset,Dict("response_blob"=>"another")),(;link=original))
    @test_throws ErrorException payment(resetcase,:supported)
    @test isnothing(T.interrupt_scoped_goal!(resetcase,merge(reset,Dict("before_ref"=>nothing)),nothing))
    mktempdir() do directory
        T.with_run(joinpath(directory,"scope")) do store
            name=reset["command_ref"]*".json"
            file=T.store_path(store,"attempts",name)
            restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(resetcase.dependencies))))
            verify_reset()=T.verify_goal_boundary(store,restored,reset,Set{String}(),Dict{String,Int}())
            @test_throws ErrorException verify_reset()
            T.atomic_json(file,(goal_interruption=interrupted,))
            verify_reset()
            key=T.scoped_payment_key(interrupted.boundary.request)
            delete!(restored.readers["reset"],key)
            @test_throws ErrorException verify_reset()
            push!(restored.readers["reset"],key)
            T.atomic_json(file,(goal_interruption=merge(interrupted,(updates=[],)),))
            @test_throws ErrorException verify_reset()
        end
    end
    a,b=controls(first_contract,head;progress=:advanced,planned=click)
    work=NamedTuple[]
    services=Dict("one"=>(roles=[(purpose="control",outcome=:awaiting_successor)],))
    boundary=T.scoped_control_services!(work,[first_contract],Dict("one"=>a),[b],services,head,
        T.scoped_event_root(head),original;boundaries=true)
    @test boundary.status==:boundary
    @test_throws ErrorException T.measured_goal_payment(boundary,examples[1].next.check["control_followup"],(),Dict(),(),nothing)
    if haskey(ENV,"TDDE_GOAL_SETTLEMENTS")
        T.atomic_json(ENV["TDDE_GOAL_SETTLEMENTS"],(;groups,examples,head_step,intermediate,final,reset,before_reset,interrupted))
    end
end
