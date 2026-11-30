struct LearnedProgram
    publication::String
    definition::String
    depth::Int
    sources::Vector{String}
    steps::Vector{Dict{String,Any}}
    shared::Vector
    available_after::Union{Nothing,String}
end

function recorded_effect_relation(effect)
    haskey(effect,"output_relation") && return effect["output_relation"]
    family = Symbol(effect["family"])
    family == :measurement && return nothing
    context = effect["context"]
    prototype = if family == :count
        context isa NamedTuple ? context.prototype : context["prototype"]
    else
        shape_template(effect["before"])
    end
    values = family == :selection ? Tuple(relative_click(effect["values"],effect["after"])) : effect["values"]
    return effect_relation(family,prototype,values)
end

function witnessed_program_contract(program)
    later = Set{Pixel}()
    produced = String[]
    for step in Iterators.reverse(program.steps)
        for effect in step["effects"]
            relation = recorded_effect_relation(effect)
            isnothing(relation) && continue
            # Later writes can invalidate an earlier relation on the same
            # role. Count witnesses are asserted only at the final step.
            effect["family"] == "count" && step !== last(program.steps) && continue
            isdisjoint(later,Tuple.(effect["changed"])) && push!(produced,relation)
        end
        for effect in step["effects"]
            union!(later,Tuple.(effect["changed"]))
        end
    end
    first_step = first(program.steps)
    return (before=first_step["before_ref"],action=first_step["action"]["id"],
        preconditions=[(family=effect["family"],basis=effect["before"]) for effect in first_step["effects"]],
        postconditions=sort!(unique!(produced)),shared=program.shared,source_events=program.sources)
end

function programs_for_relations(knowledge,needs)
    isempty(needs) && return knowledge.programs
    keys = unique([rel for need in needs for rel in need.relations])
    matches = unique([program for relation in keys for program in get(knowledge.program_producers,relation,Any[])])
    sort!(matches;by=program->(-length(program.steps),program.definition))
    return union(matches,knowledge.programs)
end

mutable struct ProgramCursor
    program::LearnedProgram
    next_step::Int
    outputs::Vector
    receipts::Dict{String,NamedTuple}
    repair::Union{Nothing,NamedTuple}
    binding_gap::Union{Nothing,NamedTuple}
end

ProgramCursor(program,next_step,outputs) = ProgramCursor(program,next_step,outputs,Dict{String,NamedTuple}(),nothing,nothing)

program_choice(item) = get(item,:program_choice,item.chosen)
program_fragments(item) = program_choice(item).fragments[get(item,:program_ports,eachindex(program_choice(item).fragments))]
program_query(item,part) = hasproperty(item,:program_probe) ? "program-" * item.program_probe * "-" * scope_key(part) : scope_key(part)

function program_relation_contract(program,forecast)
    first_item = first(forecast.path).item
    inputs = first_item.chosen
    outputs = program_fragments(last(forecast.path).item)
    regression = get(forecast,:regression,nothing)
    return (definition=program.definition,publication=program.publication,
        preconditions=predicate_record.(inputs.model.condition.atoms),
        postconditions=Dict(scope_key(f)=>f.expected for f in outputs),port_bindings=program_input.(program_fragments(first_item)),
        scope=[step.item.projection_contract.version for step in forecast.path],
        shared=program.shared,goal_effect=isnothing(regression) ? nothing : regression.established,
        source_events=copy(program.sources),available_after=program.available_after)
end

function merge_semantic_signature!(signature, previous)
    for (key, identity) in (("sorts","id"),("operators","symbol"))
        existing = Dict(entry[identity]=>entry for entry in signature[key])
        for entry in previous[key]
            id = entry[identity]
            if haskey(existing,id)
                canonical_bytes(existing[id]) == canonical_bytes(entry) ||
                    error("Incompatible semantic signature extension at " * id)
            else
                push!(signature[key],entry)
                existing[id] = entry
            end
        end
    end
    return signature
end

function decode_program_steps(term, registry)
    term["kind"] == "Call" || error("Invalid program body")
    descriptor = registry[term["operator"]]["descriptor"]
    if descriptor["kind"] == "Seq"
        left,right = decode_program_steps.(term["args"],Ref(registry))
        return (steps=[left.steps;right.steps],
            shared=[left.shared;[descriptor["layout"]["shared"]];right.shared])
    elseif descriptor["kind"] == "Step"
        layout = descriptor["layout"]
        if get(layout,"encoding",nothing) == "bound-effects-v1"
            action = first(term["args"])
            action["kind"] == "Const" && action["sort"] == "Integer" || error("Invalid bound Step action")
            return (steps=[(;action=action["value"],effects=term["args"][2:end],layout)],shared=Any[])
        end
        action,pre,effect,post = term["args"]
        action["kind"] == "Const" && action["sort"] == "Integer" || error("Invalid Step action")
        all(registry[node["operator"]]["descriptor"]["kind"] == "Atom" && node["args"][1]["kind"] == "Slot" &&
            registry[node["operator"]]["descriptor"]["layout"]["phase"] == phase
            for (node,phase) in ((pre,"before"),(post,"after"))) || error("Step relative phases differ")
        return (steps=[(;action=action["value"],effects=flatten_effect_terms(effect),layout)],shared=Any[])
    end
    error("Unsupported program operator")
end

