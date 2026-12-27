# Finite relations only. A generated fold carries no Julia source or
# callable from a receipt. Field names below refer to BEFORE columns.
const EFFECT_CONSTRUCTION_VERSION=1

"""One step of a well-founded decomposition. Boundary parameters are
constant under mapping. Child spans form an ordered cover without overlap."""
function effect_layer(span::AbstractUnitRange,bindings;cut="half")
    isempty(span) && throw(ArgumentError("Missing root of a nonempty fold"))
    cut in ("half","head") || throw(ArgumentError("Unknown decomposition"))
    lo,hi=first(span),last(span)
    mid=cut=="head" ? lo : lo+((hi-lo)÷2)
    return (;bindings,span,children=lo==hi ? () : (lo:mid,mid+1:hi))
end
map_effect_layer(f,layer)=(;layer.bindings,layer.span,children=map(f,layer.children))

# A tail-sized split needs an explicit stack. A half split has logarithmic
# depth and can be fused without storing any tree or intermediate slice.
function run_effect_fold(points,leaf,merge_values;cut="half")
    isempty(points) && throw(ArgumentError("No proof of an empty result"))
    if cut=="head"
        value=leaf(last(points))
        for k in lastindex(points)-1:-1:firstindex(points)
            value=merge_values(leaf(points[k]),value)
        end
        return value
    end
    function visit(span)
        layer=effect_layer(span,nothing;cut)
        isempty(layer.children) && return leaf(points[first(span)])
        return merge_values(map_effect_layer(visit,layer).children...)
    end
    return visit(firstindex(points):lastindex(points))
end

function effect_fold_primitives()
    # Only type-compatible compositions survive. In particular, list order
    # cannot be exchanged for set membership without a separate proof.
    leaves=(("unit","number"),("project","number"),("singleton","set"),("item","list"))
    joins=(("add","number"),("min","number"),("max","number"),("union","set"),("append","list"))
    views=(("result","number","number"),("length","set","number"),("members","set","set"),
        ("length","list","number"),("result","list","list"),("first","list","number"),("last","list","number"))
    programs=NamedTuple[]
    for (leaf,t) in leaves,(op,u) in joins
        t==u && !(leaf=="unit" && op!="add") || continue
        for (view,v,out) in views
            t==v || continue
            push!(programs,(;leaf,summary=t,merge=op,view,output=out))
        end
    end
    return programs
end

const EFFECT_FOLD_PRIMITIVES=Tuple(effect_fold_primitives())

function interpret_effect_fold(program,points;cut="half")
    program in EFFECT_FOLD_PRIMITIVES || error("Unrecognised fold program")
    isempty(points) && return nothing
    leaf=program.leaf
    lift(x)=leaf=="unit" ? 1 : leaf=="project" ? x : leaf=="singleton" ? Set([x]) : [x]
    op=program.merge
    join=op=="add" ? Base.Checked.checked_add : op=="min" ? min : op=="max" ? max : op=="union" ? union : vcat
    summary=run_effect_fold(points,lift,join;cut)
    view=program.view
    return view=="length" ? length(summary) : view=="first" ? first(summary) :
        view=="last" ? last(summary) : summary
end

"""Learn leaf, summary, combination and result projection jointly from
whole results. Each example supplies ordered blocks, not child labels.
Unseen and empty blocks stay open. A match only certifies this finite domain."""
function synthesize_effect_fold(examples;output="number",grammar=effect_fold_primitives())
    rejected=NamedTuple[]
    answers=NamedTuple[]
    isempty(examples) && return (;status=:empty_domain,rejected,answers)
    any(e->isempty(e.blocks) || any(isempty,e.blocks) || any(ismissing,Iterators.flatten(e.blocks)) ||
        isnothing(e.answer),examples) && return (;status=:incomplete,rejected,answers)
    for p in grammar
        p.output==output || continue
        failed=nothing
        for (i,e) in pairs(examples)
            input=collect(Iterators.flatten(e.blocks))
            value=interpret_effect_fold(p,input)
            if value!=e.answer || value!=interpret_effect_fold(p,input;cut="head")
                failed=(;p,i,prediction=value)
                break
            end
        end
        isnothing(failed) ? push!(answers,p) : push!(rejected,failed)
    end
    return (;status=isempty(answers) ? :missing_expression : :candidate,rejected,answers)
