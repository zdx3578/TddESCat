# Feed verified declaration order into a fresh native origin service.
# Share identity by proof ordinal only for this replay. No actions are issued.
using TddESCat

const T=TddESCat
const N=T.NativeActionCategory

function probe(f)
    try
        return (false,f())
    catch e
        e isa ErrorException && occursin("withdraw",lowercase(e.msg)) && return (true,nothing)
        rethrow()
    end
end

function exercise(row,groups)
    event=row["event"]
    refs=[String[String(s) for s in p["reads"]] for p in row["proofs"]]
    book=T.compute_capabilities(;retained=true)
    service=T.receipt_sources(groups,event;routing=true,catalog=book)
    for (slot,n) in row["runs"], _ in 1:n
        T.consume_source_declaration!(service,refs[slot])
    end
    for (slot,n) in pairs(row["uses"]), _ in 1:n
        ok=T.outside_confirmation_sources(service,event,refs[slot])
        ok==(row["proofs"][slot]["status"]=="separate") || error("Wrong eligibility")
    end
    record=T.source_independence_record(service)
    for (field,value) in ((:proofs,record.proofs),(:runs,record.runs),(:uses,record.eligibility))
        T.parse_json(T.JSON.json(value))==row[string(field)] || error("Changed $field on $event")
    end
    T.withdraw_capability!(book,:reuse_verified_origins,1)
    uses=NamedTuple[]
    for (slot,reads) in pairs(refs)
        eligibility,outside=probe(()->T.outside_confirmation_sources(service,event,reads))
        key,_=probe(()->T.consume_source_declaration!(service,copy(reads)))
        identity,_=probe(()->T.consume_source_declaration!(service,reads))
        push!(uses,(;slot,eligibility,outside,key,identity))
    end
    T.withdraw_capability!(book,:read_confirmation_origins,1)
    base=isempty(refs) ? nothing : first(probe(()->T.outside_confirmation_sources(service,event,first(refs))))
    return (;game=row["game"],ordinal=row["ordinal"],evidence=row["evidence"],event,uses,base)
end

function replay(source,dest)
    groups=Dict{String,Union{String,Nothing}}()
    last_game=""
    for line in eachline(source)
        row=T.parse_json(line)
        if row["ordinal"]==1
            last_game=row["game"]
            empty!(groups)
        end
        row["game"]==last_game && length(groups)+1==row["ordinal"] || error("Crossed public prefix")
        groups[row["event"]]=row["group"]
        println(dest,T.JSON.json(exercise(row,groups)))
    end
end

N.with_backend(N.contract()) do
    length(ARGS)==2 && !ispath(last(ARGS)) || error("Expected input and a new withdrawal report")
    open(last(ARGS),"w") do dest
        replay(first(ARGS),dest)
    end
end
