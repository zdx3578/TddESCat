# Infer a translation from both the exposed and newly covered pixels.
# The intersection of the two supports need not change colour.
struct FootprintMove
    ink::Int
    bg::Int
    w::Int
    h::Int
    x::Int
    y::Int
    dx::Int
    dy::Int
end

mutable struct FootprintIndex
    clock::BitSet
    rows::Vector{Union{Nothing,Symbol,FootprintMove}}
    moving::Vector{Int}
end
FootprintIndex()=FootprintIndex(BitSet(),Union{Nothing,Symbol,FootprintMove}[],Int[])

function footprint_at(frame,ink,h,w)
    count(==(ink),frame)==h*w || return nothing
    x,y=divrem(findfirst(==(ink),vec(frame))-1,size(frame,1))
    y+h<=size(frame,1) && x+w<=size(frame,2) &&
        all(==(ink),view(frame,y+1:y+h,x+1:x+w)) || return nothing
    x,y
end

function footprint_observation(row,mask)
    f,g=row.original,row.result
    k=findfirst(i->f[i]!=g[i] && !(i in mask),1:length(f))
    isnothing(k) && return :idle
    a,b=f[k],g[k]
    changes=0
    for i in eachindex(f)
        (f[i]==g[i] || i in mask) && continue
        (f[i]==a && g[i]==b || f[i]==b && g[i]==a) || return nothing
        changes+=1
    end
    for (ink,bg) in ((a,b),(b,a))
        count(==(ink),f)>1 || continue
        x,y=divrem(findfirst(==(ink),vec(f))-1,size(f,1))
        u,v=divrem(findlast(==(ink),vec(f))-1,size(f,1))
        w,h=u-x+1,v-y+1
        h*w>1 || continue
        src=footprint_at(f,ink,h,w)
        isnothing(src) && continue
        dest=footprint_at(g,ink,h,w)
        isnothing(dest) && continue
        dx,dy=dest.-src
        ((dx==0)!=(dy==0)) || continue
        changes==2*(h*w-max(0,h-abs(dy))*max(0,w-abs(dx))) || continue
        return FootprintMove(ink,bg,w,h,x,y,dx,dy)
    end
    nothing
end

function footprint_index!(bank,hist,mask)
    if mask!=bank.clock || length(hist)<length(bank.rows)
        empty!(bank.rows)
        empty!(bank.moving)
        bank.clock=mask
    end
    for k in length(bank.rows)+1:length(hist)
        result=footprint_observation(hist[k],mask)
        push!(bank.rows,result)
        result isa FootprintMove && push!(bank.moving,k)
    end
end

function footprint_effect(bank,sweeps,frame,command,clock,body;equalize=local_equalizer)
    first(command) in 1:5 || return body,nothing
    hist=sweeps.history
    length(hist)>=2 || return body,nothing
    mask=BitSet(i for (i,v) in clock if v>=0)
    isempty(mask) && return body,nothing
    footprint_index!(bank,hist,mask)
    length(bank.moving)>=2 || return body,nothing
    moving=filter(k->hist[k].command==command,bank.moving)
    isempty(moving) && return body,nothing
    (;w,h,ink,bg,dx,dy)=bank.rows[last(moving)]
    for k in bank.moving
        t=bank.rows[k]
        (t.w,t.h,t.ink,t.bg)==(w,h,ink,bg) || return body,nothing
        hist[k].command==command && (t.dx,t.dy)!=(dx,dy) && return body,nothing
    end
    site=footprint_at(frame,ink,h,w)
    isnothing(site) && return body,nothing
    x,y=site
    # Project a previous refusal onto only the component parallel to
    # the motion. A successful crossing of that component defeats it.
    axis=dx==0 ? 2 : 1
    loc=site[axis]
    crossed=any(k->(axis==2 ? bank.rows[k].y : bank.rows[k].x)==loc,moving)
    stopped=nothing
    for (k,t) in enumerate(hist)
        t.command==command || continue
        isnothing(bank.rows[k]) && return body,nothing
        (crossed || bank.rows[k]!=:idle) && continue
        p=footprint_at(t.original,ink,h,w)
        !isnothing(p) && p[axis]==loc && (stopped=t.event)
    end
    outside=x+dx<0 || y+dy<0 || x+dx+w>size(frame,2) || y+dy+h>size(frame,1)
    mode=outside ? :edge : !isnothing(stopped) ? :stopped : :step
    proof=(;mode,x,y,w,h,ink,bg,dx,dy,source=hist[last(moving)].event,
        support=[hist[k].event for k in bank.moving],counterexample=stopped)
    mode==:step || return Edit[],proof
    pairs=Tuple{Int,Int}[]
    for j in y+dy+1:y+dy+h,i in x+dx+1:x+dx+w
        push!(pairs,(frame[j,i],x<i<=x+w && y<j<=y+h ? ink : bg))
    end
    shared=equalize(pairs)
    length(shared)==length(pairs) || error("incomplete footprint equalizer")
    all(shared) || return body,nothing
    image=copy(frame)
    image[y+1:y+h,x+1:x+w].=bg
    image[y+dy+1:y+dy+h,x+dx+1:x+dx+w].=ink
    edits(frame,image),proof
end
