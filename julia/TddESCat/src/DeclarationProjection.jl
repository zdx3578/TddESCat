# A program contains only column numbers. Values, bindings and permissions
# are never transferred from one declaration domain to the next.
mutable struct DeclarationProjectionMemory
    columns::Vector{Int}
    learned::Bool
end
DeclarationProjectionMemory()=DeclarationProjectionMemory(Int[],false)

function projection_trial(rows::Vector{T},columns) where {T<:Tuple}
    leaders=Int[]
    slots=Vector{Int}(undef,length(rows))
    cells=Dict{T,Int}()
    baseline=first(rows)
    for i in eachindex(rows)
        row=rows[i]
        key=ntuple(j->j in columns ? row[j] : baseline[j],Val(fieldcount(T)))
        slot=get(cells,key,0)
        if slot==0
            push!(leaders,i)
            slot=length(leaders)
            cells[key]=slot
        elseif !isequal(rows[leaders[slot]],row)
            return (;collision=(leaders[slot],i))
        end
        slots[i]=slot
    end
    return (;collision=nothing,leaders,slots)
end

"""Learn a lossless projection, refining a failed program from its actual conflicting rows."""
function discover_projection!(memory::DeclarationProjectionMemory,rows::Vector{T}) where {T<:Tuple}
    isempty(rows) && return nothing
    columns=copy(memory.columns)
    prior=copy(columns)
    refinements=Tuple{Int,Int,Int}[]
    trial=projection_trial(rows,columns)
    while !isnothing(trial.collision)
        a,b=trial.collision
        j=findfirst(k->!isequal(rows[a][k],rows[b][k]),eachindex(rows[a]))
        isnothing(j) && error("Projection collision without a distinguishing column")
        push!(refinements,(a,b,j))
        push!(columns,j)
        trial=projection_trial(rows,columns)
    end
    # A new prefix can make a former discriminator redundant.
    for j in reverse(columns)
        shorter=filter(!=(j),columns)
        test=projection_trial(rows,shorter)
        isnothing(test.collision) || continue
        columns=shorter
        trial=test
    end
    # Check reconstruction at every original position, independently of key lookup.
    all(i->isequal(rows[i],rows[trial.leaders[trial.slots[i]]]),eachindex(rows)) ||
        error("Lossy generated declaration projection")
    transferred=memory.learned && isempty(refinements) && prior==columns
    memory.columns=columns
    memory.learned=true
    return (;trial.slots,trial.leaders,prior,columns,refinements,transferred)
end

# Equal predictions within one port may share a body across guard branches.
# Restore the branch and individual evidence before any proof is read.
# Unselected aliases have no unique query outside their frozen scope.
# Bind both byte fragments when evaluating the predicate. Only a consumer
# asking for an individual identity needs to complete its digest.
struct AliasScope
    head::SHA.SHA256_CTX
    tail::Union{String,Vector{UInt8}}
end

struct DeclarationAlias
    definition::String
    qualification::Union{String,AliasScope}
    query_ref::Union{String,AliasScope}
    expression::Any
    reads::Any
    definition_reads::Any
    branch::Union{Nothing,NamedTuple}
end
DeclarationAlias(d,q,r,e,reads,defs)=DeclarationAlias(d,q,r,e,reads,defs,nothing)

@inline function Base.getproperty(a::DeclarationAlias,name::Symbol)
    field=getfield(a,name)
    if (name===:qualification || name===:query_ref) && field isa AliasScope
        return complete_query_hash(field.head,getfield(a,:definition),field.tail)
    end
    field
end
mutable struct ProjectedClaims <: AbstractVector{NamedTuple}
    bodies::Vector{NamedTuple}
    slots::Vector{Int}
    aliases::Vector{Union{Nothing,DeclarationAlias}}
    programs::Vector{NamedTuple}
    pending::Union{Nothing,NamedTuple}
end
ProjectedClaims(b,s,a,p)=ProjectedClaims(b,s,a,p,nothing)
ProjectedClaims()=ProjectedClaims(NamedTuple[],Int[],Union{Nothing,DeclarationAlias}[],NamedTuple[])
has_pending_count(c)=c isa ProjectedClaims && !isnothing(c.pending)
pending_count_predicates(c)=has_pending_count(c) ? c.pending.branches : ()
# A predicate-only reader can be given a view without any identity recipes.
# Missing and non-sparse recipes both leave the visible column reads intact.
pending_count_recipes(c)=has_pending_count(c) ? something(get(c.pending,:recipes,nothing),()) : ()
materialized_count_claims(c::ProjectedClaims)=ProjectedClaims(c.bodies,c.slots,c.aliases,c.programs)
Base.size(c::ProjectedClaims)=(length(c.slots)+(isnothing(c.pending) ? 0 : c.pending.missing),)
Base.IndexStyle(::Type{ProjectedClaims})=IndexLinear()
function Base.getindex(c::ProjectedClaims,i::Int)
    isnothing(c.pending) || restore_count_identities!(c)
    q=c.bodies[c.slots[i]]
    a=c.aliases[i]
    isnothing(a) && return q
    template=isnothing(a.branch) ? q : merge(q,a.branch)
    return merge(template,(;a.definition,a.qualification,a.query_ref,a.expression,a.reads,a.definition_reads))
