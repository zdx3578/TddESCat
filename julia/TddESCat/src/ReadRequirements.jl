# An already executed reader supplies columns of its result sort. A fresh
# requirement is the failed map on exactly those columns and observed rows.
# Two further layers are finite. Only the first depth with a solution counts.
# Terms with equal columns share the work, but never lose their aliases.
struct RequirementEdge
    op::Union{Nothing,Symbol}
    site::Int
    inputs::Vector{Vector{Int}}
    diagonal::Bool
    count::BigInt
end

mutable struct RequirementClass
    column::Vector{Any}
    paths::Vector{RequirementEdge}
    count::BigInt
end

struct RequirementLimit <: Exception end

mutable struct RequirementWork
    limit::Int
    spent::Int
    calls::Int
    nodes::Vector{RequirementClass}
end

function charge_requirement!(w,n=1)
    n<=w.limit-w.spent || throw(RequirementLimit())
    w.spent+=n
end

function add_requirement!(w,byvalue,column,edge)
    i=get!(byvalue,column) do
        push!(w.nodes,RequirementClass(column,RequirementEdge[],big(0)))
        length(w.nodes)
    end
    push!(w.nodes[i].paths,edge)
    w.nodes[i].count+=edge.count
    i
end

# For symmetric calls within a class keep unordered pairs with replacement.
# All other input combinations are represented as products of disjoint sets.
function requirement_edge(w,op,inputs)
    diagonal=ReadCatalog[op].symmetric && inputs[1]==inputs[2]
    n=if diagonal
        m=w.nodes[only(inputs[1])].count
        m*(m+1)÷2
    else
        prod(sum(w.nodes[j].count for j in slot) for slot in inputs)
    end
    RequirementEdge(op,-1,inputs,diagonal,n)
end

struct RequirementHole end
struct RequirementProbe
    graph::ReadGraph
    root::Int
    cache::Dict{Tuple,Tuple{Int,Any}}
end
function RequirementProbe(op::Symbol)
    g=ReadGraph([ReadPort(Symbol("x",i),t) for (i,t) in pairs(ReadCatalog[op].inputs)]...)
    root=compose_read!(g,op,eachindex(g.ports)...)
    RequirementProbe(g,root,Dict{Tuple,Tuple{Int,Any}}())
end

# Only the interpreter decides which argument is needed next. In particular,
# neither a missing unused branch nor an unchosen value is a veto.
function required_argument!(w,probe,args)
    get!(probe.cache,args) do
        w.calls+=1
        data=Dict{Symbol,ReadDatum}()
        for (port,value) in zip(probe.graph.ports,args)
            value isa RequirementHole || (data[port.name]=ReadDatum(value,:before,String(port.name)))
        end
        result=evaluate_read(probe.graph,probe.root,data)
        unbound=findfirst(f->last(f)==:unbound,result.failures)
        isnothing(unbound) ? (0,result.value) : (first(result.failures[unbound]),nothing)
    end
end

function constrain_requirement!(w,next,probe,box,i,goal,args)
    charge_requirement!(w)
    slot,value=required_argument!(w,probe,args)
    if slot==0
        (isnothing(goal) || isequal(goal,value)) && push!(next,(;box,value))
        return
    end
    # Split by values only on the demanded row and retain all tied producers.
    sets=Dict{Any,Vector{Int}}()
    charge_requirement!(w,length(box[slot]))
    for j in box[slot]
        key=w.nodes[j].column[i]
        push!(get!(Vector{Int},sets,key),j)
    end
    for x in sort!(collect(keys(sets));by=key->first(sets[key]))
        child=copy(box)
        child[slot]=sets[x]
        constrain_requirement!(w,next,probe,child,i,goal,Base.setindex(args,x,slot))
    end
end

function requirement_root!(w,found,op,choices,answers)
    probe=RequirementProbe(op)
    empty=ntuple(_->RequirementHole(),length(choices))
    function consider(box)
        pending=NamedTuple[(;box,value=nothing)]
        for i in 1:length(answers)+1
            goal=i<=length(answers) ? answers[i] : nothing
            next=NamedTuple[]
            for p in pending
                constrain_requirement!(w,next,probe,p.box,i,goal,empty)
            end
            isempty(next) && return
            pending=next
        end
        for hit in pending
            row=Vector{Any}(answers)
            push!(row,hit.value)
            add_requirement!(w,found,row,requirement_edge(w,op,hit.box))
        end
    end
    if ReadCatalog[op].symmetric
        for j in choices[1],k in choices[2]
            k<j || consider([[j],[k]])
        end
    else
        consider(choices)
    end