function verify_program_interval(expanded, registry, scope, first_step, last_step)
    interval = first_step:last_step
    shared = scope["shared"][first_step:last_step-1]
    canonical_bytes(expanded.shared) == canonical_bytes(shared) ||
        error("Program expansion changed trace sharing")
    for (step,record,slots) in zip(expanded.steps,scope["steps"][interval],scope["role_slots"][interval])
        raw = record["effects"]
        if get(step.layout,"encoding",nothing) == "bound-effects-v1"
            contracts = [step_effect_contract(Symbol(row["family"]),row["values"],row["after"]) for row in raw]
            families = [row["family"] for row in raw]
            steps = [wire_const(arg.sort,arg.value) for part in contracts for arg in part.args]
            step.action == record["action"]["id"] &&
                step.layout["effects"] == [item.descriptor for item in contracts] &&
                step.layout["input_ports"] == step.layout["output_ports"] == families &&
                step.effects == steps || error("Bound Step changed its typed public effect")
            continue
        end
        step.action == record["action"]["id"] && length(step.effects) == length(raw) ||
            error("Program expansion changed public action or effect count")
        for (child,data,pair) in zip(step.effects,raw,slots)
            family = Symbol(data["family"])
            expected = if family == :selection
                binding = relative_click(data["values"],data["after"])
                name = child["operator"]
                step.layout["click_binding"] == "target-support-grid" &&
                    registry[name]["descriptor"] == click_descriptor(binding) ||
                    error("Click target frame changed after publication")
                wire_call(name,[wire_slot.(collect(pair));wire_const.("Integer",collect(binding.offset))])
            else
                effect = LocalEffect(family,MotionShape(),MotionShape(),collect(Int,data["values"]),Pixel[],(;))
                decode_model_term(effect,pair...)
            end
            child == expected || error("Program effect changed after publication")
        end
    end
    return shared
end

function read_program_macros(published, corpus; available_after=nothing)
    bundle = published.bundle
    bundle["source_programs"] == corpus.programs || error("Program source changed after learning")
    registry,definitions = registry_from(bundle["signature"],published.snapshot.entries)
    selected = LearnedProgram[]
    for (i,(text,scope)) in enumerate(zip(bundle["rewritten_programs"],corpus.scopes))
        cases = Dict(Tuple(call["call_path"])=>call for call in bundle["calls"]
            if call["program_index"] == i-1)
        function visit(node, path, lo)
            node["kind"] == "Call" || error("Invalid program partition")
            id = node["operator"]
            if haskey(definitions,id)
                startswith(definitions[id]["result_sort"],"prog_") || error("Unexpected program sort")
                witness = cases[path]
                witness["definition_ref"] == id || error("Program call lacks a search witness")
                expanded = decode_program_steps(expand_library_term(node,definitions),registry)
                hi = lo + length(expanded.steps) - 1
                hi <= length(scope["steps"]) || error("Program escaped its source interval")
                shared = verify_program_interval(expanded,registry,scope,lo,hi)
                if lo < hi
                    push!(selected,LearnedProgram(published.publication,id,bundle["definition_depths"][id],
                        collect(String,scope["events"][lo:hi]),scope["steps"][lo:hi],shared,available_after))
                end
                return hi+1
            end
            kind = registry[id]["descriptor"]["kind"]
            kind == "Step" && return lo+1
            kind == "Seq" || error("Unknown program partition")
            boundary = visit(node["args"][1],(path...,0),lo)
            return visit(node["args"][2],(path...,1),boundary)
        end
        visit(decode_program(text,registry),(),1) == length(scope["steps"])+1 ||
            error("A rewritten program changed the source interval")
    end
    return selected
end

function record_program_assessment(job,assessment)
    atomic_json(joinpath(job,"assessment.json"),assessment)
    return merge(assessment,Dict("job"=>basename(job)))
end

function program_corpus_key(corpus)
    return semantic_hash(parse_json(JSON.json([corpus.programs,corpus.slots,corpus.scopes])))
end

function program_cohorts(complete)
    cohorts = Dict{String,Vector{Tuple{Int,Int,Int}}}()
    for (index,scope) in enumerate(complete.scopes)
        contracts = program_step_key.(scope["steps"])
        for start in eachindex(contracts), stop in start+1:length(contracts)
            key = semantic_hash([contracts[start:stop],scope["shared"][start:stop-1]])
            members = get!(Vector{Tuple{Int,Int,Int}},cohorts,key)
            if isempty(members) || last(members)[1] != index || last(members)[3] < start
                push!(members,(index,start,stop))
            end
        end
    end
    eligible = filter(row->length(last(row)) > 1,collect(cohorts))
    sort!(eligible;by=row->begin
        _,lo,hi = first(last(row))
        (hi-lo,-length(last(row)),first(row))
    end)
    return eligible
end

function next_program_corpus(complete,events,observations,submitted,learned)
    any(step->any(effect->effect["family"] == "measurement",step["effects"]),
        Iterators.flatten(scope["steps"] for scope in complete.scopes)) || return complete
    by_ref = Dict(item.event["event_id"]=>item for item in events)
    for (key,members) in program_cohorts(complete)
        key in learned && continue
        episodes = []
        for (index,lo,hi) in members
            rows = complete.scopes[index]["steps"][lo:hi]
            push!(episodes,[by_ref[first(rows)["before_ref"]];[by_ref[row["event_ref"]] for row in rows]])
        end
        corpus = compile_sequence_corpus(episodes;observations)
        isempty(corpus.programs) && continue
        program_corpus_key(corpus) in submitted && continue
        return merge(corpus,(cohort=key,))
    end
    return nothing
