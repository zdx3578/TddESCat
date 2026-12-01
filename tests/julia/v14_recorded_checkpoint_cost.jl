# Profile both dispatch encodings using the same recorded, content-verified public world.
include("v14_recorded_click_programs.jl")

const PHASE_CLOCKS = Ref{Union{Nothing,Dict{String,Vector{Int}}}}(nothing)

function installed_ticket_functions(src)
    # Keep the original writer's exact domain types when an archived run
    # predates a schema change. Import only the two published ticket functions
    # into this diagnostic process, with their original syntax and evaluation.
    files=(("OnlineSession.jl",:receipt_dispatch_inputs),("CognitiveStore.jl",:verify_cognitive_decision))
    hashes=Dict{String,String}()
    for (name,method) in files
        file=joinpath(src,name)
        hashes[name]=T.content_hash(read(file))
        items=Meta.parseall(read(file,String)).args
        definitions=[x isa Expr && x.head==:macrocall ? last(x.args) : x for x in items]
        body=only(x for x in definitions if x isa Expr && x.head==:function &&
                  x.args[1] isa Expr && first(x.args[1].args)===method)
        Core.eval(T,body)
    end
    return hashes
end

function process_nanoseconds()
    t = Ref{NTuple{2,Clong}}((0,0))
    systemerror("clock_gettime(CLOCK_PROCESS_CPUTIME_ID)",
                ccall(:clock_gettime,Cint,(Cint,Ref{NTuple{2,Clong}}),2,t) != 0)
    return t[][1]*1_000_000_000+t[][2]
end

function phase(f,label,bytes=0)
    clocks=PHASE_CLOCKS[]
    isnothing(clocks) && return f()
    w,c=time_ns(),process_nanoseconds()
    value=f()
    elapsed,consumed=Int(time_ns()-w),process_nanoseconds()-c
    totals=get!(() -> zeros(Int,4),clocks,label)
    totals .+= (1,elapsed,consumed,bytes)
    return value
end

# These method specializations add observation on the benchmarking process only.
# The writer and codecs are called through their original methods.
function T.cognitive_duration(f,metrics::Dict{String,Int},label::String)
    phase(label) do
        invoke(T.cognitive_duration,Tuple{Any,Any,Any},f,metrics,label)
    end
end
function T.write_cognitive_owner(store::T.RunStore,bytes;metrics=nothing)
    phase("page_chunk_and_write",length(bytes)) do
        invoke(T.write_cognitive_owner,Tuple{Any,Any},store,bytes;metrics)
    end
end
function T.compression_operand(store::T.RunStore,kind::Symbol,@nospecialize(value);kwargs...)
    phase("compression_operands") do
        invoke(T.compression_operand,Tuple{Any,Any,Any},store,kind,value;kwargs...)
    end
end
function T.atomic_write(path::String,@nospecialize(bytes))
    category=basename(dirname(path))
    phase("atomic_"*category,sizeof(bytes)) do
        invoke(T.atomic_write,Tuple{Any,Any},path,bytes)
    end
end

function proc_io()
    return Dict(k=>parse(Int,strip(v)) for (k,v) in split.(readlines("/proc/self/io"),":"))
end
function graph_summary(manifest)
    g,changes=manifest["graph"],manifest["changes"]
    p=g["pages"]
    dirty=changes["changed_pages"]
    return (;phase=changes["phase"],nodes=g["nodes"],pages=length(p),changed=length(dirty),
            reused=changes["reused_pages"],examined=changes["examined"],reachable=changes["reachable"],sealed=changes["sealed"],
            bytes=sum(x["bytes"] for x in p),changed_bytes=sum(p[i]["bytes"] for i in dirty),
            changed_chunks=sum(length(p[i]["chunks"]) for i in dirty))
end
function cloned_writer(ep)
    return T.CognitiveEpoch(ep.parent,copy(ep.objects),copy(ep.nodes),copy.(ep.edges),copy(ep.free),
                            copy(ep.types),copy(ep.type_ids),ep.saved_types,ep.types_ref,copy(ep.pages),
                            copy(ep.dirty),copy(ep.metrics),ReentrantLock())
end
function clock_report(raw)
    return Dict(k=>(;calls=v[1],elapsed_ns=v[2],cpu_ns=v[3],input_bytes=v[4]) for (k,v) in raw)
