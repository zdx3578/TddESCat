using Test,TddESCat

@testset "同一相位写色的条件分别准入、反驳、换位和再用" begin
    T=TddESCat
    k=(;dependencies=T.DependencyIndex(),constructions=T.RelationConstructionBank(),trials=NamedTuple[])
    groups=Dict{String,String}()
    entries=NamedTuple[]
    outputs=NamedTuple[]
    questions=NamedTuple[]
    original=UInt8[3 1 0 4 1 0 5 1 0 0]
    shifted=UInt8[0 3 1 0 4 1 0 5 1 0]
    function step(n,cmd,frame)
        local a=Dict("id"=>cmd)
        event=Dict("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,"action"=>a,
            "completion"=>"confirmed","response_blob"=>"s$n")
        observation=T.PublicObservation("sample","same",[frame],"NOT_FINISHED",0,2,a,[1,2,7],false)
        push!(entries,(;event,observation=(;frame=[[collect(row) for row in eachrow(frame)]],available_actions=[1,2,7])))
        (;event,observation)
    end
    function issue(from,to)
        frame=last(from.observation.frames)
        actions=[(;action=Dict("id"=>a)) for a in 1:2]
        menu=T.effect_menu(k,from,actions;verify=true,admitted_only=true,repair_probes=true)
        action=to.event["action"]
        if to.event["event_id"] in ("e6","e12")
            # An otherwise valid seal containing unadmitted contributions
            # must fail even in the absence of temporal release programs.
            @test isnothing(T.check_release_calls(k,from,menu.menu;admitted_only=true))
            bypass=T.effect_menu(k,from,actions;verify=true,admitted_only=false)
            @test_throws ErrorException T.check_release_calls(k,from,bypass.menu;admitted_only=true)
        end
        if to.event["event_id"]=="e12"
            # Withdraw only the sibling grant, leaving its receipt usable.
            # The repaired program can now ask its own question. Its proposed
            # experiment still supplies no committed cell or permission.
            child=deepcopy(k)
            T.revalidate_consumers!(child.dependencies;withdrawn=(survivor.admission.id,))
            restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(child.constructions))))
            @test restored.effect_failures==child.constructions.effect_failures
            function replay(;experiment=true)
                T.effect_menu(child,from,actions;verify=true,admitted_only=true,repair_probes=true,experiment)
            end
            proposed=replay()
            call=only(c for c in proposed.menu.calls if c.command==(1,-1,-1))
            @test call.proposed && all(isempty(r.writes) for r in call.response.relations)
            w=only(call.repairs)
            @test w.event=="e8" && w.before=="e7" && w.removed==3 && w.counterexample==(4,1,0)
            @test w.parent==revoked && w.definition==only(call.response.trace.parts).definition
            question=only(o.probe for o in proposed.offers if o.probe.command==call.command)
            @test question.repairs==call.repairs && question.definitions==[w.definition]
            push!(questions,(;revocation=survivor.admission.id,question,
                decision=T.bind_effect_menu(proposed.menu,action;primary=true,served=true)))
            @test w.event in question.reads && w.parent ∉ question.reads
            @test isnothing(T.check_release_calls(child,from,proposed.menu;admitted_only=true))
            @test isempty(replay(experiment=false).offers)
            @test_throws ErrorException T.effect_menu(child,from,actions;repair_probes=true)
            for (primary,served,role) in ((true,true,"primary_validation"),(false,true,"shared_validation"),
                    (false,false,"same_command"))
                bound=T.bind_effect_menu(proposed.menu,action;primary,served)
                trial=Dict("effect_invention"=>bound,"before_ref"=>from.event["event_id"],"action"=>action)
                @test only(T.scoped_applications(trial)).role==role
                @test T.scoped_applications(trial)==T.scoped_applications(T.parse_json(T.JSON.json(trial)))
            end
            forged=deepcopy(proposed.menu)
            empty!(only(c for c in forged.calls if c.command==call.command).repairs)
            @test_throws ErrorException T.check_release_calls(child,from,forged;admitted_only=true)
            empty!(child.constructions.effect_failures)
            @test !any(c->c.command==call.command && c.proposed,replay().menu.calls)
            @test_throws ErrorException T.check_release_calls(child,from,proposed.menu;admitted_only=true)
            child=merge(child,(;constructions=restored))
            @test any(c->c.command==call.command && c.proposed,replay().menu.calls)
            T.revalidate_consumers!(child.dependencies;withdrawn=(w.event,))
            @test !any(c->c.command==call.command && c.proposed,replay().menu.calls)
        end
        decision=T.bind_effect_menu(menu.menu,action)
        p=T.receipt_pattern(from,to)
        sample=(;event_id=p.event,before_id=p.before,before=frame,action=action["id"])
        push!(k.trials,(;sample,action,effects=(pattern=p,)))
        groups[p.event]=p.event
        result=T.settle_invented_response!(k,decision,from,to,p,groups)
        push!(outputs,(;decision,result))
        result
    end
    function paint(frame;both=true)
        out=copy(frame)
        for x in 2:size(frame,2)
            if frame[1,x]==1 && (frame[1,x-1]==4 || both && frame[1,x-1]==3)
                out[1,x]=2
            end
        end
        out
    end
    cmd=(1,-1,-1)
    phase()=filter(r->r.image.binding.command==cmd && r.image.program.old==1 &&
        r.image.program.value==2,collect(values(k.constructions.effect_images)))
    a=step(1,0,original)
    for n in 2:5
        b=step(n,iseven(n) ? 1 : 2,iseven(n) ? paint(original) : original)
        issue(a,b)
        a=b
    end
    @test length(phase())==2
    @test all(r->length(r.image.program.guards)==1 && isnothing(r.admission),phase())
    @test length(unique(r.image.definition for r in phase()))==2
    trained=Set(r.image.definition for r in phase())
    b=step(6,1,paint(original))
    positive=issue(a,b)
    @test count(d->d.status=="admitted",positive.generation.decisions)==2
    @test isempty(positive.generation.accepted)
    trial=only(c.response for c in outputs[end].decision.menu.calls if c.command==cmd)
    @test all(r->isempty(r.writes),trial.relations)
    @test length(trial.trace.parts)==2 && all(p->!isempty(p.cells),trial.trace.parts)
    @test all(p->p.status=="supported",positive.parts)
    @test all(r->!isnothing(r.admission),phase())
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k.constructions)))).effect_images==k.constructions.effect_images
    altered=copy(original)
    altered[1,3]=9
    a=step(7,2,altered)
    issue(b,a)
    b=step(8,1,paint(altered;both=false))
    failure=issue(a,b)
    @test count(d->d.status=="refuted",failure.generation.decisions)==1
    @test count(d->d.status=="used",failure.generation.decisions)==1
    @test length(phase())==1
    survivor=only(phase())
    @test survivor.image.definition in trained && T.effect_method_current(k.dependencies,survivor)
    revoked=only(setdiff(trained,Set([survivor.image.definition])))
    @test revoked in k.dependencies.invalid
    for n in 9:14
        next=step(n,isodd(n) ? 2 : 1,isodd(n) ? shifted : paint(shifted))
        result=issue(b,next)
        if n==10
            @test length(phase())==2
            @test count(r->isnothing(r.admission),phase())==1
            @test length(result.generation.accepted)==1
            @test only(result.generation.accepted).definition ∉ trained
            @test survivor in phase()
        elseif n==12
            @test count(d->d.status=="admitted",result.generation.decisions)==1
            mixed=only(c.response for c in outputs[end].decision.menu.calls if c.command==cmd)
            @test length(mixed.trace.parts)==2
            @test first(only(only(mixed.relations).writes))==5
            @test count(p->isnothing(p.admission),mixed.trace.parts)==1
        elseif n==14
            @test length(phase())==2
            @test count(d->d.status=="used",result.generation.decisions)==2
            @test all(part->part.status=="supported",result.parts)
        end
        @test all(r->r.image.definition!=revoked,phase())
        b=next
    end
    # Two distinct sufficient guards share one read pass, never a trial.
    @test all(o->o.decision.participation in ("no_method","same_command"),outputs)
    pair=phase()
    replacement=only(filter(r->r.image.definition!=survivor.image.definition,pair))
    @test replacement.admission.event=="e12" && survivor.admission.event=="e6"
    paid=only(c for c in outputs[end].decision.menu.calls if c.command==cmd)
    @test paid.proposed
    # Rebuild the last before image independently of the variables used
    # while generating the trajectory.
    prior=(;event=entries[13].event,
        observation=T.PublicObservation("sample","same",[shifted],"NOT_FINISHED",0,2,
            Dict("id"=>2),[1,2,7],false))
    input=T.freeze_effect_input(prior,Dict("id"=>1))
    @test T.freeze_invented_response(input,reverse(pair);verify=true)==paid.response
    ordered=T.freeze_invented_response(input,pair)
    @test ordered==paid.response && length(ordered.trace.parts)==2
    @test all(p->!isnothing(p.admission) && !isempty(p.cells),ordered.trace.parts)
    @test Set(first(only(p.cells)) for p in ordered.trace.parts)==Set([2,5])
    menu=outputs[end].decision.menu
    @test isnothing(T.check_release_calls(k,prior,menu;admitted_only=true))
    stale=deepcopy(k)
    sid=T.effect_instance_key(survivor.image)
    stale.constructions.effect_images[sid]=merge(survivor,(;admission=nothing))
    @test_throws ErrorException T.check_release_calls(stale,prior,menu;admitted_only=true)
    # A holdout supporting only the new branch cannot revoke the older
    # one. No controller can use the stale ticket even after restoration.
    ticket=Dict("effect_invention"=>outputs[end].decision,"phase_branch_version"=>2,"effect_transport_version"=>6)
    @test isnothing(T.check_effect_permissions(k.dependencies,ticket,Dict("id"=>1),"e13";context=(;knowledge=k,entry=prior)))
    reduced=deepcopy(k)
    T.revalidate_consumers!(reduced.dependencies;withdrawn=("e12",))
    @test !T.effect_method_current(reduced.dependencies,replacement)
    @test T.effect_method_current(reduced.dependencies,survivor)
    @test_throws ErrorException T.check_effect_permissions(reduced.dependencies,ticket,Dict("id"=>1),"e13";context=(;knowledge=reduced,entry=prior))
    kept=T.effect_menu(reduced,prior,[(;action=Dict("id"=>1))];verify=true)
    body=only(c.response.trace.parts for c in kept.menu.calls if c.command==cmd)
    @test only(body).definition==survivor.image.definition
    @test T.effect_method_current(k.dependencies,replacement)
    # If the archive has only one remaining comparable command the
    # withdrawal verdict still belongs to this event and must persist.
    tiny=merge(reduced,(;trials=reduced.trials[end:end],))
    lasttrial=only(tiny.trials)
    batch=T.advance_output_constructions!(tiny,Val(:phase_writes),b,lasttrial.effects.pattern,
        NamedTuple[],groups)
    @test isempty(batch.accepted) && isempty(batch.paths)
    @test only(batch.decisions)==(;definition=replacement.image.definition,status="withdrawn")
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(batch)))).decisions==batch.decisions
    @test !haskey(tiny.constructions.effect_images,T.effect_instance_key(replacement.image))
    # The executable identity survives a change of source witnesses.
    p=survivor.image.program
    guards=[merge(g,(;origins=["u1","u2"])) for g in p.guards]
    @test T.effect_program_id(merge(p,(;guards,)))==T.effect_program_id(p)
    @test T.effect_program_id(p)!=T.effect_program_id(replacement.image.program)
    if !isempty(ARGS)
        T.atomic_json(only(ARGS),(;entries,outputs,phase_branch_version=2,experiment=only(questions)))
    end
end
