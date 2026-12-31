import Catlab
import AlgebraicRewriting

const SUPPORT_CATEGORY = Catlab.ACSetCategory(Catlab.CSetCat(Catlab.Graph()))

struct SupportGraph
    graph::Catlab.Graph
    cells::Vector{ColorCell}
end

function support_graph(cells)
    graph = Catlab.Graph(length(cells))
    index = Dict((x, y) => i for (i, (x, y, _)) in enumerate(cells))
    for (i, (x, y, _)) in enumerate(cells), (dx, dy) in ((1, 0), (0, 1))
        target = get(index, (x + dx, y + dy), 0)
        target > 0 && Catlab.add_edge!(graph, i, target)
    end
    return SupportGraph(graph, cells)
end

function match_pattern(pattern::SupportGraph, scene::SupportGraph; max_witnesses=32)
    positive_integer(max_witnesses) && max_witnesses < typemax(Int) ||
        throw(ArgumentError("Invalid homomorphism budget"))
    function compatible(map)
        isempty(pattern.cells) && return true
        x, y, _ = first(pattern.cells)
        u, v, _ = scene.cells[map[:V](1)]
        return all(enumerate(pattern.cells)) do (i, (px, py, pigment))
            sx, sy, color = scene.cells[map[:V](i)]
            color == pigment && sx - px == u - x && sy - py == v - y
        end
    end
    matches = Catlab.homomorphisms(pattern.graph, scene.graph; cat=SUPPORT_CATEGORY,
        monic=true, filter=compatible, take=max_witnesses + 1)
    return (bindings=[collect(map[:V]) for map in Iterators.take(matches, max_witnesses)],
        complete=length(matches) <= max_witnesses)
end

function glue_patterns(left_mapping, right_mapping)
    return Catlab.pushout[SUPPORT_CATEGORY](left_mapping, right_mapping)
end

function glue_matches(left, right, interface; distinct=Tuple{String,String}[])
    return bounded_glue_matches(left, right, interface; distinct).rows
end

function bounded_glue_matches(left, right, interface; distinct=Tuple{String,String}[], max_work=typemax(Int))
    rows = Dict{String,Int}[]
    work = 0
    for l in left, r in right
        work == max_work && return (; rows, complete=false, work)
        work += 1
        all(key -> haskey(l, key) && haskey(r, key) && l[key] == r[key], interface) || continue
        all(key -> l[key] == r[key], intersect(keys(l), keys(r))) || continue
        candidate = merge(l, r)
        all(pair -> all(key -> haskey(candidate, key), pair) &&
            candidate[pair[1]] != candidate[pair[2]], distinct) || continue
        push!(rows, candidate)
    end
    return (; rows, complete=true, work)
end

include("RolePushout.jl")

# Independent offline diagram. Both graph sorts participate in the span,
# including the empty interface (all edge occurrences private).
function catlab_role_pushout(diagram)
    graph=Catlab.Graph(0)
    vertices,edges=Int[],Int[]
    for p in diagram.key.pieces
        piece=Catlab.Graph(length(p[1]))
        for (u,v) in zip(p[3],p[4])
            Catlab.add_edge!(piece,u,v)
        end
        vs=findall(<=(length(vertices)),p[1])
        es=findall(<=(length(edges)),p[5])
        boundary=Dict(j=>i for (i,j) in pairs(vs))
        interface=Catlab.Graph(length(vs))
        for i in es
            Catlab.add_edge!(interface,boundary[p[3][i]],boundary[p[4][i]])
        end
        left=Catlab.ACSetTransformation(interface,graph;V=vertices[p[1][vs]],E=edges[p[5][es]],cat=SUPPORT_CATEGORY)
        right=Catlab.ACSetTransformation(interface,piece;V=vs,E=es,cat=SUPPORT_CATEGORY)
        prior,mapped=Catlab.legs(glue_patterns(left,right))
        graph=check_partition_pushout(left,right,prior,mapped)
        for (sort,ids,names) in ((:V,vertices,p[1]),(:E,edges,p[5]))
            map!(prior[sort],ids,ids)
            for (j,i) in pairs(names)
                v=mapped[sort](j)
                i>length(ids) ? push!(ids,v) : ids[i]==v || error("Changed shared incidence")
            end
        end
    end
    for (i,(u,v)) in pairs(diagram.edges)
        (graph[edges[i],:src],graph[edges[i],:tgt])==(vertices[u],vertices[v]) ||
            error("Role pushout lost directed incidence")
    end
    legs=[copy(p[5]) for p in diagram.key.pieces]
    (;vertices=diagram.names,span=(;version=diagram.key.version,edges=diagram.edges,legs))
