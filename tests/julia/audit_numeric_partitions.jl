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
    println(T.JSON.json((;name,sha,matched=length(originals),scopes=length(items),results)))
    flush(stdout)
end
for name in ARGS[2:end]
    audit(T.RunStore(ARGS[1]),name)
end
