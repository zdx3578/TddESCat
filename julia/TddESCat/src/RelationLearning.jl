function selected_relation_corpus(predicate)
    comparisons = predicate.certificate["comparison"]
    # A single intervention may supply recurring typed subexpressions at
    # different source locations. Only the worker determines their net gain.
    (isempty(comparisons) || isempty(predicate.programs)) && return nothing
    signature = deepcopy(predicate.signature)
    registry,_ = registry_from(signature,[])
    slots = [Dict("index"=>i-1,"sort"=>"SceneBefore","time_role"=>"before","role_constraints"=>[])
        for i in eachindex(comparisons)]
    programs = String[]
    evidence = Any[]
    roots = Int[]
    for source in predicate.programs
        push!(roots,length(programs))
        for (i,row) in enumerate(comparisons)
            push!(programs,replace(source,render_term(Slot(0))=>render_term(Slot(i-1))))
            push!(evidence,row)
        end
    end
    origins = Dict{String,Any}[]
    for (index,(text,row)) in enumerate(zip(programs,evidence))
        walk_wire(decode_program(text,registry)) do _,path
            push!(origins,Dict("program_index"=>index-1,"expression_path"=>path,
                "occurrence_id"=>"relation-occ-" * join([index-1;path],"."),
                "event_ref"=>row["event_ref"],"interpretation_ref"=>"observed-guard-v1",
                "slot_bindings_ref"=>row["before_ref"],"support_ref"=>row["before_ref"]))
        end
    end
    return (;signature,slots,programs,origins,comparisons,roots)
end

function current_relation_predicates(knowledge)
    models = Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)))
    return Dict(p.certificate_sha=>p for model in models for term in model.condition.atoms
        for atom in guard_leaves(term) for p in (inner_predicate(atom),) if p isa RelationPredicate)
end

function prepare_relation_learning!(knowledge,config,store,repo_root)
    predicates = current_relation_predicates(knowledge)
    for key in sort!(collect(keys(predicates)))
        haskey(knowledge.relation_publications,key) && continue
        predicate = predicates[key]
        isempty(predicate.macro_refs) || continue
        corpus = selected_relation_corpus(predicate)
        isnothing(corpus) && continue
        settings = read_json(store_path(store,"supervision.json"))
        policy = read(config.learning["policy_file"],String)
        content_hash(policy) == settings["policy_sha256"] || error("Changed learning policy")
        current = read_published_stitch(store_path(store,"publication"))
        base = isnothing(current) ? LibrarySnapshot() : current.snapshot
        isnothing(current) || merge_semantic_signature!(corpus.signature,published_signature(current))
        knowledge.learning_jobs += 1
        job = store_path(store,"learning","job-" * lpad(knowledge.learning_jobs,6,'0'))
        snapshot = "association-" * key
        refs = unique([row["event_ref"] for row in corpus.comparisons])
        atomic_json(joinpath(job,"relation-corpus.json"),Dict("certificate"=>key,
            "events"=>refs,"source_programs"=>corpus.programs,"roots"=>corpus.roots))
        manifest = freeze_stitch_job(joinpath(job,"input"),basename(job),snapshot,base,corpus.signature,
            corpus.programs,corpus.origins,corpus.slots;repo_root,config_text=policy,
            engine_identity=settings["engine_identity"],intent="relation",consumer="relation-predicate",obligation_refs=refs,
            counterexample_store=store)
        return (;job,key,snapshot,corpus,manifest)
    end
    return nothing
end

