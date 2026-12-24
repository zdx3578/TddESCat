# Infer a partial translation from whole phase differences. X and Y are
# colour fibres, not tracked objects. No object identity or child label
# from Y is available to the resulting pre-action program.
const EFFECT_TRANSPORT_VERSION=6
supported_effect_transport(v)=v===1 || v===2 || v===3 || v===4 || v===5 || v===EFFECT_TRANSPORT_VERSION
const EFFECT_TRANSPORT=Base.ScopedValues.ScopedValue(false)

function transport_difference(frame,delta,value)
    lost=Pixel[]
    gained=Pixel[]
    for (p,v) in delta
        x,y=p
        if frame[y+1,x+1]==value
            push!(lost,p)
        elseif v==value
            push!(gained,p)
        end
    end
    return (;lost,gained)
end

# A child count cannot distinguish opposite directions. Bind each
# projection to a conservation equation. Skip both projections entirely
# if the zero-order constraint is already false.
function transport_moment(loss,gain;cut="half")
    !isempty(loss) && length(loss)==length(gain) || throw(ArgumentError("Unbalanced difference"))
    fold(ps)=run_effect_fold(ps,identity,(a,b)->(a[1]+b[1],a[2]+b[2]);cut)
    a,b=fold(loss),fold(gain)
    return (b[1]-a[1],b[2]-a[2])
end

# If n members move by d, n*d = sum(Y)-sum(X). Test only multiples of
# the primitive direction that divide the measured moment, within the
# actual extent. No pairs of points or rectangle of guessed offsets.
function transport_divisors(extent,moment,loss)
    h,w=extent
    g=gcd(moment...)
    g==0 && return Tuple{Pixel,Int}[]
    loss>0 || throw(ArgumentError("Missing transport support"))
    u,v=moment .÷ g
    bound=g÷loss
    u==0 || (bound=min(bound,(w-1)÷abs(u)))
    v==0 || (bound=min(bound,(h-1)÷abs(v)))
    return Tuple{Pixel,Int}[((k*u,k*v),g÷k) for k in 1:bound if g%k==0 && g÷k<=h*w-loss]
end

# Along each finite ray the moved membership is forced:
# m(p) = m(p-d) + 1_X(p) - 1_Y(p). A gap starts at X\Y and closes
# at Y\X. Every open step is in X. Strict progress follows from d!=0.
function transport_rays(frame,value,difference,d,n)
    dx,dy=d
    (dx,dy)!=(0,0) || throw(ArgumentError("Non-progressing ray"))
    starts=Set(difference.lost)
    ends=Set(difference.gained)
    length(starts)==length(ends)>0 || return false
    visits=0
    for (x,y) in starts
        while true
            visits+=1
            visits<=n || return false
            x+=dx
            y+=dy
            (x,y) in starts && return false
            if (x,y) in ends
                delete!(ends,(x,y))
                break
            end
            checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==value || return false
        end
    end
    return visits==n && isempty(ends)
end

function transport_fibre(frame,value,difference;cut="half")
    loss=length(difference.lost)
    gain=length(difference.gained)
    reject(status)=(;loss,gain,status,moment=nothing,tested=0,choices=Pixel[])
    loss==gain || return reject("unbalanced")
    loss==0 && return reject("stationary")
    moment=transport_moment(difference.lost,difference.gained;cut)
    trials=transport_divisors(size(frame),moment,loss)
    choices=sort!(Pixel[d for (d,n) in trials if transport_rays(frame,value,difference,d,n)])
    status=isempty(choices) ? "no_ray" : "constrained"
    return (;loss,gain,status,moment,tested=length(trials),choices)
end

# One phase can contain multiple output colours and multiple old colours
# for a single value. Reuse the conservation proof once per value, and
# the preimage projection once per surviving direction. Index a frame
# only when every non-empty difference has a compatible witness.
function transport_phase(rows,phase,deltas)
    task=(;rows,phase,deltas,fibres=Dict{Int,NamedTuple}(),
        projections=Dict{Tuple{Int,Pixel,Int},NamedTuple}())
    EFFECT_DEPARTURES[] || return task
    signed=(;task...,differences=Dict{Tuple{Int,Int},NamedTuple}())
    return EFFECT_MOTION[] ? (;signed...,partitions=Dict{Tuple{Int,Pixel},Vector{NamedTuple}}()) : signed
