include("TemporalCoverage.jl")

# A relation is a set of complete assignments, never a product of its marginals.
# Each constraint names bound columns. Missing values cannot prove a conflict.
function order_constraints(distinct,constraints)
    rules=Tuple[(:different,String(a),String(b)) for (a,b) in distinct]
    arity=(different=2,equal=2,less=2,at_most=2,difference=3,overlap=6,covers=2,deadline=2,time_margin=3)
    for rule in constraints
        !isempty(rule) && first(rule) isa Symbol && (get(arity,first(rule),-1)==length(rule)-1 ||
            first(rule)==:overlap && length(rule)==3) ||
            throw(ArgumentError("Unknown order constraint or arity"))
        push!(rules,(first(rule),String.(Base.tail(Tuple(rule)))...))
    end
    return unique(rules)
end

# Julia compares Bool and Int numerically. Public bindings distinguish them,
# including nested values in role assignments and lookup tables.
order_binding_key(x)=canonical_bytes(x)
order_binding_equal(a,b)=order_binding_key(a)==order_binding_key(b)

# A missing column imposes no constraint. A null in a declared column denotes
# a present role with unknown identity. Structural absence is an explicit value.
absent_role()=Dict("role_state"=>"absent")
is_absent_role(x)=x isa AbstractDict && x==absent_role()
bound_row(r)=all(!isnothing,values(r))
function compatible_binding(a,b)
    isnothing(a) && return !is_absent_role(b)
    isnothing(b) && return !is_absent_role(a)
    return order_binding_equal(a,b)
end

function constraint_truth(row,rule)
    op=first(rule)
    names=Base.tail(rule)
    all(k->haskey(row,k) && !isnothing(row[k]),names) || return unknown_truth
    a,b=map(k->row[k],names[1:2])
    if op in (:equal,:different)
        return (order_binding_equal(a,b)==(op==:equal)) ? proven : disproven
    end
    if op in (:covers,:deadline,:time_margin) || op==:overlap && length(names)==2
        answer=temporal_reading(a,b)
        op==:time_margin || return getproperty(answer,op)
        expected=row[names[3]]
        strict_integer(expected) && !isnothing(answer.margin) || return unknown_truth
        return answer.margin==expected ? proven : disproven
    end
    strict_integer(a) && strict_integer(b) || return unknown_truth
    if op==:overlap
        # Both intervals are closed. Different clocks require an explicit
        # translation before comparing the timestamps.
        c,d,t,u=map(k->row[k],names[3:end])
        time_label(t) && order_binding_equal(t,u) && strict_integer(c) && strict_integer(d) && a<=b && c<=d || return unknown_truth
        return max(a,c)<=min(b,d) ? proven : disproven
    elseif op==:difference
        c=row[names[3]]
        strict_integer(c) || return unknown_truth
        return big(a)-big(b)==c ? proven : disproven
    end
    return (op==:less ? a<b : a<=b) ? proven : disproven
end

function assignment_truth(row,rules)
    complete=true
    for rule in rules
        result=constraint_truth(row,rule)
        result==disproven && return disproven
        complete &= result==proven
    end
    return complete ? proven : unknown_truth
end

# Index shared columns before combining rows. The final check also covers
# optional columns which do not occur in the intersection of the schemas.
function order_join(factors,rules)
    frontier=Dict{String,Any}[Dict{String,Any}()]
    work=0
    for (i,factor) in pairs(factors)
        isempty(factor.rows) && return (;rows=Dict{String,Any}[],failed=i,work)
        previous=Set(keys(first(frontier)))
        for r in frontier
            intersect!(previous,keys(r))
            isempty(previous) && break
        end
        for r in factor.rows
            intersect!(previous,keys(r))
            isempty(previous) && break
        end
        # Index only fully bound columns. Nulls can match a known identity
        # in the possible join but can never enter the definite join.
        shared=sort!([k for k in previous if all(r->!isnothing(r[k]),frontier) &&
            all(r->!isnothing(r[k]),factor.rows)])
        key(r)=Tuple(order_binding_key(r[k]) for k in shared)
        by_key=Dict{Tuple,Vector{Int}}()
        for (n,r) in pairs(factor.rows)
            push!(get!(Vector{Int},by_key,key(r)),n)
        end
        joined=Dict{String,Any}[]
        for left in frontier, n in get(by_key,key(left),())
            right=factor.rows[n]
            work+=1
            all(!haskey(left,k) || compatible_binding(left[k],v) for (k,v) in right) || continue
            row=mergewith((a,b)->isnothing(a) ? b : a,left,right)
            assignment_truth(row,rules)==disproven || push!(joined,row)
        end
        isempty(joined) && return (;rows=joined,failed=i,work)
        frontier=unique!(order_binding_key,joined)
    end
    return (;rows=frontier,failed=nothing,work)