end

"""Compute the pushout of witnessed event, state, action and effect interfaces.
Vertex identity is a semantic variable reference. A pixel binding is a value
checked by the independent joint assignment before the structural colimit.
"""
function join_effect_roles(contracts::AbstractVector;distinct=Tuple{String,String}[],max_work=typemax(Int),cursor=nothing)
    isempty(contracts) && throw(ArgumentError("An effect span must be nonempty"))
    for c in contracts
        c.event==first(contracts).event ||
            return role_interface_conflict(c,c.event,:different_event)
    end
    seen=Set{String}()
    for c in contracts
        c.ref in seen && return role_interface_conflict(c,c.ref,:repeated_interface)
        push!(seen,c.ref)
        refs=Set(p.ref for p in c.ports)
        for name in (c.event,c.before,c.after)
            name in refs || return role_interface_conflict(c,name,:missing_port)
        end
        for (from,to) in c.incidence, name in (from,to)
            name in refs || return role_interface_conflict(c,name,:missing_endpoint)
        end
        for p in c.ports
            (p.ref==c.before && p.phase!="before" || p.ref==c.after && p.phase!="after" ||
                p.ref==c.event && (p.phase!="event" || p.sort!="Event")) &&
                return role_interface_conflict(c,p.ref,:sort_or_phase)
        end
        for row in c.rows, name in keys(row)
            name in refs || return role_interface_conflict(c,name,:undeclared_role)
        end
    end
    types = Dict{String,Tuple{String,String}}()
    factors = NamedTuple[]
    for c in contracts
        for p in c.ports
            meaning = (p.sort,p.phase)
            if get!(types,p.ref,meaning) != meaning
                return role_interface_conflict(c,p.ref,:sort_or_phase)
            end
        end
        push!(factors,merge((;ref=c.ref,rows=c.rows,complete=c.complete),
            (;guard=get(c,:guard,proven),kind=get(c,:kind,:sufficient),query=get(c,:query,nothing))))
    end
    diagram=role_diagram(contracts,types)
    diagram.status===:compatible || return diagram
    declarations = unique([collect(distinct);[(a,b) for c in contracts for (a,b) in get(c,:distinct,())]])
    # The join's own cursor covers row data. The envelope also pins the
    # types, interfaces and time roles, even when all row values coincide.
    topology()=semantic_hash([(c.ref,c.event,c.before,c.after,c.ports,c.incidence,get(c,:occurrences,nothing)) for c in contracts])
    valid=isnothing(cursor) || cursor["topology"]==topology()
    required=Set{String}(v for c in contracts for v in (c.before,c.after))
    for (a,b) in declarations
        push!(required,a,b)
    end
    worker=NativeActionCategory.CHANNEL[]
    selection=isnothing(worker) ? nothing : (;required=sort!(collect(required)),resolution=Ref(:open_empty))
    solved=valid ? joint_bindings(factors;distinct=declarations,max_work,selection,
        cursor=isnothing(cursor) ? nothing : cursor["join"]) :
        (rows=Dict{String,Any}[],complete=false,work=0,reads=String[],conflict=nothing,
            cursor=nothing,remainder=(factor=1,reason=:invalidated))
    rest=isnothing(solved.cursor) ? nothing : Dict("topology"=>topology(),"join"=>solved.cursor)
    if isnothing(selection)
        rows=filter(row->all(k->haskey(row,k),required),solved.rows)
        missing=length(rows)!=length(solved.rows)
        complete=solved.complete && !missing
        binding=merge(solved,(;rows,complete,cursor=rest,
            remainder=missing && isnothing(rest) ? (factor=length(contracts),reason=:missing_role) : solved.remainder))
        resolution=length(rows)>1 ? :multiple : isempty(rows) ? (complete ? :closed_empty : :open_empty) :
            (complete ? :closed_single : :open_single)
    else
        rows=solved.rows
        resolution=selection.resolution[]
        binding=merge(solved,(;cursor=rest,))
    end
    status=resolution==:closed_single ? :bound : resolution==:closed_empty ? :conflict :
        resolution==:multiple ? :ambiguous : :unknown
    colimit=if isempty(rows)
        # Keep the original names for explanations and cursor recovery.
        # No pushout is constructed for a conflict or a missing joint row.
        (;vertices=diagram.names,span=nothing)
    elseif isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing native role pushout")
        catlab_role_pushout(diagram)
    else
        native_role_pushout(worker,diagram)
    end
    (;vertices,span)=colimit
    roles=[(vertices[c.before],vertices[c.after]) for c in contracts]
    result=(;status,resolution,roles,event=vertices[first(contracts).event],vertices,types,span,binding,conflict=binding.conflict)
    # A finished assignment can be handed to the effect compiler. The
    # ordinal CAP diagram alone is reusable across unrelated receipts.
    status==:bound && all(c->haskey(c,:operation),contracts) || return result
    return (;result...,witness=role_witness_stamp(contracts,result,distinct))
