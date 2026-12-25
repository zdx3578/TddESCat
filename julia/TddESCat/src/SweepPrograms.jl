# An observed transition may be an advancing boundary. Bind its direction,
# original uniform interval and the two colours, never a named screen edge.
struct Sweep
    start::Int
    step::Int
    length::Int
    old::UInt8
    new::UInt8
end

struct EffectTrial
    original::Matrix{UInt8}
    result::Matrix{UInt8}
    command::Command
    event::String
    before::String
    changed::Int
    segment::Int
end
struct SweepRead
    row::Int
    start::Int
    stop::Int
end

mutable struct SweepTrack
    rows::Vector{SweepRead}
    active::Int
    stride::Int
    distinct::Set{Int}
    broken::Bool
end
SweepTrack()=SweepTrack(SweepRead[],0,0,Set{Int}(),false)

mutable struct SweepBank
    tracks::Dict{Sweep,SweepTrack}
    history::Vector{EffectTrial}
    segment::Int
end
SweepBank()=SweepBank(Dict{Sweep,SweepTrack}(),EffectTrial[],1)

function progression(frame,s::Sweep)
    pos=s.start
    k=0
    while k<s.length && frame[pos]==s.new
        pos+=s.step
        k+=1
    end
    for j in k+1:s.length
        frame[pos]==s.old || return -1
        pos+=s.step
    end
    k
end
function advance_sweep!(t::SweepTrack,s::Sweep,row::EffectTrial,i::Int)
    t.broken && return
    start=progression(row.original,s)
    (start<0 || start==s.length) && return
    stop=progression(row.result,s)
    # An unobservable frontier does not license a reverse displacement.
    # Retain past evidence and start a new clock interval at a later
    # directly readable frontier. An observed reversal still refutes it.
    stop<0 && length(t.distinct)>=2 && return
    if stop<start || (stop-start)^2>s.length
        t.broken=true
        return
    end
    if stop>start
        t.active+=1
        t.stride=gcd(t.stride,stop-start)
        push!(t.distinct,start)
    end
    push!(t.rows,SweepRead(i,start,stop))
end

# Only endpoints of maximal uniform runs can initiate a new binding.
function propose_sweeps!(bank,before,after,changes)
    h,w=size(before)
    for (x,y,old,new) in changes
        pos=x*h+y+1
        for (d,back,room,L) in ((1,y,h-y,h),(-1,h-1-y,y+1,h),(h,x,w-x,w),(-h,w-1-x,x+1,w))
            room*2<L && continue
            back>0 && before[pos-d]==old && continue
            n=1
            while n<room && before[pos+n*d]==old
                n+=1
            end
            2n>=L || continue
            m=0
            while m<back && before[pos-(m+1)*d]==new
                m+=1
            end
            axis=Sweep(pos-m*d,d,n+m,old,new)
            haskey(bank.tracks,axis) && continue
            z=progression(after,axis)
            m<z<axis.length || continue
            (z-m)^2<=axis.length || continue
            t=SweepTrack()
            for (i,row) in enumerate(bank.history)
                advance_sweep!(t,axis,row,i)
                t.broken && break
            end
            bank.tracks[axis]=t
        end
    end
end

function sweep_learn!(bank::SweepBank,row::EffectTrial,changes)
    1<=first(row.command)<=6 || error("isolated command in sweep training")
    size(row.original)==size(row.result) && (isempty(bank.history) ||
        size(row.original)==size(last(bank.history).original)) || error("unaligned sweep")
    for (axis,t) in bank.tracks
        advance_sweep!(t,axis,row,length(bank.history)+1)
    end
    push!(bank.history,row)
    propose_sweeps!(bank,row.original,row.result,changes)
    nothing
end

