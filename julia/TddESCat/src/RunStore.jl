struct RunStore
    public_dir::String
end

store_path(store, parts...) = joinpath(store.public_dir, parts...)

# SHA.update! copies one 64-byte block at a time. With String code units,
# Julia 1.12 checks aliases by hashing the backing string on each copy.
# Give a multi-block message one contiguous byte buffer.
sha_input(bytes) = bytes
sha_input(bytes::Base.CodeUnits{UInt8}) = length(bytes)>64 ? Vector{UInt8}(bytes) : bytes
sha_input(text::AbstractString) = sha_input(codeunits(String(text)))
content_hash(bytes) = bytes2hex(sha256(sha_input(bytes)))
content_hash(text::AbstractString) = content_hash(codeunits(String(text)))

function content_hash(bytes::Union{Vector{UInt8},Base.CodeUnits{UInt8,String}})
    # Larger evidence buffers use the same host SHA-256 implementation as file seals.
    length(bytes)<1024 && return bytes2hex(sha256(sha_input(bytes)))
    return native_content_hash(bytes)
end

function native_content_hash(bytes::Union{Vector{UInt8},Base.CodeUnits{UInt8,String}})
    digest=Vector{UInt8}(undef,32)
    result=GC.@preserve bytes digest ccall((:SHA256,libcrypto),Ptr{UInt8},
        (Ptr{UInt8},Csize_t,Ptr{UInt8}),pointer(bytes),length(bytes),pointer(digest))
    result==C_NULL && error("Could not hash the evidence buffer")
    return bytes2hex(digest)
end

content_hash_file(path) = open(content_hash_io, path, "r")

function content_hash_io(io)
    return stream_content_hash() do ctx
        buffer=Vector{UInt8}(undef,64*1024)
        while !eof(io)
            n=readbytes!(io,buffer)
            feed_content_hash!(ctx,buffer,n)
        end
    end
end

function feed_content_hash!(ctx,buffer::Vector{UInt8},count=length(buffer))
    0<=count<=length(buffer) || throw(BoundsError(buffer,count))
    ccall((:EVP_DigestUpdate,libcrypto),Cint,(Ptr{Cvoid},Ptr{UInt8},Csize_t),
        ctx,buffer,count)==1 || error("Could not update a SHA-256 file digest")
end

function stream_content_hash(feed)
    # OpenSSL uses the host's SHA-256 instructions when available. Keep the
    # same content address as the ordinary in-memory SHA-256 path.
    ctx = ccall((:EVP_MD_CTX_new, libcrypto), Ptr{Cvoid}, ())
    ctx == C_NULL && error("Could not initialize a SHA-256 file digest")
    try
        method = ccall((:EVP_sha256, libcrypto), Ptr{Cvoid}, ())
        ccall((:EVP_DigestInit_ex, libcrypto), Cint, (Ptr{Cvoid},Ptr{Cvoid},Ptr{Cvoid}),
            ctx,method,C_NULL)==1 || error("Could not initialize a SHA-256 file digest")
        feed(ctx)
        digest = Vector{UInt8}(undef, 32)
        output_size = Ref{Cuint}(0)
        ccall((:EVP_DigestFinal_ex, libcrypto), Cint, (Ptr{Cvoid},Ptr{UInt8},Ref{Cuint}),
            ctx,digest,output_size)==1 && output_size[]==length(digest) || error("Could not finish a SHA-256 file digest")
        return bytes2hex(digest)
    finally
        ccall((:EVP_MD_CTX_free, libcrypto), Cvoid, (Ptr{Cvoid},), ctx)
    end
end
utc_timestamp() = string(now(UTC)) * "Z"

function sync_directory(directory)
    handle = ccall(:open, Cint, (Cstring, Cint), directory, 0)
    systemerror("open directory", handle < 0)
    try
        systemerror("fsync directory", ccall(:fsync, Cint, (Cint,), handle) != 0)
    finally
        ccall(:close, Cint, (Cint,), handle)
    end
end