end
function checkpoint(store,event,owners,build,refs,epoch)
    clocks=Dict{String,Vector{Int}}()
    before=proc_io()
    w,c=time_ns(),process_nanoseconds()
    PHASE_CLOCKS[]=clocks
    timed=try
        @timed T.checkpoint_cognition!(store,event,owners,build;response_refs=refs,epoch)
    finally
        PHASE_CLOCKS[]=nothing
    end
    elapsed,consumed=Int(time_ns()-w),process_nanoseconds()-c
    after=proc_io()
    manifest=T.parse_json(String(T.read_blob(store,timed.value)))
    return (;manifest=timed.value,parent=manifest["parent"],graph=graph_summary(manifest),
            elapsed_ns=elapsed,cpu_ns=consumed,allocated=timed.bytes,jit_seconds=timed.compile_time,
            gc_seconds=timed.gctime,process_io=Dict(k=>v-before[k] for (k,v) in after),
            clocks=clock_report(clocks),production_clocks=copy(epoch.metrics))
end

function benchmark_mode(name,shared,baseline,saved_choices,output,run,ticket,event,build,refs)
    dir=joinpath(output,name)
    # The base is final and local to this benchmark. The writer publishes every
    # replacement by rename, so independent hard links preserve identical inputs.
    run_command=`cp -al $shared $dir`
    Base.run(run_command)
    epoch=cloned_writer(baseline)
    out=Ref{Any}()
    GC.gc()
    start,cpu=time_ns(),process_nanoseconds()
    T.with_run(dir) do store
        ledger=T.COMPRESSION_RUN[]
        merge!(ledger.choices,saved_choices)
        out[]=checkpoint(store,event,(;run=merge(run,(;ticket))),build,refs,epoch)
        old=get(ledger.monitoring,:raw,(;requests=0,inclusive_ns=0,inclusive_allocated=0))
        totals=Dict(k=>0 for k in keys(T.EMPTY_COMPRESSION_COSTS))
        for (key,row) in ledger.choices
            prev=get(saved_choices,key,nothing)
            for k in keys(totals)
                totals[k]+=row.total[k]-(isnothing(prev) ? 0 : prev.total[k])
            end
        end
        out[]=merge(out[],(;compression=(;requests=old.requests,inclusive_ns=old.inclusive_ns,
                                          inclusive_allocated=old.inclusive_allocated,totals)))
    end
    result=merge(out[],(;transaction_elapsed_ns=Int(time_ns()-start),
                         transaction_cpu_ns=process_nanoseconds()-cpu))
    T.atomic_json(joinpath(output,name*".json"),result)
    println(name," ",T.JSON.json((;result.elapsed_ns,result.cpu_ns,result.graph)))
    flush(stdout)
    return result
end

function julia_source_hash(src=dirname(pathof(T)))
    hashes=[T.content_hash(read(joinpath(src,n))) for n in sort(readdir(src)) if endswith(n,".jl")]
    return T.content_hash(T.JSON.json(hashes))
end

function recorded_tail(source,watermark)
    repo=normpath(joinpath(@__DIR__,"../.."))
    catalog=T.read_json(joinpath(repo,"config","official-public25-sources.json"))
    game,entries=confirmed_prefix(source,typemax(Int),catalog;through_sequence=watermark+1)
    before,after=entries[end-1].event,entries[end].event
    @assert before["sequence"]==watermark && after["before_ref"]==before["event_id"]
    return (;game,entries,before,after)
end

