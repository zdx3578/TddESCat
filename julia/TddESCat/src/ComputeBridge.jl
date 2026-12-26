const COMPUTE_PROTOCOL = "compute/v2"
const COMPUTE_EXECUTION = ("completed","incomplete","unsupported","invalid_input","failed","invalidated")

mutable struct ComputeWorker
    process::Base.Process
    request_id::Int
    lock::ReentrantLock
    @atomic available::Bool
    lifecycle::ReentrantLock
    shutdown_grace::Float64
    capabilities::Union{Nothing,Dict{String,Any}}
    pin::String
    config_digest::String
    generation::String
    startup_ns::Int
    startup_allocated::Int
end

const RATIONAL_FACTOR_WORKER = Base.ScopedValues.ScopedValue{Union{Nothing,ComputeWorker}}(nothing)
const FACTOR_COST_CALLS = Base.ScopedValues.ScopedValue{Union{Nothing,Vector{NamedTuple}}}(nothing)

function ComputeWorker(command::Cmd;config_digest=bytes2hex(sha256(read(@__FILE__))),shutdown_grace=2.0)
    seconds(shutdown_grace) || throw(ArgumentError("Invalid compute shutdown grace"))
    startup=@timed begin
        pin = strip(read(`$command --identity`,String))
        occursin(r"^[0-9a-f]{64}$",pin) || error("Invalid compute backend build identity")
        process=open(command,"r+")
        (;pin,process,generation=string(getpid(),"-",getpid(process),"-",time_ns()))
    end
    return ComputeWorker(startup.value.process,0,ReentrantLock(),true,ReentrantLock(),Float64(shutdown_grace),
        nothing,startup.value.pin,config_digest,startup.value.generation,compression_ns(startup),startup.bytes)
end

function compute_wire(io,value)
    if value === nothing
        print(io,'n')
    elseif value isa Bool
        print(io,value ? 't' : 'f')
    elseif value isa Integer
        print(io,'i',value,';')
    elseif value isa AbstractFloat
        print(io,'d',string(reinterpret(UInt64,Float64(value));base=16,pad=16),';')
    elseif value isa AbstractString
        print(io,'s',ncodeunits(value),':',value)
    elseif value isa AbstractVector
        print(io,'[')
        foreach(v->compute_wire(io,v),value)
        print(io,']')
    elseif value isa AbstractDict
        print(io,'{')
        for key in sort!(collect(keys(value)))
            compute_wire(io,key)
            compute_wire(io,value[key])
        end
        print(io,'}')
    else
        error("Unsupported compute input")
    end
end
function compute_digest(value)
    bytes=IOBuffer()
    compute_wire(bytes,value)
    return content_hash(take!(bytes))
end

const COMPUTE_KINDS = ("Boolean","Integer","Rational","Relation","Probability","Candidate","Checkpoint",
    "Handle","Artifact","Capabilities","Acknowledgement")

function compute_scope(snapshot,operation,id)
    return Dict{String,Any}("protocol"=>COMPUTE_PROTOCOL,"snapshot"=>snapshot,"operation"=>operation,"request_id"=>id)
end

function unavailable_computation(status,scope,detail)
    return (;execution_status=status,result_kind="Acknowledgement",semantic_status="unknown",requested_scope=scope,
        covered_scope=nothing,completeness="unavailable",remaining_work=[scope],read_dependencies=[],
        value=nothing,detail)
end

function decode_compute_result(row,scope)
    row["requested_scope"] == scope || error("Compute response scope differs from request")
    execution_status,result_kind,semantic_status = row["execution_status"],row["result_kind"],row["semantic_status"]
    covered_scope,completeness = row["covered_scope"],row["completeness"]
    read_dependencies,remaining_work = row["read_dependencies"],row["remaining_work"]
    execution_status in COMPUTE_EXECUTION && result_kind in COMPUTE_KINDS &&
        semantic_status in ("available","true","false","model_result","unknown","conflict") &&
        completeness in ("complete","partial","unavailable") &&
        read_dependencies isa AbstractVector && remaining_work isa AbstractVector || error("Invalid compute outcome")
    if completeness == "complete"
        covered_scope == scope && execution_status == "completed" && isempty(remaining_work) ||
            error("Unconfirmed compute coverage")
    end
    if execution_status != "completed"
        semantic_status == "unknown" && isnothing(row["value"]) || error("Incomplete computation claimed a value")
    end
    return (;execution_status,result_kind,semantic_status,requested_scope=scope,covered_scope,completeness,
        remaining_work,read_dependencies,value=row["value"],detail=row["detail"])
end

compute_has_value(row) = row.execution_status == "completed" && row.completeness == "complete" &&
    row.semantic_status in ("available","true","false","model_result") && !isnothing(row.value)