end

# Invert only outputs of operators reachable from the actual caller. Primitive
# columns are bound by their observed signatures, not by address multiplicity.
function requirement_search!(w,input)
    (;result,sites,training,responses,current)=input
    raw=Dict{Vector{Any},Int}()
    for i in eachindex(sites)
        charge_requirement!(w,length(responses)+1)
        data=Vector{Any}(training[i])
        push!(data,current[i])
        add_requirement!(w,raw,data,RequirementEdge(nothing,sites[i],Vector{Int}[],false,big(1)))
    end
    roots=sort!(collect(values(raw)))
    matches(ids)=filter(k->all(i->isequal(w.nodes[k].column[i],responses[i]),eachindex(responses)),ids)
    direct=matches(roots)
    steps=NamedTuple[]
    !isempty(direct) && return (;roots=direct,steps,depth=0,classes=length(raw))

    suppliers=Dict{Symbol,Vector{Symbol}}()
    for name in sort!(collect(keys(ReadCatalog)))
        spec=ReadCatalog[name]
        all(==(result),spec.inputs) && push!(get!(Vector{Symbol},suppliers,spec.result),name)
    end
    goals=sort!([name for (name,r) in ReadCatalog if r.result==result &&
        all(t->t==result || haskey(suppliers,t),r.inputs)])
    available=Dict(result=>roots)
    for kind in unique(collect(Iterators.flatten(ReadCatalog[name].inputs for name in goals)))
        intermediates=Dict{Vector{Any},Int}()
        for op in get(suppliers,kind,())
            probe=RequirementProbe(op)
            spec=ReadCatalog[op]
            start=w.spent
            for args in Iterators.product((roots for _ in spec.inputs)...)
                spec.symmetric && args[1]>args[2] && continue
                charge_requirement!(w,length(responses)+1)
                column=Any[]
                for i in 1:length(responses)+1
                    value=map(k->w.nodes[k].column[i],args)
                    slot,x=required_argument!(w,probe,value)
                    slot==0 || error("Unbound typed premise")
                    push!(column,x)
                end
                edge=requirement_edge(w,op,[[k] for k in args])
                add_requirement!(w,intermediates,column,edge)
            end
            push!(steps,(;op,spec.inputs,result=kind,depth=1,spent=w.spent-start))
        end
        ids=sort!(collect(values(intermediates)))
        if kind==result
            hits=matches(ids)
            !isempty(hits) && return (;roots=hits,steps,depth=1,classes=length(raw))
        end
        available[kind]=[get(available,kind,Int[]);ids]
    end

    found=Dict{Vector{Any},Int}()
    for op in goals
        start=w.spent
        spec=ReadCatalog[op]
        choices=[available[t] for t in spec.inputs]
        requirement_root!(w,found,op,choices,responses)
        push!(steps,(;op,spec.inputs,result,depth=2,spent=w.spent-start))
    end
    (;roots=sort!(collect(values(found))),steps,depth=2,classes=length(raw))
end

# Reconstruct any one expression by a one-based rank. No product of alias
# lists is expanded. A diagonal is a triangular, not a rectangular, index.
function requirement_path(nodes,options,n,sites)
    for i in options
        if n>nodes[i].count
            n-=nodes[i].count
            continue
        end
        for edge in nodes[i].paths
            if n>edge.count
                n-=edge.count
                continue
            end
            if isnothing(edge.op)
                edge.site in sites || push!(sites,edge.site)
                return edge.site
            end
            ranks=BigInt[]
            if edge.diagonal
                b=(isqrt(8*(n-1)+1)+1)÷2
                append!(ranks,(n-b*(b-1)÷2,b))
            else
                for slot in edge.inputs
                    width=sum(nodes[j].count for j in slot)
                    q,r=divrem(n-1,width)
                    push!(ranks,r+1)
                    n=q+1
                end
            end
            return (;edge.op,children=[requirement_path(nodes,ids,r,sites) for (ids,r) in zip(edge.inputs,ranks)])
        end
    end
    throw(ArgumentError("No such read derivation"))
end