function atomic_write(write_content::Function, path)
    directory = dirname(path)
    mkpath(directory)
    temp, io = mktemp(directory)
    try
        result = write_content(io)
        flush(io)
        systemerror("fsync file", ccall(:fsync, Cint, (Cint,), fd(io)) != 0)
        close(io)
        systemerror("rename", ccall(:rename, Cint, (Cstring, Cstring), temp, path) != 0)
        sync_directory(directory)
        return result
    finally
        isopen(io) && close(io)
        isfile(temp) && rm(temp)
    end
end

function atomic_write(path, bytes)
    return atomic_write(path) do io
        write(io, bytes)
        nothing
    end
end

atomic_json(path, value; digest=false) = write_json_atomically(JSON.json,path,value,digest)

function write_json_atomically(writer, path, value, digest)
    return atomic_write(path) do io
        writer(io, value)
        write(io, UInt8('\n'))
        digest || return nothing
        flush(io)
        seekstart(io)
        return content_hash_io(io)
    end
end
parse_json(text) = JSON.parse(text; dicttype=Dict{String,Any}, allownan=false)
read_json(path) = JSON.parsefile(path; dicttype=Dict{String,Any}, allownan=false)

function with_run(f, public_dir::AbstractString;wait=false)
    dir = abspath(public_dir)
    mkpath(dir)
    return open(joinpath(dir, ".writer.lock"), "a") do io
        # A run has a single owner. Independent scientific publications wait
        # for the shared atomic head before comparing dependencies and merging.
        flags=wait ? 2 : 6
        while ccall(:flock,Cint,(Cint,Cint),fd(io),flags)!=0
            Base.Libc.errno()==Base.Libc.EINTR && continue
            systemerror("run already has a writer",true)
        end
        with_compression_run(f,RunStore(dir))
    end
end

function write_blob(store, bytes)
    digest = content_hash(bytes)
    path = store_path(store, "blobs", digest)
    if isfile(path)
        read(path) == bytes || error("Existing blob digest mismatch")
    else
        atomic_write(path, bytes)
    end
    return digest
end

function blob_path(store, digest)
    digest isa String && occursin(r"^[a-f0-9]{64}\z", digest) || error("Invalid blob digest")
    return store_path(store, "blobs", digest)
end

function read_blob(store, digest)
    bytes = read(blob_path(store, digest))
    content_hash(bytes) == digest || error("Blob digest mismatch")
    return bytes
end

const EFFECT_DECLARATIONS_CODEC = "public-effect-declarations/zlib-json-v1"
const EFFECT_DECLARATIONS_CHUNK_ROWS = 2048
const EFFECT_QUESTION_LIST_CODEC = "public-effect-question-lists/sha256-v1"
const EFFECT_QUESTION_LIST_PREFIX = "{\"effect_question_storage\":"

function decision_field(row::NamedTuple, key, value)
    return merge(row,NamedTuple{(key,)}((value,)))
end
function decision_field(row::AbstractDict, key, value)
    updated=copy(row)
    updated[string(key)]=value
    return updated
end

# The same ordered definitions occur in a vote, its comparison domain and its
# served contract. Only those schema-defined fields can contain list references.
function map_effect_question_lists(rewrite,record)
    function fields(row, names)
        isnothing(row) && return row
        if response_field(row,:reason)=="test_endpoint_transform" &&
                response_field(row,:source) in (:endpoint,"endpoint")
            subject=response_field(row,:subject)
            (subject isa Tuple || subject isa AbstractVector) && length(subject)==5 ||
                error("Invalid endpoint subject")
            value=rewrite(subject[3])
            value===subject[3] && return row
            updated_subject=if subject isa Tuple
                Base.setindex(subject,value,3)
            else
                Any[subject[1],subject[2],value,subject[4],subject[5]]
            end
            return decision_field(row,:subject,updated_subject)
        end
        response_field(row,:reason)=="distinguish_effect_definitions" || return row
        for name in names
            original=response_field(row,name)
            value=rewrite(original)
            value===original || (row=decision_field(row,name,value))
        end
        return row
    end
    function candidate(row)
        result=fields(row,(:subject,))
        isnothing(row) && return result
        domain=response_field(row,:comparison_domain)
        if response_field(row,:reason)=="distinguish_effect_definitions" && !isnothing(domain)
            target=response_field(domain,:target)
            value=rewrite(target)
            value===target || (result=decision_field(result,:comparison_domain,decision_field(domain,:target,value)))
        end
        return result
    end
    arbitration=get(record,"task_arbitration",nothing)
    updated=record
    if !isnothing(arbitration)
        revised=arbitration
        for key in (:choice,:baseline)
            prior=response_field(arbitration,key)
            next=candidate(prior)
            next===prior || (revised=decision_field(revised,key,next))
        end
        candidates=response_field(arbitration,:candidates)
        if !isnothing(candidates)
            rows=Any[candidate(row) for row in candidates]
            all(((a,b),)->a===b,zip(rows,candidates)) || (revised=decision_field(revised,:candidates,rows))
        end
        revised===arbitration || (updated=decision_field(updated,:task_arbitration,revised))
    end
    contracts=get(record,"question_contracts",nothing)
    if !isnothing(contracts)
        rows=Any[fields(row,(:subject,:queries)) for row in contracts]
        all(((a,b),)->a===b,zip(rows,contracts)) ||
            (updated=decision_field(updated,:question_contracts,rows))
    end
    return updated