end

function effect_fibres(points,key)
    key in 0:2 || throw(ArgumentError("Expected a public grouping column"))
    parts=Dict{Int,Vector{Int}}()
    for (i,p) in pairs(points)
        push!(get!(Vector{Int},parts,iszero(key) ? 0 : p[key]),i)
    end
    return parts
end
function verify_effect_fibres(parts,points,key)
    seen=falses(length(points))
    for (k,members) in parts, i in members
        !seen[i] && (key==0 ? 0 : points[i][key])==k || return false
        seen[i]=true
    end
    return all(seen)
end

# Reuse the common pure capability resolver. A pinned producer must have
# a complete grounded proof. The leaf and merge families are indexed by
# the demanded result sort, before binding concrete ports.
function effect_decomposition_catalog()
    catalog=ComputeCapabilities()
    register_capability!(catalog,:before_filter,:sites,(:frame,:old),
        (frame,old)->Pixel[(i[2]-1,i[1]-1) for i in CartesianIndices(frame) if frame[i]==old],
        (v,f,c)->length(v)==count(==(c),f) && allunique(v) && all(p->f[p[2]+1,p[1]+1]==c,v))
    for key in 0:2
        register_capability!(catalog,Symbol("project_",key),:fibres,(:sites,),
            points->effect_fibres(points,key),(v,p)->verify_effect_fibres(v,p,key))
    end
    return catalog
end

function derive_effect_decompositions(;catalog=effect_decomposition_catalog(),inputs=(:frame,:old))
    plan=resolve_capability(catalog,:fibres,inputs)
    alternatives=NamedTuple[]
    ports=NamedTuple[]
    add(p,cost,inputs)=push!(ports,(;p,cost,inputs))
    for i in eachindex(EFFECT_OFFSETS)
        add((;kind="neighbor",port=i),1,())
    end
    if plan.ready
        for key in 0:2
            branch=rebind_capability(plan,:fibres,Symbol("project_",key),1)
            isnothing(branch) && continue
            steps=[(;producer=string(c.name),c.version) for c in branch.steps]
            push!(alternatives,(;key,steps))
            for a in effect_fold_primitives()
                a.output=="number" || continue
                # Translation-safe consumers are cardinality and differences
                # to a bound of a varying projection. Absolute positions and
                # event ids are never learned as guard constants.
                if a.leaf=="unit"
                    add((;kind="fold",key,axis=0,algebra=a,projection="quantity"),1,(("index-$key",1),))
                elseif a.leaf=="project" && a.merge in ("min","max")
                    for axis in 1:2
                        key==axis && continue
                        add((;kind="fold",key,axis,algebra=a,projection="gap"),1,(("index-$key",1),))
                    end
                end
            end
        end
    end
    return (;ready=plan.ready,missing=string.(plan.missing),alternatives,ports,plan)
end

# Direct semantics. Each branch independently checks its entire cover.
# A materialized column's i-th value belongs to sites[i], not the i-th
# position in an unordered table.
function reference_effect_columns(frame,old,readers;decomposition=derive_effect_decompositions())
    d=decomposition
    d.ready || error("Undischarged effect construction")
    points=Pixel[(i[2]-1,i[1]-1) for i in CartesianIndices(frame) if frame[i]==old]
    columns=Vector{Int}[]
    grouped=Dict{Int,Dict{Int,Vector{Int}}}()
    for r in readers
        if r.kind=="neighbor"
            push!(columns,[effect_read(frame,x,y,r.port) for (x,y) in points])
            continue
        end
        groups=get!(grouped,r.key) do
            branch=rebind_capability(d.plan,:fibres,Symbol("project_",r.key),1)
            isnothing(branch) && error("Lost grouping capability")
            execute_capability(branch,(;frame,old))
        end
        column=Vector{Int}(undef,length(points))
        for part in values(groups)
            xs=r.axis==0 ? part : [points[i][r.axis] for i in part]
            bound=interpret_effect_fold(r.algebra,xs)
            for i in part
                column[i]=r.projection=="quantity" ? bound : abs(points[i][r.axis]-bound)
            end
        end
        push!(columns,column)
    end
    return (;points,columns)
