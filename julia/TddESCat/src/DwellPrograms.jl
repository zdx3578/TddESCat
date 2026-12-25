# The observed quantity is the number of eligible ordinary receipts at a
# visible frontier. Holds are measured within a bucket of identical levels.
# No observation or tick is supplied by an isolated action.
function dwell_cost(durations)
    shortest,longest=extrema(durations)
    shortest>=2 && longest<=shortest+1 || return nothing
    shortest==longest && return shortest
    # A single slow crossing is insufficient to infer a fractional rate.
    count(==(longest),durations)<2 && return shortest
    # If the kth boundary requires ceil(k*r) active reads, a cumulative
    # count n imposes (n-1)/k < r <= n/k. Intersect the intervals and
    # choose a simplest admissible rate. Revoke it on an empty interval.
    left,right=0//1,longest//1
    tally=0
    for (k,d) in enumerate(durations)
        tally+=d
        left=max(left,(tally-1)//k)
        right=min(right,tally//k)
        left<right || return nothing
    end
    for den in 1:length(durations)
        num=floor(Int,den*right)
        num>left*den || continue
        return cld(num*(length(durations)+1),den)-tally
    end
    nothing
end

function dwell_forecast(t,history,command,q)
    quantum=t.stride
    t.active>=3 && q>=3quantum && q%quantum==0 || return nothing
    levels=q÷quantum
    active=BitSet()
    idle=BitSet()
    for r in t.rows
        r.stop>r.start || continue
        r.stop-r.start==quantum && r.start%quantum==0 || return nothing
        push!(active,first(history[r.row].command))
    end
    length(active)>=2 || return nothing
    consumed=zeros(Int,levels+1)
    completed=zeros(Int,levels+1)
    evidence=String[]
    origin=-1
    for r in t.rows
        r.start%quantum==0 || return nothing
        k=1+r.start÷quantum
        k>levels+1 && continue
        row=history[r.row]
        if k==1 && origin!=row.segment
            consumed[1]=0
            origin=row.segment
        end
        family=first(row.command)
        if family in active
            consumed[k]+=1
        else
            push!(idle,family)
        end
        if r.stop>r.start
            (completed[k]==0 || completed[k]==consumed[k]) || return nothing
            completed[k]=consumed[k]
            consumed[k]=0
            push!(evidence,row.event)
        end
    end
    isempty(idle) && return nothing
    past=view(completed,1:levels)
    cost=dwell_cost(past)
    isnothing(cost) && return nothing
    completed[end]!=0 && (cost=completed[end])
    paid=consumed[end]
    delta=first(command) in active && paid+1>=cost ? quantum : 0
    (:dwell,delta,(;active=collect(active),idle=collect(idle),cost,paid,
                  durations=completed,sources=evidence))
end
