# A projection is local to the frozen policy rows and their requested Boolean
# answer. It cannot certify another reader, unseen inputs, or a permission.
# The incidence and every original event remain in the policy, even on success.

# The selected Boolean values themselves fit in a word for short keys.
# Encode by position in the selection, even when the source columns are
# far apart. Longer keys retain the complete tuple, without truncation.
function policy_representative!(prior::Dict{UInt64,Int},values,chosen,j)
    key=zero(UInt64)
    for i in chosen
        key=(key<<1) | UInt64(values[i])
    end
    return get!(prior,key,j)
end
policy_representative!(prior::Dict{Tuple,Int},values,chosen,j)=
    get!(prior,Tuple(values[i] for i in chosen),j)

# For these ordinary observations the JSON round trip only lowers tuples,
# field names and symbols. role_wire already performs exactly those steps.
# Keep the existing reader for custom encodings, floats and other atom types.
projection_wire_safe(::Union{Nothing,Bool,Int,UInt8,Symbol})=true
# Small exact counts may be held in BigInt fields. JSON lowers these to Int,
# whose signed decimal compute wire is identical. Keep large counts on the
# original path, including the parser's choice of numeric representation.
projection_wire_safe(n::BigInt)=typemin(Int)<=n<=typemax(Int)
projection_wire_safe(s::String)=isvalid(s)
projection_wire_safe(v::Union{Tuple,NamedTuple,Vector,BitVector})=all(projection_wire_safe,v)
projection_wire_safe(v::Dict{String})=all(isvalid,keys(v)) && all(projection_wire_safe,values(v))
projection_wire_safe(v)=false

function projection_digest(value)
    return projection_wire_safe(value) ? role_digest(value) : response_digest(value)
end

# Work is counted in visited rows and feature positions. Above this local
# allowance we keep every column and let the original solver proceed.
function policy_projection(samples,definitions,operands;limit=length(samples)*max(2*length(definitions)+1,4))
    n,width=length(samples),length(definitions)
    full=collect(1:width)
    length(operands)==n || throw(DimensionMismatch("One source per policy row"))
    strict_integer(limit) && limit>=0 || throw(ArgumentError("Invalid projection work limit"))
    input=projection_digest((;definitions,samples,operands))
    cuts=Vector{Int}[]
    sources=Tuple{Int,Int}[]
    work=0
    function finish(status,choice,work;pending=nothing)
        cover=bind_role_template(choice,sources)
        selected=status==:projected ? cover.selected : full
        return (;version=1,use=:synthesize_guard,domain=:observed_policy_rows,input,n,width,status,
            selected,deferred=setdiff(full,selected),cover,pending,work,limit)
    end
    n>0 && decided_constraint_rows(samples,width) ||
        return finish(:unreadable,minimal_distinction_cover(cuts;sources),work)
    memory=role_memory()
    cover=solve_distinction_cover(memory,cuts,sources)
    # Add only a collision known to survive the current projection. Each
    # added constraint retains all separating alternatives and both row ids.
    while true
        chosen=cover.selected
        prior=length(chosen)<=64 ? Dict{UInt64,Int}() : Dict{Tuple,Int}()
        pair=nothing
        for (j,s) in pairs(samples)
            cost=1+length(chosen)
            work+cost<=limit || return finish(:work_limit,cover,work;pending=(stage=:partition,row=j))
            work+=cost
            i=policy_representative!(prior,s.features,chosen,j)
            if samples[i].expected!=s.expected
                pair=(i,j)
                break
            end
        end
        isnothing(pair) && return finish(0<length(chosen)<width ? :projected : :unchanged,cover,work)
        work+width<=limit || return finish(:work_limit,cover,work;pending=(stage=:distinction,source=pair))
        work+=width
        a,b=pair
        push!(sources,pair)
        push!(cuts,Int[k for k in full if samples[a].features[k]!=samples[b].features[k]])
        cover=solve_distinction_cover(memory,cuts,sources)
        cover.status==:unseparated && return finish(:unseparated,cover,work)
    end
end

function projected_guard_request(names,samples,projection)
    if projection.status!=:projected
        return (;features=names,samples)
    end
    columns=projection.selected
    return (;features=names[columns],samples=[(;features=s.features[columns],s.expected) for s in samples])
end

"""Try the proved finite projection before the original grammar.

A worker giving no solution on the narrow grammar does not disprove a
different expression using other columns. Reopen the full vocabulary before
reading either held-out answer. Never retry on a failed held-out test.
"""
function policy_synthesis_request(solve,names,samples,definitions,operands)
    projection=policy_projection(samples,definitions,operands)
    projection.status in (:projected,:unchanged,:work_limit) ||
        error("Policy projection disagrees with the determined public relation")
    request=projected_guard_request(names,samples,projection)
    result=solve(request)
    function request_digest(reply,matrix)
        scope=get(reply,:requested_scope,nothing)
        if !isnothing(scope) && haskey(scope,"input_digest")
            scope["operation"]=="synthesize_guard" || error("Wrong policy solver operation")
            return scope["input_digest"]
        end
        return projection_digest(matrix)
    end
    original=request_digest(result,request)
    retry=retry_request=nothing
    status=result.value isa AbstractDict ? get(result.value,"status",nothing) : nothing
    if projection.status==:projected && result.execution_status=="completed" && status in ("unknown","no_solution")
        retry=Symbol(status)
        complete=(;features=names,samples)
        result=solve(complete)
        retry_request=request_digest(result,complete)
    end
    # Keep the exact request, including original feature numbers, recoverable
    # from the existing incidence without duplicating all Boolean rows.
    proof=(;projection...,request=original,retry,retry_request)
    grammar=isnothing(retry) ? request.features : names
    return (;result,proof,grammar)
end
