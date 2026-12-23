# Re-adjudicate the very first paid application in a private dependency graph.
# Neither the original checkpoint nor the operating environment is modified.
using TddESCat,Test
const T=TddESCat

function lookup_application(store)
    for file in readdir(T.store_path(store,"checks");join=true)
        endswith(file,".json") || continue
        check=T.read_json(file)
        applied=get(get(check,"scoped_settlement",Dict()),"motion_application",nothing)
        isnothing(applied) && continue
        event=T.experiment_event(store,applied["event"])
        ref=T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
        while !isnothing(ref)
            m=T.parse_json(String(T.read_blob(store,ref)))
            if m["event"]==event["before_ref"]
                run=T.unpack_epoch_graph(store,m["graph"])["run"]
                @assert run.ticket.before==event["before_ref"]==m["cognitive_progress"]["completed"]
                @assert T.verify_cognitive_decision(store,run.ticket;verify_storage=true)===nothing
                return (;run,ref,event,check,applied)
            end
            ref=m["parent"]
        end
        error("Unbound application")
    end
    error("No paid application to test")
end

function replay_application(public_dir,output)
    ispath(output) && error("Choose a new output")
    store=T.RunStore(public_dir)
    packet=lookup_application(store)
    (;run,ref,event,check,applied)=packet
    t=run.ticket
    idx=run.state.knowledge.dependencies
    contracts=t.arbitration.contracts
    u=only(c.control_use for c in contracts if T.motion_application_use(get(c,:control_use,nothing)))
    groups=copy(run.state.confirmations.seen)
    group=check["coverage"]["confirmation_group"]
    groups[event["event_id"]]=group
    @assert t.before==u.before_ref==event["before_ref"] && u.grant==T.active_control_grant(idx,u.scope)
    @assert u.return_receipt==T.motion_return_read(idx,u.grant)
    @assert t.decision_sha256==event["dispatch"]["decision_sha256"]
    before=T.experiment_entry(store,T.experiment_event(store,t.before))
    after=T.experiment_entry(store,event)
    @assert T.check_dispatch_permissions(idx,t,event["action"],t.before;obs=before.observation)===nothing
    wire(x)=T.parse_json(T.JSON.json(x))
    orig=T.read_json(T.store_path(store,"decisions",event["command_ref"]*".json"))
    @assert wire(u.application)==only(v["control_use"]["application"] for v in orig["question_contracts"]
        if !isnothing(get(v,"control_use",nothing)) && haskey(v["control_use"],"application"))
    needs_member=get(orig,"unclaimed_version",0)>=8 && T.needs_motion_repaint(u.application.rows)
    version=needs_member ? 3 : 2
    upgrade=merge(orig,Dict("motion_application_version"=>version))
    if needs_member
        members=t.decision_record["member_forecast"]
        fresh=T.freeze_motion_application(u,idx,groups,r->T.experiment_event(store,r),
            r->T.experiment_entry(store,r).observation;members,repaint=true)
        @assert Base.structdiff(fresh,(repaint=nothing,))==u.application
        u=merge(u,(application=fresh,))
        @assert T.check_motion_application(idx,u,true;members,obs=before.observation,repaint=true)===nothing
        contracts=[T.motion_application_use(get(c,:control_use,nothing)) ? merge(c,(control_use=u,)) : c
            for c in contracts]
        upgrade["question_contracts"]=wire(contracts)
        @assert T.verify_member_motion!(idx,before.observation,members,event,upgrade)===nothing
    end
    controls=T.settle_control_uses!(idx,[u],before.observation,after.observation,event,u.cutoff,groups)
    result=controls[u.question]
    component=T.control_components(u,result,before.observation,after.observation,event,
        (effects=(),endpoints=()),nothing;version=orig["control_components_version"])
    @assert wire(result)==only(check["control_qualifications"])
    @assert wire(component)==only(check["control_components"])
    questions=[(;question=r["question"],event=r["event"],queries=r["queries"],status=Symbol(r["status"]))
        for r in check["question_settlement"]["questions"]]
    settle=(;event=event["event_id"],questions)
    choice=copy(t.decision_record)
    @assert isempty(orig["scoped_uses"]["constructed"])
    choice["motion_application_version"]=version
    choice["motion_priority_version"]=1
    choice["adopted_proofs"]=get(choice,"adopted_proofs",NamedTuple[])
    @assert wire(choice["scoped_uses"])==orig["scoped_uses"]
    prepayment=deepcopy(idx)
    close_service(g=idx,withdrawal=nothing)=T.settle_scoped_uses!((dependencies=g,),choice,contracts,(),(),event,groups,
        settle,controls,[component];before=before.observation,after=after.observation,withdrawal)
    paid=close_service()
    @assert close_service()==paid
    m=paid.motion_application
    unchanged=needs_member ? Base.structdiff(m,(repaint=nothing,disjoint=nothing)) : m
    @assert wire(Base.structdiff(unchanged,(supports=nothing,)))==filter(kv->first(kv)!="supports",applied)
    prior(rows)=needs_member ? filter(x->x.scope!=m.repaint.scope,rows) : rows
    @assert wire(prior(paid.facts))==check["scoped_settlement"]["facts"]
    @assert wire(prior(paid.updates))==check["scoped_settlement"]["updates"]
    @assert length(m.supports)==2+needs_member && m.selected==first(m.supports) && T.valid_motion_supports(m)
    forecasts=needs_member ? (m.results...,m.repaint) : m.results
    scope=T.control_service_scope(u.question,u.scope)
    function consult(g)
        service=T.scoped_receipt(g,m.event)
        @assert service.result.motion_application==m
        @assert T.verify_application_evidence(g,service,upgrade,event,before,after)===nothing
        grant=T.active_control_grant(g,u.scope)
        payment=isnothing(grant) ? nothing : T.motion_return_read(g,grant)
        priority=isnothing(payment) ? nothing : T.motion_priority_read(g,u.question,u.scope,payment,nothing)
        retained=[r.id for r in forecasts if r.id ∉ g.invalid]
        state=T.current_scoped_claim(g,scope)
        @assert length(state.support)<=1 && isempty(state.against)
        return (;retained,state,grant=!isnothing(grant),paid=!isnothing(payment),priority)
    end
    baseline=consult(idx)
    println("Restored one payment at ",event["event_id"],", service ",baseline.state.status)
    flush(stdout)
    a,b=m.supports[1:2]
    cases=NamedTuple[]
    function withdraw(reason,ids)
        g=deepcopy(idx)
        for id in ids
            T.invalidate_dependents!(g,[id])
        end
        first_read=consult(g)
        restored=T.restore_dependency_index(g.readers,g.invalid,g.owners,g.generation,g.watches)
        @assert consult(restored)==first_read
        if reason==:preferred
            encoded=T.JSON.json(T.pack_cognition(restored))
            copy=T.unpack_cognition(T.parse_json(encoded))
            @assert consult(copy)==first_read
            @assert only(first_read.priority.issued).read==b
        end
        push!(cases,(;reason,ids,first_read))
        return first_read
    end
    for (reason,ids) in ((:preferred,[a]),(:alternative,m.supports[2:end]),(:both,m.supports),
            (:reversed,reverse(m.supports)),
            (:service,[m.control]),(:grant,[m.grant]),(:return,[m.resolution]),
            (:calibration,[u.definition.target.meter_motion.binding.calibrated_at]))
        trial=withdraw(reason,ids)
        @assert (reason in (:preferred,:alternative))==(trial.state.status==:supported)
    end
    @assert cases[3].first_read==cases[4].first_read
    if needs_member
        route=last(u.application.rows).member
        lost=withdraw(:member,[route.method])
        @assert lost.state==baseline.state && only(lost.priority.issued).available==m.supports[2:end]
        @assert lost.retained==m.disjoint && only(lost.priority.issued).read==m.repaint.id
        @assert !m.separate && m.selected ∉ m.disjoint
        raw=first(last(u.application.rows).sources)
        @assert raw in route.sources
        detached=withdraw(:displaced_source,[raw])
        @assert detached.retained==[first(m.results).id]
    end
    for (label,c) in zip(("motion-selected","motion-alternate","motion-both"),cases[1:3])
        key=string(event["sequence"],"/",label)
        g=deepcopy(prepayment)
        settled=close_service(g,key)
        @assert settled.facts==paid.facts && settled.motion_application==m && settled.withdraw==c.ids
        @assert close_service(g,key)==settled
        @assert consult(g)==c.first_read
        reconstructed=T.restore_dependency_index(g.readers,g.invalid,g.owners,g.generation,g.watches)
        T.check_scoped_cut(reconstructed,T.scoped_withdrawal(key),T.scoped_receipt(reconstructed,m.event),())
        @assert consult(reconstructed)==c.first_read
        println(key," retained ",length(c.first_read.retained)," status ",c.first_read.state.status)
    end
    @assert consult(idx)==baseline
    T.atomic_json(output,(;manifest=ref,seal=t.decision_sha256,original_version=orig["motion_application_version"],
        version,before=t.before,application=m,baseline,cases,dispatches=0))
end

if abspath(PROGRAM_FILE)==@__FILE__
    replay_application(ARGS...)
end