end

# Lower an already checked group fold to a single pass per distinct
# (partition, field, monoid) and scatter bounds back to the target order.
function compiled_effect_columns(frame,old,readers;chunk=length(frame))
    positive_integer(chunk) || throw(ArgumentError("Invalid effect slice"))
    points=Pixel[]
    for slice in Iterators.partition(CartesianIndices(frame),chunk),loc in slice
        frame[loc]==old && push!(points,(loc[2]-1,loc[1]-1))
    end
    columns=Vector{Int}[]
    updates=0
    for r in readers
        if r.kind=="neighbor"
            push!(columns,[effect_read(frame,x,y,r.port) for (x,y) in points])
            continue
        end
        i,j=r.key,r.axis
        op=r.algebra.merge
        bound=fill(op=="add" ? 0 : op=="min" ? typemax(Int) : typemin(Int),i==0 ? 1 : size(frame,3-i))
        for p in points
            k=i==0 ? 1 : p[i]+1
            bound[k]=op=="add" ? bound[k]+1 : op=="min" ? min(bound[k],p[j]) : max(bound[k],p[j])
        end
        updates+=length(points)
        push!(columns,[j==0 ? bound[i==0 ? 1 : p[i]+1] :
            abs(p[j]-bound[i==0 ? 1 : p[i]+1]) for p in points])
    end
    return (;points,columns,updates)
end

function effect_column_rows(rows,phase,old,ports;current=nothing)
    readers=getproperty.(ports,:p)
    # Equal feature vectors share one constraint. Preserve *all* outcomes,
    # so neither a rare counterexample nor a withdrawn source disappears.
    examples=NamedTuple[]
    seen=Dict{Tuple,Int}()
    locations=0
    for (n,row) in pairs(rows)
        columns=compiled_effect_columns(row.before,old,readers)
        ordinal=isnothing(phase.index) ? lastindex(row.views) : phase.index+1
        delta=effect_cell_changes(row.views[ordinal].from_before)
        for (i,(x,y)) in pairs(columns.points)
            values=Tuple(c[i] for c in columns.columns)
            if !isnothing(current) && n==lastindex(rows) && haskey(delta,(x,y))
                current[(x,y)]=values
            end
            k=get!(seen,values,length(examples)+1)
            if k>length(examples)
                push!(examples,(;values,first=(n,x,y),sources=Dict{Int,BitSet}()))
            end
            push!(get!(BitSet,examples[k].sources,get(delta,(x,y),old)),n)
            locations+=1
        end
    end
    return (;examples,locations)
end

function effect_guard(columns,k)
    return Tuple(c[k] for c in columns)
end

