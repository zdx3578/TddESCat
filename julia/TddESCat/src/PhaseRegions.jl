# Discover dense fronts independently of local foreground motion. A
# cross-section is measured in either orientation, never at a fixed edge.
struct SectionChange
    sample::Int
    leading::Int
    lo::Int
    hi::Int
end

mutable struct SectionHistory
    crossings::Dict{Tuple{Int,UInt8},Vector{SectionChange}}
    levels::Dict{UInt8,Vector{Tuple{Int,Int}}}
    large::Dict{Command,Vector{Int}}
end
SectionHistory()=SectionHistory(Dict(),Dict(),Dict())

function section_changes!(bank::SectionHistory,sweeps,changes)
    index=length(sweeps.history)
    row=last(sweeps.history)
    extent=size(row.original)
    if length(changes)>length(row.original)÷6
        push!(get!(Vector{Int},bank.large,row.command),index)
    end
    for (value,levels) in bank.levels
        push!(levels,(count(==(value),row.original),count(==(value),row.result)))
    end
    length(changes)>minimum(extent) || return
    gains=zeros(Int,256)
    for (_,_,u,v) in changes
        gains[1+v]+=1
        gains[1+u]-=1
    end
    for j in eachindex(gains)
        gains[j]>=minimum(extent) || continue
        value=UInt8(j-1)
        for axis in (1,2)
            n=extent[axis]
            width=extent[3-axis]
            density=zeros(Int,n)
            all_edits=zeros(Int,n)
            for e in changes
                k=e[3-axis]+1
                all_edits[k]+=1
                density[k]+=e[4]==value
            end
            lo=findfirst(>(1),density)
            isnothing(lo) && continue
            hi=findlast(>(1),density)
            # Require several distinct cross-sections, most of their
            # support newly occupied, then bind the adjacent displacement.
            (lo==hi || 2gains[j]<(hi-lo+1)*width) && continue
            origin=lo
            while lo>1 && 4all_edits[lo-1]>=width
                lo-=1
            end
            while hi<n && 4all_edits[hi+1]>=width
                hi+=1
            end
            if !haskey(bank.levels,value)
                bank.levels[value]=[(count(==(value),t.original),count(==(value),t.result)) for t in sweeps.history]
            end
            push!(get!(Vector{SectionChange},bank.crossings,(axis,value)),
                SectionChange(index,origin,lo,hi))
        end
    end
    nothing
end

# Relative to a candidate independent process, compare two complete inputs.
function section_compatible(a,b,clock)
    size(a)==size(b) || return false
    for i in eachindex(a)
        a[i]==b[i] || i in clock || return false
    end
    true
end

function section_selection(bank,sweeps)
    selected=nothing
    best=(1,0)
    for (key,observations) in bank.crossings
        length(observations)>=first(best) || continue
        distinct=length(Set(s.leading for s in observations))
        distinct>=2 || continue
        commands=Set(first(sweeps.history[s.sample].command) for s in observations)
        distinct>=3 || length(commands)>=2 || continue
        score=(distinct,length(observations))
        if score>best
            selected=(;key,observations,commands)
            best=score
        elseif score==best
            selected=nothing
        end
    end
    selected
end

# The CAP bridge has a finite codomain of 256. Factor larger residue
# classes into digits, intersect the equalizers, then pull back from the
# observed distinct classes to the ordered prefix. No row ID is a feature.
function section_residues(ages,period,phase,equalize)
    readings=mod.(ages,period)
    labels=unique(readings)
    selected=trues(length(labels))
    place=1
    while true
        pairs=Tuple{Int,Int}[(mod(div(x,place),256),mod(div(phase,place),256)) for x in labels]
        same=equalize(pairs)
        length(same)==length(labels) || error("incomplete phase equalizer")
        selected .&=same
        div(period-1,place)<256 && break
        place*=256
    end
    accepted=Set(labels[selected])
    BitVector(x in accepted for x in readings)
end

