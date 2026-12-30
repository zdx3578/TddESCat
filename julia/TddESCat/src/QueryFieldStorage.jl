# Within a single signed dispatch, different commands may request identical
# probes or preserve identical rejection material. Index only exact JSON
# bytes and their field. No eligibility, action or source may be inferred.
const QUERY_FIELD_CODEC="public-query-fields/json-v1"

function map_query_children(f,row,key)
    values=response_field(row,key)
    isnothing(values) && return row
    out=nothing
    for (i,value) in enumerate(values)
        next=f(value)
        next===value && continue
        isnothing(out) && (out=collect(Any,values))
        out[i]=next
    end
    isnothing(out) ? row : decision_field(row,key,out)
end

function map_query_fields(rewrite,record)
    batch=get(record,"query_batch",nothing)
    isnothing(batch) && return record
    function field(row,name)
        value=response_field(row,name)
        isnothing(value) && return row
        next=rewrite(name,value)
        next===value ? row : decision_field(row,name,next)
    end
    function rejection(row)
        row=field(row,:condition)
        evidence=response_field(row,:evidence)
        isnothing(evidence) && return row
        next=field(evidence,:effects)
        next===evidence ? row : decision_field(row,:evidence,next)
    end
    binding(row)=map_query_children(rejection,row,:rejections)
    attempt(row)=map_query_children(binding,row,:bindings)
    saved=map_query_children(attempt,batch,:attempts)
    saved=map_query_children(r->field(r,:probe),saved,:readers)
    saved===batch ? record : decision_field(record,:query_batch,saved)
end

query_field_marker(v)=v isa AbstractDict ? haskey(v,"query_field_ref") :
    v isa NamedTuple && hasproperty(v,:query_field_ref)

function pack_query_fields(record)
    haskey(record,"query_field_storage") && error("Expected logical query fields")
    haskey(record,"query_batch") || return record
    groups=Dict{Tuple{Symbol,String},Vector{Int}}()
    # A condition belongs to a version and can be used repeatedly by
    # different rejected commands. Only memoize while writing this snapshot.
    conditions=IdDict{Any,String}()
    slots=Int[]
    map_query_fields(record) do name,value
        query_field_marker(value) && error("Unbound query field")
        push!(slots,0)
        body=name==:condition ? get!(() -> JSON.json(value),conditions,value) : JSON.json(value)
        if ncodeunits(body)>=256 && first(body)==(name==:effects ? '[' : '{')
            push!(get!(Vector{Int},groups,(name,body)),length(slots))
        end
        value
    end
    entries=NamedTuple[]
    for ((name,body),positions) in sort!(collect(groups);by=g->first(last(g)))
        length(positions)>=2 || continue
        entry=(;field=string(name),positions,digest=content_hash(body),body)
        # Account for escaping the stored JSON and each physical reference.
        ncodeunits(JSON.json(entry))+32*length(positions)+96 < ncodeunits(body)*length(positions) || continue
        push!(entries,entry)
        slots[positions].=length(entries)
    end
    isempty(entries) && return record
    position=Ref(0)
    saved=map_query_fields(record) do _,value
        position[]+=1
        id=slots[position[]]
        iszero(id) ? value : (;query_field_ref=id)
    end
    decision_field(saved,:query_field_storage,(;codec=QUERY_FIELD_CODEC,entries))
end

function expand_query_fields(record)
    entries=if haskey(record,"query_field_storage")
        storage=record["query_field_storage"]
        storage isa AbstractDict && length(storage)==2 && get(storage,"codec",nothing)==QUERY_FIELD_CODEC &&
            get(storage,"entries",nothing) isa AbstractVector && !isempty(storage["entries"]) ||
            error("Invalid query field storage")
        storage["entries"]
    else
        ()
    end
    position=Ref(0)
    seen=zeros(Int,length(entries))
    expanded=map_query_fields(record) do name,value
        position[]+=1
        query_field_marker(value) || return value
        id=value isa AbstractDict && length(value)==1 ? value["query_field_ref"] : nothing
        id isa Int && id in eachindex(entries) || error("Invalid query field reference")
        entry=entries[id]
        if iszero(seen[id])
            entry isa AbstractDict && length(entry)==4 && get(entry,"field",nothing)==string(name) &&
                get(entry,"positions",nothing) isa AbstractVector && length(entry["positions"])>=2 &&
                get(entry,"body",nothing) isa String && content_hash(entry["body"])==get(entry,"digest",nothing) ||
                error("Invalid query field material")
        end
        seen[id]+=1
        item=get(entry["positions"],seen[id],nothing)
        item isa Int && item==position[] && entry["field"]==string(name) || error("Misplaced query field")
        # Parse a new mutable tree per occurrence, even for a shared body.
        row=parse_json(entry["body"])
        (name==:effects ? row isa AbstractVector : row isa AbstractDict) &&
            !query_field_marker(row) || error("Invalid query field shape")
        row
    end
    isempty(entries) && return record
    all(i->seen[i]>0 && seen[i]==length(entries[i]["positions"]),eachindex(entries)) ||
        error("Unreferenced query fields")
    delete!(expanded,"query_field_storage")
    expanded
end