# One binary residual is "does this target admit this output?". A guard
# which is ambiguous even with all before columns must not emit. Absence
# of an emitted row means unknown, never evidence for a negative answer.
function synthesize_effect_fold(rows,phase,old,value,columns,decomposition;work=DiscoveryWork(100000),generator=nothing)
    examples=columns.examples
    positive=e->length(e.sources)==1 && haskey(e.sources,value)
    ambiguous=count(e->length(e.sources)>1 && haskey(e.sources,value),examples)
    obligations=[(;summary=old,public_key=e.values,e.values,answer=positive(e)) for e in examples]
    proof=separate_readings(obligations,decomposition.ports;work,generator)
    conflict=map(proof.witnesses) do w
        (;left=examples[first(w.conflict)].first,right=examples[last(w.conflict)].first,
            w.selected,w.cut,w.deletion)
    end
    trace=(;phase,old,value,columns.locations,distinct=length(examples),ambiguous,
        proof.selected,proof.work,conflict)
    decline(status)=(;trace=(;trace...,status),program=nothing)
    proof.status==:solved || return decline(string(proof.status))
    support=Dict{Tuple,BitSet}()
    for e in examples
        positive(e) || continue
        g=Tuple(e.values[i] for i in proof.selected)
        union!(get!(BitSet,support,g),e.sources[value])
    end
    guards=[(;g,origins=collect(ids)) for (g,ids) in sort!(collect(support);by=first) if length(ids)>=2]
    isempty(guards) && return decline("unconfirmed_guard")
    selected=decomposition.ports[proof.selected]
    readers=getproperty.(selected,:p)
    needed=sort!(unique(Int[p.key for p in readers if p.kind=="fold"]))
    paths=[a for a in decomposition.alternatives if a.key in needed]
    # A removal certificate consists of two inputs equal on every other
    # retained port but with incompatible obligations.
    deletions=NamedTuple[]
    for removed in proof.selected
        seen=Dict{Tuple,Int}()
        for (k,e) in pairs(examples)
            g=Tuple(e.values[i] for i in proof.selected if i!=removed)
            j=get!(seen,g,k)
            positive(examples[j])==positive(e) && continue
            push!(deletions,(;removed,left=examples[j].first,right=e.first))
            break
        end
    end
    length(deletions)==length(readers) || error("Non-minimal recursive carrier")
    program=(;version=EFFECT_CONSTRUCTION_VERSION,phase,old,value,paths,readers,guards,
        split="half",output="phase_position_color",coverage="explicit")
    return (;trace=(;trace...,status="candidate",deletions),program)
end

# The path uses the ordinary construction ledger. It is deliberately
# separate from the scalar ExpectedRows head and cannot qualify a scalar.
struct EffectConstructionFrontier
    question::String
    catalog::String
    sources::Vector{NamedTuple}
    binding::NamedTuple
end

function effect_lowering(p)
    haskey(p,:transport_version) || return "group_scatter_1"
    return p.transport_version===5 ? "guarded_flow_1" : p.transport_version===4 ? "component_flow_1" :
        p.transport_version===3 ? "fibre_difference_1" : "transport_1"
end

function construction_image(f::EffectConstructionFrontier,p,route)
    lowering=effect_lowering(p)
    core=(;f.binding,program=p,interface="before_to_phase_writes",lowering)
    path=generation_path(f,core,route)
    return (;core...,f.sources,path=Base.structdiff(path,(;program=nothing)),
        definition=semantic_hash((;core...,path=path.definition)))
end

function effect_frontier(rows,command,d)
    sources=NamedTuple[(;before=r.before_id,event=r.event_id) for r in rows]
    binding=(;command,extent=size(first(rows).before),purpose="public_phase")
    question=semantic_hash((;binding,sources))
    catalog=effect_catalog(d)
    return EffectConstructionFrontier(question,catalog,sources,binding)
end