function bounded_wire_size(value)
    value isa AbstractString && return max(1,cld(ncodeunits(value),32))
    xs = value isa AbstractDict || value isa NamedTuple ? values(value) :
        value isa AbstractArray || value isa Tuple ? value : nothing
    isnothing(xs) && return 1
    n = 1
    for x in xs
        n += bounded_wire_size(x)
        n <= 4096 || break
    end
    return n
end

function worker_peak_bytes(worker)
    Sys.islinux() && process_running(worker.process) || return nothing
    try
        status=read("/proc/$(getpid(worker.process))/status",String)
        peak=match(r"(?m)^VmHWM:\s+(\d+) kB$",status)
        return isnothing(peak) ? nothing : parse(Int,peak.captures[1])*1024
    catch e
        e isa Base.IOError || e isa SystemError || rethrow()
        return nothing
    end
end

function compute_request!(worker::ComputeWorker, snapshot::String, operation::String, payload=nothing;evidence_cutoff=snapshot)
    sampled=!isnothing(OPERATION_RECEIPTS[])
    stage=PHYSICAL_STAGE[]
    calls=FACTOR_COST_CALLS[]
    started=sampled || !isnothing(stage) || !isnothing(calls) ? time_ns() : UInt64(0)
    trace=ACTIVE_EXECUTION[]
    marks=isnothing(trace) ? nothing : zeros(UInt64,7)
    isnothing(trace) || (marks[1]=time_ns())
    request_number=nothing
    service_ns=service_work=nothing
    terminal="failed"
    response = try
      answer=lock(worker.lock) do
        isnothing(trace) || (marks[2]=time_ns())
        scope = compute_scope(snapshot,operation,nothing)
        worker.available || return unavailable_computation("invalidated",scope,"worker generation is closed")
        if !isnothing(worker.capabilities) && operation ∉ worker.capabilities["operations"]
            return unavailable_computation("unsupported",scope,"operation is outside the declared backend capabilities")
        end
        worker.request_id += 1
        id = worker.request_id
        request_number=id
        scope["request_id"] = id
        input = isnothing(payload) ? Dict{String,Any}() : parse_json(JSON.json(payload))
        merge!(scope,Dict("backend_pin"=>worker.pin,"input_digest"=>compute_digest(input),
            "config_digest"=>worker.config_digest,"evidence_cutoff"=>evidence_cutoff))
        body = copy(scope)
        isnothing(payload) || (body["payload"] = input)
        try
            encoded=JSON.json(body)
            isnothing(trace) || (marks[3]=time_ns())
            write(worker.process,encoded,'\n')
            flush(worker.process)
            isnothing(trace) || (marks[4]=time_ns())
            eof(worker.process) && error("Compute worker exited")
            line=readline(worker.process)
            isnothing(trace) || (marks[5]=time_ns())
            result = parse_json(line)
            isnothing(trace) || (marks[6]=time_ns())
            service_ns=get(result,"service_ns",nothing)
            service_work=get(result,"service_work",nothing)
            result["protocol"] == COMPUTE_PROTOCOL && result["request_id"] == id &&
                result["snapshot"] == snapshot || error("Compute response identity mismatch")
            (@atomic worker.available) || return unavailable_computation("invalidated",scope,"worker generation was closed")
            decoded = decode_compute_result(result,scope)
            if decoded.execution_status == "completed"
                expected = [Dict("field"=>k,"sha256"=>compute_digest(input[k])) for k in sort!(collect(keys(input)))]
                decoded.read_dependencies == expected || error("Worker read set differs from frozen inputs")
            end
            isnothing(trace) || (marks[7]=time_ns())
            return decoded
        catch e
            e isa InterruptException && rethrow()
            (@atomic worker.available) || return unavailable_computation("invalidated",scope,"worker generation was closed")
            @atomic worker.available = false
            return unavailable_computation("failed",scope,sprint(showerror,e))
        end
      end
      terminal=answer.execution_status
      answer
    catch ex
        ex isa InterruptException && (terminal="cancelled")
        rethrow()
    finally
        isnothing(trace) || bridge_work!(trace,worker.generation,operation,terminal,request_number,marks,service_ns,service_work)
    end
    isnothing(stage) || (stage.bridge+=Int(time_ns()-started))
    if !isnothing(calls)
        elapsed_ns=Int(time_ns()-started)
        push!(calls,(;scope=response.requested_scope,response.execution_status,elapsed_ns,
            result=compute_has_value(response) ? compute_digest(response.value) : nothing))
    end
    if sampled
        elapsed_ns=time_ns()-started
        # The live adapter still returns the exact original response. The
        # recorder samples completed and failed transactions separately.
        work = () -> bounded_wire_size((payload,response.value))
        record_operation!("compute",operation * "-" * response.execution_status,work) do
            (;operation,input=isnothing(payload) ? Dict{String,Any}() : payload,response,backend=worker.pin,
                elapsed_ns,worker_peak_bytes=worker_peak_bytes(worker))
        end
    end
    return response