end

function program_cohort_ledger(store,corpus)
    attempts = Dict{String,Vector{Dict{String,Any}}}()
    for job in learning_jobs(store)
        input = joinpath(job,"program-submission.json")
        isfile(input) || continue
        submission = read_json(input)
        result = joinpath(job,"assessment.json")
        assessment = isfile(result) ? read_json(result) : Dict()
        key = get(submission,"cohort",get(assessment,"cohort",nothing))
        isnothing(key) && continue
        push!(get!(Vector{Dict{String,Any}},attempts,key),Dict(
            "job"=>basename(job),"snapshot"=>submission["snapshot"],
            "source_events"=>submission["evidence"],
            "search_complete"=>get(assessment,"search_complete",false),
            "publication"=>get(assessment,"publication",nothing),
            "result"=>get(assessment,"result","submitted"),
            "termination"=>get(get(assessment,"status",Dict()),"termination_reason",
                get(assessment,"termination_reason",nothing))))
    end
    rows = []
    for (id,intervals) in program_cohorts(corpus)
        members = [corpus.scopes[scope]["events"][lo:hi] for (scope,lo,hi) in intervals]
        jobs = get(attempts,id,[])
        seen = Set(ref for job in jobs for ref in job["source_events"])
        status = isempty(jobs) ? "unsubmitted" :
            last(jobs)["search_complete"] ? "search_complete" : "search_incomplete"
        push!(rows,Dict("id"=>id,"steps"=>length(first(members)),"members"=>members,
            "status"=>status,"new_members"=>[refs for refs in members if !issubset(refs,seen)],
            "attempts"=>jobs))
    end
    return Dict("groups"=>rows,"unsubmitted"=>count(row->row["status"] == "unsubmitted",rows),
        "search_incomplete"=>count(row->row["status"] == "search_incomplete",rows),
        "search_complete"=>count(row->row["status"] == "search_complete",rows))
end

function prepare_program_learning!(knowledge,config,store,repo_root,corpus;retry_of=nothing)
    isempty(corpus.programs) && return nothing
    settings = read_json(store_path(store,"supervision.json"))
    config_text = read(config.learning["policy_file"],String)
    content_hash(config_text) == settings["policy_sha256"] || error("Session policy changed since launch")
    current = read_published_stitch(store_path(store,"publication"))
    base = isnothing(current) ? LibrarySnapshot() : current.snapshot
    isnothing(current) || merge_semantic_signature!(corpus.signature,published_signature(current))
    library = scoped_search_library(base,corpus.signature,corpus.programs,corpus.slots)
    refs = sort!(unique!([ref for scope in corpus.scopes for ref in scope["events"]]))
    key = program_corpus_key(corpus)
    snapshot = "sequence-" * key
    knowledge.learning_jobs += 1
    job = store_path(store,"learning","job-" * lpad(knowledge.learning_jobs,6,'0'))
    atomic_json(joinpath(job,"sequence-corpus.json"),corpus)
    manifest = freeze_stitch_job(joinpath(job,"input"),basename(job),snapshot,library,corpus.signature,
        corpus.programs,corpus.origins,corpus.slots;repo_root,config_text,
        engine_identity=settings["engine_identity"],input_scope_complete=isempty(corpus.obligations),
        intent="program",consumer="program-semantics",obligation_refs=refs)
    atomic_json(joinpath(job,"program-submission.json"),Dict(
        "snapshot"=>snapshot,"key"=>key,"retry_of"=>retry_of,"evidence"=>refs,
        "cohort"=>get(corpus,:cohort,nothing)))
    return (;job,manifest,snapshot,corpus,key)
end

