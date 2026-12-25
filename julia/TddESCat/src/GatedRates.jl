# Find the shortest repeating word supported by a previous uninterrupted
# run. A phase can be recovered using only one *new* full period with no
# disagreement. A gap never supplies ticks to the new run.
function resumed_sweep(reference,current)
    n=length(reference)
    n>=4 || return nothing
    prefix=zeros(Int,n)
    for i in 2:n
        j=prefix[i-1]
        while j>0 && reference[j+1]!=reference[i]
            j=prefix[j]
        end
        prefix[i]=j+Int(reference[j+1]==reference[i])
    end
    period=n-last(prefix)
    period>1 && 3period<=n && length(current)>=period || return nothing
    # Search the final complete word in two copies of the primitive cycle.
    # Avoid enumerating histories or expanding a Cartesian product.
    start=length(current)-period
    phase=findfirst(i->all(j->current[start+j]==reference[mod1(i+j,period)],1:period),1:period)
    isnothing(phase) ? nothing : reference[mod1(phase+1,period)]
end

function sweep_gated(t,history,command,counts)
    # At least one observed interruption of a continuous rate is needed
    # before fitting a command-dependent clock. Search over actual changes.
    n=length(counts.current)
    n>0 && t.active>=3 || return nothing
    active=Set{Command}()
    observed=Set{Command}()
    types=BitSet()
    alltypes=BitSet()
    for r in t.rows
        c=history[r.row].command
        push!(observed,c)
        push!(alltypes,first(c))
        r.stop>r.start || continue
        push!(active,c)
        push!(types,first(c))
    end
    # With a single family and varying parameters a parameter-dependent
    # hit condition and a command clock are confounded. Keep the existing
    # outside-change hypothesis until evidence separates those readings.
    length(alltypes)>=2 || return nothing
    function admits(mode,c)
        mode==:clock_on ? true :
        mode==:clock_type ? first(c) in types :
        c in active || (!(c in observed) && first(c) in types && length(active)<=length(types))
    end
    for mode in (:clock_on,:clock_type,:clock_command)
        mode==:clock_type && length(types)==length(alltypes) && continue
        mode==:clock_command && (length(observed)==length(active) || length(observed)==length(alltypes)) && continue
        for defer in (false,true)
            !defer && mode==:clock_on && continue
            reference=Int[]
            included=0
            prev=0
            prevseg=-1
            stopped=0
            ok=false
            conflict=false
            rejected=0
            for r in t.rows
                h=history[r.row]
                firstread=prev+1!=r.row || h.segment!=prevseg || r.start!=stopped
                if firstread
                    included=0
                    ok=r.start==0
                end
                prev=r.row
                prevseg=h.segment
                stopped=r.stop
                ok || continue
                on=(!defer || !firstread) && admits(mode,h.command)
                d=(r.stop-r.start)÷t.stride
                if !on
                    if d!=0
                        conflict=true
                        break
                    end
                    rejected+=1
                    continue
                end
                included+=1
                if included>length(reference)
                    push!(reference,d)
                elseif reference[included]!=d
                    conflict=true
                    break
                end
            end
            (!ok || conflict || length(reference)<4 || rejected<2) && continue
            rate=sweep_rate(reference,included)
            isnothing(rate) && continue
            return (defer ? Symbol(mode,"_lag") : mode,admits(mode,command) ? rate*t.stride : 0)
        end
    end
    rate=resumed_sweep(counts.reference,counts.current)
    isnothing(rate) ? nothing : (:resumed_cycle,rate*t.stride)
end
