# julia --project=julia/TddESCat -O1 tests/bench/v22_decision_json.jl PUBLIC [both|direct|shared] [LIMIT]
# Read only a sealed solver's public dispatch journal and public decisions.
# The two writers must each match the original bytes, including storage order.
using TddESCat
const T=TddESCat

function capture(store,digest)
    m=T.parse_json(String(T.read_blob(store,digest)))
    m["changes"]["phase"]=="dispatch" || error("Wrong journal phase")
    event=T.experiment_event(store,m["event"])
    event["event_id"]==m["event"] && event["sequence"]==m["sequence"] &&
        event["response_blob"]==m["response"] || error("Detached checkpoint")
    graph=m["graph"]
    nodes=Any[]
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    for (page_number,page) in enumerate(graph["pages"])
        append!(nodes,T.read_cognitive_page(store,page;blocks,page_number))
    end
    length(nodes)==graph["nodes"] || error("Truncated dispatch graph")
    field(ref,key)=T.prior_cognitive_field((;nodes),ref,key)
    ticket=field(field(graph["root"],"run"),"ticket")
    types=T.parse_json(String(T.read_blob(store,graph["types"])))
    root=field(ticket,"decision_record")
    logical=T.unpack_cognition(Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>root);store)
    id=logical["command_id"]
    occursin(r"^c[0-9]+$",id) || error("Invalid command")
    path=T.store_path(store,"decisions",id*".json")
    original=read(path)
    sha=field(ticket,"decision_sha256")
    sha==T.content_hash(original) || error("Dispatch does not bind the decision file")

    # Only the settlement projection has retained Julia types. Restore the
    # original public physical objects (including insertion order) elsewhere.
    # Repack queries before joining the projection; a logical branch is not
    # the reference stored in the signed byte stream.
    typed=T.pack_query_branches(T.pack_ranking_attempts(logical))
    fields=T.JSON.parse(String(copy(original)))
    packed=T.has_effect_question_storage(path)
    storage=packed ? pop!(fields,"effect_question_storage") : nothing
    record=packed ? fields : Dict{String,Any}(fields)
    restored=sort!(collect(intersect(keys(record),keys(typed))))
    for k in restored
        record[k]=typed[k]
    end
    println(T.JSON.json((;kind="input",id,sha,digest,packed,restored,fields=length(record),
        checkpoint_only=sort!(collect(setdiff(keys(typed),keys(record)))))))
    flush(stdout)
    (;id,sha,record,original,storage)
end

function write_direct(path,record,storage)
    isnothing(storage) && return T.atomic_json(path,record;digest=true)
    T.atomic_write(path) do io
        write(io,T.EFFECT_QUESTION_LIST_PREFIX)
        T.JSON.json(io,storage)
        for (key,value) in record
            write(io,UInt8(','))
            T.JSON.json(io,key)
            write(io,UInt8(':'))
            T.JSON.json(io,value)
        end
        write(io,"}\n")
        flush(io)
        seekstart(io)
        T.content_hash_io(io)
    end
end

function write_shared(path,record,storage)
    isnothing(storage) && return T.write_json_atomically(T.DecisionJSON.writer(record),path,record,true)
    T.write_effect_question_decision(path,record,storage)
end

function bench(store,arm,limit)
    arm in ("direct","shared","both") || error("Expected direct, shared or both")
    dir=T.store_path(store,"learning","cognitive-journal")
    files=sort!(filter(p->endswith(p,"-dispatch.json"),readdir(dir;join=true)))
    0<limit<=length(files) || error("No such dispatch prefix")
    rows=NamedTuple[capture(store,T.read_json(f)["manifest"]) for f in first(files,limit)]
    allunique(r.id for r in rows) || error("Dispatch issued more than once")
    mktempdir() do scratch
        path=joinpath(scratch,"test.json")
        for pass in 1:3
            GC.gc()
            for (i,row) in enumerate(rows)
                order=isodd(pass+i) ? ("direct","shared") : ("shared","direct")
                for kind in order
                    arm=="both" || kind==arm || continue
                    before=Int(Base.jit_total_bytes())
                    result=kind=="direct" ?
                        (@timed write_direct(path,row.record,row.storage)) :
                        (@timed write_shared(path,row.record,row.storage))
                    jit=Int(Base.jit_total_bytes())-before
                    result.value==row.sha && read(path)==row.original ||
                        error("Writer $kind failed byte identity for $(row.id)")
                    println(T.JSON.json((;kind,row.id,row.sha,pass,result.time,result.compile_time,
                        result.recompile_time,result.gctime,result.bytes,jit,peak=Sys.maxrss(),
                        size=length(row.original),packed=!isnothing(row.storage))))
                    flush(stdout)
                end
            end
        end
    end
end

store=T.RunStore(abspath(ARGS[1]))
count_dispatch()=count(endswith("-dispatch.json"),readdir(T.store_path(store,"learning","cognitive-journal")))
bench(store,get(ARGS,2,"both"),length(ARGS)>2 ? parse(Int,ARGS[3]) : count_dispatch())
