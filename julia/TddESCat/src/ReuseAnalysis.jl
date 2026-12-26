# One table covers one frozen producer and one evidence scope. The caller
# supplies the complete key for its *pure result*. Consumers still bind their
# own guards, candidates, evidence references and control qualifications.
mutable struct ReuseEntry{V}
    value::V
    first::Int
    uses::Int
end

# Share only identical request shapes. Actual table occurrences stay in
# issue order, with disjoint source ordinals even for identical patterns.
struct ReuseNodes
    ids::Dict{Vector{Int},Int}
    patterns::Vector{Vector{Int}}
    runs::Vector{NTuple{2,Int}}
end
ReuseNodes()=ReuseNodes(Dict(),Vector{Int}[],NTuple{2,Int}[])

function register_nodes!(nodes,pattern)
    id=get!(nodes.ids,pattern) do
        push!(nodes.patterns,pattern)
        length(nodes.patterns)
    end
    if !isempty(nodes.runs) && last(nodes.runs)[1]==id
        nodes.runs[end]=(id,last(nodes.runs)[2]+1)
    else
        push!(nodes.runs,(id,1))
    end
end

mutable struct ReuseAnalysis
    scopes::Int
    requests::Int
    first::Int
    reused::Int
    compared::Int
    declined::Int
    unlicensed::Int
    unbound::Int
    invalidations::Int
    # Largest repeated group, identified by local ordinals, never by a
    # lossy hash. The group is meaningful only within this completion.
    scope::Int
    source::Int
    last_use::Int
    uses::Int
    edges::Union{Nothing,Vector{Int}}
    graph::Union{Nothing,ReuseNodes}
end
ReuseAnalysis()=ReuseAnalysis(0,0,0,0,0,0,0,0,0,0,0,0,0,nothing,nothing)

function reuse_summary(a::ReuseAnalysis)
    same=a.reused+a.compared+a.declined+a.unlicensed
    a.requests==a.first+same+a.unbound || error("Unaccounted reuse request")
    return (;a.scopes,a.requests,a.first,same,eligible=a.reused+a.compared+a.declined,a.reused,a.compared,a.declined,
        a.unlicensed,a.unbound,a.invalidations,executions=a.requests-a.reused,
        largest=a.uses>1 ? (;a.scope,a.source,a.last_use,a.uses) : nothing)
end

function accumulate_reuse!(total,local_work)
    if !isnothing(local_work.edges)
        isnothing(total.graph) && (total.graph=ReuseNodes())
        register_nodes!(total.graph,local_work.edges)
    end
    if local_work.uses>total.uses
        total.scope=total.scopes+local_work.scope
        total.source=local_work.source
        total.last_use=local_work.last_use
        total.uses=local_work.uses
    end
    total.scopes+=local_work.scopes
    total.requests+=local_work.requests
    total.first+=local_work.first
    total.reused+=local_work.reused
    total.compared+=local_work.compared
    total.declined+=local_work.declined
    total.unlicensed+=local_work.unlicensed
    total.unbound+=local_work.unbound
    total.invalidations+=local_work.invalidations
    return total
end

mutable struct ScopedReuse{K,V}
    operation::Symbol
    owner::Union{Nothing,Task}
    binding::Any
    values::Dict{K,ReuseEntry{V}}
    work::ReuseAnalysis
    ordinal::Int
    last_reused::Bool
    function ScopedReuse{K,V}(operation::Symbol,binding=nothing) where {K,V}
        work=ReuseAnalysis()
        work.scopes=1
        new(operation,current_task(),binding,Dict{K,ReuseEntry{V}}(),work,0,false)
    end
end

function require_scope(table)
    table.owner===current_task() || error("Expired or foreign reuse scope")
end

"""Discard every dependent value, even if a later binding returns to an earlier version."""
function invalidate_reuse!(table,binding)
    require_scope(table)
    empty!(table.values)
    table.binding=binding
    isnothing(table.work.edges) || push!(table.work.edges,-1)
    table.work.invalidations+=1
    table.work.scopes+=1
    table.ordinal=0
    table.last_reused=false
    return table
