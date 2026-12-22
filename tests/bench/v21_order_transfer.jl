# One fold per target family. Identical public prefixes are deduplicated
# by the training library before fitting any projections.
include("v21_order_prefix.jl")

function order_sources(paths,limit)
    sources=Dict{String,Vector{NamedTuple}}()
    for path in paths
        rows=NamedTuple[]
        result=visit_order_prefix(path,limit;receive=(_,rs)->append!(rows,rs))
        append!(get!(Vector{NamedTuple},sources,result.game),rows)
    end
    return sources
end

function transfer_fold(path,limit,training,io)
    target=pinned_source(path)
    library=T.order_transfer_library(target,training)
    function emit(row)
        println(io,T.JSON.json(row))
        flush(io)
    end
    function propose(request)
        frozen=T.propose_order_transfer(library,request)
        emit((;kind="forecast",frozen))
        return frozen
    end
    function receive(frozen,rows)
        outcomes=T.review_order_transfer!(library,frozen,rows)
        emit((;kind="settlement",frozen.root,outcomes))
    end
    result=visit_order_prefix(path,limit;propose,receive)
    return (;result...,templates=length(library.plans),withdrawals=length(library.revoked))
end

function all_transfers(file,limit,paths)
    !ispath(file) && length(paths)>1 || error("Expected new FILE LIMIT PUBLIC_DIR...")
    sources=order_sources(paths,limit)
    open(file,"w") do io
        for path in paths
            target=T.order_game(pinned_source(path))
            training=Iterators.flatten(rs for (g,rs) in sources if T.order_game(g)!=target)
            run=@timed transfer_fold(path,limit,training,io)
            println(T.JSON.json((;run.value...,run.bytes,run.time,run.gctime)))
            flush(stdout)
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && all_transfers(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