function recorded_c11_run(origin,archived,reader_sources)
    graph=archived["graph"]
    original_sources=archived["build"]["julia_sources"]
    if original_sources==reader_sources
        return T.unpack_epoch_graph(origin,graph)["run"],nothing
    end
    # Adapt the benchmark input from the exact historical writer. The portable
    # graph predates the three residual indexes and has no entries for them.
    @assert original_sources=="45186aa0302ce6ecc6bc1c0dd9f72c12d8dfd5ea9d00da5c8a9afada75478ecd"
    fields=(:residual_problems,:residual_claims,:residual_results)
    @assert fieldcount(T.TransitionMemory)==22 && fieldnames(T.TransitionMemory)[20:end]==fields
    types=T.parse_json(String(T.read_blob(origin,graph["types"])))
    memory=only(findall(==(["type","TransitionMemory"]),types))
    nodes=Any[]
    width=graph["page_size"]
    @assert width==T.COGNITIVE_PAGE_NODES && length(graph["pages"])==cld(graph["nodes"],width)
    for page in graph["pages"]
        rows=T.parse_json(String(T.read_cognitive_owner(origin,page)))
        @assert length(rows)==min(width,graph["nodes"]-length(nodes))
        append!(nodes,rows)
    end
    memories=[row for row in nodes if row isa AbstractVector && row[1]=="struct" && row[2]==memory]
    prototype=T.TransitionMemory()
    for row in memories
        @assert length(row[3])==19
        for field in fields
            default=getfield(prototype,field)
            @assert default isa Dict && isempty(default)
            push!(types,T.state_type(typeof(default)))
            push!(nodes,Any["dict",length(types),[]])
            push!(row[3],["ref",length(nodes)])
        end
    end
    @assert !isempty(memories)
    wire=Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>graph["root"])
    run=T.unpack_cognition(wire;store=origin).run
    return run,(;type="TransitionMemory",appended_empty_indexes=fields,objects=length(memories))
end