end

effect_question_digest(value) = value isa String && occursin(r"^[0-9a-f]{64}\z",value)

function pack_effect_question_lists(store,record)
    entries=Dict{String,Int}()
    memo=IdDict{Any,Any}()
    # Count owners by identity, with no traversal of their contents. A
    # repeated short list can be orders of magnitude larger than a long
    # singleton. Avoid a file per tiny list unless it saves a page.
    copies=IdDict{Any,Int}()
    arbitration=get(record,"task_arbitration",nothing)
    if !isnothing(arbitration)
        for row in response_field(arbitration,:candidates,())
            response_field(row,:source) in (:endpoint,"endpoint") &&
                response_field(row,:reason)=="test_endpoint_transform" || continue
            ids=response_field(row,:subject)[3]
            copies[ids]=get(copies,ids,0)+1
        end
    end
    stored=map_effect_question_lists(record) do ids
        ids isa AbstractVector && (length(ids)>EFFECT_DECLARATIONS_CHUNK_ROWS ||
            (get(copies,ids,0)-1)*(67*length(ids)-92)>=4096) || return ids
        get!(memo,ids) do
            all(effect_question_digest,ids) || return ids
            bytes=Vector{UInt8}(undef, Base.Checked.checked_mul(length(ids),32))
            for (i,value) in enumerate(ids)
                hex2bytes!(@view(bytes[32(i-1)+1:32i]),value)
            end
            digest=write_blob(store,bytes)
            entries[digest]=length(ids)
            (;effect_question_list=digest)
        end
    end
    isempty(entries) && return stored,nothing
    return stored,(;codec=EFFECT_QUESTION_LIST_CODEC,entries)
end

function write_effect_question_decision(path,record,storage)
    # Recovery can detect a packed decision without parsing large legacy files.
    return atomic_write(path) do io
        write(io,EFFECT_QUESTION_LIST_PREFIX)
        JSON.json(io,storage)
        for (key,value) in record
            write(io,UInt8(','))
            JSON.json(io,key)
            write(io,UInt8(':'))
            DecisionJSON.write_field(io,value)
        end
        write(io,"}\n")
        flush(io)
        seekstart(io)
        return content_hash_io(io)
    end
end

function has_effect_question_storage(path)
    return open(path,"r") do io
        return read(io,ncodeunits(EFFECT_QUESTION_LIST_PREFIX))==codeunits(EFFECT_QUESTION_LIST_PREFIX)
    end
end

function effect_question_list_storage(record)
    haskey(record,"effect_question_storage") || return nothing
    storage=record["effect_question_storage"]
    storage isa AbstractDict && length(storage)==2 && get(storage,"codec",nothing)==EFFECT_QUESTION_LIST_CODEC ||
        error("Invalid effect question storage")
    entries=get(storage,"entries",nothing)
    valid((digest,count)) = effect_question_digest(digest) && count isa Integer && !(count isa Bool) && count>0
    entries isa AbstractDict && !isempty(entries) && all(valid,entries) ||
        error("Invalid effect question storage inventory")
    return entries
end

