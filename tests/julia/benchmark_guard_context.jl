# julia --project=julia/TddESCat tests/julia/benchmark_guard_context.jl PUBLIC_DIR [RECEIPTS]
using TddESCat
const TC = TddESCat

function receipt_roles(directory, limit)
    rows = NamedTuple[]
    store = TC.RunStore(abspath(directory))
    events = sort!(TC.records(store,"events"); by=event -> event["sequence"])
    for event in Iterators.take(events,limit)
        command = TC.read_json(TC.store_path(store,"commands",event["command_ref"] * ".json"))
        observation = TC.checked_receipt(store,command)
        event == TC.event_record(command,observation) || error("Event differs from confirmed receipt")
        frame = last(observation.frames)
        groups = TC.public_components(frame)
        index = findfirst(group -> length(group) <= length(frame) ÷ 4,groups)
        isnothing(index) && continue
        role = groups[index]
        push!(rows,(;frame,event=event["event_id"],binding=TC.MotionBinding(role,TC.anchor(role))))
    end
    isempty(rows) && error("No confirmed frame with an eligible role")
    return rows
end

function measured_queries(rows, shared)
    answers = []
    for row in rows
        source = shared ? TC.GuardQueryFrame(row.event,row.frame) : row.event
        for connectivity in (4,8,4,8)
            ground = TC.guard_context(row.frame,row.binding,source)
            counts = TC.observed_neighbor_counts(ground,connectivity)
            push!(answers,(ground.context.scope.frame_ref,ground.subjects[connectivity],counts))
        end
    end
    return answers
end

function benchmark(directory,limit)
    rows = receipt_roles(directory,limit)
    warmup = rows[1:1]
    measured_queries(warmup,true) == measured_queries(warmup,false) || error("Warmup answers differ")
    samples = NamedTuple[]
    for modes in ((false,true),(true,false),(false,true))
        answers = Dict()
        for shared in modes
            GC.gc()
            result = @timed measured_queries(rows,shared)
            answers[shared] = result.value
            push!(samples,(;shared,seconds=result.time,allocated_bytes=result.bytes))
        end
        answers[false] == answers[true] || error("Scope, subjects or counts differ")
    end
    return (;receipts=length(rows),queries=4 * length(rows),samples)
end

1 <= length(ARGS) <= 2 || error("Expected a public receipt directory and optional positive receipt limit")
limit = length(ARGS) == 2 ? parse(Int,ARGS[2]) : 32
limit > 0 || error("Receipt limit must be positive")
println(TC.JSON.json(benchmark(first(ARGS),limit)))
