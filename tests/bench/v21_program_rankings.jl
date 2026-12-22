# Usage: julia --project=julia/TddESCat tests/bench/v21_program_rankings.jl PUBLIC MANIFEST
# Recompute program inputs from a settled, pre-dispatch checkpoint. No SDK or
# write route. The current library and later actions are never used as evidence.
using TddESCat, TOML
const T=TddESCat

function frozen_offer(public_dir,digest)
    occursin(r"^[a-f0-9]{64}$",digest) || error("Expected a checkpoint identity")
    store=T.RunStore(public_dir)
    m=T.parse_json(String(T.read_blob(store,digest)))
    event=T.experiment_event(store,m["event"])
    entry=T.experiment_entry(store,event)
    r=T.unpack_epoch_graph(store,m["graph"])["run"]
    event["event_id"]==m["cognitive_progress"]["completed"]==r.state.knowledge.receipt.event &&
        event["response_blob"]==m["response"] && event["sequence"]==m["sequence"] && isnothing(r.ticket) ||
        error("Expected a completed checkpoint without a dispatch")
    session=T.read_json(joinpath(public_dir,"learning","session.json"))
    coordinates=TOML.parsefile(joinpath(public_dir,"agent.toml"))["search"]["max_action_coordinates"]
    return (;store,entry,digest,session,coordinates,state=r.state,release=m["knowledge_release"]["library"])
end

function pinned_training(public_dir,h,dir)
    ref=h.release["construction"]
    source=joinpath(public_dir,"publication")
    T.read_construction_record(source,ref) # validate content before copying
    name="construction-"*ref*".json"
    cp(joinpath(source,name),joinpath(dir,name))
    write(joinpath(dir,"current.json"),T.JSON.json(h.release))
    return T.typed_prediction_training_reader(dir)
end

function scoring_inputs(h,training)
    obs=h.entry.observation
    (;knowledge,history,relations,confirmations,measurement)=h.state
    event=h.entry.event
    before=event["event_id"]
    T.next_effect_definition_prefix!()
    T.meter_context!(measurement,obs)
    meters=collect(values(measurement.bindings))
    ctx=T.relation_context(obs)
    live=haskey(relations.history_scopes,ctx) ? T.confirmed_history_read(relations,obs,before;context=ctx) : nothing
    seq=Dict{String,Int}()
    row=event
    while true
        haskey(seq,row["event_id"]) && error("Cyclic event prefix")
        seq[row["event_id"]]=row["sequence"]
        isnothing(row["before_ref"]) && break
        row=T.experiment_event(h.store,row["before_ref"])
    end
    version=h.session["projected_receipt_successor_version"]
    h.session["cognitive_closure_version"]>=30 && h.session["typed_prediction_training_version"]==1 &&
        h.session["projected_effect_qualification_version"]==1 && version in (1,2,3) ||
        error("Expected a versioned projected evidence protocol")
    successors=T.receipt_successor_readers(relations,r->T.experiment_event(h.store,r),
        e->T.experiment_entry(h.store,e),event["sequence"]+1,T.goal_history_width(knowledge);partitioned=version>=3)
    evidence=(;sequence_by_event=seq,review_successors=h.session["projected_distinction_version"]>=4,
        confirmation_groups=confirmations.seen,prediction_training=training,receipt_successors=successors.successor)
    return (;obs,knowledge,history,live,meters,evidence,guard=T.GuardQueryFrame(before,last(obs.frames)),h.coordinates)
end

function score(inputs,cursor,root;step_demand=false,identities=isnothing(root) ? nothing : root.identities,identity_mode=:reuse)
    (;knowledge,obs,history,live,meters,evidence,guard,coordinates)=inputs
    trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
    stats=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        @timed T.program_ranking(root,knowledge,obs,history,cursor,coordinates,meters,live,
                                 evidence,guard;step_demand,identities,identity_mode)
    end
    costs=(;stats.time,stats.bytes,reads=get(trace.counters,"numeric_read_requests",0),
            actions=length(stats.value.ranked),reuse=Dict(k=>T.reuse_summary(v) for (k,v) in trace.reuse))
    return stats.value,costs
end

function commitments(row)
    chosen=isnothing(row.chosen) ? nothing : row.chosen.model.rule.id
    sources=[(;id=s.model.rule.id,s.expected,claims=sort!([q.query_ref for q in values(s.proofs)]))
             for s in row.effect_sources]
    # Include guards, qualifications, timed outputs, evidence and withdrawals
    # in addition to command order, winners and projected pixels.
    queries=[T.content_hash(T.JSON.json((q.query_ref,q.reads,T.effect_claim_prediction(q))))
             for f in row.forecasts for q in f.claims]
    return (;row.action,row.rank,row.reason,row.rejected,row.projection,row.projection_contract,
        row.projection_conflicts,chosen,sources,queries)
end

function accepted(cursor,view)
    click=cursor.program.steps[cursor.next_step]["action"]["id"]==6
    hits=click ? T.qualified_program_commands(cursor,view) : ()
    return [row for row in view.ranked if T.program_accepts_action(cursor,row.action["id"]) &&
            (!click || length(hits)==1 && row.action==only(hits).action)]
end

function selected(cursor,view)
    row=T.current_program_step(cursor,view)
    isnothing(row) && return nothing
    return (;row.action,row.program_ports,row.projection,interface=row.program_application.interface)
end

function compare_inputs(h,inputs)
    println(T.JSON.json((;manifest=h.digest,before=h.entry.event["event_id"],release=h.release,
                          programs=length(inputs.knowledge.programs))))
    flush(stdout)
    root=T.ProgramRankingRoot()
    seen=Dict{Tuple,Vector}()
    complete=0
    try
        for program in inputs.knowledge.programs
            cursor=T.ProgramCursor(program,1,Any[])
            shared,cost=score(inputs,cursor,root)
            ref=accepted(cursor,shared)
            key=Tuple(T.action_key(r.action) for r in ref)
            expected=get!(() -> commitments.(ref),seen,key)
            # Exercise the private path even when this public frame has
            # a shared root. This is a comparison, not a claimed saving.
            # Explicit controls are charged as executions. All modes use
            # the same models, and only the two computed names can be shared.
            identity_mode=(:observe,:verify,:reuse)[mod1(complete+1,3)]
            private,local_cost=score(inputs,cursor,nothing;step_demand=true,
                identities=root.identities,identity_mode)
            isequal(commitments.(private.ranked),expected) || error("Changed eligible program inputs")
            step=selected(cursor,shared)
            isequal(selected(cursor,private),step) || error("Changed executable step")
            complete+=1
            println(T.JSON.json((;program=program.definition,cost,local_cost,identity_mode,
                commands=collect(key),declarations=sum(length(x.queries) for x in expected;init=0),
                selected=isnothing(step) ? nothing : step.action)))
            flush(stdout)
        end
    finally
        close(root)
    end
    complete>0 || error("No program opportunity in this checkpoint")
    println(T.JSON.json((;compared=complete,shared=T.reuse_summary(root.cache.work),
                         names=T.reuse_summary(root.identities.work))))
end

function check_ranking(public_dir,digest)
    h=frozen_offer(public_dir,digest)
    mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        T.with_session_learning(h.session,false) do
            compare_inputs(h,scoring_inputs(h,training))
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==2 || error("Expected PUBLIC and a settled MANIFEST digest")
    check_ranking(ARGS...)
end
