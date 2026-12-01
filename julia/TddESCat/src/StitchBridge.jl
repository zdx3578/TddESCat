function stitch_refutation_reads(revisions,claims,checks,event)
    revised=Dict((r["withdrawn"],q)=>r["replacement"] for r in revisions
        if r["domain_continuous"] && r["withdrawn"]!=r["replacement"] && r["event_ref"]==event
        for q in r["refuted_queries"])
    isempty(revised) && return NamedTuple[]
    observed=Set(response_field(r,:query_ref) for r in checks if response_field(r,:event)==event &&
        string(response_field(r,:status))=="refuted" && response_field(r,:observable)===true &&
        response_field(r,:independent)===true)
    rows=NamedTuple[]
    for q in claims
        ref=response_field(q,:query_ref)
        version=response_field(q,:definition_version)
        ref in observed && string(response_field(q,:guard))=="proven" &&
            !isnothing(response_field(q,:holds)) && haskey(revised,(version,ref)) || continue
        reads=Set{String}(response_field(q,:definition_reads,()))
        union!(reads,(response_field(r,:definition) for r in response_field(q,:relation_reads,())))
        filter!(r->startswith(r,"lib_"),reads)
        isempty(reads) || push!(rows,(;query=ref,withdrawn=version,replacement=revised[(version,ref)],
            definitions=sort!(collect(reads))))
    end
    return rows
end

function stitch_publication_calls(bundle)
    entries=bundle["library"]
    used=Set{String}(row["definition_ref"] for row in bundle["calls"])
    for entry in Iterators.reverse(entries)
        entry["stable_id"] in used && union!(used,entry["definition"]["dependencies"])
    end
    return used
end

function counterexample_stitch_predecessor(store,kind,consumer,sources,requested)
    refs = intersect(Set(row["event_ref"] for row in sources),Set(requested))
    paths=[store_path(store,"learning","stitch-counterexamples",ref*".json") for ref in sort!(collect(refs))]
    witnesses=[read_json(path) for path in paths if isfile(path)]
    isempty(witnesses) && return nothing
    # An existing handoff already owns this input's refutation. Its worker or
    # persisted frontier continues under the ordinary search lifecycle.
    settled=Set{Tuple{String,String,String}}()
    sequences=Dict{String,Int}()
    sequence(ref)=get!(sequences,ref) do
        path=store_path(store,"events",ref*".json")
        isfile(path) ? read_json(path)["sequence"] : typemax(Int)
    end
    for job in Iterators.reverse(learning_jobs(store))
        handoff=joinpath(job,"search-obligation-handoff.json")
        if isfile(handoff) && isfile(joinpath(job,"input","manifest.json"))
            old=read_json(handoff)
            if old["intent"]==kind && old["consumer"]==consumer
                for witness in get(old,"counterexamples",())
                    union!(settled,((witness["event"],r["query"],definition)
                        for r in witness["reads"] for definition in r["definitions"]))
                end
            end
        end
        assessment=joinpath(job,"assessment.json")
        isfile(assessment) || continue
        publication=get(read_json(assessment),"publication",nothing)
        isnothing(publication) && continue
        input=joinpath(job,"input")
        manifest=joinpath(input,"manifest.json")
        isfile(manifest) || continue
        original=read(manifest)
        context=stitch_input(input,parse_json(String(copy(original))),"semantic_context")
        (context["intent"],context["consumer"])==(kind,consumer) || continue
        previous=context["obligation_refs"]
        cutoff=maximum(sequence,previous;init=0)
        eligible=filter(w->w["sequence"]>cutoff && w["event"] ∉ previous,witnesses)
        isempty(eligible) && continue
        prior=read_published_stitch(store_path(store,"publication");publication)
        prior.bundle["input_sha256"]==content_hash(original) || continue
        used=stitch_publication_calls(prior.bundle)
        matched=Dict{String,Any}[]
        for witness in eligible
            rows=Dict{String,Any}[]
            for r in witness["reads"]
                relevant=filter(d->d in used && (witness["event"],r["query"],d) ∉ settled,r["definitions"])
                isempty(relevant) || push!(rows,merge(r,Dict("definitions"=>relevant)))
            end
            isempty(rows) || push!(matched,merge(witness,Dict("reads"=>rows)))
        end
        isempty(matched) || return (;job,publication,witnesses=matched)
    end
    return nothing
