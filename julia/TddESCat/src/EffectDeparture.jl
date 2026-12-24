# Signed preimage. X is the old colour, Y its next fibre and d != 0.
# An admissible partial translation splits X = M ⊔ F into moved and fixed
# sites with Y = (M+d) ⊔ F. To write exactly X \ (X+d), no fixed point
# may be written. Hence F ⊆ X+d. Disjointness from M+d forces F ⊆ F+d,
# impossible for a nonempty finite F. Consequently n = |X|, every loss
# must have the requested value, and n*d is the measured first moment.
const EFFECT_DEPARTURES=Base.ScopedValues.ScopedValue(false)

function signed_difference(task,value,j)
    get!(task.differences,(value,j)) do
        transport_difference(task.rows[j].before,task.deltas[j],value)
    end
end

function departure_sample(task,old,value,j)
    diff=signed_difference(task,old,j)
    loss,gain=length(diff.lost),length(diff.gained)
    reject(status;other=nothing,members=nothing,moment=nothing,tested=0)=
        (;loss,gain,status,other,members,moment,tested,choices=Pixel[])
    loss==gain || return reject("unbalanced")
    frame=task.rows[j].before
    if loss==0
        # Empty fibres impose no constraint. A nonempty finite fibre
        # always has a first point along a nonzero translation.
        return any(==(old),frame) ? reject("unmoved_source") : reject("stationary";members=0)
    end
    # Reject a mixed replacement before opening a single ray or
    # counting the source pixels. Use a canonical conflicting point.
    other=nothing
    for p in diff.lost
        task.deltas[j][p]==value && continue
        other=isnothing(other) ? p : min(other,p)
    end
    isnothing(other) || return reject("mixed_target";other)
    moment=transport_moment(diff.lost,diff.gained)
    moment==(0,0) && return reject("zero_moment";moment)
    members=count(==(old),frame)
    members>=loss || error("Invalid departure support")
    all(t->t%members==0,moment) || return reject("fractional";members,moment)
    d=moment .÷ members
    # Integral moment alone cannot prove the geometry. Retain only a
    # complete, disjoint ray cover of the entire original colour.
    transport_rays(frame,old,diff,d,members) || return reject("no_cover";members,moment,tested=1)
    return (;loss,gain,status="constrained",other,members,moment,tested=1,choices=Pixel[d])
end

function infer_effect_departure(task,old,value,arrival)
    arrival.status in ("no_common_transport","projection_conflict") || return arrival
    samples=NamedTuple[]
    origins=Int[]
    direction=nothing
    sites=0
    decline(status)=(;samples,origins=Int[],good=Pixel[],costs=NamedTuple[],status,arrival)
    for j in eachindex(task.rows)
        s=departure_sample(task,old,value,j)
        push!(samples,s)
        s.status=="stationary" && continue
        s.status=="constrained" || return decline("departure_conflict")
        d=only(s.choices)
        isnothing(direction) || d==direction || return decline("no_common_departure")
        direction=d
        sites+=s.members
        push!(origins,j)
    end
    length(origins)>=2 || return decline("unconfirmed_departure")
    return (;samples,origins,good=Pixel[direction],costs=[(;sites)],status="candidate",arrival)
end

function departure_program(route,d)
    (;phase,old,value,transport)=route
    transport.arrival.status in ("no_common_transport","projection_conflict") &&
        positive_integer(only(transport.costs).sites) || error("Unlicensed departure")
    reader=(;kind="transport",direction=only(transport.good),orientation="pull",source=old,member=false)
    paths=[only(a for a in d.alternatives if a.key==0)]
    # The guard is a genuine negative answer under a complete observed
    # domain. No pixel outside the input extent can supply a predecessor.
    guards=[(;g=(false,),transport.origins)]
    return (;version=EFFECT_CONSTRUCTION_VERSION,phase,old,value,paths,readers=[reader],guards,
        transport_version=3,split="fibre_difference",output="phase_position_color",coverage="explicit")
end

function departure_table(input,image,frame,d;direct=false,chunk=length(frame))
    positive_integer(chunk) || throw(ArgumentError("Invalid departure slice"))
    p=image.program
    reader=only(p.readers)
    dx,dy=reader.direction
    rows=Dict{Tuple,String}()
    filtered=projected=0
    if direct
        branch=rebind_capability(d.plan,:fibres,:project_0,1)
        isnothing(branch) && error("Lost departure decomposition")
        fibres=execute_capability(branch,(;frame,old=p.old))
        ps=Pixel[(i[2]-1,i[1]-1) for i in CartesianIndices(frame) if frame[i]==p.old]
        source=Set(ps[i] for indices in values(fibres) for i in indices)
        filtered=projected=length(source)
        arrivals=Set((x+dx,y+dy) for (x,y) in source)
        for (x,y) in setdiff(source,arrivals)
            rows[(x,y,p.value)]="1"
        end
    else
        for slice in Iterators.partition(CartesianIndices(frame),chunk), pos in slice
            frame[pos]==p.old || continue
            filtered+=1
            y,x=Tuple(pos)
            if checkbounds(Bool,frame,y-dy,x-dx)
                projected+=1
                frame[y-dy,x-dx]==reader.source && continue
            end
            rows[(x-1,y-1,p.value)]="1"
        end
    end
    return (;table=effect_write_table(input,image,rows),filtered,projected,updates=0)
end
