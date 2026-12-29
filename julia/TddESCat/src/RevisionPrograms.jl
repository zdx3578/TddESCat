# Runtime terms contain only typed references to the frozen request. Slot zero
# is a previous key. Subsequent slots are projections available at issue time.
# A learned term cannot invoke Julia, dispatch, assign credit or read a receipt.
const REVISION_SIGNATURE=Dict(
    "read"=>primitive(["Visible"],"Key"),
    "join"=>primitive(["Key","Key"],"Key"),
    "edit"=>primitive(["Key","Key"],"Edit"))
const REVISION_SCHEMES=(:cata,:para,:histo,:zygo,:ana,:apo,:futu,:hylo,:chrono)

revision_sorts(n)=n>0 ? ["Key";fill("Visible",n-1)] : throw(ArgumentError("Empty revision interface"))
revision_term(old,ports)=foldl((x,i)->Call("join",x,Call("read",Slot(i))),ports;init=old)

# A port-labelled finite acyclic graph, in dependency order. Identical subterms
# are shared, references are not references to the same-printed literal.
function revision_graph!(nodes,table,root,width)
    seen=Base.IdSet()
    function visit(t)
        if t isa Slot
            t.index<width || throw(ArgumentError("Unknown or posterior revision port"))
            name=:input
            slot=t.index
            args=Int[]
            sort=iszero(slot) ? "Key" : "Visible"
        elseif t isa Call && t.name in ("read","join")
            spec=REVISION_SIGNATURE[t.name]
            length(t.children)==length(spec.inputs) && t ∉ seen ||
                throw(ArgumentError("Invalid revision graph"))
            push!(seen,t)
            args=Int[visit(x) for x in t.children]
            delete!(seen,t)
            [nodes[i].sort for i in args]==spec.inputs ||
                throw(ArgumentError("Reordered or incompatible revision ports"))
            name=Symbol(t.name)
            slot=-1
            sort=spec.output
        else
            throw(ArgumentError("Unsafe revision instruction"))
        end
        get!(table,(name,slot,Tuple(args))) do
            push!(nodes,(;name,slot,args,sort))
            length(nodes)
        end
    end
    index=visit(root)
    nodes[index].sort=="Key" || throw(ArgumentError("Wrong revision result"))
    index
end

function revision_subgraph(nodes,root)
    vertices=BitSet([root])
    edges=NTuple{3,Int}[]
    for i in root:-1:1
        i in vertices || continue
        for (port,j) in pairs(nodes[i].args)
            push!(vertices,j)
            push!(edges,(i,port,j))
        end
    end
    (;vertices=collect(vertices),edges)
end

"""Double pushout on finite ordered-port DAGs with injective inclusions.

All outside nodes are fixed pointwise. The only boundary edges that can
affect the pushout complement are the incoming references of the redex.
The two unions below are pushouts in the common tagged coordinate space.
"""
function revision_pushouts(old,new,width;external=Int[],identify=Pair{Int,Int}[])
    nodes=NamedTuple[]
    table=Dict{Tuple,Int}()
    left=revision_subgraph(nodes,revision_graph!(nodes,table,old,width))
    right=revision_subgraph(nodes,revision_graph!(nodes,table,new,width))
    kept=intersect(left.vertices,right.vertices)
    deleted=setdiff(left.vertices,kept)
    added=setdiff(right.vertices,kept)
    edges=intersect(left.edges,right.edges)
    all(∈(left.vertices),external) || throw(ArgumentError("Foreign graph boundary"))
    all(p->first(p) in left.vertices && first(p)==last(p),identify) ||
        return (;status=:identification)
    dangling=intersect(deleted,external)
    isempty(dangling) || return (;status=:dangling,dangling)
    incoming=NTuple{3,Int}[(-i,1,v) for (i,v) in pairs(external)]
    host_edges=union(left.edges,incoming)
    context=setdiff(host_edges,setdiff(left.edges,edges))
    all(e->e[1] ∉ deleted && e[3] ∉ deleted,context) &&
        intersect(context,left.edges)==edges && issetequal(union(context,left.edges),host_edges) ||
        error("Invalid pushout complement")
    output=union(context,right.edges)
    intersect(context,right.edges)==edges && issetequal(output,union(right.edges,incoming)) ||
        error("Invalid replacement interface")
    # Each node name and ordered edge has a unique mediator exactly when the
    # injections agree on the interface and no extra names were identified.
    hosts=union(left.vertices,-collect(eachindex(external)))
    remaining=setdiff(hosts,deleted)
    result=union(remaining,right.vertices)
    intersect(remaining,left.vertices)==kept && intersect(remaining,right.vertices)==kept &&
        issetequal(union(remaining,left.vertices),hosts) &&
        all(e->e[1] in result && e[3] in result,output) || error("Changed shared boundary")
    (;status=:rewritten,nodes,left,right,kept,edges,deleted,added,remaining,context,result,output)
