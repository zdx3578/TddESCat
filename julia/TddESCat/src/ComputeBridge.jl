const COMPUTE_PROTOCOL = "compute/v1"
const COMPUTE_EXECUTION = ("completed","incomplete","unsupported","invalid_input","failed","invalidated")

mutable struct ComputeWorker
    process::Base.Process
    request_id::Int
    lock::ReentrantLock
    available::Bool
    capabilities::Union{Nothing,Dict{String,Any}}
end

ComputeWorker(command::Cmd) = ComputeWorker(open(command,"r+"),0,ReentrantLock(),true,nothing)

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

function compute_request!(worker::ComputeWorker, snapshot::String, operation::String, payload=nothing)
    return lock(worker.lock) do
        scope = compute_scope(snapshot,operation,nothing)
        worker.available || return unavailable_computation("invalidated",scope,"worker generation is closed")
        if !isnothing(worker.capabilities) && operation ∉ worker.capabilities["operations"]
            return unavailable_computation("unsupported",scope,"operation is outside the declared backend capabilities")
        end
        worker.request_id += 1
        id = worker.request_id
        scope["request_id"] = id
        body = Dict{String,Any}("protocol"=>COMPUTE_PROTOCOL,"request_id"=>id,
            "snapshot"=>snapshot,"operation"=>operation)
        isnothing(payload) || (body["payload"] = payload)
        try
            write(worker.process,JSON.json(body),'\n')
            flush(worker.process)
            eof(worker.process) && error("Compute worker exited")
            result = parse_json(readline(worker.process))
            result["protocol"] == COMPUTE_PROTOCOL && result["request_id"] == id &&
                result["snapshot"] == snapshot || error("Compute response identity mismatch")
            return decode_compute_result(result,scope)
        catch e
            e isa InterruptException && rethrow()
            worker.available = false
            return unavailable_computation("failed",scope,sprint(showerror,e))
        end
    end
end

function Base.close(worker::ComputeWorker)
    lock(worker.lock) do
        worker.available = false
        isopen(worker.process) && close(worker.process)
    end
end

function declare_compute_backend!(worker,entry,expected,required)
    capabilities = require_compute_value(compute_request!(worker,"bootstrap","capabilities"))
    operations = get(capabilities,"operations",nothing)
    capabilities["backend"] == expected && nonempty_string(get(capabilities,"version",nothing)) &&
        operations isa AbstractVector && all(nonempty_string,operations) && allunique(operations) ||
        error("Invalid compute capabilities for " * entry)
    issubset(required,operations) || error("Compute backend is missing required operations for " * entry)
    worker.capabilities = capabilities
    return worker
end

function with_compute(f,config)
    backends = Dict{String,ComputeWorker}()
    try
        if !isnothing(config.compute)
            for (name,path) in config.compute
                command = endswith(name,"_python") ? Cmd([path,"-m","tddesc_compute.worker"]) : Cmd([path])
                worker = ComputeWorker(command)
                backends[name] = worker
                if name == "circuit_python"
                    declare_compute_backend!(worker,name,"cvc5",["train_circuit","query_circuit"])
                elseif name == "solver_python"
                    declare_compute_backend!(worker,name,"cvc5",["solve","synthesize_guard"])
                else
                    required = ["compile_bool","entails_bool","release"]
                    if !isnothing(config.learning) && get(config.learning,"competing_role_backend","native") == "factor"
                        push!(required,"evaluate_bool_batch")
                    end
                    declare_compute_backend!(worker,name,"atddc",required)
                end
            end
            if haskey(config.compute,"solver_python") && !isnothing(config.learning) &&
                    get(config.learning,"sequences",false)
                command = Cmd([config.compute["solver_python"],"-m","tddesc_compute.worker"])
                worker = ComputeWorker(command)
                backends["policy_synthesis"] = worker
                declare_compute_backend!(worker,"policy_synthesis","cvc5",["synthesize_guard"])
            end
        end
        return f(backends)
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
