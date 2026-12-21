# A read is one scalar invocation, never a whole batch charged as one row.
# Only settled historical labels may be supplied here. The optional second
# reader is called exactly once for each unresolved row, in input order.
function observe_reads(first,targets,second)
    length(first)==length(targets) || throw(DimensionMismatch("Missing historical targets"))
    !any(isnothing,first) && !any(isnothing,targets) || throw(ArgumentError("Open read"))
    representative=Dict{Int,Int}()
    conflict=Set{Int}()
    for (x,y) in zip(first,targets)
        get!(representative,x,y)==y || push!(conflict,x)
    end
    paid=map(in(conflict),first)
    secondaries=Union{Nothing,Int}[flag ? second(i) : nothing for (i,flag) in enumerate(paid)]
    return (;first,targets,paid,secondaries)
end

# A positive example needs at least one possible witness. A negative
# forbids every witness on its row. Each witness encodes equality results
# on positions, without giving the search a preferred field or value.
function comparison_bits(row)
    length(row)*(length(row)-1)÷2<8*sizeof(Int) || throw(ArgumentError("Too many equality comparisons"))
    bits=0
    bit=1
    for i in eachindex(row),j in i+1:length(row)
        row[i]==row[j] && (bits|=bit)
        bit <<= 1
    end
    return bits
end

# Learn a necessary comparison directly from the unresolved observations.
# If a later projection refines this one, a shortest surviving rival is
# still shortest in the smaller set. Reuse requires both inclusion and a
# fresh collision. Keep the next shortest rival too. If the first is
# separated, the second can certify the child without a second full scan.
function minimal_witness_relations(positives,negatives;reuse=true)
    pending=Int[0]
    seen=Set(pending)
    minimal=NamedTuple[]
    branches=NamedTuple[]
    learned=Dict{Int,NTuple{3,Int}}()
    inspected=checks=reused=probes=second=0
    for mask in pending
        any(p->p.mask & mask==p.mask,minimal) && continue
        checks+=1
        blocked=Dict{Int,Vector{Int}}()
        for n in negatives
            push!(get!(Vector{Int},blocked,n & mask),n)
        end
        allowed=Set{Int}()
        required=Set{Int}()
        cut=nothing
        for (i,group) in pairs(positives)
            options=Set{Int}()
            for s in group
                v=s & mask
                haskey(blocked,v) || push!(options,v)
            end
            if isempty(options)
                # One matching negative for EACH peer makes a proof of
                # failure. Every possible refinement must distinguish at
                # least one of the pairs, including substitutable peers.
                split=0
                against=Int[]
                for s in group
                    rivals=blocked[s & mask]
                    old,n,reserve=get(learned,s,(-1,-1,-1))
                    best=-1
                    if reuse && (old & mask)==old
                        probes+=1
                        if (xor(s,n) & mask)==0
                            best=n
                        elseif reserve>=0
                            probes+=1
                            if (xor(s,reserve) & mask)==0
                                second+=1
                                best=reserve
                            end
                        end
                    end
                    if best>=0
                        reused+=1
                    else
                        reserve=-1
                        low=next=typemax(Int)
                        for rival in rivals
                            inspected+=1
                            size=count_ones(xor(s,rival))
                            if size<low
                                reserve,next=best,low
                                best,low=rival,size
                                iszero(size) && break
                            elseif reuse && size<next
                                reserve,next=rival,size
                            end
                        end
                        reuse && (learned[s]=(mask,best,reserve))
                    end
                    push!(against,best)
                    split |= xor(s,best)
                end
                if isnothing(cut) || count_ones(split)<count_ones(cut.split)
                    cut=(;mask,group=i,against,split)
                end
                count_ones(cut.split)<=1 && break
                continue
            end
            union!(allowed,options)
            length(options)==1 && push!(required,only(options))
        end
        if isnothing(cut)
            push!(minimal,(;mask,allowed=sort!(collect(allowed)),required=sort!(collect(required)),
                denied=sort!(collect(keys(blocked)))))
        else
            push!(branches,cut)
            split=cut.split
            while split!=0
                next=mask | (split & -split)
                if !(next in seen)
                    push!(seen,next)
                    push!(pending,next)
                end
                split &= split-1
            end
        end
    end
    proof=(;version=1,branches,checks,inspected,reused,probes,second)
    return (;minimal=sort!(minimal;by=p->p.mask),checks,inspected,proof)
