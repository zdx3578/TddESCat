# Diagnostic import only. Production recovery continues to require the exact
# build and original object schema stored in the cognitive manifest.
function read_recorded_graph(store,graph)
    width,n = graph["page_size"],graph["nodes"]
    @assert T.valid_cognitive_page_width(width) && length(graph["pages"])==cld(n,width)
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

function import_empty_transition_conditions!(wire)
    fieldnames(T.TransitionCondition)==(:rows,:construction,:queued) || return nothing
    types,nodes=wire["types"],wire["nodes"]
    memory_type=findfirst(==(["type","TransitionMemory"]),types)
    condition_type=findfirst(==(["type","TransitionCondition"]),types)
    aggregates_type=findfirst(==(["type","OutcomeIncidence"]),types)
    descriptor=T.state_type(String)
    strings_type=findfirst(==(descriptor),types)
    memories,conditions=0,0
    for index in eachindex(nodes)
        node=nodes[index]
        node isa Vector && node[1]=="struct" || continue
        tag,row=node[2:3]
        if tag==memory_type && length(row)==22
            if isnothing(strings_type)
                push!(types,descriptor)
                strings_type=length(types)
            end
            push!(nodes,Any["array",strings_type,[0],[],false])
            append!(row,Any[["ref",length(nodes)],1,false])
            memories+=1
        elseif tag==condition_type && !isnothing(aggregates_type)
            first_field=first(row)
            first_field isa Vector && first_field[1]=="ref" || continue
            aggregate=nodes[first_field[2]]
            aggregate[1:2]==Any["struct",aggregates_type] || continue
            # The old incidence sets cannot reconstruct individual trials,
            # before-features or the observability of historical outputs.
            node[3]=Any[nothing,nothing,false]
            conditions+=1
        end
    end
    return (;memories,conditions,qualified_guards=0)
end

function import_recorded_slot_graph(store,events;build,reuse_epoch=false)
    digest = T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    manifest = T.parse_json(String(T.read_blob(store,digest)))
    @assert manifest["schema_version"]==3 && build==manifest["build"]
    position = only(findall(r->r.event["event_id"]==manifest["event"],events))
    event = events[position].event
    @assert (manifest["sequence"],manifest["response"])==(event["sequence"],event["response_blob"])
    wire = read_recorded_graph(store,manifest["graph"])
    slots = append_empty_slot_evidence!(wire)
    conditions = import_empty_transition_conditions!(wire)
    sources = 0
    for node in wire["nodes"]
        node isa Vector && node[1]=="struct" || continue
        tag,fields = node[2:3]
        name = wire["types"][tag]
        if name==["type","SlotTransfer"] && length(fields)==3
            # Historical correspondence classes contain no landmark proof.
            push!(fields,nothing)
            continue
        end
        (name==["type","PublicEffects"] && length(fields)==13 ||
            name==["type","ReceiptRegions"] && length(fields)==5) || continue
        # An older diagnostic checkpoint supplies no phase-complete pattern.
        # Its original receipts can be processed again by the typed reader.
        push!(fields,nothing)
        sources += 1
    end
    migration = (;slots,conditions,uninterpreted_sources=sources)
    epoch = reuse_epoch ? T.CognitiveEpoch() : nothing
    root = T.unpack_cognition(wire;store,epoch)
    owners = Dict(String(name)=>root[name] for name in keys(root))
    return (;manifest,digest,owners,remaining=events[position+1:end],epoch,migration)
end
