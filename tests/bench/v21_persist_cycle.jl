# If a rounded clock stops being single-valued, try a cycle already seen
# three times in the public prefix. Keep the old table on every overlap
# and require real receipts agreeing at each additional residue class.
function extend_cycle!(c,run,bank,depth,index)
    p=run.program
    d=p.definition
    run.reason==:active && d.mode==:interval && p.gate==:always &&
        length(p.schedule)<=depth || return nothing
    counts=Effects.sweep_model(bank.tracks[p.axis],bank.history)
    k=d.interval.phase
    (counts.inconsistent || k!=length(counts.current) || k==0) && return nothing
    ref=counts.reference
    # Use the solver's original recurrence preference, including its
    # minimum number of independent repetitions and full suffix check.
    isnothing(Effects.resumed_sweep(ref,counts.current)) && return nothing
    period=findfirst(i->all(j->ref[j]==ref[j-i],i+1:length(ref)),1:div(length(ref),3))
    isnothing(period) && error("unreproducible cycle")
    expected=[d.q]
    for tick in k+1:k+depth
        push!(expected,min(p.axis.length,last(expected)+d.stride*ref[mod1(tick,period)]))
    end
    n=length(p.schedule)
    p.schedule==expected[1:n] || return nothing
    # The same residue is probed once. A duplicate occurrence is not
    # counted as new support when it occurs in the predicted suffix.
    residues=unique(mod1(tick,period) for tick in k+n:k+depth)
    for residue in residues
        evidence=[(parse(Int,bank.history[id].event),1+Int(mod1(i,period)!=residue),1+ref[i])
            for (i,id) in pairs(counts.witnesses)]
        kind=string("cycle_",index,"_",residue)
        determined_by_cap!(c,kind,evidence,1+ref[residue]) || error("contradicted period")
    end
    run.program=private_fields(p;schedule=expected)
    join((index,n,period,k),',')
end

function extend_cycles!(c,clock,state,depth)
    notes=String[]
    for (i,run) in pairs(clock.runs)
        item=extend_cycle!(c,run,state.sweeps,depth,i)
        isnothing(item) || push!(notes,item)
    end
    join(notes,'|')
end
