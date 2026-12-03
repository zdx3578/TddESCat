function dependency_entries(entries,used)
    required=Set{String}(used)
    pending=collect(required)
    by_id=Dict(e["stable_id"]=>e["definition"]["dependencies"] for e in entries)
    while !isempty(pending)
        id=pop!(pending)
        haskey(by_id,id) || error("Relation input lost a published definition")
        for parent in by_id[id]
            parent in required && continue
            push!(required,parent)
            push!(pending,parent)
        end
    end
    result=filter(entry->entry["stable_id"] in required,entries)
    length(result)==length(required) || error("Relation input lost a published definition")
    return result
end

function rebind_relation_scene(wire,index)
    if wire["kind"]=="Slot" && wire["index"]==0
        return wire_slot(index)
    elseif wire["kind"]=="Call"
        return wire_call(wire["operator"],[rebind_relation_scene(arg,index) for arg in wire["args"]])
    end
    return wire
end

function selected_relation_corpus(predicate)
    comparisons=predicate.certificate["comparison"]
    (isempty(comparisons) || isempty(predicate.programs)) && return nothing
    signature=scoped_prediction_signature(deepcopy(predicate.signature),predicate.library,predicate.programs)
    full_registry,_=registry_from(signature,predicate.library)
    used=Set{String}()
    for text in predicate.programs
        union!(used,definition_dependencies(decode_program(text,full_registry),full_registry))
    end
    entries=dependency_entries(predicate.library,used)
    signature=scoped_prediction_signature(signature,entries,predicate.programs)
    registry,_=registry_from(signature,entries)
    slots=[Dict("index"=>i-1,"sort"=>"SceneBefore","time_role"=>"before","role_constraints"=>[]) for i in eachindex(comparisons)]
    programs,origins,roots=String[],Dict{String,Any}[],Int[]
    for source in predicate.programs
        syntax=decode_program(source,registry)
        push!(roots,length(programs))
        for (i,row) in enumerate(comparisons)
            instance=rebind_relation_scene(syntax,i-1)
            index=length(programs)
            push!(programs,wire_text(instance))
            walk_wire(instance) do _,path
                push!(origins,Dict("program_index"=>index,"expression_path"=>path,
                    "occurrence_id"=>"relation-occ-" * join([index;path],"."),
                    "event_ref"=>row["event_ref"],"interpretation_ref"=>"observed-guard-v1",
                    "slot_bindings_ref"=>row["before_ref"],"support_ref"=>row["before_ref"]))
            end
        end
    end
    return (;signature,slots,programs,origins,comparisons,roots)
end

# Compare the registered body on actual typed source sites. Sharing a return sort
# alone does not put a new vocabulary entry into this interpretation's identity.
function matches_relation_body(pattern,instance,params,registry,bindings)
    if pattern["kind"]=="Param"
        i=pattern["index"]
        wire_sort(instance,registry;slots=["SceneBefore"])==params[i+1] || return false
        return get!(bindings,i,instance)==instance
    elseif pattern["kind"]=="Call"
        return instance["kind"]=="Call" && instance["operator"]==pattern["operator"] &&
            all(matches_relation_body(p,x,params,registry,bindings) for (p,x) in zip(pattern["args"],instance["args"]))
    end
    return pattern==instance
end

function relation_work_library(predicate,signature,base)
    registry,definitions=registry_from(signature,base.entries)
    sites=Dict{String,Vector{Any}}()
    required=Set{String}()
    source_programs=String[]
    for program in predicate.programs
        term=decode_program(program,registry)
        push!(source_programs,wire_text(term))
        union!(required,definition_dependencies(term,registry))
        # Match across existing inlining, while the frozen worker still receives
        # the original calls and verifies fold/unfold steps on their source sites.
        walk_wire(expand_library_term(term,definitions)) do node,_
            sort=wire_sort(node,registry;slots=["SceneBefore"])
            push!(get!(Vector{Any},sites,sort),node)
        end
    end
    for entry in base.entries
        id,def=entry["stable_id"],entry["definition"]
        id in required && continue
        candidates=get(sites,def["result_sort"],nothing)
        isnothing(candidates) && continue
        pattern=expand_library_term(def["body"],definitions)
        any(x->matches_relation_body(pattern,x,def["parameter_sorts"],registry,Dict{Int,Any}()),candidates) &&
            push!(required,id)
    end
    entries=dependency_entries(base.entries,required)
    ids=sort!([e["stable_id"] for e in entries])
    work="relation-work-"*semantic_hash([predicate.certificate_sha,source_programs,ids])
    return (;work,library=LibrarySnapshot(base.version,entries),ids,sites)