end

function freeze_stitch_job(directory, job_id, snapshot_id, library::LibrarySnapshot,
                           signature, programs, origins, slots; repo_root, config_path=nothing,
                           config_text=nothing, engine_identity=nothing, input_scope_complete=true,
                           intent="symbolic", consumer="structural-search", obligation_refs=String[],
                           predecessor_job=nothing, counterexample_store=nothing)
    xor(isnothing(config_path), isnothing(config_text)) || error("Provide one worker configuration source")
    config = isnothing(config_text) ? read(config_path, String) : config_text
    stitch_policy(config)
    mkpath(directory)
    isempty(readdir(directory)) || error("The frozen job directory must be fresh")
    upstream = TOML.parsefile(joinpath(repo_root, "third_party", "egg-stitch", "UPSTREAM.toml"))
    if isnothing(engine_identity)
        worker = joinpath(repo_root, "target", "release", "tddesc-stitch")
        engine_identity = parse_json(read(Cmd([worker, "--identity"]), String))
    end
    engine = Dict(
        "upstream_commit" => upstream["revision"],
        "source_git_tree" => upstream["tree_sha1"],
        "cargo_lock_sha256" => content_hash(read(joinpath(repo_root, "Cargo.lock"))),
        "rust_version" => TOML.parsefile(joinpath(repo_root, "rust-toolchain.toml"))["toolchain"]["channel"],
        "protocol_version" => LEARN_PROTOCOL,
        "build_sha256" => engine_identity["build_sha256"],
        "binary_sha256" => engine_identity["binary_sha256"],
    )
    manifest = Dict{String,Any}(
        "job_id" => job_id, "evidence_snapshot_id" => snapshot_id, "library_base_version" => library.version,
        "protocol_version" => LEARN_PROTOCOL, "codec_version" => STITCH_CODEC,
        "program_count" => length(programs), "slot_context" => slots, "engine_pin" => engine,
        "input_scope_complete" => input_scope_complete,
    )
    sources, semantics = describe_learning_context(signature,library.entries,programs,origins,slots;
        intent,consumer,obligation_refs)
    counterexample = if isnothing(predecessor_job) && !isnothing(counterexample_store)
        counterexample_stitch_predecessor(counterexample_store,intent,consumer,sources,obligation_refs)
    end
    isnothing(counterexample) || (predecessor_job=counterexample.job)
    for (name, extension, data) in (
        ("signature", "json", JSON.json(signature)),
        ("programs", "json", JSON.json(programs)),
        ("origins", "json", JSON.json(sources)),
        ("semantic_context", "json", JSON.json(semantics)),
        ("initial_library", "json", JSON.json(library.entries)),
        ("rules", "json", "[]"),
        ("config", "toml", config),
    )
        filename = name * "." * extension
        atomic_write(joinpath(directory, filename), data)
        manifest[name * "_file"] = Dict("path" => filename, "bytes" => ncodeunits(data), "sha256" => content_hash(data))
    end
    manifest_bytes = JSON.json(manifest) * "\n"
    if !isnothing(predecessor_job)
        job = realpath(dirname(directory))
        old_job = realpath(predecessor_job)
        dirname(old_job) == dirname(job) && old_job != job && basename(job) == job_id ||
            error("A search retry must identify a distinct sibling job")
        old_input = joinpath(old_job,"input")
        old_bytes = read(joinpath(old_input,"manifest.json"))
        old = parse_json(String(copy(old_bytes)))
        old["job_id"] == basename(old_job) || error("Search predecessor identity differs")
        fields = ("signature","programs","origins","semantic_context","initial_library","rules","config")
        for field in fields
            stitch_blob(old_input,old,field)
        end
        context = stitch_input(old_input,old,"semantic_context")
        (intent,consumer) == (context["intent"],context["consumer"]) ||
            error("Cannot transfer search obligations across unrelated consumers")
        previous_refs = Set{String}(context["obligation_refs"])
        next_refs = Set{String}(obligation_refs)
        changed = sort!([key for key in keys(manifest) if old[key] != manifest[key]])
        # A retry owns a new search. The previous heap, seen/exclusions and partial
        # proofs remain at their original input even when the event sets overlap.
        handoff=Dict(
            "format"=>"stitch-obligation-handoff/v1", "intent"=>intent,"consumer"=>consumer,
            "from_job"=>old["job_id"], "from_manifest"=>content_hash(old_bytes),
            "to_job"=>job_id, "to_manifest"=>content_hash(manifest_bytes),
            "changed_dependencies"=>changed,
            "continued_obligations"=>sort!(collect(intersect(previous_refs,next_refs))),
            "previous_only_obligations"=>sort!(collect(setdiff(previous_refs,next_refs))),
            "new_obligations"=>sort!(collect(setdiff(next_refs,previous_refs))),
            "search_state_transfer"=>"none", "prior_search_owner"=>old["job_id"])
        if !isnothing(counterexample)
            handoff["counterexample_publication"]=counterexample.publication
            handoff["counterexamples"]=counterexample.witnesses
        end
        atomic_json(joinpath(job,"search-obligation-handoff.json"),handoff)
    end
    atomic_write(joinpath(directory, "manifest.json"), manifest_bytes)
    return manifest