end

function transport_constraints(task,value)
    get!(task.fibres,value) do
        samples=NamedTuple[]
        live=nothing
        for (j,r) in pairs(task.rows)
            delta=haskey(task,:differences) ? signed_difference(task,value,j) :
                transport_difference(r.before,task.deltas[j],value)
            sample=transport_fibre(r.before,value,delta)
            push!(samples,sample)
            sample.status=="stationary" && continue
            live=isnothing(live) ? copy(sample.choices) : intersect!(live,sample.choices)
            isempty(live) && break
        end
        (;samples,choices=something(live,Pixel[]))
    end
end

# These counts are for synthesis only. The executable reader will not
# see a delta, an observed target list, a source ID or a future mask.
function transport_projection(task,value,d,j)
    get!(task.projections,(value,d,j)) do
        dx,dy=d
        frame=task.rows[j].before
        delta=task.deltas[j]
        actual=zeros(Int,256)
        predicted=zeros(Int,256)
        matched=zeros(Int,256)
        pull=zeros(Int,256)
        scatter=0
        for ((x,y),v) in delta
            v==value && (actual[1+frame[y+1,x+1]]+=1)
        end
        for i in CartesianIndices(frame)
            y,x=Tuple(i)
            prior=Int(frame[i])
            if prior!=value
                checkbounds(Bool,frame,y-dy,x-dx) && (pull[1+prior]+=1)
                continue
            end
            y+=dy
            x+=dx
            checkbounds(Bool,frame,y,x) || continue
            scatter+=1
            old=Int(frame[y,x])
            old==value && continue
            predicted[1+old]+=1
            get(delta,(x-1,y-1),old)==value && (matched[1+old]+=1)
        end
        (;actual,predicted,matched,pull,scatter)
    end
end

function infer_effect_transport(task,old,value;repair=EFFECT_TRANSPORT_GUARDS[])
    arrival=infer_effect_arrival(task,old,value;repair)
    haskey(task,:differences) || return arrival
    departure=infer_effect_departure(task,old,value,arrival)
    return haskey(task,:partitions) ? refine_motion(task,old,value,departure) : departure
end

function infer_effect_arrival(task,old,value;repair)
    0<=old<=255 && 0<=value<=255 && old!=value || throw(ArgumentError("Invalid colour question"))
    (;samples,choices)=transport_constraints(task,value)
    good=Pixel[]
    origins=Int[]
    exclusions=NamedTuple[]
    costs=NamedTuple[]
    for d in choices
        k=1+old
        pull=scatter=0
        support=Int[]
        for j in eachindex(task.rows)
            a=transport_projection(task,value,d,j)
            if !(a.actual[k]==a.predicted[k]==a.matched[k])
                push!(exclusions,(;d,conflict=j,actual=a.actual[k],predicted=a.predicted[k],matched=a.matched[k]))
                break
            end
            pull+=a.pull[k]
            scatter+=a.scatter
            a.actual[k]>0 && push!(support,j)
            if j==lastindex(task.rows)
                push!(good,d)
                push!(costs,(;pull,scatter))
                isempty(origins) && append!(origins,support)
            end
        end
    end
    status=isempty(choices) ? "no_common_transport" : isempty(good) ? "projection_conflict" :
        length(origins)<2 ? "unconfirmed_transport" : length(good)>1 ? "ambiguous_transport" : "candidate"
    result=(;samples,exclusions,origins,good,costs,status)
    repair && status=="projection_conflict" && length(choices)==1 || return result
    refinement=repair_transport(task,old,value,only(choices))
    refinement.status=="candidate" || return (;result...,refinement)
    return (;result...,refinement,refinement.origins,good=choices,costs=[refinement.cost],status="candidate")
end