function resolve_effect_question_lists(read,record)
    entries=effect_question_list_storage(record)
    seen=Set{String}()
    updated=map_effect_question_lists(record) do value
        value isa AbstractDict && haskey(value,"effect_question_list") || return value
        digest=value["effect_question_list"]
        length(value)==1 && effect_question_digest(digest) && !isnothing(entries) && haskey(entries,digest) ||
            error("Invalid effect question list reference")
        push!(seen,digest)
        read(value,digest,entries[digest])
    end
    isnothing(entries) || seen==Set(keys(entries)) || error("Incomplete effect question list inventory")
    return updated
end

function checked_effect_question_list_size(bytes,count)
    iszero(rem(bytes,32)) && bytes÷32==count || error("Effect question list size mismatch")
end

include("QueryBranchStorage.jl")
include("RankingAttemptStorage.jl")
include("DecisionJSON.jl")

function write_public_decision(store, filename, record)
    path = store_path(store, "decisions", filename)
    haskey(record,"effect_question_storage") && error("A decision writer needs logical question lists")
    saved, question_lists=pack_effect_question_lists(store,pack_query_branches(pack_ranking_attempts(record)))
    declarations = get(record, "effect_declarations", nothing)
    if !isnothing(declarations) && length(declarations) > EFFECT_DECLARATIONS_CHUNK_ROWS
        plans=Dict{Tuple,Bool}()
        chunks = map(Iterators.partition(declarations, EFFECT_DECLARATIONS_CHUNK_ROWS)) do rows
            data=encode_declarations(rows,plans)
            chunk=(sha256=write_blob(store,data.payload),bytes=data.bytes,count=length(rows))
            hasproperty(data,:layout) ? merge(chunk,(;data.layout)) : chunk
        end
        codec=any(c->hasproperty(c,:layout),chunks) ? DECLARATION_COLUMN_CODEC : EFFECT_DECLARATIONS_CODEC
        saved=copy(saved)
        delete!(saved, "effect_declarations")
        saved["effect_declarations_storage"] = (;codec, count=length(declarations), chunks)
    end
    return isnothing(question_lists) ? write_json_atomically(DecisionJSON.writer(saved),path,saved,true) :
        write_effect_question_decision(path,saved,question_lists)
end

function effect_declarations_storage(record)
    haskey(record, "effect_declarations_storage") || return nothing
    storage = record["effect_declarations_storage"]
    positive_integer(x) = x isa Integer && !(x isa Bool) && x > 0
    !haskey(record, "effect_declarations") && storage isa AbstractDict &&
        get(storage, "codec", nothing) in (EFFECT_DECLARATIONS_CODEC,DECLARATION_COLUMN_CODEC) &&
        positive_integer(get(storage, "count", nothing)) || error("Invalid effect declaration storage")
    chunks = get(storage, "chunks", nothing)
    chunks isa AbstractVector && !isempty(chunks) &&
        all(c -> c isa AbstractDict && positive_integer(get(c, "count", nothing)) &&
                 positive_integer(get(c, "bytes", nothing)) && haskey(c, "sha256"), chunks) &&
        sum(c["count"] for c in chunks) == storage["count"] || error("Invalid effect declaration chunk inventory")
    indexed=filter(c->haskey(c,"layout"),chunks)
    (storage["codec"]==DECLARATION_COLUMN_CODEC)==!isempty(indexed) &&
        all(c->c["layout"]==DECLARATION_COLUMNS && 1<c["count"]<=EFFECT_DECLARATIONS_CHUNK_ROWS,indexed) ||
        error("Inconsistent effect declaration layout")
    return storage
end

function check_decision_blobs(store, record)
    verified=Set{String}()
    resolve_effect_question_lists(record) do value,digest,count
        if digest ∉ verified
            path=blob_path(store,digest)
            checked_effect_question_list_size(filesize(path),count)
            content_hash_file(path)==digest || error("Effect question list blob digest mismatch")
            push!(verified,digest)
        end
        return value
    end
    storage = effect_declarations_storage(record)
    isnothing(storage) && return
    for chunk in storage["chunks"]
        digest = chunk["sha256"]
        content_hash_file(blob_path(store, digest)) == digest || error("Effect declaration blob digest mismatch")
    end
end

