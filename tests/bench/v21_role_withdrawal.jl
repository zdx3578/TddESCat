# Audit an original compact ticket without contacting an environment.
# Each withdrawal uses its own dependency index, copied from the sealed ticket.
using TddESCat, Test
const T=TddESCat

function role_counterfactuals(state)
    memory=state.relations.transitions
    idx=state.knowledge.dependencies
    @test memory.dependencies===idx
    confirmations=state.confirmations.seen
    cases=NamedTuple[]
    multiple=distinct=disjoint=0
    for name in sort!(collect(keys(memory.role_language)))
        startswith(name,"definition-role/") || continue
        role=memory.role_language[name]
        paths=T.role_occurrences(role)
        length(paths)>1 || continue
        multiple+=1
        length(unique(row.reads for row in paths))>1 || continue
        distinct+=1
        live=T.live_role_occurrence(idx,name,role)
        isnothing(live) && continue
        groups(r)=Set(get(confirmations,event,nothing) for event in r.reads)
        first_groups=groups(live)
        nothing in first_groups && continue
        other=findfirst(r->nothing ∉ groups(r) && isdisjoint(first_groups,groups(r)),paths)
        isnothing(other) && continue
        disjoint+=1
        language=Dict(name=>role)
        for job in memory.role_reopen
            name in job.added && job.bindings[name]==live || continue
            data=memory.support_observations[job.scope][job.source]
            pair=(data.previous,job.source)
            canonical=T.canonical_bytes(role.template)
            canonical in data.changed_forms || continue
            view=T.EndpointView(data.before,T.public_components(data.before))
            function choices(index)
                values=T.support_relation_roles(data,view,language;dependencies=index)
                return [s.source_reads for (ink,s) in values if s.kind=="definition" && s.ref==name]
            end
            @test only(choices(idx))==live.reads
            # Keep the reader's own example and every alternative path
            # intact unless it actually reads the withdrawn source.
            cut=findfirst(event->event ∉ pair,live.reads)
            isnothing(cut) && continue
            ref=live.reads[cut]
            reduced=deepcopy(idx)
            T.invalidate_dependents!(reduced,[ref])
            survivor=T.live_role_occurrence(reduced,name,role)
            @test !isnothing(survivor) && survivor.reads==only(choices(reduced))
            @test isdisjoint(survivor.reads,[ref])
            # The first usable replacement can itself be a sibling proof.
            # Only report a separately confirmed support when it is really read.
            isdisjoint(first_groups,groups(survivor)) && nothing ∉ groups(survivor) || continue
            expired=unique([first([k for k in path.reads if k ∉ pair]) for path in paths
                if all(k->k!=ref,path.reads) && any(k->k ∉ pair,path.reads)])
            all(path->ref in path.reads || !isdisjoint(expired,path.reads),paths) || continue
            # Replay the real pending job. Its previous binding must fail, and
            # a new job must freeze the replacement before it can read pixels.
            scratch=T.TransitionMemory()
            scratch.dependencies=reduced
            scratch.role_language=memory.role_language
            scratch.support_observations[job.scope]=memory.support_observations[job.scope]
            @test isnothing(T.frozen_support_roles(scratch,job))
            reopened=only(scratch.role_reopen)
            bindings=T.frozen_support_roles(scratch,reopened)
            @test bindings[name]==survivor && job.bindings[name]==live
            trigger,phase=job.scope
            after=T.EndpointView(data.after,T.public_components(data.after))
            fs=T.support_frontiers(view,after,trigger,phase,data.origin,job.source,data.previous,
                data.context;language=bindings,reopening=true,edits=get(data,:edits,nothing),
                residuals=[memory.residual_problems[id] for id in get(data,:residuals,())])
            selected=unique([s for f in fs for s in f.atoms if s.kind=="definition" && s.ref==name])
            @test only(selected).source_reads==survivor.reads
            output=T.support_relation_read(data,view,first(role.template)[3],only(selected))
            @test !isnothing(output) && !isempty(output)
            pixels=sort!([(x,y,v) for ((x,y),v) in output])
            saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(reduced))))
            @test choices(saved)==[survivor.reads]
            T.invalidate_dependents!(saved,expired)
            @test name in saved.invalid && isempty(choices(saved))
            direct=deepcopy(idx)
            T.invalidate_dependents!(direct,[name])
            @test isempty(choices(direct))
            @test only(choices(idx))==live.reads
            push!(cases,(;name,pair,job.scope,original=live,withdrawn=ref,replacement=survivor,
                expired,paths=collect(paths),restored=true,late=false,pixels,
                frozen=job.reads,rebound=reopened.reads))
            break
        end
    end
    return (;multiple,distinct,disjoint,cases)
end

function motion_counterfactuals(store,run)
    t=run.ticket
    @test T.verify_cognitive_decision(store,t;verify_storage=true)===nothing
    contracts=t.arbitration.contracts
    c=only(r for r in contracts if hasproperty(get(r,:control_use,nothing),:return_receipt))
    use=c.control_use
    paid=use.return_receipt
    d=use.definition
    idx=run.state.knowledge.dependencies
    function consult(index)
        grant=T.active_control_grant(index,use.scope)
        payment=isnothing(grant) ? nothing : T.motion_return_read(index,grant)
        proof=T.metered_prefix(use,store,t.before,use.cutoff)
        @test proof==use.replication
        value=if isdisjoint(use.replication_basis,index.invalid)
            raw=T.experiment_entry(store,T.experiment_event(store,t.before)).observation
            x=d.target
            projected=T.projected_motion_frame(last(raw.frames),x.role,x.binding.point,x.destination,x.meter_motion)
            (;projected.input,projected.expected,frame=T.content_hash(vec(projected.frame)))
        end
        permit=!isnothing(grant) && !isnothing(payment) && !isnothing(value)
        check()=T.check_dispatch_permissions(index,t,t.item.action,t.before)
        if permit
            @test check()===nothing
        else
            @test_throws ErrorException check()
        end
        return (;permit,prediction=value,grant=!isnothing(grant),payment=!isnothing(payment))
    end
    baseline=consult(idx)
    @test baseline.permit
    function cut(ref)
        index=deepcopy(idx)
        T.invalidate_dependents!(index,[ref])
        return consult(index)
    end
    control=cut(use.grant.id)
    reversal=cut(paid.resolution)
    common=cut(d.target.meter_motion.binding.calibrated_at)
    @test !control.permit && !control.grant && baseline.prediction==control.prediction
    @test !reversal.permit && reversal.grant && !reversal.payment && baseline.prediction==reversal.prediction
    @test !common.permit && !common.grant && isnothing(common.prediction)
    @test consult(idx)==baseline
    return (;question=c.question,use.scope,paid,baseline,control,payment=reversal,common)
end

function audit_ticket(public,output)
    store=T.RunStore(public)
    head=T.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    m=T.parse_json(String(T.read_blob(store,head)))
    run=T.unpack_epoch_graph(store,m["graph"])["run"]
    @test run.ticket.before==m["event"]
    roles=role_counterfactuals(run.state)
    println((roles.multiple,roles.distinct,roles.disjoint,length(roles.cases)))
    flush(stdout)
    motion=motion_counterfactuals(store,run)
    result=(;head,before=run.ticket.before,seal=run.ticket.decision_sha256,roles,motion,dispatches=0)
    ispath(output) && error("Use a new audit output")
    T.atomic_json(output,result)
    @test !isempty(roles.cases)
end

@testset "真实角色替代、控制资格和返回付款独立撤回" begin
    audit_ticket(ARGS...)
end
