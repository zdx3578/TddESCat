# Read only a settled command from a verified public capture.
# Usage: v22_scalar_storage.jl PUBLIC_DIRECTORY COMMAND_NUMBER
include(abspath("tests/bench/v21_program_rankings.jl"))
const pub=ARGS[1]
const store=T.RunStore(pub)
function checkpoint(i)
    journal=joinpath(pub,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(i,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,name))["manifest"]
    m=T.parse_json(String(T.read_blob(store,digest)))
    g=m["graph"]
    @show i digest g["nodes"] g["page_size"]
    flush(stdout)
    epoch=T.CognitiveEpoch(;page_nodes=g["page_size"])
    graph=@time T.unpack_epoch_graph(store,g;epoch)
    GC.gc(true)
    @show Sys.maxrss() Base.gc_live_bytes() length(epoch.live) length(epoch.objects) length(epoch.free) keys(graph)
    flush(stdout)
    # Compare the entire set of active ordered queues and tables with the
    # raw checkpoint pages. Never ask the solver to recreate a decision.
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    work=claims=queues=tables=bytes=flat=0
    digest_ctx=SHA.SHA2_256_CTX()
    for (i,page) in enumerate(g["pages"])
        rows=T.read_cognitive_page(store,page;blocks)
        for j in eachindex(rows)
            slot=(i-1)*g["page_size"]+j
            slot in epoch.live || continue
            entry=epoch.nodes[slot]
            if entry[1]=="scalar_work"
                queues+=1
                work+=length(entry[2])
                flat+=sizeof(entry[2])
            elseif entry[1]=="scalar_claims"
                tables+=1
                claims+=length(entry[5])
                flat+=sizeof(entry[5])
            else
                continue
            end
            original=T.JSON.json(Vector{UInt8},rows[j])
            current=T.JSON.json(Vector{UInt8},entry)
            @assert original==current
            bytes+=length(current)
            SHA.update!(digest_ctx,current)
        end
        empty!(blocks)
    end
    key=bytes2hex(SHA.digest!(digest_ctx))
    println("equality ",(;queues,tables,work,claims,bytes,key,flat))
    flush(stdout)
    # Assign the old decoded wire image OR the inline image, never
    # keep both alive during a timed collection. Preserve the live roots.
    for (j,inline) in enumerate((true,false,false,true,true,false,false,true))
        modehash=SHA.SHA2_256_CTX()
        for slot in sort!(collect(epoch.live))
            entry=epoch.nodes[slot]
            if entry[1]=="scalar_work"
                if !inline && eltype(entry[2])==T.ScalarWirePair
                    entry[2]=T.parse_json(T.JSON.json(entry[2]))
                elseif inline && eltype(entry[2])!=T.ScalarWirePair
                    entry[2]=T.ScalarWirePair[(T.ScalarWireRef(row[1][2]),T.ScalarWireRef(row[2][2])) for row in entry[2]]
                end
            elseif entry[1]=="scalar_claims"
                if !inline && eltype(entry[5])==NTuple{3,Int}
                    entry[5]=T.parse_json(T.JSON.json(entry[5]))
                elseif inline && eltype(entry[5])!=NTuple{3,Int}
                    entry[5]=NTuple{3,Int}[Tuple(row) for row in entry[5]]
                end
            else
                continue
            end
            SHA.update!(modehash,T.JSON.json(Vector{UInt8},entry))
        end
        @assert bytes2hex(SHA.digest!(modehash))==key
        GC.gc(true)
        gc=@timed GC.gc(true)
        println("collect ",(;j,inline,gc.time,gc.gctime,live=Base.gc_live_bytes()))
        flush(stdout)
    end
    println("total ",Sys.maxrss()," counts ",length(epoch.live)," ",length(graph))
end
using SHA
checkpoint(parse(Int,ARGS[2]))