function collect_program_learning!(knowledge,store,prepared,status; available_after=nothing)
    (;job,manifest,snapshot,corpus,key) = prepared
    status["policy_sha256"] == manifest["config_file"]["sha256"] &&
        status["binary_sha256"] == manifest["engine_pin"]["binary_sha256"] ||
        error("Program worker policy or binary differs")
    output = joinpath(job,"output")
    checked = isdir(output) ? read_stitch_rounds(joinpath(job,"input"),output) : nothing
    complete = !isnothing(checked) && !isempty(checked.verified) && status["code"] in (0,10) &&
        last(checked.verified)["round_outcome"] == "no_positive_gain"
    assessment = Dict{String,Any}("status"=>status,"key"=>key,"search_complete"=>complete,
        "termination_reason"=>isnothing(checked) || isnothing(checked.summary) ? "worker_incomplete" :
            checked.summary["termination_reason"])
    hasproperty(corpus,:cohort) && (assessment["cohort"] = corpus.cohort)
    if isnothing(checked) || isempty(checked.verified)
        return record_program_assessment(job,merge(assessment,Dict("result"=>"worker_incomplete")))
    end
    checked.manifest["evidence_snapshot_id"] == snapshot && checked.text == corpus.programs &&
        canonical_bytes(checked.signature) == canonical_bytes(corpus.signature) ||
        error("The program search input does not agree with its submitted corpus")
    atomic_json(joinpath(job,"program-verification.json"),Dict(
        "snapshot"=>snapshot,"input_sha256"=>checked.input_sha,
        "verified_rounds"=>length(checked.verified),"search_complete"=>complete))
    if isempty(last(checked.verified)["calls"])
        return record_program_assessment(job,merge(assessment,Dict("result"=>"no_proved_program")))
    end
    directory = store_path(store,"publication")
    activation = joinpath(job,"program-publication.json")
    old = isfile(activation) ? read_json(activation) : nothing
    head = read_published_stitch(directory)
    staged = Ref{Any}(nothing)
    id = if !isnothing(old)
        old["input_sha256"] == checked.input_sha || error("The program activation has a different input")
        available_after = old["available_after"]
        old["publication"]
    elseif !isnothing(head) && head.bundle["input_sha256"] == checked.input_sha
        head.publication
    else
        publish_stitch!(directory,checked;current_evidence=snapshot,
            validate_consumer=released->begin
                programs = read_program_macros(released,corpus;available_after)
                contracts = [(definition=program.definition,contract=witnessed_program_contract(program))
                    for program in programs]
                staged[] = (;released,programs,contracts)
                !isempty(programs)
            end)
    end
    isnothing(id) && return record_program_assessment(job,merge(assessment,Dict("result"=>"no_proved_program")))
    released = isnothing(staged[]) ? read_published_stitch(directory;publication=id) : staged[].released
    released.bundle["input_sha256"] == checked.input_sha || error("The published program has a different input")
    programs = isnothing(staged[]) ? read_program_macros(released,corpus;available_after) : staged[].programs
    contracts = isnothing(staged[]) ? [(definition=program.definition,contract=witnessed_program_contract(program))
        for program in programs] : staged[].contracts
    atomic_json(activation,Dict("publication"=>id,"available_after"=>available_after,
        "snapshot"=>snapshot,"input_sha256"=>checked.input_sha,"relation_contracts"=>contracts))
    for (program,row) in zip(programs,contracts)
        any(p->p.definition == program.definition && p.sources == program.sources,knowledge.programs) && continue
        push!(knowledge.programs,program)
        for relation in row.contract.postconditions
            push!(get!(Vector{Any},knowledge.program_producers,relation),program)
        end
    end
    merge!(knowledge.definition_depths,released.bundle["definition_depths"])
    sort!(knowledge.programs;by=p->(-length(p.steps),p.definition))
    return record_program_assessment(job,merge(assessment,Dict("result"=>"published","publication"=>id,
        "available_after"=>available_after,"programs"=>unique([program.definition for program in programs]))))
end

function program_jobs_by_snapshot(store)
    jobs = Dict{String,String}()
    for job in learning_jobs(store)
        path = joinpath(job,"sequence-corpus.json")
        isfile(path) || continue
        corpus = read_json(path)
        parsed = (;programs=corpus["programs"],slots=corpus["slots"],scopes=corpus["scopes"])
        jobs[program_corpus_key(parsed)] = job
    end
    return jobs
end

function program_job_complete(job)
    file = joinpath(job,"assessment.json")
    return isfile(file) && get(read_json(file),"search_complete",false)
end

function pending_program_jobs(store)
    return sort!([basename(job) for job in values(program_jobs_by_snapshot(store))
        if !program_job_complete(job)])
end

function recover_program_jobs!(knowledge,config,store,repo_root,records,available_after;published_only=false)
    for (key,job) in sort!(collect(program_jobs_by_snapshot(store));by=last)
        program_job_complete(job) && continue
        published_only && !isfile(joinpath(job,"program-publication.json")) && continue
        raw = read_json(joinpath(job,"sequence-corpus.json"))
        corpus = (;(Symbol(field)=>value for (field,value) in raw)...)
        for scope in corpus.scopes, step in scope["steps"]
            before = records[step["before_ref"]]
            after = records[step["event_ref"]]
            interpreted = sequence_evidence(before,after,knowledge.observations[step["event_ref"]])
            canonical_bytes(parse_json(JSON.json(interpreted))) == canonical_bytes(step) ||
                error("Recovered sequence differs from the confirmed raw receipts")
        end
        manifest_file = joinpath(job,"input","manifest.json")
        assessment_file = joinpath(job,"assessment.json")
        if isfile(manifest_file) && !isfile(assessment_file)
            manifest = read_json(manifest_file)
            snapshot = manifest["evidence_snapshot_id"]
            assessment = collect_program_learning!(knowledge,store,(;job,manifest,snapshot,corpus,key),
                wait_worker(job,store_path(store));available_after)
            assessment["search_complete"] && continue
        end
        published_only && continue
        prepared = prepare_program_learning!(knowledge,config,store,repo_root,corpus;retry_of=basename(job))
        isnothing(prepared) && continue
        collect_program_learning!(knowledge,store,prepared,wait_worker(prepared.job,store_path(store));available_after)
    end
end

function train_program_corpus!(knowledge,config,store,repo_root,corpus; available_after=nothing)
    prepared = prepare_program_learning!(knowledge,config,store,repo_root,corpus)
    isnothing(prepared) && return nothing
    status = wait_worker(prepared.job,store_path(store))
    return collect_program_learning!(knowledge,store,prepared,status;available_after)
end

function train_prior_programs!(knowledge,config,store,repo_root)
    directory = get(config.learning,"prior_evidence",nothing)
    isnothing(directory) && return
    episodes = [recover_run(RunStore(path);read_only=true) for path in readdir(directory;join=true)
        if isdir(joinpath(path,"commands"))]
    groups = Dict{Int,Vector{Any}}()
    for episode in episodes
        steps = count(item->item.observation.action["id"] != 0,episode)
        steps >= 2 && push!(get!(Vector{Any},groups,steps),episode)
    end
    for size in sort!(collect(keys(groups)))
        train_program_corpus!(knowledge,config,store,repo_root,
            compile_sequence_corpus(groups[size];observations=knowledge.observations))
    end
    return nothing