end

# Keep the whole input relation, including rejected rows and guards, bound
# to the exact assignment and the images of the original role occurrences.
# Adding a competitor invalidates uniqueness even if the old row survives.
function role_witness_stamp(contracts,joined,extra=())
    inputs=[(c.ref,c.event,c.before,c.after,get(c,:operation,nothing),
        [(p.ref,p.sort,p.phase) for p in c.ports],
        c.incidence,get(c,:occurrences,nothing),get(c,:distinct,()),c.rows,c.complete,string(get(c,:guard,proven)),
        string(get(c,:kind,:sufficient)),get(c,:query,nothing)) for c in contracts]
    semantic_hash((inputs,extra,joined.binding.reads,joined.binding.rows,
        joined.vertices,joined.types,joined.event,joined.roles,joined.span))
end

role_interface_conflict(c,name,reason)=(status=:conflict,resolution=:closed_empty,
    conflict=(contract=c.ref,variable=name,reason=reason))

"""Refine the partition of actual joint witnesses. Do not multiply the
marginal alternatives, or publish agreement on a partial domain as a fact."""
function role_distinctions(joined)
    binding=get(joined,:binding,nothing)
    complete=isnothing(binding) || binding.complete
    rows=isnothing(binding) ? () : binding.rows
    common=Dict{String,Any}()
    differences=NamedTuple[]
    basis=String[]
    partition=ones(Int,length(rows))
    groups=isempty(rows) ? 0 : 1
    if !isempty(rows)
        for ref in sort!(collect(keys(joined.types)))
            all(r->haskey(r,ref),rows) || continue
            classes=Dict{Any,Int}()
            ids=[get!(classes,order_binding_key(r[ref]),length(classes)+1) for r in rows]
            if length(classes)==1
                complete && (common[ref]=first(rows)[ref])
                continue
            end
            sort,phase=joined.types[ref]
            push!(differences,(;ref,sort,phase,ids))
            groups==length(rows) && continue
            splits=Dict{Tuple{Int,Int},Int}()
            refined=[get!(splits,pair,length(splits)+1) for pair in zip(partition,ids)]
            if length(splits)>groups
                partition,groups=refined,length(splits)
                push!(basis,ref)
            end
        end
    end
    return (;joined.status,joined.resolution,complete,common,differences,basis,
        cases=length(rows),distinguished=groups,joined.conflict)
end

function check_schema_map(map)
    return (natural=Catlab.is_natural(map; cat=SUPPORT_CATEGORY),
        failures=Catlab.naturality_failures(map; cat=SUPPORT_CATEGORY))
end

# Pushouts of graphs are computed pointwise. For injections, the two images
# must cover the apex and intersect exactly on the common interface.
function check_partition_pushout(i,j,f,g)
    cat=SUPPORT_CATEGORY
    source=Catlab.dom[cat]
    target=Catlab.codom[cat]
    source(i)==source(j) && target(i)==source(f) && target(j)==source(g) &&
        target(f)==target(g) || error("Partition rewrite changed a graph boundary")
    for map in (i,j,f,g)
        Catlab.is_natural(map;cat) || error("Partition rewrite changed edge incidence")
    end
    for sort in (:V,:E)
        for map in (i,j,f,g)
            allunique(map[sort](x) for x in Catlab.parts(source(map),sort)) ||
                error("Partition rewrite identified two distinct parts")
        end
        interface=Catlab.parts(source(i),sort)
        all(x->f[sort](i[sort](x))==g[sort](j[sort](x)),interface) ||
            error("Partition rewrite changed its interface")
        shared=Set(f[sort](i[sort](x)) for x in interface)
        a=Set(f[sort](x) for x in Catlab.parts(source(f),sort))
        b=Set(g[sort](x) for x in Catlab.parts(source(g),sort))
        intersect(a,b)==shared && union(a,b)==Set(Catlab.parts(target(f),sort)) ||
            error("Partition rewrite lost or merged graph parts")
    end
    return target(f)
end

