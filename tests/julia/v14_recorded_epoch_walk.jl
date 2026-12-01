# Reuse the full state of a real dispatch and verify the next receipt's query ledger.
include("v14_recorded_click_programs.jl")
include("recorded_cognitive_graph.jl")

function recorded_writer_state(store,entries,build)
    if :slot_evidence in fieldnames(T.TransitionCandidate) &&
            build["julia_sources"]=="6730d8b3acc65df06d4de23e12b07654a93b6c71a5efae718910ebd7f3bb2b14"
        return import_recorded_slot_graph(store,entries;build,reuse_epoch=true)
    end
    return T.recover_cognition(store,entries;build,reuse_epoch=true)
end

function reference_epoch_pack(path)
    source = read(path,String)
    body = only(expr for item in Meta.parseall(source).args if item isa Expr
        for expr in [item.head==:macrocall ? last(item.args) : item]
        if expr isa Expr && expr.head==:function && expr.args[1] isa Expr &&
            expr.args[1].args[1]==:pack_cognition)
    body.args[1].args[1] = :recorded_reference_pack
    Core.eval(T,:(Base.@nospecializeinfer $body))
    return Base.invokelatest(getproperty,T,:recorded_reference_pack),T.content_hash(source)
end

function process_cpu_ns()
    time = Ref{NTuple{2,Clong}}((0,0))
    systemerror("Read process CPU clock",ccall(:clock_gettime,Cint,(Cint,Ref{NTuple{2,Clong}}),2,time)!=0)
    return time[][1]*1_000_000_000+time[][2]
end

function stable_walk(pack,owners,store,epoch,root)
    GC.gc()
    started = process_cpu_ns()
    timed = @timed Base.invokelatest(pack,owners;store,epoch)
    cpu_ns = process_cpu_ns()-started
    @assert timed.value.root==root.root && timed.value.reachable==root.reachable
    @assert isempty(epoch.dirty)
    return (;timed.value,timed.time,timed.bytes,timed.compile_time,cpu_ns)
end

function epoch_walk(archive,directory;reference=nothing)
    repo = normpath(joinpath(@__DIR__,"../.."))
    report = T.read_json(joinpath(archive,"report.json"))
    source = report["source"]
    @assert source["mode"]=="current"
    game,entries = confirmed_prefix(source["source"],typemax(Int),
        T.read_json(joinpath(repo,"config","official-public25-sources.json"));
        through_sequence=source["sequence"]+1)
    previous,resulting = entries[end-1:end]
    @assert game==source["game"] && previous.event["event_id"]==source["watermark"]
    @assert resulting.event["event_id"]==source["next"]
    recorded = T.RunStore(joinpath(archive,"compact"))
    saved = recorded_writer_state(recorded,entries,report["build"])
    @assert saved.digest==report["compact"]["manifest"] && only(saved.remaining).event==resulting.event
    run = saved.owners["run"]
    @assert run.ticket.decision_sha256==source["decision_sha256"]
    T.verify_cognitive_decision(recorded,run.ticket)
    @assert !isempty(saved.epoch.nodes)

    mkdir(directory)
    store = T.RunStore(directory)
    blobs = mkdir(joinpath(directory,"blobs"))
    for path in readdir(T.store_path(recorded,"blobs");join=true)
        hardlink(path,joinpath(blobs,basename(path)))
    end
    owners = (;run)
    # Both writers start from the same verified object graph. Only the scratch
    # blob directory can be changed by the repeated packing calls.
    warm = T.pack_cognition(owners;store,epoch=saved.epoch)
    empty!(saved.epoch.dirty)
    timings = NamedTuple[]
    compared = nothing
    if isnothing(reference)
        for _ in 1:5
            push!(timings,stable_walk(T.pack_cognition,owners,store,saved.epoch,warm))
        end
    else
        pack,reader_sha256 = reference_epoch_pack(reference)
        old = recorded_writer_state(recorded,entries,report["build"])
        old_owners = (;run=old.owners["run"])
        old_warm = Base.invokelatest(pack,old_owners;store,epoch=old.epoch)
        @assert old_warm.root==warm.root && old_warm.reachable==warm.reachable
        empty!(old.epoch.dirty)
        old_times = NamedTuple[]
        before() = push!(old_times,stable_walk(pack,old_owners,store,old.epoch,old_warm))
        after() = push!(timings,stable_walk(T.pack_cognition,owners,store,saved.epoch,warm))
        for sample in 1:5
            steps = isodd(sample) ? (before,after) : (after,before)
            foreach(f->f(),steps)
        end
        compared = (;reader_sha256,stable=old_times)
    end

    known = run.state.knowledge
    before_regions = known.receipt
    after_regions = T.receipt_regions(resulting;previous,previous_regions=before_regions)
    sample = T.motion_example(previous,resulting;history=run.state.history,previous_regions=before_regions)
    effects = T.observed_effects(previous,resulting;meters=run.state.measurement,before_regions,after_regions)
    boundary = T.receipt_query_boundary(previous.observation,resulting.observation)
    check_path = joinpath(source["source"],"checks",resulting.event["command_ref"]*".json")
    @assert T.content_hash(read(check_path))==source["original_check_sha256"]
    expected = T.read_json(check_path)["effect_query_checks"]
    prior_rows = length(known.query_feedback)
    actual = T.settle_effect_queries!(known,run.ticket.item.forecasts,sample.after,effects,
        last(after_regions.frames).groups;boundary)
    @assert T.parse_json(T.JSON.json(actual))==expected

    # Updates to the mutable qualification index must reach the graph even
    # when all its original keys and evidence rows were eligible for reuse.
    next = (;run=merge(run,(;ticket=nothing)))
    updated = @timed T.pack_cognition(next;store,epoch=saved.epoch)
    epoch = saved.epoch
    wire = T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,root=updated.value.root)))
    verified = T.unpack_cognition(wire;store)
    @assert verified.run.state.knowledge.query_feedback==known.query_feedback
    @assert isnothing(verified.run.ticket) && !isempty(epoch.free)
    values = (before=prior_rows,after=length(known.query_feedback),checks=length(actual),
        verified_sha256=T.content_hash(T.JSON.json(expected)))
    result = (;game,source=report["compact"]["manifest"],source_build=report["build"],migration=get(saved,:migration,nothing),
        writer_sha256=T.content_hash(read(joinpath(dirname(pathof(T)),"CognitiveStore.jl"))),
        script_sha256=T.content_hash(read(@__FILE__)),warm,stable=timings,compared,
        settled=(;updated.value,updated.time,updated.bytes,updated.compile_time),
        checks=values,removed_ticket_slots=length(epoch.free))
    T.atomic_json(joinpath(directory,"walk.json"),result)
    println(T.JSON.json((;game,median=sort([x.time for x in timings])[3],timings=length(timings),checks=values)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS) in (2,3) || error("PRIOR_TICKET_BENCHMARK NEW_DIRECTORY [REFERENCE_COGNITIVE_STORE]")
    epoch_walk(abspath(ARGS[1]),abspath(ARGS[2]);reference=get(ARGS,3,nothing))
end
