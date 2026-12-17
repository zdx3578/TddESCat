# Compare actual flat key columns, independent of dictionary iteration
# order after a restart. Inputs are the original chronological SHA-256s.
using TddESCat
const T=TddESCat
function compare(from,ids,path)
    store=T.RunStore(path)
    indexes=Dict{Int,T.DigestColumnIndex}()
    totals=Dict{String,Int}()
    results=NamedTuple[]
    for r in ids
        slot,n=r["slot"],r["rows"]
        bytes=T.read_blob(from,r["digest"])
        @assert length(bytes)==64n
        pairs=[(bytes2hex(@view bytes[i:i+31]),bytes2hex(@view bytes[i+32:i+63])) for i=1:64:length(bytes)]
        @assert allunique(pairs)
        flat=T.RunStore(path*"-flat")
        function packed(shared)
            index=get(indexes,slot,nothing)
            if shared && T.current_digest_order(index,pairs)
                return index.owner
            end
            raw=Vector{UInt8}(undef,64n)
            for (i,(a,b)) in enumerate(pairs)
                @assert T.effect_question_digest(a) && T.effect_question_digest(b)
                hex2bytes!(view(raw,64i-63:64i-32),a)
                hex2bytes!(view(raw,64i-31:64i),b)
            end
            shared ? T.write_digest_columns!(indexes,slot,store,pairs,raw) : T.write_blob(flat,raw)
        end
        ordinary=@timed packed(false)
        encoded=@timed packed(true)
        raw=@timed T.read_blob(T.RunStore(path*"-flat"),ordinary.value)
        restored=@timed T.read_digest_column(store,encoded.value,n)
        @assert restored.value==raw.value==bytes
        for (k,v) in zip(("flat_write","shared_write","flat_read","shared_read"),(ordinary,encoded,raw,restored))
            totals[k*"_ns"]=get(totals,k*"_ns",0)+round(Int,v.time*1e9)
            totals[k*"_alloc"]=get(totals,k*"_alloc",0)+v.bytes
        end
        push!(results,(;owner=encoded.value,digest=r["digest"],n))
    end
    for (k,root) in (("shared",path),("flat",path*"-flat"))
        files=readdir(joinpath(root,"blobs");join=true)
        totals[k*"_bytes"]=sum(filesize,files)
        totals[k*"_files"]=length(files)
    end
    return (;totals,results)
end
function study(from,ids,target)
    cold=compare(from,ids,target*"-cold")
    warm=compare(from,ids,target*"-warm")
    @assert cold.results==warm.results
    println(T.JSON.json((;cold=cold.totals,warm=warm.totals)))
    write(target*".json",T.JSON.json((;cold=cold.totals,warm=warm.totals,columns=warm.results)))
end
study(T.RunStore(ARGS[1]),T.read_json(ARGS[2]),ARGS[3])