function expand_public_decision!(store, record)
    decoded=Dict{String,Vector{String}}()
    expanded=resolve_effect_question_lists(expand_query_branches(expand_ranking_attempts(record))) do _,digest,count
        values=get!(decoded,digest) do
            bytes=read_blob(store,digest)
            checked_effect_question_list_size(length(bytes),count)
            [bytes2hex(@view(bytes[i:i+31])) for i in 1:32:length(bytes)]
        end
        return copy(values)
    end
    expanded===record || merge!(record,expanded)
    delete!(record,"query_branch_storage")
    delete!(record,"effect_question_storage")
    return expand_effect_declarations!(store,record)
end

function expand_effect_declarations!(store,record)
    storage = effect_declarations_storage(record)
    isnothing(storage) && return record
    declarations = Any[]
    sizehint!(declarations, storage["count"])
    for chunk in storage["chunks"]
        bytes = transcode(CodecZlib.ZlibDecompressor, read_blob(store, chunk["sha256"]))
        append!(declarations,decode_declarations(bytes,chunk))
    end
    delete!(record, "effect_declarations_storage")
    record["effect_declarations"] = declarations
    return record
end

# A verdict stores only what was learned after dispatch. Its input columns
# belong to the sealed, ordered declarations. Never mix rows across actions.
const SEALED_VERDICT_FORMAT="sealed-effect-verdicts/v1"
const PRIOR_VERDICT_FORMAT="sealed-effect-verdicts/v2"
const VERDICT_INPUTS=(:definition,:channel,:context,:qualification,:query_ref,:definition_version,:semantic_digest)
const VERDICT_OUTPUTS=(:actual,:raw_value,:raw_effect,:observable,:observation_reason,:applicability,:agreement,
    :status,:independent,:joint_status,:phase,:window,:event)

const VERDICT_WITH_PRIOR=(VERDICT_OUTPUTS...,:prior_evidence)
const VERDICT_WITH_READING=(VERDICT_WITH_PRIOR...,:typed_observation)
const READING_FIELDS=(:interface,:operand,:value,:model,:port,:query,:status)

function verdict_slot!(positions,templates,c)
    # A qualification may explicitly record no prior evidence. That differs
    # from a query which never asked for it. Other extra columns still fall
    # back to the full representation.
    result=if keys(c)==(VERDICT_INPUTS...,VERDICT_OUTPUTS...)
        NamedTuple{VERDICT_OUTPUTS}(c)
    elseif keys(c) in ((VERDICT_INPUTS...,VERDICT_WITH_PRIOR...),(VERDICT_INPUTS...,VERDICT_WITH_READING...))
        prior=c.prior_evidence
        isnothing(prior) || (prior isa NamedTuple{(:status,:event)} &&
            prior.status isa Union{Symbol,AbstractString} && prior.event isa AbstractString) || return 0
        if hasproperty(c,:typed_observation)
            reading=c.typed_observation
            reading isa NamedTuple{READING_FIELDS} && reading.query==c.query_ref &&
                reading.status==c.status && isequal(reading.value,c.actual) || return 0
            NamedTuple{VERDICT_WITH_READING}(c)
        else
            NamedTuple{VERDICT_WITH_PRIOR}(c)
        end
    else
        return 0
    end
    # Distinct typed verdicts (e.g. true and 1) must not alias in a Julia Dict.
    return get!(positions,(typeof(result),result)) do
        push!(templates,result)
        length(templates)
    end
end

function pack_effect_verdicts(checks,view)
    view isa NamedTuple && get(view,:format,nothing)=="sealed-effect-coverage/v1" || return checks
    view.count==length(checks)>EFFECT_DECLARATIONS_CHUNK_ROWS || return checks
    positions=Dict{Tuple,Int}()
    templates=NamedTuple[]
    slots=Vector{Int}(undef,length(checks))
    order=SHA.SHA256_CTX()
    for (i,c) in pairs(checks)
        slot=verdict_slot!(positions,templates,c)
        # An unprofitable layout falls back to the complete original rows.
        (slot==0 || 2length(templates)>length(checks)) && return checks
        ncodeunits(c.query_ref)==64 || return checks
        SHA.update!(order,codeunits(c.query_ref))
        slots[i]=slot
    end
    format=any(t->hasproperty(t,:prior_evidence),templates) ? PRIOR_VERDICT_FORMAT : SEALED_VERDICT_FORMAT
    return (;format,view.decision_sha256,view.count,
        query_sha256=bytes2hex(SHA.digest!(order)),output_sha256=response_digest((;templates,slots)),templates,slots)