# Rates are integer block counts. An empty consequence constrains the
# admissible slope and phase just as much as a visible advance.
function sweep_rate(counts,tick=length(counts))
    n=length(counts)
    n==0 && return nothing
    0<=tick<=n || error("invalid sweep phase")
    all(==(first(counts)),counts) && return first(counts)
    lo,hi=0//1,(maximum(counts)+1)//1
    i=0
    for k in 1:n
        i+=counts[k]
        lo=max(lo,(i-1)//k)
        hi=min(hi,(i+1)//k)
        hi>lo || return nothing
    end
    # Check the simplest discrete rate first. A rational is feasible
    # precisely when all intercept intervals have a common point.
    for den in 1:n+1
        for num in floor(Int,den*lo)+1:ceil(Int,den*hi)-1
            gcd(num,den)==1 || continue
            low,high=0,den-1
            qprev=0
            for k in 1:n
                qprev+=counts[k]
                residual=den*qprev-num*k
                low=max(low,residual)
                high=min(high,residual+den-1)
                low>high && break
            end
            low<=high || continue
            intercept=clamp(den÷2,low,high)
            return fld(num*(tick+1)+intercept,den)-fld(num*tick+intercept,den)
        end
    end
    nothing
end

# A reset or isolated action contributes no transition. A witnessed new
# start may reuse an earlier fitted rate, but never a previous clock tick.
function sweep_model(t,history)
    reference=Int[]
    witnesses=Int[]
    current=Int[]
    events=Int[]
    steps=0
    lastseg=lastrow=-1
    inconsistent=false
    for r in t.rows
        seg=history[r.row].segment
        if seg!=lastseg || r.row!=lastrow+1 || r.start!=steps
            empty!(current)
            empty!(events)
            steps=r.start
        end
        lastseg=seg
        lastrow=r.row
        if (isempty(current) && r.start==0) || !isempty(current)
            push!(current,(r.stop-r.start)÷t.stride)
            push!(events,r.row)
            if length(reference)<length(current)
                push!(reference,last(current))
                push!(witnesses,r.row)
            elseif reference[length(current)]!=last(current)
                inconsistent=true
            end
        end
        steps=r.stop
    end
    (;reference,current,events,inconsistent,witnesses)
end


include("QuantizedSweeps.jl")
include("GatedRates.jl")
include("DwellPrograms.jl")

# A finite uniform track may be a rounded display of a whole
# number of successful ticks. Intersect denominator bounds directly.
function endpoint_rate(counts,extent)
    isempty(counts) && return nothing
    extent>0 || return nothing
    lower=1
    upper=extent
    total=0
    for (k,v) in pairs(counts)
        v>=1 || return nothing
        total+=v
        total<=extent || return nothing
        lower=max(lower,fld(2k*extent,2total+1)+1)
        upper=min(upper,fld(2k*extent,2total-1))
        lower<=upper || return nothing
    end
    lower==upper ? lower : nothing
end

# Infer all integer durations of a regularly rounded display. Empty
# transitions constrain the duration even before the first visible change.
function period_interval(series,extent)
    extent>0 && !isempty(series) || return nothing
    low=length(series)
    high=typemax(Int)
    total=0
    for (k,v) in pairs(series)
        v>=0 || return nothing
        total+=v
        total<=extent || return nothing
        low=max(low,fld(2k*extent,2total+1)+1)
        total>0 && (high=min(high,fld(2k*extent,2total-1)))
        low<=high || return nothing
    end
    total==0 ? nothing : (low,high)
end

function interval_projection(t,history,q,len,counts,extent,equalize)
    series=counts.reference
    interval=period_interval(series,extent)
    isnothing(interval) && return nothing
    lo,hi=interval
    at(k,d)=fld(2k*extent+d,2d)
    # The endpoints give the extreme readings, since the projected
    # position is decreasing in duration at a fixed nonnegative phase.
    fast=at(len+1,lo)
    slow=at(len+1,hi)
    fast==slow || return nothing
    readings=Tuple{Int,Int}[]
    for d in unique((lo,hi))
        for (i,v) in pairs(series)
            push!(readings,(v,at(i,d)-at(i-1,d)))
        end
        push!(readings,(q,at(len,d)*t.stride))
    end
    agreed=equalize(readings)
    length(agreed)==length(readings) || error("incomplete interval equalizer")
    all(agreed) || return nothing
    proof=(;lo,hi,phase=len,sources=[history[k].event for k in counts.witnesses],advances=series)
    (:interval,fast*t.stride-q,proof)
end

function sweep_delta(s,t,history,frame,command,q,segment,body;equalize=local_equalizer,sparse_only=false)
    counts=sweep_model(t,history)
    lastobs=last(t.rows)
    now=lastobs.row==length(history) && history[lastobs.row].segment==segment && lastobs.stop==q
    len=now ? length(counts.current) : 0
    if !counts.inconsistent && !isempty(counts.reference) && q%t.stride==0 && (q==0 || len>0)
        if s.length%t.stride==0 && !all(==(first(counts.reference)),counts.reference)
            extent=s.length÷t.stride
            if length(t.distinct)>=2 && 0 in counts.reference
                choice=interval_projection(t,history,q,len,counts,extent,equalize)
                isnothing(choice) || return choice
            end
            sparse_only && return nothing
            ticks=endpoint_rate(counts.reference,extent)
            if !isnothing(ticks)
                at(k)=fld(2k*extent+ticks,2ticks)
                # A numerical intersection only proposes a period. Check
                # its graph on the entire prefix, including the new binding.
                readings=Tuple{Int,Int}[(v,at(k)-at(k-1)) for (k,v) in pairs(counts.reference)]
                push!(readings,(q,at(len)*t.stride))
                shared=equalize(readings)
                length(shared)==length(readings) || error("incomplete period equalizer")
                if all(shared)
                    sources=[history[k].event for k in counts.witnesses]
                    proof=(;ticks,phase=len,sources,advances=counts.reference)
                    return (:endpoint,(at(len+1)-at(len))*t.stride,proof)
                end
            end
        end
        sparse_only && return nothing
        v=sweep_rate(counts.reference,len)
        isnothing(v) || return (:uniform,v*t.stride)
    end
    sparse_only && return nothing
    dwell=dwell_forecast(t,history,command,q)
    !isnothing(dwell) && return dwell
    if now
        out=sweep_gated(t,history,command,counts)
        !isnothing(out) && return out
    end
    # Try command identity, its type and a command-independent explanation.
    # Keep the first majority as a fallback only after testing conditioned rates.
    freq=zeros(Int,s.length+1)
    fallback=nothing
    for mode in (:command,:family,:independent)
        fill!(freq,0)
        total=0
        for r in t.rows
            cmd=history[r.row].command
            mode==:command && cmd!=command && continue
            mode==:family && first(cmd)!=first(command) && continue
            freq[1+r.stop-r.start]+=1
            total+=1
        end
        score,d=findmax(freq)
        score==total && score>=2 && return (mode,d-1)
        isnothing(fallback) && score*2>total && (fallback=(Symbol(:modal_,mode),d-1))
    end
    now && len>=2 || return fallback
    active=Set(history[r.row].command for r in t.rows if r.stop>r.start)
    types=Set(first(c) for c in active)
    for mode in (:outside,:type_clock,:bound_clock)
        filtered=Int[]
        valid=true
        for i in eachindex(counts.current)
            row=history[counts.events[i]]
            on=mode==:outside ? row.changed!=counts.current[i]*t.stride :
                mode==:type_clock ? first(row.command) in types : row.command in active
            if on
                push!(filtered,counts.current[i])
            elseif !iszero(counts.current[i])
                valid=false
                break
            end
        end
        valid && any(>(0),filtered) && length(filtered)<len || continue
        v=sweep_rate(filtered)
        isnothing(v) && continue
        use=mode==:outside ? any(e->!on_sweep(s,frame,e),body) :
            mode==:type_clock ? first(command) in types : command in active
        return (mode,use ? v*t.stride : 0)
    end
    fallback
end

function on_sweep(s,frame,e)
    index=e[1]*size(frame,1)+e[2]+1
    k,residue=divrem(index-s.start,s.step)
    residue==0 && 0<=k<s.length
end

function sweep_predict(bank::SweepBank,frame,command,body;equalize=local_equalizer)
    values=Dict{Int,Int}()
    defs=NamedTuple[]
    first(command)==7 && return values,defs
    isempty(bank.history) && return values,defs
    size(frame)==size(last(bank.history).result) || return values,defs
    # A passing shape can imitate one short advance. Rank by distinct
    # input frontiers, not by the number of replays of a single crossing.
    active=Tuple{Sweep,SweepTrack,Int}[]
    best=0
    for (s,t) in bank.tracks
        (t.broken || t.active==0 || length(t.distinct)<best) && continue
        q=progression(frame,s)
        0<=q<s.length || continue
        if length(t.distinct)>best
            best=length(t.distinct)
            empty!(active)
        end
        push!(active,(s,t,q))
    end
    quantized=quantized_cohort(active,bank,frame,command,body,equalize)
    for (s,t,q) in active
        d=abs(s.step)==1 ? size(frame,1) : size(frame,2)
        sparse_only=s.length!=d && (best<3 || 2t.active<length(t.rows))
        sparse_only && best<2 && continue
        answer=isnothing(quantized) ?
            sweep_delta(s,t,bank.history,frame,command,q,bank.segment,body;equalize,sparse_only) :
            (:quantized,quantized.delta)
        isnothing(answer) && continue
        mode,v=answer
        delta=clamp(v,0,s.length-q)
        # Internal bindings are Julia array offsets. Expose coordinates
        # in the public, zero-based (x,y) convention.
        h=size(frame,1)
        axis=((s.start-1)÷h,(s.start-1)%h,s.step÷h,rem(s.step,h),s.length,Int(s.old),Int(s.new))
        proof=(;axis,q,delta,mode,t.stride,t.active,distinct=best,observations=length(t.rows))
        mode==:dwell && (proof=merge(proof,(;dwell=answer[3])))
        mode==:interval && (proof=merge(proof,(;interval=answer[3])))
        mode==:endpoint && (proof=merge(proof,(;endpoint=answer[3])))
        push!(defs,proof)
        for k in 0:s.length-1
            i=s.start+k*s.step
            target=Int(k<q+delta ? s.new : s.old)
            values[i]=get(values,i,target)==target ? target : -1
        end
    end
    sort!(defs;by=d->d.axis)
    isnothing(quantized) || (defs[1]=merge(defs[1],(;quantized=quantized.proof)))
    values,defs
end

function sweep_apply(frame,body,values)
    rows=Edit[]
    h=size(frame,1)
    for e in body
        x,y=e
        get(values,x*h+y+1,-1)<0 && push!(rows,e)
    end
    for (i,v) in values
        if v>=0 && frame[i]!=v
            push!(rows,((i-1)÷h,(i-1)%h,Int(frame[i]),v))
        end
    end
    sort!(rows)
end