function transport_program(route,d)
    (;phase,old,value,transport)=route
    transport.status=="candidate" && length(transport.origins)>=2 || error("Missing transport evidence")
    haskey(transport,:selection) && return motion_program(route,d)
    haskey(transport,:arrival) && return departure_program(route,d)
    (;pull,scatter)=only(transport.costs)
    direction=only(transport.good)
    orientation=pull<=scatter ? "pull" : "scatter"
    reader=(;kind="transport",direction,orientation)
    corrected=haskey(transport,:refinement)
    readers=corrected ? [(;reader...,context=transport.refinement.readers)] : [reader]
    guards=corrected ? transport.refinement.guards : [(;g=(value,),transport.origins)]
    paths=[only(a for a in d.alternatives if a.key==0)]
    return (;version=EFFECT_CONSTRUCTION_VERSION,phase,old,value,paths,readers,guards,
        transport_version=corrected ? 2 : 1,split="shifted_fibre",output="phase_position_color",coverage="explicit")
end

# Reference: intersect independently materialized, typed fibres. Lowered:
# start in the cheaper training orientation, translate once per eligible
# site and read the other end. A fixed translation is injective, so no
# cross-chunk winner or reduction order is needed. Each guard proof
# binds its own training witnesses and the predecessor target - d.
function transport_table(input,image,frame,d;direct=false,chunk=length(frame))
    positive_integer(chunk) || throw(ArgumentError("Invalid transport slice"))
    p=image.program
    p.transport_version in (4,5) && return motion_table(input,image,frame,d;direct,chunk)
    p.transport_version===3 && return departure_table(input,image,frame,d;direct,chunk)
    reader=only(p.readers)
    dx,dy=reader.direction
    rows=Dict{Tuple,String}()
    filtered=projected=updates=0
    pull=reader.orientation=="pull"
    guarded=haskey(reader,:context)
    counts=guarded ? Dict(field.colour=>0 for field in reader.context) : nothing
    counted=guarded ? BitSet(field.colour+1 for field in reader.context if field.kind=="count") : nothing
    if direct
        branch=rebind_capability(d.plan,:fibres,:project_0,1)
        isnothing(branch) && error("Lost transport decomposition")
        function sites(old)
            fibres=execute_capability(branch,(;frame,old))
            ps=Pixel[(i[2]-1,i[1]-1) for i in CartesianIndices(frame) if frame[i]==old]
            return Set(ps[i] for indices in values(fibres) for i in indices)
        end
        source=sites(p.value)
        target=sites(p.old)
        filtered=length(source)+length(target)
        if guarded
            counts=frontier_context(frame,p.old,p.value,reader.direction,pull)
            updates=sum(c->c+1 in counted ? counts[c] : 1,
                intersect(keys(counts),(field.colour for field in reader.context));init=0)
        end
        for (x,y) in source
            projected+=1
            (x+dx,y+dy) in target && (rows[(x+dx,y+dy,p.value)]="1")
        end
    else
        a,b=pull ? (p.old,p.value) : (p.value,p.old)
        u,v=pull ? (-dx,-dy) : (dx,dy)
        for slice in Iterators.partition(CartesianIndices(frame),chunk), pos in slice
            frame[pos]==a || continue
            filtered+=1
            y,x=Tuple(pos)
            inside=checkbounds(Bool,frame,y+v,x+u)
            other=inside ? Int(frame[y+v,x+u]) : -1
            if guarded && haskey(counts,other) && (counts[other]==0 || other+1 in counted)
                counts[other]+=1
                updates+=1
            end
            inside || continue
            projected+=1
            other==b || continue
            tx,ty=pull ? (x-1,y-1) : (x+u-1,y+v-1)
            rows[(tx,ty,p.value)]="1"
        end
    end
    if guarded && !isempty(rows)
        guard=transport_guard_index(p,counts)
        if isnothing(guard)
            empty!(rows)
        elseif guard!=1
            for k in keys(rows)
                rows[k]=string(guard)
            end
        end
    end
    return (;table=effect_write_table(input,image,rows),filtered,projected,updates)
end
