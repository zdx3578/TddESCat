# Replay only archived public input scopes. The checks and decisions remain
# untouched. JSON input has no shared object identities, so this benchmark
# measures the conservative case, including re-keying independent copies.
using TddESCat
using JSON

function query_scopes(batch)
    rows=NamedTuple[]
    for a in batch["attempts"], b in a["bindings"], r in b["rejections"]
        e=r["evidence"]
        isnothing(e) && continue
        for f in e["effects"]
            haskey(f,"contract") || continue
            push!(rows,(; (Symbol(k)=>v for (k,v) in f["contract"])...))
        end
    end
    return rows
end

function query_packet(rows,share)
    T=TddESCat
    library=share ? T.query_role_library() : nothing
    scopes=[T.query_scope!(library,row) for row in rows]
    packet=share ? (;scopes,role_library=T.frozen_query_roles(library)) : (;scopes)
    # The live batch hashes the small references in each rejection. Charge
    # the dictionary validation too, even though only the verifier needs it.
    return (;id=T.response_digest(packet),raw=JSON.json(packet))
end

function audit_query_roles(public,out)
    T=TddESCat
    ispath(out) && error("Use a fresh file")
    open(out,"w") do io
        for file in sort!(readdir(joinpath(public,"decisions");join=true))
            record=T.parse_json(read(file,String))
            haskey(record,"query_batch") || continue
            batch=record["query_batch"]
            haskey(batch,"role_library") && error("Need a legacy query batch")
            rows=query_scopes(batch)
            isempty(rows) && continue
            for share in (false,true)
                query_packet(rows,share)
            end
            before=@timed query_packet(rows,false)
            after=@timed query_packet(rows,true)
            command=basename(file)
            cost(w)=(;allocated=w.bytes,seconds=w.time,bytes=ncodeunits(w.value.raw))
            println(io,JSON.json((;command,source=before.value.id,packet=T.parse_json(after.value.raw),id=after.value.id)))
            println(JSON.json((;command,scopes=length(rows),before=cost(before),after=cost(after))))
        end
    end
end

audit_query_roles(ARGS...)