end

function constructed_origin(node,registry,definitions)
    node["kind"]=="Call" || return false
    op=node["operator"]
    descriptor=get(registry[op],"descriptor",nothing)
    return haskey(definitions,op) || (!isnothing(descriptor) && descriptor["kind"]!="Atom")
end

function exact_effect_origins(corpus,entries)
    registry,defs=registry_from(corpus.signature,entries)
    source=Dict((r["program_index"],Tuple(r["expression_path"]))=>r for r in corpus.origins)
    rows=Dict{String,Any}[]
    for (i,text) in enumerate(corpus.programs)
        walk_wire(decode_program(text,registry)) do node,path
            row=source[(i-1,Tuple(path))]
            push!(rows,merge(row,Dict("source_kind"=>constructed_origin(node,registry,defs) ? "constructed" : "observed")))
        end
    end
    return rows
end

function describe_learning_context(signature, entries, programs, origins, slots;
        intent, consumer, obligation_refs)
    intent in ("effect","relation","program","symbolic") && valid_id(consumer) &&
        all(valid_id,obligation_refs) && allunique(obligation_refs) || error("Invalid learning intent")
    registry, definitions = registry_from(signature,entries)
    terms = [decode_program(text,registry) for text in programs]
    sorts = String[slot["sort"] for slot in slots]
    for slot in slots
        sort = slot["sort"]
        phase = sort in ("RoleBefore","SceneBefore","MeasureBefore") ? "before" :
            sort in ("RoleAfter","SceneAfter","MeasureAfter") ? "after" : nothing
        isnothing(phase) || slot["time_role"] == phase || error("Typed slot has the wrong observation phase")
    end
    sources = [Dict{String,Any}(source) for source in origins]
    sites = Dict((source["program_index"],Tuple(source["expression_path"]))=>source for source in sources)
    length(sites) == length(sources) || error("Repeated learning origin")
    graphs = Dict{String,Any}[]
    contexts = Dict{String,Any}[]
    for (index,term) in enumerate(terms)
        program_index = index - 1
        events = String[]
        scope = String[]
        first_graph = length(graphs)
        walk_wire(term) do node,path
            row = sites[(program_index,Tuple(path))]
            push!(events,row["event_ref"])
            push!(scope,row["slot_bindings_ref"])
            construct=constructed_origin(node,registry,definitions)
            row["source_kind"] = construct ? "constructed" : "observed"
            if construct
                id = row["occurrence_id"]
                parents = [sites[(program_index,(path...,arg-1))]["occurrence_id"] for arg in eachindex(node["args"])]
                push!(graphs,Dict("id"=>id,"operator"=>node["operator"],"parents"=>parents,
                    "scope"=>row["slot_bindings_ref"]))
            end
        end
        reverse!(@view graphs[first_graph+1:end])
        sort = wire_sort(term,registry;slots=sorts)
        (intent == "symbolic" || intent == "effect" && sort == "Relation" ||
            intent == "relation" && startswith(sort,"rel_") || intent == "program" && startswith(sort,"prog_")) ||
            error("Program return sort disagrees with its frozen intent")
        push!(contexts,Dict("program_index"=>program_index,"sort"=>sort,
            "event_refs"=>unique!(events),"scope_refs"=>unique!(scope)))
    end
    object = Dict("schema_version"=>3,"intent"=>intent,"consumer"=>consumer,
        "obligation_refs"=>collect(obligation_refs),"programs"=>contexts,"constructions"=>graphs)
    return sources,object
