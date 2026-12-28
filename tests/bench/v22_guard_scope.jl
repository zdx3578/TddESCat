# Usage: v22_guard_scope.jl PUBLIC job-000005 NEW_DIRECTORY [ROUNDS]
# Re-enter only the numeric scope refit of this recorded construction job.
# No dispatch, publication, policy selection or modification of the checkpoint.
include(joinpath(@__DIR__,"v21_program_rankings.jl"))
using SHA

function scope_rules(folder,h,job,batch)
    pairs=T.checked_effect_batch(h.state,h.entry,batch,length(batch["inputs"]))
    previous=T.read_json(joinpath(job,"construction-input.json"))
    k=h.state.knowledge
    initial=T.current_learning_library(joinpath(folder,"publication");head=previous)
    corpus=T.relation_corpus(pairs;previous_signature=initial.signature,library=initial.snapshot,
        prior_constructions=initial.evidence,observations=k.observations,
        residual_proofs=T.recorded_residual_sources(h.store,pairs))
    events=Dict(b.event["event_id"]=>a for (a,b) in pairs)
    compiled=Dict(x.output.event_id=>x for x in corpus.compiled)
    before=length(k.role_language)
    for schema in corpus.schemas, (event,port) in zip(schema.sources,schema.ports)
        T.register_source_roles!(k.role_language,schema,compiled[event],port,last(events[event].observation.frames))
    end
    rules=T.JointMechanism[]
    if length(k.role_language)>before
        for table in (k.active,k.observed_conditions), index in keys(table)
            rule=table[index].rule
            any(e->!isnothing(e.numeric) && T.needs_numeric_roles(e.numeric,k.role_language),rule.effects) &&
                push!(rules,rule)
        end
    end
    @show length(corpus.schemas) before length(k.role_language) length(k.trials) length(rules)
    flush(stdout)
    rules
end

function scope_signature(rule)
    effects=NamedTuple[]
    for (slot,e) in pairs(rule.effects)
        f=e.numeric
        isnothing(f) && continue
        tables=Base.IdSet()
        cache=IdDict()
        qualified=answers=0
        for ((term,guard),c) in f.claims
            qualified+=T.valid_numeric_claim(f,c,cache)
            answers+=length(c.answers)
            push!(tables,c.answers isa T.NumericHistory ? c.answers.entries : c.answers)
            for (event,verdict) in c.answers
                source=T.numeric_verdict(term,guard,f.rows[event])
                verdict===source || error("Wrong verdict at $((rule.id,slot,event,term,guard,source,verdict))")
            end
        end
        push!(effects,(;slot,qualified,answers,claims=length(f.claims),queue=length(f.work),images=length(tables),
            T.scalar_checkpoint(f).scoped_digest,readings=T.semantic_hash(e.readings)))
    end
    (;rule.id,effects)
end

function scope_panel(rules,k,work,output,run)
    trace=T.ExecutionTrace("","scope",ReentrantLock(),"","",0,0,Dict(),Dict())
    GC.gc(true)
    live=Int(Base.gc_live_bytes())
    result=@timed Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        reader=T.trial_component_reader()
        [T.refine_measurement_scope(rule,k.trials;work,language=k.role_language,frame_components=reader)
         for rule in rules]
    end
    GC.gc(true)
    heap_growth=Int(Base.gc_live_bytes())-live
    signature=scope_signature.(result.value)
    trial=(;run,result.time,result.gctime,result.bytes,result.compile_time,heap_growth,
        peak_bytes=Int(Sys.maxrss()),work,trace.counters,signature)
    @show run result.time result.bytes heap_growth get(trace.counters,"numeric_guard_image_opportunities",0)
    flush(stdout)
    T.atomic_json(joinpath(output,"scope-$run.json"),trial)
end

function replay(folder,name,output,repeats="4")
    mkdir(output)
    job=joinpath(folder,"learning",name)
    batch=T.read_json(joinpath(job,"batch.json"))
    ref=last(batch["inputs"])[2]
    digest=T.read_json(joinpath(folder,"learning","cognitive-journal",ref*"-settled.json"))["manifest"]
    h=frozen_offer(folder,digest)
    @assert h.entry.event["event_id"]==ref
    work=get(TOML.parsefile(joinpath(folder,"agent.toml"))["search"],"guard_work_per_receipt",1)
    metadata=(;name,ref,digest,work,batch=T.semantic_hash(batch),julia=string(VERSION),
        raw_batch=bytes2hex(sha256(read(joinpath(job,"batch.json")))),
        relevance=bytes2hex(sha256(read(joinpath(dirname(pathof(T)),"NumericRelevance.jl")))),
        gap=T.NativeActionCategory.package_digest(),driver=bytes2hex(sha256(read(@__FILE__))),
        measurement=bytes2hex(sha256(read(joinpath(dirname(pathof(T)),"Measurement.jl")))))
    T.atomic_json(joinpath(output,"identity.json"),metadata)
    @show metadata
    flush(stdout)
    GC.gc(true)
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        T.with_session_learning(h.session,false) do
            T.with_compression_run(T.RunStore(output)) do _
                rules=scope_rules(folder,h,job,batch)
                isempty(rules) && return
                for i in 0:parse(Int,repeats)
                    scope_panel(i==0 ? first(rules,4) : rules,h.state.knowledge,work,output,i)
                end
            end
        end
    end
end
replay(ARGS...)
