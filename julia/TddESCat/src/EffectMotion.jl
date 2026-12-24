# Resolve a failed uniform shift by learning WHICH groups are moving.
# Training has the whole colour difference. Execution sees only the
# bounded frame and a program containing folds, guards and a direction.
const EFFECT_MOTION=Base.ScopedValues.ScopedValue(false)

function motion_field(axis)
    axis in 0:2 || throw(ArgumentError("Unknown group projection"))
    algebra=only(a for a in EFFECT_FOLD_PRIMITIVES if axis==0 ? a.leaf=="unit" :
        a.leaf=="singleton" && a.view=="length")
    return (;axis,algebra)
end

# In the fused path visit only source-colour pixels. Iterate in column
# order so that the first member is the least (x,y), independently of
# chunk boundaries. The reference groups every pixel via Grounding.
function motion_groups(frame,source,arity;direct=false,chunk=length(frame))
    positive_integer(chunk) || throw(ArgumentError("Invalid motion slice"))
    steps=arity==4 ? FOUR_NEIGHBORS : arity==8 ? EIGHT_NEIGHBORS :
        throw(ArgumentError("Unknown component adjacency"))
    if direct
        all=color_components(frame,arity).groups
        return sort!([Pixel[(x,y) for (x,y,_) in g] for g in all if first(g)[3]==source];by=first)
    end
    points=Pixel[]
    for slice in Iterators.partition(CartesianIndices(frame),chunk),i in slice
        frame[i]==source && push!(points,(i[2]-1,i[1]-1))
    end
    open=Set(points)
    parts=Vector{Pixel}[]
    for start in points
        start in open || continue
        delete!(open,start)
        group=Pixel[start]
        for (x,y) in group, (u,v) in steps
            p=(x+u,y+v)
            p in open || continue
            delete!(open,p)
            push!(group,p)
        end
        push!(parts,group)
    end
    return parts
end

function motion_read(group,field,direct)
    a=field.axis
    if direct
        xs=a==0 ? group : [p[a] for p in group]
        return interpret_effect_fold(field.algebra,xs)
    end
    return a==0 ? length(group) : length(Set(p[a] for p in group))
end

# The only per-site labels are forced by the finite flow equation. Reuse
# the direction and the signed difference from the failed projection.
function motion_members(task,source,d)
    samples=NamedTuple[]
    for j in eachindex(task.rows)
        frame=task.rows[j].before
        diff=signed_difference(task,source,j)
        moving=Set{Pixel}()
        if !isempty(diff.lost)
            for start in diff.lost
                p=start
                while true
                    p in moving && error("Intersecting flow paths")
                    push!(moving,p)
                    p=(p[1]+d[1],p[2]+d[2])
                    checkbounds(Bool,frame,p[2]+1,p[1]+1) || error("Unproved motion direction")
                    frame[p[2]+1,p[1]+1]==source || break
                end
            end
        end
        push!(samples,(;moving,frame))
    end
    return samples
end

# Try a scalar carrier before paying to materialize projections. If two
# equal-size parts have opposite obligations, the next grammar layer can
# synthesize a set-valued carrier and a length projection instead.
function separate_motion_groups(instances,arity)
    reads=NamedTuple[]
    columns=Vector{Int}[]
    ambiguity=nothing
    for axes in ((0,),(1,2))
        for axis in axes
            field=motion_field(axis)
            push!(reads,field)
            push!(columns,[motion_read(item.group,field,false) for item in instances])
        end
        values=[Tuple(c[i] for c in columns) for i in eachindex(instances)]
        seen=Dict{Tuple,Int}()
        alias=nothing
        for (i,item) in pairs(instances)
            previous=get!(seen,values[i],i)
            if instances[previous].move!=item.move
                alias=(previous,i)
                break
            end
        end
        if !isnothing(alias)
            isnothing(ambiguity) || return (;status="unseparated_components",arity,ambiguity,alias)
            ambiguity=alias
            continue
        end
        rows=[(;summary=0,public_key=values[i],values=values[i],answer=r.move) for (i,r) in pairs(instances)]
        result=separate_readings(rows,[(;cost=1,inputs=()) for _ in reads])
        result.status===:solved || return (;status=string(result.status),arity)
        selected=result.selected
        positive=Dict{Tuple,BitSet}()
        negative=Set{Tuple}()
        for (r,v) in zip(instances,values)
            g=Tuple(v[i] for i in selected)
            if r.move
                push!(get!(BitSet,positive,g),r.j)
            else
                push!(negative,g)
            end
        end
        isempty(negative) && return (;status="uniform_motion",arity)
        isempty(positive) && return (;status="no_motion",arity)
        any(ids->length(ids)<2,Base.values(positive)) && return (;status="sparse_motion",arity)
        guards=[(;g=(g,),origins=collect(positive[g])) for g in sort!(collect(keys(positive)))]
        fixed=sort!(collect(negative))
        return (;status="candidate",arity,ambiguity,selected,guards,fixed,result.witnesses)
    end
    error("Missing motion separator")
end

function motion_partition(samples,source)
    trials=NamedTuple[]
    for arity in (4,8)
        instances=NamedTuple[]
        for (j,row) in pairs(samples)
            for group in motion_groups(row.frame,source,arity)
                move=first(group) in row.moving
                other=findfirst(p->(p in row.moving)!=move,group)
                # Every 4-connected path is also 8-connected. Enlarging
                # this component cannot separate two conflicting members.
                if !isnothing(other)
                    right=minimum(p for p in group if (p in row.moving)!=move)
                    push!(trials,(;status="mixed_component",arity,j,left=first(group),right))
                    return trials
                end
                push!(instances,(;j,move,group))
            end
        end
        proof=separate_motion_groups(instances,arity)
        push!(trials,(;proof...,groups=length(instances)))
        proof.status=="candidate" && return trials
    end
    return trials
