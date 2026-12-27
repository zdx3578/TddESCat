struct LearnedProgram
    publication::String
    definition::String
    depth::Int
    sources::Vector{String}
    steps::Vector{Dict{String,Any}}
    shared::Vector
    available_after::Union{Nothing,String}
    parameters::Vector{NamedTuple}
    interfaces::Dict{String,NamedTuple}
end

# An explicitly supplied concrete trace has only the literals witnessed in that trace.
# Published macros always use their verified wire syntax below.
function LearnedProgram(publication,definition,depth,sources,steps,shared,available_after)
    literal(sort,value)=(;sort,variable=nothing,literal=Int(value))
    parameters=map(steps) do step
        ports=map(step["effects"]) do e
            values=program_source_operands(e)
            [literal(e["family"]=="pigment" ? "Color" : "Integer",v) for v in values]
        end
        (action=literal("Integer",step["action"]["id"]),ports,command=nothing,roles=fill((before=nothing,after=nothing),length(ports)))
    end
    return LearnedProgram(publication,definition,depth,sources,steps,shared,available_after,parameters,Dict{String,NamedTuple}())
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
    command = recorded_program_click(first_step)
    contract = (before=first_step["before_ref"],action=first_step["action"]["id"],
        preconditions=[(family=effect["family"],basis=effect["before"]) for effect in first_step["effects"]],
        postconditions=sort!(unique!(produced)),shared=program.shared,source_events=program.sources,parameters=program.parameters)
    return isnothing(command) ? contract : merge(contract,(command_role=command.contract,))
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
    substitution::Dict{String,NamedTuple}
end

ProgramCursor(program,next_step,outputs) = ProgramCursor(program,next_step,outputs,Dict{String,NamedTuple}(),nothing,nothing,Dict{String,NamedTuple}())

program_choice(item) = get(item,:program_choice,item.chosen)
program_fragments(item) = program_choice(item).fragments[get(item,:program_ports,eachindex(program_choice(item).fragments))]
program_query(item,part) = hasproperty(item,:program_probe) ? "program-" * item.program_probe * "-" * scope_key(part) : scope_key(part)

function program_relation_contract(program,forecast)
    first_item = first(forecast.path).item
    inputs = first_item.chosen
    outputs = program_fragments(last(forecast.path).item)
    regression = get(forecast,:regression,nothing)
    result = (definition=program.definition,publication=program.publication,
        preconditions=predicate_record.(inputs.model.condition.atoms),
        postconditions=Dict(scope_key(f)=>f.expected for f in outputs),port_bindings=program_input.(program_fragments(first_item)),
        scope=[step.item.projection_contract.version for step in forecast.path],
        shared=program.shared,goal_effect=isnothing(regression) ? nothing : regression.established,
        interface_versions=[isnothing(get(step.item,:program_interface,nothing)) ? nothing : step.item.program_interface.revision.version for step in forecast.path],
        source_events=copy(program.sources),available_after=program.available_after,
        applications=[get(step.item,:program_application,nothing) for step in forecast.path])
    commands = [get(step.item,:program_command,nothing) for step in forecast.path]
    return any(!isnothing,commands) ? merge(result,(command_inputs=commands,)) : result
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
        args = term["args"]
        action = first(args)
        action["kind"] == "Const" && action["sort"] == "Integer" || error("Invalid Step action")
        command = haskey(layout,"command_role") ? args[2] : nothing
        tail = isnothing(command) ? args[2:end] : args[3:end]
        if get(layout,"encoding",nothing) == "bound-effects-v1"
            return (steps=[(;action=action["value"],command,effects=tail,layout)],shared=Any[])
        end
        length(tail) == 3 || error("Invalid Step effect layout")
        pre,effect,post = tail
        all(registry[node["operator"]]["descriptor"]["kind"] == "Atom" && node["args"][1]["kind"] == "Slot" &&
            registry[node["operator"]]["descriptor"]["layout"]["phase"] == phase
            for (node,phase) in ((pre,"before"),(post,"after"))) || error("Step relative phases differ")
        return (steps=[(;action=action["value"],command,effects=flatten_effect_terms(effect),layout)],shared=Any[])
    end
    error("Unsupported program operator")
end

function verify_program_interval(expanded, registry, scope, first_step, last_step)
    interval = first_step:last_step
    shared = scope["shared"][first_step:last_step-1]
    canonical_bytes(expanded.shared) == canonical_bytes(shared) ||
        error("Program expansion changed trace sharing")
    length(expanded.steps) == length(interval) || error("Program expansion changed its interval")
    for (index,step) in zip(interval,expanded.steps)
        record,slots = scope["steps"][index],scope["role_slots"][index]
        raw = record["effects"]
        families = [row["family"] for row in raw]
        inputs = families
        command = recorded_program_click(record)
        if haskey(record,"command_role")
            !isnothing(command) && step.action == 6 && haskey(step.layout,"command_role") &&
                step.layout["command_role"] == command.contract && haskey(scope,"command_slots") &&
                step.command == wire_slot(scope["command_slots"][index]) ||
                error("Program changed its witnessed pre-action click role or relative coordinate")
            inputs = [families;"command-target"]
        else
            isnothing(step.command) && (step.action != 6 || !isnothing(command)) ||
                error("Program click lacks a witnessed public command role")
        end
        step.action == record["action"]["id"] && step.layout["input_ports"] == inputs &&
            step.layout["output_ports"] == families || error("Program changed its typed action interface")
        if get(step.layout,"encoding",nothing) == "bound-effects-v1"
            contracts = [step_effect_contract(Symbol(row["family"]),row["values"],row["after"]) for row in raw]
            steps = [wire_const(arg.sort,arg.value) for part in contracts for arg in part.args]
            step.layout["effects"] == [item.descriptor for item in contracts] &&
                step.effects == steps || error("Bound Step changed its typed public effect")
            continue
        end
        length(step.effects) == length(raw) == length(slots) ||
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

# Carry each typed application argument through all nested definitions. Equal
# occurrences of a formal parameter have a single name even across steps.
function program_parameters(call,definitions,registry,rows)
    function mark(term,key)
        if term["kind"]=="Call"
            return wire_call(term["operator"],[mark(a,"$key/$i") for (i,a) in enumerate(term["args"])])
        elseif term["kind"]=="Slot" || term["kind"]=="Const" && term["sort"] in ("Integer","Color")
            return merge(term,Dict("parameter"=>key))
        end
        return term
    end
    args=[mark(a,string(i)) for (i,a) in enumerate(call["args"])]
    expanded=expand_library_term(wire_call(call["operator"],args),definitions)
    steps=Any[]
    function visit(term)
        kind=registry[term["operator"]]["descriptor"]["kind"]
        if kind=="Seq"
            foreach(visit,term["args"])
        elseif kind=="Step"
            push!(steps,term)
        else
            error("A program parameter escaped its step")
        end
    end
    visit(expanded)
    length(steps)==length(rows) || error("Program parameter interval mismatch")
    function scalar(term)
        term["kind"]=="Const" && term["sort"] in ("Integer","Color") || error("Unsupported program operand")
        name=get(term,"parameter",nothing)
        return (sort=term["sort"],variable=name,literal=isnothing(name) ? Int(term["value"]) : nothing)
    end
    return map(steps,rows) do term,row
        layout=registry[term["operator"]]["descriptor"]["layout"]
        raw=row["effects"]
        args=term["args"]
        ports=Vector{NamedTuple}[]
        roles=NamedTuple[]
        role(term)=get(term,"parameter",nothing)
        command=haskey(layout,"command_role") ? role(args[2]) : nothing
        if get(layout,"encoding",nothing)=="bound-effects-v1"
            at=haskey(layout,"command_role") ? 3 : 2
            for effect in raw
                n=length(program_source_operands(effect))
                push!(ports,scalar.(args[at:at+n-1]))
                push!(roles,(before=nothing,after=nothing))
                at+=n
            end
            at==length(args)+1 || error("Unconsumed program operands")
        else
            terms=flatten_effect_terms(args[end-1])
            length(terms)==length(raw) || error("Program parameter ports mismatch")
            for (port,effect) in zip(terms,raw)
                a,b=port["args"][1:2]
                a["kind"]=="Slot" && b["kind"]=="Slot" || error("Unbound program role syntax")
                push!(roles,(before=role(a),after=role(b)))
                operands=NamedTuple[]
                walk_wire(port) do n,_
                    n["kind"]=="Const" && push!(operands,scalar(n))
                end
                length(operands)==length(program_source_operands(effect)) || error("Program effect operands mismatch")
                push!(ports,operands)
            end
        end
        return (action=scalar(first(args)),ports,command,roles)
    end
end

function program_interface_registry(programs)
    tables=Dict{String,Dict{String,NamedTuple}}()
    for program in programs
        table=get!(tables,program.definition,program.interfaces)
        for (scope,revision) in program.interfaces
            hasproperty(revision,:origin) && revision.interface==scope ||
                error("Historical program interface must be migrated from its original receipt before activation")
            get!(table,scope,revision)
        end
    end
    return tables
end

function read_program_macros(published, corpus; available_after=nothing,
                             interfaces=Dict{String,Dict{String,NamedTuple}}())
    bundle = published.bundle
    bundle["source_programs"] == corpus.programs || error("Program source changed after learning")
    registry,definitions = registry_from(published_signature(published),published.snapshot.entries)
    selected = LearnedProgram[]
    expansions = Dict{Tuple{Int,String},Any}()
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
                expanded = decode_program_steps(expand_library_term(node,definitions;memo=expansions),registry)
                hi = lo + length(expanded.steps) - 1
                hi <= length(scope["steps"]) || error("Program escaped its source interval")
                shared = verify_program_interval(expanded,registry,scope,lo,hi)
                if lo < hi
                    rows=scope["steps"][lo:hi]
                    parameters=program_parameters(node,definitions,registry,rows)
                    revisions=get!(Dict{String,NamedTuple},interfaces,id)
                    push!(selected,LearnedProgram(published.publication,id,bundle["definition_depths"][id],
                        collect(String,scope["events"][lo:hi]),rows,shared,available_after,parameters,revisions))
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

has_measurement_steps(corpus) = any(step->any(effect->effect["family"] == "measurement",step["effects"]),
    Iterators.flatten(scope["steps"] for scope in corpus.scopes))