function section_clock(sweeps,inputs,changes,commands,clock,frame,levels,base,equalize)
    history=sweeps.history
    observed=BitSet(s.sample for s in changes)
    origins=Int[]
    intervals=Int[]
    previous=Int[]
    ages=Int[]
    ticks=Int[]
    start=0
    for i in 1:length(history)+1
        current=i<=length(history) ? history[i].original : frame
        segment=i<=length(history) ? history[i].segment : sweeps.segment
        tick=count(ix->current[ix]!=first(history).original[ix],clock)
        if i==1 || tick<=last(ticks)
            start=tick
        end
        push!(ticks,tick)
        push!(ages,tick-start+1)
        # A discontinuity stops the timeline. Reuse only the state of
        # a compatible public input, never the effect of the gap itself.
        prior=0
        if i>1
            if segment==history[i-1].segment
                prior=i-1
            elseif tick>0
                distance=segment-history[i-1].segment
                for k in i-1:-1:max(1,i-1-distance)
                    if section_compatible(current,history[k].original,clock)
                        prior=-k
                        break
                    end
                end
            end
        end
        push!(previous,prior)
        if i in observed
            push!(origins,last(ages))
            if inputs[i]>base
                gap=1
                cursor=prior
                while cursor>0 && first(levels[cursor])==last(levels[cursor])==inputs[i]
                    gap+=Int(first(history[cursor].command) in commands)
                    cursor=previous[cursor]
                end
                push!(intervals,gap)
            end
        end
    end
    period=gcd(abs.(diff(origins)))
    period<2 && (period=isempty(intervals) ? 1 : maximum(intervals))
    period>0 || return nothing
    phase=mod(last(origins),period)
    # All visible activations should occupy the same residue. Record
    # dissent separately so later observations can narrow the scope.
    qualified=section_residues(ages,period,phase,equalize)
    votes=Dict{Int,Int}()
    counts=Int[]
    for i in eachindex(previous)
        k=previous[i]
        cost=0
        if k<0
            cost=counts[-k]
        elseif k>0 && ticks[i]>ticks[k] && history[k].changed<=length(frame)÷6
            cost=counts[k]+Int(first(history[k].command) in commands && qualified[k])
        end
        push!(counts,cost)
        if i in observed && inputs[i]==base
            votes[cost+1]=get(votes,cost+1,0)+1
        end
    end
    isempty(votes) && return nothing
    onset=first(sort!(collect(keys(votes));by=x->(-votes[x],x)))
    (;period,phase,onset,age=last(counts)+1,tick=last(ages),active=last(qualified),
      exceptions=[history[i].event for i in observed if !qualified[i]])
end

function section_state(bank,sweeps,frame,command,values,equalize)
    first(command) in 1:6 || return nothing
    selected=section_selection(bank,sweeps)
    isnothing(selected) && return nothing
    history=sweeps.history
    size(frame)==size(last(history).result)==size(first(history).original) || return nothing
    (;key,observations,commands)=selected
    axis,value=key
    # Use only resolved readings of the independent phase process.
    clock=BitSet(i for (i,v) in values if v>=0)
    isempty(clock) && return nothing
    amount(f)=count(i->f[i]==value,clock)
    occupancy=count(==(value),frame)-amount(frame)
    levels=Tuple{Int,Int}[]
    for ((before,after),row) in zip(bank.levels[value],history)
        size(row.original)==size(frame)==size(row.result) || return nothing
        push!(levels,(before-amount(row.original),after-amount(row.result)))
    end
    inputs=first.(levels)
    base=minimum(inputs[s.sample] for s in observations)
    phase=section_clock(sweeps,inputs,observations,commands,clock,frame,levels,base,equalize)
    isnothing(phase) && return nothing
    occupied=falses(size(frame,axis))
    for s in observations
        occupied[s.lo:s.hi].=true
    end
    lo=findfirst(occupied)
    hi=findlast(occupied)
    advance=first(command) in commands && phase.active && (occupancy>base || phase.age==phase.onset)
    (;axis,value,base,observations,commands,clock,levels,occupancy,phase,occupied,lo,hi,advance)
end

section_line(i,h,axis)=axis==1 ? mod1(i,h) : cld(i,h)

include("SectionWitness.jl")

# Independently moving bands can coexist with a replacement of the larger
# view. Test a binding on scarce, changed members and the unchanged region
# outside the band. A disjoint view cannot inherit a wholesale replacement.
function section_replacement(bank,sweeps,st,frame,command,body,equalize)
    history=sweeps.history
    candidates=get(bank.large,command,nothing)
    isnothing(candidates) && return nothing,nothing
    h,w=size(frame)
    shortest=typemax(Int)
    nearest=nothing
    for i in candidates
        t=history[i]
        frequency=zeros(Int,256)
        for p in t.original
            frequency[1+Int(p)]+=1
        end
        found=lost=outside=0
        compatible=true
        for ix in eachindex(frame)
            old=t.original[ix]
            value=frame[ix]
            if !(ix in st.clock)
                count=frequency[1+Int(value)]
                if old!=value && count>0 && count^2<=min(h,w)
                    compatible=false
                    break
                end
                if old!=t.result[ix] && frequency[1+Int(old)]^2<=min(h,w)
                    found+=old==value
                    lost+=old!=value
                end
            end
            if old!=value && ix ∉ st.clock && !(st.lo<=section_line(ix,h,st.axis)<=st.hi)
                outside+=1
            end
        end
        compatible && found>0 && found>=lost && 2outside<t.changed || continue
        if outside<shortest
            nearest=t
            shortest=outside
        end
    end
    witness=nothing
    if !isnothing(nearest)
        witness=section_witness(st,frame,history,candidates,nearest,shortest,equalize)
        if witness.status in (:same,:repeated)
            return (;rows=edits(frame,nearest.result),source=nearest.event,mode=:replaced),witness
        end
    end
    if length(body)>length(frame)÷6
        for (i,t) in pairs(history)
            t.command==command && t.changed<length(frame)÷6 &&
                st.levels[i]==(st.occupancy,st.occupancy) || continue
            section_compatible(frame,t.original,st.clock) || continue
            return (;rows=edits(frame,t.result),source=t.event,mode=:retained),witness
        end
        return (;rows=Edit[],source=nothing,mode=:unresolved),witness
    end
    nothing,witness
