# Research only. Keep the complete original public order and request before
# opening the corresponding response. Nothing is injected into arbitration.
include("v21_order_prefix.jl")

function paid_order_group(public,rows)
    row=first(rows)
    event=T.read_json(joinpath(public,"events",row.event*".json"))
    file=joinpath(public,"checks",event["command_ref"]*".json")
    isfile(file) || return nothing
    check=T.read_json(file)
    check["event_ref"]==row.event || error("Detached confirmation")
    coverage=get(check,"coverage",nothing)
    isnothing(coverage) && return nothing
    coverage["before"]==row.before && coverage["action"]==row.action || error("Changed source command")
    return get(coverage,"confirmation_group",nothing)
end

function prior_orders(public,limit)
    rows=NamedTuple[]
    function receive(_,rs)
        group=paid_order_group(public,rs)
        append!(rows,[merge(r,(;group)) for r in rs])
    end
    summary=visit_order_prefix(public,limit;receive)
    return (;summary.game,rows)
end

function measured_order_fold(io,public,limit,sources)
    game=pinned_source(public)
    external=Iterators.flatten(s.rows for s in sources if T.order_game(s.game)!=T.order_game(game))
    price(t)=(elapsed_ns=T.compression_ns(t),allocated=t.bytes)
    build=@timed T.order_study(game,external)
    study=build.value
    function emit(row)
        println(io,T.JSON.json(row))
        flush(io)
    end
    emit((;kind=:library,study.manifest,price=price(build)))
    n=0
    function propose(request)
        n+=1
        offer=@timed T.propose_order_study(study,request,n)
        emit((;kind=:before,trial=offer.value,price=price(offer)))
        return offer.value
    end
    function receive(trial,rows)
        group=paid_order_group(public,rows)
        result=@timed T.review_order_study!(study,trial,rows,group)
        emit((;kind=:after,settlement=result.value,price=price(result)))
    end
    summary=visit_order_prefix(public,limit;propose,receive)
    isempty(study.pending) && isempty(study.library.pending) && length(study.payments)==n ||
        error("Detached or repeated proposal")
    println(T.JSON.json((;summary...,study.manifest.missing,uses=length(study.book.index.owners))))
    flush(stdout)
end

function measured_order_study(file,limit,paths)
    !ispath(file) && length(paths)>1 || error("Expected a new output and separate public inputs")
    allunique(T.order_game.(pinned_source.(paths))) || error("Repeated target family")
    training=@timed [prior_orders(p,limit) for p in paths]
    open(file,"w") do io
        println(io,T.JSON.json((;kind=:training,version=2,limit,inputs=length(paths),
            elapsed_ns=T.compression_ns(training),allocated=training.bytes)))
        for path in paths
            measured_order_fold(io,path,limit,training.value)
        end
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && measured_order_study(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