end

function stitch_blob(job_dir, manifest, field)
    descriptor = manifest[field * "_file"]
    path = descriptor["path"]
    basename(path) == path && valid_id(path) || error("Unsafe descriptor path")
    file = realpath(joinpath(job_dir, path))
    dirname(file) == realpath(job_dir) || error("Descriptor escaped job directory")
    data = read(file)
    length(data) == descriptor["bytes"] && content_hash(data) == descriptor["sha256"] ||
        error("Frozen job input changed")
    return data
end

stitch_input(job_dir, manifest, field) = parse_json(String(stitch_blob(job_dir, manifest, field)))

function verify_stitch_calls(result, outputs, input_sites, proof_for, sources, definitions)
    positions = Dict{Tuple{Int,Tuple},Any}()
    for (index, program) in enumerate(outputs)
        walk_wire(program) do term, path
            if term["kind"] == "Call" && haskey(definitions, term["operator"])
                positions[(index - 1, Tuple(path))] = term
            end
        end
    end
    used = Set{String}()
    for call in result["calls"]
        index, path = call["program_index"], Tuple(call["call_path"])
        expected = pop!(positions, (index, path))
        name = expected["operator"]
        call["definition_ref"] == name && call["argument_terms"] == expected["args"] ||
            error("Call witness differs from its output site")
        call["proof_ref"] == proof_for[index + 1] || error("Call witness has a different proof")
        expected_sites = get(sources[index + 1], path, Set{Tuple}())
        ids = call["source_occurrences"]
        allunique(ids) && !isempty(expected_sites) &&
            Set(ids) == Set(input_sites[index + 1][position] for position in expected_sites) ||
            error("Call witness differs from the proof-derived occurrences")
        push!(used, name)
    end
    isempty(positions) || error("A selected call has no source witness")
    return used
end

function input_occurrences(original, origins)
    ids = [entry["occurrence_id"] for entry in origins]
    allunique(ids) && all(valid_id, ids) || error("Duplicate or invalid input occurrence")
    sites = [Dict{Tuple,String}() for _ in original]
    for entry in origins
        index = entry["program_index"]
        strict_integer(index) && 0 <= index < length(sites) || error("Invalid origin program index")
        path = Tuple(entry["expression_path"])
        wire_at(original[index + 1], path)
        haskey(sites[index + 1], path) && error("Duplicate source position")
        sites[index + 1][path] = entry["occurrence_id"]
    end
    all(((term, entries),) -> length(entries) == wire_cost(term), zip(original, sites)) ||
        error("Origins do not cover the input syntax")
    return sites
end

