# Isolate exactly one producer call per distinct, ordered source set. This
# does not simulate the original reference multiplicity or issue commands.
using TddESCat
const T=TddESCat

function assess(rows,groups,event,policy,history)
    pricing=policy==:priced ? T.origin_context(history,groups[event];version=parse(Int,get(ENV,"TDDE_PRICE_VERSION","2"))) : nothing
    service=T.receipt_sources(groups,event;routing=policy!=:direct,pricing)
    for sources in rows
        T.consume_source_declaration!(service,sources)
    end
    return T.source_independence_record(service)
end

function reprice(archive,out,replica)
    history=T.origin_price_history()
    groups=Dict{String,Union{String,Nothing}}()
    last=""
    seen=0
    for path in sort(readdir(joinpath(archive,"checks");join=true))
        endswith(path,".json") || continue
        raw=read(path)
        check=T.parse_json(String(copy(raw)))
        haskey(check,"source_independence") || continue
        previous=check["source_independence"]
        event=previous["event"]
        event==check["event_ref"] && !haskey(groups,event) && path>last || error("Repeated source request")
        groups[event]=previous["group"]
        last=path
        rows=[String.(p["reads"]) for p in previous["proofs"]]
        expected=previous["proofs"]
        order=(:priced,:legacy,:direct)
        reports=Dict{String,NamedTuple}()
        record=nothing
        seen+=1
        for i in 1:3
            policy=order[mod1(i+seen+replica,3)]
            trial=@timed assess(rows,groups,event,policy,history)
            T.parse_json(T.JSON.json(trial.value.proofs))==expected || error("Changed source proof on $event")
            reports[string(policy)]=(;ns=round(Int,trial.time*1e9),allocated=trial.bytes,
                gc_ns=round(Int,trial.gctime*1e9),compile_ns=round(Int,trial.compile_time*1e9))
            policy==:priced && (record=trial.value)
        end
        if !isnothing(out)
            println(out,T.JSON.json((;archive,check=basename(path),digest=T.content_hash(raw),replica,record,reports)))
        end
    end
    seen>0 || error("No source observations")
    return seen
end

function main(out,paths)
    ispath(out) && error("Output exists")
    open(out,"w") do stream
        for path in paths
            reprice(path,nothing,0)
            for replica in 1:3
                n=reprice(path,stream,replica)
                println("Sealed ",n," source services for ",path," comparison ",replica)
                flush(stream)
            end
        end
    end
end
main(first(ARGS),ARGS[2:end])