end

# Objects are subterms, arrows are labelled paths to their operands. Compile
# to registers in reverse storage order. Check identities and every extension
# by a generating edge, hence every path composite by induction on its length.
function revision_arrows(nodes)
    arrows=Vector{Int}[]
    function extend(path)
        for (p,j) in pairs(nodes[last(path)].args)
            q=Int[path;p;j]
            push!(arrows,q)
            extend(q)
        end
    end
    for i in eachindex(nodes)
        extend([i])
    end
    arrows
end

function revision_path(path,objects)
    Int[isodd(i) ? objects[x] : x for (i,x) in pairs(path)]
end

function method_functor(root,width)
    nodes=NamedTuple[]
    start=revision_graph!(nodes,Dict{Tuple,Int}(),root,width)
    objects=reverse(collect(eachindex(nodes)))
    code=NamedTuple[merge(row,(;args=objects[row.args],effect=:pure)) for row in reverse(nodes)]
    units=[(i,objects[i]) for i in eachindex(nodes)]
    arrows=[revision_path(path,objects) for path in revision_arrows(nodes)]
    f=(;nodes,start,width,objects,code,units,arrows)
    verify_method_functor(f) || error("Revision translation failed")
    f
end

function verify_method_functor(f)
    (;nodes,start,width,objects,code,units,arrows)=f
    !isempty(nodes) && start==length(nodes)==length(code)==length(objects) &&
        sort(objects)==collect(eachindex(nodes)) &&
        units==[(i,objects[i]) for i in eachindex(nodes)] || return false
    for (i,row) in pairs(nodes)
        all(j->1<=j<i,row.args) || return false
        if row.name==:input
            0<=row.slot<width && row.sort==(row.slot==0 ? "Key" : "Visible") &&
                isempty(row.args) || return false
        else
            row.slot==-1 && row.name in (:read,:join) || return false
            spec=REVISION_SIGNATURE[String(row.name)]
            spec.inputs==[nodes[j].sort for j in row.args] && row.sort==spec.output || return false
        end
        c=code[objects[i]]
        c.effect===:pure && c.name==row.name && c.sort==row.sort && c.slot==row.slot &&
            c.args==objects[row.args] && all(>(objects[i]),c.args) || return false
    end
    nodes[start].sort=="Key" && length(revision_subgraph(nodes,start).vertices)==start || return false
    paths=revision_arrows(nodes)
    length(arrows)==length(paths) || return false
    images=Dict{Tuple,Vector{Int}}((i,)=>[j] for (i,j) in units)
    for (p,q) in zip(paths,arrows)
        # No equation for an omitted operand or for an invented shortcut.
        parent=images[Tuple(p[1:end-2])]
        port=p[end-1]
        q==[parent;port;code[last(parent)].args[port]] && last(q)==objects[last(p)] || return false
        images[Tuple(p)]=q
    end
    true
end

@inline function revision_apply(row,values,args)
    row.name==:input && return values[1+row.slot]
    row.name==:read && return only(args)
    row.name==:join && return (args[1],args[2])
    throw(ArgumentError("Unknown revision instruction"))
end

