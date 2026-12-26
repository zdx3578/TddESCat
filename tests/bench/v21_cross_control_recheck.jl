# For every positive target query, rebuild the library from only the
# requested keys, physically removing every stream of that target family.
# Stop immediately inside the issue callback, before its reply is read.
include("v21_cross_control_projection.jl")

struct EndOfRequest <: Exception end

function cut_at(body)
    try
        body()
    catch error
        error isa EndOfRequest || rethrow()
        return
    end
    error("target issue never reached")
end

function read_gzip(visit,path)
    open(path) do raw
        io=T.CodecZlib.GzipDecompressorStream(raw)
        try
            for line in eachline(io)
                visit(T.JSON.parse(line))
            end
        finally
            close(io)
        end
    end
end

function only_request(path,record)
    step=record["step"]
    keys=Set(r["key"] for r in record["results"] if !isnothing(get(r,"expected",nothing)))
    requested=Set{RoleKey}()
    function ask(current)
        current.step==step || return
        current.info["game"]==record["game"] && current.info["stream"]==record["stream"] ||
            error("wrong target stream")
        scene=T.rebind_scene(current.frame)
        for query in current.issue["queries"]
            for (i,_) in unresolved_roles(scene,query)
                key=key_for(scene.roles[i],query["command"])
                role_id(key) in keys && push!(requested,key)
            end
        end
        throw(EndOfRequest())
    end
    cut_at() do
        stream_visit(ask,(_,_,_)->nothing,path)
    end
    Set(role_id.(collect(requested)))==keys || error("unknown binding")
    return requested
end

function roots_and_sites(records)
    # Multiple streams may contain the same public root. The training
    # direction may change which stream names the identical measurement.
    return sort([(r["root"],Tuple(r["site"]),r["value"]) for r in records])
end

function verify_issued(target,pool,record,requested,evidence)
    step,game=record["step"],record["game"]
    keys=Set(role_id.(collect(requested)))
    seen=Set{String}()
    stats=Cost()
    function emit(row)
        row.step==step || return
        row.game==game && row.floor==record["floor"] && row.stream==record["stream"] ||
            error("changed target prefix")
        actual=[T.JSON.parse(T.JSON.json(x)) for x in row.results if x.key in keys]
        expected=[x for x in record["results"] if x["key"] in keys]
        actual==expected || error("different per-role forecast after withholding suffix")
        all(x->parse(Int,x)<step,(s for r in actual for s in get(r,"reads",[]))) ||
            error("future mechanism measurement")
        throw(EndOfRequest())
    end
    function register(row)
        row.key in keys || return
        (row.key ∉ seen && row.game==game) || error("library coverage")
        push!(seen,row.key)
        source=evidence[(game,row.key)]
        current=T.JSON.parse(T.JSON.json(row))
        for field in ("kind","status","selected")
            source[field]==current[field] || error("projection plan changed")
        end
        roots_and_sites(current["rows"])==roots_and_sites(source["rows"]) ||
            error("source roles changed")
    end
    cut_at() do
        apply_projection(target,pool,emit,register,stats)
    end
    seen==keys || error("incomplete source coverage")
end

function run_recheck(root,prior,output)
    digest(path)=bytes2hex(sha256(read(path)))
    original=T.JSON.parsefile(joinpath(prior,"projection.json"))
    database=joinpath(root,"inputs.json")
    digest(database)==original["inputs"] || error("stream manifest changed")
    digest(joinpath(@__DIR__,"v21_cross_control_projection.jl"))==original["source"] ||
        error("projection source changed")
    db=T.JSON.parsefile(database)
    files=[joinpath(root,string(i)*".jsonl.gz") for i in 1:length(db["files"])]
    all(f->digest(f)==db["files"][basename(f)],files) || error("source stream changed")
    for (i,f) in enumerate(files)
        open(f) do raw
            stream=T.CodecZlib.GzipDecompressorStream(raw)
            header=T.JSON.parse(readline(stream))
            close(stream)
            header["game"]==db["names"][string(i)] && header["stream"]==i ||
                error("mislabelled source family")
        end
    end
    forecasts=joinpath(prior,"projection.jsonl.gz")
    catalog=joinpath(prior,"evidence.jsonl.gz")
    needed=Set{Tuple{String,String}}()
    groups=Dict{Tuple{String,Tuple},Vector{Any}}()
    read_gzip(forecasts) do row
        requested=[x for x in row["results"] if !isnothing(get(x,"expected",nothing))]
        isempty(requested) && return
        game=String(row["game"])
        keys=sort!(unique([x["key"] for x in requested]))
        union!(needed,[(game,k) for k in keys])
        push!(get!(Vector{Any},groups,(game,Tuple(keys))),row)
    end
    evidence=Dict{Tuple{String,String},Any}()
    read_gzip(catalog) do row
        index=(row["game"],row["key"])
        index in needed || return
        haskey(evidence,index) && error("duplicate prior evidence")
        evidence[index]=row
    end
    records=NamedTuple[]
    stats=Cost()
    for ((game,keys),batch) in sort!(collect(groups);by=first)
        family=T.order_game(game)
        sources=[f for (i,f) in enumerate(files) if T.order_game(db["names"][string(i)])!=family]
        isempty(sources) && error("empty source fold")
        started=0
        pool=nothing
        for row in batch
            file=files[row["stream"]]
            request=only_request(file,row)
            if isnothing(pool)
                pool=teach(reverse(sources),Dict{RoleKey,Set{String}}(k=>Set([family]) for k in request),stats)
                started=length(sources)
            end
            all(k->haskey(pool.rows,k),request) || error("incomplete family holdout")
            verify_issued(file,pool,row,request,evidence)
            positive=[x for x in row["results"] if !isnothing(get(x,"expected",nothing))]
            push!(records,(;game,stream=row["stream"],step=row["step"],keys,
                roles=length(positive),pixels=sum(length(x["pixels"]) for x in positive),
                excluded=length(files)-started,allowed=started,
                votes=digest_json(positive)))
        end
    end
    length(records)==length(unique([(r.stream,r.step) for r in records])) || error("duplicate prefix")
    summary=(;inputs=digest(database),forecasts=digest(forecasts),catalog=digest(catalog),
        source=digest(@__FILE__),reversed=true,folds=length(groups),verified=length(records),
        roles=sum(r.roles for r in records;init=0),pixels=sum(r.pixels for r in records;init=0),records)
    !ispath(output) || error("existing verification")
    open(output,"w") do io
        println(io,T.JSON.json(summary))
    end
    println(T.JSON.json(summary))
end
digest_json(x)=bytes2hex(sha256(T.JSON.json(x)))
abspath(PROGRAM_FILE)==(@__FILE__) && run_recheck(ARGS...)
