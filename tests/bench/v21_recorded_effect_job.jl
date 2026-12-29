# Read a terminal sequence of original roots and rederive its two maintenance
# steps in a separate copy. This historical reader never writes a cognitive
# pointer under a previous build or runs an environment or search worker.
using Test,TddESCat
const T=TddESCat

function original_effect_build(store,config,original)
    paths=joinpath(original,"julia","TddESCat","src")
    run=readchomp(`git -C $original rev-parse HEAD`)
    isempty(readchomp(`git -C $original status --porcelain`)) || error("Modified original checkout")
    rows=[T.content_hash(read(joinpath(paths,f))) for f in sort(readdir(paths)) if endswith(f,".jl")]
    current=T.cognitive_build(store,config)
    checked=merge(current,(;julia_sources=T.content_hash(T.JSON.json(rows))))
    return (;run,checked,reader=current.julia_sources)
end

function recorded_effect_job(source,original,destination)
    !ispath(destination) || error("Choose a fresh copy")
    startswith(relpath(destination,source),".."*Base.Filesystem.path_separator) || error("Require a separate copy")
    cp(source,destination)
    store=T.RunStore(destination)
    events=T.recover_run(store;read_only=true)
    entry=last(events)
    config=T.load_run_config(joinpath(destination,"agent.toml"))
    session=T.read_json(joinpath(destination,"learning","session.json"))
    @assert !session["frozen"] && config.learning["background_search"]
    build=original_effect_build(store,config,original)
    pointer=T.store_path(store,"learning","cognitive-current.json")
    final=T.read_json(pointer)["manifest"]
    cursor=final
    roots=NamedTuple[]
    while true
        m=T.parse_json(String(T.read_blob(store,cursor)))
        @assert m["event"]==entry.event["event_id"] && m["response"]==entry.event["response_blob"]
        @assert m["build"]==T.parse_json(T.JSON.json(build.checked))
        m["changes"]["phase"]=="settled" || break
        pushfirst!(roots,(;ref=cursor,release=T.read_construction_cursors(store,m["knowledge_release"])))
        cursor=m["parent"]
    end
    length(roots)==3 || error("Expected settlement, effect preparation and publication")
    T.atomic_json(pointer,Dict("manifest"=>first(roots).ref))
    return T.with_knowledge_run(destination) do writer
        saved=T.recover_cognition(writer,events;build=build.checked)
        @assert isempty(saved.remaining) && saved.digest==first(roots).ref
        run=saved.owners["run"]
        @assert isnothing(run.ticket) && isnothing(run.intervention)
        T.checked_recovery_protocol(session,run,false)
        (;state,jobs)=run
        directory=T.store_path(writer,"publication")
        tx=T.library_transaction(directory)
        function sample()
            return (;slot=state.knowledge.learning_jobs,waiting=length(state.pairs),
                tasks=length(state.knowledge.constructions.queue),inflight=jobs.inflight,
                publications=length(jobs.publications),generation=state.knowledge.dependencies.generation)
        end
        samples=NamedTuple[sample()]
        @show first(samples)
        flush(stdout)
        function inspect(next)
            jobs=next
            !isempty(tx.added) && T.stage_relation_reinterpretations!(state.knowledge,directory,tx.added)
            T.sync_support_language!(state.relations.transitions,state.knowledge.role_language)
            step=length(samples)+1
            release=T.parse_json(T.JSON.json(T.release_descriptor(state,tx.head)))
            changed=[k for k in keys(release) if !isequal(release[k],roots[step].release[k])]
            isempty(changed) || error("Changed historical knowledge release at step $step in $changed")
            empty!(tx.added)
            push!(samples,sample())
            @show last(samples)
            flush(stdout)
        end
        result=T.with_session_learning(session,false) do
            applied=T.resume_effect_job!(inspect,writer,config,entry,state,jobs;sources=events)
            @assert applied.prepared && applied.status=="assessed"
            @assert isnothing(T.resume_effect_job!(inspect,writer,config,entry,state,jobs;sources=events))
            applied
        end
        @assert length(samples)==3 && samples[1].tasks<samples[2].tasks==samples[3].tasks
        @assert samples[1].slot+1==samples[2].slot==samples[3].slot
        @assert samples[1].waiting-samples[3].waiting==config.learning["batch_confirmed_events"]
        @assert samples[2].inflight==result.job && isnothing(samples[3].inflight)
        @assert result.publication==last(roots).release["library"]["publication"]
        @assert T.read_json(pointer)["manifest"]==first(roots).ref
        @assert T.read_json(joinpath(source,"learning","cognitive-current.json"))["manifest"]==final
        @assert T.records(writer,"commands")==T.records(T.RunStore(source),"commands")
        return (;original=build.run,reader_sources=build.reader,original_sources=build.checked.julia_sources,
            event=entry.event["event_id"],roots=getproperty.(roots,:ref),samples,result,extra_dispatches=0)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==4 || error("Expected original PUBLIC, original checkout, new copy and report")
    !ispath(ARGS[4]) || error("Choose a new report")
    result=recorded_effect_job(abspath.(ARGS[1:3])...)
    T.atomic_json(ARGS[4],result)
end