end

function program_click_actions(knowledge,cursor,groups,available)
    actions = Dict{String,Int}[]
    6 in available || return actions
    steps = isnothing(cursor) ? [first(program.steps) for program in knowledge.programs] :
        [cursor.program.steps[cursor.next_step]]
    for step in steps
        step["action"]["id"] == 6 || continue
        selected = only(effect for effect in step["effects"] if effect["family"] == "selection")
        binding = relative_click(selected["values"],selected["after"])
        template = geometry(selected["after"])
        for shape in groups
            geometry(shape) == template || continue
            scaled = binding.offset .* support_grid(shape).unit
            all(d->mod(d,binding.denominator)==0,scaled) || continue
            x,y = anchor(shape) .+ div.(scaled,binding.denominator)
            (x,y) in effect_points(shape) || continue
            push!(actions,Dict("id"=>6,"x"=>x,"y"=>y))
        end
    end
    return unique!(actions)
end

function program_step_key(action, effects::Vector{EffectModel})
    return semantic_hash([action["id"],
        [[string(effect.family),effect.family == :selection ? Int[] : effect.values] for effect in effects]])
end

function program_step_key(step)
    return semantic_hash([step["action"]["id"],
        [[effect["family"],effect["family"] == "selection" ? Int[] : effect["values"]]
        for effect in step["effects"]]])
end

function program_input(fragment)
    fragment.family == :measurement && return (instance=fragment.instance,value=fragment.basis)
    fragment.family == :count && return (instance=fragment.instance,count=fragment.basis,support=fragment.token_support)
    return fragment.basis
end

function observed_port(effect,after)
    if effect.family == :measurement
        return (instance=effect.context.instance,value=after ? effect.context.after_value : effect.context.before_value)
    elseif effect.family == :count
        return (instance=count_domain_ref(get(effect.context,:domain,CountDomain()),effect.context.prototype),
            count=after ? effect.context.after_count : effect.context.before_count,
            support=after ? effect.after : effect.before)
    end
    return after || effect.family == :selection ? effect.after : effect.before
end

# Bind the witnessed slice against live ports jointly. A remote output is
# irrelevant unless the program reads it. Ambiguous local bindings stay open.
function program_port_maps(cursor,item)
    raw = cursor.program.steps[cursor.next_step]["effects"]
    choice = program_choice(item)
    domains = map(raw) do required
        findall(eachindex(choice.fragments)) do i
            model,part = choice.model.rule.effects[i],choice.fragments[i]
            string(model.family) == required["family"] || return false
            if model.family == :selection
                xy = (item.action["x"],item.action["y"])
                return geometry(part.basis) == geometry(required["after"]) &&
                    relative_click(xy,part.basis) == relative_click(required["values"],required["after"])
            end
            model.values == required["values"] || return false
            model.family == :count && haskey(required,"count_domain") &&
                required["count_domain"] != part.instance && return false
            if haskey(required,"output_relation")
                relation = program_effect_relation(model.family,isnothing(model.measurement) ? model.template :
                    meter_pattern(model.measurement),model.values,model.count_domain)
                required["output_relation"] == relation || return false
            end
            return true
        end
    end
    answers = Vector{Int}[]
    function extend!(mapping)
        length(answers) >= 2 && return
        if length(mapping) == length(domains)
            inputs = program_input.(choice.fragments[mapping])
            if cursor.next_step == 1 ||
                    program_interfaces_match(cursor.program.shared[cursor.next_step-1],cursor.outputs,inputs)
                push!(answers,copy(mapping))
            end
            return
        end
        for port in domains[length(mapping)+1]
            port in mapping && continue
            push!(mapping,port)
            extend!(mapping)
            pop!(mapping)
            length(answers) >= 2 && break
        end
    end
    extend!(Int[])
    return answers
end

function current_program_step(cursor, decision)
    isnothing(cursor.binding_gap) || return nothing
    cursor.next_step <= length(cursor.program.steps) || return nothing
    action = cursor.program.steps[cursor.next_step]["action"]["id"]
    selected = nothing
    for item in decision.ranked
        item.action["id"] == action && !isnothing(item.chosen) || continue
        mappings = program_port_maps(cursor,item)
        isempty(mappings) && continue
        length(mappings) == 1 && isnothing(selected) || return nothing
        selected = merge(item,(reason="revalidated_learned_program",program_ports=only(mappings)))
    end
    return selected
end