function activate_relation_publications!(knowledge)
    rewrite(p::MotionPredicate) = p
    rewrite(p::EffectPortPredicate) = EffectPortPredicate(p.port,rewrite(p.predicate))
    rewrite(g::CompetingGuards) = CompetingGuards([MotionPredicate[rewrite(p) for p in terms] for terms in g.alternatives])
    function rewrite(p::RelationPredicate)
        evidence = get(knowledge.relation_publications,p.certificate_sha,nothing)
        isnothing(evidence) && return p
        return RelationPredicate(p.candidates,evidence.programs,evidence.signature,p.certificate,
            p.certificate_sha,evidence.library,evidence.definitions)
    end
    function activate(model)
        g = model.condition
        atoms = MotionPredicate[rewrite(p) for p in g.atoms]
        local_support = Dict{String,Vector{String}}()
        for (before,after) in zip(guard_alternatives(g.atoms),guard_alternatives(atoms))
            extra = get(g.local_support,guard_identity(before),String[])
            isempty(extra) || (local_support[guard_identity(after)] = copy(extra))
        end
        condition = GuardSearch(atoms,g.support,g.excluded,g.unresolved,
            g.complete,g.feasible,g.visited,g.frontier,local_support)
        return ActiveMechanism(model.rule,condition,model.counterexamples,model.unknown,model.meter_scopes)
    end
    map!(activate,knowledge.active,knowledge.active)
    for (key,model) in knowledge.observed_conditions
        knowledge.observed_conditions[key] = activate(model)
    end
end

function collect_relation_learning!(knowledge,store,prepared,status)
    (;key,job,snapshot,manifest,corpus) = prepared
    status["policy_sha256"] == manifest["config_file"]["sha256"] || error("Relation worker policy differs")
    directory = store_path(store,"publication")
    eligible = haskey(current_relation_predicates(knowledge),key)
    id = nothing
    reason = if !eligible
        "source_revised"
    elseif status["code"] != 0
        "worker_incomplete"
    else
        checked = read_stitch_rounds(joinpath(job,"input"),joinpath(job,"output"))
        checked.text == corpus.programs || error("Relation corpus changed since freeze")
        final = isempty(checked.verified) ? nothing : last(checked.verified)
        roots = isnothing(final) ? [] : [c for c in final["calls"] if c["program_index"] in corpus.roots]
        if isempty(roots)
            exhausted = !isnothing(checked.summary) && checked.summary["fixed_point"] &&
                !isnothing(final) && final["round_outcome"]=="no_positive_gain"
            exhausted && (knowledge.relation_publications[key] = nothing)
            exhausted ? "no_reusable_relation_root" : "relation_search_pending"
        else
            function usable(candidate)
                source = get(current_relation_predicates(knowledge),key,nothing)
                isnothing(source) && return false
                corpus.programs==candidate.bundle["source_programs"] || return false
                registry_from(published_signature(candidate),candidate.snapshot.entries)
                return source.certificate_sha==key
            end
            id = publish_stitch!(directory,checked;current_evidence=snapshot,validate_consumer=usable)
            if isnothing(id)
                atomic_json(joinpath(job,"assessment.json"),Dict("result"=>"source_revised",
                    "publication"=>nothing,"status"=>status))
                return nothing
            end
            released = read_published_stitch(directory;publication=id)
            bundle = released.bundle
            calls = [c for c in bundle["calls"] if c["program_index"] in corpus.roots]
            knowledge.relation_publications[key] = (programs=String[bundle["rewritten_programs"][i+1] for i in corpus.roots],
                signature=published_signature(released),library=released.snapshot.entries,
                definitions=unique(String[c["definition_ref"] for c in calls]))
            merge!(knowledge.definition_depths,bundle["definition_depths"])
            activate_relation_publications!(knowledge)
            "published"
        end
    end
    atomic_json(joinpath(job,"assessment.json"),Dict("result"=>reason,"publication"=>id,"status"=>status))
    return id
end

function train_prior_relations!(knowledge,config,store,repo_root)
    while true
        prepared = prepare_relation_learning!(knowledge,config,store,repo_root)
        isnothing(prepared) && return
        status = wait_worker(prepared.job,store_path(store))
        collect_relation_learning!(knowledge,store,prepared,status)
        status["code"] == 0 || return
        haskey(knowledge.relation_publications,prepared.key) || return
    end
end
