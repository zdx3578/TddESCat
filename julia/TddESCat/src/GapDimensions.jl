# A visible reference is the set of all pixels of its pigment *outside*
# the support. No correspondence to a unique object or hidden obstacle
# follows from the distance. Missing references leave the cut unknown.
struct GapGuard <: MotionPredicate
    op::Symbol
    left::Int
    right::Union{Nothing,Int}
    minimum::Int
    positive::Bool
    function GapGuard(op,left,right,minimum,positive)
        strict_integer(left) && 0<=left<=15 && strict_integer(minimum) && positive isa Bool &&
            ((op==:nearest && isnothing(right) && minimum>1) ||
             (op==:margin && strict_integer(right) && left<right<=15)) ||
            throw(ArgumentError("Invalid support distance computation"))
        new(op,left,right,minimum,positive)
    end
end

function contrast_definition(p::GapGuard)
    operand(c)=(op="minimum_l1",pigment=c,exclude="support")
    input=isnothing(p.right) ? operand(p.left) :
        (op="subtract",left=operand(p.left),right=operand(p.right))
    code=(op="gap_threshold",input,minimum=p.minimum,positive=p.positive)
    return DimensionDefinition(Symbol("contrast_"*semantic_hash(code)),:support,"pixel";
        comparison=:implies,program=code,frame=:subject,uses=(:predict,:plan,:verify,:experiment))
end
predicate_record(p::GapGuard)=Dict("kind"=>"contrast_dimension",
    "definition"=>dimension_material(contrast_definition(p)))

# Two passes over the frame replace a support x external pixels product.
function support_distances(frame,cells)
    isnothing(cells) && return nothing
    h,w=size(frame)
    far=h+w
    distances=fill(far,h,w)
    for (x,y) in cells
        distances[y+1,x+1]=0
    end
    for x in 1:w,y in 1:h
        d=distances[y,x]
        x>1 && (d=min(d,distances[y,x-1]+1))
        y>1 && (d=min(d,distances[y-1,x]+1))
        distances[y,x]=d
    end
    result=Dict{Int,Int}()
    for x in w:-1:1,y in h:-1:1
        d=distances[y,x]
        x<w && (d=min(d,distances[y,x+1]+1))
        y<h && (d=min(d,distances[y+1,x]+1))
        distances[y,x]=d
        iszero(d) && continue
        c=Int(frame[y,x])
        0<=c<=15 || return nothing
        result[c]=min(get(result,c,far),d)
    end
    return result
end

function contrast_measure(p::GapGuard,frame,binding,history)
    profile=support_distances(frame,contrast_support(frame,binding))
    isnothing(profile) && return nothing
    a=get(profile,p.left,nothing)
    b=isnothing(p.right) ? 0 : get(profile,p.right,nothing)
    return isnothing(a) || isnothing(b) ? nothing : a-b
end
function evaluate_predicate(p::GapGuard,frame,binding,delta,history)
    value=contrast_measure(p,frame,binding,history)
    isnothing(value) && return unknown_truth
    return (value>=p.minimum)==p.positive ? proven : disproven
end

# A separating margin A-B requires the positive-to-negative change of
# A to be strictly larger than that of B (or vice versa) on every pair.
# Intersect those orders on two anchored fans first. This filters ties and
# sign reversals without a positive x negative x colour-pair expansion.
function distance_candidates(profiles,candidates,yes,no)
    lower=Dict{Int,BitSet}()
    function refine(i,j,initial=false)
        change(c)=profiles[i][c]-profiles[j][c]
        ordered=sort(candidates;by=change)
        smaller=BitSet()
        start=1
        for pos in eachindex(ordered)
            c=ordered[pos]
            if pos>1 && change(ordered[pos-1])<change(c)
                union!(smaller,@view ordered[start:pos-1])
                start=pos
            end
            if initial
                lower[c]=copy(smaller)
            else
                intersect!(lower[c],smaller)
            end
        end
    end
    refine(first(yes),first(no),true)
    for i in Iterators.drop(yes,1)
        refine(i,first(no))
    end
    for j in Iterators.drop(no,1)
        refine(first(yes),j)
    end
    return sort!([minmax(c,k) for c in candidates for k in lower[c]])
end

# Only expand classes where cheaper readers left opposite outcomes
# together. Each operand must exist on the same pre-intervention receipt.
function gap_contrasts!(accept,samples,cells,positive,partition)
    unresolved=intersect(Set(partition[positive]),Set(partition[.!positive]))
    isempty(unresolved) && return
    profiles=[support_distances(row.before,shape) for (row,shape) in zip(samples,cells)]
    count_work!("contrast_distance_profiles",length(samples))
    groups=Dict{Int,Vector{Int}}()
    for i in eachindex(samples)
        partition[i] in unresolved && !isnothing(profiles[i]) || continue
        push!(get!(Vector{Int},groups,partition[i]),i)
    end
    emitted=Set{GapGuard}()
    for key in sort!(collect(keys(groups)))
        ids=groups[key]
        yes=filter(i->positive[i],ids)
        no=filter(i->!positive[i],ids)
        (isempty(yes) || isempty(no)) && continue
        candidates=sort!(collect(reduce(intersect,(Set(keys(profiles[i])) for i in ids))))
        filter!(c->!allequal(profiles[i][c] for i in ids),candidates)
        isempty(candidates) && continue
        # A local alternative for a different positive must not revive
        # this guard when even the full distance tuple was contradicted.
        signature(i)=Tuple(profiles[i][c] for c in candidates)
        negatives=Set(signature(i) for i in no)
        any(i->signature(i) in negatives,yes) && continue
        function deliver(a,b,threshold,sign)
            value(i)=profiles[i][a]-(isnothing(b) ? 0 : profiles[i][b])
            p=GapGuard(isnothing(b) ? :nearest : :margin,a,b,threshold,sign)
            if p ∉ emitted
                counts=[isnothing(d) || !haskey(d,a) || (!isnothing(b) && !haskey(d,b)) ?
                    nothing : value(i) for (i,d) in pairs(profiles)]
                answers=[isnothing(v) ? nothing : (v>=threshold)==sign for v in counts]
                accept(p,counts,answers)===false && return false
                push!(emitted,p)
            end
            return true
        end
        function propose(a,b=nothing)
            value(i)=profiles[i][a]-(isnothing(b) ? 0 : profiles[i][b])
            pmin,pmax=extrema(value,yes)
            nmin,nmax=extrema(value,no)
            sign=pmin>nmax
            (sign || pmax<nmin) || return false
            lo,hi=sign ? (nmax,pmin) : (pmax,nmin)
            threshold=lo<0<=hi ? 0 : fld(lo+hi,2)+1
            return deliver(a,b,threshold,sign)
        end
        solved=false
        for c in candidates
            solved |= propose(c)
        end
        solved && continue
        if length(candidates)>1
            edges=distance_candidates(profiles,candidates,yes,no)
            count_work!("contrast_distance_pairs",length(edges))
            for (a,b) in edges
                solved |= propose(a,b)
            end
        end
        solved && continue
        # No single threshold works. Offer bounds around positive
        # observations only where they exclude an actual negative.
        # The existing guard search proves conjunctions and local branches.
        for c in candidates
            lo,hi=extrema(i->profiles[i][c],no)
            for v in sort!(unique([profiles[i][c] for i in yes]))
                lo<v && deliver(c,nothing,v,true)
                hi>v && deliver(c,nothing,v+1,false)
            end
        end
    end
end
