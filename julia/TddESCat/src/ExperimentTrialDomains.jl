# All inclusion-minimal descriptions of the same observed fibre have
# to admit a previously unseen row. No transversal enumeration is needed.
# For each outside row, retain the fields by which it can be rejected.
# A field occurs in some minimal cover iff it belongs to a minimal edge:
# select only that field on the edge and all fields outside, then shrink.
function minimal_edge_union(edges)
    rows=BitSet[]
    for e in sort(edges;by=length)
        isempty(e) && error("Inseparable trial domain")
        any(u->issubset(u,e),rows) || push!(rows,e)
    end
    foldl(union!,rows;init=BitSet())
end

function fibre_guard(fields,term,n)
    table=term.program
    keys=only(table.body.domain)
    lookup=Dict(first(f.sites)=>i for (i,f) in pairs(fields))
    columns=Int[lookup[k] for k in table.input]
    keys==Int[fields[i].current for i in columns] || error("Detached trial input")
    matches(i,j)=fields[j].column[i]==fields[j].current
    accepted=Int[i for i in 1:n if all(j->matches(i,j),columns)]
    !isempty(term.support) && issubset(term.support,accepted) || error("Missing trial fibre")
    usable=Int[j for j in eachindex(fields) if all(i->matches(i,j),accepted)]
    denied=setdiff(collect(1:n),accepted)
    edges=BitSet[BitSet(j for j in usable if !matches(i,j)) for i in denied]
    required=minimal_edge_union(edges)
    issubset(columns,required) || error("Redundant original test description")
    inputs=Int[first(fields[j].sites) for j in required]
    target=Int[fields[j].current for j in required]
    (;accepted,inputs,target)
end

function trial_guards!(scope,challenge,components,ports,q,remaining)
    terms=if !isnothing(scope) && scope.status=="tested"
        scope.programs
    elseif !isnothing(challenge) && challenge.status=="checked" && challenge.origins
        challenge.programs
    else
        return nothing
    end
    isempty(terms) && return nothing
    n=length(q.answers)
    # Include pairwise row containment, never the number of descriptions.
    spent=length(terms)*(n+1)^2*(length(ports)+n)
    spent>remaining[] && return (;status="incomplete",spent=0)
    remaining[]-=spent
    fields=trial_fields(components,ports,q)
    guards=[fibre_guard(fields,t,n) for t in terms]
    (;status="checked",spent,guards)
end

function guard_status(guard,ports,data,answers)
    (length(answers)+1)*length(guard.inputs)>READ_BUDGET && return "deferred"
    actual=parameter_keys(ports,data,answers,guard.inputs)
    isnothing(actual) && return "missing"
    actual.target==guard.target ? "usable" : "diverged"
end

function trial_fields(components,ports,q)
    data=components.inputs[q.indices].data
    n=length(q.answers)
    fields=NamedTuple[(;column=data.columns[i],current=data.current[i],sites=[k]) for (i,k) in pairs(ports)]
    append!(fields,earlier_parameters(components.geometry[n],q.answers,n-1))
end