end

"""Compute or reuse exactly one result. An absent key binding never aliases a known unknown result.
Use mode=:verify for a mandatory equality check and :observe to disable reuse and
measure what a known legal substitution would remove. Both charge the new execution.
"""
function reuse_value!(produce,table::ScopedReuse{K,V},key;binding=table.binding,
                      bound=true,licensed=true,mode=:reuse) where {K,V}
    require_scope(table)
    mode in (:reuse,:verify,:observe) || throw(ArgumentError("Unknown reuse policy"))
    binding===table.binding || invalidate_reuse!(table,binding)
    a=table.work
    if a.requests==0 && !isnothing(ACTIVE_EXECUTION[])
        a.edges=fill(-1,a.invalidations)
    end
    a.requests+=1
    table.ordinal+=1
    table.last_reused=false
    if !bound || (!licensed && !haskey(table.values,key))
        a.unbound+=1
        isnothing(a.edges) || push!(a.edges,1)
        return produce()
    end
    ordinal=table.ordinal
    entry=get!(table.values,key) do
        a.first+=1
        isnothing(a.edges) || push!(a.edges,0)
        ReuseEntry{V}(produce(),ordinal,1)
    end
    entry.first==ordinal && return entry.value
    if !isnothing(a.edges)
        disposition=!licensed ? 3 : mode==:verify ? 1 : mode==:observe ? 2 : 0
        push!(a.edges,4*entry.first+disposition)
    end
    entry.uses+=1
    if entry.uses>a.uses
        a.scope=a.scopes
        a.source=entry.first
        a.last_use=ordinal
        a.uses=entry.uses
    end
    if !licensed
        a.unlicensed+=1
        return produce()
    end
    if mode!=:reuse
        mode==:verify ? (a.compared+=1) : (a.declined+=1)
        current=produce()
        if !isequal(entry.value,current)
            invalidate_reuse!(table,binding)
            error("Repeated computation changed within a frozen binding")
        end
        return current
    end
    table.last_reused=true
    a.reused+=1
    return entry.value
end

function Base.close(table::ScopedReuse)
    isnothing(table.owner) && return
    require_scope(table)
    empty!(table.values)
    table.binding=nothing
    table.owner=nothing
    table.work.requests>0 && record_reuse!(table.operation,table.work)
    return nothing
end

function native_node_rows(worker,patterns)
    buf=IOBuffer()
    println(buf,"60 ",length(patterns))
    println(buf,join(length.(patterns),' '))
    for tokens in patterns
        println(buf,join(tokens,' '))
    end
    raw=NativeActionCategory.exchange(worker,buf,"producer_nodes")
    length(raw)==13length(patterns) || error("Missing pure node witnesses")
    [raw[k:k+12] for k in 1:13:length(raw)]
end

function producer_witness(work)
    graph=work.graph
    isnothing(graph) && error("Missing producer incidence")
    worker=NativeActionCategory.CHANNEL[]
    # Unconnected test / replay traces still carry every raw edge. Never
    # present a local replay as an independent decision by the live kernel.
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing producer solver")
        return (;graph.patterns,graph.runs,native=nothing)
    end
    native=native_node_rows(worker,graph.patterns)
    total=zeros(Int,8)
    largest=(0,0,0,0)
    tables=0
    for (idx,n) in graph.runs
        v=native[idx]
        v[2]>0 || error("Unbound pure node consumer")
        v[12]>largest[4] && (largest=(total[1]+v[9],v[10],v[11],v[12]))
        tables+=n
        for i in 1:8
            total[i]+=v[i]*n
        end
    end
    total==[work.scopes,work.requests,work.first,work.reused,work.compared,
            work.declined,work.unlicensed,work.unbound] &&
        work.scopes==work.invalidations+tables &&
        largest==(work.scope,work.source,work.last_use,work.uses) ||
        error("Native consumer graph disagrees with physical work")
    (;graph.patterns,graph.runs,native)
end