end

function Base.push!(c::ProjectedClaims,q::NamedTuple)
    push!(c.bodies,q)
    push!(c.slots,length(c.bodies))
    push!(c.aliases,nothing)
    return c
end

function append_alias!(c::ProjectedClaims,slot,alias)
    push!(c.slots,slot)
    push!(c.aliases,alias)
end

function add_history_reads!(c::ProjectedClaims,reads)
    combined=IdDict{Any,Any}()
    augment(v)=get!(() -> union(v,reads),combined,v)
    recipes=pending_count_recipes(c)
    for (i,r) in enumerate(recipes)
        recipes[i]=CountFormula(r.expression,augment(r.reads),r.definition_reads)
    end
    for (i,q) in enumerate(c.bodies)
        c.bodies[i]=merge(q,(reads=augment(q.reads),))
    end
    for (i,a) in enumerate(c.aliases)
        isnothing(a) && continue
        c.aliases[i]=DeclarationAlias(a.definition,getfield(a,:qualification),getfield(a,:query_ref),
            a.expression,augment(a.reads),a.definition_reads,a.branch)
    end
    return c
end

comparison_bodies(c)=c
comparison_bodies(c::ProjectedClaims)=c.bodies

# Keep projected ports intact until a reader actually asks for a complete row.
# Cumulative ends retain the original order, including empty port groups.
struct ForecastClaims <: AbstractVector{NamedTuple}
    groups::Vector{Any}
    ends::Vector{Int}
end
Base.size(c::ForecastClaims)=(last(c.ends),)
Base.IndexStyle(::Type{ForecastClaims})=IndexLinear()
function forecast_column(f,c::ForecastClaims,i::Int)
    @boundscheck checkbounds(c,i)
    j=searchsortedfirst(c.ends,i)
    return f(c.groups[j],j==1 ? i : i-c.ends[j-1])
end
Base.getindex(c::ForecastClaims,i::Int)=forecast_column(getindex,c,i)
function forecast_claims(forecasts)
    groups=Any[g.claims for g in forecasts]
    any(c->c isa ProjectedClaims,groups) || return [q for c in groups for q in c]
    return ForecastClaims(groups,cumsum(Int[length(c) for c in groups]))
end

# Column readers must distinguish the common body from the per-expression
# evidence and identity, even for two expressions giving the same answer.
claim_body(c,i)=c[i]
function claim_body(c::ProjectedClaims,i)
    isnothing(c.pending) || restore_count_identities!(c)
    return c.bodies[c.slots[i]]
end
claim_body(c::ForecastClaims,i)=forecast_column(claim_body,c,i)
claim_identity(c,i)=c[i]
claim_identity(c::ForecastClaims,i)=forecast_column(claim_identity,c,i)
function claim_identity(c::ProjectedClaims,i)
    isnothing(c.pending) || restore_count_identities!(c)
    a=c.aliases[i]
    return isnothing(a) ? claim_body(c,i) : a
end
claim_parts(c)=((q,q) for q in c)
claim_parts(c::Union{ForecastClaims,ProjectedClaims})=((claim_body(c,i),claim_identity(c,i)) for i in eachindex(c))
claim_references(c)=(response_field(q,:query_ref) for q in c)
claim_references(c::Union{ForecastClaims,ProjectedClaims})=(claim_identity(c,i).query_ref for i in eachindex(c))
claim_definitions(c)=(claim_identity(c,i).definition for i in eachindex(c))

function output_readers(c::ProjectedClaims)
    # Projection excludes typed output readers. Such rows are always full bodies.
    return (q for q in c.bodies if hasproperty(q,:output_reads))
end
output_readers(c::ForecastClaims)=Iterators.flatten(output_readers(g) for g in c.groups)
output_readers(c)=c

function contested_claims(c,channels)
    return (q for q in c if q.channel in channels)
end
function contested_claims(c::ProjectedClaims,channels)
    any(q->q.channel in channels,c.bodies) || return ()
    return ((;q.channel,q.holds,q.value,id.definition) for (q,id) in claim_parts(c) if q.channel in channels)
end
function declaration_summary(forecasts)
    programs=transferred=refinements=verified=aliases=0
    reuses=reused_rows=0
    usage=zeros(Int,4)
    for group in forecasts
        c=group.claims
        c isa ProjectedClaims || continue
        aliases+=length(c)-length(c.bodies)
        for p in c.programs
            programs+=1
            transferred+=p.transferred
            refinements+=length(p.refinements)
            verified+=p.verified
            hits=get(p,:reuses,0)
            reuses+=hits
            reused_rows+=hits*p.verified
            usage[1+sum(j->1<<(j-1),p.columns;init=0)]+=1
        end
    end
    return (;version=2,programs,transferred,refinements,verified,reuses,reused_rows,aliases,usage)
end