end

function current_relation_predicates(knowledge)
    models = Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)))
    return Dict(p.certificate_sha=>p for model in models for term in model.condition.atoms
        for atom in guard_leaves(term) for p in (inner_predicate(atom),) if p isa RelationPredicate)
end

function relation_learning_state(knowledge,key)
    value=get(knowledge.relation_publications,key,nothing)
    if !isnothing(value) && hasproperty(value,:attempts)
        return value
    end
    # Old checkpoints stored either an active publication or an unversioned no-gain result.
    return (;active=value,attempts=Dict{String,NamedTuple}(),checked=nothing)
end

function published_relation_predicate(predicate,active)
    isnothing(active) && return predicate
    return RelationPredicate(predicate.candidates,active.programs,active.signature,predicate.certificate,
        predicate.certificate_sha,active.library,active.definitions)
end

const RELATION_DEFINITION_INTERFACE=("relation-definition","before")

function register_relation_interest!(knowledge,key,search)
    watches=[(kind=:interest,space=RELATION_DEFINITION_INTERFACE,pattern=(sort,)) for sort in sort!(collect(keys(search.sites)))]
    return register_consumer!(knowledge.dependencies,"relation-work/"*key,(kind=:relation_learning,key);
        reads=search.ids,watches)
end

function stage_relation_reinterpretations!(knowledge,directory,added)
    isempty(added) && return
    isempty(get(knowledge.dependencies.watches,(:interest,RELATION_DEFINITION_INTERFACE,:all),())) && return
    library=current_learning_library(directory)
    entries=library.snapshot.entries
    registry,defs=registry_from(library.signature,entries)
    updates=[(;kind=:interest,space=RELATION_DEFINITION_INTERFACE,values=(e["definition"]["result_sort"],),
        id=e["stable_id"]) for e in entries if e["stable_id"] in added]
    for hit in affected_by(knowledge.dependencies;updates)
        key=hit.origin.key
        state=relation_learning_state(knowledge,key)
        isnothing(state.checked) && continue
        matched=String[]
        for change in hit.causes
            definition=defs[change.id]
            pattern=expand_library_term(definition["body"],defs)
            sites=state.checked.sites[only(change.values)]
            any(t->matches_relation_body(pattern,t,definition["parameter_sorts"],registry,Dict{Int,Any}()),sites) &&
                push!(matched,change.id)
        end
        isempty(matched) && continue
        duty=sort!(unique([get(state,:pending_definitions,String[]);matched]))
        knowledge.relation_publications[key]=merge(state,(pending_definitions=duty,))
    end
end

