# Retrospective physical comparison only. A stored job dictionary decodes
# exact, already issued terms. It must never propose or qualify a new term.
using TddESCat
const MT=TddESCat

function member_terms(public)
    original=joinpath(public,"learning","execution.jsonl")
    seed=nothing
    pairs=Any[]
    for line in eachline(original)
        occursin("\"member_activity\"",line) || continue
        for row in MT.parse_json(line)["member_activity"]
            if row["kind"]=="generation"
                isnothing(seed) || error("More than one source handler")
                seed=row["seed"]
            elseif row["kind"]=="comparison"
                !isnothing(seed) && row["price"]["handler"]==seed["program"]["definition"] ||
                    error("Request precedes its handler")
                push!(pairs,row)
            end
        end
    end
    isempty(pairs) && error("No comparisons")
    return seed,pairs
end

function member_lexicon(public,requests)
    needed=Set(m.match for q in requests for m in eachmatch(r"(?:op|lib)_[0-9a-f]{64}",q["input"]["term"]))
    root=joinpath(public,"learning")
    for name in sort!(filter(s->occursin(r"^job-[0-9]{6,}$",s),readdir(root)))
        file(key)=joinpath(root,name,"input",key*".json")
        all(isfile∘file,("signature","initial_library")) || continue
        signature=MT.read_json(file("signature"))
        library=MT.read_json(file("initial_library"))
        registry,defs=MT.registry_from(signature,library)
        all(k->haskey(registry,k),needed) || continue
        return (;signature,library,job=name,signature_hash=MT.content_hash_file(file("signature")),
            library_hash=MT.content_hash_file(file("initial_library")))
    end
    error("No archived dictionary can decode all previously issued requests")
end

function term_context(store,input)
    scope=input["scope"]
    ref=scope[2]
    ref==input["event"] && MT.valid_id(ref) || error("Unbound public frame")
    event=MT.read_json(MT.store_path(store,"events",ref*".json"))
    event["completion"]=="confirmed" && event["event_id"]==ref || error("Unconfirmed public input")
    response=MT.parse_json(String(MT.read_blob(store,event["response_blob"])))
    frame=MT.matrix_frame(last(response["frame"]))
    found=nothing
    for n in (4,8)
        for shape in MT.color_components(frame,n).groups
            "color-support-"*MT.semantic_hash(shape)==scope[4] || continue
            isnothing(found) || found==shape || error("Ambiguous original support")
            found=shape
        end
    end
    isnothing(found) && error("No original public support")
    binding=MT.MotionBinding(found,MT.anchor(found))
    env=MT.observed_relation_context(frame,binding,ref).context
    MT.scope_identity(env.scope)==scope || error("Different component scope")
    return env
end

function term_physical(query,base,item,handler,first)
    input=item["input"]
    target=input["target"]
    env=MT.member_reference_clone(base)
    request=MT.checked_relation_request(query,env,:filter;target)
    collect(request.context.rights)==input["rights"] || error("Different atom authorization")
    timed=@timed MT.member_pair_trial(query,env,request,target,handler,input["group"],input["order"],
        Symbol(input["caller"]),first;revision=true)
    result=timed.value.measurement
    result.status===:measured || error("Independent arms disagree")
    result.row.family==input["family"] && timed.value.input_size==input["input_size"] ||
        error("Different terms or authorized relations")
    for side in ("direct","pull")
        arm=getproperty(result,Symbol(side))
        string(arm.result.verdict)==item[side]["result"]["verdict"] || error("Changed truth")
    end
    return (;first,ns=MT.compression_ns(timed),compile_ns=MT.member_compile_ns(timed),timed.bytes,
        result.direct,result.pull,timed.value.costs,timed.value.input_size)
end

function measure_member_terms(public)
    store=MT.RunStore(public)
    seed,pairs=member_terms(public)
    handler=MT.restore_row_handler(seed["program"])
    dict=member_lexicon(public,pairs)
    return measure_member_inputs(store,pairs,handler,dict)
end

function measure_member_inputs(store,pairs,handler,dict)
    compiled=Dict{String,NamedTuple}()
    frames=Dict{Tuple,MT.RelationEvaluation}()
    terms=Dict{String,NamedTuple}()
    bindings=String[]
    function execute(item,first)
        input=item["input"]
        query=get!(compiled,input["term"]) do
            result=MT.prepare_relation_query(input["term"],dict.signature;slots=["SceneBefore"],library=dict.library)
            MT.wire_text(result.wire)==input["term"] || error("Different issued term")
            result
        end
        ctx=get!(frames,Tuple(input["scope"])) do
            term_context(store,input)
        end
        return term_physical(query,ctx,item,handler,first)
    end
    # Aliased calls are counted, but the same decoded task can be priced once.
    for item in pairs
        input=item["input"]
        id=MT.semantic_hash([input[k] for k in ("term","scope","target","rights")])
        push!(bindings,id)
        if haskey(terms,id)
            prior=terms[id]
            prior.input_size==input["input_size"] && string(prior.direct.result.verdict)==item["direct"]["result"]["verdict"] ||
                error("Aliased request changed its truth or rows")
            continue
        end
        cost=execute(item,item["demand_first"])
        terms[id]=cost
        if length(terms)<=6 || length(terms)%10==0
            println((;unique=length(terms),order=item["order"],ms=cost.ns/1e6,compile_ms=cost.compile_ns/1e6))
            flush(stdout)
        end
    end
    repeated=Dict{String,NamedTuple}()
    for (id,item) in zip(bindings,pairs)
        haskey(repeated,id) && continue
        again=execute(item,!terms[id].first)
        for side in (:direct,:pull)
            getproperty(again,side).result==getproperty(terms[id],side).result || error("Order-sensitive proof")
        end
        repeated[id]=again
    end
    return (;dict.job,dict.signature_hash,dict.library_hash,definition=handler.program.definition,bindings,
        terms,repeated,contexts=length(frames),programs=length(compiled))
end

function term_report(public,output)
    ispath(output) && error("Output already exists")
    session=MT.read_json(joinpath(public,"learning","session.json"))
    version=MT.join_pair_protocol(session)
    Base.cumulative_compile_timing(true)
    try
        enabled=MT.component_key_protocol(session,session["frozen"])
        trial=@timed Base.ScopedValues.with(MT.JOIN_PAIR_PROTOCOL=>version,MT.COMPONENT_KEY_PROOFS=>enabled) do
            measure_member_terms(public)
        end
        MT.atomic_json(output,(;version,component_key_version=Int(enabled),trial.value...,ns=MT.compression_ns(trial),trial.bytes,
            compile_ns=MT.member_compile_ns(trial)))
    finally
        Base.cumulative_compile_timing(false)
    end
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && term_report(ARGS...)
