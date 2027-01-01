# One finite occurrence carrier per scope. Only the observed image of
# (condition, effect) travels to GAP. Expansion, provenance and permission
# always belong to the particular request, including duplicate truth pairs.
import ..TddESCat: semantic_hash, Truth, proven, disproven, unknown_truth

function predicate_code(v)
    v === true || v === proven ? 1 :
    v === false || v === disproven ? 0 :
    v === nothing || v === unknown_truth ? 2 : throw(ArgumentError("Unbound predicate value"))
end

function predicate_image(r)
    r.scope isa AbstractString && !isempty(r.scope) &&
        length(r.ids)==length(r.condition)==length(r.effect) && allunique(r.ids) &&
        all(x->x isa String && !isempty(x),r.ids) || throw(ArgumentError("Invalid occurrence scope"))
    codes=Int[1+3*predicate_code(a)+predicate_code(b) for (a,b) in zip(r.condition,r.effect)]
    image=sort!(unique(codes))
    # Record the index map in the caller's order, never identify two
    # occurrences just because their condition and effect coincide.
    projection=Int[searchsortedfirst(image,v) for v in codes]
    seal=semantic_hash((r.scope,r.ids,codes))
    (;image,projection,seal)
end

function predicate_reply(raw,images)
    cursor=0
    function take(n)
        0<=n<=length(raw)-cursor || error("Truncated predicate certificate")
        cursor+=n
        raw[cursor-n+1:cursor]
    end
    number()=only(take(1))
    number()==length(images) || error("Wrong predicate batch")
    result=map(images) do codes
        number()==length(codes) || error("Wrong predicate carrier")
        cells=[take(number()) for _ in 1:9]
        cells==[findall(==(j),codes) for j in 1:9] || error("Noncommuting occurrence pullback")
        function inclusion(bad,domain)
            n=number()
            n==(isempty(bad) ? length(domain) : -length(bad)) || error("Incorrect inclusion domain")
            rows=take(abs(n))
            rows==(isempty(bad) ? domain : bad) || error("Wrong inclusion witness")
            (;included=n>=0,rows)
        end
        necessary=inclusion(cells[2],sort([cells[2];cells[5]]))
        sufficient=inclusion(cells[4],sort([cells[4];cells[5]]))
        (;cells,necessary,sufficient)
    end
    cursor==length(raw) || error("Extra predicate evidence")
    result
end

function predicate_regions!(worker,requests)
    worker!==nothing && worker===CHANNEL[] && process_running(worker.kernel.process) &&
        AdjacentEffects.ACTIVE_QUOTIENT[]===worker.kernel || error("No active predicate worker")
    isempty(requests) && return NamedTuple[]
    domains=predicate_image.(requests)
    images=unique([d.image for d in domains])
    request=IOBuffer()
    println(request,length(images))
    for image in images
        println(request,length(image))
        isempty(image) || println(request,join(image,' '))
    end
    wire=exchange(worker,request,"predicate_regions")
    proofs=Dict(zip(images,predicate_reply(wire,images)))
    map(requests,domains) do r,d
        proof=proofs[d.image]
        # Reconstruct the actual subobjects on occurrence identities.
        cell=zeros(Int,length(d.image))
        for (v,ix) in pairs(proof.cells)
            cell[ix].=v
        end
        pulled=cell[d.projection]
        rows=[findall(==(j),pulled) for j in 1:9]
        for (i,(a,b)) in enumerate(zip(r.condition,r.effect))
            pulled[i]==1+3*predicate_code(a)+predicate_code(b) || error("Changed concrete truth pair")
        end
        lower=findall(v->v in (7,8,9),pulled)
        upper=findall(v->v in (3,6,9),pulled)
        (;r.scope,d.seal,d.image,d.projection,arrows=deepcopy(proof),rows,
          necessary_counterexamples=r.ids[rows[2]],sufficient_counterexamples=r.ids[rows[4]],
          support=r.ids[rows[5]],untriggered=r.ids[rows[1]],
          missing_condition=r.ids[lower],missing_effect=r.ids[upper],complete=isempty(lower)&&isempty(upper))
    end
end
