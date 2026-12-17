# Diagnostic time and counters are never part of a world proof or a ticket.
# One append per transition. Async calls only contribute to the counters.
mutable struct ExecutionTrace
    path::String
    generation::String
    gate::ReentrantLock
    command::String
    before::String
    sequence::Int
    previous::UInt64
    counters::Dict{String,Int}
    calls::Dict{Tuple{String,String,String},Dict{String,Int}}
end

function ExecutionTrace(store)
    path = store_path(store,"learning","execution.jsonl")
    mkpath(dirname(path))
    return ExecutionTrace(path,string(getpid(),"-",time_ns()),ReentrantLock(),"","",0,0,Dict(),Dict())
end
const ACTIVE_EXECUTION=Base.ScopedValues.ScopedValue{Union{Nothing,ExecutionTrace}}(nothing)

function count_work!(name,amount=1)
    trace=ACTIVE_EXECUTION[]
    isnothing(trace) && return
    lock(trace.gate) do
        trace.counters[name]=get(trace.counters,name,0)+amount
    end
end

function bridge_work!(trace,generation,op,status,id,marks,service_ns)
    lock(trace.gate) do
        counts=get!(() -> Dict{String,Int}(),trace.calls,(generation,op,status))
        counts["calls"]=get(counts,"calls",0)+1
        if !isnothing(id)
            counts["first_id"]=min(get(counts,"first_id",id),id)
            counts["last_id"]=max(get(counts,"last_id",id),id)
        end
        for (i,k) in enumerate(("lock","encode","write","wait_read","decode","validate"))
            marks[i+1]==0 && break
            counts[k]=get(counts,k,0)+Int(marks[i+1]-marks[i])
        end
        # JSON booleans are Integers in Julia. Treat invalid or unrepresentable
        # measurements as missing, leaving the call in the coverage denominator.
        if service_ns isa Integer && !(service_ns isa Bool) &&
           0<=service_ns<=typemax(Int)-get(counts,"service_ns",0)
            counts["service_ns"]=get(counts,"service_ns",0)+Int(service_ns)
            counts["service_reports"]=get(counts,"service_reports",0)+1
        end
        counts["caller_ns"]=get(counts,"caller_ns",0)+Int(time_ns()-marks[1])
    end
end

function execution_stage!(stage,rec=nothing)
    t=ACTIVE_EXECUTION[]
    isnothing(t) && return
    lock(t.gate) do
        if !isnothing(rec)
            t.command=command_id(rec.next_sequence)
            t.before=something(rec.before_ref,"")
        end
        now=time_ns()
        previous_ns=iszero(t.previous) ? nothing : now-t.previous
        t.sequence+=1
        t.previous=now
        calls=[(;worker,operation,status,counts) for ((worker,operation,status),counts) in t.calls]
        row=(;t.generation,t.command,t.before,t.sequence,stage,monotonic_ns=now,previous_ns,t.counters,calls)
        open(t.path,"a") do io
            write(io,JSON.json(row),'\n')
        end
        empty!(t.calls)
        empty!(t.counters)
    end
end