"""Split one shared class by a witnessed partition, preserving the event
vertices, the public output and its external reader in both DPO squares."""
function partition_interface_rewrite(memberships::Vector{Int})
    n=length(memberships)
    k=length(unique(memberships))
    k>=2 && all(c->1<=c<=k,memberships) ||
        throw(ArgumentError("Expected at least two nonempty classes numbered from one"))
    cat=SUPPORT_CATEGORY
    port=n+1
    interface=Catlab.Graph(port)
    left=Catlab.Graph(port+1)
    host=Catlab.Graph(port+2)
    right=Catlab.Graph(port+k)
    for i in eachindex(memberships)
        Catlab.add_edge!(left,i,port+1)
        Catlab.add_edge!(host,i,port+1)
        Catlab.add_edge!(right,i,port+memberships[i])
    end
    Catlab.add_edge!(left,port+1,port)
    Catlab.add_edge!(host,port+1,port)
    Catlab.add_edge!(host,port,port+2)
    for c in 1:k
        Catlab.add_edge!(right,port+c,port)
    end
    l=Catlab.ACSetTransformation(interface,left;V=collect(1:port),E=Int[],cat)
    r=Catlab.ACSetTransformation(interface,right;V=collect(1:port),E=Int[],cat)
    m=Catlab.ACSetTransformation(left,host;V=collect(1:port+1),E=collect(1:port),cat)
    rule=AlgebraicRewriting.Rule(l,r;cat,monic=true)
    maps=AlgebraicRewriting.rewrite_match_maps(rule,m;cat,check=true)
    ik,kg,rh,kh=maps[:ik],maps[:kg],maps[:rh],maps[:kh]
    check_partition_pushout(l,ik,m,kg)
    result=check_partition_pushout(r,ik,rh,kh)

    # The complement can renumber preserved parts. Read the outside vertex
    # through K -> G and K -> H instead of assuming any particular ordering.
    context=Catlab.dom[cat](kg)
    outside=only(v for v in Catlab.parts(context,:V) if kg[:V](v)==port+2)
    reader=kh[:V](outside)
    events=Int[kh[:V](ik[:V](v)) for v in 1:n]
    output=kh[:V](ik[:V](port))
    classes=Int[rh[:V](port+c) for c in 1:k]
    edges=sort!(Tuple{Int,Int}[(result[e,:src],result[e,:tgt]) for e in Catlab.parts(result,:E)])
    expected=[(events[i],classes[c]) for (i,c) in enumerate(memberships)]
    append!(expected,((v,output) for v in classes))
    push!(expected,(output,reader))
    edges==sort!(expected) || error("Partition rewrite changed a binding or an external edge")
    return (;events,output,reader,classes,edges)
end


"""Recheck the result by incidence on restore, without repeating DPO search."""
function verify_partition_interface(graph,memberships)
    events,classes,output,reader,edges=(graph[k] for k in ("events","classes","output","reader","edges"))
    vertices=[events;classes;output;reader]
    length(events)==length(memberships) && length(classes)>=2 &&
        Set(memberships)==Set(eachindex(classes)) && all(strict_integer,vertices) &&
        sort!(vertices)==collect(1:length(vertices)) || error("Residual interface changed its vertex partition")
    expected=[(events[i],classes[c]) for (i,c) in enumerate(memberships)]
    append!(expected,((c,output) for c in classes))
    push!(expected,(output,reader))
    canonical_bytes(edges)==canonical_bytes(sort!(expected)) || error("Residual rewrite changed a port or binding")
    return true
end

# The graph square protects incidence. Protect the actual output reader
# separately: a different source, command, binding or correction matters
# even if the unlabelled partition is isomorphic.
function partition_reader_proof(memberships,sources,residuals,cases)
    length(memberships)==length(sources)==length(residuals) || error("Missing partition reader")
    support=[Set{String}() for _ in cases]
    rows=NamedTuple[]
    for (member,s,residual) in zip(memberships,sources,residuals)
        cases[member].residual==residual || error("Changed output at "*s.event)
        input=response_digest((;s.event,s.command,s.previous_action,s.rows,s.interface_rows,s.numeric_scope))
        output=response_digest((;s.expected,residual))
        push!(support[member],s.event)
        push!(rows,(;member,s.event,input,output))
    end
    all(!isempty,support) || error("Unwitnessed class")
    # A deletion test needs the number of remaining *distinct* witnesses,
    # not a copy of every other source for every member.
    sizes=length.(support)
    return (;purpose="observed_correction",control=false,rows,
        classes=[(;sources=sort!(collect(ids)),correction=cases[i].residual) for (i,ids) in pairs(support)],
        after_withdrawal=[sizes[i]-1 for i in memberships])
end
