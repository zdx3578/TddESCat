# Diagnostic time and counters are never part of a world proof or a ticket.
# One append per transition. Async calls only contribute to the counters.
const SETTLEMENT_PHASES = ("source_setup","effect_queries","effect_dependencies","relation_observation",
    "construction_consumers","transition_frontier","history","response_learning","program_feedback",
    "trial_archive","output_observations","observed_conditions","output_construction",
    "certificate_publication","revision_evidence","control_and_service","verdict")

const ARBITRATION_PHASES = ("interventions","common","operator_probes","experiments","circuit",
    "relation","policy","endpoint","comparison","observations",
    "frontier","spatial_controls","constructions","windows","effect_invention",
    "global_vote","attachment")

# Allocation, GC and JIT are Julia-process counters and can overlap. A bridge
# wait is attributed to the settling task only, never to an async completion.
mutable struct PhaseClock
    owner::Task
    phase::Int
    start::UInt64
    last::UInt64
    compilation::UInt64
    recompilation::UInt64
    allocated::Int64
    gc::UInt64
    lock_ns::Int
    read_ns::Int
    missing::Int
    rows::Vector{NamedTuple}
end

function PhaseClock(now)
    bytes = Ref{Int64}()
    Base.gc_bytes(bytes)
    compilation,recompilation = Base.cumulative_compile_time_ns()
    result=PhaseClock(current_task(),1,now,now,compilation,recompilation,bytes[],
        Base.gc_time_ns(),0,0,0,NamedTuple[])
    Base.cumulative_compile_timing(true)
    return result
end

function close_phase!(clock,now,names)
    bytes=Ref{Int64}()
    Base.gc_bytes(bytes)
    compilation,recompilation=Base.cumulative_compile_time_ns()
    gc=Base.gc_time_ns()
    push!(clock.rows,(;phase=names[clock.phase],end_ns=now,
        wall_ns=now-clock.last,compile_ns=compilation-clock.compilation,
        recompile_ns=recompilation-clock.recompilation,gc_ns=gc-clock.gc,
        allocated_bytes=bytes[]-clock.allocated,owner_lock_ns=clock.lock_ns,
        owner_wait_read_ns=clock.read_ns,missing_wait_reports=clock.missing))
    clock.last,clock.compilation,clock.recompilation,clock.allocated,clock.gc=now,compilation,recompilation,bytes[],gc
    clock.lock_ns=clock.read_ns=clock.missing=0
end

# A long program forecast can span many heartbeat polls. Emit a bounded
# number of ordinary interval boundaries while the producer is running.
# The geometric schedule is a telemetry cost limit, never a search budget.
mutable struct ProgramInterval
    owner::Task
    start::UInt64
    next::UInt64
end

function program_sample_due!(p,now)
    (p.owner===current_task() && now>=p.next) || return false
    p.next=now+(now-p.start)
    return true
end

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
    settlement::Union{Nothing,PhaseClock}
    arbitration::Union{Nothing,PhaseClock}
    reuse::Dict{Symbol,ReuseAnalysis}
    program::Union{Nothing,ProgramInterval}
end
ExecutionTrace(path,generation,gate,command,before,sequence,previous,counters,calls)=
    ExecutionTrace(path,generation,gate,command,before,sequence,previous,counters,calls,nothing,nothing,Dict(),nothing)

function ExecutionTrace(store)
    path = store_path(store,"learning","execution.jsonl")
    mkpath(dirname(path))
    return ExecutionTrace(path,string(getpid(),"-",time_ns()),ReentrantLock(),"","",0,0,Dict(),Dict())
end
const ACTIVE_EXECUTION=Base.ScopedValues.ScopedValue{Union{Nothing,ExecutionTrace}}(nothing)

function record_reuse!(operation,work)
    trace=ACTIVE_EXECUTION[]
    isnothing(trace) && return
    lock(trace.gate) do
        operation==:numeric_term && numeric_requests!(work.requests)
        accumulate_reuse!(get!(ReuseAnalysis,trace.reuse,operation),work)
        if operation==:numeric_term && !isnothing(trace.program) &&
                program_sample_due!(trace.program,time_ns())
            execution_stage!("programs";sample=true)
        end
    end
end

function settlement_phase!(name)
    trace=ACTIVE_EXECUTION[]
    isnothing(trace) && return
    lock(trace.gate) do
        clock=trace.settlement
        isnothing(clock) && return
        next=clock.phase==4 && name=="response_learning" ? 8 : clock.phase+1
        clock.owner===current_task() && SETTLEMENT_PHASES[next]==name ||
            error("Unexpected settlement phase")
        close_phase!(clock,time_ns(),SETTLEMENT_PHASES)
        clock.phase=next
    end
end

function arbitration_phase!(name)
    trace=ACTIVE_EXECUTION[]
    isnothing(trace) && return
    lock(trace.gate) do
        clock=trace.arbitration
        !isnothing(clock) && clock.owner===current_task() &&
            clock.phase<length(ARBITRATION_PHASES) && ARBITRATION_PHASES[clock.phase+1]==name ||
            error("Unexpected arbitration phase")
        close_phase!(clock,time_ns(),ARBITRATION_PHASES)
        clock.phase+=1
    end
end

# Meter the producer task only. A bridge or concurrent background fit can
# contribute to the global interval but is not repeated by a consumer.
const PROGRAM_ROOT_READS=Base.ScopedValues.ScopedValue{Union{Nothing,Tuple{Task,Base.RefValue{Int}}}}(nothing)

function measure_numeric_requests(f)
    reads=Ref(0)
    value=Base.ScopedValues.with(f,PROGRAM_ROOT_READS=>(current_task(),reads))
    return (;value,requests=reads[])
