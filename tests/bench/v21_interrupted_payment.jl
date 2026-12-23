# This executable runs only on a new copy of a real, completed capture.
# Interrupt its own writer while it still holds the run lock. No game calls.
using TddESCat
const T=TddESCat

function interrupted_writer(source,dir,mode,marker)
    !ispath(dir) && !ispath(marker) || error("Choose a fresh interrupted copy")
    startswith(relpath(dir,source),".."*Base.Filesystem.path_separator) || error("Copy would alter the source")
    any(path->islink(path), (joinpath(root,f) for (root,ds,fs) in walkdir(source) for f in Iterators.flatten((ds,fs)))) &&
        error("Cannot interrupt a linked capture")
    store=T.RunStore(source)
    head=T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    final=T.parse_json(String(T.read_blob(store,head)))
    id=final["event"]
    @assert final["cognitive_progress"]["completed"]==id==final["cognitive_progress"]["latest"]["event"]
    event=T.read_json(T.store_path(store,"events",id*".json"))
    command=event["command_ref"]
    decision=event["dispatch"]["decision_sha256"]
    @assert event["action"]["id"]!=0 && event["completion"]=="confirmed"
    @assert T.content_hash_file(T.store_path(store,"decisions",command*".json"))==decision
    pointer=T.read_json(T.store_path(store,"learning","cognitive-journal",event["before_ref"]*"-dispatch.json"))
    @assert pointer["manifest"]==final["cognitive_progress"]["latest"]["dispatch"]
    original=T.paid_paths(store,command)
    raw=read(original.check,String)
    @assert endswith(raw,"\n") && !ispath(original.staged)
    digest=T.verify_payment(original.seal,event,decision,T.content_hash(raw))
    @assert T.parse_json(raw)["event_ref"]==id
    cp(source,dir)
    T.with_run(dir) do copy
        target=T.store_path(copy,"learning","cognitive-current.json")
        paths=T.paid_paths(copy,command)
        @assert stat(paths.check).inode!=stat(original.check).inode
        # The original terminal journal cannot act as a recovery oracle.
        # Only the dispatch and its ancestors are visible to the reader.
        journal=T.store_path(copy,"learning","cognitive-journal")
        for name in readdir(journal)
            startswith(name,id*"-") || continue
            name in (id*"-"*phase*".json" for phase in ("source_semantics","event_fit","adjudication","settled")) ||
                error("Unexpected journal suffix at the interrupted event")
            rm(joinpath(journal,name))
        end
        rm(paths.check)
        rm(paths.seal)
        T.atomic_json(target,pointer)
        # Use the recorded wire bytes, without reserializing floats, changing
        # dictionary order or charging the first request a second time.
        @assert T.prepare_payment(paths,event,decision,T.JSON.JSONText(chop(raw;tail=1)))==digest
        @assert read(paths.seal)==read(original.seal)
        mode=="published" && T.publish_payment(paths)
        artifact=mode=="published" ? paths.check : paths.staged
        @assert T.content_hash_file(artifact)==digest
        @assert isfile(paths.staged)!=isfile(paths.check)
        T.atomic_json(marker,(;mode,pid=getpid(),event=id,command,decision,head,dispatch=pointer["manifest"],
            digest,inode=stat(artifact).inode,seal=T.content_hash_file(paths.seal),seal_inode=stat(paths.seal).inode))
        # This is the child process selected by the harness. Bypass cleanup
        # handlers and close the descriptor by process death.
        ccall(:_exit,Cvoid,(Cint,),mode=="published" ? 87 : 86)
    end
end

function paid_state(run)
    state=run.state
    index=state.knowledge.dependencies
    claims=Dict(k=>T.current_scoped_claim(index,v.origin.scope) for (k,v) in index.owners
        if get(v.origin,:kind,nothing)==:scoped_claim)
    return (;prices=state.confirmations.origin_prices,groups=state.confirmations.seen,
        state.service.receipts,state.generator,index.invalid,claims,verdicts=state.intervention_closure.verdicts,
        queue=state.knowledge.constructions.queue,publications=run.jobs.publications)
end

function resume_writer(source,dir,mode,marker)
    !ispath(marker) || error("Choose a new process report")
    crash=T.read_json(joinpath(dirname(marker),"interrupted.json"))
    @assert crash["pid"]!=getpid()
    previous=mode=="reopen" ? T.read_json(joinpath(dirname(marker),"resumed.json")) : nothing
    store=T.RunStore(dir)
    original=T.RunStore(source)
    paths=T.paid_paths(store,crash["command"])
    function bound(path)
        @assert stat(path).inode==crash["inode"] && T.content_hash_file(path)==crash["digest"]
        @assert stat(paths.seal).inode==crash["seal_inode"] && T.content_hash_file(paths.seal)==crash["seal"]
    end
    staged=isnothing(previous) && crash["mode"]=="sealed"
    @assert isfile(paths.staged)==staged && isfile(paths.check)!=staged
    bound(staged ? paths.staged : paths.check)
    config=T.load_run_config(T.store_path(store,"agent.toml"))
    events=T.recover_run(store;read_only=true)
    @assert last(events).event["event_id"]==crash["event"]
    cursor()=T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    start=cursor()
    @assert start==(isnothing(previous) ? crash["dispatch"] : previous["checkpoint"])
    recovered=T.with_knowledge_run(dir) do writer
        T.recover_cognitive_watermarks!(writer,events,config;frozen=false)
    end
    r=recovered.report
    @assert r.sent==0 && r.original_checkpoint==start && r.checkpoint==cursor() && r.watermark==crash["event"]
    @assert !ispath(paths.staged)
    bound(paths.check)
    compared=String[]
    if isnothing(previous)
        @assert r.reprocessed==[crash["event"]] && count(==("settlement"),r.commits)==1
    else
        @assert previous["pid"]!=getpid() && isempty(r.reprocessed) && isempty(r.commits) && start==cursor()
        build=T.cognitive_build(store,config)
        baseline=T.recover_cognition(original,events;build)
        @assert baseline.digest==crash["head"] && isempty(baseline.remaining)
        a=paid_state(baseline.owners["run"])
        b=paid_state(recovered)
        for k in keys(a)
            isequal(a[k],b[k]) || error("Recovered a different paid value at $k")
            push!(compared,String(k))
        end
    end
    prices=recovered.state.confirmations.origin_prices
    T.atomic_json(marker,(;mode,pid=getpid(),start,r.checkpoint,r.sent,r.reprocessed,r.commits,r.watermark,
        compared,windows=length(prices.closed),groups=length(prices.groups),
        paid=length(recovered.state.service.receipts),inode=stat(paths.check).inode))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==4 || error("Expected phase, source, copy and report")
    phase=first(ARGS)
    if phase in ("sealed","published")
        interrupted_writer(abspath(ARGS[2]),abspath(ARGS[3]),phase,abspath(ARGS[4]))
    elseif phase in ("resume","reopen")
        resume_writer(abspath(ARGS[2]),abspath(ARGS[3]),phase,abspath(ARGS[4]))
    else
        error("Invalid interruption phase")
    end
end