"""Restore a typed graph, physical source sites and evidence ids for any tied solution."""
function read_requirement_variant(plan,index::Integer,ordinal::Integer)
    plan.complete && !(index isa Bool || ordinal isa Bool) && index in eachindex(plan.roots) && ordinal>0 ||
        throw(ArgumentError("Incomplete or unavailable read requirement"))
    k=plan.roots[index]
    target=plan.nodes[k]
    sites=Int[]
    tree=requirement_path(plan.nodes,(k,),big(ordinal),sites)
    sort!(sites)
    graph=ReadGraph([ReadPort(Symbol("r",i),plan.input.result) for i in eachindex(sites)]...)
    function bind(part)
        part isa Int && return searchsortedfirst(sites,part)
        compose_read!(graph,part.op,map(bind,part.children)...)
    end
    root=bind(tree)
    graph.kinds[root]==plan.input.result || error("Reconstructed a different read sort")
    (;value=last(target.column),graph,root,sites,support=copy(plan.support),count=target.count)
end

"""
    solve_read_requirements(result, sites, training, responses, current, sources;
                            budget=65536, excluded=Int[])

Use the original reader's observed scalar result sort and columns. Column j
belongs to sites[j], row i to sources[i]. Supply the current inputs separately
in current[j]. Recover at most two more levels from the installed catalogue.
Only :agreed with complete=true supplies a value. The work limit covers
input cells, primitive cells, and the restricted domains visited by a probe.
"""
function solve_read_requirements(result::Symbol,sites,training,responses,current,sources;
                                 budget=65536,excluded=Int[])
    haskey(ReadTypes,result) && budget isa Int && budget>0 ||
        throw(ArgumentError("Invalid read requirement"))
    length(training)==length(sites)==length(current) && length(sources)==length(responses) &&
        allunique(sources) && all(s->s isa String && !isempty(s),sources) &&
        allunique(sites) && all(s->s isa Int && s>=0,sites) &&
        allunique(excluded) && all(k->k isa Int,excluded) && issubset(excluded,sites) ||
        throw(ArgumentError("Unbound requirement support"))
    denied=Set{Int}(excluded)
    kept=Int[j for j in eachindex(sites) if sites[j] ∉ denied]
    support=String[s for s in sources]
    # Check the lower bound before reading an oversized set of columns.
    # A vetoed port is never dereferenced, including during validation.
    limit=length(kept)>budget÷(length(support)+1)
    valid(x)=isnothing(x) || (x isa Union{Int,Bool} && read_value_ok(result,x))
    input=if !limit
        all(valid,responses) && all(kept) do j
            c=training[j]
            (c isa AbstractVector || c isa Tuple) && length(c)==length(support) &&
                all(valid,c) && valid(current[j])
        end || throw(ArgumentError("Invalid requirement column"))
        (;result,sites=Int[sites[j] for j in kept],training=[collect(training[j]) for j in kept],
          responses=collect(responses),current=[current[j] for j in kept],sources=copy(support))
    end
    w=RequirementWork(budget,0,0,RequirementClass[])
    function finish(status;rows=nothing)
        complete=!isnothing(rows)
        roots=complete ? rows.roots : Int[]
        nodes=complete ? w.nodes : RequirementClass[]
        steps=complete ? rows.steps : NamedTuple[]
        work=(;budget,w.spent,w.calls,columns=length(kept),classes=complete ? rows.classes : nothing,
            depth=complete ? rows.depth : nothing,solutions=complete ? sum((nodes[k].count for k in roots);init=big(0)) : nothing)
        value=status==:agreed ? last(nodes[only(roots)].column) : nothing
        plan=(;status,complete,value,steps,support,work,input,roots,nodes)
        variants=NamedTuple[read_requirement_variant(plan,i,1) for i in eachindex(roots)]
        (;plan...,variants)
    end
    limit && return finish(:incomplete)
    (isempty(support) || isempty(kept) || any(isnothing,responses)) && return finish(:unknown)
    rows=try
        requirement_search!(w,input)
    catch err
        err isa RequirementLimit || rethrow()
        return finish(:incomplete)
    end
    key(k)=last(w.nodes[k].column)
    sort!(rows.roots;by=k->(isnothing(key(k)),key(k)))
    status=isempty(rows.roots) ? :no_match : any(i->isnothing(key(i)),rows.roots) ? :unknown :
        length(rows.roots)==1 ? :agreed : :split
    finish(status;rows)
end

"""Solve again on the frozen request with one more address unavailable."""
function remask_read_requirements(plan,site::Int;budget=plan.work.budget)
    x=plan.input
    isnothing(x) && throw(ArgumentError("Unbound columns after a budget cut"))
    solve_read_requirements(x.result,x.sites,x.training,x.responses,x.current,x.sources;budget,excluded=[site])
end
