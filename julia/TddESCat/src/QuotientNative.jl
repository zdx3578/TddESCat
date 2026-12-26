# Included by AdjacentEffects. Only the caller owns evidence time, bindings and
# command authority. Cached numeric diagrams cannot carry any of those rights.
import TOML

const QuotientProof = @NamedTuple{classes::Vector{Int},table::Vector{Int},witness::Tuple{Int,Int}}
mutable struct QuotientWorker
    process::Base.Process
    versions::Vector{String}
    cache::Dict{String,QuotientProof}
    cache_bytes::Int
    native_calls::Int
    cache_hits::Int
    failures::Int
    guard::ReentrantLock
end

"""Failures count native non-factorizations, not cache hits or transport errors."""
function quotient_stats(worker::QuotientWorker)
    lock(worker.guard) do
        (;worker.native_calls,worker.cache_hits,worker.failures)
    end
end

function quotient_config(config_path)
    runtime=TOML.parsefile(config_path)["runtime"]
    base=dirname(abspath(config_path))
    localpath(path)=normpath(isabspath(path) ? path : joinpath(base,path))
    binary=runtime["gap"]
    binary isa String && !isempty(binary) || error("Missing GAP executable")
    gap=occursin('/',binary) || occursin('\\',binary) ? localpath(binary) : Sys.which(binary)
    !isnothing(gap) && isfile(gap) || error("GAP executable not found")
    paths=runtime["gap_roots"]
    paths isa Vector && !isempty(paths) && all(path->path isa String && !isempty(path),paths) ||
        error("Missing GAP package roots")
    roots=localpath.(paths)
    all(path->isdir(path) && !occursin(';',path),roots) || error("Invalid GAP package root")
    gap,join(roots,';')
end

"""Run a callback with one required, persistent FinSetsForCAP process."""
function with_quotient_backend(callback,config_path)
    gap,roots=quotient_config(config_path)
    program=joinpath(@__DIR__,"ActionQuotients.g")
    process=open(`$gap -l $roots -b -q -r -A --quitonbreak --alwaystrace $program`,"r+")
    try
        ready=split(readline(process))
        length(ready)==4 && first(ready)=="quotient-ready" &&
            all(version->occursin(r"^[0-9.-]+$",version),ready[2:end]) ||
            error("Missing native quotient packages")
        worker=QuotientWorker(process,String.(ready[2:end]),Dict{String,QuotientProof}(),
                              0,0,0,0,ReentrantLock())
        result=callback(worker)
        println(process,"0 0")
        close(process.in)
        readline(process)=="quotient-finished $(worker.native_calls)" ||
            error("Incomplete native quotient session")
        wait(process)
        success(process) || error("Native quotient process failed")
        return result
    finally
        isopen(process.in) && close(process.in)
        process_running(process) && kill(process)
        wait(process)
        close(process)
    end
end

function dense_quotient_column(column,count)
    length(column)==count && minimum(column)==1 && maximum(column)<=count &&
        length(BitSet(column))==maximum(column)
end

# The request includes the full answer vector. Two tasks on the same
# partition need not have the same answer or even admit the same factor.
function quotient_request(columns,answers)
    count=length(answers)
    count>0 && dense_quotient_column(answers,count) ||
        throw(ArgumentError("Expected nonempty dense answers"))
    request=IOBuffer()
    println(request,count,' ',length(columns))
    for column in columns
        dense_quotient_column(column,count) ||
            throw(ArgumentError("Expected aligned dense quotient readings"))
        join(request,column,' ')
        println(request)
    end
    join(request,answers,' ')
    println(request)
    String(take!(request))
end

function checked_quotient(reply,columns,answers)::QuotientProof
    count=length(answers)
    fields=split(reply)
    length(fields)>=4+count && first(fields)=="factor" || error("Incomplete quotient answer")
    numbers=parse.(Int,fields[2:end])
    groups,left,right=numbers[1:3]
    classes=numbers[4:3+count]
    table=numbers[4+count:end]
    dense_quotient_column(classes,count) && maximum(classes)==groups ||
        error("Invalid quotient projection")

    # Independent kernel check, insensitive to the ordering chosen by GAP.
    # Identical rows cannot split. Equal cardinalities then forbid mergers.
    observed=Dict{Vector{Int},Int}()
    for position in eachindex(classes)
        row=Int[column[position] for column in columns]
        get!(observed,row,classes[position])==classes[position] ||
            error("Quotient split identical joint readings")
    end
    length(observed)==groups || error("Quotient merged distinct joint readings")
    if (left,right)==(0,0)
        length(table)==groups && table[classes]==answers || error("Invalid quotient action")
    else
        isempty(table) && 1<=left<=count && 1<=right<=count &&
            classes[left]==classes[right] && answers[left]!=answers[right] ||
            error("Invalid quotient conflict witness")
    end
    (;classes,table,witness=(left,right))
end

function quotient_factor!(worker::QuotientWorker,columns::Vector{Vector{Int}},answers::Vector{Int})
    request=quotient_request(columns,answers)
    lock(worker.guard) do
        isopen(worker.process.in) || error("Closed quotient session")
        prior=get(worker.cache,request,nothing)
        if !isnothing(prior)
            worker.cache_hits+=1
            return (;classes=copy(prior.classes),table=copy(prior.table),witness=prior.witness)
        end
        write(worker.process,request)
        flush(worker.process)
        proof=checked_quotient(readline(worker.process),columns,answers)
        worker.native_calls+=1
        worker.failures+=Int(proof.witness!=(0,0))

        # Bound both entry count and payload. Never retain caller-owned
        # vectors, including the vectors returned by a previous cache miss.
        payload=sizeof(request)+sizeof(proof.classes)+sizeof(proof.table)
        if payload<=8*1024^2
            if length(worker.cache)>=2048 || worker.cache_bytes+payload>8*1024^2
                empty!(worker.cache)
                worker.cache_bytes=0
            end
            worker.cache[request]=(;classes=copy(proof.classes),table=copy(proof.table),witness=proof.witness)
            worker.cache_bytes+=payload
        end
        proof
    end
end
