# For a fixed input image collect co-occurring arrivals. Positive
# evidence comes from measured changes. Recognition only reads inputs.
function position_context(d,g,pair,delta,budget)
    prior,value=pair
    height,width=size(d.frame)
    counts=Dict{Int,Int}()
    for (i,_) in g.arrivals[pair]
        counts[i]=get(counts,i,0)+1
    end
    hits=Int[]
    misses=Int[]
    observations=BitSet[]
    common=nothing
    available=BitSet()
    empty=Int[]
    for i in Iterators.flatten((g.exact,(0,)))
        sites=get(g.index,(i,value),empty)
        budget[]-=length(sites)+1
        budget[]<0 && return nothing
        frame=i==0 ? d.frame : d.samples[i].frame
        seen=BitSet()
        delivered=BitSet()
        predicted=0
        for k in sites
            j=move_site(k,delta,height,width)
            j==0 && continue
            a=D.ink(frame,j)
            if a==prior
                predicted+=1
            elseif a!=value
                push!(seen,a)
                if i!=0 && D.paint(get(d.samples[i].writes,j,0),a)==value
                    push!(delivered,a)
                end
            end
        end
        if i==0
            available=seen
        elseif !iszero(predicted)
            if haskey(counts,i)
                # A common command premise cannot delete some but not
                # all effects within one row.
                counts[i]==predicted || return false
                push!(hits,i)
                common=isnothing(common) ? delivered : intersect(common,delivered)
            else
                push!(misses,i)
                push!(observations,seen)
            end
        end
    end
    isnothing(common) && error("No witnessed placement")
    budget[]-=length(misses)^2*(1+length(common))
    budget[]<0 && return nothing
    exclusions=BitSet[setdiff(common,seen) for seen in observations]
    any(isempty,exclusions) && return false
    # With no counterexample common inputs are hypotheses. Only
    # after a failure do we solve for the common domain of *minimal*
    # conjunctive repairs, using the same construction as trial reuse.
    required=isempty(misses) ? common : minimal_edge_union(exclusions)
    missing=setdiff(required,available)
    state=if isempty(misses)
        isempty(missing) ? "consistent" : "distinguish"
    elseif isempty(missing)
        "repaired"
    else
        any(e->isdisjoint(e,available),exclusions) ? "excluded" : "undecided"
    end
    (;state,hits,misses,common=collect(common),required=collect(required),
        available=collect(available),missing=collect(missing),exclusions=collect.(exclusions))
end

# A counterexample reopens the input problem. Only unique offsets
# may return. Competing conditional programs cannot be tie-broken by
# their current predictions.
function repair_position(d,g,pair,candidates,budget)
    winner=nothing
    for delta in candidates
        context=position_context(d,g,pair,delta,budget)
        isnothing(context) && return nothing
        context===false && continue
        isempty(context.misses) && error("Missing placement counterexample")
        !isnothing(winner) && return "conditional_ambiguity"
        winner=(;delta,context)
    end
    isnothing(winner) ? "conflict" : winner
end

function position_condition_proof(context)
    isempty(context.misses) && return nothing
    context.state=="repaired" && isempty(context.missing) || error("Unsupported condition")
    # At a positive row each required incident colour was measured.
    # At negative rows exclusions are precisely the absent premises.
    columns=[Int[ones(Int,length(context.hits)); [a ∉ e for e in context.exclusions]] for a in context.required]
    labels=[ones(Int,length(context.hits));zeros(Int,length(context.misses))]
    query=Int[a in context.available for a in context.required]
    all(i->Int(all(c->c[i]==1,columns))==labels[i],eachindex(labels)) ||
        error("Unseparated placement counterexample")
    q=(;columns,answers=labels,query)
    proof=proved_factor([q],Native.structure_factors!(Native.CHANNEL[],[q]),1,collect(eachindex(labels)))
    proof.status=="defined" && proof.value==1 || error("Conditional placement failed")
    proof
end

# The consumer writes a separate, prospective terminal forecast. Its
# sparse edits are applicable only to the signed endpoint of THIS command.
# Keep the original vote unchanged for the paired comparison.
function placement_forecast(before,c,signed,rows)
    refs=String[]
    edits=NTuple{3,Int}[]
    used=BitSet()
    for p in rows
        p.use || continue
        p.path=="reuse" && !isnothing(p.execution) && p.execution.value==p.value ||
            error("Unexecutable placement forecast")
        signed==!isnothing(p.final) || error("Changed reference coverage")
        push!(refs,p.binding)
        signed || continue
        for (k,v) in zip(p.sites,p.final)
            k in used && error("Duplicate placement forecast")
            push!(used,k)
            v==p.execution.value || push!(edits,(k,v,p.execution.value))
        end
    end
    isempty(refs) && return nothing
    sort!(edits)
    state=!signed ? "unsigned" : isempty(edits) ? "same" : "changed"
    (;state,refs,edits,seal=T.semantic_hash((before,c,state,refs,edits)))
end