end

function section_template(st,sweeps,frame)
    h=size(frame,1)
    observed=st.observations
    nearest=nothing
    cost=typemax(Int)
    for s in observed
        first(st.levels[s.sample])==st.occupancy || continue
        before=sweeps.history[s.sample].original
        n=count(i->before[i]!=frame[i] && s.lo<=section_line(i,h,st.axis)<=s.hi,eachindex(frame))
        n<cost || continue
        nearest=s
        cost=n
    end
    !isnothing(nearest) && return (nearest,0)
    # If the next placement is novel, derive its stride from the common
    # displacement of the observed fronts and retain the source binding.
    delta=diff(unique([s.leading for s in observed]))
    isempty(delta) && return nothing
    offsets=diff(sort!(unique([s.leading for s in observed])))
    allequal(offsets) || return nothing
    offset=sign(first(delta))*first(offsets)
    j=findlast(s->last(st.levels[s.sample])==st.occupancy,observed)
    isnothing(j) ? nothing : (observed[j],offset)
end

function section_effect(bank,sweeps,frame,command,values,body;equalize=local_equalizer)
    st=section_state(bank,sweeps,frame,command,values,equalize)
    isnothing(st) && return body,nothing
    h,w=size(frame)
    history=sweeps.history
    (;axis,value,occupancy,phase,advance)=st
    replacement,surround=section_replacement(bank,sweeps,st,frame,command,body,equalize)
    facts=(;axis,value,occupancy,base=st.base,phase,advance,surround,commands=sort!(collect(st.commands)),
        sources=[history[s.sample].event for s in st.observations])
    if !isnothing(replacement)
        return replacement.rows,(;facts...,replacement.source,replacement.mode,offset=0)
    end
    if length(body)>length(frame)÷5 && count(e->!(st.lo<=e[3-axis]+1<=st.hi),body)>length(frame)÷8
        return body,nothing
    end
    if occupancy==st.base && length(st.commands)==1 && count(e->e[4]==value,body)>min(h,w)
        return body,nothing
    end
    # Retain sparse foreground, including local motion through an otherwise
    # quiescent band. Suppress only claims on the learned dense process.
    density=zeros(Int,size(frame,axis))
    for e in body
        density[1+e[3-axis]]+=1
    end
    candidate=section_template(st,sweeps,frame)
    scope=copy(st.occupied)
    if !isnothing(candidate)
        source,offset=candidate
        left=max(1,source.lo+offset)
        right=min(length(scope),source.hi+offset)
        left<=right && (scope[left:right].=true)
    end
    image=copy(frame)
    for e in body
        line=1+e[3-axis]
        broad=length(body)>min(h,w) && density[line]>=min(h,w)÷4
        st.occupied[line] && (broad || e[3]==value || e[4]==value) && continue
        # An extrapolated band is outside the source domain. A dense
        # proposal with the learned gain can also fire one phase early.
        !advance && scope[line] && broad && e[4]==value && continue
        image[e[2]+1,e[1]+1]=e[4]
    end
    placement=advance ? candidate : nothing
    if isnothing(placement)
        return edits(frame,image),(;facts...,mode=advance ? :unknown : :waiting,source=nothing,offset=0)
    end
    crossing,offset=placement
    binding=history[crossing.sample]
    stride=axis==1 ? 1 : h
    for ix in eachindex(frame)
        line=section_line(ix,h,axis)-offset
        if crossing.lo<=line<=crossing.hi
            image[ix]=binding.result[ix-offset*stride]
        end
    end
    edits(frame,image),(;facts...,mode=:bound,source=binding.event,offset)
end
