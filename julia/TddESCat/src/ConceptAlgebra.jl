"""
Build witnessed Boolean rectangles. An unknown cell is eligible for the
possible extent and can never enter the represented positive incidence.
"""
function relational_factors(objects,attributes,incidence,seeds)
    domains = collect(objects)
    vocabulary = collect(attributes)
    allunique(domains) && allunique(vocabulary) || throw(ArgumentError("Repeated factor binding"))
    position = Dict(value=>i for (i,value) in enumerate(domains))
    known = Dict(attribute=>BitSet() for attribute in vocabulary)
    excluded = Dict(attribute=>BitSet() for attribute in vocabulary)
    for ((object,attribute),truth) in incidence
        haskey(position,object) && haskey(known,attribute) && truth isa Truth ||
            throw(ArgumentError("Factor incidence escaped its declared domain"))
        truth == proven && push!(known[attribute],position[object])
        truth == disproven && push!(excluded[attribute],position[object])
    end
    factors = NamedTuple[]
    concepts = NamedTuple[]
    covered = Set{Tuple{Int,eltype(vocabulary)}}()
    for seed in seeds
        positions = [get(position,item,0) for item in seed]
        any(iszero,positions) && throw(ArgumentError("Unknown seed object"))
        extent = BitSet(positions)
        isempty(extent) && continue
        intent = [attribute for attribute in vocabulary if issubset(extent,known[attribute])]
        isempty(intent) && continue
        closed = reduce(intersect,(known[attribute] for attribute in intent))
        possible = setdiff(BitSet(eachindex(domains)),
            reduce(union,(excluded[attribute] for attribute in intent)))
        factor = (;extent=domains[collect(closed)],intent,possible=domains[collect(possible)])
        factor in concepts && continue
        push!(concepts,factor)
        # This inequality is the cost of physically encoding a rectangle.
        # Even a one-object concept is an executable candidate for a guard.
        length(closed) * length(intent) > length(closed) + length(intent) || continue
        union!(covered,((object,attribute) for object in closed for attribute in intent))
        push!(factors,factor)
    end
    residual = sort!([(domains[object],attribute) for attribute in vocabulary for object in known[attribute]
        if (object,attribute) ∉ covered];by=repr)
    negative = Set((domains[i],attribute) for attribute in vocabulary for i in excluded[attribute])
    return (;factors,concepts,residual,negative,objects=domains,attributes=vocabulary)
end

function factor_certificate(view,incidence,seeds)
    cell(v)=v==proven ? '1' : v==disproven ? '0' : '?'
    rows=[join(cell(get(incidence,(o,a),unknown_truth)) for a in view.attributes) for o in view.objects]
    return (;view.objects,view.attributes,rows,seeds=[collect(seed) for seed in seeds],
        view.factors,view.concepts,view.residual,negative=sort!(collect(view.negative);by=repr))
end

function factor_incidence(view,object,attribute)
    (object in view.objects && attribute in view.attributes) || throw(ArgumentError("Factor query escaped its domain"))
    (object,attribute) in view.negative && return disproven
    (object,attribute) in view.residual && return proven
    return any(f->object in f.extent && attribute in f.intent,view.factors) ? proven : unknown_truth
end
