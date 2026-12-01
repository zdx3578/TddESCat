# Diagnostic import only. Production recovery continues to require the exact
# build and original object schema stored in the cognitive manifest.
function read_recorded_graph(store,graph)
    width,n = graph["page_size"],graph["nodes"]
    @assert width==T.COGNITIVE_PAGE_NODES && length(graph["pages"])==cld(n,width)
    nodes = Any[]
    for page in graph["pages"]
        rows = T.parse_json(String(T.read_cognitive_owner(store,page)))
        @assert length(rows)==min(width,n-length(nodes))
        append!(nodes,rows)
    end
    types = T.parse_json(String(T.read_blob(store,graph["types"])))
    return Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>graph["root"])
end

function append_empty_slot_evidence!(wire)
    :slot_evidence in fieldnames(T.TransitionCandidate) || return nothing
    @assert fieldcount(T.TransitionCandidate)==14 && last(fieldnames(T.TransitionCandidate))==:slot_evidence
    types,nodes = wire["types"],wire["nodes"]
    candidate = findfirst(==(["type","TransitionCandidate"]),types)
    isnothing(candidate) && return nothing
    slot_table_type = nothing
    count = 0
    for index in eachindex(nodes)
        node = nodes[index]
        node isa Vector && node[1]=="struct" && node[2]==candidate || continue
        row = node[3]
        length(row)==14 && continue
        @assert length(row)==13
        ref = row[1]
        @assert ref[1]=="ref"
        rule = nodes[ref[2]]
        @assert rule[1]=="struct"
        if types[rule[2]]==["type","SlotTransfer"]
            # The old joint confirmations do not grant any independent use.
            if isnothing(slot_table_type)
                table = Dict{Tuple{String,String,NTuple{3,Int}},Dict{Tuple{Int,Int},NamedTuple}}
                push!(types,T.state_type(table))
                slot_table_type = length(types)
            end
            push!(nodes,Any["dict",slot_table_type,[]])
            push!(row,["ref",length(nodes)])
        else
            push!(row,nothing)
        end
        count += 1
    end
    return (;field="slot_evidence",objects=count,qualified_slots=0)
end

function import_recorded_slot_graph(store,events;build,reuse_epoch=false)
    digest = T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    manifest = T.parse_json(String(T.read_blob(store,digest)))
    @assert manifest["schema_version"]==3 && build==manifest["build"]
    position = only(findall(r->r.event["event_id"]==manifest["event"],events))
    event = events[position].event
    @assert (manifest["sequence"],manifest["response"])==(event["sequence"],event["response_blob"])
    wire = read_recorded_graph(store,manifest["graph"])
    migration = append_empty_slot_evidence!(wire)
    epoch = reuse_epoch ? T.CognitiveEpoch() : nothing
    root = T.unpack_cognition(wire;store,epoch)
    owners = Dict(String(name)=>root[name] for name in keys(root))
    return (;manifest,digest,owners,remaining=events[position+1:end],epoch,migration)
end
