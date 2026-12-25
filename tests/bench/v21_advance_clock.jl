# The phase program is compiled once from public observations. Its state is
# a cursor in the predicted schedule. There is no speculative learning row.
struct ClockProgram
    axis::Effects.Sweep
    definition::NamedTuple
    gate::Symbol
    active::Set{Effects.Command}
    observed::Set{Effects.Command}
    families::BitSet
    schedule::Vector{Int}
    support::Vector{String}
end

mutable struct ClockRun
    program::ClockProgram
    elapsed::Int
    reason::Symbol
end

struct ConditionalSweeps
    base::Effects.SweepBank
    history::Vector{Effects.EffectTrial}
    segment::Int
    runs::Vector{ClockRun}
    joint::BitSet
    notes::Vector{String}
end

function axis_for(spec,frame)
    x,y,u,v,n,a,b=spec
    h=size(frame,1)
    Effects.Sweep(x*h+y+1,u*h+v,n,a,b)
end

# Reproduce the integer rate hypothesis of sweep_rate for the observed prefix.
# The intercept and denominator are fixed before the first conditional action.
function continued_counts(series,tick,depth)
    isempty(series) && return Int[]
    n=length(series)
    0<=tick<=n || throw(ArgumentError("phase outside fitted series"))
    if all(==(first(series)),series)
        return [first(series)*i for i in tick:tick+depth]
    end
    total=cumsum(series)
    lower=maximum((total[i]-1)//i for i in 1:n)
    upper=minimum((total[i]+1)//i for i in 1:n)
    lower<upper || return Int[]
    for d in 1:n+1, a in floor(Int,d*max(0,lower))+1:ceil(Int,d*upper)-1
        gcd(a,d)==1 || continue
        lo,hi=0,d-1
        for i in 1:n
            x=d*total[i]-a*i
            lo=max(lo,x)
            hi=min(hi,x+d-1)
            lo>hi && break
        end
        lo<=hi || continue
        b=clamp(d÷2,lo,hi)
        return [fld(a*i+b,d) for i in tick:tick+depth]
    end
    Int[]
end

function clock_admits(mode,c,active,observed,families)
    mode==:clock_command && return c in active ||
        (!(c in observed) && first(c) in families && length(active)<=length(families))
    mode in (:type_clock,:clock_type,:dwell) && return first(c) in families
    mode==:bound_clock && return c in active
    true
end

function elapsed_counts(t,history,gate,lag,active,observed,families)
    ref=Int[]
    k=0
    lastrow=lastsegment=lastq=-1
    ok=false
    for r in t.rows
        x=history[r.row]
        fresh=r.row!=lastrow+1 || x.segment!=lastsegment || r.start!=lastq
        if fresh
            ok=r.start==0
            k=0
        end
        lastrow,lastsegment,lastq=r.row,x.segment,r.stop
        ok || continue
        if (lag && fresh) || !clock_admits(gate,x.command,active,observed,families)
            r.start==r.stop || return Int[],0
            continue
        end
        k+=1
        v=(r.stop-r.start)÷t.stride
        if k>length(ref)
            push!(ref,v)
        elseif ref[k]!=v
            return Int[],0
        end
    end
    ok ? (ref,k) : (Int[],0)
end

function schedule_for(d,t,history,quantized,active,observed,families,depth)
    stride=d.stride
    extent=d.axis[5]÷stride
    mode=d.mode
    if mode==:quantized && !isnothing(quantized)
        p=quantized
        return :cohort,[fld(k*extent,p.duration)*stride for k in p.phase:p.phase+depth]
    elseif mode==:interval
        p=d.interval
        at(k,n)=fld(2k*extent+n,2n)*stride
        output=Int[]
        for k in p.phase:p.phase+depth
            a=at(k,p.lo)
            a==at(k,p.hi) || break
            push!(output,a)
        end
        return :always,output
    elseif mode==:endpoint
        p=d.endpoint
        return :always,[fld(2k*extent+p.ticks,2p.ticks)*stride for k in p.phase:p.phase+depth]
    elseif mode==:dwell
        p=d.dwell
        # Only this level has a bound waiting cost. Its successor can be
        # extended if it has its own observed duration in the old prefix.
        output=Int[d.q]
        paid=p.paid
        cost=p.cost
        for _ in 1:depth
            paid+=1
            advanced=paid>=cost
            push!(output,last(output)+(advanced ? stride : 0))
            advanced || continue
            i=last(output)÷stride+1
            i<=length(p.durations) && p.durations[i]>0 || break
            cost=p.durations[i]
            paid=0
        end
        return :dwell,output
    elseif startswith(String(mode),"clock_")
        gate=Symbol(chopsuffix(String(mode),"_lag"))
        ref,k=elapsed_counts(t,history,gate,endswith(String(mode),"_lag"),active,observed,families)
        return gate,stride.*continued_counts(ref,k,depth)
    elseif mode ∈ (:uniform,:resumed_cycle,:outside,:type_clock,:bound_clock)
        counts=Effects.sweep_model(t,history)
        if mode==:uniform
            k=d.q==0 && last(t.rows).stop!=0 ? 0 : length(counts.current)
            return :always,stride.*continued_counts(counts.reference,k,depth)
        elseif mode==:resumed_cycle
            current=copy(counts.current)
            output=Int[d.q]
            for _ in 1:depth
                value=Effects.resumed_sweep(counts.reference,current)
                isnothing(value) && break
                push!(current,value)
                push!(output,last(output)+stride*value)
            end
            return :always,output
        else
            ref=Int[]
            for (index,value) in zip(counts.events,counts.current)
                row=history[index]
                enabled=mode==:outside ? row.changed!=value*stride :
                    clock_admits(mode,row.command,active,observed,families)
                enabled && push!(ref,value)
            end
            return mode,stride.*continued_counts(ref,length(ref),depth)
        end
    end
    :unsupported,Int[]
end

function clock_charge(p,frame,command,body,joint)
    if p.gate==:cohort
        external=any(e->e[1]*size(frame,1)+e[2]+1 ∉ joint,body)
        return !p.definition.quantized.gated || command[2]<0 || external
    elseif p.gate==:outside
        return any(e->!Effects.on_sweep(p.axis,frame,e),body)
    end
    clock_admits(p.gate,command,p.active,p.observed,p.families)
end

function clock_programs(bank,frame,defs,depth)
    runs=ClockRun[]
    joint=BitSet()
    isempty(defs) && return runs,joint
    group=get(first(defs),:quantized,nothing)
    for d in defs
        axis=axis_for(d.axis,frame)
        t=bank.tracks[axis]
        t.broken && error("broken axis in original forecast")
        active=Set(bank.history[r.row].command for r in t.rows if r.stop>r.start)
        observed=Set(bank.history[r.row].command for r in t.rows)
        families=BitSet(first(c) for c in active)
        gate,values=schedule_for(d,t,bank.history,group,active,observed,families,depth)
        if gate==:cohort
            union!(joint,BitSet(axis.start+i*axis.step for i in 0:axis.length-1))
            d=merge(d,(;quantized=group))
        end
        support=String[bank.history[r.row].event for r in t.rows]
        all(id->parse(Int,id)>0,support) || error("non-public clock evidence")
        schedule=clamp.(values,0,axis.length)
        p=ClockProgram(axis,d,gate,active,observed,families,schedule,support)
        reason=isempty(schedule) ? :unfitted : first(schedule)!=d.q ? :disconnected : :active
        push!(runs,ClockRun(p,0,reason))
    end
    runs,joint
end

function clock_cursor(state,branch,frame,defs,depth)
    base=branch.sweeps
    runs,joint=clock_programs(state.sweeps,frame,defs,depth)
    ConditionalSweeps(base,base.history,base.segment,runs,joint,String[])
end

function charge_clock!(clock,frame,command,body,defs,result)
    for run in clock.runs
        run.reason==:active || continue
        p=run.program
        i=findfirst(d->d.axis==p.definition.axis,defs)
        if isnothing(i)
            run.reason=:absent
            continue
        end
        d=defs[i]
        pay=clock_charge(p,frame,command,body,clock.joint)
        if p.gate==:cohort && !isempty(defs) && haskey(first(defs),:quantized)
            pay|=haskey(first(defs).quantized,:trigger)
        end
        next=run.elapsed+1+Int(pay)
        if next>length(p.schedule)
            run.reason=:unknown_phase
        elseif p.schedule[next]!=d.q+d.delta
            run.reason=:revised
        elseif Effects.progression(result,p.axis)!=p.schedule[next]
            run.reason=:interrupted
        elseif p.schedule[next]>=p.axis.length
            run.reason=:finished
        else
            run.elapsed=next-1
        end
    end
    nothing
end

clock_notes(c)=join(c.notes,'|')
function clock_note!(c,i,run,reason,q,delta)
    push!(c.notes,join((i,run.program.gate,run.elapsed,q,delta,reason),','))
end

function conditional_def(p,elapsed,q,delta,charged)
    d=p.definition
    spec=merge(d,(;q,delta))
    if p.gate==:cohort
        x=d.quantized
        updated=merge(Base.structdiff(x,(;trigger=nothing)),(;phase=x.phase+elapsed,external=charged))
        return merge(spec,(;quantized=updated))
    end
    spec
end

function projected_values(frame,defs)
    values=Dict{Int,Int}()
    for d in defs
        s=axis_for(d.axis,frame)
        for j in 0:s.length-1
            index=s.start+s.step*j
            v=Int(j<d.q+d.delta ? s.new : s.old)
            values[index]=get(values,index,v)==v ? v : -1
        end
    end
    values
end

function Effects.sweep_predict(clock::ConditionalSweeps,frame,command,body;equalize=Effects.local_equalizer)
    empty!(clock.notes)
    fallback,defs=Effects.sweep_predict(clock.base,frame,command,body;equalize)
    changed=false
    for (i,run) in pairs(clock.runs)
        p=run.program
        if run.reason!=:active
            clock_note!(clock,i,run,run.reason,-1,0)
            continue
        end
        q=Effects.progression(frame,p.axis)
        s=run.elapsed+1
        charged=clock_charge(p,frame,command,body,clock.joint)
        k=s+Int(charged)
        # Pauses keep a public reference at the same phase. A bounded
        # extrapolation may run out even when the frontier is still visible.
        if k>length(p.schedule)
            run.reason=:unknown_phase
        elseif !(0<=q<256) || only(equalize([(q,p.schedule[s])]))!==true
            run.reason=:disconnected
        end
        if run.reason!=:active
            clock_note!(clock,i,run,run.reason,q,0)
            continue
        end
        delta=p.schedule[k]-q
        update=conditional_def(p,run.elapsed,q,delta,charged)
        index=findfirst(d->d.axis==p.definition.axis,defs)
        if isnothing(index)
            push!(defs,update)
            event=:restore
        else
            event=defs[index].delta==delta ? :agree : :change
            defs[index]=update
        end
        changed=true
        clock_note!(clock,i,run,event,q,delta)
    end
    changed || return fallback,defs
    sort!(defs;by=d->d.axis)
    projected_values(frame,defs),defs
end