end

function learn_read_relation(calls;peers=true)
    negative=Set{Int}()
    positive=Set{Vector{Int}}()
    rows=continued=comparisons=0
    for call in calls
        a,b,p=call.first,call.targets,call.paid
        length(a)==length(b)==length(p) || throw(DimensionMismatch("Incomplete read trace"))
        # Only equality types matter. Repeated rows can witness each other,
        # but not themselves. Avoid constructing the row Cartesian product.
        counts=Dict{Tuple{Int,Int},Int}()
        labels=Dict{Tuple{Int,Int},Bool}()
        for (x,y,read) in zip(a,b,p)
            read isa Bool && x isa Integer && y isa Integer || throw(ArgumentError("Unsettled read"))
            key=(x,y)
            get!(labels,key,read)==read || throw(ArgumentError("Contradictory identical rows"))
            counts[key]=get(counts,key,0)+1
            rows+=1
            continued+=read
        end
        for (key,label) in labels
            signatures=Set{Int}()
            if peers
                for (other,n) in counts
                    key==other && n==1 && continue
                    comparisons+=1
                    push!(signatures,comparison_bits((key...,other...)))
                end
            else
                push!(signatures,comparison_bits(key))
            end
            label ? push!(positive,sort!(collect(signatures))) : union!(negative,signatures)
        end
    end
    result=minimal_witness_relations(sort!(collect(positive)),sort!(collect(negative)))
    return (;peers,rows,continued,comparisons,result...)
end

# Check the learned relation against the domain contract on every equality
# type of four ports. No historical record can certify the meaning of a new
# predicate on its own. Four distinct values suffice up to renaming.
function certified_collision(model)
    model.peers && length(model.minimal)==1 || return false
    rule=only(model.minimal)
    rule.allowed==rule.required && length(rule.allowed)+length(rule.denied)==1<<count_ones(rule.mask) ||
        return false
    for a in 0:3,b in 0:3,c in 0:3,d in 0:3
        key=comparison_bits((a,b,c,d)) & rule.mask
        (key in rule.allowed)==(a==c && b!=d) || return false
    end
    return true
end

# Group only outputs sharing a residual trigger. Group identities and
# original row numbers are retained for independent expansion.
function residual_reads(known)
    rows=Dict{Int,Vector{Int}}()
    for (i,(x,y)) in enumerate(known)
        x isa Integer && y isa Integer || throw(ArgumentError("Unresolved known row"))
        push!(get!(Vector{Int},rows,x),i)
    end
    fixed=Int[]
    groups=NamedTuple{(:key,:target,:rows),Tuple{Int,Int,Vector{Int}}}[]
    for k in sort!(collect(keys(rows)))
        indices=rows[k]
        target=last(known[first(indices)])
        if all(i->last(known[i])==target,indices)
            push!(groups,(key=k,target=Int(target),rows=indices))
        else
            append!(fixed,indices)
        end
    end
    sort!(groups;by=g->(-length(g.rows),g.key))
    return (;fixed,groups)
end

