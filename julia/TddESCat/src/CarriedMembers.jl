# Learn carried neighbours from common displacements. A carrier may
# lengthen across the displacement while the repeated transverse readings
# remain the same. Negative examples must include its destination.
struct RebindCarry
    event::String
    command::Command
    body::RebindBody
    step::RebindPoint
    cells::Vector{Tuple{Int,Int,UInt8,UInt8,UInt8}}
end
struct RebindTransport
    cases::Dict{Tuple{RebindClass,Int,Int},Vector{RebindCarry}}
    under::Dict{RebindPoint,Tuple{UInt8,UInt8,String}}
end
RebindTransport()=RebindTransport(Dict(),Dict())
rebind_carrier(body,key)=(key,body.width,body.height)

function rebind_collect!(transport,body,key,movement,before,after,command,event,done)
    turn,u,v=movement
    turn==0 && xor(iszero(u),iszero(v)) && iseven(u) && iseven(v) || return
    dx,dy=u÷2,v÷2
    abs(dx)>=body.width || abs(dy)>=body.height || return
    max(abs(dx),abs(dy))<=max(body.width,body.height) || return
    firstx,firsty,_=first(body.form)
    point=(body.column+firstx,body.row+firsty)
    (point,(dx,dy)) in done && return
    stack=[point]
    seen=Set{RebindPoint}()
    source=Set{RebindPoint}()
    colors=Set{UInt8}()
    while !isempty(stack)
        p=pop!(stack)
        p in seen && continue
        push!(seen,p)
        x,y=p
        checkbounds(Bool,before,y+1,x+1) && checkbounds(Bool,before,y+dy+1,x+dx+1) || continue
        color=before[y+1,x+1]
        color!=after[y+1,x+1] && color==after[y+dy+1,x+dx+1] &&
            color!=before[y+dy+1,x+dx+1] || continue
        push!(source,p)
        push!(colors,color)
        push!(stack,(x-1,y),(x+1,y),(x,y-1),(x,y+1))
    end
    length(colors)>1 || return
    # A carrying support must span the entire component in the direction
    # of movement. A small changing texture inside that span is not a pivot.
    all(p->dx==0 ? body.row<=p[2]<body.row+body.height :
        body.column<=p[1]<body.column+body.width,source) || return
    all(p->(body.column+p[1],body.row+p[2]) in source,body.form) || return
    any(p->(p[1]+dx,p[2]+dy) in source,source) && return
    rule=RebindCarry(event,command,body,(dx,dy),Tuple{Int,Int,UInt8,UInt8,UInt8}[])
    for (x,y) in source
        push!(done,((x,y),(dx,dy)))
        paint=before[y+1,x+1]
        landing=before[y+dy+1,x+dx+1]
        push!(rule.cells,(x-body.column,y-body.row,paint,after[y+1,x+1],landing))
        # If the displaced colour was also carried onward there is no
        # public evidence that it remains beneath the new occupant.
        i,j=x+2dx+1,y+2dy+1
        pushed=checkbounds(Bool,after,j,i) && before[j,i]!=after[j,i] && after[j,i]==landing
        pushed || (transport.under[(x+dx,y+dy)]=(paint,landing,event))
    end
    sort!(rule.cells)
    push!(get!(Vector{RebindCarry},transport.cases,rebind_carrier(body,key)),rule)
end

function rebind_slot(body,dx,x,y)
    dx==0 ? (clamp(x,-1,body.width),y) : (x,clamp(y,-1,body.height))
end

