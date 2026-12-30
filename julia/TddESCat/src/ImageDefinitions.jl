# Compile a partial factor through its observed image. No default case:
# even a total finite operation on the image has no value outside the image.
function finite_table(domain,values)
    length(domain)==length(values)>0 && allunique(domain) || error("Invalid finite image")
    index=Dict(k=>i for (i,k) in enumerate(domain))
    labels=unique(values)
    names=Dict(x=>j-1 for (j,x) in enumerate(labels))
    table=Int[names[v] for v in values]
    sig=finite_signature([2,length(domain),length(labels)],[2],[3],[[2,2,0,3,table...]])
    code=[(0,1,0,2),(1,1,0,3)]
    function execute(key)
        slot=get(index,key,0)
        iszero(slot) && return nothing
        labels[last(finite_expression(sig,code,[slot-1]))+1]
    end
    execute
end

function guarded_definition(request,proof)
    (;columns,answers,query)=request
    isempty(answers) && return nothing
    # A collision elsewhere leaves a legitimate restricted map on the
    # query fibre only. Never promote it to a function on the whole image.
    restricted=!isnothing(proof.conflict)
    restricted && isnothing(proof.local_value) && return nothing
    scope=restricted ? proof.support : eachindex(answers)
    reps=restricted ? [first(proof.support)] : proof.representatives
    key(i)=Int[col[i] for col in columns]
    domain=Vector{Int}[key(i) for i in reps]
    values=Int[answers[i] for i in reps]
    restricted || values==proof.factor || error("Changed finite image")
    execute=finite_table(domain,values)
    all(i->execute(key(i))==answers[i],scope) &&
        execute(query)==proof.local_value || error("Finite composition failed")
    (;domain,values,restricted)
end

# Turn the unsatisfied relation into an obligation for the caller. Native
# conflict pairs are row numbers. Only their incident evidence can be used
# as a counterexample. An absent key is never such a pair.
function finite_obstacle(status)
    status===:conflict && return (;reason="conflict",wake="distinguishing_input")
    status===:unexpressed && return (;reason="unexpressed",wake="new_expression")
    status===:outside && return (;reason="outside",wake="observed_fibre_or_test")
    status===:empty && return (;reason="missing",wake="eligible_evidence")
    status===:pending && return (;reason="incomplete",wake="remaining_budget")
    status===:defined && return nothing
    throw(ArgumentError("Unknown finite obstruction"))
end
