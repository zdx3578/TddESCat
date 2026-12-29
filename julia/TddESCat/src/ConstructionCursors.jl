# A cursor is part of the scientific release, including the exact order and
# unfinished execution. Only its on-disk representation belongs to this codec.
const CONSTRUCTION_CURSOR_FORMAT="construction-cursors/v1"

function cursor_source(marker)
    marker isa AbstractDict && keys(marker)==Set(("format","count","source")) &&
        marker["format"]==CONSTRUCTION_CURSOR_FORMAT && marker["count"] isa Int && marker["count"]>0 ||
        error("Invalid construction cursor directory")
    source=marker["source"]
    source isa AbstractDict || error("Missing construction cursor owner")
    codec=get(source,"codec",nothing)
    raw=get(source,"raw_chunks",nothing)
    fields=Set(("codec","chunks","bytes","sha256"))
    if codec=="gear-v2"
        push!(fields,"raw_chunks")
        raw isa AbstractVector && !isempty(raw) && all(x->x isa Int,raw) &&
            issorted(raw) && allunique(raw) || error("Invalid raw construction cursor chunks")
    elseif codec!="zlib-gear-v1"
        error("Unknown construction cursor codec")
    end
    keys(source)==fields && source["chunks"] isa AbstractVector && !isempty(source["chunks"]) &&
        source["bytes"] isa Int && source["bytes"]>0 ||
        error("Invalid construction cursor owner")
    return source
end

function release_with_cursor_owner(release,marker)
    construction=merge(release.pending.open_construction,(cursors=marker,))
    return merge(release,(pending=merge(release.pending,(open_construction=construction,)),))
end

Base.@nospecializeinfer function store_construction_cursors(store,@nospecialize(release),previous;metrics=nothing)
    construction=release.pending.open_construction
    rows=construction.cursors
    # Keep small queues inline. They do not warrant a second publication.
    length(rows)>=32 || return release
    data=JSON.json(Vector{UInt8},rows)
    length(data)>=16_384 || return release
    prior=isnothing(previous) ? nothing : get(previous,"knowledge_release",nothing)
    old=isnothing(prior) ? nothing : get(prior["pending"],"open_construction",nothing)
    marker=isnothing(old) ? nothing : old["cursors"]
    if marker isa AbstractDict
        source=cursor_source(marker)
        if length(data)==source["bytes"] && content_hash(data)==source["sha256"]
            # Reopen the committed owner. A missing or damaged prior chunk
            # must never be propagated by an in-memory digest match.
            length(rows)==marker["count"] && read_cognitive_owner(store,source)==data ||
                error("Changed construction cursor owner")
            count_work!("construction_cursor_owner_reuses")
        else
            marker=nothing
        end
    else
        marker=nothing
    end
    if isnothing(marker)
        source=write_cognitive_owner(store,data;metrics)
        marker=(;format=CONSTRUCTION_CURSOR_FORMAT,count=length(rows),source)
    end
    return release_with_cursor_owner(release,marker)
end

function checked_cursor_release(store,actual,release)
    work=get(release["pending"],"open_construction",nothing)
    isnothing(work) && return actual
    marker=work["cursors"]
    marker isa AbstractVector && return actual
    source=cursor_source(marker)
    rows=actual.pending.open_construction.cursors
    # Compare the exact bytes emitted by the recovered task bank. Comparing
    # decoded values alone could accept 1 for true or a reordered wire field.
    length(rows)==marker["count"] && read_cognitive_owner(store,source)==JSON.json(Vector{UInt8},rows) ||
        error("Construction cursor bytes differ from recovered tasks")
    return release_with_cursor_owner(actual,marker)
end

function read_construction_cursors(store,release)
    pending=release["pending"]
    haskey(pending,"open_construction") || return release
    construction=pending["open_construction"]
    marker=construction["cursors"]
    marker isa AbstractVector && return release
    data=read_cognitive_owner(store,cursor_source(marker))
    rows=parse_json(String(data))
    rows isa AbstractVector && length(rows)==marker["count"] &&
        all(r->r isa AbstractDict && haskey(r,"id") && haskey(r,"execution"),rows) ||
        error("Changed construction cursor rows")
    # Keep the committed manifest intact. Recovery compares this logical
    # release to a fresh derivation from the restored owners, including aliases.
    result=copy(release)
    result["pending"]=copy(pending)
    result["pending"]["open_construction"]=copy(construction)
    result["pending"]["open_construction"]["cursors"]=rows
    return result
end
