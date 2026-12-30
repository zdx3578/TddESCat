# Propose only operators that can lead to a required result within the
# remaining depth. Equal observations delay expansion, never merge definitions.
function reachable_reads(target,ops,depth)
    needs=[Set([target])]
    for _ in 1:depth
        inputs=copy(last(needs))
        for name in ops
            spec=ReadCatalog[name]
            spec.result in last(needs) && union!(inputs,spec.inputs)
        end
        push!(needs,inputs)
    end
    needs
end

struct ReadExample
    origin::String
    values::Dict{Symbol,ReadDatum}
    answer::Any
end

function synthesize_read(ports,target,examples;allowed=keys(ReadCatalog),depth=2,budget=512)
    haskey(ReadTypes,target) && depth>=0 && budget>0 || throw(ArgumentError("invalid read problem"))
    all(p->p.phase!=:after,ports) || throw(ArgumentError("answer slots are not predictors"))
    !isempty(examples) && allunique(e.origin for e in examples) &&
        all(e->!isempty(e.origin) && read_value_ok(target,e.answer),examples) ||
        throw(ArgumentError("incomplete or duplicate evidence"))
    graph=ReadGraph(ports...)
    ops=sort!(unique(collect(Symbol,allowed)))
    needs=reachable_reads(target,ops,depth)
    states=[ReadEvaluation(graph,e.values) for e in examples]
    answers=[e.answer for e in examples]
    groups=Dict{Tuple{Symbol,Tuple},Vector{Int}}()
    bykind=Dict{Symbol,Vector{Int}}()
    cost=Int[]
    solutions=Int[]
    first_conflict=Dict{Int,Tuple{String,Symbol}}()
    function examine(i,level)
        push!(cost,level)
        kind=graph.kinds[i]
        readings=Tuple(eval_node!(s,i) for s in states)
        key=(kind,readings)
        block=get!(groups,key,Int[])
        if isempty(block) && !all(isnothing,readings)
            push!(get!(bykind,kind,Int[]),i)
        end
        push!(block,i)
        kind==target || return
        witness=findfirst(j->isnothing(readings[j]) || readings[j]!=answers[j],eachindex(examples))
        if isnothing(witness)
            push!(solutions,i)
        else
            first_conflict[i]=(examples[witness].origin,isnothing(readings[witness]) ? :unknown : :disagrees)
        end
    end
    function answer(status)
        (;graph,solutions,first_conflict,status,cost,budget,classes=sort!(collect(values(groups));by=first),
            operations=length(graph.ops),executions=sum(s->length(s.table),states),
            support=sort!([e.origin for e in examples]))
    end
    for i in eachindex(graph.ports)
        examine(i,0)
    end
    !isempty(solutions) && return answer(:matched)
    for level in 1:depth
        available=Dict(t=>copy(ids) for (t,ids) in bykind)
        for name in ops
            spec=ReadCatalog[name]
            spec.result in needs[depth-level+1] &&
                all(t->haskey(available,t),spec.inputs) || continue
            for ids in Iterators.product((available[t] for t in spec.inputs)...)
                maximum(i->cost[i],ids)==level-1 || continue
                spec.symmetric && ids[1]>ids[2] && continue
                length(graph.ops)<budget || return answer(:incomplete)
                id=compose_read!(graph,name,ids...)
                id<=length(cost) || examine(id,level)
            end
        end
        !isempty(solutions) && return answer(:matched)
    end
    answer(:no_match)
end

# Alternatives hidden behind an earlier representative may separate at a
# new binding. Only expand ancestors of a solution, one value per distinct
# reading, within the depth at which the original search stopped.
function predictive_variants(fit,values,budget)
    group=Dict(i=>block for block in fit.classes for i in block)
    h=ReadGraph(fit.graph.ports...)
    state=ReadEvaluation(h,values)
    cache=Dict{Tuple{Int,Int},Vector{Int}}()
    remaining=Ref(budget)
    function variants(id,depth)
        get!(cache,(id,depth)) do
            unique_values=Dict{Any,Int}()
            for other in group[id]
                fit.cost[other]>depth && continue
                if other<=length(h.ports)
                    unique_values[eval_node!(state,other)]=other
                    continue
                end
                op,args=fit.graph.ops[other-length(h.ports)]
                choices=map(i->variants(i,depth-1),args)
                for operands in Iterators.product(choices...)
                    remaining[]-=1
                    remaining[]<0 && return Int[]
                    r=compose_read!(h,op,operands...)
                    unique_values[eval_node!(state,r)]=r
                end
                remaining[]<0 && return Int[]
            end
            sort!(collect(Base.values(unique_values)))
        end
    end
    root=first(fit.solutions)
    ids=variants(root,fit.cost[root])
    (;state,ids,complete=remaining[]>=0)
end

function predict_read(fit,values;budget=fit.budget,witnesses=false)
    # Preserve the exact programs at the point of divergence. A budget cut
    # can never become a claimed disagreement, even if two values were seen.
    function answer(known,value,reason,reads;variants=NamedTuple[])
        row=(;known,value,reason,reads)
        witnesses || return row
        (;row...,complete=reason in (:agreed,:split,:unknown),variants)
    end
    fit.status==:matched || return answer(false,nothing,fit.status,String[])
    budget>0 || throw(ArgumentError("empty prediction budget"))
    state,ids,complete=predictive_variants(fit,values,budget)
    reads=sort!(collect(state.sources))
    complete && !isempty(ids) || return answer(false,nothing,:incomplete,reads)
    candidates=Any[eval_node!(state,id) for id in ids]
    variants=NamedTuple[]
    if witnesses
        for (id,value) in zip(ids,candidates)
            part=read_slice(state.graph,[id])
            root=only(part.roots)
            row=evaluate_read(part.graph,root,values)
            row.value==value || error("Read slice changed its prediction")
            push!(variants,(;part.graph,root,value,row.reads,row.failures,support=copy(fit.support)))
        end
    end
    any(isnothing,candidates) && return answer(false,nothing,:unknown,reads;variants)
    all(==(first(candidates)),candidates) || return answer(false,nothing,:split,reads;variants)
    answer(true,first(candidates),:agreed,reads;variants)
end
