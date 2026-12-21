# Launch one physical plan in a fresh process. The frozen public receipts are
# the only input and all four arms execute exactly the same logical workload.
const child_started_ns = time_ns()
using TddESCat
const P = TddESCat

function timed!(f,metrics,stage)
    value = @timed f()
    stats = get!(()->(seconds=Float64[],bytes=Int[],gc=Float64[]),metrics,stage)
    push!(stats.seconds,value.time)
    push!(stats.bytes,value.bytes)
    push!(stats.gc,value.gctime)
    return value.value
end

function materialize(previous,entry,history)
    sample = P.motion_example(previous,entry;history)
    effects = P.observed_effects(previous,entry)
    supports = unique([e.before for e in effects.effects if !isempty(e.before)])
    if sample.action==6
        click = P.action_key(entry.observation.action)
        selected = P.point_component(P.public_components(sample.before),click[2:3])
        isnothing(selected) || selected in supports || push!(supports,selected)
    end
    output = NamedTuple[]
    for shape in supports
        ex = P.AssociationExample(sample,P.MotionBinding(shape,P.anchor(shape)),P.unknown_truth)
        support = P.support_features(sample.before,shape)
        measures = P.observed_orders(ex,support)
        identity = P.semantic_hash(shape)
        push!(output,(;identity,measures))
    end
    return (;output,unbound=isempty(supports),effect_residuals=length(effects.residual))
end

function verdict(answer)
    ordered(values) = sort!(collect(values);by=P.canonical_bytes)
    return (status=answer.status,rows=ordered(answer.rows),unknown=ordered(answer.unknown),
        complete=answer.complete,missing=sort!([(string(a),d) for (a,d) in answer.missing]),reads=sort(answer.reads))
end

function copy_replay_library!(source,replica,kind,ref,known)
    occursin(r"^[a-f0-9]{64}\z",ref) || error("Invalid frozen library identity")
    filename=(kind=="construction" ? "construction-" : "")*ref*".json"
    filename in known && return
    bytes=read(P.store_path(source,"publication",filename))
    P.content_hash(bytes)==ref || error("Frozen library bytes differ from the cognitive root")
    P.atomic_write(P.store_path(replica,"publication",filename),bytes)
    push!(known,filename)
    record=P.parse_json(String(bytes))
    for ancestor in values(get(record,"applied_jobs",Dict()))
        copy_replay_library!(source,replica,"publication",ancestor,known)
    end
    copy_public_dependencies!(source,replica,record,known)
end

function copy_public_dependencies!(source,replica,material,known)
    if material isa AbstractDict || material isa AbstractVector
        if material isa AbstractDict && haskey(material,"knowledge_release")
            for (kind,ref) in material["knowledge_release"]["library"]
                copy_replay_library!(source,replica,kind,ref,known)
            end
        end
        foreach(value->copy_public_dependencies!(source,replica,value,known),values(material))
        if material isa AbstractDict && haskey(material,"codec") && haskey(material,"chunks") && haskey(material,"bytes")
            graph=P.parse_json(String(P.read_cognitive_owner(source,material)))
            copy_public_dependencies!(source,replica,graph,known)
        end
    elseif material isa AbstractString && ncodeunits(material)==64 && occursin(r"^[a-f0-9]{64}$",material) && !(material in known)
        location=P.store_path(source,"blobs",material)
        isfile(location) || return
        push!(known,material)
        bytes=P.read_blob(source,material)
        P.write_blob(replica,bytes)==material || error("Copied public dependency differs")
        # A legacy graph, manifest or model may point to more frozen content.
        # Compressed graph chunks are leaves with explicit manifest digests.
        if !isempty(bytes) && first(bytes) in (UInt8('{'),UInt8('['))
            copy_public_dependencies!(source,replica,P.parse_json(String(bytes)),known)
        end
    end
end

function copy_replay_decision_storage!(source,replica,decision,known)
    function copy_leaf(digest)
        digest in known && return
        P.write_blob(replica,P.read_blob(source,digest))==digest || error("Copied decision dependency differs")
        push!(known,digest)
    end
    # These payloads are binary leaves, including when their first byte is a JSON marker.
    if haskey(decision,"effect_question_storage")
        P.resolve_effect_question_lists(decision) do value,digest,_
            copy_leaf(digest)
            return value
        end
    end
    if haskey(decision,"effect_declarations_storage")
        for chunk in P.effect_declarations_storage(decision)["chunks"]
            copy_leaf(chunk["sha256"])
        end
    end
end