end

function Base.close(worker::ComputeWorker)
    lock(worker.lifecycle) do
        @atomic worker.available = false
        # A slow pure query may own the request lock. Its frozen request can
        # be restored. Stop this process before joining that lock.
        busy = !trylock(worker.lock)
        busy || unlock(worker.lock)
        if busy && process_running(worker.process)
            kill(worker.process)
        elseif isopen(worker.process.in)
            close(worker.process.in)
        end
        if process_running(worker.process) &&
                timedwait(()->process_exited(worker.process),worker.shutdown_grace;pollint=0.02)==:timed_out
            kill(worker.process,Base.SIGKILL)
        end
        wait(worker.process)
        lock(worker.lock) do
            isopen(worker.process) && close(worker.process)
        end
    end
end

function declare_compute_backend!(worker,entry,expected,required)
    probe=@timed require_compute_value(compute_request!(worker,"bootstrap","capabilities"))
    worker.startup_ns+=compression_ns(probe)
    worker.startup_allocated+=probe.bytes
    capabilities=probe.value
    operations = get(capabilities,"operations",nothing)
    capabilities["backend"] == expected && nonempty_string(get(capabilities,"version",nothing)) &&
        operations isa AbstractVector && all(nonempty_string,operations) && allunique(operations) ||
        error("Invalid compute capabilities for " * entry)
    missing=setdiff(required,operations)
    isempty(missing) || error("Compute backend is missing required operations for " * entry * ": " * join(missing,", "))
    worker.capabilities = capabilities
    return worker
end

function native_compute_worker_command(path=nothing;root=normpath(joinpath(@__DIR__,"../../..")))
    python=configured_host_python("compute_python",path;root)
    launcher=joinpath(root,"python","compute","src","tddesc_compute","launch.py")
    return Cmd([python,"-I",launcher])
end

function required_factor_operations(learning)
    required=["compile_bool","entails_bool","release","contract_rational","count_models","common_experiment"]
    if !isnothing(learning) && get(learning,"competing_role_backend","native")=="factor"
        push!(required,"evaluate_bool_batch")
    end
    return required
end

function with_compute(f,config)
    backends = Dict{String,ComputeWorker}()
    try
        if !isnothing(config.compute)
            shutdown_grace = get(config.execution,"compute_shutdown_grace_seconds",2.0)
            commands = Dict{String,Cmd}()
            for (name,path) in config.compute
                name in ("solver_python","circuit_python","factor_kernel") ||
                    error("Undeclared compute backend: $name")
                command = if endswith(name,"_python")
                    get!(commands,path) do
                        native_compute_worker_command(path)
                    end
                else
                    Cmd([path])
                end
                worker = ComputeWorker(command;config_digest=bytes2hex(sha256(read(config.path))),shutdown_grace)
                backends[name] = worker
                if name == "circuit_python"
                    declare_compute_backend!(worker,name,"cvc5",["train_circuit","query_circuit","sample_circuit"])
                    # Interactive inference owns a separate pipe and request lock.
                    query = ComputeWorker(command;config_digest=worker.config_digest,shutdown_grace)
                    backends["circuit_query"] = query
                    declare_compute_backend!(query,"circuit_query","cvc5",["query_circuit"])
                    query.pin == worker.pin || error("Circuit fitting and inference builds differ")
                elseif name == "solver_python"
                    declare_compute_backend!(worker,name,"cvc5",["solve","synthesize_guard"])
                else
                    required=required_factor_operations(config.learning)
                    declare_compute_backend!(worker,name,"atddc",required)
                end
            end
            if haskey(config.compute,"solver_python") && !isnothing(config.learning) &&
                    get(config.learning,"sequences",false)
                command = commands[config.compute["solver_python"]]
                worker = ComputeWorker(command;config_digest=bytes2hex(sha256(read(config.path))),shutdown_grace)
                backends["policy_synthesis"] = worker
                declare_compute_backend!(worker,"policy_synthesis","cvc5",["solve","synthesize_guard"])
            end
        end
        return Base.ScopedValues.with(() -> f(backends),RATIONAL_FACTOR_WORKER=>get(backends,"factor_kernel",nothing))
    finally
        for worker in values(backends)
            close(worker)
        end
    end
end

function require_compute_value(result)
    compute_has_value(result) ||
        throw(ArgumentError("Compute value unavailable ($(result.execution_status), $(result.detail))"))
    return result.value
end