end

function checked_verdict_table(check)
    table=check["effect_query_checks"]
    view=check["coverage"]["queries"]
    n=table["count"]
    n isa Int && n>EFFECT_DECLARATIONS_CHUNK_ROWS && table["slots"] isa AbstractVector &&
        table["templates"] isa AbstractVector && length(table["slots"])==n &&
        table["format"] in (SEALED_VERDICT_FORMAT,PRIOR_VERDICT_FORMAT) && length(table)==7 &&
        view==Dict("format"=>"sealed-effect-coverage/v1","decision_sha256"=>table["decision_sha256"],"count"=>n) ||
        error("Invalid sealed verdict metadata")
    seen=0
    for i in table["slots"]
        i isa Int && 1<=i<=seen+1 || error("Invalid ordered verdict slot")
        seen=max(seen,i)
    end
    seen==length(table["templates"]) && 2seen<=n || error("Unreferenced verdict template")
    fields=Set(string.(VERDICT_OUTPUTS))
    extended=Set(string.(VERDICT_WITH_PRIOR))
    measured=Set(string.(VERDICT_WITH_READING))
    signature=Set(string.(READING_FIELDS))
    has_prior=false
    for row in table["templates"]
        row isa AbstractDict || error("Invalid verdict template")
        if haskey(row,"prior_evidence")
            has_prior=true
            prior=row["prior_evidence"]
            isnothing(prior) || (prior isa AbstractDict && keys(prior)==Set(("event","status")) &&
                prior["status"] isa String && prior["event"] isa String) || error("Invalid prior verdict evidence")
            if haskey(row,"typed_observation")
                reading=row["typed_observation"]
                keys(row)==measured && reading isa AbstractDict && keys(reading)==signature &&
                    reading["query"] isa String && reading["status"]==row["status"] &&
                    isequal(reading["value"],row["actual"]) || error("Invalid typed verdict observation")
            else
                keys(row)==extended || error("Changed prior verdict output columns")
            end
        else
            keys(row)==fields || error("Changed verdict output columns")
        end
        row["event"]==check["event_ref"] || error("Changed verdict event")
    end
    has_prior==(table["format"]==PRIOR_VERDICT_FORMAT) || error("Wrong prior verdict format")
    compute_digest(Dict(k=>table[k] for k in ("templates","slots")))==table["output_sha256"] ||
        error("Changed sealed verdict assignment")
    return table
end

function expand_effect_verdicts!(check,claims,decision_sha256)
    get(check,"effect_query_checks",nothing) isa AbstractDict || return expand_revision_terms!(check)
    table=checked_verdict_table(check)
    table["decision_sha256"]==decision_sha256 && length(claims)==table["count"] ||
        error("Wrong sealed decision for effect verdicts")
    order=SHA.SHA256_CTX()
    restored=Vector{Dict{String,Any}}(undef,length(claims))
    fields=string.(VERDICT_INPUTS)
    refs=Set{String}()
    for (i,q) in pairs(claims)
        ref=q["query_ref"]
        ncodeunits(ref)==64 || error("Invalid verdict query")
        push!(refs,ref)
        SHA.update!(order,codeunits(ref))
        row=Dict{String,Any}(k=>q[k] for k in fields)
        merge!(row,table["templates"][table["slots"][i]])
        haskey(row,"typed_observation") && row["typed_observation"]["query"]!=ref &&
            error("Typed observation belongs to another query")
        for key in ("actual","raw_value","prior_evidence","typed_observation")
            get(row,key,nothing) isa Union{AbstractArray,AbstractDict} && (row[key]=deepcopy(row[key]))
        end
        restored[i]=row
    end
    length(refs)==length(claims) && bytes2hex(SHA.digest!(order))==table["query_sha256"] ||
        error("Changed order of sealed effect verdicts")
    expand_revision_terms!(check)
    check["effect_query_checks"]=restored
    return check
end

function expand_stored_verdicts!(store,filename,check,claims)
    get(check,"effect_query_checks",nothing) isa AbstractDict || return expand_revision_terms!(check)
    digest=content_hash_file(store_path(store,"decisions",filename))
    return expand_effect_verdicts!(check,claims,digest)
