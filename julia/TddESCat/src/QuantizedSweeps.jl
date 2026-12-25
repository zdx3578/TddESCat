# Parallel tracks can be one quantized display. A gated action has to
# produce a change outside this display in order to consume a tick.
# Reconstruct the timing separately in every continuous stretch.
function quantized_fit(track,history,width,extent,lag,gated)
    low,high=1,typemax(Int)
    elapsed=0
    prev=seg=lastq=-1
    samples=NTuple{5,Int}[]
    unit=track.stride
    for r in track.rows
        h=history[r.row]
        r.start%unit==0 && r.stop%unit==0 || return nothing
        fresh=prev+1!=r.row || h.segment!=seg || r.start!=lastq
        if fresh
            r.start==0 || return nothing
            elapsed=0
        end
        prev=r.row
        seg=h.segment
        lastq=r.stop
        param=h.command[2]>=0
        outside=h.changed-width*(r.stop-r.start)
        outside>=0 || return nothing
        charge=!(lag && fresh || gated && param && outside==0)
        charge || r.start==r.stop || return nothing
        elapsed+=charge
        y=r.stop÷unit
        if low==high && fld(elapsed*extent,low)!=y
            # A parameterized event can exceed a previously established
            # single advance. Re-anchor at the first phase compatible
            # with that public reading. Never use a jump to fit a duration.
            gated && param && charge && y>fld(elapsed*extent,low) || return nothing
            elapsed=cld(y*low,extent)
        end
        # y <= elapsed*extent/d < y+1
        low=max(low,fld(elapsed*extent,y+1)+1)
        y>0 && (high=min(high,fld(elapsed*extent,y)))
        low<=high || return nothing
        push!(samples,(fresh,param,outside,elapsed,y))
    end
    low==high && 0<elapsed<low || return nothing
    (;duration=low,phase=elapsed,lag,gated,samples)
end

function quantized_cohort(active,bank,frame,command,body,equalize)
    length(active)>=2 || return nothing
    s,t,q=first(active)
    u=t.stride
    u>1 && s.length%u==q%u==0 && t.active>=3 || return nothing
    extent=s.length÷u
    width=length(active)
    0<=q<s.length || return nothing
    all(active) do (a,b,v)
        a.length==s.length && a.step==s.step && a.old==s.old && a.new==s.new &&
            v==q && b.stride==u && b.rows==t.rows
    end || return nothing
    # No overlapping read sets. Count simultaneous writes only once.
    focus=BitSet(s.start+j*s.step for (s,_,_) in active for j in 0:s.length-1)
    length(focus)==s.length*width || return nothing
    history=bank.history
    x=last(t.rows)
    x.row==length(history) && x.stop==q && bank.segment==history[x.row].segment || return nothing
    any(r->history[r.row].command[2]>=0,t.rows) || return nothing
    for lag in (false,true), gated in (false,true)
        fit=quantized_fit(t,history,width,extent,lag,gated)
        isnothing(fit) && continue
        at(k)=fld(k*extent,fit.duration)
        pairs=unique(Tuple{Int,Int}[(at(row[4]),row[5]) for row in fit.samples])
        push!(pairs,(at(fit.phase)*u,q))
        checks=equalize(pairs)
        length(checks)==length(pairs) || error("incomplete phase equalizer")
        all(checks) || return nothing
        external=any(e->e[1]*size(frame,1)+e[2]+1 ∉ focus,body)
        ticking=!gated || command[2]<0 || external
        sources=[history[r.row].event for r in t.rows]
        delta=at(fit.phase+ticking)*u-q
        return (;proof=merge(fit,(;sources,external)),delta)
    end
    nothing
end
