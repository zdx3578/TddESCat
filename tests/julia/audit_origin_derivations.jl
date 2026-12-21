# Replay only distinct source proofs of already verified public receipts.
# No declarations, eligibility readers or world effects are manufactured.
using TddESCat
const T=TddESCat

function run_proofs(groups,event,readers,routing)
    service=T.receipt_sources(groups,event;routing)
    for refs in readers
        T.consume_source_declaration!(service,refs)
    end
    return T.source_independence_record(service)
end

function compare(rows,output)
    ispath(output) && error("Output already exists")
    groups=Dict{String,Union{String,Nothing}}()
    out=NamedTuple[]
    for row in rows
        event=row["event"]
        row["first"] && empty!(groups)
        groups[event]=row["group"]
        readers=Vector{String}[String[p["reads"]...] for p in row["proofs"]]
        # Preserve cold calls. Keep a second rotation with both paths warm.
        prices=NamedTuple[]
        for routed in (false,true,true,false)
            t=@timed run_proofs(groups,event,readers,routed)
            record=t.value
            T.response_digest(record.proofs)==T.response_digest(row["proofs"]) || error("Changed witness")
            push!(prices,(;routed,ns=T.compression_ns(t),allocated=t.bytes,compile_ns=round(Int,t.compile_time*1e9)))
            routed && length(prices)==3 && push!(out,(;record,prices))
        end
    end
    return T.atomic_json(output,out)
end
length(ARGS)==2 || error("Expected a frozen source proof list and a fresh output file")
compare(T.read_json(ARGS[1]),ARGS[2])
