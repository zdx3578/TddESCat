# Repack the unchanged public checkpoint rows without instantiating the solver
# or granting an old root any current execution rights.
using TddESCat

function compare_cognitive_pages(public,output)
    T=TddESCat
    source=T.RunStore(public)
    root=T.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    chain=String[]
    while !isnothing(root)
        push!(chain,root)
        root=T.parse_json(String(T.read_blob(source,root)))["parent"]
    end
    mkdir(output)
    stores=(T.RunStore(joinpath(output,"legacy")),T.RunStore(joinpath(output,"packed")))
    epoch=T.CognitiveEpoch()
    rows=Any[]
    old_chunks=0
    for (i,ref) in enumerate(reverse(chain))
        record=T.parse_json(String(T.read_blob(source,ref)))
        graph=record["graph"]
        width=graph["page_size"]
        @assert width==epoch.page_nodes
        changed=BitSet(record["changes"]["changed_pages"])
        oldlength=length(epoch.nodes)
        resize!(epoch.nodes,graph["nodes"])
        observed=0
        blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
        for page in changed
            data=T.read_cognitive_page(source,graph["pages"][page];blocks)
            for (k,row) in enumerate(data)
                id=(page-1)*width+k
                if id>oldlength || !isequal(row,epoch.nodes[id])
                    T.mark_cognitive_slot!(epoch,id)
                    epoch.nodes[id]=row
                end
            end
            observed+=length(data)
        end
        @assert issubset(epoch.dirty,changed)
        # If a page was rewritten byte-for-byte, the new writer may reuse
        # its previous descriptor. The old writer must still encode it.
        metrics=Dict{String,Int}()
        function old()
            for page in changed
                a=(page-1)*width+1
                b=min(page*width,length(epoch.nodes))
                body=codeunits(T.JSON.json(@view(epoch.nodes[a:b])))
                descriptor=T.write_cognitive_owner(stores[1],body)
                old_chunks+=length(descriptor.chunks)
            end
        end
        function packed()
            T.publish_cognitive_pages!(epoch.pages,epoch,stores[2],epoch.dirty,metrics)
        end
        if iseven(i)
            new=@timed packed()
            plain=@timed old()
        else
            plain=@timed old()
            new=@timed packed()
        end
        descriptors=Dict()
        for page in epoch.dirty
            entry=T.parse_json(T.JSON.json(epoch.pages[page]))
            descriptors[string(page)]=entry
            haskey(entry,"base") || delete!(epoch.replacements,page)
        end
        empty!(epoch.dirty)
        push!(rows,(;ref,sequence=record["sequence"],phase=record["changes"]["phase"],descriptors,observed,
            metrics,storage=new.value,legacy=(;plain.time,plain.bytes,plain.compile_time),
            packed=(;new.time,new.bytes,new.compile_time)))
        if i%10==0
            println("Compared ",i," / ",length(chain))
            flush(stdout)
        end
    end
    stats=map(stores) do store
        files=readdir(T.store_path(store,"blobs");join=true)
        (;count=length(files),bytes=sum(filesize,files))
    end
    T.atomic_json(joinpath(output,"repack.json"),(;old_chunks,legacy=stats[1],packed=stats[2],rows))
    println(stats)
end

if abspath(PROGRAM_FILE)==@__FILE__
    compare_cognitive_pages(ARGS...)
end