function prepare_relation_learning!(knowledge,config,store,repo_root)
    predicates=current_relation_predicates(knowledge)
    for key in keys(knowledge.relation_publications)
        haskey(predicates,key) && continue
        forget_consumer!(knowledge.dependencies,"relation-work/"*key)
        state=relation_learning_state(knowledge,key)
        hasproperty(state,:pending_definitions) && (knowledge.relation_publications[key]=merge(state,(pending_definitions=String[],checked=nothing)))
    end
    isempty(predicates) && return nothing
    directory=store_path(store,"publication")
    pointer=learning_head(directory)
    head=(get(pointer,"publication",nothing),get(pointer,"construction",nothing))
    current=nothing
    for key in sort!(collect(keys(predicates)))
        state=relation_learning_state(knowledge,key)
        predicate=published_relation_predicate(predicates[key],state.active)
        last=state.checked
        !isnothing(last) && (isnothing(library_transaction(directory)) ? last.head==head :
            isempty(get(state,:pending_definitions,()))) && last.programs==predicate.programs &&
            haskey(state.attempts,last.work) && continue
        corpus=selected_relation_corpus(predicate)
        isnothing(corpus) && continue
        isnothing(current) && (current=current_learning_library(directory;head=pointer))
        isnothing(current.signature) || merge_semantic_signature!(corpus.signature,current.signature)
        search=relation_work_library(predicate,corpus.signature,current.snapshot)
        corpus=merge(corpus,(;signature=scoped_prediction_signature(corpus.signature,search.library.entries,corpus.programs)))
        register_relation_interest!(knowledge,key,search)
        checked=(;head,programs=copy(predicate.programs),work=search.work,search.sites)
        knowledge.relation_publications[key]=merge(state,(;checked,pending_definitions=String[]))
        haskey(state.attempts,search.work) && continue
        settings=read_json(store_path(store,"supervision.json"))
        policy=read(config.learning["policy_file"],String)
        content_hash(policy)==settings["policy_sha256"] || error("Changed learning policy")
        knowledge.learning_jobs+=1
        job=store_path(store,"learning","job-"*lpad(knowledge.learning_jobs,6,'0'))
        snapshot=search.work
        refs=unique([row["event_ref"] for row in corpus.comparisons])
        atomic_json(joinpath(job,"relation-corpus.json"),Dict("certificate"=>key,"interpretation"=>snapshot,
            "events"=>refs,"source_programs"=>corpus.programs,"roots"=>corpus.roots,"definition_reads"=>search.ids))
        manifest=freeze_stitch_job(joinpath(job,"input"),basename(job),snapshot,search.library,corpus.signature,
            corpus.programs,corpus.origins,corpus.slots;repo_root,config_text=policy,
            engine_identity=settings["engine_identity"],intent="relation",consumer="relation-predicate",obligation_refs=refs,
            counterexample_store=store)
        return (;job,key,snapshot,corpus,manifest,source_programs=copy(predicate.programs))
    end
    return nothing
end

function activate_relation_publications!(knowledge)
    rewrite(p::MotionPredicate) = p
    rewrite(p::EffectPortPredicate) = EffectPortPredicate(p.port,rewrite(p.predicate))
    rewrite(g::CompetingGuards) = CompetingGuards([MotionPredicate[rewrite(p) for p in terms] for terms in g.alternatives])
    function rewrite(p::RelationPredicate)
        state=relation_learning_state(knowledge,p.certificate_sha)
        return published_relation_predicate(p,state.active)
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
    state=relation_learning_state(knowledge,key)
    original=get(current_relation_predicates(knowledge),key,nothing)
    active=isnothing(original) ? nothing : published_relation_predicate(original,state.active)
    eligible=!isnothing(active) && get(prepared,:source_programs,active.programs)==active.programs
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
        root_changed=!isnothing(final) && any(i->final["rewritten_programs"][i+1]!=corpus.programs[i+1],corpus.roots)
        if isempty(roots) || !root_changed
            exhausted = !isnothing(checked.summary) && checked.summary["fixed_point"] &&
                !isnothing(final) && final["round_outcome"]=="no_positive_gain"
            if exhausted
                state.attempts[snapshot]=(;result="no_reusable_relation_root",job=basename(job))
                knowledge.relation_publications[key]=state
            end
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
            evidence = (programs=String[bundle["rewritten_programs"][i+1] for i in corpus.roots],
                signature=published_signature(released),library=released.snapshot.entries,
                definitions=unique(String[c["definition_ref"] for c in calls]))
            state.attempts[snapshot]=(;result="published",job=basename(job),publication=id)
            # The final worker round can prove exhaustion after its own rewrites.
            # Concurrent definitions outside this frozen job still get their own interpretation.
            if !isnothing(checked.summary) && checked.summary["fixed_point"]
                successor=published_relation_predicate(original,evidence)
                used=Set(e["stable_id"] for e in checked.entries)
                union!(used,bundle["new_definition_ids"])
                own=filter(e->e["stable_id"] in used,released.snapshot.entries)
                after=relation_work_library(successor,evidence.signature,LibrarySnapshot(released.snapshot.version,own))
                get!(state.attempts,after.work,(;result="published_fixed_point",job=basename(job),publication=id))
            end
            knowledge.relation_publications[key]=merge(state,(active=evidence,checked=nothing))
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
        state=relation_learning_state(knowledge,prepared.key)
        haskey(state.attempts,prepared.snapshot) || return
    end
end
