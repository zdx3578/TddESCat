# A frontier consists of whole translated writes, potentially separated
# from the command parameter and from a second, ongoing clock process.
struct BlockObservation
    index::Int
    x::Int
    y::Int
    w::Int
    h::Int
    old::Int
    new::Int
end

mutable struct BlockHistory
    clock::BitSet
    through::Int
    positive::Vector{BlockObservation}
    quiet::Vector{Int}
    axes::Dict{NTuple{4,Int},Vector{Tuple{BlockObservation,BlockObservation}}}
end
BlockHistory()=BlockHistory(BitSet(),0,BlockObservation[],Int[],Dict())
block_key(z)=(z.w,z.h,minmax(z.old,z.new)...)

# The domain of the clock may grow. Reopen evidence only on a change of
# domain or withdrawal. Otherwise extend the cached partition by one row.
function index_blocks!(bank,history,values)
    clock=BitSet(i for (i,v) in values if v>=0)
    if bank.clock!=clock || bank.through>length(history)
        empty!(bank.positive)
        empty!(bank.quiet)
        empty!(bank.axes)
        bank.clock=clock
        bank.through=0
    end
    for i in bank.through+1:length(history)
        row=history[i]
        f=row.original
        h=size(f,1)
        matches=0
        xlo,ylo=size(f,2),h
        xhi=yhi=-1
        a=b=-1
        for ix in eachindex(f)
            (f[ix]==row.result[ix] || ix in clock) && continue
            if matches==0
                a,b=Int(f[ix]),Int(row.result[ix])
            elseif a!=f[ix] || b!=row.result[ix]
                matches=-1
                break
            end
            x,y=divrem(ix-1,h)
            xlo=min(xlo,x)
            xhi=max(xhi,x)
            ylo=min(ylo,y)
            yhi=max(yhi,y)
            matches+=1
        end
        matches==0 && push!(bank.quiet,i)
        w,depth=xhi-xlo+1,yhi-ylo+1
        matches>1 && w*depth==matches || continue
        now=BlockObservation(i,xlo,ylo,w,depth,a,b)
        prior=isempty(bank.positive) ? nothing : last(bank.positive)
        push!(bank.positive,now)
        isnothing(prior) && continue
        prior.index==i-1 && history[i-1].segment==row.segment || continue
        first(history[i-1].command)==first(row.command) || continue
        block_key(prior)==block_key(now) && prior.old==now.old || continue
        dx,dy=now.x-prior.x,now.y-prior.y
        (dx==0 && abs(dy)==depth || dy==0 && abs(dx)==w) || continue
        push!(get!(Vector{Tuple{BlockObservation,BlockObservation}},bank.axes,block_key(now)),(prior,now))
    end
    bank.through=length(history)
    nothing
end

block_distance(a,b)=max(abs(a[2]-b[2]),abs(a[3]-b[3]))
on_corridor(z,t,dx)=dx==0 ? (z.x==t.x && mod(z.y-t.y,t.h)==0) :
                              (z.y==t.y && mod(z.x-t.x,t.w)==0)

function block_rule(bank,history,command)
    isempty(bank.axes) && return nothing
    # Bind a parameter to a supported family. The observed extent sets
    # the initial tolerance. Orthogonal jitter is allowed. Equal-distance
    # opposite commands and witnessed silent inputs can defeat the binding.
    candidates=BlockObservation[]
    anchor=nothing
    distance=typemax(Int)
    for z in bank.positive
        cmd=history[z.index].command
        first(cmd)==first(command) || continue
        d=block_distance(cmd,command)
        d<=max(z.w,z.h) || continue
        push!(candidates,z)
        if d<=distance
            anchor=z
            distance=d
        end
    end
    isnothing(anchor) && return nothing
    bucket=get(bank.axes,block_key(anchor),nothing)
    isnothing(bucket) && return nothing
    step=nothing
    support=Int[]
    for (a,b) in bucket
        first(history[b.index].command)==first(command) || continue
        dx,dy=b.x-a.x,b.y-a.y
        on_corridor(a,anchor,dx) || continue
        direction=a.old==anchor.old ? (dx,dy) : (-dx,-dy)
        !isnothing(step) && step!=direction && return nothing
        step=direction
        push!(support,a.index,b.index)
    end
    isnothing(step) && return nothing
    dx,dy=step
    normal=dx==0 ? 3 : 2
    lateral=5-normal
    radius=max(anchor.w,anchor.h)
    best=typemax(Int)
    choice=nothing
    disputed=false
    for z in candidates
        block_key(z)==block_key(anchor) && on_corridor(z,anchor,dx) || continue
        cmd=history[z.index].command
        d=abs(cmd[normal]-command[normal])
        d>best && continue
        if d==best
            disputed|=z.old!=choice.old
        else
            choice=z
            best=d
            disputed=false
        end
    end
    (disputed || isnothing(choice)) && return nothing
    if best>0
        for k in bank.quiet
            cmd=history[k].command
            first(cmd)==first(command) && cmd[normal]==command[normal] &&
                abs(cmd[lateral]-command[lateral])<=radius && return nothing
        end
    end
    choice.old!=anchor.old && ((dx,dy)=(-dx,-dy))
    push!(support,choice.index)
    (;target=choice,dx,dy,support=sort!(unique!(support)))