end

function numeric_requests!(n)
    meter=PROGRAM_ROOT_READS[]
    !isnothing(meter) && current_task()===first(meter) && (last(meter)[]+=n)
    count_work!("numeric_read_requests",n)
end

function count_work!(name,amount=1)
    trace=ACTIVE_EXECUTION[]
    isnothing(trace) && return
    lock(trace.gate) do
        trace.counters[name]=get(trace.counters,name,0)+amount
    end
end

const DESIGN_WORK=("designs","distinct_designs","draws","requested_draws","requested_outcomes",
    "batch_groups","design_bindings","evaluated_masses","circuit_calls","draw_updates")
const MASS_WORK=("mass_calls","mass_blocks","mass_values","mass_padding")

function record_query_work!(counts,op,report)
    op=="query_circuit" && report isa AbstractDict || return false
    design=haskey(report,"designs")
    mass=haskey(report,"mass_calls")
    # Old workers report the logical batch alone. Frozen scalar and receipt
    # queries have physical calls but no batched design counters.
    fields=design ? (mass ? (DESIGN_WORK...,MASS_WORK...) : DESIGN_WORK) : MASS_WORK
    length(report)==length(fields) && all(fields) do key
        v=get(report,key,nothing)
        v isa Integer && !(v isa Bool) && 0<=v<=typemax(Int)-get(counts,key,0)
    end || return false
    if mass
        calls,blocks,values,padding=(Int128(report[key]) for key in MASS_WORK)
        blocks<=calls<=values && padding<=127blocks &&
            values+padding==calls+127blocks || return false
        if design
            calls==report["circuit_calls"] && values==report["evaluated_masses"] || return false
        end
    end
    for key in fields
        counts[key]=get(counts,key,0)+Int(report[key])
    end
    design && (counts["design_reports"]=get(counts,"design_reports",0)+1)
    mass && (counts["mass_reports"]=get(counts,"mass_reports",0)+1)
    true
end

function bridge_work!(trace,generation,op,status,id,marks,service_ns,service_work=nothing)
    lock(trace.gate) do
        clock=isnothing(trace.arbitration) ? trace.settlement : trace.arbitration
        if !isnothing(clock) && current_task()===clock.owner
            if marks[2]!=0
                clock.lock_ns+=Int(marks[2]-marks[1])
            end
            if marks[5]!=0
                clock.read_ns+=Int(marks[5]-marks[4])
            elseif marks[2]==0 || marks[4]!=0
                clock.missing+=1
            end
        end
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
        if !isnothing(service_work) && !record_query_work!(counts,op,service_work)
            counts["invalid_design_reports"]=get(counts,"invalid_design_reports",0)+1
        end
        counts["caller_ns"]=get(counts,"caller_ns",0)+Int(time_ns()-marks[1])
    end
end

function execution_stage!(stage,rec=nothing;sample=false,projection=nothing)
    t=ACTIVE_EXECUTION[]
    isnothing(t) && return
    lock(t.gate) do
        if !isnothing(rec)
            t.command=command_id(rec.next_sequence)
            t.before=something(rec.before_ref,"")
        end
        now=time_ns()
        if sample
            !isnothing(t.program) && stage=="programs" && isnothing(rec) && t.program.owner===current_task() ||
                error("Unbound partial program interval")
            t.program.next=now+(now-t.program.start)
        elseif stage=="programs"
            t.program=ProgramInterval(current_task(),now,now+UInt64(10^9))
        else
            t.program=nothing
        end
        previous_ns=iszero(t.previous) ? nothing : now-t.previous
        t.sequence+=1
        t.previous=now
        calls=[(;worker,operation,status,counts) for ((worker,operation,status),counts) in t.calls]
        row=(;t.generation,t.command,t.before,t.sequence,stage,monotonic_ns=now,previous_ns,t.counters,calls,
            settlement_version=1,reuse_version=1,reuse_nodes_version=1,
            reuse_nodes=Dict(name=>producer_witness(work) for (name,work) in t.reuse),
            reuse=Dict(name=>reuse_summary(work) for (name,work) in t.reuse))
        isnothing(projection) || (row=merge(row,(member_projection=projection,)))
        membership=drain_member_trace!()
        isnothing(membership) || (row=merge(row,(;member_activity=membership,)))
        sample && (row=merge(row,(;program_sample=(;start_ns=t.program.start,elapsed_ns=now-t.program.start))))
        if !isnothing(t.settlement)
            clock=t.settlement
            try
                close_phase!(clock,now,SETTLEMENT_PHASES)
                row=merge(row,(;settlement=(;start_ns=clock.start,complete=stage=="persist_check",phases=clock.rows)))
            finally
                t.settlement=nothing
                Base.cumulative_compile_timing(false)
            end
        end
        if !isnothing(t.arbitration)
            clock=t.arbitration
            try
                close_phase!(clock,now,ARBITRATION_PHASES)
                complete=stage=="prediction" && clock.phase==length(ARBITRATION_PHASES)
                row=merge(row,(;arbitration=(;start_ns=clock.start,complete,phases=clock.rows)))
            finally
                t.arbitration=nothing
                Base.cumulative_compile_timing(false)
            end
        end
        if stage=="arbitration"
            t.arbitration=PhaseClock(now)
            row=merge(row,(;arbitration_version=1))
        elseif stage=="settle_queries"
            t.settlement=PhaseClock(now)
        end
        open(t.path,"a") do io
            write(io,JSON.json(row),'\n')
        end
        empty!(t.calls)
        empty!(t.counters)
        empty!(t.reuse)
    end
end
