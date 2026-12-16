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

# Each port/guard branch owns its own immutable body set. Ordinal, evidence
# and qualification stay local to an individual syntactic alternative.
struct DeclarationAlias
    definition::String
    qualification::String
    query_ref::String
    expression::Any
    reads::Any
    definition_reads::Any
end
struct ProjectedClaims <: AbstractVector{NamedTuple}
    bodies::Vector{NamedTuple}
    slots::Vector{Int}
    aliases::Vector{Union{Nothing,DeclarationAlias}}
    programs::Vector{NamedTuple}
end
ProjectedClaims()=ProjectedClaims(NamedTuple[],Int[],Union{Nothing,DeclarationAlias}[],NamedTuple[])
Base.size(c::ProjectedClaims)=size(c.slots)
Base.IndexStyle(::Type{ProjectedClaims})=IndexLinear()
function Base.getindex(c::ProjectedClaims,i::Int)
    q=c.bodies[c.slots[i]]
    a=c.aliases[i]
    isnothing(a) && return q
    return merge(q,(;a.definition,a.qualification,a.query_ref,a.expression,a.reads,a.definition_reads))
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
    for (i,q) in enumerate(c.bodies)
        c.bodies[i]=merge(q,(reads=augment(q.reads),))
    end
    for (i,a) in enumerate(c.aliases)
        isnothing(a) && continue
        c.aliases[i]=DeclarationAlias(a.definition,a.qualification,a.query_ref,a.expression,augment(a.reads),a.definition_reads)
    end
    return c
end

comparison_bodies(c)=c
comparison_bodies(c::ProjectedClaims)=c.bodies
function contested_claims(c,channels)
    return (q for q in c if q.channel in channels)
end
function contested_claims(c::ProjectedClaims,channels)
    relevant=map(q->q.channel in channels,c.bodies)
    return (c[i] for i in eachindex(c.slots) if relevant[c.slots[i]])
end
function declaration_summary(forecasts)
    programs=transferred=refinements=verified=aliases=0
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
            usage[1+sum(j->1<<(j-1),p.columns;init=0)]+=1
        end
    end
    return (;version=1,programs,transferred,refinements,verified,aliases,usage)
end
