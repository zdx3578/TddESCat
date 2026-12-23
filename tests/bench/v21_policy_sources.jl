# Replay source admission on actual, frozen policy jobs. The output directory
# is private to this audit, never the original public learning store.
using TddESCat
const T=TddESCat

function replay_policy_sources(public,out)
    isdir(out) && error("Policy audit requires a fresh output directory")
    store=T.RunStore(public)
    sink=T.RunStore(out)
    mkpath(T.store_path(sink,"learning","operations"))
    worker=T.ComputeWorker(T.native_compute_worker_command())
    try
        for path in readdir(T.store_path(store,"learning","policy-inputs");join=true)
            source=T.load_learning_input(store,path)
            (;agenda,entries,snapshot)=source
            @assert basename(path)==snapshot*".json" && last(entries).event["event_id"]==snapshot
            sequence_by_event=Dict(r.event["event_id"]=>r.event["sequence"] for r in entries)
            for entry in entries
                original=T.read_json(T.store_path(store,"events",entry.event["event_id"]*".json"))
                @assert original==entry.event
            end
            groups=T.recorded_policy_groups(store,entries)
            saved=get(source,:confirmation_groups,nothing)
            isnothing(saved) || @assert groups==saved
            recorder=(;before_ref=snapshot,store=sink,sequence_by_event)
            capture=T.OperationReceipts(recorder,ReentrantLock(),Dict(),Set())
            details=NamedTuple[]
            for solver in (worker,nothing)
                episodes=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                    T.with_policy_covers() do
                        T.policy_episodes(agenda,entries;solver,snapshot,confirmation_groups=groups)
                    end
                end
                guards=Dict{String,Any}()
                for e in episodes
                    e.structure=="sequence" && continue
                    key=T.semantic_hash(e.body)
                    union!(get!(guards,key,(body=e.body,events=String[])).events,e.events)
                end
                push!(details,(;solver=!isnothing(solver),episodes=length(episodes),guards=collect(values(guards))))
            end
            T.atomic_json(joinpath(out,basename(path)),(;snapshot,details))
            println(snapshot," ",[(d.solver,d.episodes,length(d.guards)) for d in details])
            flush(stdout)
        end
    finally
        close(worker)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    replay_policy_sources(ARGS...)
end