"""Test a published composition's bound interface when its local mechanism
cannot promise that output in this context. Only a witnessed previous role
can issue this test. The mechanism's own guard and control eligibility
remain separate from the composition's experimental prediction."""
function program_interface_probe(cursor,decision,knowledge)
    isnothing(cursor.binding_gap) || return nothing
    cursor.next_step > 1 && !isempty(cursor.outputs) || return nothing
    step = cursor.program.steps[cursor.next_step]
    isempty(cursor.program.shared[cursor.next_step-1]) && return nothing
    published = Dict(m.rule.id=>m for m in knowledge.active if m.rule.action_id == step["action"]["id"])
    selected = nothing
    identity = nothing
    probe = semantic_hash([cursor.program.definition,cursor.next_step])
    for row in decision.ranked
        row.action["id"] == step["action"]["id"] || continue
        for forecast in get(row,:forecasts,())
            get(forecast,:qualification,nothing) in ("published_joint_effects","learned_condition_unknown") || continue
            raw = forecast.choice
            active = get(published,raw.model.id,nothing)
            isnothing(active) && continue
            any(isnothing,raw.fragments) && continue
            choice = (model=active,fragments=raw.fragments)
            candidate = merge(row,(program_choice=choice,program_probe=probe,reason="test_program_interface"))
            maps = program_port_maps(cursor,candidate)
            isempty(maps) && continue
            length(maps) == 1 || return nothing
            ports = only(maps)
            all(i->!isnothing(raw.fragments[i].expected),ports) || continue
            binding = (row.action,[(scope_key(raw.fragments[i]),program_input(raw.fragments[i]),raw.fragments[i].expected) for i in ports])
            isnothing(identity) || binding == identity || return nothing
            if isnothing(selected)
                selected,identity = merge(candidate,(program_ports=ports,)),binding
            end
        end
    end
    return selected
end

"""Offer a discriminating observation for an unbound continuation. Only
predictions on potentially shared ports, or a real public selection of one
of several matching roles, can service the observation."""
function program_binding_offers(cursor,decision)
    cursor.next_step > 1 && !isempty(cursor.outputs) || return NamedTuple[]
    shared = cursor.program.shared[cursor.next_step-1]
    ports = [cursor.outputs[i+1] for i in unique(first.(shared)) if checkbounds(Bool,cursor.outputs,i+1)]
    isempty(ports) && return NamedTuple[]
    templates = Set(shape_template(s) for s in ports if s isa MotionShape)
    instances = Set(s.instance for s in ports if hasproperty(s,:instance))
    observed = Set{Pixel}()
    for template in templates
        shapes = [g for g in decision.groups if shape_template(g)==template]
        length(shapes)>1 || continue
        for g in shapes
            union!(observed,effect_points(g))
        end
    end
    goal = semantic_hash([cursor.program.definition,program_execution_ref(cursor),cursor.next_step,"required_port_binding"])
    offers = NamedTuple[]
    for row in decision.ranked
        claims = NamedTuple[]
        for group in get(row,:forecasts,())
            relevant = Set(scope_key(p) for p in group.choice.fragments if !isnothing(p) && (
                hasproperty(p,:instance) && p.instance in instances ||
                p.basis isa MotionShape && shape_template(p.basis) in templates))
            append!(claims,(q for q in group.claims if q.channel in relevant))
        end
        selection = row.action["id"] == 6 && (row.action["x"],row.action["y"]) in observed
        !selection && query_disagreement(claims)==0 && continue
        observations = isnothing(cursor.binding_gap) ? String[] : [cursor.binding_gap.event;cursor.binding_gap.observations]
        reads = unique([cursor.program.sources;collect(keys(cursor.receipts));observations;
            String[ref for q in claims for ref in q.reads]])
        note = Dict("operation"=>"observe_program_binding","status"=>"experimental",
            "goal"=>Dict("definition"=>goal,"relation"=>"required_program_binding"),
            "program"=>cursor.program.definition,"origin"=>program_execution_ref(cursor),
            "step"=>cursor.next_step,"event_reads"=>reads,
            "definitions"=>sort!(unique(q.definition for q in claims)),"observes_selection"=>selection)
        push!(offers,(item=merge(row,(reason="observe_program_binding",)),note,cursor=nothing))
    end
    return offers
end

function freeze_program_probe(rec,item,reads,prediction)
    if isnothing(prediction)
        prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
            "model_version"=>"program-interface-" * item.program_probe,"binding"=>[],
            "action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
            "predicted_values"=>Dict{String,Any}(),"event_reads"=>String[],
            "enumeration_complete"=>false,"assumptions"=>String[]))
    end
    payload = prediction.payload
    for part in program_fragments(item)
        key = program_query(item,part)
        payload["predicted_values"][key] = part.expected
        push!(payload["binding"],Dict("slot"=>length(payload["binding"]),"ref"=>rec.before_ref * "-query-" * key))
    end
    payload["query_scope"] = sort!(collect(keys(payload["predicted_values"])))
    payload["event_reads"] = unique([payload["event_reads"];rec.before_ref;reads])
    push!(payload["assumptions"],"test_published_program_interface")
    return prediction
end

function measure_program_probe(item,after,effects,groups)
    choice = program_choice(item)
    parts = program_fragments(item)
    local_result = measure_joint((model=(effects=choice.model.rule.effects[item.program_ports],),fragments=parts),
        after;effects,groups)
    return (actual=Dict(program_query(item,p)=>local_result.actual[scope_key(p)] for p in parts),
        assessments=Dict(program_query(item,p)=>local_result.assessments[scope_key(p)] for p in parts))
end

# Public command identifiers preserve receipt ordering within one execution.
function program_execution_ref(cursor)
    isempty(cursor.receipts) && return nothing
    return semantic_hash([cursor.program.publication,cursor.program.definition,minimum(keys(cursor.receipts))])
end

function remember_program_prefix!(pending,cursor)
    id = program_execution_ref(cursor)
    isnothing(id) && return
    if 1 < cursor.next_step <= length(cursor.program.steps) && isnothing(cursor.repair)
        pending[id] = cursor
    else
        delete!(pending,id)
    end
end

