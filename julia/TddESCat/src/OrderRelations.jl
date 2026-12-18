# A finite correspondence is scoped to its two exact readings. Its rows are
# the declared universes, including members outside a predicate's extension.
struct OrderMapping
    left::String
    right::String
    pairs::Tuple
    source::String
end

function OrderMapping(a::OrderValue,b::OrderValue,rows;source="")
    function binding(row)
        row isa Union{Pair,Tuple,AbstractVector} && length(row)==2 || throw(ArgumentError("Expected a pair of domain members"))
        return (canonical_bytes(first(row)),canonical_bytes(last(row)))
    end
    bindings=Tuple(binding(row) for row in rows)
    return OrderMapping(canonical_bytes(order_material(a)),canonical_bytes(order_material(b)),bindings,source)
end

reverse_order_mapping(::Nothing)=nothing
reverse_order_mapping(m::OrderMapping)=OrderMapping(m.right,m.left,Tuple((v,k) for (k,v) in m.pairs),m.source)

function order_member_type(x)
    x isa Union{String,Bool,Int} && return typeof(x)
    x isa AbstractVector && !isempty(x) || return nothing
    parts=Tuple(order_member_type(y) for y in x)
    return any(isnothing,parts) ? nothing : parts
end

function order_map_table(m,op)
    table=Dict{String,String}()
    targets=Set{String}()
    for (k,v) in m.pairs
        (haskey(table,k) || v in targets) && return nothing
        x,y=parse_json(k),parse_json(v)
        ty=order_member_type(x)
        !isnothing(ty) && ty==order_member_type(y) || return nothing
        # Public incidence rows name the role and relation before the member.
        if op==:submap
            x isa AbstractVector && length(x)>=3 && x[1:2]==y[1:2] || return nothing
        end
        table[k]=v
        push!(targets,v)
    end
    return table
end

function map_order_members(v,table,op)
    result=String[]
    for member in v.known
        if op==:refines
            row=parse_json(member)
            row isa AbstractVector && length(row)==2 || return nothing
            input=get(table,canonical_bytes(first(row)),nothing)
            isnothing(input) && return nothing
            push!(result,canonical_bytes((parse_json(input),last(row))))
        elseif op==:transition_subset
            # A witnessed tuple retains its action. Map both readings by the
            # same correspondence so equality and repeated values survive.
            row=parse_json(member)
            row isa AbstractVector && length(row)==3 || return nothing
            x,y=(get(table,canonical_bytes(k),nothing) for k in row[2:3])
            (isnothing(x) || isnothing(y)) && return nothing
            push!(result,canonical_bytes((row[1],parse_json(x),parse_json(y))))
        else
            haskey(table,member) || return nothing
            push!(result,table[member])
        end
    end
    op in (:prefix,:subsequence) || sort!(result)
    return result
end

function mapped_dimension_order(a,b,mode,mapping;use=:recall)
    use in a.definition.uses && use in b.definition.uses || return order_proof(unknown_truth,:unsupported_use)
    !isempty(strip(a.domain)) && !isempty(strip(b.domain)) || return order_proof(unknown_truth,:missing_domain)
    a.definition==b.definition || return order_proof(unknown_truth,:incompatible_definition)
    op=dimension_comparator(a.definition,mode)
    isnothing(op) && return order_proof(unknown_truth,:undeclared_comparison)
    order_finite(a) && order_finite(b) || return order_proof(unknown_truth,:open_bounds)
    mapping isa OrderMapping && !isempty(strip(mapping.source)) && !isempty(mapping.pairs) ||
        return order_proof(unknown_truth,:missing_domain_map)
    mapping.left==canonical_bytes(order_material(a)) && mapping.right==canonical_bytes(order_material(b)) ||
        return order_proof(unknown_truth,:stale_domain_map)
    table=order_map_table(mapping,op)
    isnothing(table) && return order_proof(unknown_truth,:invalid_domain_map)
    result=if op==:simulates
        finite_simulation(a,b,table)
    else
        mapped=map_order_members(a,table,op)
        inverse=Dict(v=>k for (k,v) in table)
        (isnothing(mapped) || isnothing(map_order_members(b,inverse,op))) &&
            return order_proof(unknown_truth,:incomplete_domain_map)
        dimension_order(OrderValue(a.definition,b.domain,mapped,mapped),b,mode;use)
    end
    return order_proof(result.truth,result.reason,(;mapping.source,mapping.pairs,detail=result.witness))
end

"""Encode one finite labelled transition system with an explicit initial state.

Each state declares id, observation, terminal, enabled and transitions. Each
transition declares action, output and next. A closed reading requires a source
and explicit coverage of every enabled action, including all of its outcomes.
"""
function simulation_value(d::DimensionDefinition,domain,initial,states;source="",complete=false)
    d.comparison==:simulates || throw(ArgumentError("Expected a simulation dimension"))
    rows=[(;initial,states,source)]
    return order_value(d,domain,rows;possible=complete ? rows : nothing)
end

