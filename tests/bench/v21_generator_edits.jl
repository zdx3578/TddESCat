# Development replay. Borrow only the conflict obligations of phase rules
# independently reconstructed in v21_effect_invention.py. One game is one
# possible root, even if the archive contains other overlapping runs.
using TddESCat
const T=TddESCat

function unsealed_examples(baseline,log)
    ports=T.derive_effect_decompositions().ports
    costs=getproperty.(ports,:cost)
    seen=Set{Tuple{String,String}}()
    rows=NamedTuple[]
    sources=NamedTuple[]
    offered=0
    for (i,batch) in pairs(log),(j,record) in pairs(batch["rows"])
        for (k,image) in pairs(record["judgment"]["generation"]["accepted"])
            offered+=1
            route=image["path"]["route"]
            cuts=[Int[x["cut"]...] for x in route["conflict"]]
            q=T.generation_question(cuts,costs;reads=ports)
            key=(batch["game"],T.semantic_hash(q))
            key in seen && continue
            push!(seen,key)
            root="archive-"*T.semantic_hash(batch["game"])
            entry=T.generation_example(baseline,q,root,length(rows)+1)
            entry.trace.selected==route["selected"] || error("Old reading not reproduced")
            push!(sources,(;i,j,k,image=image["definition"]))
            push!(rows,entry)
        end
    end
    return (;offered,sources,rows)
end

function derive_from_development(path,out)
    !ispath(out) || error("Output exists")
    old=T.build_generator()
    data=unsealed_examples(old,T.read_json(path))
    trial=@timed T.derive_generator_edit(old,data.rows)
    observed=trial.value
    println((;data.offered,unique_inputs=length(data.rows),observed.status,observed.work))
    if observed.status===:candidate
        println((;observed.proposal.edit.rule,observed.comparison.summary))
    end
    T.atomic_json(out,(;source=T.content_hash_file(path),old,data,observed,trial.bytes,ns=T.compression_ns(trial)))
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && derive_from_development(ARGS...)