function transport_program_frontier!(pending,selected,observed,groups;frame=nothing)
    unresolved = NamedTuple[]
    for (origin,cursor) in collect(pending)
        (cursor === selected || !isnothing(cursor.binding_gap)) && continue
        if transport_program_outputs!(cursor,observed,groups;frame) == :unresolved
            cursor.binding_gap = (event=observed.event_id,step=cursor.next_step,observations=String[])
            push!(unresolved,(;origin,program=cursor.program.definition,step=cursor.next_step,
                event=observed.event_id,reason="rebind_required_program_inputs"))
        end
    end
    return unresolved
end

function close_program_context!(pending,refutations,event)
    empty!(pending)
    for (scope,row) in collect(refutations)
        hasproperty(row,:suspended) || continue
        refutations[scope] = (;row.event,row.queries,revision=row.suspended.repair,closed_at=event,reason="public_context_ended")
    end
end

function program_use_scope(cursor,item,obs,history,width)
    model = program_choice(item).model
    return content_hash(JSON.json([cursor.program.definition,cursor.program.publication,cursor.next_step,
        program_execution_ref(cursor),obs.game_id,obs.guid,obs.levels_completed,frame_key(last(obs.frames)),sort(obs.available_actions),
        last(history,min(length(history),width)),action_key(item.action),active_id(model),
        [(scope_key(f),program_input(f),f.expected) for f in program_fragments(item)]]))
end

function program_receipt!(cursor,item,assessment,observed)
    event = observed.event_id
    item.action == observed.action || error("Receipt action differs from the frozen program action")
    frozen_bindings = [(program_query(item,f),f.expected) for f in program_fragments(item)]
    if haskey(cursor.receipts,event)
        old = cursor.receipts[event]
        (old.before,old.action,old.binding) == (observed.before_id,item.action,frozen_bindings) ||
            error("Confirmed program receipt was reused under a different binding")
        return old
    end
    step = cursor.next_step
    step <= length(cursor.program.steps) || error("Receipt has no pending program step")
    checks = NamedTuple[]
    outputs = Any[]
    domains = Dict{String,NamedTuple}()
    choice = program_choice(item)
    for index in get(item,:program_ports,eachindex(choice.fragments))
        fragment = choice.fragments[index]
        query = program_query(item,fragment)
        expected = fragment.expected
        result = get(assessment.assessments,query,"unknown")
        matched = filter(e->e.family == fragment.family &&
            observed_port(e,false) == program_input(fragment),observed.effects)
        binding = if length(matched) != 1
            :unknown
        elseif !local_output_observed(observed,only(matched))
            :unobserved
        else
            push!(outputs,observed_port(only(matched),true))
            if fragment.family == :count
                domains[fragment.instance] = (model=choice.model.rule.effects[index],visibility=fragment.visibility)
            end
            :observed
        end
        push!(checks,(;query,expected,result,binding))
    end
    response = if any(c->c.result == "refuted",checks)
        "effect_refuted"
    elseif isempty(checks) || any(c->c.result != "supported",checks)
        "effect_query_unknown"
    elseif any(c->c.binding == :unknown,checks)
        "output_binding_unproved"
    elseif any(c->c.binding == :unobserved,checks)
        "post_queries_unresolved"
    else
        cursor.outputs = outputs
        cursor.next_step += 1
        cursor.next_step > length(cursor.program.steps) ? "completed" : "advance"
    end
    return cursor.receipts[event] = (;response,event,step,checks,outputs,domains,before=observed.before_id,action=copy(item.action),binding=frozen_bindings)
end

program_feedback!(cursor,item,assessment,observed) = program_receipt!(cursor,item,assessment,observed).response

"""A failed local prediction reopens only the interface at this step.
Each distinguishing component predicate is a candidate for experiment.
The original successful event and the actual failed use stay separate."""
function reopen_program_interface!(cursor,obs,judgment,scope;programs=())
    judgment.response == "effect_refuted" || return nothing
    step = cursor.program.steps[judgment.step]
    haskey(step,"interface_inputs") || return nothing
    positive = Set(String.(step["interface_inputs"]))
    failure = Set(program_shape_facts(last(obs.frames)))
    earlier = cursor.repair
    if isnothing(earlier)
        required = recorded_effect_relation.(step["effects"])
        always = copy(positive)
        ever = copy(positive)
        reads = [step["before_ref"],step["event_ref"],judgment.event]
        for p in programs
            (p.publication,p.definition) == (cursor.program.publication,cursor.program.definition) || continue
            length(p.steps) >= judgment.step || continue
            source = p.steps[judgment.step]
            haskey(source,"interface_inputs") && source["action"]["id"] == step["action"]["id"] || continue
            recorded_effect_relation.(source["effects"]) == required || continue
            intersect!(always,source["interface_inputs"])
            union!(ever,source["interface_inputs"])
            append!(reads,[source["before_ref"],source["event_ref"]])
        end
        unique!(reads)
        candidates = union(setdiff(always,failure),setdiff(failure,ever))
        conditions = [(kind=:template_membership,template=t,present=t in always)
            for t in sort!(collect(candidates))]
        isempty(conditions) && return nothing
        rejected = [c.query for c in judgment.checks if c.result == "refuted"]
        cursor.repair = (;scope,step=judgment.step,event=judgment.event,conditions,reads,
            rejected_queries=rejected,failures=[judgment.event])
    else
        # A condition that already held during another failed use cannot by
        # itself suffice for this interface. Keep the first failed occurrence.
        conditions = filter(c->(c.template in failure)!=c.present,earlier.conditions)
        reads = unique([earlier.reads;judgment.event])
        rejected = unique([earlier.rejected_queries;[c.query for c in judgment.checks if c.result=="refuted"]])
        cursor.repair = merge(earlier,(;conditions,reads,rejected_queries=rejected,
            failures=unique([get(earlier,:failures,[earlier.event]);judgment.event])))
    end
    return cursor.repair
