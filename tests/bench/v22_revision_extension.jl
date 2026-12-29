# Run under the *issuing* project. This reader does not write to the
# historical run, resume its controller or alter its closed action budget.
module RevisionExtension
using TddESCat, SHA
const T=TddESCat
const N=T.NativeActionCategory
const R=T.GeneratedReads
emit(x)=(println(T.JSON.json(x)); flush(stdout))
trace(txt)=(println(stderr,txt); flush(stderr))

function restore(path,head)
    store=T.RunStore(path)
    cfg=T.load_run_config(T.store_path(store,"agent.toml"))
    records=T.recover_run(store;read_only=true)
    trace("Read original signed actions")
    @assert T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]==head
    # The final checkpoint has closed pending confirmation groups because
    # the ordinary budget ended. The preceding settled parent holds the exact
    # same receipt before closing the session. Never invent a fresh group.
    final=T.parse_json(String(T.read_blob(store,head)))
    resumed=final["parent"]
    cut=T.parse_json(String(T.read_blob(store,resumed)))
    entry=last(records)
    @assert final["build"]==cut["build"]==T.parse_json(T.JSON.json(T.cognitive_build(store,cfg)))
    @assert final["changes"]["phase"]==cut["changes"]["phase"]=="settled"
    @assert final["sequence"]==cut["sequence"]==entry.event["sequence"]
    @assert final["event"]==cut["event"]==entry.event["event_id"]
    @assert final["response"]==cut["response"]==entry.event["response_blob"]
    run=T.unpack_epoch_graph(store,cut["graph"])["run"]
    @assert isnothing(run.ticket) && isnothing(run.intervention) && !run.diagnosis_final
    release=cut["knowledge_release"]
    actual=T.release_descriptor(run.state,release["library"];construction=haskey(release["pending"],"open_construction"))
    @assert T.parse_json(T.JSON.json(actual))==release
    T.current_learning_library(T.store_path(store,"publication");head=release["library"])
    T.checked_recovery_protocol(T.read_json(T.store_path(store,"learning","session.json")),run,false)
    trace("Restored exact build and settled head")
    (;store,entry,resumed,run.state,steps=length(records)-1)
end

function offer(k,d,obs,before,command,sequence,confirmation)
    action=Dict("id"=>command)
    cmd=T.action_key(action)
    frame=last(obs.frames)
    reader=T.freeze_generated_reads(d,k.dependencies,obs,before,action)
    R.permissions(k.dependencies,obs,before,action,reader)
    pair=T.generated_prediction_pair(d,before,action)
    cap=T.freeze_portfolio(k,frame,before,action,sequence,pair,reader.reads)
    @assert isempty(intersect(cap.proof.sources,k.dependencies.invalid))
    out=Dict{String,Any}("scoped_use_version"=>6,"generated_read_version"=>reader.version,
        "before_ref"=>before,"action"=>action,"generated_reads"=>reader,"capability"=>cap,
        "scoped_uses"=>T.freeze_scoped_uses((),(),(),()))
    if !isnothing(confirmation) && confirmation.action==action
        out["repeat_confirmation"]=confirmation
    end
    T.finalize_scoped_uses!(out,k.dependencies)
    generated=T.freeze_generated_methods(k,frame,before,cmd,sequence;decision_record=out)
    T.check_method_permission(k.dependencies,generated,before,cmd)
    out["generated_methods"]=generated
    T.verify_program_dispatch(out)
    out
end

function prepare(parent,reader)
    (;entry,state)=parent
    obs=entry.observation
    before=entry.event["event_id"]
    sequence=entry.event["sequence"]+1
    k=state.knowledge
    h=T.revision_history(k)
    item=h.active[reader]
    @assert reader ∉ k.dependencies.invalid && h.sequence==sequence-1
    @assert item.purpose==:aggregate && item.generation>1 && !isnothing(item.method)
    @assert h.previous.event==before && obs.state=="NOT_FINISHED"
    d=R.History()
    R.refresh!(d,k,obs,before)
    @assert length(d.samples)==parent.steps
    # A menu carrying coordinates would need its actual admitted click set.
    @assert !isempty(obs.available_actions) && all(in(1:5),obs.available_actions)
    conf=deepcopy(state.confirmations)
    T.close_confirmation_boundary!(conf,obs,before)
    scene=T.relation_context(obs)
    live=haskey(state.relations.history_scopes,scene) ?
        T.confirmed_history_read(state.relations,obs,before;context=scene) : nothing
    confirmation=T.repeat_confirmation_candidate!(conf,obs,before;history_cell=T.qualified_history_read(live))
    choices=Dict{String,Any}[]
    menu=NamedTuple[]
    for id in sort(obs.available_actions)
        plan=offer(k,d,obs,before,id,sequence,confirmation)
        cap=plan["capability"]
        calls=filter(c->c.id==reader,plan["generated_methods"].calls)
        push!(menu,(;cap.command,cap.seal,calls))
        isempty(calls) || push!(choices,plan)
    end
    source=(;item.events,item.groups,teaching=sort!(collect(item.teaching)),item.ports,item.binding,item.method)
    proposal=(;before,sequence,parent.resumed,parent.steps,reader,source,menu,choices,confirmation)
    trace("Sealed complete matching set before new outcomes")
    (;proposal,conf)