function effect_invention_images(rows,command;decomposition=derive_effect_decompositions(),skip=Set(),generator=nothing,transport=EFFECT_TRANSPORT[],coverage=nothing)
    d=decomposition
    images=NamedTuple[]
    paths=NamedTuple[]
    length(rows)>=2 && d.ready || return (;paths,images,missing=d.missing)
    all(r->size(r.before)==size(first(rows).before),rows) && allunique(r.event_id for r in rows) ||
        error("Repeated or unaligned effect input")
    f=effect_frontier(rows,command,d)
    transport=transport && any(a->a.key==0,d.alternatives)
    counts=unique(length(r.views) for r in rows)
    phases=length(counts)==1 ? effect_phase.(0:only(counts)-1) : [effect_phase()]
    for phase in phases
        observed=Dict{Tuple{Int,Int},BitSet}()
        deltas=Dict{Pixel,Int}[]
        latest=nothing
        for (k,r) in pairs(rows)
            v=isnothing(phase.index) ? last(r.views) : r.views[phase.index+1]
            delta=effect_cell_changes(v.from_before)
            k==lastindex(rows) && (latest=delta)
            transport && push!(deltas,delta)
            for ((x,y),value) in delta
                old=Int(r.before[y+1,x+1])
                push!(get!(BitSet,observed,(old,value)),k)
            end
        end
        task=transport ? transport_phase(rows,phase,deltas) : nothing
        last_old=-1
        columns=nothing
        current=nothing
        for ((old,value),events) in sort!(collect(observed);by=first)
            (phase.index,old,value) in skip && continue
            length(events)>=2 || continue
            # Existing declarations cover individual phase sites only. A
            # successful write elsewhere is no reason to discard a new one.
            closed=isnothing(coverage) ? nothing : get(coverage,(phase.index,old,value),nothing)
            wanted=nothing
            if !isnothing(closed)
                lastindex(rows) in events || continue
                wanted=Set{Pixel}()
                for (xy,v) in latest
                    x,y=xy
                    if v==value && last(rows).before[y+1,x+1]==old && xy ∉ closed
                        push!(wanted,xy)
                    end
                end
                isempty(wanted) && continue
            end
            witness=transport ? infer_effect_transport(task,old,value) : nothing
            if transport && witness.status=="candidate"
                trace=(;phase,old,value,transport=witness,status="candidate")
                image=construction_image(f,transport_program(trace,d),trace)
                push!(images,image)
                push!(paths,(;phase,old,value,status="candidate",image.definition))
                continue
            end
            if last_old!=old
                current=isnothing(coverage) || isempty(coverage) ? nothing : Dict{Pixel,Tuple}()
                columns=effect_column_rows(rows,phase,old,d.ports;current)
                last_old=old
            end
            result=synthesize_effect_fold(rows,phase,old,value,columns,d;generator)
            trace=transport ? (;result.trace...,transport=witness) : result.trace
            if isnothing(result.program)
                push!(paths,trace)
                continue
            end
            if isnothing(coverage)
                image=construction_image(f,result.program,trace)
                push!(images,image)
                push!(paths,(;phase,old,value,status="candidate",image.definition))
                continue
            end
            # The read selection and negative examples are shared. Keep
            # one independently refutable binding per sufficient guard.
            guards=result.program.guards
            if !isnothing(wanted)
                project(v)=Tuple(v[i] for i in trace.selected)
                needed=Set(project(current[xy]) for xy in wanted)
                guards=filter(g->g.g in needed,guards)
            end
            if isempty(guards)
                push!(paths,merge(trace,(;status="outside_residual")))
                continue
            end
            names=String[]
            for g in guards
                isolated=merge(result.program,(;guards=[g]))
                image=construction_image(f,isolated,trace)
                push!(images,image)
                push!(names,image.definition)
            end
            push!(paths,(;phase,old,value,status="candidate",definition=first(names),siblings=names[2:end]))
        end
    end
    return (;paths,images,missing=d.missing)
end

effect_catalog(d)=semantic_hash((;version=EFFECT_CONSTRUCTION_VERSION,d.ports,d.alternatives))

function check_effect_image(image,d,catalog=effect_catalog(d))
    p=image.program
    core=(;image.binding,program=p,image.interface,image.lowering)
    f=EffectConstructionFrontier(semantic_hash((;image.binding,image.sources)),image.path.catalog,
        image.sources,image.binding)
    path=generation_path(f,core,image.path.route)
    route=image.path.route
    bound=if haskey(p,:transport_version)
        h,w=image.binding.extent
        x,y=only(p.readers).direction
        supported_effect_transport(p.transport_version) &&
            image.lowering==effect_lowering(p) &&
            any(a->a.key==0,d.alternatives) && (x,y)!=(0,0) && abs(x)<w && abs(y)<h &&
            p==transport_program(route,d) && length(route.transport.samples)==length(f.sources) &&
            allunique(route.transport.origins) && all(i->1<=i<=length(f.sources),route.transport.origins) &&
            all(s->s.status=="stationary" || (x,y) in s.choices,route.transport.samples)
    else
        p.split=="half" && image.lowering=="group_scatter_1" &&
            p.readers==getproperty.(d.ports[route.selected],:p)
    end
    bound && p.version===EFFECT_CONSTRUCTION_VERSION && image.interface=="before_to_phase_writes" &&
        image.path.catalog==catalog &&
        Base.structdiff(path,(;program=nothing))==image.path && image.definition==semantic_hash((;core...,path=path.definition)) &&
        all(g->length(g.g)==length(p.readers) && length(unique(g.origins))>=2,p.guards) ||
        error("Unbound generated effect program")
    return true