end

function block_front(frame,rule)
    (;dx,dy,target)=rule
    (;x,y,w,h,old,new)=target
    inside(u,v)=0<=u<=size(frame,2)-w && 0<=v<=size(frame,1)-h
    function majority(u,v,paint)
        inside(u,v) && 2count(==(paint),view(frame,v+1:v+h,u+1:u+w))>w*h
    end
    u,v=x,y
    while inside(u-dx,v-dy)
        u-=dx
        v-=dy
    end
    candidate=nothing
    blocked=false
    while inside(u,v)
        if majority(u-dx,v-dy,new) && majority(u,v,old)
            !isnothing(candidate) && return nothing
            candidate=(u,v)
        end
        if !inside(u+dx,v+dy) && majority(u,v,new)
            blocked=true
        end
        u+=dx
        v+=dy
    end
    isnothing(candidate) && return blocked ? (:edge,nothing) : nothing
    u,v=candidate
    patch=view(frame,v+1:v+h,u+1:u+w)
    # A transverse break in the input defeats a full-step movement.
    any(slice->all(!=(old),slice),eachslice(patch;dims=dx==0 ? 1 : 2)) &&
        return (:barrier,candidate)
    (:step,candidate)
end

function block_effect(bank,sweeps,frame,command,values,body;equalize=local_equalizer)
    any(v->v>=0,Base.values(values)) || return body,nothing
    history=sweeps.history
    index_blocks!(bank,history,values)
    rule=block_rule(bank,history,command)
    isnothing(rule) && return body,nothing
    front=block_front(frame,rule)
    isnothing(front) && return body,nothing
    (;target,dx,dy)=rule
    (;w,h,old,new)=target
    mode,location=front
    source=history[target.index]
    proof=(;sources=[history[i].event for i in rule.support],w,h,old,new,dx,dy,location,
            source=source.event,mode,counterexample=nothing)
    mode==:step || return Edit[],proof
    u,v=location
    possible=Set(history[z.index].command for z in bank.positive if
        (z.w,z.h,z.old,z.new)==(w,h,old,new) && on_corridor(z,target,dx))
    for t in history
        t.command in possible || continue
        same=all(t.original[j,i]==frame[j,i] && t.original[j-dy,i-dx]==frame[j-dy,i-dx]
                 for j in v+1:v+h,i in u+1:u+w)
        same || continue
        if all(t.result[j,i]==t.original[j,i] for j in v+1:v+h,i in u+1:u+w)
            return Edit[],merge(proof,(;mode=:stopped,counterexample=t.event))
        end
    end
    # Match the transported input against each original read. Disagreement
    # is local. Previously covered colours require additional evidence.
    pairs=Tuple{Int,Int}[(frame[j,i],old) for j in v+1:v+h for i in u+1:u+w]
    shared=equalize(pairs)
    length(shared)==length(pairs) || error("incomplete block equalizer")
    out=Edit[]
    for j in v+1:v+h, i in u+1:u+w
        current=Int(frame[j,i])
        if shared[(j-v-1)*w+i-u]
            push!(out,(i-1,j-1,old,new))
        elseif current!=new
            examples=[k for (k,t) in enumerate(history) if t.command==source.command &&
                      t.original[j,i]==current]
            if !isempty(examples) && all(k->history[k].result[j,i]==new,examples)
                push!(out,(i-1,j-1,current,new))
                append!(proof.sources,(history[k].event for k in examples))
            end
        end
    end
    unique!(proof.sources)
    out,proof
end