end

function pay(parent,conf,plan,input)
    action=plan["action"]
    prior=parent.entry.observation
    # The physical prefix has been independently replayed on a fresh GUID.
    # This copy transports identity of the session only. The original group,
    # pending obligations, source names, requests and tests are preserved.
    guid=input["guid"]
    @assert guid!=prior.guid
    frame=last(prior.frames)
    before=T.PublicObservation(prior.game_id,guid,prior.frames,prior.state,prior.levels_completed,
        prior.win_levels,prior.action,prior.available_actions,prior.full_reset)
    localgroups=deepcopy(conf)
    for group in values(localgroups.groups)
        group.guid==prior.guid && (group.guid=guid)
    end
    @assert localgroups.seen==conf.seen && localgroups.pending==conf.pending
    k=deepcopy(parent.state.knowledge)
    methods=plan["generated_methods"]
    T.check_method_permission(k.dependencies,methods,methods.before,methods.command)
    R.permissions(k.dependencies,before,methods.before,action,plan["generated_reads"])
    @assert methods==T.freeze_generated_methods(k,frame,methods.before,methods.command,
        methods.sequence;decision_record=plan)
    event=input["event"]
    @assert event["action"]==action && event["before_ref"]==methods.before && event["sequence"]==methods.sequence
    @assert event["dispatch"]["decision_sha256"]==T.program_digest(plan)
    @assert event["response_blob"]==bytes2hex(sha256(input["raw"]))
    after=T.validate_response(codeunits(input["raw"]),before.game_id,guid,action)
    selected=get(plan,"repeat_confirmation",nothing)
    if isnothing(selected) && !isnothing(localgroups.pending)
        T.interrupt_effect_confirmation!(localgroups,"intervening_public_event")
    end
    observed=T.observe_effect_confirmation!(localgroups,(;event=parent.entry.event,observation=before),
        (;event,observation=after),action;selected)
    group=T.confirmation_group(localgroups.seen,event["event_id"])
    if !isnothing(selected)
        @assert selected.group==group
    end
    boundary=T.receipt_query_boundary(before,after).history
    capability=T.settle_portfolio!(k,before,after,event,plan["capability"])
    applications=T.scoped_program_receipts(plan,event,nothing,nothing,before,after;capability)
    reads=T.settle_generated_reads!(k.dependencies,before,after,event,plan["generated_reads"])
    generated=T.settle_generated_methods!(k,methods,frame,last(after.frames),event["event_id"],group;
        boundary,frames=after.frames,decision_record=plan,capability,generated_reads=reads)
    check=(;generated_reads=reads,capability,generated_methods=generated,scoped_settlement=(;applications))
    (;event,boundary,group,confirmation=observed,check)
end

function exercise()
    request=T.parse_json(readline())
    parent=restore(only(ARGS),request["head"])
    (;proposal,conf)=prepare(parent,request["reader"])
    emit(merge(proposal,(;head=request["head"])))
    # No input is read until all eligible plans have been returned.
    eof(stdin) && return
    outcomes=T.parse_json(readline())
    @assert length(outcomes)==length(proposal.choices)
    for (plan,physical) in zip(proposal.choices,outcomes)
        emit(pay(parent,conf,plan,physical))
        GC.gc()
    end
    pointer=T.store_path(parent.store,"learning","cognitive-current.json")
    @assert T.read_json(pointer)["manifest"]==request["head"]
    trace("Original checkpoint remained unchanged")
end
N.with_backend(exercise,N.contract())
end