function rebind_freight(mem,body,frame,rows,step,adjacent)
    dx,dy=step
    moving=Set{UInt8}()
    for ((key,_,_),evidence) in mem.transport.cases
        any(r->r.step==step,evidence) && push!(moving,key[2])
    end
    # A member may cross its own support. A distinct learned carrier
    # occupying the destination requires additional interaction evidence.
    delete!(moving,body.primary)
    palette=Dict{RebindPoint,Set{UInt8}}()
    fills=Dict{RebindPoint,Set{UInt8}}()
    grounds=Dict{RebindPoint,Set{UInt8}}()
    releases=Dict{RebindPoint,Set{UInt8}}()
    for row in rows
        for (x,y,paint,k,terrain) in row.cells
            slot=rebind_slot(body,dx,x,y)
            push!(get!(Set{UInt8},palette,slot),paint)
            push!(get!(Set{UInt8},fills,slot),k)
            push!(get!(Set{UInt8},grounds,slot),terrain,k)
            pos=(row.body.column+x,row.body.row+y)
            push!(get!(Set{UInt8},releases,pos),k)
        end
    end
    x0,y0,_=first(body.form)
    pending=RebindPoint[(x0,y0)]
    seen=Set{RebindPoint}()
    src=Dict{RebindPoint,UInt8}()
    projected=Dict{RebindPoint,UInt8}()
    source=String[]
    while !isempty(pending)
        p=pop!(pending)
        p in seen && continue
        push!(seen,p)
        x,y=p
        i,j=body.column+x,body.row+y
        slot=rebind_slot(body,dx,x,y)
        haskey(palette,slot) && checkbounds(Bool,frame,j+1,i+1) || continue
        paint=frame[j+1,i+1]
        paint in palette[slot] || continue
        checkbounds(Bool,frame,j+dy+1,i+dx+1) || return nothing
        landing=frame[j+dy+1,i+dx+1]
        landing in fills[slot] && landing ∉ moving && landing!=paint || return nothing
        covers=adjacent ? get(mem.transport.under,(i,j),nothing) : nothing
        prior=get(releases,(i,j),nothing)
        k=if !isnothing(covers) && covers[1]==paint && covers[2] in grounds[slot]
            push!(source,covers[3])
            covers[2]
        elseif !isnothing(prior) && length(prior)==1
            only(prior)
        elseif length(fills[slot])==1
            only(fills[slot])
        else
            return nothing
        end
        src[(i,j)]=k
        projected[(i+dx,j+dy)]=paint
        push!(pending,(x-1,y),(x+1,y),(x,y-1),(x,y+1))
    end
    length(src)>length(body.form) || return nothing
    all(p->haskey(src,(body.column+p[1],body.row+p[2])),body.form) || return nothing
    any(p->haskey(src,p),keys(projected)) && return nothing
    (;dst=merge!(projected,src),source=unique!(source))
end

function rebind_transport!(taken,mem,roles,frame,command,trace,adjacent)
    for (body,key) in roles
        (body.mixed || length(body.form)==1) && continue
        bucket=get(mem.transport.cases,rebind_carrier(body,key),nothing)
        isnothing(bucket) && continue
        support=filter(row->row.command==command && row.body.form==body.form && row.body.inside==body.inside,bucket)
        isempty(support) && continue
        step=first(support).step
        all(row->row.step==step,support) || continue
        dx,dy=step
        rows=filter(row->row.body.form==body.form && row.body.inside==body.inside && row.step in (step,(-dx,-dy)),bucket)
        proposal=rebind_freight(mem,body,frame,rows,step,adjacent)
        isnothing(proposal) && continue
        (;dst,source)=proposal
        motion=(0,2dx,2dy)
        conflict=RebindEvent[]
        for row in mem.records
            row.command==command && size(row.before)==size(frame) || continue
            all(p->row.before[p[2]+1,p[1]+1]==frame[p[2]+1,p[1]+1],keys(dst)) || continue
            any(p->row.after[p[2]+1,p[1]+1]!=dst[p],keys(dst)) && push!(conflict,row)
        end
        if isempty(conflict)
            rebind_commit!(taken,dst,trace,:transport,frame,mem.records;body,motion,source,support=rows)
        elseif !isnothing(trace)
            rebind_note!(trace,:transport,:counterexample,mem.records;body,motion,source,support=rows,conflict)
        end
    end
end