function run_benchmark(source,output,watermark,helpers)
    ispath(output) && error("Output directory already exists")
    mkpath(output)
    (;game,before,after)=recorded_tail(source,watermark)
    current=isnothing(helpers)
    origin=T.RunStore(source)
    marker(e,stage)=T.read_json(T.store_path(origin,"learning","cognitive-journal",e["event_id"]*"-"*stage*".json"))["manifest"]
    digest=marker(before,"dispatch")
    archived=T.parse_json(String(T.read_blob(origin,digest)))
    old_parent=T.parse_json(String(T.read_blob(origin,archived["parent"])))
    @assert archived["parent"]==marker(before,"settled") && archived["event"]==before["event_id"]
    @assert archived["sequence"]==before["sequence"] && archived["response"]==before["response_blob"]
    decision_path=T.store_path(origin,"decisions",after["command_ref"]*".json")
    bytes=read(decision_path)
    src=dirname(pathof(T))
    reader_sources=julia_source_hash(src)
    current || reader_sources==archived["build"]["julia_sources"] ||
        error("Select the original Julia package that wrote this typed cognitive graph")
    check_path=T.store_path(origin,"checks",after["command_ref"]*".json")
    source_record=(;source,game,build=archived["build"],watermark=before["event_id"],next=after["event_id"],
                   sequence=watermark,writer_pid=getpid(),mode=current ? "current" : "archived",
                   action=after["action"],decision_sha256=T.content_hash(bytes),decision_bytes=length(bytes),
                   original_check_sha256=T.content_hash(read(check_path)),
                   dispatch=digest,settled=archived["parent"],dispatch_graph=graph_summary(archived),
                   settled_graph=graph_summary(old_parent),benchmark_sha256=T.content_hash(read(@__FILE__)),
                   writer_sha256=T.content_hash(read(joinpath(dirname(pathof(T)),"CognitiveStore.jl"))),
                   storage_sha256=T.content_hash(read(joinpath(dirname(pathof(T)),"RunStore.jl"))),
                   compression_sha256=T.content_hash(read(joinpath(dirname(pathof(T)),"Compression.jl"))),
                   settlement_sha256=T.content_hash(read(joinpath(dirname(pathof(T)),"OnlineSession.jl"))),
                   reader_sources,helpers,runtime=joinpath(Sys.BINDIR,Base.julia_exename()),version=string(VERSION))
    T.atomic_json(joinpath(output,"source.json"),source_record)
    println("authenticated original ",digest," ",T.JSON.json(source_record.dispatch_graph))
    flush(stdout)
    raw,adaptation=recorded_c11_run(origin,archived,reader_sources)
    feedback=raw.state.knowledge.query_feedback
    index_fields=sort!(unique!(collect(join(keys(v),",") for v in values(feedback))))
    if current
        for (key,v) in feedback
            feedback[key]=(;v.status,v.event)
        end
    end
    prior_feedback=(;rows=length(feedback),archived_fields=index_fields,compacted=current)
    println("prepared common inputs ",T.JSON.json((;adaptation,prior_feedback)))
    flush(stdout)
    legacy=raw.ticket
    @assert legacy.kind==:action && legacy.before==before["event_id"] && hasproperty(legacy,:prediction)
    @assert legacy.decision_record["command_id"]==after["command_ref"] && legacy.decision_record["action"]==after["action"]
    @assert T.parse_json(T.JSON.json(legacy.decision_record))==T.parse_json(String(copy(bytes)))
    fields=T.receipt_dispatch_inputs(legacy.decision_record,bytes,legacy.before,legacy.prediction,legacy.arbitration.choice)
    item=current ? T.receipt_action_item(legacy.item) : legacy.item
    compact=merge(Base.structdiff(legacy,(;prediction=nothing)),
                  (;item,fields.decision_record,fields.decision_sha256,fields.read_events,
                    arbitration=merge(legacy.arbitration,(;fields.choice))))
    T.verify_cognitive_decision(origin,compact)
    original_check=T.read_json(check_path)
    @assert fields.read_events==original_check["read_events"] && original_check["action"]==after["action"]
    @assert all(isequal(legacy.decision_record[k],v) for (k,v) in fields.decision_record)
    retained=(;original_fields=sort!(collect(keys(legacy.decision_record))),
              receipt_fields=sort!(collect(keys(fields.decision_record))),
              receipt_fields_bytes=ncodeunits(T.JSON.json(fields.decision_record)),
              original_item_fields=keys(legacy.item),receipt_item_fields=keys(compact.item),
              forecast_groups=length(compact.item.forecasts),
              read_events=fields.read_events,original_queries=length(original_check["effect_query_checks"]),
              owed=sort!(copy(original_check["question_settlement"]["before"])))
    T.atomic_json(joinpath(output,"receipt-fields.json"),retained)
    shared=joinpath(output,"common")
    mkpath(joinpath(shared,"events"))
    cp(T.store_path(origin,"events",before["event_id"]*".json"),joinpath(shared,"events",before["event_id"]*".json"))
    mkpath(joinpath(shared,"decisions"))
    cp(decision_path,joinpath(shared,"decisions",basename(decision_path)))
    build=(;kind="recorded_ticket_cost",source=digest,julia_sources=reader_sources)
    baseline=T.CognitiveEpoch()
    saved_choices=Dict{Tuple{Symbol,String,String},Any}()
    GC.gc()
    seed=T.with_run(shared) do store
        result=checkpoint(store,before,(;run=merge(raw,(;ticket=nothing))),build,archived["response_refs"],baseline)
        merge!(saved_choices,T.COMPRESSION_RUN[].choices)
        result
    end
    T.atomic_json(joinpath(output,"common.json"),seed)
    println("common pre-ticket owner ",seed.manifest," ",T.JSON.json(seed.graph))
    flush(stdout)
    full=benchmark_mode("legacy",shared,baseline,saved_choices,output,raw,legacy,before,build,archived["response_refs"])
    small=benchmark_mode("compact",shared,baseline,saved_choices,output,raw,compact,before,build,archived["response_refs"])
    @assert full.parent==small.parent==seed.manifest
    @assert marker(before,"dispatch")==digest && T.content_hash(read(decision_path))==source_record.decision_sha256
    @assert T.content_hash(read(check_path))==source_record.original_check_sha256
    T.atomic_json(joinpath(output,"report.json"),(;source=source_record,build,adaptation,prior_feedback,retained,seed,legacy=full,compact=small))
end

function verify_reversible_operands(store)
    records=filter(r->r["kind"]=="raw" && r["consumer"]=="cognitive-owner-reader",
                   T.read_compression_decisions(store))
    @assert !isempty(records)
    choices=Dict{String,Int}()
    sources=Dict{String,Int}()
    representations=Dict{String,Int}()
    for row in records
        plain,coded=(row["operands"][key] for key in ("direct","alternative"))
        @assert plain["storage"]=="zlib-decoded" && plain["created_bytes"]==0 && coded["storage"]=="blobs"
        @assert row["status"]==(row["alternative"]<row["baseline"] ? "materialized" : "retained_source")
        encoded=T.read_blob(store,coded["sha256"])
        raw=transcode(T.CodecZlib.ZlibDecompressor,encoded)
        @assert length(encoded)==coded["bytes"] && length(raw)==plain["bytes"]
        @assert T.content_hash(raw)==plain["sha256"]
        sources[plain["sha256"]]=length(raw)
        representations[coded["sha256"]]=length(encoded)
        choices[row["status"]]=get(choices,row["status"],0)+1
    end
    return (;choices,records=length(records),unique_raw_chunks=length(sources),
            unique_raw_bytes=sum(values(sources)),unique_encoded_chunks=length(representations),
            unique_encoded_bytes=sum(values(representations)))
