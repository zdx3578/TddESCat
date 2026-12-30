# One-shot benchmark, always run as a fresh Julia process. The producer
# and journal are pinned. Read only the shared fields of the old solver
# state. This is neither an offline run nor a replacement for resume.
using TddESCat, SHA
const T=TddESCat
const MANIFEST_DIGEST="d9f45f89651a07aa9eef96e5eb57741ee973af7c4651118a90630813f46402bc"
length(ARGS)==2 && ARGS[2] in ("slots","json") ||
    error("usage: v22_work_edges.jl <public-directory> <slots|json>")
function compatible(store,graph;epoch)
    n,width=graph["nodes"],graph["page_size"]
    @assert T.valid_cognitive_page_width(width) && length(graph["pages"])==cld(n,width)
    nodes=Any[]
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    for (i,page) in enumerate(graph["pages"])
        rows=T.read_cognitive_page(store,page;blocks,page_number=i)
        @assert length(rows)==min(width,n-length(nodes))
        append!(nodes,rows)
    end
    types=T.parse_json(String(T.read_blob(store,graph["types"])))
    ref(r,field)=T.prior_cognitive_field((;nodes),r,field)
    run=ref(graph["root"],"run")
    state=ref(run,"state")
    labels=nodes[state[2]][2]
    names=labels[1]=="ref" ? [x[2] for x in nodes[labels[2]][2]] : labels
    @assert "generated_routes" in names && allunique(names)
    fields=String[x for x in names if x!="generated_routes"]
    children=[ref(state,name) for name in fields]
    @assert length(nodes)==903167 && length(children)==50
    @assert length(fields)==length(names)-1
    push!(nodes,Any["named",fields,children])
    data=T.unpack_cognition(Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>Any["ref",length(nodes)]);store,epoch)
    @assert data.knowledge.receipt.event=="e-590174af4e3a4b2b-c000000051"
    Dict("run"=>(;state=data))
end
function setup(source,seq)
    store=T.RunStore(source)
    journal=joinpath(source,"learning","cognitive-journal")
    file=only(filter(f->endswith(f,"c"*lpad(string(seq),9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,file))["manifest"]
    @assert digest==MANIFEST_DIGEST
    m=T.parse_json(String(T.read_blob(store,digest)))
    @assert m["sequence"]===seq
    graph=m["graph"]
    epoch=T.CognitiveEpoch()
    data=@timed compatible(store,graph;epoch)
    println(T.JSON.json((;digest,mode=ARGS[2],nodes=length(epoch.nodes),live=length(epoch.live),
        private=length(epoch.private_tables),data.time,data.bytes,data.gctime)))
    flush(stdout)
    (;run=data.value["run"]),epoch,store
end
# Independent switch for the experiment process only. Without validation
# a tuple vector takes the same path as prior to this change.
@eval T begin
    const compare_work_rows=Ref(false)
    const checked_parts=Ref(0)
    function same_wire_container(x::Vector{Tuple},entry,edges,owners)
        compare_work_rows[] || return false
        length(entry)==2 && entry[1]=="scalar_work" && entry[2] isa Vector{ScalarWirePair} || return false
        match=same_work_rows(x,entry[2],edges,owners)
        match && (checked_parts[]+=length(x))
        match
    end
end
function check(epoch)
    wire=ARGS[2]=="json"
    rows=0
    parts=String[]
    for i in epoch.live
        node=epoch.nodes[i]
        if node[1]=="scalar_work"
            pairs=node[2]::Vector{T.ScalarWirePair}
            n=length(pairs)
            edges=epoch.edges[i]
            @assert length(edges)==2n && all(j->edges[2j-1]==pairs[j][1].slot && edges[2j]==pairs[j][2].slot,1:n)
            rows+=n
            if wire
                push!(parts,bytes2hex(sha256(T.JSON.json((i,node,edges)))))
            else
                push!(parts,string(i,"/",n,"/",bytes2hex(sha256(reinterpret(UInt8,edges)))))
            end
        end
    end
    (;rows,parts=length(parts),digest=bytes2hex(sha256(join(parts,wire ? "" : ","))))
end
function run()
    root,epoch,store=setup(ARGS[1],51)
    prior=baseline=nothing
    for (i,fast) in enumerate((false,true,false,true,true,false,true,false))
        T.compare_work_rows[]=fast
        T.checked_parts[]=0
        empty!(epoch.dirty)
        GC.gc()
        data=@timed T.pack_cognition(root;epoch,store)
        x=data.value
        state=(;x.examined,x.sealed,x.reachable,x.unchanged_vectors,x.incremental)
        sample=(;fast,i,data.time,data.bytes,data.gctime,data.compile_time,seen=T.checked_parts[],dirty=length(epoch.dirty),state)
        println(T.JSON.json(sample));flush(stdout)
        if i>1
            @assert T.checked_parts[]==(fast ? baseline.rows : 0)
            @assert isempty(epoch.dirty) && x.incremental.changed_slots==x.incremental.new_slots==0
            if !isnothing(prior) && !isequal(prior,state)
                @show prior state
                error("changed graph counters")
            end
            prior=state
        end
        if i<=2 || i==8
            result=check(epoch)
            isnothing(baseline) && (baseline=result)
            @assert result==baseline && result.parts==372 && result.rows==3889487
            println(T.JSON.json(result));flush(stdout)
        end
    end
end
run()