end

function refine_motion(task,old,value,base)
    haskey(base,:arrival) && base.status=="departure_conflict" || return base
    # A partially matching target cannot be expressed by one yes/no
    # decision on the whole preimage. A departure needs a single output
    # on every loss, but need no longer move the entire old colour.
    entry=base.arrival
    arrival=haskey(entry,:refinement) && entry.refinement.status=="partial_disagreement"
    if !arrival
        last(base.samples).status in ("fractional","no_cover","unmoved_source") || return base
        for j in eachindex(task.rows)
            diff=signed_difference(task,old,j)
            length(diff.lost)==length(diff.gained) &&
                all(p->task.deltas[j][p]==value,diff.lost) || return base
        end
    end
    source=arrival ? value : old
    (;samples,choices)=transport_constraints(task,source)
    length(choices)==1 || return (;base...,selection=(;status="unresolved_direction",source,samples))
    d=only(choices)
    trials=get!(task.partitions,(source,d)) do
        motion_partition(motion_members(task,source,d),source)
    end
    origins=Int[]
    for (j,r) in pairs(task.rows)
        any(p->last(p)==value && r.before[first(p)[2]+1,first(p)[1]+1]==old,task.deltas[j]) &&
            push!(origins,j)
    end
    status=length(origins)<2 ? "unconfirmed_motion" : last(trials).status
    selection=(;status,source,arrival,trials)
    status=="candidate" || return (;base...,selection=(;selection...,samples))
    return (;samples,origins,good=choices,status,base,selection)
end

function motion_program(route,d)
    (;phase,old,value,transport)=route
    fit=transport.selection
    proof=last(fit.trials)
    fit.status==proof.status=="candidate" && proof.arity in (4,8) &&
        fit.source==(fit.arrival ? value : old) && !isempty(proof.selected) &&
        issorted(proof.selected) && allunique(proof.selected) &&
        all(i->i in 1:3,proof.selected) && !isempty(proof.guards) && !isempty(proof.fixed) ||
        error("Invalid motion classifier")
    groups=[only(g.g) for g in proof.guards]
    valid(key)=length(key)==length(proof.selected) && all(positive_integer,key)
    issorted(groups) && allunique(groups) && issorted(proof.fixed) && allunique(proof.fixed) &&
        isdisjoint(groups,proof.fixed) && all(valid,groups) && all(valid,proof.fixed) &&
        all(g->issorted(g.origins) && allunique(g.origins) && length(g.origins)>=2 &&
            all(i->positive_integer(i) && i<=length(transport.samples),g.origins),proof.guards) ||
        error("Unbound motion signature or support")
    fields=[motion_field(i-1) for i in proof.selected]
    reader=(;kind="motion",direction=only(transport.good),fit.source,fit.arrival,proof.arity,fields,proof.fixed)
    paths=[only(a for a in d.alternatives if a.key==0)]
    return (;version=EFFECT_CONSTRUCTION_VERSION,phase,old,value,paths,readers=[reader],proof.guards,
        transport_version=4,split="component_flow",output="phase_position_color",coverage="explicit")
end

# Unknown signature, out-of-bounds flow and a landing on a fixed site
# all invalidate the WHOLE computation, including earlier emitted rows.
function motion_table(input,image,frame,d;direct=false,chunk=length(frame))
    p=image.program
    r=only(p.readers)
    u,v=r.direction
    groups=motion_groups(frame,r.source,r.arity;direct,chunk)
    filtered=sum(length,groups;init=0)
    if direct
        branch=rebind_capability(d.plan,:fibres,:project_0,1)
        isnothing(branch) && error("Lost motion decomposition")
        cover=execute_capability(branch,(;frame,old=r.source))
        sum(length,values(cover);init=0)==filtered || error("Incomplete component cover")
    end
    rows=Dict{Tuple,String}()
    updates=projected=0
    function finish(valid)
        valid || empty!(rows)
        return (;table=effect_write_table(input,image,rows),filtered,projected,updates)
    end
    fixed=Set(r.fixed)
    proofs=Dict(only(g.g)=>string(i) for (i,g) in pairs(p.guards))
    moving=Dict{Pixel,String}()
    for group in groups
        key=Tuple(motion_read(group,f,direct) for f in r.fields)
        updates+=length(group)*length(r.fields)
        key in fixed && continue
        proof=get(proofs,key,nothing)
        isnothing(proof) && return finish(false)
        for q in group
            moving[q]=proof
        end
    end
    # Price every attempted projection, in public coordinate order even
    # when the first invalid destination cuts the traversal short.
    points=sort!(collect(keys(moving)))
    landed=direct ? Set{Pixel}() : nothing
    for (x,y) in points
        a,b=x+u,y+v
        projected+=1
        checkbounds(Bool,frame,b+1,a+1) || return finish(false)
        dest=frame[b+1,a+1]
        dest==r.source && !haskey(moving,(a,b)) && return finish(false)
        if direct
            push!(landed,(a,b))
        elseif r.arrival
            dest==p.old && (rows[(a,b,p.value)]=moving[(x,y)])
        else
            haskey(moving,(x-u,y-v)) || (rows[(x,y,p.value)]=moving[(x,y)])
        end
    end
    if direct
        if r.arrival
            for (x,y) in landed
                frame[y+1,x+1]==p.old && (rows[(x,y,p.value)]=moving[(x-u,y-v)])
            end
        else
            for (x,y) in setdiff(keys(moving),landed)
                rows[(x,y,p.value)]=moving[(x,y)]
            end
        end
    end
    return finish(true)
end