function next_program_corpus(complete,events,observations,submitted,learned)
    has_measurement_steps(complete) || return complete
    by_ref = Dict(item.event["event_id"]=>item for item in events)
    for (key,members) in program_cohorts(complete)
        key in learned && continue
        episodes = []
        for (index,lo,hi) in members
            rows = complete.scopes[index]["steps"][lo:hi]
            push!(episodes,[by_ref[first(rows)["before_ref"]];[by_ref[row["event_ref"]] for row in rows]])
        end
        corpus = compile_sequence_corpus(episodes;observations,context_records=by_ref)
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
        assessment = something(visible_assessment(job),Dict())
        key = get(submission,"cohort",get(assessment,"cohort",nothing))
        isnothing(key) && (key = submission["key"])
        push!(get!(Vector{Dict{String,Any}},attempts,key),Dict(
            "job"=>basename(job),"snapshot"=>submission["snapshot"],
            "source_events"=>submission["evidence"],
            "search_complete"=>get(assessment,"search_complete",false),
            "publication"=>get(assessment,"publication",nothing),
            "result"=>get(assessment,"result","submitted"),
            "termination"=>get(get(assessment,"status",Dict()),"termination_reason",
                get(assessment,"termination_reason",nothing))))
    end
    # The scheduler submits a single whole-program corpus when no measured
    # interface needs a separate cohort. Track that exact submitted input.
    intervals = [(index,1,length(scope["steps"])) for (index,scope) in enumerate(corpus.scopes) if !isempty(scope["steps"])]
    cohorts = has_measurement_steps(corpus) ? program_cohorts(corpus) :
        isempty(intervals) ? Pair[] : [program_corpus_key(corpus)=>intervals]
    rows = []
    for (id,intervals) in cohorts
        members = [corpus.scopes[scope]["events"][lo:hi] for (scope,lo,hi) in intervals]
        jobs = get(attempts,id,[])
        seen = Set(ref for job in jobs for ref in job["source_events"])
        status = isempty(jobs) ? "unsubmitted" :
            last(jobs)["search_complete"] ? "search_complete" : "search_incomplete"
        lengths = unique(length.(members))
        push!(rows,Dict("id"=>id,"steps"=>length(lengths)==1 ? only(lengths) : nothing,"members"=>members,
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
    corpus = merge(corpus,(;signature=scoped_prediction_signature(corpus.signature,library.entries,corpus.programs)))
    refs = sort!(unique!([ref for scope in corpus.scopes for ref in scope["events"]]))
    key = program_corpus_key(corpus)
    snapshot = "sequence-" * key
    knowledge.learning_jobs += 1
    job = store_path(store,"learning","job-" * lpad(knowledge.learning_jobs,6,'0'))
    atomic_json(joinpath(job,"sequence-corpus.json"),corpus)
    manifest = freeze_stitch_job(joinpath(job,"input"),basename(job),snapshot,library,corpus.signature,
        corpus.programs,corpus.origins,corpus.slots;repo_root,config_text,
        engine_identity=settings["engine_identity"],input_scope_complete=isempty(corpus.obligations),
        intent="program",consumer="program-semantics",obligation_refs=refs,
        predecessor_job=isnothing(retry_of) ? nothing : joinpath(dirname(job),retry_of),counterexample_store=store)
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
    interfaces=program_interface_registry(knowledge.programs)
    if !isnothing(old)
        old["input_sha256"] == checked.input_sha || error("The program activation has a different input")
        available_after=old["available_after"]
    end
    id = if !isnothing(old) && publication_in_snapshot(head,old["publication"])
        old["publication"]
    elseif !isnothing(head) && head.bundle["input_sha256"] == checked.input_sha
        head.publication
    else
        publish_stitch!(directory,checked;current_evidence=snapshot,
            validate_consumer=released->begin
                programs = read_program_macros(released,corpus;available_after,interfaces)
                contracts = [(definition=program.definition,contract=witnessed_program_contract(program))
                    for program in programs]
                staged[] = (;released,programs,contracts)
                !isempty(programs)
            end)
    end
    isnothing(id) && return record_program_assessment(job,merge(assessment,Dict("result"=>"no_proved_program")))
    released = isnothing(staged[]) ? read_published_stitch(directory;publication=id) : staged[].released
    released.bundle["input_sha256"] == checked.input_sha || error("The published program has a different input")
    programs = isnothing(staged[]) ? read_program_macros(released,corpus;available_after,interfaces) : staged[].programs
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
    row=visible_assessment(job)
    return !isnothing(row) && get(row,"search_complete",false)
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
            prior = get(records,before.event["before_ref"],nothing)
            interpreted = sequence_evidence(before,after,local_effect_slice(knowledge.observations[step["event_ref"]]);prior)
            canonical_bytes(parse_json(JSON.json(interpreted))) == canonical_bytes(step) ||
                error("Recovered sequence differs from the confirmed raw receipts")
        end
        manifest_file = joinpath(job,"input","manifest.json")
        if isfile(manifest_file) && isnothing(visible_assessment(job))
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

function program_click_point(contract,shape)
    grid = support_grid(shape)
    semantic_hash([(x,y) for (x,y,_) in grid.canonical]) == contract["geometry"] || return nothing
    isnothing(contract["appearance"]) || semantic_hash(grid.canonical) == contract["appearance"] || return nothing
    proof = grid_to_screen(anchor(shape),grid.unit,contract["offset"],contract["denominator"];
        direction=get(contract,"direction","screen_xy"))
    isnothing(proof) && return nothing
    return any(c->(c[1],c[2]) == proof.point,shape) ? proof.point : nothing
end

# A start or continuation owns its own incoming edges. A frozen cursor
# also owns the substitution when an actual step is checked. The initial
# public menu must still include all continuations before that check.
function program_click_clause(step,source,owner;bind=false)
    index=length(step["effects"])
    links=isnothing(owner) || owner.next_step==1 ? () : owner.program.shared[owner.next_step-1]
    outgoing=isempty(links) ? () : owner.outputs
    parameter=bind && !isnothing(owner) ? owner.program.parameters[owner.next_step].command : nothing
    fixed=!isnothing(parameter) && haskey(owner.substitution,parameter)
    support=fixed ? owner.substitution[parameter].value : nothing
    (;contract=source.contract,index,links,outgoing,parameter,fixed,support,
        source_before=get(step,"before_ref",nothing))
end

# The public raster has a fixed 64-column address space. Transport its
# membership as sorted disjoint intervals, independently of support order.
# Exact value labels and the unsorted source occurrence stay with the caller.
function program_address_runs(shape)
    addresses=Int[]
    for (x,y,_) in shape
        coord(x) && coord(y) || error("Invalid public program member")
        push!(addresses,Int(x)+64Int(y))
    end
    sort!(addresses)
    runs=Int[]
    for p in addresses
        if isempty(runs) || p>last(runs)+1
            push!(runs,p,p)
        else
            runs[end]=p
        end
    end
    runs
end

function native_program_clicks(worker,clauses,groups,permitted)
    isempty(clauses) && return NamedTuple[]
    labels=ProgramPortLabels()
    geometry=Dict{String,Int}()
    appearance=Dict{String,Int}()
    input=IOBuffer()
    println(input,length(clauses))
    println(input,"-2 ",length(groups),' ',Int(permitted))
    split=any(c->length(c.links)>1,clauses)
    for shape in groups
        grid=support_grid(shape)
        form=program_label!(geometry,semantic_hash([(x,y) for (x,y,_) in grid.canonical]))
        exact=program_label!(appearance,semantic_hash(grid.canonical))
        println(input,join((form,exact,anchor(shape)...,grid.unit),' '))
        write_program_port!(input,labels,shape,split)
        runs=program_address_runs(shape)
        println(input,length(runs)÷2)
        println(input,join(runs,' '))
    end
    for clause in clauses
        c=clause.contract
        form=program_label!(geometry,c["geometry"])
        exact=isnothing(c["appearance"]) ? 0 : program_label!(appearance,c["appearance"])
        fixed=clause.fixed ? program_label!(labels.values,clause.support) : 0
        dir=Int(get(c,"direction","screen_xy")=="screen_xy")
        delta=c["offset"]
        x,y=(delta isa Tuple || delta isa AbstractVector) && length(delta)==2 &&
            all(coord,delta) ? delta : (-1,-1)
        d=c["denominator"]
        denominator=strict_integer(d) && 1<=d<=64 ? Int(d) : 0
        println(input,join((form,exact,dir,x,y,denominator,fixed,clause.index+1,
            length(clause.outgoing),length(clause.links)),' '))
        for port in clause.outgoing
            write_program_port!(input,labels,port,length(clause.links)>1)
        end
        for (i,j) in clause.links
            println(input,Int(i)+1,' ',Int(j)+1)
        end
    end
    raw=NativeActionCategory.exchange(worker,input,"wire_schedule")
    out=NamedTuple[]
    pos=1
    for clause in clauses
        pos+12<=length(raw) || error("Truncated command correspondence")
        n=raw[pos]
        rejected=Tuple(@view raw[pos+1:pos+12])
        pos+=13
        0<=n<=length(groups) && all(r->0<=r<=length(groups),rejected) &&
            sum(rejected)+n==length(groups) && pos+3n<=length(raw)+1 ||
            error("Incomplete command correspondence")
        hits=NamedTuple[]
        prior=0
        for _ in 1:n
            k,x,y=raw[pos],raw[pos+1],raw[pos+2]
            pos+=3
            permitted && prior<k<=length(groups) && coord(x) && coord(y) &&
                any(c->(c[1],c[2])==(x,y),groups[k]) || error("Invalid public command position")
            prior=k
            push!(hits,(;action=Dict("id"=>6,"x"=>x,"y"=>y),support=groups[k],
                clause.contract,clause.parameter,clause.source_before))
        end
        push!(out,(;hits,rejected))
    end
    pos==length(raw)+1 || error("Surplus command correspondence")
    return out
end

function program_click_bindings(step,groups;cursor=nothing,source=recorded_program_click(step))
    isnothing(source) && return NamedTuple[]
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        clause=program_click_clause(step,source,cursor;bind=true)
        return only(native_program_clicks(worker,(clause,),groups,true)).hits
    end
    isnothing(LIVE_AUTHORITY[]) || error("Missing native command solver")
    recorded_program_click_bindings(step,groups;cursor,source)
end

function recorded_program_click_bindings(step,groups;cursor=nothing,source=recorded_program_click(step))
    hits = NamedTuple[]
    isnothing(source) && return hits
    contract = source.contract
    shared = isnothing(cursor) || cursor.next_step == 1 ? () : cursor.program.shared[cursor.next_step-1]
    parameter=isnothing(cursor) ? nothing : cursor.program.parameters[cursor.next_step].command
    for shape in groups
        if !isnothing(parameter) && haskey(cursor.substitution,parameter)
            cursor.substitution[parameter].value==shape || continue
        end
        point = program_click_point(contract,shape)
        isnothing(point) && continue
        isempty(shared) || match_command_interface(shared,cursor.outputs,shape,length(step["effects"])) || continue
        push!(hits,(action=Dict("id"=>6,"x"=>point[1],"y"=>point[2]),support=shape,contract,parameter,
            source_before=get(step,"before_ref",nothing)))
    end
    return hits
end

program_command_scene(obs::PublicObservation) = semantic_hash([obs.game_id,obs.guid,obs.levels_completed,
    obs.state,sort(obs.available_actions),frame_key(last(obs.frames))])

program_role_scope(binding) = semantic_hash([response_field(binding,k) for k in
    (:publication,:definition,:step,:parameter,:scene,:contract,:point,:support)])

function program_bound_role(cursor,hit,scene)
    return (;publication=cursor.program.publication,definition=cursor.program.definition,
        step=cursor.next_step,hit.parameter,scene,hit.contract,
        point=(hit.action["x"],hit.action["y"]),support=semantic_hash(hit.support))
end

program_role_identity(binding) = semantic_hash([response_field(binding,k) for k in
    (:definition,:step,:parameter,:scene,:contract,:point,:support)])

function program_role_receipt_path(store,scope)
    occursin(r"^[0-9a-f]{64}\z",scope) || error("Invalid program role scope")
    return store_path(store,"learning","program-command-observations",scope * ".json")
end

function program_role_receipt(store,scope;cutoff=typemax(Int))
    path=program_role_receipt_path(store,scope)
    isfile(path) || return nothing
    proof=read_json(path)
    binding=get(proof,"binding",nothing)
    !isnothing(binding) && proof["scope"]==scope && program_role_scope(binding)==scope || return nothing
    ref=proof["event"]
    basename(ref)==ref || error("Invalid program role event reference")
    event=read_json(store_path(store,"events",ref * ".json"))
    event["completion"]=="confirmed" && event["event_id"]==ref &&
        (event["before_ref"],event["action"],event["sequence"],event["response_blob"])==
        (proof["before"],proof["action"],proof["sequence"],proof["response"]) ||
        error("Program role observation does not match its confirmed event")
    event["sequence"]<cutoff || return nothing
    previous=proof["before"]
    basename(previous)==previous || error("Invalid program role predecessor")
    prior=read_json(store_path(store,"events",previous * ".json"))
    id=prior["command_ref"]
    id==command_id(prior["sequence"]) || error("Invalid program role predecessor command")
    command=read_json(store_path(store,"commands",id * ".json"))
    command["completion"]=="confirmed" && command["request_sha256"]==content_hash(command["request_body"]) ||
        return nothing
    before=checked_receipt(store,command)
    before isa PublicObservation && prior==event_record(command,before) && prior["event_id"]==previous &&
        before.guid==event["intervention_group"] && prior["sequence"]<event["sequence"] || return nothing
    isnothing(program_command_role(binding,before,event["action"])) && return nothing
    return proof
end

function program_command_role(query,before,action)
    action["id"] == 6 || return nothing
    scene=response_field(query,:scene)
    if !isnothing(scene) && (!(before isa PublicObservation) || program_command_scene(before) != scene)
        return nothing
    end
    point = (action["x"],action["y"])
    point == Tuple(response_field(query,:point)) || return nothing
    frame = last(before.frames)
    checkbounds(Bool,frame,point[2]+1,point[1]+1) || return nothing
    regions = color_components(frame)
    shape = regions.groups[regions.owner[point[2]+1,point[1]+1]]
    identity = semantic_hash(shape)
    return identity==response_field(query,:support) && point==program_click_point(response_field(query,:contract),shape) ?
        identity : nothing
end

function program_role_index(store,cutoff)
    path=store_path(store,"learning","program-command-observations")
    index=Dict{String,Vector{String}}()
    isdir(path) || return index
    for file in readdir(path;join=true)
        endswith(file,".json") || continue
        receipt=read_json(file)
        binding=get(receipt,"binding",nothing)
        isnothing(binding) && continue
        receipt["sequence"]<cutoff && receipt["scope"]==program_role_scope(binding) || continue
        push!(get!(Vector{String},index,program_role_identity(binding)),receipt["scope"])
    end
    return index
end

function program_role_observation(history,binding)
    isnothing(history) && return nothing
    scope=program_role_scope(binding)
    function read_scope(key)
        read_receipt()=program_role_receipt(history.store,key;cutoff=history.cutoff)
        return hasproperty(history,:memo) ? get!(read_receipt,history.memo,key) : read_receipt()
    end
    exact=read_scope(scope)
    !isnothing(exact) && return exact
    index=if hasproperty(history,:role_index)
        if isnothing(history.role_index[])
            history.role_index[]=program_role_index(history.store,history.cutoff)
        end
        history.role_index[]
    else
        program_role_index(history.store,history.cutoff)
    end
    for equivalent in get(index,program_role_identity(binding),())
        proof=read_scope(equivalent)
        isnothing(proof) || return proof
    end
    return nothing
end

function qualified_program_commands(cursor,decision)
    step=cursor.program.steps[cursor.next_step]
    hits=program_click_bindings(step,get(decision,:groups,());cursor)
    length(hits)>1 || return hits
    history=get(decision,:program_binding_history,nothing)
    obs=get(decision,:public_observation,nothing)
    (isnothing(history) || !(obs isa PublicObservation)) && return NamedTuple[]
    scene=program_command_scene(obs)
    result=NamedTuple[]
    for hit in hits
        binding=program_bound_role(cursor,hit,scene)
        proof=program_role_observation(history,binding)
        isnothing(proof) && continue
        observation=(;scope=proof["scope"],requested_scope=program_role_scope(binding),
            event=proof["event"],before=proof["before"],response=proof["response"])
        push!(result,merge(hit,(;observation)))
    end
    return result
end

function program_command_observation(query,before,observed)
    action = observed.action
    receipt = (before=observed.before_id,event=observed.event_id,action)
    identity=program_command_role(query,before,action)
    isnothing(identity) && return merge(receipt,(status=:unknown,))
    outputs = [(query=local_effect_key(e),value=local_query_observation(observed,e)) for e in observed.effects
        if local_output_observed(observed,e)]
    parameter=response_field(query,:parameter)
    bindings = isnothing(parameter) ? Dict{String,String}() : Dict(string(parameter)=>identity)
    return merge(receipt,(status=:command_role_observed,support=identity,parameter,bindings,
        outputs,unexplained=observed.residual,alternatives=response_field(query,:alternatives)))
end

function settle_program_binding_observation!(note,frontier,before,observed,action,checks;store=nothing)
    action == observed.action || error("Program binding receipt differs from its dispatched command")
    event = observed.event_id
    open = get(frontier,note["origin"],nothing)
    if !isnothing(open) && !isnothing(open.binding_gap)
        event in open.binding_gap.observations || push!(open.binding_gap.observations,event)
    end
    definitions = Set(note["definitions"])
    note["observation_receipt"] = (;event,action,judgments=filter(q->q.definition in definitions,checks),
        selections=[effect_record(e) for e in observed.effects if e.family==:selection && local_output_observed(observed,e)])
    if haskey(note,"command_role_query")
        query=note["command_role_query"]
        receipt=program_command_observation(query,before,observed)
        note["command_role_receipt"] = receipt
        note["public_goal_feedback"] = (;scope=note["goal"]["definition"],receipt.before,receipt.event,
            receipt.action,query_status=receipt.status,window=:before_dispatch)
        scope=response_field(query,:scope)
        if receipt.status==:command_role_observed && !isnothing(store) && !isnothing(scope)
            binding=(;publication=note["publication"],definition=note["program"],step=note["step"],
                receipt.parameter,scene=response_field(query,:scene),contract=response_field(query,:contract),
                point=response_field(query,:point),receipt.support)
            program_role_scope(binding)==scope || error("Frozen program role scope changed")
            confirmed=read_json(store_path(store,"events",receipt.event * ".json"))
            confirmed["completion"]=="confirmed" && confirmed["event_id"]==receipt.event &&
                (confirmed["before_ref"],confirmed["action"])==(receipt.before,receipt.action) ||
                error("Program role observation requires its confirmed command")
            prior=program_role_receipt(store,scope)
            if isnothing(prior) || confirmed["sequence"]<prior["sequence"]
                atomic_json(program_role_receipt_path(store,scope),(;scope,binding,receipt.before,receipt.event,receipt.action,
                    sequence=confirmed["sequence"],response=confirmed["response_blob"]))
            end
        end
    end
    return note
end

function program_click_actions(knowledge,cursor,groups,available;continuations=(),include_starts=isnothing(cursor))
    6 in available || return Dict{String,Int}[]
    actions = Dict{String,Int}[]
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing native command menu")
    clauses=NamedTuple[]
    matches = Dict{String,Vector{NamedTuple}}()
    function add!(step,owner)
        source = recorded_program_click(step)
        isnothing(source) && return
        if !isnothing(worker)
            push!(clauses,program_click_clause(step,source,owner))
            return
        end
        hits = get!(matches,semantic_hash(source.contract)) do
            recorded_program_click_bindings(step,groups;source)
        end
        links = isnothing(owner) || owner.next_step==1 ? () : owner.program.shared[owner.next_step-1]
        for hit in hits
            isempty(links) || match_command_interface(links,owner.outputs,hit.support,length(step["effects"])) || continue
            push!(actions,hit.action)
        end
    end
    if include_starts
        for program in knowledge.programs
            add!(first(program.steps),nothing)
        end
    end
    active = isnothing(cursor) ? () : (cursor,)
    for pending in Iterators.flatten((active,continuations))
        checkbounds(Bool,pending.program.steps,pending.next_step) || continue
        add!(pending.program.steps[pending.next_step],pending)
    end
    if !isnothing(worker)
        for result in native_program_clicks(worker,clauses,groups,6 in available)
            append!(actions,(hit.action for hit in result.hits))
        end
    end
    return unique!(actions)
end

function program_step_key(action, effects::Vector{EffectModel})
    return semantic_hash([action["id"],
        [[string(effect.family),effect.family == :selection ? Int[] : effect.values] for effect in effects]])
end

function program_step_key(step)
    action = step["action"]["id"]
    key = Any[action,[[effect["family"],effect["family"] == "selection" ? Int[] : effect["values"]]
        for effect in step["effects"]]]
    if action == 6
        command = recorded_program_click(step)
        push!(key,isnothing(command) ? nothing : command.contract)
    end
    return semantic_hash(key)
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

function bind_program_scalar!(bindings,spec,value,kind,step,port)
    value isa Integer && !(value isa Bool) || return false
    spec.sort=="Integer" || spec.sort=="Color" && 0<=value<=255 || return false
    isnothing(spec.variable) && return value==spec.literal
    old=get(bindings,spec.variable,nothing)
    if !isnothing(old)
        return (old.sort,old.value)==(spec.sort,value)
    end
    bindings[spec.variable]=(;sort=spec.sort,value=Int(value),kind,step,port)
    return true
end

function program_operands(model,part,action)
    isnothing(part.expected) && return nothing
    if model.family==:selection
        haskey(action,"x") && haskey(action,"y") || return nothing
        return collect(relative_click((action["x"],action["y"]),part.basis).offset)
    elseif model.family==:translation
        return collect(part.expected)
    elseif model.family==:pigment
        return [part.value,part.expected]
    elseif model.family in (:count,:measurement)
        return [part.expected-part.basis]
    end
    return nothing
end

# The source proves the invariant interface. The current qualified local
# relation supplies the new concrete operands, evaluated before dispatch.
function program_port_domain(required,syntax,model,part,action)
    raw=program_operands(model,part,action)
    isnothing(raw) && return false
    length(raw)==length(syntax) || return false
    if model.family==:selection
        relative_click((action["x"],action["y"]),part.basis).denominator==
            relative_click(required["values"],required["after"]).denominator || return false
        geometry(part.basis)==geometry(required["after"]) || return false
    elseif model.family==:count && haskey(required,"count_domain")
        required["count_domain"]==part.instance || return false
    elseif model.family==:pigment && !isnothing(first(syntax).variable)
        # The old pigment itself is a formal input. Preserve its support geometry.
        geometry(part.basis)==geometry(required["before"]) || return false
    elseif haskey(required,"output_relation")
        prototype=isnothing(model.measurement) ? model.template : meter_pattern(model.measurement)
        # Re-encode the *same reference operands* on the candidate's domain to
        # check the role/measurement type independently of the new output.
        reference=program_effect_relation(model.family,prototype,required["values"],model.count_domain)
        reference==required["output_relation"] || return false
    end
    return all(isnothing(t.variable) ? value==t.literal : true for (t,value) in zip(syntax,raw))
end

# The interface is a semantic digest. Program applications are separate records.
program_interface_cache()=Dict{Any,String}()

function program_step_interface(program,stage,action,roles,conditions,command;numeric_inputs=())
    # The stable library ID includes the typed body and its transitive semantic
    # digests. The current interpretation binds the role and operand domain.
    command_domain=isnothing(command) ? nothing : command.contract
    guards=map(guard_alternatives(conditions)) do branch
        sort!([canonical_bytes(parse_json(JSON.json(predicate_meaning(p)))) for p in branch])
    end
    material=(program.definition,stage,action,roles,numeric_inputs,sort!(guards;by=repr),command_domain)
    return semantic_hash(parse_json(JSON.json(material)))
end

"""Migrate one archived interface using its original typed application and confirmed receipt."""
function migrate_program_interface!(cursor,item,ports,previous,event,old_key)
    program=cursor.program
    revision=get(program.interfaces,old_key,nothing)
    isnothing(revision) && error("Missing archived interface revision")
    recorded=event.event
    recorded["before_ref"]==previous.event["event_id"] && recorded["action"]==item.action &&
        recorded["event_id"] in get(revision,:failures,[revision.event]) ||
        error("Interface migration must replay the original failed intervention")
    cursor.next_step==revision.step && revision.interface==old_key ||
        error("Archived revision belongs to another step or interface")
    choice=program_choice(item)
    receipt=get(cursor.receipts,recorded["event_id"],nothing)
    bindings=[(program_query(item,choice.fragments[i]),choice.fragments[i].expected) for i in ports]
    !isnothing(receipt) && receipt.response=="effect_refuted" && receipt.interface==old_key &&
        receipt.before==recorded["before_ref"] && receipt.action==recorded["action"] &&
        receipt.binding==bindings && any(c->c.result=="refuted" && c.raw_effect===false,receipt.checks) ||
        error("Migration lacks the archived bound counterexample receipt")
    conditions=choice.model.condition.atoms
    roles=map(enumerate(ports)) do (port,index)
        model,part=choice.model.rule.effects[index],choice.fragments[index]
        role=model.family in (:count,:measurement) ? part.instance : shape_template(part.basis)
        (port,model.family,role,model.position,model.enclosed,program_operands(model,part,item.action))
    end
    original=content_hash(JSON.json((program.publication,program.definition,revision.step,
        item.action["id"],roles,predicate_record.(conditions))))
    original==old_key || error("Original publication and bound roles do not reproduce the archived identity")
    application=program_application(cursor,item,ports)
    isnothing(application) && error("Archived inputs cannot bind the current typed program")
    key=application.interface
    haskey(program.interfaces,key) && error("Current interface already has a revision")
    origin=get(revision,:origin,(;publication=program.publication,definition=program.definition,event=revision.event))
    migration=(;from=old_key,publication=program.publication,definition=program.definition,
        event=recorded["event_id"],response=recorded["response_blob"],before=recorded["before_ref"])
    version=semantic_hash([key,revision.version,migration.response])
    migrated=merge(revision,(;interface=key,version,origin,parent=revision.version,migration))
    program.interfaces[key]=migrated
    delete!(program.interfaces,old_key)
    return migrated
end

function program_confirmed_inputs(cursor,item,ports)
    stage=cursor.next_step
    stage==1 && return ()
    receipts=[r for r in values(cursor.receipts) if r.step==stage-1 && r.response=="advance"]
    length(receipts)==1 || return ()
    prior=only(receipts)
    outputs=get(prior,:verified_outputs,Dict())
    fragments=program_choice(item).fragments
    inputs=NamedTuple[]
    for (source,target) in cursor.program.shared[stage-1]
        target+=1
        checkbounds(Bool,ports,target) || continue
        fragment=fragments[ports[target]]
        value=get(outputs,source+1,nothing)
        !isnothing(value) && value==program_input(fragment) || continue
        read=(;event=prior.event,step=prior.step,source_port=source+1,target_port=target,
            family=fragment.family,value)
        if hasproperty(prior,:recovery_confirmation)
            read=merge(read,(;prior.recovered_at,confirmation=prior.recovery_confirmation))
        end
        push!(inputs,read)
    end
    return unique!(inputs)
end

program_shared_numeric_inputs(cursor,item,ports) =
    filter(r->r.family in (:count,:measurement),program_confirmed_inputs(cursor,item,ports))

# This is a read-only preview. Output variables become available to a real
# successor only after their own confirmed and readable public port settles.
function program_application(cursor,item,ports;interface_cache=nothing)
    stage=cursor.next_step
    syntax=cursor.program.parameters[stage]
    choice=program_choice(item)
    input=copy(cursor.substitution)
    bind_program_scalar!(input,syntax.action,item.action["id"],:command,stage,0) || return nothing
    function bind_role!(name,value,sort,port)
        isnothing(name) && return true
        old=get(input,name,nothing)
        !isnothing(old) && return (old.sort,old.value)==(sort,value)
        input[name]=(;sort,value,kind=:role,step=stage,port)
        return true
    end
    command=get(item,:program_command,nothing)
    if !isnothing(syntax.command)
        isnothing(command) && return nothing
        bind_role!(syntax.command,command.support,"RoleBefore",0) || return nothing
    end
    output_roles=Dict{String,Vector{Int}}()
    outputs=Dict{String,NamedTuple}()
    domains=NamedTuple[]
    role_domains=Any[]
    numeric_inputs=Tuple{Int,Int}[]
    for (port,index) in enumerate(ports)
        model,part=choice.model.rule.effects[index],choice.fragments[index]
        roles=syntax.roles[port]
        bind_role!(roles.before,program_input(part),effect_sort(model.family,false),port) || return nothing
        isnothing(roles.after) || push!(get!(Vector{Int},output_roles,roles.after),port)
        raw=program_operands(model,part,item.action)
        isnothing(raw) && return nothing
        for (operand,(spec,value)) in enumerate(zip(syntax.ports[port],raw))
            pending_output=model.family==:pigment && operand==2
            kind=pending_output ? :step_output : model.family==:selection ? :command : model.family==:pigment ? :role : :relation
            if pending_output
                env=merge(input,outputs)
                bind_program_scalar!(env,spec,value,kind,stage,port) || return nothing
                if !isnothing(spec.variable)
                    outputs[spec.variable]=(sort=spec.sort,value=Int(value),kind,step=stage,port)
                end
            else
                bind_program_scalar!(input,spec,value,kind,stage,port) || return nothing
                old=isnothing(spec.variable) ? nothing : get(outputs,spec.variable,nothing)
                isnothing(old) || (old.sort,old.value)==(spec.sort,value) || return nothing
            end
        end
        push!(domains,(;port,role=program_input(part),effect=scope_key(part),reading=raw))
        role=model.family in (:count,:measurement) ? part.instance : shape_template(part.basis)
        push!(role_domains,(port,model.family,role,model.position,model.enclosed,raw))
        model.family in (:count,:measurement) && push!(numeric_inputs,(port,part.basis))
    end
    # The versioned domain excludes the current cursor, event and whole screen.
    # Other coordinates remain independent when a fixed binding is part of the model.
    conditions=choice.model.condition.atoms
    action=item.action["id"]
    identity()=program_step_interface(cursor.program,stage,action,role_domains,conditions,command;numeric_inputs)
    interface=if isnothing(interface_cache)
        identity()
    else
        domain=isnothing(command) ? nothing : command.contract
        get!(identity,interface_cache,(cursor.program,stage,action,role_domains,conditions,domain,numeric_inputs))
    end
    application=(;stage,inputs=input,outputs,output_roles,domains,interface)
    shared=program_confirmed_inputs(cursor,item,ports)
    numeric=filter(r->r.family in (:count,:measurement),shared)
    roles=filter(r->r.family ∉ (:count,:measurement),shared)
    isempty(numeric) || (application=merge(application,(shared_inputs=numeric,)))
    isempty(roles) || (application=merge(application,(shared_roles=roles,)))
    return application
end

function program_output_substitution(application,verified,event)
    assigned=Dict{String,NamedTuple}()
    for (name,row) in application.outputs
        haskey(verified,row.port) || continue
        port=verified[row.port]
        # A scalar output parameter currently denotes the pigment on the confirmed role.
        # The same role can be produced by a later generation of the effect definition.
        actual=unique([Int(cell[3]) for cell in port])
        length(actual)==1 && only(actual)==row.value || return nothing
        assigned[name]=merge(row,(value=only(actual),kind=:step_output,event))
    end
    for (name,ports) in application.output_roles
        known=[verified[p] for p in ports if haskey(verified,p)]
        isempty(known) && continue
        allequal(known) || return nothing
        value=first(known)
        sort=hasproperty(value,:value) ? "MeasureAfter" : "RoleAfter"
        old=get(application.inputs,name,nothing)
        isnothing(old) || (old.sort,old.value)==(sort,value) || return nothing
        assigned[name]=(;sort,value,kind=:step_output,step=application.stage,port=first(ports),event)
    end
    return assigned
end

function program_accepts_action(cursor,id)
    stage=cursor.next_step
    step=cursor.program.steps[stage]
    (id==6)==!isnothing(recorded_program_click(step)) || return false
    return bind_program_scalar!(copy(cursor.substitution),cursor.program.parameters[stage].action,id,:command,stage,0)
end

# Bind the witnessed slice against live ports jointly. A remote output is
# irrelevant unless the program reads it. Ambiguous local bindings stay open.
function program_port_maps(cursor,item;applications=nothing,interface_cache=nothing)
    step = cursor.program.steps[cursor.next_step]
    raw = step["effects"]
    command = get(item,:program_command,nothing)
    step["action"]["id"] == 6 && (isnothing(command) || command.action != item.action) && return Vector{Int}[]
    choice = program_choice(item)
    syntax=cursor.program.parameters[cursor.next_step]
    links=cursor.next_step==1 ? () : cursor.program.shared[cursor.next_step-1]
    if !isempty(links)
        support=isnothing(command) ? nothing : command.support
        match_command_interface(links,cursor.outputs,support,length(raw)) || return Vector{Int}[]
    end
    effect_pairs=filter(p->p[2]!=length(raw),links)
    # Test the entire shared boundary as soon as its last input is known.
    # A split or a union may be valid even if the individual links are not.
    boundary=isempty(effect_pairs) ? 0 : maximum(last,effect_pairs)+1
    boundary<=length(raw) || return Vector{Int}[]
    domains = map(eachindex(raw)) do port
        required=raw[port]
        findall(eachindex(choice.fragments)) do i
            model,part=choice.model.rule.effects[i],choice.fragments[i]
            return !isnothing(part) && string(model.family)==required["family"] &&
                program_port_domain(required,syntax.ports[port],model,part,item.action)
        end
    end
    answers = Vector{Int}[]
    any(isempty,domains) && return answers
    function extend!(mapping)
        length(answers) >= 2 && return
        if length(mapping)==boundary && !isempty(effect_pairs)
            inputs=program_input.(choice.fragments[mapping])
            program_interfaces_match(effect_pairs,cursor.outputs,inputs) || return
        end
        if length(mapping) == length(domains)
            application = program_application(cursor,item,mapping;interface_cache)
            isnothing(application) && return
            push!(answers,copy(mapping))
            isnothing(applications) || push!(applications,application)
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

function program_condition_value(c,snapshot)
    if c.kind==:interface_query
        value=program_query_truth(snapshot,c.query)
        return value==unknown_truth || c.present ? value : value==proven ? disproven : proven
    end
    facts=snapshot isa AbstractDict ? keys(snapshot["counts"]) : snapshot
    return template_holds(c,facts) ? proven : disproven
end

function program_interface_cell(revision,facts)
    # A revision changes only this declared family of possible prerequisites.
    return map(program_repair_guards(revision)) do terms
        answers=[program_condition_value(c,facts) for c in terms]
        return disproven in answers ? disproven : unknown_truth in answers ? unknown_truth : proven
    end
end

function program_decision_snapshot(decision,item)
    obs=get(decision,:public_observation,nothing)
    isnothing(obs) && return nothing
    history=get(decision,:public_history,())
    state_history=program_history_input(get(item,:state_history,get(decision,:state_history,nothing)))
    current=get(item,:action,nothing)
    previous=isnothing(current) || guard_command(current["id"]) ? program_previous_action(obs,state_history,history) : nothing
    return program_interface_snapshot(last(obs.frames);previous_action=previous,state_history)
end

function program_interface_domain(obs)
    hasproperty(obs,:game_id) && !isnothing(obs.game_id) || return nothing
    return semantic_hash([obs.game_id,obs.levels_completed,size(last(obs.frames)),sort(obs.available_actions)])
end

function program_interface_view(cursor,application,decision,item)
    interfaces=cursor.program.interfaces
    revision=get(interfaces,application.interface,nothing)
    isnothing(revision) && return nothing
    facts=program_decision_snapshot(decision,item)
    domain=program_interface_domain(get(decision,:public_observation,nothing))
    isnothing(facts) && return (;revision,domain,cell=Truth[],ready=false,qualified=false,confirmation=nothing)
    cell=program_interface_cell(revision,facts)
    confirmation=nothing
    if !isnothing(domain) && proven in cell && unknown_truth ∉ cell
        candidates=values(get(revision,:confirmed,Dict()))
        for c in sort!(collect(candidates);by=r->r.event)
            c.event in revision.failures && continue
            c.event in cursor.program.sources && continue
            get(c,:version,nothing)==revision.version && get(c,:definition,nothing)==cursor.program.definition &&
                get(c,:domain,nothing)==domain && get(c,:interface,nothing)==application.interface &&
                get(c,:cell,nothing)==string.(cell) && hasproperty(c,:digest) || continue
            confirmation=(;c.event,c.digest)
            hasproperty(c,:recovered_at) && (confirmation=merge(confirmation,(;c.recovered_at)))
            break
        end
    end
    # Recheck the same causal predecessor on confirmation, including contexts
    # for which no wider state-history dimension has been declared.
    return (;revision,domain,cell,ready=proven in cell,qualified=!isnothing(confirmation),confirmation,
        previous_action=facts["previous_action"])
end

function program_interface_read(view)
    (;revision,domain,cell,ready,qualified)=view
    confirmation=get(view,:confirmation,nothing)
    return (;revision.interface,revision.version,domain,cell=string.(cell),ready,qualified,confirmation,
        reads=revision.reads,origin=get(revision,:origin,nothing),confirmation_contract=1)
end

function confirm_program_interface!(cursor,item,judgment,dispatch,note,observation;programs=(),recovered_at=nothing)
    view=get(item,:program_interface,nothing)
    application=get(item,:program_application,nothing)
    if isnothing(view) || isnothing(application) || isnothing(dispatch) ||
            get(note,"purpose",nothing)!="test_program_interface" || judgment.response ∉ ("advance","completed") ||
            response_field(something(get(note,"interface_read",nothing),(;)),:confirmation_contract)!=1
        return nothing
    end
    p=cursor.program
    interface=application.interface
    current=get(p.interfaces,interface,nothing)
    !isnothing(current) && current.version==view.revision.version && view.ready && !view.qualified &&
        unknown_truth ∉ view.cell && !isnothing(view.domain) || return nothing
    event=judgment.event
    response_digest(note["interface_read"])==response_digest(program_interface_read(view)) &&
        (dispatch.event,dispatch.before,dispatch.action,dispatch.window)==(event,judgment.before,item.action,:final) &&
        application.stage==judgment.step==current.step && judgment.interface==interface ||
        error("Program interface confirmation changed its frozen use")
    (event in current.reads || event in current.failures || event in p.sources) && return nothing
    decision=(;public_observation=observation,public_history=(get(view,:previous_action,nothing),))
    before=program_decision_snapshot(decision,item)
    !isnothing(before) && program_interface_cell(current,before)==view.cell &&
        program_interface_domain(observation)==view.domain ||
        error("Program interface confirmation changed its original observed inputs")
    program_interface_view(cursor,application,decision,item).qualified && return nothing
    shared=[collect(get(application,:shared_inputs,()));collect(get(application,:shared_roles,()))]
    required=judgment.step==1 ? () : p.shared[judgment.step-1]
    Set((s.source_port,s.target_port) for s in shared)==Set((source+1,target+1) for (source,target) in required) ||
        return nothing
    for read in shared
        previous=get(cursor.receipts,read.event,nothing)
        !isnothing(previous) && previous.step==read.step==judgment.step-1 && previous.response=="advance" &&
            get(previous.verified_outputs,read.source_port,nothing)==read.value &&
            get(previous,:recovery_confirmation,nothing)==get(read,:confirmation,nothing) &&
            (!hasproperty(read,:recovered_at) || read.recovered_at==previous.recovered_at) ||
            error("Program interface confirmation changed a confirmed earlier output")
    end
    ports=sort!(collect(judgment.checks);by=c->c.port)
    !isempty(ports) && length(ports)==length(application.domains)==length(judgment.verified_outputs) &&
        all(c->c.result=="supported" && c.binding==:observed && c.raw_effect===true &&
            c.event==event && c.before==dispatch.before,ports) || return nothing
    values=[(;c.port,c.query,value=c.raw_value,output_sha256=response_digest(judgment.verified_outputs[c.port]))
        for c in ports]
    sources=map(shared) do r
        source=(;r.event,r.step,r.source_port,r.target_port,r.family,value_sha256=response_digest(r.value))
        return hasproperty(r,:recovered_at) ? merge(source,(;r.recovered_at,r.confirmation)) : source
    end
    payload=(;event,before=dispatch.before,p.definition,p.publication,step=judgment.step,interface,
        current.version,domain=view.domain,cell=string.(view.cell),dispatch,shared=sources,ports=values,
        input_sha256=response_digest(before))
    isnothing(recovered_at) || (payload=merge(payload,(;recovered_at)))
    confirmation=merge(payload,(;digest=response_digest(payload)))
    index=(;confirmation.event,confirmation.digest,confirmation.definition,confirmation.interface,
        confirmation.version,confirmation.domain,confirmation.cell)
    ref=(;confirmation.event,confirmation.digest)
    if !isnothing(recovered_at)
        index=merge(index,(;recovered_at))
        ref=merge(ref,(;recovered_at))
    end
    previous=get(get(current,:confirmed,Dict()),event,nothing)
    if !isnothing(previous)
        previous==index || error("One receipt confirmed two different program interfaces")
        return nothing
    end
    if !hasproperty(current,:confirmed)
        current=merge(current,(;confirmed=Dict{String,NamedTuple}()))
    end
    current.confirmed[event]=index
    publish_program_interface!(p,programs,current)
    ordinary=program_interface_view(cursor,application,decision,item)
    ordinary.confirmation==ref ||
        error("Program interface confirmation did not reach ordinary program selection")
    return confirmation
end

function program_interface_learning!(changes,confirmation)
    c=confirmation
    gain=(;c.event,c.interface,c.version,confirmation=c.digest,consumer="program_interface_view")
    query=map(p->p.query,c.ports)
    scope=(c.definition,c.publication,c.interface,c.version,c.domain,c.cell)
    record_learning_change!(changes,c.event,gain.consumer,query,scope,:unqualified,:qualified,gain)
    return gain
end

function program_condition_learning!(changes,result)
    r=result.root
    isnothing(get(r,:recovered_at,nothing)) || return
    scope=(r.program,r.publication,r.step,r.use_scope)
    record_learning_change!(changes,r.event,result.consumer.kind,r.queries,scope,:qualified,
        (result.version,result.consumer.ready,result.consumer.qualified),result)
end

function current_program_step(cursor, decision;inspect_interface=false)
    isnothing(cursor.binding_gap) || return nothing
    cursor.next_step <= length(cursor.program.steps) || return nothing
    step = cursor.program.steps[cursor.next_step]
    action = step["action"]["id"]
    hits = action == 6 ? qualified_program_commands(cursor,decision) : ()
    action == 6 && length(hits) != 1 && return nothing
    selected = nothing
    for item in decision.ranked
        program_accepts_action(cursor,item.action["id"]) && !isnothing(item.chosen) || continue
        if action == 6
            item.action == only(hits).action || continue
            item = merge(item,(program_command=only(hits),))
        end
        applications=NamedTuple[]
        mappings = program_port_maps(cursor,item;applications)
        isempty(mappings) && continue
        length(mappings) == 1 && isnothing(selected) || return nothing
        ports=only(mappings)
        application=only(applications)
        revision=program_interface_view(cursor,application,decision,item)
        !isnothing(revision) && !inspect_interface && !revision.qualified && continue
        selected = merge(item,(reason="revalidated_learned_program",program_ports=ports,
            program_application=application,program_interface=revision))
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
    published = Dict(m.rule.id=>m for m in knowledge.active if program_accepts_action(cursor,m.rule.action_id) && joint_model_live(knowledge,m))
    click = step["action"]["id"] == 6
    hits = click ? qualified_program_commands(cursor,decision) : ()
    click && length(hits) != 1 && return nothing
    selected = nothing
    identity = nothing
    probe = semantic_hash([cursor.program.definition,cursor.next_step])
    for row in decision.ranked
        program_accepts_action(cursor,row.action["id"]) || continue
        if click
            row.action == only(hits).action || continue
            row = merge(row,(program_command=only(hits),))
        end
        for forecast in get(row,:forecasts,())
            get(forecast,:qualification,nothing) in ("published_joint_effects","learned_condition_unknown",
                "incomplete_effect_binding") || continue
            raw = forecast.choice
            active = get(published,raw.model.id,nothing)
            isnothing(active) && continue
            choice = (model=active,fragments=raw.fragments)
            candidate = merge(row,(program_choice=choice,program_probe=probe,reason="test_program_interface"))
            applications=NamedTuple[]
            maps = program_port_maps(cursor,candidate;applications)
            isempty(maps) && continue
            length(maps) == 1 || return nothing
            ports = only(maps)
            all(i->!isnothing(raw.fragments[i].expected),ports) || continue
            if forecast.qualification == "incomplete_effect_binding"
                # An unbound sibling permits only an experiment on ports
                # with an independently witnessed local effect and binding.
                all(i->any(q->get(q,:port,0) == i && !isnothing(get(q,:source_slice,nothing)) &&
                    !isnothing(get(q,:binding,nothing)),forecast.claims),ports) || continue
            end
            binding = (row.action,[(scope_key(raw.fragments[i]),program_input(raw.fragments[i]),raw.fragments[i].expected) for i in ports])
            isnothing(identity) || binding == identity || return nothing
            if isnothing(selected)
                application=only(applications)
                interface=program_interface_view(cursor,application,decision,candidate)
                !isnothing(interface) && !interface.ready && continue
                selected,identity = merge(candidate,(program_ports=ports,program_application=application,program_interface=interface)),binding
            end
        end
    end
    return selected
end

"""Bind a published scalar step to each eligible public command experiment.
The program supplies the role and source step, and the fitted mechanism
supplies the predictions on the current calibrated readings."""
function program_numeric_probes(cursor,decision,knowledge,meters;
                                source=nothing,transients=nothing,components=nothing)
    isnothing(cursor.binding_gap) || return NamedTuple[]
    stage = cursor.next_step
    stage <= length(cursor.program.steps) || return NamedTuple[]
    step = cursor.program.steps[stage]
    step["action"]["id"] == 6 && !isempty(step["effects"]) &&
        all(e->e["family"]=="measurement",step["effects"]) || return NamedTuple[]
    get(step,"before_ref",nothing) isa AbstractString || return NamedTuple[]
    observation = get(decision,:public_observation,nothing)
    observation isa PublicObservation && 6 in observation.available_actions || return NamedTuple[]
    training = cursor.program.sources[stage]
    models = [m for m in knowledge.active if m.rule.training_event==training &&
        m.rule.action_id==6 && joint_model_live(knowledge,m) && m.condition.feasible && !isempty(m.rule.effects) &&
        all(e->e.family==:measurement && !isnothing(e.numeric),m.rule.effects)]
    isempty(models) && return NamedTuple[]
    groups = decision.groups
    hits = Dict{Pixel,Vector{NamedTuple}}()
    for hit in program_click_bindings(step,groups;cursor)
        push!(get!(Vector{NamedTuple},hits,(hit.action["x"],hit.action["y"])),hit)
    end
    isempty(hits) && return NamedTuple[]
    frame,history = last(observation.frames),decision.public_history
    enclosure = enclosure_pairs(groups)
    probe = semantic_hash([cursor.program.definition,stage,training,"numeric_program_step"])
    scopes = [(;publication=cursor.program.publication,definition=cursor.program.definition,
        stage,training,version=active_id(model)) for model in models]
    numeric_cache = IdDict{ScalarFrontier,Dict{Any,NamedTuple}}()
    interfaces = program_interface_cache()
    offers = NamedTuple[]
    for row in decision.ranked
        action = row.action
        action["id"]==6 && program_accepts_action(cursor,6) || continue
        bindings = get(hits,(action["x"],action["y"]),())
        length(bindings)==1 || continue
        command = only(bindings)
        offered = NamedTuple[]
        for (model,numeric) in zip(models,scopes)
            fragments = [result_model(e,frame,groups,enclosure,action;meters,history,numeric_cache) for e in model.rule.effects]
            any(isnothing,fragments) && continue
            truth = effect_condition_truth(model.condition.atoms,fragments,frame,history;source,transients,components)
            truth == disproven && continue
            candidate = merge(row,(;program_command=command,program_choice=(;model,fragments),
                program_probe=probe,program_numeric_probe=numeric,reason="test_program_numeric_step"))
            applications = NamedTuple[]
            maps = program_port_maps(cursor,candidate;applications,interface_cache=interfaces)
            length(maps)==1 || continue
            ports = only(maps)
            all(i->!isnothing(fragments[i].expected),ports) || continue
            allunique(fragments[i].instance for i in ports) || continue
            application = only(applications)
            interface = program_interface_view(cursor,application,decision,candidate)
            !isnothing(interface) && !interface.ready && continue
            push!(offered,merge(candidate,(;program_ports=ports,program_application=application,program_interface=interface)))
        end
        length(offered)==1 && push!(offers,only(offered))
    end
    return offers
end

function program_numeric_contract(item,before)
    scope = item.program_numeric_probe
    choice = program_choice(item)
    command = item.program_command
    training_before = command.source_before
    ports = map(item.program_ports) do i
        model,part = choice.model.rule.effects[i],choice.fragments[i]
        raw = numeric_read_contract(model,part)
        return (;query=program_query(item,part),window=:final,phase=-1,expected=part.expected,raw,part.images)
    end
    reads = unique([before;scope.training;training_before;
        [ref for p in ports for ref in (p.raw.source.binding.face.source,p.raw.source.binding.calibrated_at)];
        [ref for p in ports for im in p.images for ref in im.reads]])
    return (;scope...,before,training_before,item.action,command=command.contract,support=semantic_hash(command.support),ports,reads)
end

"""Ask for public evidence about a required program input, including a
newly bound command role whose effect interface has no local proof."""
function program_binding_offers(cursor,decision)
    cursor.next_step <= length(cursor.program.steps) || return NamedTuple[]
    step = cursor.program.steps[cursor.next_step]
    shared = cursor.next_step > 1 ? cursor.program.shared[cursor.next_step-1] : ()
    ports = [cursor.outputs[i+1] for i in unique(first.(shared)) if checkbounds(Bool,cursor.outputs,i+1)]
    hits = program_click_bindings(step,get(decision,:groups,());cursor)
    command_roles = Dict((h.action["x"],h.action["y"])=>h for h in hits if length(hits)>1 ||
        !isnothing(h.parameter) && !haskey(cursor.substitution,h.parameter))
    isempty(ports) && isempty(command_roles) && return NamedTuple[]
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
    observation = get(decision,:public_observation,nothing)
    scene = observation isa PublicObservation ? program_command_scene(observation) : nothing
    binding_history = get(decision,:program_binding_history,nothing)
    offers = NamedTuple[]
    for row in decision.ranked
        claims = NamedTuple[]
        for group in get(row,:forecasts,())
            relevant = Set(scope_key(p) for p in group.choice.fragments if !isnothing(p) && (
                hasproperty(p,:instance) && p.instance in instances ||
                p.basis isa MotionShape && shape_template(p.basis) in templates))
            isempty(relevant) || append!(claims,(q for q in group.claims if q.channel in relevant))
        end
        point = row.action["id"] == 6 ? (row.action["x"],row.action["y"]) : nothing
        selection = point in observed
        hit = get(command_roles,point,nothing)
        if !isnothing(hit)
            binding=program_bound_role(cursor,hit,scene)
            support=binding.support
            scope=isnothing(scene) ? nothing : program_role_scope(binding)
            if !isnothing(binding_history) && !isnothing(scope)
                prior=program_role_observation(binding_history,binding)
                isnothing(prior) || (hit=nothing)
            end
        end
        !selection && isnothing(hit) && query_disagreement(claims)==0 && continue
        observations = isnothing(cursor.binding_gap) ? String[] : [cursor.binding_gap.event;cursor.binding_gap.observations]
        reads = unique([cursor.program.sources;collect(keys(cursor.receipts));observations;
            String[ref for q in claims for ref in q.reads]])
        note = Dict("operation"=>"observe_program_binding","status"=>"experimental",
            "goal"=>Dict("definition"=>goal,"relation"=>"required_program_binding"),
            "program"=>cursor.program.definition,"publication"=>cursor.program.publication,
            "origin"=>program_execution_ref(cursor),
            "step"=>cursor.next_step,"event_reads"=>reads,
            "definitions"=>sort!(unique(q.definition for q in claims)),"observes_selection"=>selection)
        if !isnothing(hit)
            note["command_role_query"] = (contract=hit.contract,point,source_before=hit.source_before,
                parameter=hit.parameter,support,scene,scope,
                alternatives=sort!(collect(keys(command_roles))))
            isnothing(hit.source_before) || push!(note["event_reads"],hit.source_before)
            unique!(note["event_reads"])
        end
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
    command = get(item,:program_command,nothing)
    if !isnothing(command)
        push!(payload["binding"],Dict("slot"=>length(payload["binding"]),
            "ref"=>rec.before_ref * "-command-role-" * semantic_hash([command.contract,command.support])))
        isnothing(command.source_before) || (reads=unique([reads;command.source_before]))
    end
    payload["query_scope"] = sort!(collect(keys(payload["predicted_values"])))
    payload["event_reads"] = unique([payload["event_reads"];rec.before_ref;reads])
    push!(payload["assumptions"],"test_published_program_interface")
    return prediction
end

function measure_program_probe(item,after,effects,groups;boundary=nothing)
    choice = program_choice(item)
    parts = program_fragments(item)
    if hasproperty(item,:program_numeric_probe)
        covered = isnothing(boundary) ? !any(k->haskey(effects.public_delta,k),("object_boundary","levels_completed")) :
            query_window(boundary,:final,-1).readable
        actual = Dict(program_query(item,p)=>(covered && p.instance ∉ effects.uncertain_meters &&
            any(m->meter_identity(m)==p.instance,effects.live_meters) ? read_meter(after,p.binding) : nothing) for p in parts)
        assessments = Dict(program_query(item,p)=>begin
            value = actual[program_query(item,p)]
            isnothing(value) ? "unknown" : value==p.expected ? "supported" : "refuted"
        end for p in parts)
        return (;actual,assessments)
    end
    local_result = measure_joint((model=(effects=choice.model.rule.effects[item.program_ports],),fragments=parts),
        after;effects,groups,boundary)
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
    waiting=!isnothing(cursor.binding_gap) && get(cursor.binding_gap,:reason,nothing)==:confirmed_waiting_observation
    if waiting || isnothing(cursor.repair) && 1 < cursor.next_step <= length(cursor.program.steps)
        pending[id] = cursor
    else
        delete!(pending,id)
    end
end

function frozen_step_confirmation(before,after,ticket)
    event=after.event
    digest=get(ticket,:decision_sha256,nothing)
    isnothing(digest) && return nothing
    before.event["event_id"]==event["before_ref"]==ticket.before &&
        ticket.decision_record["command_id"]==event["command_ref"] &&
        ticket.decision_record["action"]==event["action"] && event["completion"]=="confirmed" ||
        error("Waiting step differs from its frozen dispatch")
    return (;before=ticket.before,event=event["event_id"],command=event["command_ref"],
        action=event["action"],decision_sha256=digest,response=event["response_blob"],
        before_response=before.event["response_blob"],window=:final,phase=length(after.observation.frames)-1)
end

function frozen_step_entry(store,ref,response)
    basename(ref)==ref || return nothing
    event_path=store_path(store,"events",ref*".json")
    isfile(event_path) || return nothing
    event=read_json(event_path)
    id=event["command_ref"]
    id==command_id(event["sequence"]) && event["response_blob"]==response || return nothing
    command_path=store_path(store,"commands",id*".json")
    occursin(r"^[a-f0-9]{64}\z",response) && isfile(store_path(store,"blobs",response)) &&
        isfile(command_path) || return nothing
    command=read_json(command_path)
    get(command,"response_blob",nothing)==response || return nothing
    command["completion"]=="confirmed" && content_hash(command["request_body"])==command["request_sha256"] ||
        return nothing
    observation=checked_receipt(store,command)
    observation isa PublicObservation && event==event_record(command,observation) &&
        event["event_id"]==ref || return nothing
    return (;event,observation)
end

function read_frozen_step(store,dispatch;meter_bindings=())
    isnothing(dispatch) && return (;reason=:missing_frozen_dispatch)
    occursin(r"^c[0-9]+\z",dispatch.command) || return (;reason=:invalid_frozen_dispatch)
    path=store_path(store,"decisions",dispatch.command*".json")
    isfile(path) || return (;reason=:frozen_dispatch_unavailable)
    raw=read(path)
    content_hash(raw)==dispatch.decision_sha256 || return (;reason=:frozen_dispatch_unavailable)
    source=frozen_step_entry(store,dispatch.before,dispatch.before_response)
    original=frozen_step_entry(store,dispatch.event,dispatch.response)
    !isnothing(source) && !isnothing(original) &&
        original.event["before_ref"]==dispatch.before && original.event["command_ref"]==dispatch.command &&
        original.event["action"]==dispatch.action && source.event["sequence"]<original.event["sequence"] ||
        return (;reason=:confirmed_receipt_mismatch)
    boundary=receipt_query_boundary(source.observation,original.observation)
    phase=query_window(boundary,dispatch.window,dispatch.phase;global_extent=true)
    phase.readable && phase.index==dispatch.phase && dispatch.window==:final ||
        return (;reason=:original_phase_unavailable)
    meters=meter_context!(MeterContext(),source.observation)
    for binding in meter_bindings
        key=meter_window(binding.face.box)
        meters.faces[key]=binding.face
        meters.bindings[key]=binding
    end
    effects=observed_effects(source,original;meters)
    return (;reason=:original_response,source,original,effects,phase=phase.index,decision=parse_json(String(raw)))
end

function read_waiting_step(store,dispatch,before,after;meter_bindings=())
    isnothing(dispatch) && return (;reason=:missing_frozen_dispatch)
    before.event["event_id"]==dispatch.event && after.event["before_ref"]==dispatch.event &&
        before.event["response_blob"]==dispatch.response &&
        receipt_query_boundary(before.observation,after.observation).reason==:continuous ||
        return (;reason=:public_continuity_lost)
    evidence=read_frozen_step(store,dispatch;meter_bindings)
    evidence.reason==:original_response || return evidence
    evidence.original.event==before.event &&
        program_command_scene(evidence.original.observation)==program_command_scene(before.observation) ||
        return (;reason=:confirmed_receipt_mismatch)
    return evidence
end

program_bound_effects(observed,part) = filter(e->e.family==part.family &&
    observed_port(e,false)==program_input(part),observed.effects)

function waiting_step_port(evidence,part;numeric_probe=false)
    isnothing(part) && return nothing
    effects=evidence.effects
    if numeric_probe && part.family==:measurement
        binding=part.binding
        part.instance ∉ effects.uncertain_meters &&
            any(m->meter_identity(m)==part.instance,effects.live_meters) &&
            read_meter(last(evidence.source.observation.frames),binding)==part.basis || return nothing
        value=read_meter(evidence.original.observation.frames[evidence.phase+1],binding)
        isnothing(value) && return nothing
        return (;value,output=(instance=part.instance,value),
            support=meter_support(binding,value),witness=part.instance)
    end
    matches=program_bound_effects(effects,part)
    length(matches)==1 || return nothing
    effect=only(matches)
    value=local_query_observation(effects,effect,evidence.phase)
    isnothing(value) && return nothing
    return (;value,output=observed_port(effect,true),support=effect.after,witness=local_effect_key(effect))
end

function waiting_program_meters(gap)
    item=get(gap,:item,nothing)
    isnothing(item) && return ()
    return MeterBinding[p.binding for p in program_fragments(item) if p.family==:measurement && hasproperty(p,:binding)]
end

function read_adopted_program_outputs(store,cursor,item,assessment,observed,dispatch,proofs,choice,use_scope)
    readings=Dict{String,NamedTuple}()
    (isnothing(dispatch) || choice.source!=:program || !choice.control || isempty(proofs)) && return readings
    application=get(item,:program_application,nothing)
    isnothing(application) && return readings
    local_ports=get(item,:program_ports,eachindex(program_choice(item).fragments))
    fragments=program_fragments(item)
    pending=NamedTuple[]
    for (port,(slot,part)) in enumerate(zip(local_ports,fragments))
        channel=program_query(item,part)
        uses=filter(p->p.kind==:effect && p.consumer==:program && p.question==choice.question &&
            p.port==slot && p.channel==channel && p.operand==program_input(part) &&
            p.window==:final && p.phase==-1 && p.before_ref==dispatch.before && p.action==dispatch.action,proofs)
        length(uses)==1 || continue
        matches=program_bound_effects(observed,part)
        if get(assessment.assessments,channel,"unknown")=="unknown" ||
                length(matches)!=1 || !local_output_observed(observed,only(matches))
            push!(pending,(;port,part,proof=only(uses)))
        end
    end
    isempty(pending) && return readings
    evidence=read_frozen_step(store,dispatch;meter_bindings=waiting_program_meters((;item)))
    evidence.reason==:original_response || return readings
    decision=evidence.decision
    call=get(decision,"program",nothing)
    frozen=get(get(decision,"task_arbitration",Dict()),"choice",Dict())
    p=cursor.program
    !isnothing(call) && get(call,"purpose",nothing)=="execute_program" &&
        (call["definition"],call["publication"],call["training_events"],call["index"],call["use_scope"])==
            (p.definition,p.publication,p.sources,cursor.next_step,use_scope) &&
        response_digest(call["parameter_binding"])==response_digest(application) &&
        response_digest(get(decision,"adopted_proofs",()))==response_digest(proofs) &&
        (get(frozen,"source",nothing),get(frozen,"question",nothing),
            get(frozen,"control",false),get(frozen,"action",nothing))==
            ("program",choice.question,true,dispatch.action) || return readings
    if dispatch.action["id"]==6
        command=get(item,:program_command,nothing)
        !isnothing(command) && command.action==dispatch.action &&
            !isnothing(program_command_role((;command.contract,point=action_key(command.action)[2:3],
                support=semantic_hash(command.support)),evidence.source.observation,dispatch.action)) || return readings
    end
    declarations=Dict(q["query_ref"]=>q for q in get(expand_effect_declarations!(store,decision),"effect_declarations",()))
    for (;port,part,proof) in pending
        q=get(declarations,proof.query_ref,nothing)
        !isnothing(q) && q["holds"]===true && q["guard"]=="proven" &&
            response_digest(q["value"])==response_digest(part.expected) &&
            all(k->haskey(q,String(k)) && response_digest(q[String(k)])==response_digest(getproperty(proof,k)),
                (:channel,:operand,:port,:window,:phase,:before_ref,:action,:context,:qualification,
                 :definition,:definition_version,:semantic_digest)) || continue
        answer=waiting_step_port(evidence,part)
        isnothing(answer) && continue
        actual=get(assessment.actual,proof.channel,nothing)
        (isnothing(actual) || actual==answer.value) || continue
        readings[proof.query_ref]=(;port,proof.channel,answer...,phase=evidence.phase)
    end
    return readings
end

function remeasure_waiting_program!(cursor,gap,evidence;recovered_at=nothing)
    original=get(cursor.receipts,gap.event,nothing)
    evidence.reason==:original_response || return (;evidence.reason,gap.unresolved,receipt=nothing)
    !isnothing(original) && cursor.next_step==gap.step==original.step ||
        return (;reason=:original_step_unavailable,gap.unresolved,receipt=nothing)
    (;item,dispatch)=gap
    original.before==dispatch.before && original.action==dispatch.action && item.action==dispatch.action &&
        original.use_ref==program_receipt_use_ref(item) &&
        original.binding==[(program_query(item,p),p.expected) for p in program_fragments(item)] ||
        error("Waiting program ports differ from the frozen receipt")
    outputs=copy(original.verified_outputs)
    domains=copy(original.domains)
    fragments=program_fragments(item)
    checks=map(original.checks) do row
        row.result=="supported" && row.binding==:observed && haskey(outputs,row.port) && return row
        part=fragments[row.port]
        answer=waiting_step_port(evidence,part;numeric_probe=hasproperty(item,:program_numeric_probe))
        (isnothing(answer) || isnothing(row.expected)) && return row
        supported=answer.value==row.expected
        if supported
            outputs[row.port]=answer.output
            if part.family==:count
                model=program_choice(item).model.rule.effects[item.program_ports[row.port]]
                domains[part.instance]=(;model,visibility=part.visibility)
            end
        end
        result=supported ? "supported" : "refuted"
        return merge(row,(;result,binding=:observed,raw_value=answer.value,raw_effect=supported,
            prediction_agreement=result,witness=answer.witness,window=dispatch.window,phase=dispatch.phase))
    end
    unresolved=[r.query for r in checks if r.result!="supported" || r.binding!=:observed]
    command=get(item,:program_command,nothing)
    command_observed=dispatch.action["id"]!=6 || !isnothing(command) && command.action==dispatch.action &&
        get(original,:command_role,nothing)==semantic_hash([command.action,command.contract,command.support]) &&
        !isnothing(program_command_role((;command.contract,point=action_key(command.action)[2:3],
            support=semantic_hash(command.support)),evidence.source.observation,dispatch.action))
    command_observed || return (;reason=:original_command_role_unproved,unresolved,receipt=nothing)
    if any(r->r.result=="refuted",checks)
        receipt=merge(original,(;response="effect_refuted",checks,verified_outputs=outputs,domains))
        cursor.receipts[gap.event]=receipt
        cursor.binding_gap=nothing
        return (;reason=:original_result_refuted,unresolved,receipt)
    end
    application=get(item,:program_application,nothing)
    assigned=isnothing(application) ? nothing : program_output_substitution(application,outputs,gap.event)
    if isnothing(assigned) || !isempty(unresolved) || isempty(checks) || length(outputs)!=length(fragments)
        reason=isnothing(assigned) && isempty(unresolved) ? :shared_output_unproved : :original_queries_unobservable
        return (;reason,unresolved,receipt=nothing)
    end
    merge!(cursor.substitution,application.inputs,assigned)
    cursor.outputs=[outputs[i] for i in eachindex(fragments)]
    cursor.next_step+=1
    response=cursor.next_step>length(cursor.program.steps) ? "completed" : "advance"
    receipt=merge(original,(;response,checks,outputs=copy(cursor.outputs),
        verified_outputs=outputs,domains,substitution=copy(cursor.substitution)))
    isnothing(recovered_at) || (receipt=merge(receipt,(;recovered_at)))
    cursor.receipts[gap.event]=receipt
    cursor.binding_gap=nothing
    return (;reason=:original_result_observed,unresolved,receipt)
end

function frozen_program_validation(cursor,gap,evidence)
    call=get(evidence.decision,"program",nothing)
    view=get(gap.item,:program_interface,nothing)
    application=get(gap.item,:program_application,nothing)
    if isnothing(call) || isnothing(view) || isnothing(application) || view.qualified ||
            get(call,"purpose",nothing)!="test_program_interface" || get(call,"definition",nothing)!=cursor.program.definition ||
            get(call,"publication",nothing)!=cursor.program.publication ||
            get(call,"training_events",nothing)!=cursor.program.sources ||
            response_digest(get(call,"interface_read",nothing))!=response_digest(program_interface_read(view)) ||
            response_digest(get(call,"parameter_binding",nothing))!=response_digest(application)
        return nothing
    end
    (;dispatch)=gap
    served=get(get(evidence.decision,"task_arbitration",Dict()),"served",())
    scope=(;cursor.program.definition,application.interface,view.revision.version,view.domain,cell=string.(view.cell))
    for c in get(evidence.decision,"question_contracts",())
        c["source"]=="program" && c["question"] in served &&
            (c["before_ref"],c["action"])==(dispatch.before,dispatch.action) || continue
        validation=get(c,"program_validation",nothing)
        numeric=get(c,"program_numeric",nothing)
        if !isnothing(validation) && response_digest(validation)==response_digest(scope) ||
                !isnothing(numeric) && numeric==get(call,"numeric_step",nothing)
            return (;call,question=c["question"])
        end
    end
    return nothing
end

function recheck_repaired_program!(store,cursor,original)
    gap=cursor.binding_gap
    (isnothing(gap) || gap.reason!=:confirmed_waiting_observation || gap.event!=original.event) && return original
    view=get(something(gap.item,(;)),:program_interface,nothing)
    (isnothing(view) || !view.ready || view.qualified) && return original
    evidence=read_frozen_step(store,gap.dispatch;meter_bindings=waiting_program_meters(gap))
    evidence.reason==:original_response && !isnothing(frozen_program_validation(cursor,gap,evidence)) || return original
    result=remeasure_waiting_program!(cursor,gap,evidence)
    return something(result.receipt,original)
end

function recovered_program_refutation(store,cursor,gap,evidence,receipt,origin,recovered_at)
    decision=evidence.decision
    call=get(decision,"program",nothing)
    application=get(gap.item,:program_application,nothing)
    scope=get(gap,:use_scope,nothing)
    p=cursor.program
    step=p.steps[receipt.step]
    if isnothing(call) || isnothing(application) || isnothing(scope) || !haskey(step,"interface_inputs") ||
            get(call,"purpose",nothing) ∉ ("execute_program","test_program_interface") ||
            (call["definition"],call["publication"],call["index"],call["use_scope"],call["training_events"]) !=
                (p.definition,p.publication,receipt.step,scope,p.sources) ||
            response_digest(call["parameter_binding"])!=response_digest(application)
        return nothing
    end
    service=call["service_question"]
    (service[1],service[2],service[4])==(p.publication,p.definition,receipt.step) &&
        something(service[3],semantic_hash([p.publication,p.definition,receipt.event]))==origin || return nothing
    ports=[(;r.port,r.query,r.expected,value=r.raw_value) for r in receipt.checks if
        r.result=="refuted" && r.binding==:observed && r.raw_effect===false &&
        r.before==gap.dispatch.before && r.event==gap.event]
    isempty(ports) && return nothing
    choice=get(get(decision,"task_arbitration",Dict()),"choice",Dict())
    queries=NamedTuple[]
    if call["purpose"]=="execute_program" && get(choice,"source",nothing)=="program" &&
            get(choice,"control",false)===true && choice["action"]==gap.dispatch.action
        channels=Set(r.query for r in ports)
        queries=[(query_ref=q["query_ref"],channel=q["channel"]) for q in get(decision,"adopted_proofs",()) if
            q["kind"]=="effect" && q["consumer"]=="program" && q["question"]==choice["question"] &&
            q["channel"] in channels]
        sort!(queries;by=q->q.query_ref)
    end
    root=(;receipt.event,program=p.definition,p.publication,receipt.step,application.interface,use_scope=scope,
        training_event=step["event_ref"],queries,recovered_at)
    trial=isempty(queries) ? frozen_program_validation(cursor,gap,evidence) : nothing
    question=isempty(queries) ? get(something(trial,(;)),:question,nothing) : choice["question"]
    if !isnothing(question)
        path=store_path(store,"checks",gap.dispatch.command*".json")
        check=isfile(path) ? read_json(path) : Dict()
        settlement=get(check,"question_settlement",Dict())
        answering=any(r->r["question"]==question && r["status"]=="pending" && r["source"]=="program" &&
            (r["event"],r["before_ref"],r["action"])==(receipt.event,receipt.before,gap.dispatch.action),
            get(something(settlement,Dict()),"questions",()))
        answering || (question=nothing)
    end
    evidence_record=(;root,dispatch=gap.dispatch,ports,question)
    refutation=merge(evidence_record,(;digest=response_digest(evidence_record)))
    state_history=qualified_history_read(get(gap.item,:state_history,nothing))
    return (;root,cursor,judgment=receipt,original=gap.dispatch,application,state_history,refutation)
end

function recover_program_steps!(pending,selected,store,before,after,effects=nothing,groups=();programs=(),learn=true,
                                refutations=NamedTuple[])
    recovered=NamedTuple[]
    observed_at=after.event["event_id"]
    for (origin,cursor) in collect(pending)
        gap=cursor.binding_gap
        (cursor===selected || isnothing(gap) || get(gap,:reason,nothing)!=:confirmed_waiting_observation) && continue
        frozen=get(gap,:dispatch,nothing)
        evidence=read_waiting_step(store,frozen,before,after;meter_bindings=waiting_program_meters(gap))
        (;reason,unresolved,receipt)=remeasure_waiting_program!(cursor,gap,evidence;recovered_at=observed_at)
        status=:replan
        validation=nothing
        refutation=nothing
        if reason==:original_result_refuted && learn
            duty=recovered_program_refutation(store,cursor,gap,evidence,receipt,origin,observed_at)
            if !isnothing(duty)
                push!(refutations,duty)
                refutation=duty.refutation
            end
        elseif reason==:original_result_observed
            trial=learn ? frozen_program_validation(cursor,gap,evidence) : nothing
            if !isnothing(trial)
                proof=confirm_program_interface!(cursor,gap.item,receipt,frozen,trial.call,evidence.source.observation;
                    programs,recovered_at=observed_at)
                if !isnothing(proof)
                    validation=(;trial.question,proof,scope=gap.item.program_interface.revision.scope)
                    reference=(;recovered_at=observed_at,confirmation=proof.digest)
                    for (name,binding) in cursor.substitution
                        get(binding,:kind,nothing)==:step_output && binding.event==gap.event || continue
                        cursor.substitution[name]=merge(binding,reference)
                    end
                    cursor.receipts[gap.event]=merge(receipt,
                        (;recovery_confirmation=proof.digest,substitution=copy(cursor.substitution)))
                end
            end
            cursor.repair=nothing
            status=:settled
            if receipt.response=="advance" && (isnothing(effects) ||
                    transport_program_outputs!(cursor,effects,groups;frame=last(after.observation.frames))==:unresolved)
                status=:replan
                reason=:current_binding_unresolved
            else
                remember_program_prefix!(pending,cursor)
            end
        end
        if status==:replan
            cursor.binding_gap=merge(gap,(;reason=:historical_step_requires_replan,unresolved,
                recovery_reason=reason,observed_at))
        end
        result=(;origin,program=cursor.program.definition,original=gap.event,observed_at,status,reason,unresolved)
        isnothing(validation) || (result=merge(result,(;validation)))
        isnothing(refutation) || (result=merge(result,(;refutation)))
        push!(recovered,result)
    end
    return recovered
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
    version = hasproperty(item,:program_numeric_probe) ? item.program_numeric_probe.version : active_id(model)
    state = get(item,:state_history,nothing)
    learned_history = history_read_binding(state)
    material = Any[cursor.program.definition,cursor.program.publication,cursor.next_step,
        program_execution_ref(cursor),obs.game_id,obs.guid,obs.levels_completed,frame_key(last(obs.frames)),sort(obs.available_actions),
        last(history,min(length(history),width)),learned_history,action_key(item.action),version,
        [(scope_key(f),program_input(f),f.expected) for f in program_fragments(item)]]
    application=get(item,:program_application,nothing)
    revision=get(item,:program_interface,nothing)
    isnothing(application) || push!(material,application.interface)
    isnothing(revision) || push!(material,revision.revision.version)
    command = get(item,:program_command,nothing)
    isnothing(command) || push!(material,[command.contract,semantic_hash(command.support)])
    return content_hash(JSON.json(material))
end

function program_attempt_key(cursor,item,scope,state;experimental)
    p=cursor.program
    local_version=if hasproperty(item,:program_numeric_probe)
        item.program_numeric_probe.version
    elseif isnothing(get(item,:projection_contract,nothing))
        active_id(program_choice(item).model)
    else
        item.projection_contract.version
    end
    contract=semantic_hash([p.definition,p.publication,cursor.next_step,scope])
    interface=get(item,:program_interface,nothing)
    revision=isnothing(interface) ? local_version :
        semantic_hash([local_version,interface.revision.version,experimental])
    return (contract,state,revision)
end

function program_receipt_use_ref(item)
    application=get(item,:program_application,nothing)
    interface=get(item,:program_interface,nothing)
    scope=(application,isnothing(interface) ? nothing : interface.revision.version)
    numeric=get(item,:program_numeric_probe,nothing)
    return content_hash(JSON.json(isnothing(numeric) ? scope : (scope...,numeric.version)))
end

function program_receipt!(cursor,item,assessment,observed;dispatch=nothing,use_scope=nothing,original_ports=())
    event = observed.event_id
    item.action == observed.action || error("Receipt action differs from the frozen program action")
    frozen_bindings = [(program_query(item,f),f.expected) for f in program_fragments(item)]
    command = get(item,:program_command,nothing)
    command_key = isnothing(command) ? nothing : semantic_hash([command.action,command.contract,command.support])
    use_ref=program_receipt_use_ref(item)
    if haskey(cursor.receipts,event)
        old = cursor.receipts[event]
        (old.before,old.action,old.binding,get(old,:command_role,nothing),get(old,:use_ref,use_ref)) ==
            (observed.before_id,item.action,frozen_bindings,command_key,use_ref) ||
            error("Confirmed program receipt was reused under a different binding")
        return old
    end
    step = cursor.next_step
    step <= length(cursor.program.steps) || error("Receipt has no pending program step")
    checks = NamedTuple[]
    outputs = Any[]
    verified_outputs=Dict{Int,Any}()
    choice = program_choice(item)
    application=get(item,:program_application,nothing)
    if isnothing(application)
        ports=get(item,:program_ports,eachindex(choice.fragments))
        application=program_application(cursor,item,ports)
    end
    domains = Dict{String,NamedTuple}()
    for (port,index) in enumerate(get(item,:program_ports,eachindex(choice.fragments)))
        fragment = choice.fragments[index]
        query = program_query(item,fragment)
        expected = fragment.expected
        result = get(assessment.assessments,query,"unknown")
        raw_value=get(assessment.actual,query,nothing)
        reread=get(original_ports,port,nothing)
        matched = isnothing(reread) ? program_bound_effects(observed,fragment) : ()
        binding = if !isnothing(reread)
            reread.channel==query || error("Program reread used a different output port")
            raw_value=reread.value
            result=raw_value==expected ? "supported" : "refuted"
            push!(outputs,reread.output)
            result=="supported" && (verified_outputs[port]=reread.output)
            if fragment.family==:count
                domains[fragment.instance]=(model=choice.model.rule.effects[index],visibility=fragment.visibility)
            end
            :observed
        elseif hasproperty(item,:program_numeric_probe) && !isnothing(raw_value)
            output = (instance=fragment.instance,value=raw_value)
            push!(outputs,output)
            result=="supported" && (verified_outputs[port]=output)
            :observed
        elseif length(matched) != 1
            :unknown
        elseif !local_output_observed(observed,only(matched))
            :unobserved
        else
            output=observed_port(only(matched),true)
            push!(outputs,output)
            result=="supported" && (verified_outputs[port]=output)
            if fragment.family == :count
                domains[fragment.instance] = (model=choice.model.rule.effects[index],visibility=fragment.visibility)
            end
            :observed
        end
        raw_effect=isnothing(raw_value) || isnothing(expected) ? nothing : raw_value==expected
        check=(;query,expected,result,binding,raw_value,raw_effect,
            contract_kind=:sufficient,applicability=hasproperty(item,:program_probe) ? :experimental : :applicable,
            prediction_agreement=result,port,before=observed.before_id,event)
        push!(checks,isnothing(reread) ? check : merge(check,(;reread.witness,window=:final,reread.phase)))
    end
    assignments=isnothing(application) ? Dict{String,NamedTuple}() :
        program_output_substitution(application,verified_outputs,event)
    response = if item.action["id"] == 6 && (isnothing(command) || command.action != observed.action)
        "effect_query_unknown"
    elseif any(c->c.result == "refuted",checks)
        "effect_refuted"
    elseif isnothing(assignments)
        "output_binding_unproved"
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
    response in ("advance","completed") && !isnothing(application) &&
        merge!(cursor.substitution,application.inputs,assignments)
    if response in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved")
        cursor.binding_gap=(;event,step,reason=:confirmed_waiting_observation,
            unresolved=[c.query for c in checks if c.result!="supported" || c.binding!=:observed],
            observations=String[],dispatch,use_scope,
            item=isnothing(dispatch) ? nothing : Base.structdiff(item,(;forecasts=nothing)))
    end
    receipt = (;response,event,step,checks,outputs,verified_outputs,domains,before=observed.before_id,
        action=copy(item.action),binding=frozen_bindings,use_ref,
        interface=isnothing(application) ? nothing : application.interface,
        substitution=copy(cursor.substitution))
    return cursor.receipts[event] = isnothing(command_key) ? receipt : merge(receipt,(command_role=command_key,))
end

program_feedback!(cursor,item,assessment,observed) = program_receipt!(cursor,item,assessment,observed).response

struct ProgramInterfacePredicate <: MotionPredicate
    query::Dict{String,Any}
    present::Bool
end
membership_query(p::ProgramInterfacePredicate)=(kind=:interface_query,query=p.query,present=p.present)
predicate_record(p::ProgramInterfacePredicate)=membership_query(p)

struct ProgramTemplateMembership <: MotionPredicate
    template::String
    present::Bool
end

membership_query(p::ProgramTemplateMembership) = (kind=:template_membership,template=p.template,present=p.present)
predicate_record(p::ProgramTemplateMembership) = membership_query(p)
evaluate_predicate(p::ProgramTemplateMembership,frame,binding,delta,history,parts=nothing) =
    template_holds(p,program_shape_facts(frame)) ? proven : disproven
program_repair_guards(repair) = hasproperty(repair,:alternatives) ? repair.alternatives : [[c] for c in repair.conditions]

"""Use independent successful and failed inputs to derive every minimal interface conjunction."""
function program_interface_guards(positive,negative;
        search=(refs,good,bad,pool,evaluate)->search_guards(refs,good,bad,pool,evaluate;local_scopes=false))
    isdisjoint(keys(positive),keys(negative)) || return Vector{NamedTuple}[]
    refs = [sort!(collect(keys(positive)));sort!(collect(keys(negative)))]
    rows=[haskey(positive,id) ? positive[id] : negative[id] for id in refs]
    if all(r->r isa AbstractDict,rows)
        queries=unique(semantic_hash,collect(q for row in rows for q in program_conditions(row)))
        candidates=MotionPredicate[]
        for q in queries
            answers=[program_query_truth(row,q) for row in rows]
            for target in (proven,disproven)
                all(==(target),view(answers,1:length(positive))) || continue
                any(==(target==proven ? disproven : proven),view(answers,length(positive)+1:length(answers))) || continue
                push!(candidates,ProgramInterfacePredicate(q,target==proven))
            end
        end
        result=search(refs,1:length(positive),length(positive)+1:length(refs),candidates,
            (p,i)->program_condition_value(membership_query(p),rows[i]))
        return result.feasible ? [membership_query.(terms) for terms in guard_alternatives(result.atoms)] : Vector{NamedTuple}[]
    end
    facts = [Set(r isa AbstractDict ? keys(r["counts"]) : r) for r in rows]
    good = 1:length(positive)
    bad = length(positive)+1:length(refs)
    common = reduce(intersect,view(facts,good))
    absent = setdiff(reduce(union,view(facts,bad)),reduce(union,view(facts,good)))
    # Literals shared by every failed input cannot distinguish a counterexample.
    candidates = [ProgramTemplateMembership(t,true) for t in setdiff(common,reduce(intersect,view(facts,bad)))]
    append!(candidates,[ProgramTemplateMembership(t,false) for t in absent])
    result = search(refs,good,bad,candidates,(p,i)->template_holds(p,facts[i]) ? proven : disproven)
    return result.feasible ? [membership_query.(terms) for terms in guard_alternatives(result.atoms)] :
        Vector{NamedTuple}[]
end

function publish_program_interface!(program,programs,revision)
    program.interfaces[revision.interface]=revision
    for equivalent in programs
        equivalent.definition==program.definition || continue
        equivalent.interfaces[revision.interface]=revision
    end
    return revision
end

"""A failed local prediction reopens only the interface at this step."""
function reopen_program_interface!(cursor,obs,judgment,scope;
        programs=(),state_history=nothing,history=(),fit_guards=program_interface_guards,recovered_at=nothing)
    judgment.response == "effect_refuted" || return nothing
    any(c->c.result=="refuted" && get(c,:raw_effect,nothing)===false,judgment.checks) || return nothing
    stage_key=get(judgment,:interface,nothing)
    isnothing(stage_key) && return nothing
    step = cursor.program.steps[judgment.step]
    haskey(step,"interface_inputs") || return nothing
    earlier=get(cursor.program.interfaces,stage_key,nothing)
    error_queries = [c.query for c in judgment.checks if c.result == "refuted"]
    state_history=guard_command(step["action"]["id"]) ? program_history_input(state_history) : nothing
    previous_action=program_previous_action(obs,state_history,guard_input(history,step["action"]["id"]))
    failure=program_interface_snapshot(last(obs.frames);previous_action,state_history)
    origin=(;publication=cursor.program.publication,definition=cursor.program.definition,event=judgment.event)
    available=isnothing(recovered_at) ? String[] : [recovered_at]
    isnothing(recovered_at) || (origin=merge(origin,(;recovered_at)))
    facts(row)=get(row,"interface_observation",String.(row["interface_inputs"]))
    if !isnothing(earlier) && !hasproperty(earlier,:failure_inputs)
        # Earlier receipts did not store their complete predicate valuations.
        # Reuse only conjunctions already justified by those saved witnesses.
        guards = filter(terms->!all(c->program_condition_value(c,failure)==proven,terms),program_repair_guards(earlier))
        conditions = [only(terms) for terms in guards if length(terms)==1]
        failures=unique([get(earlier,:failures,[earlier.event]);judgment.event])
        version=content_hash(JSON.json((stage_key,sort(failures),guards)))
        parent=earlier.version==version ? get(earlier,:parent,nothing) : earlier.version
        cursor.repair = merge(earlier,(;interface=stage_key,version,parent,conditions,alternatives=guards,
            reads=unique([earlier.reads;judgment.event;available]),rejected_queries=unique([earlier.rejected_queries;error_queries]),
            failures,origin))
        return publish_program_interface!(cursor.program,programs,cursor.repair)
    end
    positive=Dict{String,Any}(step["event_ref"]=>facts(step))
    source_publications=Dict(step["event_ref"]=>cursor.program.publication)
    reads = unique([step["before_ref"];step["event_ref"];judgment.before;judgment.event;available;get(step,"interface_reads",String[]);
        isnothing(state_history) ? String[] : state_history.reads])
    required = recorded_effect_relation.(step["effects"])
    for p in programs
        p.definition==cursor.program.definition || continue
        length(p.steps) >= judgment.step || continue
        source = p.steps[judgment.step]
        haskey(source,"interface_inputs") && source["action"]["id"] == step["action"]["id"] || continue
        if step["action"]["id"] == 6
            left,right = recorded_program_click(step),recorded_program_click(source)
            (isnothing(left) || isnothing(right) || left.contract != right.contract) && continue
        end
        recorded_effect_relation.(source["effects"]) == required || continue
        get!(positive,source["event_ref"],facts(source))
        get!(source_publications,source["event_ref"],p.publication)
        append!(reads,get(source,"interface_reads",String[]))
        append!(reads,[source["before_ref"],source["event_ref"]])
    end
    failures = isnothing(earlier) ? Dict{String,Any}() : Dict{String,Any}(earlier.failure_inputs)
    failures[judgment.event] = failure
    guards = fit_guards(positive,failures)
    conditions = [only(terms) for terms in guards if length(terms)==1]
    old_reads = isnothing(earlier) ? String[] : earlier.reads
    old_queries = isnothing(earlier) ? String[] : earlier.rejected_queries
    events = isnothing(earlier) ? [judgment.event] : unique([earlier.failures;judgment.event])
    version=content_hash(JSON.json((stage_key,sort!(collect(keys(positive))),sort(events),guards)))
    confirmed=isnothing(earlier) ? Dict{String,NamedTuple}() : copy(get(earlier,:confirmed,Dict{String,NamedTuple}()))
    parent=isnothing(earlier) ? nothing : earlier.version==version ? get(earlier,:parent,nothing) : earlier.version
    cursor.repair = (scope=isnothing(earlier) ? scope : earlier.scope,step=judgment.step,event=first(events),
        interface=stage_key,version,conditions,alternatives=guards,reads=unique([old_reads;reads]),
        rejected_queries=unique([old_queries;error_queries]),failures=events,failure_inputs=failures,confirmed,
        origin,parent,source_publications)
    return publish_program_interface!(cursor.program,programs,cursor.repair)
end

function program_repair_offers(cursor,agenda,knowledge,obs,history,decision,coordinates,meters,remaining;
                               repair=cursor.repair,observable_successors=false)
    isnothing(repair) && return NamedTuple[]
    step = cursor.program.steps[cursor.next_step]
    target = step["action"]
    action = if target["id"] == 6
        hits = program_click_bindings(step,get(decision,:groups,());cursor)
        length(hits)==1 || return program_binding_offers(cursor,decision)
        only(hits).action
    else
        Dict{String,Int}(String(k)=>Int(v) for (k,v) in pairs(target))
    end
    offers = NamedTuple[]
    # Events collected before the current held-out scene can motivate a
    # transfer experiment. Use the same intervention identity in both stores.
    evidence = Dict(e.event_id=>e for e in values(knowledge.observations))
    for row in agenda.samples
        evidence[row.effects.event_id] = row.effects
    end
    guards = program_repair_guards(repair)
    for c in unique(collect(Iterators.flatten(guards)))
        definition = content_hash(JSON.json((cursor.program.definition,repair.scope,c)))
        g = PublicPreparation(definition,obs.levels_completed,sort(obs.available_actions),action,
            c,repair.reads,nothing)
        facts=observed_goal_relations(g,last(obs.frames),history;
            available_actions=obs.available_actions,state_history=get(decision,:state_history,nothing))
        only(facts)==proven && continue
        # Read only qualified scene projections on the normal planning path.
        plans = public_goal_offers([g],agenda,knowledge,obs,history,decision,coordinates,meters,remaining;observable_successors)
        for offer in plans
            note = merge(offer.note,Dict("scope"=>repair.scope,"step"=>repair.step,"program"=>cursor.program.definition))
            if !(note["operation"] in ("test_control_abstraction","test_joint_interface"))
                note["operation"]="repair_program_interface"
            end
            push!(offers,merge(offer,(;note,repair_cursor=cursor)))
        end
        template = if c.kind == :template_membership
            c.template
        elseif c.kind == :interface_query && c.query["kind"] == "template_membership"
            c.query["template"]
        end
        isnothing(template) && continue
        # A directly observed producer can supply a local effect without
        # promising a full successor. A new input stays experimental.
        for item in decision.ranked
            witnessed = String[]
            for source in values(evidence)
                source.action == item.action || continue
                for e in source.effects
                    local_output_observed(source,e) || continue
                    e.family in (:pigment,:translation) || continue
                    before = semantic_hash(shape_template(e.before)) == template
                    after = semantic_hash(shape_template(e.after)) == template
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
    facts=program_interface_snapshot(frame)
    return proven in program_interface_cell(cursor.repair,facts)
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
