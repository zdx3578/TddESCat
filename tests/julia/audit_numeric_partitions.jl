# Reconstruct the public numerical conflicts requested by each sealed scope.
# No unseen expression, observation or later feedback enters the sample.
using TddESCat
const T=TddESCat

function reconstruct(scope)
    f=T.ScalarFrontier()
    material=scope["guard_covers"]
    for r in material["rows"]
        event=r["event"]
        state=(slots=Dict{String,Int}(r["state"]["slots"]),features=Dict{String,Int}(r["state"]["features"]))
        for (k,v) in state.features
            (k,v) in f.literals || push!(f.literals,(k,v))
        end
        f.rows[event]=(;state,before=r["before"],after=r["after"],phase=:final,guard_input=(instance=scope["instance"],))
        push!(f.order,event)
    end
    keys=Tuple[]
    for p in material["proofs"]
        e=p["expression"]
        term=T.ScalarProgram(parse(BigInt,e["code"]),Tuple(e["ports"]))
        guard=Tuple((String(a),Int(b)) for (a,b) in e["guard"])
        push!(keys,(term,guard))
        if term ∉ f.terms
            T.remember_term!(f,term;immediate=true)
        end
    end
    return (;f,keys,proofs=material["proofs"])
end

function generate(items,shared)
    batch_count=0
    calls=0
    all_proofs=NamedTuple[]
    for item in items
        f=item.f
        batch=shared ? T.numeric_partition_batch() : nothing
        for term in f.terms
            answers=f.claims[(term,())].answers
            @assert all(x->x in (:positive,:counterexample),values(answers))
            @assert any(==(:counterexample),values(answers))
            calls+=count(==(:positive),values(answers))
            T.seed_numeric_covers!(f,term,answers;batch)
        end
        shared && (batch_count+=length(batch))
        append!(all_proofs,[f.claims[k].numeric_cover for k in item.keys])
    end
    return (;batch_count,calls,all_proofs)
end

function seed_assessments!(items,shared)
    patterns=projected=reuses=0
    for item in items
        f=item.f
        seeds=shared ? T.NumericSeedBatch() : nothing
        batch=T.numeric_partition_batch()
        for term in f.terms
            T.seed_numeric_guards!(f,term;seeds,batch)
        end
        if shared
            patterns+=length(seeds.patterns)
            reuses+=seeds.reuses
            projected+=seeds.projected
        end
    end
    return (;patterns,reuses,projected)
end

function compare_seeding(items)
    comparisons=NamedTuple[]
    for shared_first in (false,true)
        a,b=deepcopy(items),deepcopy(items)
        for shared in (shared_first,!shared_first)
            seed_assessments!(deepcopy(items[1:1]),shared)
            result=@timed seed_assessments!(shared ? b : a,shared)
            push!(comparisons,(;shared,result.time,result.bytes,result.value...))
        end
        for (u,v) in zip(a,b)
            @assert u.f.claims==v.f.claims && u.f.work==v.f.work
            @assert allunique(objectid(q.answers) for q in values(v.f.claims))
        end
    end
    return comparisons
end

function audit(store,name)
    file=T.store_path(store,"predictions",name)
    sha=T.content_hash_file(file)
    @assert T.read_json(T.store_path(store,"commands",name))["dispatch"]["prediction_sha256"]==sha
    values=T.read_json(file)["predicted_values"]
    items=[reconstruct(values[k]) for k in sort!(collect(keys(values))) if startswith(k,"numeric-scope-") &&
        haskey(values[k],"guard_covers") && !isempty(values[k]["guard_covers"]["proofs"])]
    originals=[p for item in items for p in item.proofs]
    @assert !isempty(originals)
    results=NamedTuple[]
    for shared in (false,true,true,false)
        generate(deepcopy(items[1:1]),shared)
        inputs=deepcopy(items)
        computation=@timed generate(inputs,shared)
        r=computation.value
        @assert T.parse_json(T.JSON.json(r.all_proofs))==originals
        epoch=T.CognitiveEpoch()
        data=T.pack_cognition(r.all_proofs;epoch)
        push!(results,(;shared,r.batch_count,r.calls,computation.time,computation.bytes,data.reachable))
    end
    seeds=Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        compare_seeding(items)
    end
    println(T.JSON.json((;name,sha,matched=length(originals),scopes=length(items),results,seeds)))
    flush(stdout)
end
for name in ARGS[2:end]
    audit(T.RunStore(ARGS[1]),name)
end
