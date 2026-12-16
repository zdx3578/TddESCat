# Read-only cost attribution. Only the already reachable scalar claim tables
# enter the measurement. No original decision, page or checkpoint is written.
using TddESCat
const T=TddESCat

function original_columns(public_dir,event)
    occursin(r"^e-[0-9a-f]+-c[0-9]+$",event) || error("Invalid event")
    store=T.RunStore(public_dir)
    id=T.read_json(T.store_path(store,"learning","cognitive-journal",event*"-source_semantics.json"))["manifest"]
    manifest=T.parse_json(String(T.read_blob(store,id)))
    manifest["event"]==event && manifest["changes"]["phase"]=="source_semantics" || error("Wrong source phase")
    epoch=T.CognitiveEpoch()
    T.unpack_epoch_graph(store,manifest["graph"];epoch)
    length(epoch.objects)==manifest["changes"]["reachable"] || error("Incomplete reachable graph")
    ordered=sort!([(slot,t) for (t,slot) in epoch.objects if t isa T.ScalarClaimTable &&
        epoch.nodes[slot][1]=="scalar_claims"];by=first)
    isempty(ordered) && error("No factored claims")
    return id,last.(ordered)
end

function same_answers(a,b)
    length(a)==length(b) || error("Changed table count")
    old=IdDict{Any,Any}()
    new=IdDict{Any,Any}()
    for (x,y) in zip(a,b)
        x==y || error("Different terms, guards, answers or proofs")
        for (key,claim) in x
            u,v=claim.answers,y[key].answers
            get!(old,u,v)===v && get!(new,v,u)===u || error("Lost or invented an alias")
        end
    end
    return length(old)
end

function measure_columns(tables)
    # Precompile on one real table without importing any identities into the timed writer.
    T.pack_cognition(tables[1:1];epoch=T.CognitiveEpoch())
    epoch=T.CognitiveEpoch()
    stats=NamedTuple[]
    for stage in (:fresh,:unchanged)
        GC.gc()
        result=@timed T.pack_cognition(tables;epoch)
        p=result.value
        push!(stats,(;stage,p.reachable,p.examined,seconds=result.time,allocated=result.bytes,gc=result.gctime))
        println(stderr,last(stats))
        flush(stderr)
    end
    snapshot=(;schema_version=1,epoch.nodes,epoch.types,root=Any["ref",epoch.objects[tables]])
    bytes=T.JSON.json(Vector{UInt8},snapshot)
    nbytes=length(bytes)
    reread=T.unpack_cognition(T.parse_json(String(bytes)))
    identities=same_answers(tables,reread)
    return (;tables=length(tables),rows=sum(length,tables),identities,stats,json_bytes=nbytes)
end

function report(public_dir,event)
    manifest,tables=original_columns(public_dir,event)
    println(stderr,"Verified ",length(tables)," original tables from ",manifest)
    flush(stderr)
    result=measure_columns(tables)
    println(T.JSON.json((;manifest,event,result...)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==2 || error("PUBLIC_DIR SOURCE_EVENT")
    report(abspath(ARGS[1]),ARGS[2])
end
