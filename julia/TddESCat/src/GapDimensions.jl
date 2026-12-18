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

# Only expand classes where cheaper readers left a positive and a negative
# together. A raw gap may vary without separating the classes by a single
# cut. Adjacent varying operands nominate same-unit differences, avoiding
# a product of roles. Their two inputs must coexist on the same receipt.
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
        function propose(a,b=nothing)
            value(i)=profiles[i][a]-(isnothing(b) ? 0 : profiles[i][b])
            pmin,pmax=extrema(value,yes)
            nmin,nmax=extrema(value,no)
            sign=pmin>nmax
            (sign || pmax<nmin) || return false
            lo,hi=sign ? (nmax,pmin) : (pmax,nmin)
            threshold=lo<0<=hi ? 0 : fld(lo+hi,2)+1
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
        solved=false
        for c in candidates
            solved |= propose(c)
        end
        (solved || length(candidates)<2) && continue
        edges=Set{Tuple{Int,Int}}()
        for i in ids
            order=sort(candidates;by=c->(profiles[i][c],c))
            for j in 2:length(order)
                push!(edges,minmax(order[j-1],order[j]))
            end
        end
        count_work!("contrast_distance_pairs",length(edges))
        for (a,b) in sort!(collect(edges))
            propose(a,b)
        end
    end
end