end

function read_public_decision(store, filename)
    return expand_public_decision!(store, read_json(store_path(store, "decisions", filename)))
end

function records(store, folder)
    directory = store_path(store, folder)
    isdir(directory) || return Dict{String,Any}[]
    field = folder == "events" ? "event_id" : "command_id"
    return map(filter(name -> endswith(name, ".json"), readdir(directory))) do name
        data = read_json(joinpath(directory, name))
        get(data, field, "") * ".json" == name || error("Mismatched record identity")
        data
    end
end

function save_command(store, command)
    atomic_json(store_path(store, "commands", command["command_id"] * ".json"), command)
end

function commit_event(store, event)
    path = store_path(store, "events", event["event_id"] * ".json")
    if isfile(path)
        read_json(path) == event || error("Conflicting event identity")
    else
        atomic_json(path, event)
    end
    return event
end

# Bind operation evidence to the active original recorder. Spawned reduction
# tasks inherit the same store and a synchronized bounded capture budget.
mutable struct OperationReceipts
    recorder
    lock::ReentrantLock
    counts::Dict{Tuple{String,String},Int}
    seen::Set{String}
end
const OPERATION_RECEIPTS = Base.ScopedValues.ScopedValue{Union{Nothing,OperationReceipts}}(nothing)
const OPERATION_RECEIPT_SAMPLE_LIMIT = 6

operation_sample_name(operation,scope) = isnothing(scope) ? operation : string(operation,"/",scope)

function record_operation!(contents,family,operation,work;limit=OPERATION_RECEIPT_SAMPLE_LIMIT,identified=false,
                           reference=nothing,sample_scope=nothing,required=false)
    capture = OPERATION_RECEIPTS[]
    isnothing(capture) && return
    lock(capture.lock) do
        sample = operation_sample_name(operation,sample_scope)
        key = (family,sample)
        count = get(capture.counts,key,0)
        !required && !identified && count>limit && return
        cutoff = capture.recorder.before_ref
        isnothing(cutoff) && return
        directory = store_path(capture.recorder.store,"learning","operations")
        if required
            # Keep the complete content-addressed operation, even for large
            # operands. Never grow the process-wide diagnostic identity set
            # with every prediction. The file path provides deduplication.
            isnothing(reference) && error("A required operation needs a consuming reference")
            raw=JSON.json(Vector{UInt8},(;family,operation,cutoff,body=contents()))
            ref=content_hash(raw)
            path=joinpath(directory,ref * ".json")
            if isfile(path)
                content_hash_file(path)==ref || error("Stored operation lost its content address")
            else
                atomic_write(path,raw)
            end
            reference[]=ref
            return
        end
        if !identified && count==limit
            capture.counts[key]=count+1
            skipped=joinpath(directory,content_hash(family * "/" * sample) * "-sampled.json")
            row=(;family,operation,cutoff,status="sample_limit",limit)
            isfile(skipped) || atomic_json(skipped,isnothing(sample_scope) ? row : merge(row,(;sample_scope)))
            return
        end
        units = work isa Function ? work() : work
        if units>4096
            # A dropped capture conveys no finite result. A later smaller call
            # in this operation class is still eligible for inspection.
            omitted=family * "/" * sample * ":size"
            if omitted ∉ capture.seen
                skipped = joinpath(directory,content_hash(omitted) * "-omitted.json")
                row=(;family,operation,cutoff,status="omitted_size",work=units)
                isfile(skipped) || atomic_json(skipped,isnothing(sample_scope) ? row : merge(row,(;sample_scope)))
                push!(capture.seen,omitted)
            end
            return
        end
        body = contents()
        identity = content_hash(JSON.json((;family,operation,body)))
        repeated=identity in capture.seen
        repeated && isnothing(reference) && return
        raw = JSON.json((;family,operation,cutoff,body))
        ref=content_hash(raw)
        path = joinpath(directory,ref * ".json")
        if repeated
            isfile(path) && (reference[]=ref)
            return
        end
        isfile(path) || atomic_write(path,raw)
        isnothing(reference) || (reference[]=ref)
        push!(capture.seen,identity)
        identified || (capture.counts[key] = count+1)
    end
    return
end