function replay_controller(input,entries,metrics)
    config = P.load_run_config(joinpath(input,"agent.toml"))
    compared = ("event_ref","action","read_events","expected","actual","definition_refs","effect_query_checks",
        "assessments","revisions","public_relation_feedback","program","effect_comparison","repeat_confirmation","coverage")
    return mktempdir() do directory
        source,store = P.RunStore(input),P.RunStore(joinpath(directory,"public"))
        known=Set{String}()
        mkpath(P.store_path(store))
        mkpath(P.store_path(store,"learning"))
        for file in ("supervision.json","agent.toml","learning/session.json")
            cp(joinpath(input,file),P.store_path(store,file))
        end
        replayed = NamedTuple[]
        for (j,entry) in enumerate(entries)
            event = entry.event
            cmd = event["command_ref"] * ".json"
            timed!(metrics,"isolate_confirmed_prefix") do
                P.atomic_json(P.store_path(store,"events",event["event_id"]*".json"),event)
                P.atomic_json(P.store_path(store,"commands",cmd),P.read_json(P.store_path(source,"commands",cmd)))
                copy_public_dependencies!(source,store,event["response_blob"],known)
            end
            (j==1 || event["action"]["id"]==0) && continue
            checked = P.store_path(store,"checks",cmd)
            original = P.read_json(joinpath(input,"checks",cmd))
            ticket = P.read_json(joinpath(input,"learning","cognitive-journal",event["before_ref"]*"-dispatch.json"))
            timed!(metrics,"isolate_frozen_dispatch_dependencies") do
                for folder in ("decisions","predictions")
                    path=P.store_path(source,folder,cmd)
                    isfile(path) || continue
                    wire=read(path,String)
                    if folder=="decisions" && occursin(r"\"effect_(?:declarations|question)_storage\"",wire)
                        copy_replay_decision_storage!(source,store,P.parse_json(wire),known)
                    end
                    P.atomic_write(P.store_path(store,folder,cmd),wire)
                end
                copy_public_dependencies!(source,store,ticket,known)
                P.atomic_json(P.store_path(store,"learning","cognitive-current.json"),ticket)
            end
            isfile(checked) && error("Replay has read a future receipt judgment")
            restored = timed!(metrics,"restore_frozen_decision_and_apply_confirmed_learning") do
                P.recover_cognitive_watermarks!(store,entries[1:j],config;frozen=false)
            end
            restored.report.reprocessed == [event["event_id"]] && restored.report.sent==0 ||
                error("Receipt replay sent a command or skipped its cognitive reducer")
            actual = P.read_json(checked)
            all(k->haskey(original,k) && actual[k]==original[k],compared) ||
                error("Replaying frozen evidence changed its effects, qualifications, program or decision feedback: " * event["event_id"])
            fields = Dict(k=>actual[k] for k in compared)
            push!(replayed,(event=event["event_id"],command=event["command_ref"], fields))
        end
        return replayed
    end
end

function replay(input,indexed,compressed;controller=false)
    metrics = Dict()
    entries = timed!(metrics,"receipt_verification") do
        P.recover_run(P.RunStore(input);read_only=true)
    end
    index = P.AssociationOrders()
    history = Int[]
    previous = nothing
    receipts = NamedTuple[]
    workload = NamedTuple[]
    input_records = NamedTuple[]
    logical = NamedTuple[]
    work = 0
    for entry in entries
        event = entry.event["event_id"]
        push!(receipts,(;event,before=entry.event["before_ref"],blob=entry.event["response_blob"]))
        if isnothing(previous) || entry.observation.action["id"]==0
            empty!(history)
            previous=entry
            continue
        end
        candidates=timed!(metrics,"effect_and_candidate_construction") do
            materialize(previous,entry,history)
        end
        queries=Vector{NamedTuple}[]
        for bound in candidates.output
            bindings=Dict("intervention"=>event,"support"=>bound.identity)
            refs=[previous.event["event_id"],event]
            push!(input_records,(;event,bindings,reads=refs,measures=[P.order_material(m) for m in bound.measures]))
            timed!(metrics,"index_and_factor_update") do
                for measure in bound.measures
                    P.revise_order!(index,event*"/"*bound.identity*"/"*string(measure.axis),measure,bindings;reads=refs,indexed)
                end
            end
            push!(queries,[(value=m,) for m in bound.measures])
        end
        push!(workload,(;event,candidates=length(candidates.output),candidates.unbound,candidates.effect_residuals,
            requests=[P.order_material.(getproperty.(qs,:value)) for qs in queries]))
        for qs in queries
            first_result = nothing
            for repeated in (false,true)
                stage = repeated ? "reused_query_and_witness_join" : "first_query_and_witness_join"
                answer=timed!(metrics,stage) do
                    P.query_orders(index,qs;indexed,compressed)
                end
                work += answer.work
                exact = verdict(answer)
                if repeated
                    first_result==exact || error("Reused query changed a witness, unknown, or result")
                else
                    first_result=exact
                end
                push!(logical,(;event,repeated,verdict=exact))
            end
        end
        push!(history,entry.observation.action["id"])
        previous=entry
    end
    consumers = controller ? replay_controller(input,entries,metrics) : NamedTuple[]
    return (;metrics,receipts,consumers,consumer_sha256=P.response_digest(consumers),queries=length(logical),candidates=sum(w.candidates for w in workload;init=0),
        grounded_events=length(workload),unbound_events=count(w->w.unbound,workload),
        input_sha256=P.response_digest(receipts),workload_sha256=P.response_digest(workload),
        semantics_sha256=P.response_digest(logical),work,stored_bytes=Base.summarysize(index),
        rss_bytes=Sys.maxrss(),proofs=logical,inputs=input_records,requests=workload)
end

input,output,arm,repeat = ARGS[1:4]
controller = "--controller" in ARGS[5:end]
indexed,compressed=arm[2]=='1',arm[3]=='1'
rows=NamedTuple[]
for n in 0:parse(Int,repeat)
    measured = @timed replay(input,indexed,compressed;controller)
    dispatch_start = parse(UInt64,get(ENV,"TDDESC_PAIRED_START_NS",string(child_started_ns)))
    first_use = n==0 ? (time_ns()-dispatch_start)/1e9 : nothing
    push!(rows,(;phase=n==0 ? "cold" : "warm",elapsed=measured.time,cold_start_to_complete=first_use,
        allocated=measured.bytes,gc=measured.gctime,measured.value...))
end
P.atomic_json(output,(;arm,indexed,compressed,threads=Threads.nthreads(),rows))