end

function program_repair_offers(cursor,agenda,knowledge,obs,history,decision,coordinates,meters,remaining)
    repair = cursor.repair
    isnothing(repair) && return NamedTuple[]
    target = cursor.program.steps[cursor.next_step]["action"]
    action = Dict{String,Int}(String(k)=>Int(v) for (k,v) in pairs(target))
    offers = NamedTuple[]
    # Events collected before the current held-out scene can motivate a
    # transfer experiment. Use the same intervention identity in both stores.
    evidence = Dict(e.event_id=>e for e in values(knowledge.observations))
    for row in agenda.samples
        evidence[row.effects.event_id] = row.effects
    end
    for c in repair.conditions
        definition = semantic_hash([cursor.program.definition,repair.scope,string(c.kind),c.template,c.present])
        g = PublicPreparation(definition,obs.levels_completed,sort(obs.available_actions),action,
            c,repair.reads,nothing)
        goal_truth(g,last(obs.frames),history) == proven && continue
        # Read only qualified scene projections on the normal planning path.
        plans = public_goal_offers([g],agenda,knowledge,obs,history,decision,coordinates,meters,remaining)
        for offer in plans
            note = merge(offer.note,Dict("operation"=>"repair_program_interface","scope"=>repair.scope,
                "step"=>repair.step,"program"=>cursor.program.definition))
            push!(offers,merge(offer,(;note,repair_cursor=cursor)))
        end
        # A directly observed producer can supply a local effect without
        # promising a full successor. A new input stays experimental.
        for item in decision.ranked
            item.action == target && continue
            witnessed = String[]
            for source in values(evidence)
                source.action == item.action || continue
                for e in source.effects
                    local_output_observed(source,e) || continue
                    e.family in (:pigment,:translation) || continue
                    before = semantic_hash(shape_template(e.before)) == c.template
                    after = semantic_hash(shape_template(e.after)) == c.template
                    before != after && after == c.present || continue
                    push!(witnessed,source.event_id)
                end
            end
            isempty(witnessed) && continue
            sort!(unique!(witnessed))
            note = Dict("operation"=>"repair_program_interface","status"=>"experimental",
                "scope"=>repair.scope,"step"=>repair.step,"program"=>cursor.program.definition,
                "goal"=>goal_query_record(g),"event_reads"=>unique([repair.reads;witnessed]))
            push!(offers,(item=merge(item,(reason="repair_program_interface",)),note=note,
                cursor=nothing,repair_cursor=cursor))
        end
    end
    return offers
end

function program_repair_ready(cursor,frame)
    isnothing(cursor.binding_gap) || return false
    isnothing(cursor.repair) && return true
    get(cursor.repair,:binding,:observed) == :observed || return false
    facts = Set(program_shape_facts(frame))
    return any(c->(c.template in facts) == c.present,cursor.repair.conditions)
end


# Carry a previously verified role across an intervening public command only
# if that receipt proves either persistence or a unique observed transport.
# Failed or unseen correspondence keeps this use suspended.
function transport_program_outputs!(cursor,observed,groups;frame=nothing)
    isempty(cursor.outputs) && return :no_inputs
    result = Any[]
    for port in cursor.outputs
        if port isa MotionShape
            writes = [e for e in observed.effects if e.before == port && e.family in (:translation,:pigment) &&
                local_output_observed(observed,e)]
            if length(writes)==1
                push!(result,only(writes).after)
            elseif isempty(writes) && port in groups && isdisjoint(effect_points(port),observed.residual)
                push!(result,port)
            else
                return :unresolved
            end
        else
            changed = [e for e in observed.effects if e.family in (:measurement,:count) &&
                observed_port(e,false) == port && local_output_observed(observed,e)]
            if length(changed)==1
                push!(result,observed_port(only(changed),true))
            elseif !isempty(changed) || isnothing(frame)
                return :unresolved
            elseif hasproperty(port,:value)
                port.instance in observed.uncertain_meters && return :unresolved
                bindings = filter(b->meter_identity(b)==port.instance,observed.live_meters)
                length(bindings)==1 || return :unresolved
                value = read_meter(frame,only(bindings))
                isnothing(value) && return :unresolved
                push!(result,(instance=port.instance,value=value))
            else
                sources = [r.domains[port.instance] for r in values(cursor.receipts)
                    if r.step == cursor.next_step-1 && r.response in ("advance","completed") &&
                    haskey(get(r,:domains,Dict()),port.instance)]
                length(sources)==1 || return :unresolved
                model,visibility = only(sources)
                visible_support(frame,visibility) || return :unresolved
                excluded = meter_identity.(model.count_domain.exclusions)
                isdisjoint(excluded,observed.uncertain_meters) || return :unresolved
                members = discrete_members(model.count_domain,model.template,frame,groups,observed.live_meters)
                isnothing(members) && return :unresolved
                support = sort!(reduce(vcat,members;init=ColorCell[]))
                push!(result,(instance=port.instance,count=length(members),support=support))
            end
        end
    end
    cursor.outputs = result
    return :observed
end
