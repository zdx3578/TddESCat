# A contiguous succession of equally sized repainted rectangles forms
# an observed path. It can suggest an experiment without asserting a goal
# or attributing all intermediate edits to the probed role.
function sweep_patch(window)
    raw=window.edits
    isempty(raw) && return nothing
    u,v=Int(raw[3]),Int(raw[4])
    x0=y0=typemax(Int)
    x1=y1=-1
    for i in 1:4:length(raw)
        raw[i+2]==u && raw[i+3]==v || return nothing
        x,y=Int(raw[i]),Int(raw[i+1])
        x0,y0=min(x0,x),min(y0,y)
        x1,y1=max(x1,x),max(y1,y)
    end
    w,h=x1-x0+1,y1-y0+1
    return 4*w*h==length(raw) ? (x0,y0,w,h,u,v) : nothing
end

function sweep_stride(a,b)
    (isnothing(a) || isnothing(b) || a[3:6]!=b[3:6]) && return nothing
    dx,dy=b[1]-a[1],b[2]-a[2]
    return ((abs(dx)==a[3] && dy==0) || (dx==0 && abs(dy)==a[4])) ? (dx,dy) : nothing
end

function swept_track(r)
    # Different intermediate paths can have the same endpoints.
    return get!(r.left.bindings,(:swept_track,r.event_id)) do
        measure_sweep(r)
    end
end

function measure_sweep(r)
    isnothing(r.pattern) && return nothing
    windows=r.pattern.windows
    length(windows)>=4 || return nothing
    # The first and last windows are reserved for the role's change
    # and restoration. Require one unambiguous run in between.
    patches=sweep_patch.(@view windows[2:end-1])
    stride=nothing
    start=stop=0
    for i in 2:length(patches)
        step=sweep_stride(patches[i-1],patches[i])
        isnothing(step) && continue
        if isnothing(stride)
            start=i-1
            stride=step
        elseif stride!=step || stop!=i-1
            return nothing
        end
        stop=i
    end
    isnothing(stride) && return nothing
    x,y,w,h,ink,paint=patches[start]
    u,v=patches[stop][1:2]
    area=(min(x,u),min(y,v),abs(x-u)+w,abs(y-v)+h)
    response_rect_value(r.before,area...)==ink && response_rect_value(r.after,area...)==ink || return nothing
    return (;phase=start+1,count=stop-start+1,patch=(x,y,w,h),stride,area,ink,paint)
end

function sweep_flash(r,box)
    x,y,w,h,ink=box
    function replacement(window,invert)
        raw=window.edits
        color=nothing
        n=0
        for k in 1:4:length(raw)
            x<=raw[k]<x+w && y<=raw[k+1]<y+h || continue
            old,new=Int(raw[k+2]),Int(raw[k+3])
            invert && ((old,new)=(new,old))
            old==ink && (isnothing(color) || color==new) || return nothing
            color=new
            n+=1
        end
        return n==w*h ? color : nothing
    end
    from=replacement(first(r.pattern.windows),false)
    isnothing(from) && return nothing
    return replacement(last(r.pattern.windows),true)==from ? from : nothing
end

function sweep_gap(area,box)
    x,y,w,h=area
    u,v,a,b=box[1:4]
    return max(x-u-a+1,u-x-w+1,0)+max(y-v-b+1,v-y-h+1,0)
end

include("ForkProbes.jl")

# Repeating a sweep at one origin cannot establish translation invariance.
# It can expose a new comparison when an independently reversible step
# would put the marked object on the observed path for the first time.
# Bind both halves to the fresh exposure or its actual, immediate landing.
function sweep_intersection!(result,rows,frame,ids,evidence,origin)
    (;trigger,track,box,sources,gap)=evidence
    exposure=last(sources).event
    r=last(rows)
    if gap>0
        r.event_id==exposure && origin==box || return
        for (id,landing) in role_landings(rows,frame,box,ids)
            (id==trigger || landing.visited) && continue
            iszero(sweep_gap(track.area,(landing.target...,box[3:5]...))) || continue
            contact=(;exposure,arrival=nothing)
            push!(get!(Vector{NamedTuple},result,id),(;evidence...,landing,remaining=0,contact))
        end
    elseif trigger in ids && length(rows)>=2 && rows[end-1].event_id==exposure
        id=first(r.command)
        1<=id<=5 && id!=trigger && get(r.left.roles,box[3:5],nothing)==origin || return
        approach=get(role_landings(@view(rows[1:end-1]),r.before,origin,(id,)),id,nothing)
        (isnothing(approach) || approach.visited || approach.target!=box[1:2]) && return
        contact=(;exposure,arrival=(;r.event_id,id,approach))
        push!(get!(Vector{NamedTuple},result,trigger),(;evidence...,landing=nothing,remaining=0,contact))
    end
end

function sweep_probes(rows,frame,screen,ids)
    result=Dict{Int,Vector{NamedTuple}}()
    length(rows)>=2 && !isempty(ids) || return result
    triggers=Set(first(r.command) for r in rows if 1<=first(r.command)<=5 &&
        !isnothing(r.pattern) && length(r.pattern.windows)>=4)
    for trigger in sort!(collect(triggers))
        group=filter(r->first(r.command)==trigger,rows)
        length(group)>=2 || continue
        track=swept_track(first(group))
        isnothing(track) && continue
        if !all(r->swept_track(r)==track,@view(group[2:end]))
            propose_fork!(result,rows,frame,screen,ids,trigger,group)
            continue
        end
        for key in sort!(collect(keys(screen.roles)))
            box=screen.roles[key]
            isnothing(box) && continue
            positions=[get(r.left.roles,key,nothing) for r in group]
            any(isnothing,positions) && continue
            all(get(r.right.roles,key,nothing)==b && sweep_gap(track.area,b)>0
                for (r,b) in zip(group,positions)) || continue
            flash=sweep_flash(first(group),first(positions))
            !isnothing(flash) && all(sweep_flash(r,b)==flash for (r,b) in zip(group,positions)) || continue
            all(!isnothing(get(r.left.roles,key,nothing)) && !isnothing(get(r.right.roles,key,nothing))
                for r in rows) || continue
            u,v,w,h=track.area
            x,y,a,b,c=box
            all(frame[j+1,i+1]==(x<=i<x+a && y<=j<y+b ? c : track.ink)
                for i in u:u+w-1 for j in v:v+h-1) || continue
            gap=sweep_gap(track.area,box)
            sources=[(event=r.event_id,origin=b[1:2]) for (r,b) in zip(group,positions)]
            evidence=(;trigger,track,box,flash,gap,sources)
            if allequal(positions)
                sweep_intersection!(result,rows,frame,ids,evidence,first(positions))
            elseif iszero(gap)
                trigger in ids || continue
                push!(get!(Vector{NamedTuple},result,trigger),(;evidence...,landing=nothing,remaining=0))
            else
                for (id,landing) in role_landings(rows,frame,box,ids)
                    id==trigger && continue
                    remaining=sweep_gap(track.area,(landing.target...,key...))
                    remaining<gap || continue
                    push!(get!(Vector{NamedTuple},result,id),(;evidence...,landing,remaining))
                end
            end
        end
    end
    return result
end