function check_stitch_semantics(result, signature, entries, text, origins, slots; temporary=[])
    registry, definitions = registry_from(signature, entries)
    original = [decode_program(item, registry) for item in text]
    input_sorts = [wire_sort(term, registry; slots) for term in original]
    for candidate in temporary
        check_register!(registry, definitions, candidate["temporary_name"], candidate)
    end
    rewritten = [decode_program(item, registry) for item in result["rewritten_programs"]]
    [wire_sort(term, registry; slots) for term in rewritten] == input_sorts || error("Rewritten program sorts differ")
    length(result["proofs"]) == length(original) || error("Proof coverage differs")
    sources = [replay_call_sources(proof, before, after, definitions, registry, slots)
        for (proof, before, after) in zip(result["proofs"], original, rewritten)]
    proof_ids = [proof["proof_id"] for proof in result["proofs"]]
    allunique(proof_ids) || error("Duplicate proof ID")
    used = verify_stitch_calls(result, rewritten, input_occurrences(original, origins),
        proof_ids, sources, definitions)
    return (; original, rewritten, used, registry, definitions)
end

function check_stitch_result(result, manifest, signature, entries, text, origins)
    slots = String[slot["sort"] for slot in manifest["slot_context"]]
    (; original, rewritten, used) = check_stitch_semantics(result, signature, entries, text, origins, slots;
        temporary=result["definitions"])
    if !isempty(result["definitions"])
        last(result["definitions"])["temporary_name"] in used || error("New definition has no selected call")
    end
    input_cost = 1 + sum(wire_cost, original; init=0)
    output_cost = 1 + sum(wire_cost, rewritten; init=0)
    old_cost = sum(x -> wire_cost(x["definition"]["body"]), entries; init=0)
    new_cost = sum(x -> wire_cost(x["body"]), result["definitions"]; init=0)
    total = output_cost + old_cost + new_cost
    cost = result["cost"]
    for (key, expected) in (
        ("pre_rewrite_input", input_cost), ("output_programs", output_cost), ("initial_library", old_cost),
        ("new_definitions", new_cost), ("final_total", total),
        ("ratio_numerator", input_cost + old_cost), ("ratio_denominator", total),
    )
        decimal_cost(cost[key]) == expected || error("Independent cost check failed at " * key)
    end
    return result
end

