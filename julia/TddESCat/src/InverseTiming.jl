# Arithmetic counts refer to public commands. Satisfying the equations
# never implies that intervening windows, blockers or legality are known.
function translation_count(source,target,step;reference=ntuple(_->0,length(step)))
    length(source)==length(target)==length(step)==length(reference) ||
        throw(ArgumentError("incompatible translation domains"))
    delta=target.-source
    relative=step.-reference
    time=nothing
    for (distance,stride) in zip(delta,relative)
        if iszero(stride)
            iszero(distance) || return nothing
        else
            t,r=divrem(distance,stride)
            iszero(r) && t>=0 && (isnothing(time) || t==time) || return nothing
            time=t
        end
    end
    (;first=something(time,0),period=isnothing(time) ? 1 : 0,delta,relative,unit=:public_command)
end

function phase_count(source,target,step,n;reference=0)
    n>0 || throw(ArgumentError("empty orbit"))
    stride=big(step)-reference
    delta=big(target)-source
    d,a,_=gcdx(stride,big(n))
    iszero(mod(delta,d)) || return nothing
    period=div(n,d)
    (;first=mod(a*div(delta,d),period),period,delta,relative=stride,unit=:public_command)
end

function common_schedule(a,b)
    (isnothing(a) || isnothing(b)) && return nothing
    valid(t,q)=iszero(q.period) ? t==q.first :
        t>=q.first && iszero(mod(t-q.first,q.period))
    if iszero(a.period) || iszero(b.period)
        t=iszero(a.period) ? a.first : b.first
        return valid(t,a) && valid(t,b) ? (;first=big(t),period=big(0)) : nothing
    end
    steps=phase_count(a.first,b.first,a.period,b.period)
    isnothing(steps) && return nothing
    period=big(a.period)*steps.period
    first=mod(a.first+steps.first*a.period,period)
    bound=max(a.first,b.first)
    first<bound && (first+=cld(bound-first,period)*period)
    (;first,period)
end

# Once an anchor lands, all other equal-colour roles must land with the
# very same shift. The valid shifts form a coset of the set's stabilizer.
# No individual identities or Cartesian products of assignments are needed.
function linked_times(question,operation)
    total=(;first=big(0),period=big(1))
    constraints=NamedTuple[]
    n=length(operation.move)
    orbit=zeros(Int,n)
    phase=zeros(Int,n)
    for (k,ring) in pairs(operation.cycles), (j,p) in pairs(ring)
        orbit[p]=k
        phase[p]=j-1
    end
    evaluated=0
    for (role,q) in enumerate(components(question))
        starts=Dict{Int,Vector{Int}}()
        targets=Dict{Int,Vector{Int}}()
        for x in q.start
            push!(get!(Vector{Int},starts,orbit[x]),phase[x])
        end
        for x in q.targets
            push!(get!(Vector{Int},targets,orbit[x]),phase[x])
        end
        keys(starts)==keys(targets) || return nothing
        for k in sort!(collect(keys(starts)))
            a=starts[k]
            b=BitSet(targets[k])
            length(a)==length(b) || return nothing
            width=length(operation.cycles[k])
            feasible=Int[]
            if length(b)==width
                push!(constraints,(;role,cycle=k,width,first=0,period=1,anchor=first(a)))
                continue
            end
            for target in b
                evaluated+=1
                shift=mod(target-first(a),width)
                all(p->mod(p+shift,width) in b,a) && push!(feasible,shift)
            end
            isempty(feasible) && return nothing
            t=minimum(feasible)
            period=foldl(gcd,(s-t for s in feasible);init=width)
            length(feasible)*period==width || error("invalid occupancy period")
            times=(;first=t,period)
            total=common_schedule(total,times)
            isnothing(total) && return nothing
            push!(constraints,(;role,cycle=k,width,first=t,period,anchor=first(a)))
        end
    end
    (;total.first,total.period,constraints,evaluated)
end