end

function verify_checkpoint_readback(output)
    destination=joinpath(output,"readback.json")
    ispath(destination) && error("A readback report already exists")
    report=T.read_json(joinpath(output,"report.json"))
    info=report["source"]
    @assert info["mode"]=="current" && info["writer_pid"]!=getpid()
    @assert info["reader_sources"]==report["build"]["julia_sources"]==julia_source_hash()
    source=info["source"]
    (;entries,before,after)=recorded_tail(source,info["sequence"])
    @assert before["event_id"]==info["watermark"] && after["event_id"]==info["next"]
    store=T.RunStore(joinpath(output,"compact"))
    timed=@timed T.recover_cognition(store,entries;build=report["build"])
    saved=timed.value
    @assert saved.digest==report["compact"]["manifest"] && only(saved.remaining).event==after
    run=saved.owners["run"]
    ticket=run.ticket
    T.verify_cognitive_decision(store,ticket)
    @assert ticket.decision_sha256==info["decision_sha256"] && ticket.item.action==after["action"]
    @assert ticket.read_events==report["retained"]["read_events"]
    @assert !hasproperty(ticket,:prediction) && hasproperty(ticket.item,:reason)
    previous,resulting=entries[end-1],entries[end]
    state=run.state
    before_regions=state.knowledge.receipt
    after_regions=T.receipt_regions(resulting;previous,previous_regions=before_regions)
    sample=T.motion_example(previous,resulting;history=state.history,previous_regions=before_regions)
    effects=T.observed_effects(previous,resulting;meters=state.measurement,before_regions,after_regions)
    boundary=T.receipt_query_boundary(previous.observation,resulting.observation)
    feedback=copy(state.knowledge.query_feedback)
    @assert length(feedback)==report["prior_feedback"]["rows"]
    checks=T.settle_effect_queries!((;query_feedback=feedback),ticket.item.forecasts,sample.after,
                                    effects,last(after_regions.frames).groups;learn=true,boundary)
    original_path=joinpath(source,"checks",after["command_ref"]*".json")
    @assert T.content_hash(read(original_path))==info["original_check_sha256"]
    original=T.read_json(original_path)
    @assert T.parse_json(T.JSON.json(checks))==original["effect_query_checks"]
    @assert !isempty(feedback) && all(keys(row)==(:status,:event) for row in values(feedback))
    updated=Dict((r.definition,r.qualification)=>(;r.status,r.event)
                 for r in checks if r.status in (:supported,:refuted))
    @assert all(feedback[key]==row for (key,row) in updated)
    outcomes=Dict(string(status)=>count(r->r.status==status,checks) for status in unique(r.status for r in checks))
    compression=verify_reversible_operands(store)
    result=(;reader_pid=getpid(),manifest=saved.digest,julia_sources=julia_source_hash(),
            decision_sha256=ticket.decision_sha256,before=before["event_id"],after=after["event_id"],
            queries=length(checks),updated_feedback_keys=length(updated),feedback_keys=length(feedback),outcomes,compression,
            read_seconds=timed.time,read_allocated_bytes=timed.bytes)
    T.atomic_json(destination,result)
    println(T.JSON.json(result))
end

if abspath(PROGRAM_FILE)==@__FILE__
    if length(ARGS)==2 && ARGS[1]=="--readback"
        verify_checkpoint_readback(abspath(ARGS[2]))
    else
        length(ARGS)==4 ||
            error("ORIGINAL_PUBLIC NEW_OUTPUT WATERMARK_SEQUENCE DEPLOYED_JULIA_SRC|--current, or --readback OUTPUT")
        helpers=ARGS[4]=="--current" ? nothing : installed_ticket_functions(abspath(ARGS[4]))
        Base.invokelatest(run_benchmark,abspath(ARGS[1]),abspath(ARGS[2]),parse(Int,ARGS[3]),helpers)
    end
end
