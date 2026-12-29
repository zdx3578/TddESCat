# extract PUBLIC FIRST SECOND OUTPUT.json
# replay OUTPUT.json SHA256 DIRECTORY
# Only the second command writes checkpoint pages, always to a fresh directory.
include("v21_program_rankings.jl")

function frontiers(pub,c)
    journal=joinpath(pub,"learning","cognitive-journal")
    event=only(filter(d->endswith(d,"c"*lpad(c,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,event))["manifest"]
    m=@timed frozen_offer(pub,digest)
    h=m.value
    k=h.state.knowledge
    table=Dict{Tuple{String,String,Int},T.ScalarFrontier}()
    for (tag,models) in (("active",k.active),("observed",values(k.observed_conditions)))
      for model in models, (i,effect) in pairs(model.rule.effects)
        isnothing(effect.numeric) && continue
        table[(tag,model.rule.id,i)]=effect.numeric
      end
    end
    @show c digest length(table) sum(length(f.claims) for f in values(table)) m.time m.bytes
    flush(stdout)
    (;digest,table,ref=h.entry.event["event_id"])
end

function extract(public_dir,first,last_id,dest)
    ispath(dest) && error("Refusing to replace a frozen input")
    a=frontiers(public_dir,parse(Int,first))
    GC.gc()
    b=frontiers(public_dir,parse(Int,last_id))
    # Keep distinct observed changes as well as different table sizes.
    pairs=NamedTuple[]
    domain=Set{Tuple}()
    for k in sort!(collect(intersect(keys(a.table),keys(b.table)));by=k->-length(a.table[k].claims))
        prev,f=a.table[k],b.table[k]
        length(f.order)==length(prev.order)+1 && f.order[1:end-1]==prev.order && last(f.order)==b.ref || continue
        row=f.rows[b.ref]
        tag=(row.before,row.after,length(prev.claims),length(f.claims))
        tag in domain && continue
        push!(domain,tag)
        push!(pairs,(;k,prev,f))
        length(pairs)==24 && break
    end
    @show length(pairs) sum(length(x.prev.claims) for x in pairs) sum(length(x.f.claims) for x in pairs)
    @assert !isempty(pairs)
    epoch=T.CognitiveEpoch()
    image=T.pack_cognition(pairs;epoch)
    raw=(;schema_version=1,types=epoch.types,nodes=epoch.nodes,image.root)
    data=T.JSON.json(raw)
    @show sizeof(data) T.content_hash(data) Sys.maxrss()
    write(dest,data)
end

function emit(root,source,epoch,pass)
    # Every pass writes a complete page directory to a separate native store.
    dir=joinpath(root,string(pass))
    ispath(dir) && error("Refusing to overwrite existing output")
    store=T.RunStore(dir)
    metrics=Dict{String,Int}()
    pages=Dict{Int,Any}()
    GC.gc()
    writing=@timed T.with_compression_run(store) do writer
        T.publish_cognitive_pages!(pages,epoch,writer,epoch.dirty,metrics)
    end
    types=T.write_blob(store,codeunits(T.JSON.json(epoch.types)))
    graph=(;nodes=length(epoch.nodes),page_size=epoch.page_nodes,pages=[pages[i] for i in 1:length(pages)],types,source.root)
    directory=T.parse_json(T.JSON.json(graph))
    T.atomic_json(joinpath(dir,"graph.json"),graph)
    blobs=T.store_path(store,"blobs")
    disk=sum(filesize(joinpath(blobs,file)) for file in readdir(blobs))
    GC.gc()
    loaded=T.CognitiveEpoch()
    reading=@timed T.unpack_epoch_graph(store,directory;epoch=loaded)
    @assert !isempty(loaded.nodes)
    # Authenticated physical rows must reconstruct the same logical bytes.
    original=T.content_hash(T.JSON.json(epoch.nodes))
    reopened=T.content_hash(T.JSON.json(loaded.nodes))
    @show pass writing.time writing.bytes writing.gctime writing.compile_time writing.value disk metrics reading.time reading.bytes reading.compile_time original reopened
    @assert reopened==original
    flush(stdout)
end

function replay(input,digest,root)
    bytes=read(input,String)
    T.content_hash(bytes)==digest || error("Unexpected numeric frontier source")
    rows=T.unpack_cognition(T.parse_json(bytes))
    epoch=T.CognitiveEpoch()
    source=T.pack_cognition((;rows);epoch)
    @show length(rows) length(epoch.nodes) length(epoch.dirty)
    flush(stdout)
    for pass in 1:3
        emit(root,source,epoch,pass)
    end
    @show Sys.maxrss()
end
if length(ARGS)==5 && ARGS[1]=="extract"
    extract(ARGS[2:end]...)
elseif length(ARGS)==4 && ARGS[1]=="replay"
    replay(ARGS[2:end]...)
else
    error("Expected extract PUBLIC FIRST SECOND OUTPUT or replay INPUT SHA256 DIRECTORY")
end