end

function effect_output_table(input,image,columns)
    p=image.program
    proofs=Dict(g.g=>string(i) for (i,g) in pairs(p.guards))
    rows=Dict{Tuple,String}()
    for (k,(x,y)) in pairs(columns.points)
        source=get(proofs,effect_guard(columns.columns,k),nothing)
        isnothing(source) || (rows[(x,y,p.value)]=source)
    end
    return effect_write_table(input,image,rows)
end

function effect_write_table(input,image,rows)
    p=image.program
    scope=RelationScope(input.scope.before,input.scope.frame,image.definition,input.scope.purpose,
        isnothing(p.phase.index) ? "final" : "indexed/$(p.phase.index)")
    header=[("X","before"),("Y","before"),("Color","predicted")]
    return RelationTable(header,scope,rows,true,true,true,input.scope.source,:prediction)
end

# Cache only the common read of a single frozen frame. The guard, proof,
# binding, output sort and admission are still evaluated per image.
effect_columns_key(p)=(p.old,p.readers)

function indexed_effect_columns(frame,p,chunk)
    cols=compiled_effect_columns(frame,p.old,p.readers;chunk)
    by_guard=Dict{Tuple,Vector{Pixel}}()
    for k in eachindex(cols.points)
        push!(get!(Vector{Pixel},by_guard,effect_guard(cols.columns,k)),cols.points[k])
    end
    (;by_guard,filtered=length(cols.points),cols.updates)
end

function indexed_effect_output(input,image,cols)
    p=image.program
    rows=Dict{Tuple,String}()
    for (i,g) in pairs(p.guards)
        proof=string(i)
        for (x,y) in get(cols.by_guard,g.g,())
            rows[(x,y,p.value)]=proof
        end
    end
    table=effect_write_table(input,image,rows)
    return (;table,cols.filtered,projected=cols.filtered*length(p.readers),cols.updates)
end

"""A binding can only be reused at its original sort, command and extent.
The generated table denotes the emitted relation, not a complete movie."""
function evaluate_effect_image(input,image;direct=false,chunk=length(input.pixels),d=derive_effect_decompositions())
    check_effect_image(image,d)
    run_checked_effect(input,image,d;direct,chunk)
end

function run_checked_effect(input,image,d;direct=false,chunk=length(input.pixels),shared=nothing)
    image.binding==(;input.scope.command,input.scope.extent,input.scope.purpose) ||
        error("Effect binding changed")
    frame=reshape(codeunits(input.pixels),input.scope.extent)
    p=image.program
    haskey(p,:transport_version) && return transport_table(input,image,frame,d;direct,chunk)
    if !direct && !isnothing(shared)
        cols=get!(shared,effect_columns_key(p)) do
            indexed_effect_columns(frame,p,chunk)
        end
        return indexed_effect_output(input,image,cols)
    end
    columns=if !direct
        compiled_effect_columns(frame,p.old,p.readers;chunk)
    elseif isnothing(shared)
        reference_effect_columns(frame,p.old,p.readers;decomposition=d)
    else
        # Do not mix the scalar witness with the compiled index.
        get!(shared,effect_columns_key(p)) do
            reference_effect_columns(frame,p.old,p.readers;decomposition=d)
        end
    end
    table=effect_output_table(input,image,columns)
    return (;table,filtered=length(columns.points),projected=length(columns.points)*length(p.readers),
        updates=get(columns,:updates,nothing))
end