function revision_key(f,values)
    length(values)==f.width || throw(DimensionMismatch("Changed revision argument list"))
    registers=Vector{Any}(undef,length(f.code))
    for i in reverse(eachindex(f.nodes))
        c=f.code[i]
        registers[i]=revision_apply(c,values,registers[c.args])
    end
    registers[f.objects[f.start]]
end

"""Execute the same pure graph with different expansion and fold policies.

Only compilation plus the finite register interpreter runs on the hot path.
These independent access schedules also test restoration and compiled answers.
"""
function revision_value(term,values,scheme;sources=string.(eachindex(values)),withdrawn=(),generation=0,
                        cache=Dict{Any,Any}())
    scheme in REVISION_SCHEMES && length(values)==length(sources) && generation isa Int && generation>=0 ||
        throw(ArgumentError("Unbound revision evaluation"))
    f=method_functor(term,length(values))
    nodes=f.nodes
    ports=sort!(unique([n.slot+1 for n in nodes if n.name==:input]))
    used=unique(sources[ports])
    isdisjoint(used,withdrawn) || return (;status=:withdrawn,sources=used,effects=0)
    any(v->isnothing(v) || ismissing(v) || v===-1,values[ports]) && return (;status=:unknown,sources=used,effects=0)
    reused=0
    visits=0
    history=Dict{Int,Any}()
    function foldtree(i)
        visits+=1
        row=nodes[i]
        args=Any[foldtree(j) for j in row.args]
        revision_apply(row,values,args)
    end
    function retain(i)
        visits+=1
        row=nodes[i]
        pairs=[(nodes[j],retain(j)) for j in row.args]
        all(k->first(pairs[k])==nodes[row.args[k]],eachindex(pairs)) || error("Lost source")
        revision_apply(row,values,last.(pairs))
    end
    function zygo(i)
        visits+=1
        row=nodes[i]
        items=[zygo(j) for j in row.args]
        required=row.name==:input ? BitSet([1+row.slot]) : union(BitSet(),(s[2] for s in items)...)
        (revision_apply(row,values,first.(items)),required)
    end
    function histo(i)
        if haskey(history,i)
            reused+=1
            return history[i]
        end
        visits+=1
        row=nodes[i]
        foreach(histo,row.args)
        history[i]=revision_apply(row,values,Any[history[j] for j in row.args])
    end
    context=(term_shape(term),generation,Tuple(sources),Tuple(values))
    function expand(i,layers)
        # The target index decreases on every edge, including batched layers.
        if scheme==:apo && haskey(cache,(context,i))
            reused+=1
            return cache[(context,i)]
        end
        visits+=1
        kids=Any[]
        for j in nodes[i].args
            if layers>1
                push!(kids,(j,Any[expand(k,layers) for k in nodes[j].args]))
                visits+=1
            else
                push!(kids,expand(j,layers))
            end
        end
        tree=(i,kids)
        scheme==:apo && (cache[(context,i)]=tree)
        tree
    end
    function collapse(tree)
        i,kids=tree
        if scheme==:chrono && haskey(history,i)
            reused+=1
            return history[i]
        end
        args=Any[collapse(kid) for kid in kids]
        answer=revision_apply(nodes[i],values,args)
        scheme==:chrono && (history[i]=answer)
        answer
    end
    function fused(t)
        visits+=1
        t isa Slot && return values[1+t.index]
        v=fused(first(t.children))
        t.name=="read" ? v : (v,fused(last(t.children)))
    end
    value=if scheme==:cata
        foldtree(f.start)
    elseif scheme==:para
        retain(f.start)
    elseif scheme==:zygo
        v,indices=zygo(f.start)
        collect(indices)==ports || error("Changed auxiliary support")
        v
    elseif scheme==:histo
        histo(f.start)
    elseif scheme==:hylo
        fused(term)
    else
        collapse(expand(f.start,scheme in (:futu,:chrono) ? 2 : 1))
    end
    isequal(value,revision_key(f,values)) || error("Revision execution changed value")
    (;status=:evaluated,value,sources=used,effects=0,visits,reused)
end