function read_stitch_rounds(job_dir, output_dir)
    manifest_bytes = read(joinpath(job_dir, "manifest.json"))
    manifest = parse_json(String(copy(manifest_bytes)))
    input_sha = content_hash(manifest_bytes)
    manifest["protocol_version"] == LEARN_PROTOCOL && manifest["codec_version"] == STITCH_CODEC ||
        error("Job version differs")
    signature = stitch_input(job_dir, manifest, "signature")
    entries = stitch_input(job_dir, manifest, "initial_library")
    text = stitch_input(job_dir, manifest, "programs")
    origins = stitch_input(job_dir, manifest, "origins")
    context = stitch_input(job_dir, manifest, "semantic_context")
    expected_origins, expected_context = describe_learning_context(signature,entries,text,origins,
        manifest["slot_context"]; intent=context["intent"], consumer=context["consumer"],
        obligation_refs=context["obligation_refs"])
    origins == expected_origins && context == expected_context || error("Semantic context differs from the frozen derivation")
    policy = stitch_policy(String(stitch_blob(job_dir, manifest, "config")))
    paths = filter(name -> occursin(r"^round-[0-9]{6,}\z", name), readdir(output_dir))
    sort!(paths; by=name -> parse(Int, name[7:end]))
    verified = []
    parent = nothing
    known = []
    previous = nothing
    terminal = false
    checkpoint_digests = String[]
    for (index, name) in enumerate(paths)
        name == "round-" * lpad(index, 6, '0') || error("Missing checkpoint")
        folder = joinpath(output_dir, name)
        realpath(folder) == folder || error("Checkpoint path escaped output")
        checkpoint_bytes = read(joinpath(folder, "manifest.json"))
        checkpoint = parse_json(String(copy(checkpoint_bytes)))
        bytes = read(joinpath(folder, "result.json"))
        length(bytes) == checkpoint["result_bytes"] && content_hash(bytes) == checkpoint["result_sha256"] ||
            error("Checkpoint content differs")
        result = parse_json(String(bytes))
        for object in (checkpoint, result)
            object["round_index"] == index && object["input_sha256"] == input_sha &&
                object["parent_checkpoint_sha256"] == parent || error("Checkpoint order or parent differs")
        end
        result["protocol_version"] == LEARN_PROTOCOL && result["codec_version"] == STITCH_CODEC &&
            result["job_id"] == manifest["job_id"] || error("Result job identity differs")
        all(key -> result[key] === true, ("round_committed", "apply_complete", "match_support_exact",
                "saturation_complete","search_exhausted")) ||
            error("Incomplete result")
        result["input_scope_complete"] === manifest["input_scope_complete"] || error("Input scope differs")
        terminal && error("Result follows a terminal round")
        outcome = result["round_outcome"]
        definitions = result["definitions"]
        added = length(definitions) - length(known)
        if outcome == "definition_accepted"
            added == 1 && last(definitions)["arity"] <= policy["max_arity"] ||
                error("Invalid newly accepted definition")
        elseif outcome == "no_positive_gain"
            added == 0 || error("Terminal round introduced a definition")
            terminal = true
        else
            error("Invalid round outcome")
        end
        definitions[1:length(known)] == known || error("A prior definition changed")
        check_stitch_result(result, manifest, signature, entries, text, origins)
        cost = decimal_cost(result["cost"]["final_total"])
        baseline = isnothing(previous) ? decimal_cost(result["cost"]["ratio_numerator"]) : previous
        (cost < baseline || (terminal && cost == baseline)) || error("Full round cost did not decrease")
        push!(verified, result)
        parent = content_hash(checkpoint_bytes)
        push!(checkpoint_digests, parent)
        previous, known = cost, definitions
    end
    summary_path = joinpath(output_dir, "learning-summary.json")
    summary = isfile(summary_path) ? read_json(summary_path) : nothing
    if !isnothing(summary)
        summary["protocol_version"] == LEARN_PROTOCOL && summary["input_sha256"] == input_sha &&
            summary["effective_policy"] == policy &&
            summary["effective_search_options"] == effective_stitch_options(policy) &&
            all(isnothing, values(summary["effective_limits"])) ||
            error("Learning summary does not match the frozen policy")
        refs = summary["scope_refs"]
        all(refs[key] == manifest[field * "_file"]["sha256"] for (key,field) in
            (("signature","signature"),("programs","programs"),("origins","origins"),
             ("base_library","initial_library"),("equations","rules"),("policy","config"),
             ("semantic_context","semantic_context"))) ||
            error("Learning summary does not match the frozen inputs")
        all(refs[key] == manifest["engine_pin"][key * "_sha256"] for key in ("binary","build")) ||
            error("Learning summary has a different worker identity")
        summary["last_checkpoint"] == (isnothing(parent) ? nothing :
            Dict("round_index"=>length(verified),"sha256"=>parent)) || error("Summary checkpoint differs")
        summary["accepted_definitions"] == length(known) && summary["search_rounds"] >= length(verified) ||
            error("Summary counts differ")
        fixed = summary["termination_reason"] == "verified_compression_fixed_point"
        summary["fixed_point"] === fixed && (!fixed || (terminal && manifest["input_scope_complete"] &&
            summary["search_rounds"] == length(verified) && isnothing(summary["interrupted_phase"]))) ||
            error("Unproved fixed point")
    end
    return (; manifest, signature, verified, input_sha, entries, text, origins, context, summary,
        checkpoint_digests, policy)
end

function effective_stitch_options(policy)
    options = copy(policy["search_options"])
    options["max_arity"] = policy["max_arity"]
    for mode in ("freeze_rule","lower_bound")
        options[mode] = options[mode] != "off"
    end
    if options["allow_useless_vars"]
        for name in ("opt_dominance_reuse","opt_useless_frozen","opt_useless_inline")
            options[name] = false
        end
    end
    return options
end
