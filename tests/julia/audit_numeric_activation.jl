# Read a sealed pre-learning checkpoint into disposable memory. Refit one
# published batch and compare the original trial identities on each model.
# The cost interval excludes restoration, corpus loading and hashing.
using TddESCat, SHA, JSON
const T=TddESCat

function formula_evidence(f)
    io=IOBuffer()
    claims=String[]
    for ((term,guard),claim) in f.claims
        answers=[get(claim.answers,e,:missing) for e in f.order]
        JSON.json(io,(string(term.code),term.ports,guard,answers,
            get(claim,:cover_only,false),get(claim,:numeric_cover,nothing)))
        push!(claims,bytes2hex(sha256(take!(io))))
    end
    work=T.semantic_hash([(string(t.code),t.ports,g) for (t,g) in f.work])
    return (;claims=length(claims),digest=T.semantic_hash(sort!(claims)),work,
        cursor=string(f.cursor),grammar=string(f.grammar_cursor),revision=f.grammar_revision,
        slots=T.semantic_hash(f.slots),literals=T.semantic_hash(f.literals),order=f.order,
        rows=T.semantic_hash(T.parse_json(JSON.json(f.rows))))
end

function activation_evidence(knowledge)
    catalog=NamedTuple[]
    for (owner,table) in (("active",knowledge.active),("observed",values(knowledge.observed_conditions)))
        for a in table
            models=[formula_evidence(m.numeric) for m in a.rule.effects if !isnothing(m.numeric)]
            push!(catalog,(;owner,rule=a.rule.id,identifier=T.active_id(a),models,
                a.condition.support,a.condition.excluded,a.condition.unresolved))
        end
    end
    return sort!(catalog;by=x->(x.owner,x.identifier))
end

function evaluate_activation(store,manifest,job,limits)
    state=T.unpack_epoch_graph(store,manifest["graph"])["run"].state
    knowledge,pairs=state.knowledge,state.pairs
    T.learning_batch(pairs)==T.read_json(joinpath(job,"batch.json")) || error("Wrong frozen batch")
    directory=T.store_path(store,"publication")
    input=T.read_json(joinpath(job,"construction-input.json"))
    expected=T.read_json(joinpath(job,"observations.json"))
    initial=T.current_learning_library(directory;head=input)
    corpus=T.relation_corpus(pairs;previous_signature=initial.signature,library=initial.snapshot,
        prior_constructions=initial.evidence,observations=knowledge.observations,
        residual_proofs=T.recorded_residual_sources(store,pairs))
    head=T.current_learning_library(directory;head=merge(input,Dict("construction"=>expected["construction_head"])))
    T.refresh_guard_methods!(knowledge,head)
    measurement=@timed T.activate_constructed_schemas!(knowledge,corpus,pairs,limits;library=head)
    measurement.value==expected["activated"] || error("Model identities changed")
    return knowledge,(seconds=measurement.time,allocated=measurement.bytes,compile=measurement.compile_time)
end

function audit_activation(public_dir,event,job_name,config,output)
    store=T.RunStore(public_dir)
    basename(event)==event && occursin(r"^job-[0-9]+$",job_name) || error("Invalid event or job")
    job=T.store_path(store,"learning",job_name)
    e=T.read_json(T.store_path(store,"events",event*".json"))
    journal=T.read_json(T.store_path(store,"learning","cognitive-journal",event*"-settled.json"))
    manifest=T.parse_json(String(T.read_blob(store,journal["manifest"])))
    manifest["response"]==e["response_blob"] && manifest["event"]==e["event_id"]==event &&
        manifest["changes"]["phase"]=="settled" || error("Unsealed activation input")
    limits=T.mechanism_limits(T.load_run_config(config))
    function replay(prune)
        Base.ScopedValues.with(T.NUMERIC_RELEVANCE=>prune,T.NUMERIC_GUARD_COVER=>true,
            T.GUARD_REPAIR_COVER=>true,T.GUARD_ATTRIBUTION=>true,T.JOINT_COUNT_READS_VERSION=>1,
            T.EFFECT_DEFINITION_MEMO=>T.EffectDefinitionMemo()) do
            evaluate_activation(store,manifest,job,limits)
        end
    end
    results=NamedTuple[]
    for prune in (false,true)
        _,cold=replay(prune)
        GC.gc()
        k,warm=replay(prune)
        evidence=activation_evidence(k)
        push!(results,(;prune,cold,warm,evidence))
        println(JSON.json((;prune,cold,warm,models=length(evidence))))
        flush(stdout)
    end
    function observations(rows)
        pairs=[(r.owner,r.rule)=>(r.support,r.excluded,r.unresolved) for r in rows]
        allunique(first.(pairs)) || error("Ambiguous activation identity")
        return Dict(pairs)
    end
    a,b=observations.(getproperty.(results,:evidence))
    same=a==b
    ispath(output) && error("Output already exists")
    open(output,"w") do io
        JSON.json(io,(;event,job=job_name,manifest=journal["manifest"],same,results))
    end
    same || error("Observed support, excluded or unresolved trial identities changed")
end

length(ARGS)==5 || error("Expected PUBLIC EVENT JOB CONFIG OUTPUT")
audit_activation(ARGS...)
