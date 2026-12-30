# A click is evaluated against the same ordered model catalogue as all
# other clicks of this ranking. The only shared input is the list of
# immutable version names. A later arbitration or supplement has its own
# catalogue. A nonempty demand (even with zero declarations) stays local.
struct RankingAttempts <: AbstractVector{NamedTuple}
    versions::Vector{String}
    has_demand::Bool
    slots::Vector{Int}
    rows::Vector{NamedTuple}
end

function ranking_attempts(columns,code,n,has_demand)
    names=get!(columns,code) do
        Vector{String}(undef,n)
    end
    length(names)==n || error("Changed ranking model count")
    RankingAttempts(names,has_demand,Int[],NamedTuple[])
end

function bind_attempt!(groups::RankingAttempts,i,version)
    names=groups.versions
    if isassigned(names,i)
        names[i]==version || error("Changed ranking model order")
    else
        names[i]=version
    end
    nothing
end

Base.size(x::RankingAttempts)=size(x.versions)
Base.IndexStyle(::Type{RankingAttempts})=IndexLinear()
function Base.getindex(x::RankingAttempts,i::Int)
    version=x.versions[i]
    k=searchsortedfirst(x.slots,i)
    if k<=length(x.slots) && x.slots[k]==i
        return x.rows[k]
    end
    row=(;version,attempted=0,active=0,withdrawn=0,dormant=0,protected=0,programs=0,aliases=0)
    x.has_demand ? merge(row,(demand=nothing,)) : row
end

# Logical consumers can still read and serialize every ordinal. A reader
# interested only in charges cannot find a charge at an omitted zero row.
recorded_attempts(rows)=rows
recorded_attempts(rows::RankingAttempts)=rows.rows
recorded_attempt_pairs(rows)=pairs(rows)
recorded_attempt_pairs(rows::RankingAttempts)=zip(rows.slots,rows.rows)

function save_attempt!(groups::RankingAttempts,i,row)
    groups.versions[i]==row.version && haskey(row,:demand)==groups.has_demand ||
        error("Changed declaration row version")
    if row.attempted===row.active===row.withdrawn===row.dormant===row.protected===row.programs===row.aliases===0 &&
            isnothing(get(row,:demand,nothing))
        return groups
    end
    isempty(groups.slots) || i>last(groups.slots) || error("Repeated declaration row")
    push!(groups.slots,i)
    push!(groups.rows,row)
    groups
end
save_attempt!(groups,i,row)=push!(groups,row)
