# An extra output can invalidate full equality while leaving the original
# membership predicate intact. Ask whether a second set of writes has a
# shared clock and separately determined paths on the continuous prefix.
import ..MotionRevisions: Residual

function paths(layers)
    k=length(layers)
    k>=3 && all(layer->length(layer)==length(first(layers)),layers) || return nothing
    routes=NTuple{4,Int}[]
    for (x,y) in sort!(collect(first(layers)))
        direction=nothing
        for (u,v) in last(layers)
            dx,rx=divrem(u-x,k-1)
            dy,ry=divrem(v-y,k-1)
            (rx==ry==0 && (dx!=0 || dy!=0)) || continue
            all(t->(x+t*dx,y+t*dy) in layers[t+1],1:k-2) || continue
            isnothing(direction) || return nothing
            direction=(dx,dy)
        end
        isnothing(direction) && return nothing
        push!(routes,(x,y,direction...))
    end
    for t in 1:k-1
        Set((x+dx*t,y+dy*t) for (x,y,dx,dy) in routes)==layers[t+1] || return nothing
    end
    routes
end

function residual(m::Model,rows::Vector{Sample},history::Vector{Sample};invalid=Set{String}())
    m.mode==:unresolved && !isempty(history) || return nothing
    # An empty layer is evidence about time. It must also be withdrawable.
    ids=[r.event for r in history]
    projected=filter(r->r.command==m.command,history)
    allunique(ids) && isdisjoint(ids,invalid) && [r.event for r in projected]==m.sources &&
        length(rows)==length(projected) &&
        all(a.event==b.event && a.before==b.before && a.after==b.after && a.command==b.command
            for (a,b) in zip(rows,projected)) && last(history).event==last(m.sources) &&
        all(i->history[i].before==history[i-1].after,2:length(history)) ||
        throw(ArgumentError("Broken residual history"))
    remaining=Set{Int}()
    reads=copy(m.relative)
    for r in rows
        ps=points(r.before,m.prior)
        for p in ps
            v=readat(r.after,p)
            v in (m.prior,m.target) || push!(remaining,v)
        end
        filter!(d->all(p->(readat(r.before,p.+d)==m.target)==(readat(r.after,p)==m.target),ps),reads)
    end
    length(remaining)==1 && !isempty(reads) || return nothing
    extra=only(remaining)
    layers=Set{Point}[]
    counts=Int[]
    for h in history
        layer=Set(p for p in points(h.before,m.prior) if readat(h.after,p)==extra)
        push!(counts,Int(!isempty(layer)))
        isempty(layer) || push!(layers,layer)
    end
    routes=paths(layers)
    isnothing(routes) && return nothing
    clock=Residual.clocks(counts,"consensus")
    clock.status=="defined" && clock.count in (0,1) || return nothing
    frame=last(history).after
    writes=Set{Int}()
    k=length(layers)
    if clock.count==1
        for (x,y,dx,dy) in routes
            p=(x+dx*k,y+dy*k)
            readat(frame,p)==m.prior && relative_answer(frame,p,reads,m.prior,m.target)==m.prior ||
                return nothing
            push!(writes,site(frame,p))
        end
        length(writes)==length(routes) || return nothing
    end
    (;sources=ids,extra,reads,routes,counts,next=clock.count,writes=sort!(collect(writes)))
end

"""Retain the original answer when no additional process can be proved on the prefix."""
function composed(m::Model,rows::Vector{Sample},history::Vector{Sample};invalid=Set{String}())
    frame=last(rows).after
    result=forecast(m,last(rows).command,frame;invalid)
    plan=residual(m,rows,history;invalid)
    predictions=NTuple{7,Int}[]
    for row in result
        n=first(row)
        if isnothing(plan)
            value=last(row)
        elseif n in plan.writes
            value=plan.extra
        else
            y,x=divrem(n-1,size(frame,2))
            value=relative_answer(frame,(x+1,y+1),plan.reads,m.prior,m.target)
        end
        push!(predictions,(row...,value))
    end
    (;plan,predictions)
end