function simulation_graph(value)
    length(value.known)==1 || return nothing
    graph=parse_json(only(value.known))
    graph isa AbstractDict && get(graph,"states",nothing) isa AbstractVector || return nothing
    source=get(graph,"source",nothing)
    source isa String && !isempty(strip(source)) || return nothing
    initial=get(graph,"initial",nothing)
    !isnothing(order_member_type(initial)) || return nothing
    nodes=Dict{String,NamedTuple}()
    sorts=Dict{Symbol,Any}()
    function typed(role,member)
        signature=order_member_type(member)
        return !isnothing(signature) && get!(sorts,role,signature)==signature
    end
    for state in graph["states"]
        state isa AbstractDict && get(state,"terminal",nothing) isa Bool &&
            get(state,"enabled",nothing) isa AbstractVector &&
            get(state,"transitions",nothing) isa AbstractVector || return nothing
        typed(:state,get(state,"id",nothing)) && typed(:observation,get(state,"observation",nothing)) &&
            all(x->typed(:action,x),state["enabled"]) || return nothing
        id=canonical_bytes(state["id"])
        haskey(nodes,id) && return nothing
        enabled=Set(canonical_bytes.(state["enabled"]))
        length(enabled)==length(state["enabled"]) && (!state["terminal"] || isempty(enabled)) || return nothing
        transitions=Dict{Tuple{String,String},Set{String}}()
        seen=Set{String}()
        for edge in state["transitions"]
            edge isa AbstractDict && typed(:action,get(edge,"action",nothing)) &&
                typed(:output,get(edge,"output",nothing)) && typed(:state,get(edge,"next",nothing)) || return nothing
            action=canonical_bytes(edge["action"])
            push!(seen,action)
            key=(action,canonical_bytes(edge["output"]))
            push!(get!(Set{String},transitions,key),canonical_bytes(edge["next"]))
        end
        enabled==seen || return nothing
        nodes[id]=(;observation=canonical_bytes(state["observation"]),terminal=state["terminal"],transitions)
    end
    root=canonical_bytes(initial)
    haskey(nodes,root) && all(haskey(nodes,s) for n in values(nodes) for xs in values(n.transitions) for s in xs) ||
        return nothing
    return (;root,nodes,source,sorts)
end

function simulation_order(a,b;use=:recall)
    use in a.definition.uses && use in b.definition.uses || return order_proof(unknown_truth,:unsupported_use)
    !isempty(strip(a.domain)) && !isempty(strip(b.domain)) || return order_proof(unknown_truth,:missing_domain)
    a.domain==b.domain || return order_proof(unknown_truth,:missing_domain_map)
    a.definition==b.definition || return order_proof(unknown_truth,:incompatible_definition)
    a.definition.comparison==:simulates || return order_proof(unknown_truth,:undeclared_comparison)
    return finite_simulation(a,b,nothing)
end

# Greatest forward simulation. For each reachable pair, every concrete edge
# needs at least one surviving successor with the same action and output.
# A cycle may justify itself only if all its other obligations survive too.
function finite_simulation(a,b,table)
    order_finite(a) && order_finite(b) || return order_proof(unknown_truth,:open_bounds)
    left,right=simulation_graph(a),simulation_graph(b)
    (isnothing(left) || isnothing(right)) && return order_proof(unknown_truth,:incomplete_simulation)
    all(k->left.sorts[k]==right.sorts[k],intersect(keys(left.sorts),keys(right.sorts))) ||
        return order_proof(unknown_truth,:incompatible_label_types)
    if !isnothing(table)
        for (graph,labels) in ((left,keys(table)),(right,Set(values(table)))), node in values(graph.nodes)
            node.observation in labels && all(k->last(k) in labels,keys(node.transitions)) ||
                return order_proof(unknown_truth,:incomplete_domain_map)
        end
    end
    image(x)=isnothing(table) ? x : table[x]
    root=(left.root,right.root)
    queue=[root]
    seen=Set(queue)
    failed=Set{typeof(root)}()
    dependencies=Dict{typeof(root),Vector{Int}}()
    obligations=NamedTuple[]
    counts=Int[]
    failures=NamedTuple[]
    function reject!(pair,reason)
        pair in failed && return
        push!(failed,pair)
        push!(failures,(;pair,reason))
    end
    for pair in queue
        x,y=left.nodes[first(pair)],right.nodes[last(pair)]
        if image(x.observation)!=y.observation || x.terminal!=y.terminal
            reject!(pair,:different_observation)
            continue
        end
        for key in sort!(collect(keys(x.transitions)))
            action,output=key
            matches=get(y.transitions,(action,image(output)),nothing)
            if isnothing(matches)
                reject!(pair,(;action,output))
                break
            end
            for next in sort!(collect(x.transitions[key]))
                push!(obligations,(;pair,action,output,next))
                push!(counts,length(matches))
                for target in sort!(collect(matches))
                    child=(next,target)
                    push!(get!(Vector{Int},dependencies,child),length(counts))
                    if child ∉ seen
                        push!(seen,child)
                        push!(queue,child)
                    end
                end
            end
        end
    end
    for rejection in failures
        for i in get(dependencies,rejection.pair,())
            counts[i]-=1
            counts[i]==0 && reject!(obligations[i].pair,obligations[i])
        end
    end
    sources=(left.source,right.source)
    root in failed && return order_proof(disproven,:simulation_counterexample,(;sources,root,failures))
    return order_proof(proven,:simulates,(;sources,root,relation=filter(p->p ∉ failed,queue)))
end