end

"""Prove containment in a finite joint domain including correlated, derived and temporal conditions."""
function compare_joint_scopes(left,right;domain,columns,left_rules=(),right_rules=(),
        left_complete=true,right_complete=true)
    keys=String.(collect(columns))
    !isempty(keys) && allunique(keys) || throw(ArgumentError("Expected unique joint columns"))
    d=DimensionDefinition(:joint,:assignment,"tuple";comparison=:subset,
        program=(op="joint",columns=keys))
    function bounds(rows,constraints,complete)
        rules=order_constraints((),constraints)
        known,possible=String[],String[]
        for r in rows
            truth=assignment_truth(r,rules)
            truth==disproven && continue
            if !all(k->haskey(r,k) && !isnothing(r[k]),keys)
                complete=false
                continue
            end
            value=canonical_bytes([r[k] for k in keys])
            push!(possible,value)
            truth==proven && push!(known,value)
        end
        return OrderValue(d,domain,sort!(unique!(known)),complete ? sort!(unique!(possible)) : nothing)
    end
    return compare_dimension_scopes(bounds(left,left_rules,left_complete),bounds(right,right_rules,right_complete))
end

"""Double derivation on an explicitly scoped object/attribute slice.
Unknown membership produces two bounds, never a closed-world negative."""
function order_closure(objects,attributes,seed;closed=false)
    columns=Set(attributes)
    wanted=Set(seed)
    issubset(wanted,columns) || throw(ArgumentError("Attribute outside slice"))
    certain=String[]
    possible=String[]
    for (id,row) in objects
        all(v->v in (proven,unknown_truth,disproven),values(row)) || throw(ArgumentError("Expected three-valued membership"))
        all(c->get(row,c,unknown_truth)==proven,wanted) && push!(certain,id)
        all(c->get(row,c,unknown_truth)!=disproven,wanted) && push!(possible,id)
    end
    lower=closed ? Set(c for c in columns if all(i->get(objects[i],c,unknown_truth)==proven,possible)) : Set{eltype(columns)}()
    union!(lower,wanted)
    upper=Set(c for c in columns if all(i->get(objects[i],c,unknown_truth)!=disproven,certain))
    return (;certain=sort!(certain),possible=sort!(possible),lower=sort!(collect(lower)),upper=sort!(collect(upper)),
        complete=closed && certain==possible && lower==upper)
end

include("ExtentInversion.jl")

"""A column may be skipped only for the specified readers of this closed slice.
Retain source row indices and the dependencies that reopen the proof."""
function projection_proof(rows,keep,readers;closed=false,reads=String[])
    !isempty(readers) && allunique(keep) && allunique(readers) || throw(ArgumentError("Invalid projection"))
    groups=Dict{String,Vector{Int}}()
    dependencies=sort!(unique(String[reads...]))
    complete=closed && !isempty(dependencies)
    for (i,r) in pairs(rows)
        if !all(k->haskey(r,k) && !isnothing(r[k]),(keep...,readers...))
            complete=false
            continue
        end
        key=canonical_bytes([r[k] for k in keep])
        ids=get!(Vector{Int},groups,key)
        for reader in readers
            isempty(ids) && break
            !order_binding_equal(rows[first(ids)][reader],r[reader]) &&
                return (;truth=disproven,reason=:reader_disagrees,witness=(first(ids),i,reader),groups,dependencies)
        end
        push!(ids,i)
    end
    return (;truth=complete ? proven : unknown_truth,reason=complete ? :preserved : :open_slice,
        witness=nothing,groups,dependencies)
end
