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

function replay_controller(input,entries,metrics)
    config = P.load_run_config(joinpath(input,"agent.toml"))
    compared = ("event_ref","action","read_events","expected","actual","definition_refs","effect_query_checks",
        "assessments","revisions","public_relation_feedback","program","effect_comparison","repeat_confirmation","coverage")
    return mktempdir() do directory
        dst = joinpath(directory,"public")
        timed!(metrics,"replica_setup") do
            cp(input,dst)
        end
        store = P.RunStore(dst)
        replayed = NamedTuple[]
        for (j,entry) in enumerate(entries)
            event = entry.event
            (j==1 || event["action"]["id"]==0) && continue
            checked = P.store_path(store,"checks",event["command_ref"] * ".json")
            original = P.read_json(joinpath(input,"checks",event["command_ref"] * ".json"))
            ticket = P.read_json(joinpath(input,"learning","cognitive-journal",event["before_ref"]*"-dispatch.json"))
            P.atomic_json(P.store_path(store,"learning","cognitive-current.json"),ticket)
            rm(checked;force=true)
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
