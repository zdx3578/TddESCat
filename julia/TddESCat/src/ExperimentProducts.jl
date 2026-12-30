# Search only after ordinary functions cannot cover the current command.
# Each input is a site (zero projects the click) or a composition with
# a proved earlier-occurrence relation (negative composition length).
# The reader identifier and the position of a row are never scalar inputs.
function earlier_parameters(shape,answers,depth)
    n=length(answers)
    cursor=collect(1:n+1)
    columns=NamedTuple[]
    for k in 1:depth
        for j in eachindex(cursor)
            iszero(cursor[j]) || (cursor[j]=shape.input[cursor[j]])
        end
        iszero(last(cursor)) && break
        col=Int[iszero(cursor[j]) ? -1 : answers[cursor[j]] for j in 1:n]
        push!(columns,(;column=col,current=answers[last(cursor)],sites=[-k]))
    end
    columns
end

function parameter_keys(ports,data,answers,inputs)
    n=length(answers)
    depth=-minimum(inputs;init=0)
    past=iszero(depth) ? nothing : earlier_parameters(derive_order(Native.CHANNEL[],n+1),answers,depth)
    cols=Vector{Int}[]
    target=Int[]
    for k in inputs
        if k<0
            -k<=length(past) || return nothing
            push!(cols,past[-k].column)
            push!(target,past[-k].current)
        else
            j=searchsortedfirst(ports,k)
            j<=length(ports) && ports[j]==k || return nothing
            push!(cols,data.columns[j])
            push!(target,data.current[j])
        end
    end
    (;keys=Vector{Int}[[col[i] for col in cols] for i in 1:n],target)
end

# If row j supports the new key, no read that differs there can
# participate. Even the entire remaining vocabulary cannot help if a
# conflicting pair survives. Conversely a separating subfamily gives an
# executable factor. At most n-1 strict partition refinements per row.
function supported_product(fields,answers,j,remaining)
    n=length(answers)
    ids=ones(Int,n)
    selected=Int[]
    while true
        pair=Native.fibre_conflict(ids,answers)
        isnothing(pair) && break
        a,b=pair
        found=0
        for (k,f) in pairs(fields)
            remaining[]<=0 && return nothing
            remaining[]-=1
            if f.column[j]==f.current && f.column[a]!=f.column[b]
                found=k
                break
            end
        end
        iszero(found) && return (;conflict=pair,selected=Int[])
        remaining[]<n && return nothing
        remaining[]-=n
        push!(selected,found)
        ids=Native.fibre_classes(ids,fields[found].column)
    end
    # Inclusion minimality only. Every survivor must have a deletion
    # counterexample even after all later deletions, checked by the backend.
    for pos in reverse(eachindex(selected))
        cost=n*(length(selected)-1)
        remaining[]<cost && return nothing
        remaining[]-=cost
        ids=ones(Int,n)
        for (i,k) in pairs(selected)
            i==pos || (ids=Native.fibre_classes(ids,fields[k].column))
        end
        isnothing(Native.fibre_conflict(ids,answers)) && deleteat!(selected,pos)
    end
    (;conflict=nothing,selected)
end

function product_stage!(fields,answers,exact,remaining,depth)
    rejected=NTuple{3,Int}[]
    solutions=NamedTuple[]
    seen=BitSet()
    complete=true
    for j in exact
        answers[j] in seen && continue
        r=supported_product(fields,answers,j,remaining)
        if isnothing(r)
            complete=false
            break
        end
        if !isnothing(r.conflict)
            push!(rejected,(j,r.conflict...))
            continue
        end
        chosen=fields[r.selected]
        push!(seen,answers[j])
        push!(solutions,(;row=j,inputs=Int[first(f.sites) for f in chosen],
            request=(;columns=Vector{Int}[f.column for f in chosen],
                     answers,query=Int[f.current for f in chosen])))
    end
    stage=(;depth,complete,rejected)
    (;stage,solutions)
end

function product_plan(classes,shape,answers,exact;budget=READ_BUDGET)
    remaining=Ref(budget)
    r=product_stage!(classes,answers,exact,remaining,0)
    stages=[r.stage]
    if r.stage.complete && isempty(r.solutions) && !isempty(exact)
        # A composition as deep as the last possible supporting row
        # has no defined value on that row or any earlier one.
        depth=maximum(exact)-1
        if depth>0
            cost=depth*(length(answers)+1)
            if remaining[]<cost
                push!(stages,(;depth,complete=false,rejected=NTuple{3,Int}[]))
                remaining[]=0
            else
                remaining[]-=cost
                extended=[classes;earlier_parameters(shape,answers,depth)]
                r=product_stage!(extended,answers,exact,remaining,depth)
                push!(stages,r.stage)
            end
        end
    end
    status=!last(stages).complete ? "incomplete" : isempty(exact) ? "missing" :
           isempty(r.solutions) ? "conflict" : length(r.solutions)>1 ? "split" : "defined"
    (;status,stages,spent=budget-remaining[],budget,solutions=r.solutions)
end

function product_definitions!(components,requests,canonical)
    plans=Union{Nothing,NamedTuple}[]
    probes=NamedTuple[]
    remaining=COMMAND_BUDGET
    for (q,s,w) in zip(requests,components.definitions,canonical)
        # The previous language supplies the same use. A disagreement is
        # already testable, adding more hypotheses cannot resolve it.
        if !isempty(applications(s,w.witness,w.operands,q.cold))
            push!(plans,nothing)
            continue
        end
        fields=components.inputs[q.indices].classes
        plan=product_plan(fields,components.geometry[length(q.answers)],q.answers,s.exact;
                          budget=min(remaining,READ_BUDGET))
        remaining-=plan.status=="incomplete" ? plan.budget : plan.spent
        push!(plans,plan)
        plan.status=="incomplete" || append!(probes,[x.request for x in plan.solutions])
    end
    replies=isempty(probes) ? NamedTuple[] : Native.structure_factors!(Native.CHANNEL[],probes)
    verified=Union{Nothing,NamedTuple}[]
    slot=0
    for (plan,s) in zip(plans,components.definitions)
        if isnothing(plan)
            push!(verified,nothing)
            continue
        end
        alternatives=NamedTuple[]
        if plan.status!="incomplete"
            for x in plan.solutions
                slot+=1
                proof=proved_factor(probes,replies,slot,s.exact)
                all(!isnothing,proof.deletions) && proof.status=="defined" && x.row in proof.eligible ||
                    error("Unsupported or redundant product")
                push!(alternatives,(;x.row,x.inputs,proof))
            end
        end
        push!(verified,(;plan.status,plan.budget,plan.spent,plan.stages,alternatives))
    end
    slot==length(probes)==length(replies) || error("Unbound finite product")
    verified
end
