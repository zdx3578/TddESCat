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
    bases = [BitSet(get(position,item,0) for item in seed) for seed in seeds]
    any(seed->0 in seed,bases) && throw(ArgumentError("Unknown seed object"))
    worker=NativeActionCategory.CHANNEL[]
    rectangles=if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing native concept solver")
        recorded_concepts(domains,vocabulary,known,excluded,bases)
    else
        native_concepts(worker,domains,vocabulary,known,excluded,bases)
    end
    factors = NamedTuple[]
    concepts = NamedTuple[]
    covered = Set{Tuple{Int,eltype(vocabulary)}}()
    for (;closed,intent,possible) in rectangles
        factor = (;extent=domains[collect(closed)],intent,possible=domains[collect(possible)])
        push!(concepts,factor)
        length(closed) * length(intent) > length(closed) + length(intent) || continue
        union!(covered,((object,attribute) for object in closed for attribute in intent))
        push!(factors,factor)
    end
    residual = sort!([(domains[object],attribute) for attribute in vocabulary for object in known[attribute]
        if (object,attribute) ∉ covered];by=repr)
    negative = Set((domains[i],attribute) for attribute in vocabulary for i in excluded[attribute])
    return (;factors,concepts,residual,negative,objects=domains,attributes=vocabulary)
end

function recorded_concepts(domains,vocabulary,known,excluded,bases)
    rectangles=NamedTuple[]
    for extent in bases
        isempty(extent) && continue
        intent = [attribute for attribute in vocabulary if issubset(extent,known[attribute])]
        isempty(intent) && continue
        closed = reduce(intersect,(known[attribute] for attribute in intent))
        possible = setdiff(BitSet(eachindex(domains)),
            reduce(union,(excluded[attribute] for attribute in intent)))
        rectangle=(;closed,intent,possible)
        rectangle in rectangles || push!(rectangles,rectangle)
    end
    rectangles
end

function native_concepts(worker,domains,vocabulary,known,excluded,bases)
    rectangles=NamedTuple[]
    isempty(bases) && return rectangles
    input=IOBuffer()
    println(input,"54 ",length(bases))
    cells=sum(a->length(known[a])+length(excluded[a]),vocabulary;init=0)
    println(input,length(domains),' ',length(vocabulary),' ',cells)
    for (j,a) in pairs(vocabulary), (flag,rows) in ((1,known[a]),(0,excluded[a])), i in rows
        println(input,i,' ',j,' ',flag)
    end
    for seed in bases
        println(input,length(seed))
        println(input,join(seed,' '))
    end
    raw=NativeActionCategory.exchange(worker,input,"concepts")
    0<=first(raw)<=length(bases) || error("Wrong concept count")
    offset=1
    for _ in 1:first(raw)
        n,m,k=raw[offset+1:offset+3]
        1<=n<=k<=length(domains) && 1<=m<=length(vocabulary) || error("Invalid concept dimensions")
        offset+=3
        closed=raw[offset+1:offset+n]
        intent=vocabulary[raw[offset+n+1:offset+n+m]]
        possible=raw[offset+n+m+1:offset+n+m+k]
        issubset(closed,possible) || error("Positive concept outside possible extent")
        push!(rectangles,(;closed,intent,possible))
        offset+=n+m+k
    end
    offset==length(raw) || error("Trailing concept data")
    rectangles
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