# Shared closed key domain, independent fillings and one continuation per
# row are part of the interface. Refuse a certificate on weaker inputs.
function reread_maximum(known,targets,domain;independent=true,scalar=true)
    independent && scalar && !isnothing(domain) && !isempty(domain) || return nothing
    all(x->x isa Integer,domain) && all(t->t isa Integer,targets) &&
        all(r->first(r) in domain,known) || return nothing
    fixed,groups=residual_reads(known)
    m=length(targets)
    labels=union(last.(known),targets)
    if length(labels)<2
        return (;maximum=0,completion=fill(first(domain),m),selected=Int[],fixed,groups)
    end
    # Each target class has capacity m minus its own multiplicity. In
    # decreasing weight order enforce class and global capacities together.
    available=Dict{Int,Vector{Int}}()
    for (i,t) in enumerate(targets)
        push!(get!(Vector{Int},available,t),i)
    end
    demand=Dict{Int,Int}()
    selected=Int[]
    for (i,g) in enumerate(groups)
        length(selected)==m && break
        used=get(demand,g.target,0)
        used<m-length(get(available,g.target,())) || continue
        push!(selected,i)
        demand[g.target]=used+1
    end
    # Supply a matching as a lower witness, not just an upper bound.
    # A saturated target other than the current demand must supply this
    # slot. There cannot be two such targets after removing one demand.
    completion=Vector{Int}(undef,m)
    labels=sort!(collect(keys(available)))
    left=m
    for j in selected
        g=groups[j]
        demand[g.target]-=1
        source=nothing
        for t in labels
            t==g.target && continue
            isempty(available[t]) && continue
            source=t
            get(demand,t,0)+length(available[t])==left && break
        end
        isnothing(source) && error("Cannot reconstruct the matching")
        completion[pop!(available[source])]=g.key
        left-=1
    end
    if left>0
        key=isempty(selected) ? (isempty(fixed) ? first(domain) : first(known[first(fixed)])) :
            groups[first(selected)].key
        for slots in values(available),slot in slots
            completion[slot]=key
        end
    end
    maximum=length(fixed)+m+sum(i->length(groups[i].rows),selected;init=0)
    return (;maximum,completion,selected,fixed,groups)
end

"""Compile the strict order comparison without asking for any sealed
historical target. Missing keys are never read. Exact maxima have a
separate consumer. A relaxed domain can only authorize a proved saving."""
function reread_plan(known,holes,paid;independent=true,scalar=true,complete=true)
    independent && scalar && complete || return nothing
    0<=holes && 0<=paid<=length(known)+holes || throw(ArgumentError("Invalid read counts"))
    length(unique(last.(known)))>=2 || return nothing
    fixed,groups=residual_reads(known)
    base=length(fixed)+holes
    best=first(groups,holes)
    upper=base+sum(g->length(g.rows),best;init=0)
    thresholds=Tuple{Int,Int}[]
    if base<paid<=upper
        for t in sort!(unique([g.target for g in best]))
            # Greatest weight possible using exactly i groups of this
            # target. Prefix sums account for exchanging the last slot.
            other=Int[0]
            for g in groups
                g.target==t && continue
                push!(other,last(other)+length(g.rows))
                length(other)>holes && break
            end
            base+last(other)>=paid && continue
            subtotal=base
            used=0
            for g in best
                g.target==t || continue
                subtotal+=length(g.rows)
                used+=1
                if subtotal+other[min(end,holes-used+1)]>=paid
                    push!(thresholds,(t,holes-used+1))
                    break
                end
            end
        end
    end
    return (;holes,paid,base,upper,thresholds)
end

function reread_verdict(plan,prefix)
    isnothing(plan) && return nothing
    left=plan.holes-length(prefix)
    left>=0 && all(t->t isa Integer,prefix) || throw(ArgumentError("Invalid target prefix"))
    plan.upper<plan.paid && return true
    open=false
    for (target,limit) in plan.thresholds
        seen=count(==(target),prefix)
        seen>=limit && return true
        open |= seen+left>=limit
    end
    return open ? nothing : false
end

function reread_decision(read_target,plan)
    isnothing(plan) && return nothing
    accessed=Int[]
    swap=reread_verdict(plan,accessed)
    while isnothing(swap)
        v=read_target(length(accessed)+1)
        isnothing(v) && return (;swap=nothing,accessed)
        push!(accessed,v)
        swap=reread_verdict(plan,accessed)
    end
    return (;swap,accessed)
end
