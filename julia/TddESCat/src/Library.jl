struct LibrarySnapshot
    version::String
    entries::Vector{Dict{String,Any}}
end

LibrarySnapshot() = LibrarySnapshot("library-empty", Dict{String,Any}[])

library_version(entries) = isempty(entries) ? "library-empty" :
    "library-" * content_hash(JSON.json([entry["stable_id"] for entry in entries]))

# A frozen worker receives only the image descriptors used by its input terms
# or selected library. Unrelated publications must not introduce scalar reads.
function scoped_prediction_signature(signature,entries,programs)
    images=Set(op["symbol"] for op in signature["operators"]
        if get(get(op,"descriptor",Dict()),"kind",nothing)=="ExpectedRows")
    isempty(images) && return signature
    used=Set{String}()
    for text in programs
        union!(used,intersect(images,stitch_tokens(text)))
    end
    for entry in entries
        walk_wire(entry["definition"]["body"]) do n,_
            n["kind"]=="Call" && n["operator"] in images && push!(used,n["operator"])
        end
    end
    used==images && return signature
    return merge(signature,Dict("operators"=>[op for op in signature["operators"]
        if op["symbol"] ∉ images || op["symbol"] in used]))
end

function scoped_search_library(base, signature, programs, slots)
    registry,_ = registry_from(signature,base.entries)
    sorts = Set{String}()
    required = Set{String}()
    for program in programs
        term=decode_program(program,registry)
        union!(required,definition_dependencies(term,registry))
        walk_wire(term) do node,_
            kind = node["kind"]
            sort = kind == "Call" ? registry[node["operator"]]["output"] :
                kind == "Slot" ? slots[node["index"]+1]["sort"] : node["sort"]
            push!(sorts,sort)
        end
    end
    selected = Set(entry["stable_id"] for entry in base.entries
        if entry["definition"]["result_sort"] in sorts)
    union!(selected,required)
    entries=dependency_entries(base.entries,selected)
    return LibrarySnapshot(base.version,entries)
end

function definition_depths(entries)
    depths=Dict{String,Int}()
    by_id=Dict(entry["stable_id"]=>entry["definition"]["dependencies"] for entry in entries)
    visiting=Set{String}()
    function depth(id)
        haskey(depths,id) && return depths[id]
        id in visiting && error("Cyclic library definitions")
        push!(visiting,id)
        value=1+maximum(depth,by_id[id];init=0)
        delete!(visiting,id)
        return depths[id]=value
    end
    foreach(depth,keys(by_id))
    return depths
end

function definition_id(definition)
    material = [definition["parameter_sorts"], definition["result_sort"], wire_text(definition["body"]),
        definition["semantic_digest"]]
    return "lib_" * semantic_hash(material)
end

function registry_from(signature, entries)
    signature["schema_version"] == 3 || error("Unsupported semantic signature")
    registry = Dict{String,Any}()
    definitions = Dict{String,Any}()
    sorts = Set{String}()
    for sort in signature["sorts"]
        id = sort["id"]
        valid_id(id) && id ∉ sorts || error("Invalid or repeated semantic sort")
        if startswith(id,"rel_") || startswith(id,"prog_")
            prefix, digest = split(id,'_';limit=2)
            kind = prefix == "rel" ? "relation" : "program"
            sort["descriptor"]["kind"] == kind && digest == semantic_hash(sort["descriptor"]) ||
                error("Sort descriptor digest differs")
        elseif haskey(sort,"descriptor")
            error("Unexpected descriptor on a primitive sort")
        end
        push!(sorts,id)
    end
    for op in signature["operators"]
        name = op["symbol"]
        haskey(registry, name) && error("Duplicate operator")
        valid_id(op["semantic_version"]) && op["purity"] == "pure" && isempty(op["binder_children"]) &&
            op["read_rule"] == collect(0:length(op["inputs"])-1) &&
            all(in(sorts),op["inputs"]) && op["output"] in sorts || error("Invalid semantic operator")
        if haskey(op,"descriptor")
            name == "op_" * operator_digest(op) || error("Operator descriptor digest differs")
            desc=op["descriptor"]
            if desc["kind"]=="PureScalar"
                op["semantic_version"]=="relation-scalar-v1" &&
                    pure_scalar_ports(desc["operation"],op["inputs"])==op["output"] || error("Invalid scalar signature")
            end
        elseif startswith(name,"op_")
            error("Missing descriptor on a semantic operator")
        end
        registry[name] = op
    end
    images = [op for op in values(registry) if get(get(op,"descriptor",Dict()),"kind",nothing)=="ExpectedRows"]
    ordered = entries
    if !isempty(images)
        # The pending view exposes bodies for dependency discovery only.
        pending = copy(registry)
        for entry in entries
            name=entry["stable_id"]
            haskey(pending,name) && error("Duplicate pending definition")
            pending[name]=Dict("definition_body"=>entry["definition"]["body"])
        end
        ordered = eltype(entries)[]
        done,visiting = Set{String}(),Set{String}()
        by_id = Dict(e["stable_id"]=>e for e in entries)
        function order!(entry)
            id=entry["stable_id"]
            id in done && return
            id in visiting && error("Cyclic relation definition dependency")
            push!(visiting,id)
            for dependency in definition_dependencies(entry["definition"]["body"],pending)
                order!(by_id[dependency])
            end
            delete!(visiting,id)
            push!(done,id)
            push!(ordered,entry)
        end
        foreach(order!,entries)
    end
    for entry in ordered
        id, definition = entry["stable_id"], entry["definition"]
        id == definition_id(definition) || error("Library definition ID differs")
        check_register!(registry, definitions, id, definition)
    end
    for op in images
        validate_expected_rows_descriptor!(signature,op,registry,definitions)
    end
    return registry, definitions
end

function check_register!(registry, definitions, id, definition)
    haskey(registry, id) && error("Definition name already in use")
    all(name -> haskey(definitions, name), definition["dependencies"]) || error("Definition dependency missing")
    decode_definition(definition, registry)
    digest = definition_semantics(definition["body"],registry)
    definition["semantic_digest"] == digest || error("Definition semantic digest differs")
    registry[id] = Dict("inputs" => definition["parameter_sorts"], "output" => definition["result_sort"],
        "semantic_digest"=>digest,"definition_body"=>definition["body"])
    definitions[id] = definition
end

function rename_wire(term, names)
    term["kind"] == "Call" || return deepcopy(term)
    name = term["operator"]
    return wire_call(get(names, name, name), [rename_wire(node, names) for node in term["args"]])
end

function lambda_text(body, arity)
    function bind(term)
        kind = term["kind"]
        kind == "Param" && return "\$" * string(arity - 1 - term["index"])
        kind == "Call" || return wire_text(term)
        name = term["operator"]
        args = term["args"]
        return isempty(args) ? name : "(" * join([name; bind.(args)], " ") * ")"
    end
    return repeat("(lam ", arity) * bind(body) * repeat(")", arity)
end

function publish_library(base::LibrarySnapshot, result, manifest, signature;
                         current_version, current_evidence)
    current_version == base.version == manifest["library_base_version"] ||
        error("Library changed since the job was frozen")
    current_evidence == manifest["evidence_snapshot_id"] || error("Evidence changed since the job was frozen")
    registry, stored = registry_from(signature, base.entries)
    entries = deepcopy(base.entries)
    names = Dict{String,String}()
    for candidate in result["definitions"]
        definition = deepcopy(candidate)
        definition["body"] = rename_wire(definition["body"], names)
        definition["dependencies"] = sort!([get(names, name, name) for name in definition["dependencies"]])
        definition["pattern_text"] = wire_text(definition["body"])
        definition["closed_lambda_text"] = lambda_text(definition["body"], definition["arity"])
        definition["semantic_digest"] == definition_semantics(definition["body"],registry) ||
            error("Definition semantic digest changed during publication")
        id = definition_id(definition)
        if haskey(stored, id)
            definition_id(stored[id]) == id && stored[id]["body"] == definition["body"] ||
                error("Definition content collision")
        else
            check_register!(registry, stored, id, definition)
            push!(entries, Dict("stable_id" => id, "definition" => definition))
        end
        names[candidate["temporary_name"]] = id
    end
    version = length(entries) == length(base.entries) ? base.version : library_version(entries)
    return (snapshot=LibrarySnapshot(version, entries), names)
end

function rename_proof(proof, names)
    function rename_step(step)
        name = get(names, step["rule_id"][5:end], step["rule_id"][5:end])
        return merge(step, Dict(
            "rule_id"=>"def." * name,
            "substitution"=>[merge(arg, Dict("term"=>rename_wire(arg["term"], names)))
                for arg in step["substitution"]]))
    end
    return merge(proof, Dict(
        "left_term"=>rename_wire(proof["left_term"], names),
        "right_term"=>rename_wire(proof["right_term"], names),
        "steps"=>rename_step.(proof["steps"])))
end

function publication_from(base, checkpoint, result; current_version, current_evidence)
    accepted = publish_library(base, result, checkpoint.manifest, checkpoint.signature;
        current_version, current_evidence)
    names = accepted.names
    registry, definitions = registry_from(checkpoint.signature, base.entries)
    for candidate in result["definitions"]
        check_register!(registry, definitions, candidate["temporary_name"], candidate)
    end
    programs = [wire_text(rename_wire(decode_program(program, registry), names))
        for program in result["rewritten_programs"]]
    calls = [merge(entry, Dict(
        "definition_ref"=>get(names, entry["definition_ref"], entry["definition_ref"]),
        "argument_terms"=>[rename_wire(arg, names) for arg in entry["argument_terms"]]))
        for entry in result["calls"]]
    # The baseline comes from the e-graph extractor. The descriptor identifies
    # it separately from the costs recomputed by the Julia consumer.
    cost = Dict(k=>v for (k,v) in result["cost"] if k != "post_rewrite_baseline")
    cost["engine_reported_post_rewrite_baseline"] = result["cost"]["post_rewrite_baseline"]
    depths = definition_depths(accepted.snapshot.entries)
    new_ids = [entry["stable_id"] for entry in accepted.snapshot.entries[length(base.entries)+1:end]]
    prefixes = [
        Dict("accepted_definitions"=>count, "round_index"=>count,
            "checkpoint_sha256"=>checkpoint.checkpoint_digests[count],
            "final_total"=>checkpoint.verified[count]["cost"]["final_total"],
            "stable_definitions"=>new_ids[1:count],
            "library_dependency_depth"=>maximum((depths[entry["stable_id"]]
                for entry in accepted.snapshot.entries[1:length(base.entries)+count]); init=0))
        for count in checkpoint.policy["progress"]["accepted_definition_checkpoints"]
        if count <= length(new_ids)
    ]
    return Dict(
        "schema_version"=>1, "protocol_version"=>LEARN_PROTOCOL,
        "input_sha256"=>checkpoint.input_sha, "round_index"=>result["round_index"],
        "engine_pin"=>checkpoint.manifest["engine_pin"],
        "policy_sha256"=>checkpoint.manifest["config_file"]["sha256"],
        "library_version"=>accepted.snapshot.version, "base_version"=>base.version,
        "evidence_snapshot_id"=>current_evidence, "signature"=>checkpoint.signature,
        "slot_context"=>checkpoint.manifest["slot_context"], "library"=>accepted.snapshot.entries,
        "initial_library_count"=>length(base.entries), "new_definition_ids"=>sort!(unique!(collect(values(names)))),
        "definition_depths"=>depths, "verified_prefixes"=>prefixes,
        "source_programs"=>checkpoint.text, "origins"=>checkpoint.origins, "semantic_context"=>checkpoint.context,
        "rewritten_programs"=>programs, "calls"=>calls, "proofs"=>[rename_proof(proof, names) for proof in result["proofs"]],
        "cost"=>cost)
end

"""Make an inferred pattern a callable typed definition in the existing registry."""
function constructed_definition(pattern,sorts,result_sort,registry)
    body=decode_node(encoded_syntax(render_term(pattern)),registry,:pattern)
    arity=length(sorts)
    deps=definition_dependencies(body,registry)
    def=Dict("temporary_name"=>"fn_0","arity"=>arity,"parameter_sorts"=>sorts,
        "result_sort"=>result_sort,"parameter_reads"=>collect(0:arity-1),"body"=>body,
        "dependencies"=>deps,"pattern_text"=>wire_text(body),
        "closed_lambda_text"=>lambda_text(body,arity),"body_cost"=>string(wire_cost(body)),
        "semantic_digest"=>definition_semantics(body,registry))
    return Dict("stable_id"=>definition_id(def),"definition"=>def)
end

function output_prediction_parents(body,registry,defs;role_bound=false)
    op=registry[body["operator"]]
    parents=String[]
    get(get(op,"descriptor",Dict()),"kind",nothing)=="ExpectedRows" || return parents
    version=op["descriptor"]["layout"]["version"]
    joint=version==2
    for (i,arg) in enumerate(body["args"])
        id=get(arg,"operator","")
        haskey(defs,id) && scene_prediction_definition(defs[id],registry) || continue
        arg["args"]==[wire_parameter(role_bound ? i-1 : 0)] ||
            error("A composed prediction must read its declared before binding")
        push!(parents,id)
    end
    if joint
        length(parents)==length(body["args"]) && (role_bound || allunique(parents)) ||
            error("Joint output requires a published prediction for each declared binding")
    elseif version==3 && length(parents)>1
        allunique(parents) && length(parents)<length(body["args"]) ||
            error("A joint residual needs distinct predictions and a before relation")
    else
        length(parents)<=1 || error("Several predicted inputs require a joint output contract")
        all(id->defs[id]["result_sort"]==op["output"],parents) ||
            error("A prediction with a different header requires a joint output contract")
    end
    return parents
end

function prediction_source_rows(input,s)
    table=evaluate_relation_effect(input,Tuple.(s["rows"]),s["before"];previous_action=s["previous_action"],
        interface_rows=isnothing(s["interface_rows"]) ? nothing : Tuple.(s["interface_rows"]))
    table.enumerated && table.domain_complete && !isnothing(table.completion_ref) && !isempty(table.rows) ||
        error("A composed output escaped its parent's prediction domain")
    return sort!(collect(keys(table.rows)))
end

function prediction_parent_evidence(image,parent,samples;forecasts=nothing)
    input=merge(image,(;program=wire_text(wire_call(parent,[wire_slot(0)]))))
    changed=NamedTuple[]
    for s in samples
        rows=prediction_source_rows(input,s)
        isnothing(forecasts) || (forecasts[s["event"]]=only(rows))
        rows==[Tuple(s["expected"])] || push!(changed,(;event=s["event"],rows))
    end
    return (;definition=parent,changed)
end

"""Find a measured pair for each input, keeping all the other inputs fixed."""
function input_distinction_events(events,inputs,answers;actions=fill(nothing,length(events)),allow_missing=false)
    isempty(inputs) && return nothing
    distinctions=Vector{String}[]
    for port in eachindex(first(inputs))
        buckets=Dict{Tuple,Int}()
        found=false
        for (i,rows) in enumerate(inputs)
            key=(actions[i],Tuple(row for (j,row) in enumerate(rows) if j!=port))
            prior=get!(buckets,key,i)
            if answers[prior]!=answers[i] && inputs[prior][port]!=rows[port]
                push!(distinctions,[events[prior],events[i]])
                found=true
                break
            end
        end
        if !found
            allow_missing || return nothing
            push!(distinctions,String[])
        end
    end
    return distinctions
end

function residual_omission_witnesses(events,inputs,answers,actions)
    observed=input_distinction_events(events,inputs,answers)
    isnothing(observed) && return nothing
    controlled=input_distinction_events(events,inputs,answers;actions,allow_missing=true)
    positions=Dict(event=>i for (i,event) in pairs(events))
    case_indices=Dict(row=>i-1 for (i,row) in pairs(sort!(unique(inputs))))
    omissions=map(eachindex(observed)) do i
        same_action=!isempty(controlled[i])
        witnesses=same_action ? controlled[i] : observed[i]
        rows=[positions[event] for event in witnesses]
        cases=[case_indices[inputs[row]] for row in rows]
        action=same_action ? actions[first(rows)] : nothing
        (;column=i-1,events=witnesses,same_action,cases,action)
    end
    return (;scope="observed_residual_partition/v2",omissions)
end

function legacy_residual_minimality(minimality)
    return (;scope="observed_residual_partition/v1",
        omissions=[(;w.column,w.events,w.same_action) for w in minimality.omissions])
end

function joint_prediction_distinctions(parents,events,inputs,answers)
    witnesses=input_distinction_events(events,inputs,answers)
    isnothing(witnesses) && return nothing
    return [(;definition,events) for (definition,events) in zip(parents,witnesses)]
end

function joint_prediction_evidence(image,parents,samples;before=(),attributes=())
    inputs=[merge(image,(;program=wire_text(wire_call(parent,[wire_slot(0)])))) for parent in parents]
    events=[s["event"] for s in samples]
    rows=[Tuple(only(prediction_source_rows(input,s)) for input in inputs) for s in samples]
    answers=[Tuple(s["expected"]) for s in samples]
    readings=[(;event,rows=r) for (event,r) in zip(events,rows)]
    if isempty(before)
        distinctions=joint_prediction_distinctions(parents,events,rows,answers)
        isnothing(distinctions) && return nothing
        return (;definitions=parents,readings,distinctions)
    end
    columns=[a for a in attributes if haskey(a,"relation")]
    residual_columns=residual_before_attributes(residual_proof_sources(samples),before)
    selected=NamedTuple[]
    for col in columns
        choices=[a for a in residual_columns if parse_json(JSON.json(a.attribute))==col]
        length(choices)==1 || error("A joint residual changed its measured before column")
        push!(selected,only(choices))
    end
    context=residual_input_rows(selected,length(rows))
    joint=[(r...,c...) for (r,c) in zip(rows,context)]
    isnothing(scan_residual_cells(joint,answers,eachindex(first(joint))).conflict) || return nothing
    actions=[action_key(s["command"]) for s in samples]
    witnesses=input_distinction_events(events,joint,answers;actions)
    isnothing(witnesses) && return nothing
    distinctions=[(;definition,events=witnesses[i]) for (i,definition) in pairs(parents)]
    before_distinctions=[merge(a.attribute,(;events=witnesses[length(parents)+i])) for (i,a) in pairs(selected)]
    before_readings=[(;event,values=c) for (event,c) in zip(events,context)]
    information=input_partition_information([(event=events[i],weight=1,action=actions[i],
        old=rows[i],refined=joint[i],fine=joint[i],output=answers[i]) for i in eachindex(events)])
    information.recovered>information.tolerance || return nothing
    before_information=(;before=string(information.before),after=string(information.after),recovered=string(information.recovered))
    return (;definitions=parents,readings,distinctions,before_readings,before_distinctions,before_information)
end

residual_proof_sources(samples) = [(event=s["event"],rows=Tuple.(s["rows"]),expected=Tuple(s["expected"]),
        command=s["command"],previous_action=s["previous_action"],interface_rows=s["interface_rows"],
        numeric_scope=get(s,"numeric_scope",nothing)) for s in samples]

function verified_residual_partition(sources,attributes,residuals,partition;rewrite=nothing)
    possible=[parse_json(JSON.json(a.attribute)) for a in attributes]
    declared=partition["version"]==1 ? [partition["attribute"]] : partition["attributes"]
    selected=[findfirst(==(a),possible) for a in declared]
    !isempty(selected) && all(!isnothing,selected) && issorted(selected) && allunique(selected) ||
        error("A residual partition must use distinct readable columns")
    columns=Int[selected...]
    fine=residual_input_rows(attributes,length(sources))
    (;cells,conflict)=scan_residual_cells(fine,residuals,columns)
    isnothing(conflict) || error("A residual partition has conflicting classes")
    measured=measured_residual_partition(sources,attributes,fine,residuals,columns,cells)
    isnothing(measured) && error("A residual partition is redundant or has no shared measured correction")
    if !isnothing(rewrite) || haskey(partition,"rewrite")
        # Cases are ordered by the measured input tuples, independently of
        # graph vertex addresses. The i-th boundary vertex reads sample i.
        cases=Dict(c.values=>i for (i,c) in enumerate(measured.cases))
        memberships=Int[cases[Tuple(row[j] for j in columns)] for row in fine]
        reader=partition_reader_proof(memberships,sources,residuals,measured.cases)
        if !isnothing(rewrite)
            rewrite[]=(;version=2,graph=partition_interface_rewrite(memberships),reader)
        end
        if haskey(partition,"rewrite")
            proof=partition["rewrite"]
            proof["version"] isa Int && proof["version"] in (1,2) || error("Unknown residual rewrite")
            verify_partition_interface(proof["graph"],memberships)
            if proof["version"]==2
                canonical_bytes(proof["reader"])==canonical_bytes(reader) ||
                    error("Residual rewrite changed a source, output or withdrawal")
            elseif haskey(proof,"reader")
                error("Unversioned residual reader")
            end
        end
    end
    return measured
end

function verify_residual_image(image,partition,rebuilt)
    evidence=parse_json(JSON.json(rebuilt.input_partition))
    rebuilt.program==image.program && partition["version"]===evidence["version"] && partition["cases"]==evidence["cases"] &&
        same_input_information(partition["information"],evidence["information"]) ||
        error("A residual image changed its measured classes, information or constraint")
    minimality=rebuilt.input_partition.minimality
    if haskey(partition,"minimality")
        stored=partition["minimality"]
        expected=response_field(stored,:scope)=="observed_residual_partition/v1" ?
            legacy_residual_minimality(minimality) : minimality
        canonical_bytes(stored)==canonical_bytes(expected) ||
            error("A residual partition changed its original omission witnesses")
    end
    return minimality
end

function same_input_information(scores,expected)
    return scores isa AbstractDict && keys(scores)==keys(expected) &&
        all(k->scores[k] isa AbstractString &&
            isapprox(parse(Float64,scores[k]),parse(Float64,expected[k]);atol=1e-10),keys(expected))
end

function verify_joint_prediction_evidence(proof,evidence)
    isnothing(evidence) && return false
    recorded=get(proof,"prediction_parents",nothing)
    recorded isa AbstractDict || return false
    expected=parse_json(JSON.json(evidence))
    if haskey(expected,"before_information")
        recorded=copy(recorded)
        same_input_information(pop!(recorded,"before_information",nothing),pop!(expected,"before_information")) ||
            return false
    end
    return recorded==expected
end

function verified_before_residual_relations(image,ids,family,samples)
    measured=NamedTuple[]
    for definition in ids
        input=before_residual_vocabulary(image.signature,image.library,definition,family)
        isnothing(input) && error("A residual feature must be an executable before relation")
        readings=Dict{String,Tuple}()
        for s in samples
            evaluation=relation_effect_inputs(input,Tuple.(s["rows"]),s["before"];name=primary_output_atom(family),
                previous_action=s["previous_action"],interface_rows=isnothing(s["interface_rows"]) ? nothing : Tuple.(s["interface_rows"]))
            row=singleton_output_row(evaluate_relation(input.program,evaluation,input.signature;slots=["SceneBefore"],library=input.library))
            isnothing(row) && error("A before relation did not have one complete row at its source")
            readings[s["event"]]=row
        end
        push!(measured,(;definition,input.header,readings))
    end
    return measured
end

function verify_base_residual_partition(image,family,partition,samples;before=(),rewrite=nothing)
    sources=residual_proof_sources(samples)
    all(s->length(s.rows)==1,sources) || error("A role residual requires unambiguous source bindings")
    columns=output_columns(family)
    (;base,residuals)=base_output_residuals(family,columns,sources)
    attributes=residual_source_attributes(sources,columns;before)
    measured=verified_residual_partition(sources,attributes,residuals,partition;rewrite)
    rebuilt=residual_output_image(base,columns,measured;catalog=image)
    return verify_residual_image(image,partition,rebuilt)
end

function verify_parent_residual_partition(image,parent,partition,samples,forecasts;before=(),rewrite=nothing)
    registry,_=registry_from(image.signature,image.library)
    output=query_columns(image.signature,registry[parent]["output"])
    sources=residual_proof_sources(samples)
    attributes=residual_source_attributes(sources,output;parent,forecasts,before)
    residuals=[output_row_residual(output,forecasts[s.event],s.expected) for s in sources]
    measured=verified_residual_partition(sources,attributes,residuals,partition;rewrite)
    probe=merge(image,(;program=wire_text(wire_call(parent,[wire_slot(0)])),prediction_probe=parent))
    rebuilt=residual_output_image(probe,output,measured)
    return verify_residual_image(image,partition,rebuilt)
end

function verify_joint_residual_partition(image,parents,partition,samples,readings;before=(),rewrite=nothing)
    baseline=findfirst(==(partition["baseline"]),parents)
    isnothing(baseline) && error("A joint residual must retain its original baseline")
    registry,_=registry_from(image.signature,image.library)
    body=decode_program(image.program,registry)
    output=query_columns(image.signature,registry[body["operator"]]["output"])
    sorts=[registry[p]["output"] for p in parents]
    headers=[query_columns(image.signature,s) for s in sorts]
    headers[baseline]==output || error("A joint residual changed its baseline output type")
    sources=residual_proof_sources(samples)
    inputs=getproperty.(readings,:rows)
    selected=[a for a in residual_before_attributes(sources,before) if
        parse_json(JSON.json(a.attribute)) in partition["attributes"]]
    (;attributes,residuals)=joint_residual_inputs(headers,parents,inputs,getproperty.(sources,:expected),baseline;
        before=selected)
    measured=verified_residual_partition(sources,attributes,residuals,partition;rewrite)
    operands=[(term=registered_pattern(arg),sort=sort) for (arg,sort) in zip(body["args"][1:length(parents)],sorts)]
    rebuilt=joint_residual_image(image.signature,image.library,operands,output,headers,parents,baseline,measured)
    return verify_residual_image(image,partition,rebuilt)
end

function verify_joint_effect_sources(row,evidence,signature,entries,registry,defs,published_outputs)
    definition=defs[row["stable_id"]]
    body=definition["body"]
    op=registry[body["operator"]]
    slots=definition["parameter_sorts"]
    role_bound=length(slots)>1
    parents=output_prediction_parents(body,registry,defs;role_bound)
    length(parents)>=2 && parents==evidence["definitions"] && all(in(published_outputs),parents) &&
        slots==fill("SceneBefore",role_bound ? length(parents) : 1) &&
        all(iszero,row["ports"]) && occursin(r"^[a-f0-9]{64}\z",evidence["certificate"]) ||
        error("Joint effect lacks its published source predictions")
    columns=reduce(vcat,[query_columns(signature,s) for s in op["inputs"]])
    layout=op["descriptor"]["layout"]
    constraint=layout["constraint"]
    yes=get(get(registry,constraint["operator"],Dict()),"descriptor",Dict())
    query_columns(signature,op["output"])==columns && layout["head"]==wire_parameter.(0:length(columns)-1) &&
        isempty(constraint["args"]) && get(yes,"kind",nothing)=="PureScalar" && yes["operation"]=="true" ||
        error("Joint effect must retain the original parent output columns")
    samples=evidence["samples"]
    [s["event"] for s in samples]==collect(row["events"]) || error("Joint effect changed its shared source events")
    call=wire_call(row["stable_id"],wire_slot.(0:length(slots)-1))
    used=construction_vocabulary(signature,entries,[call])
    atom_names(vocabulary)=sort!([op["descriptor"]["layout"]["name"] for op in vocabulary.signature["operators"]
        if get(get(op,"descriptor",Dict()),"kind",nothing)=="Atom"])
    providers=if role_bound
        [(i-1,name) for (i,parent) in enumerate(parents) for name in
            atom_names(construction_vocabulary(signature,entries,[wire_call(parent,[wire_slot(i-1)])]))]
    else
        [(-1,name) for name in atom_names(used)]
    end
    image=(;used...,program=wire_text(call),role_slots=role_bound ? length(slots) : 0)
    for sample in samples
        [(get(r,"slot",-1),r["name"]) for r in sample["inputs"]]==providers ||
            error("Joint effect changed its original input providers")
        inputs=map(sample["inputs"]) do r
            input=(;name=r["name"],rows=Tuple.(r["rows"]),complete=r["complete"])
            haskey(r,"slot") ? merge((slot=r["slot"],),input) : input
        end
        singleton_output_row(execute_joint_output(image,inputs,sample["before"]))==Tuple(sample["row"]) ||
            error("Joint effect does not reproduce its original output tuple")
    end
    return true
end

function verify_constructed_sources(rows,signature,entries;methods=(),guard_reader=nothing)
    registry,defs=registry_from(signature,entries)
    heads=Dict((row["stable_id"],row["typed_evidence"]["evidence_ref"])=>row for row in rows if haskey(row,"typed_evidence"))
    published_outputs=Set(first(key) for key in keys(heads))
    # A validation call has exactly one signature and registry. Only reuse
    # an identical replay inside that call. Keep the publications separate
    # and check each certificate, including those of mathematical aliases.
    replays=Dict{Tuple{String,Tuple},Vector{NamedTuple}}()
    for row in rows
        id=row["stable_id"]
        def=defs[id]
        allunique(row["events"]) && length(row["events"])>=2 || error("Missing distinct construction evidence")
        n=length(row["events"])
        all(length(row[k])==n for k in ("inputs","substitutions","slot_sorts","ports")) ||
            error("Incomplete construction provenance")
        shared=false
        if haskey(row,"joint_evidence")
            evidence=row["joint_evidence"]
            group=get!(Vector{NamedTuple},replays,(id,Tuple(row["events"])))
            replay=(events=row["events"],ports=row["ports"],inputs=row["inputs"],
                substitutions=row["substitutions"],sorts=row["slot_sorts"],
                parents=evidence["definitions"],samples=evidence["samples"])
            shared=any(prior->same_joint_definition(prior,replay),group)
            if shared
                occursin(r"^[a-f0-9]{64}\z",evidence["certificate"]) ||
                    error("Joint effect lacks its published source predictions")
                count_work!("joint_source_reuses")
            else
                verify_joint_effect_sources(row,evidence,signature,entries,registry,defs,published_outputs)
                count_work!("joint_source_replays")
                push!(group,replay)
            end
        end
        if haskey(row,"derived_head")
            h=row["derived_head"]
            parent=heads[(h["output"],h["evidence_ref"])]
            !any(k->haskey(parent["typed_evidence"],k),("input_partition","prediction_parent","prediction_parents")) ||
                error("A conditioned output cannot publish its head without the input constraint")
            defn=defs[h["output"]]
            layout=registry[defn["body"]["operator"]]["descriptor"]["layout"]
            cols=Int.(h["columns"])
            head=layout["head"][h["port"]]
            allunique(cols) && issorted(cols) && def["body"]==construction_scalar_head(head,cols) &&
                def["parameter_sorts"]==layout["parameter_sorts"][cols.+1] && row["events"]==parent["events"] ||
                error("Published scalar is not a bound head of its measured output")
        end
        if haskey(row,"typed_evidence")
            proof=parse_json(JSON.json(row["typed_evidence"]))
            proof["structure"]["definition"]["stable_id"]==id &&
                semantic_hash(proof["samples"])==proof["evidence_ref"] &&
                [r["event"] for r in proof["samples"]]==collect(row["events"]) ||
                error("Typed source evidence does not match the published definition")
            expr=proof["structure"]
            image=(signature=expr["signature"],library=expr["library"],program=expr["row_program"])
            parents=output_prediction_parents(def["body"],registry,defs)
            partition=get(proof,"input_partition",nothing)
            version=proof["version"]
            (version===1 || (version===2 || version===3) && !isnothing(partition) && haskey(partition,"minimality")) &&
                (version===3)==(!isnothing(partition) && haskey(partition,"rewrite")) &&
                (version!==3 || get(partition["minimality"],"scope",nothing)=="observed_residual_partition/v2") ||
                error("Typed source evidence lacks its required residual omission witnesses")
            measured_before=!isnothing(partition) && partition["version"] in (6,7)
            layout=registry[def["body"]["operator"]]["descriptor"]["layout"]
            (layout["version"]==3)==measured_before || error("A residual prediction changed its unique before binding contract")
            before=()
            if measured_before
                ids=sort!(unique(a["relation"] for a in partition["attributes"] if haskey(a,"relation")))
                !isempty(ids) && get(expr,"before_relations",nothing)==ids && all(haskey(defs,id) for id in ids) &&
                    all(in(def["dependencies"]),ids) || error("A residual partition changed its published before definitions")
                before=verified_before_residual_relations(image,ids,Symbol(expr["family"]),proof["samples"])
            end
            if length(parents)>1
                all(in(published_outputs),parents) || error("Joint output lacks a parent's source evidence")
                (isnothing(partition) || partition["version"] in (4,7)) && !haskey(proof,"prediction_parent") ||
                    error("A joint output claimed an unrelated residual proof")
                attributes=measured_before ? partition["attributes"] : ()
                evidence=joint_prediction_evidence(image,parents,proof["samples"];before,attributes)
                verify_joint_prediction_evidence(proof,evidence) ||
                    error("Joint output must reproduce the measured distinction of each parent")
                isnothing(partition) || verify_joint_residual_partition(image,parents,partition,proof["samples"],
                    evidence.readings;before)
            elseif isempty(parents)
                !haskey(proof,"prediction_parents") || error("Output claimed a joint prediction it did not call")
                !haskey(proof,"prediction_parent") || error("Output claimed a prediction it did not call")
                (isnothing(partition) || partition["version"] in (1,2,5,6)) || error("A parent residual partition has no parent")
                if !isnothing(partition) && (partition["version"] in (5,6) || haskey(partition,"minimality"))
                    verify_base_residual_partition(image,Symbol(expr["family"]),partition,proof["samples"];before)
                end
            else
                parent=only(parents)
                !haskey(proof,"prediction_parents") || error("Output claimed a joint prediction it did not call")
                parent in published_outputs || error("Composed output lacks its parent's source evidence")
                (isnothing(partition) || partition["version"] in (3,5,6)) || error("A composed residual partition changed its baseline")
                forecasts=isnothing(partition) ? nothing : Dict{String,Tuple}()
                evidence=prediction_parent_evidence(image,parent,proof["samples"];forecasts)
                !isempty(evidence.changed) &&
                    get(proof,"prediction_parent",nothing)==parse_json(JSON.json(evidence)) ||
                    error("Composed output did not verify a changed parent prediction")
                isnothing(partition) || verify_parent_residual_partition(image,parent,partition,proof["samples"],forecasts;before)
            end
            for r in proof["samples"]
                t=evaluate_relation_effect(image,Tuple.(r["rows"]),r["before"];previous_action=r["previous_action"],
                    interface_rows=isnothing(r["interface_rows"]) ? nothing : Tuple.(r["interface_rows"]))
                !isnothing(t.completion_ref) && t.domain_complete && t.enumerated &&
                    Set(keys(t.rows))==Set([Tuple(r["expected"])]) || error("Typed source image differs")
            end
        end
        for gap in get(row,"residual_sources",())
            i=findfirst(==(gap["consumer_event"]),row["events"])
            !isnothing(i) && gap["event"]!=gap["consumer_event"] && gap["port"]==row["ports"][i] &&
                gap["port"]>0 && gap["status"]=="supported" && !isempty(gap["points"]) &&
                length(gap["queries"])==length(gap["points"]) && allunique(gap["queries"]) ||
                error("Residual-derived port lost its independent source")
        end
        shared && continue
        for (text,args,slots) in zip(row["inputs"],row["substitutions"],row["slot_sorts"])
            call=wire_call(id,[decode_program(a,registry) for a in args])
            original=decode_program(text,registry)
            wire_sort(call,registry;slots)==def["result_sort"] && instantiate_wire(def["body"],call["args"])==original &&
                expand_library_term(call,defs)==expand_library_term(original,defs) ||
                error("Constructed definition does not reproduce its original typed source")
        end
    end
    verify_construction_methods(rows,signature,registry,defs,methods;guard_reader)
    return true
end

guard_method_header(inputs,result,domain,connectivity) =
    "guard_"*semantic_hash([inputs,result,domain,connectivity])
guard_method_source_identity(row) =
    semantic_hash([row["stable_id"],row["guard_certificate"],row["events"],row["ports"]])

function guard_certificate_reader(directory)
    packets=Dict{String,Any}()
    return function (ref)
        get!(packets,ref) do
            occursin(r"^[a-f0-9]{64}\z",ref) || error("Invalid guard certificate identity")
            packet=read_json(joinpath(directory,"constructed",ref*".json"))
            packet["certificate_sha256"]==ref && semantic_hash(packet["certificate"])==ref ||
                error("Construction method changed its guard certificate")
            return packet
        end
    end
end

function guard_omission_events(comparisons,position,pair;width=2)
    pair isa AbstractVector && length(pair)==width || error("A guard repair needs one omission per argument")
    events=String[]
    for index in pair
        strict_integer(index) && checkbounds(Bool,comparisons,index) || error("Invalid guard omission")
        c=comparisons[index]
        c["verdict"]=="disproven" && !isnothing(c["witnesses"][position]) ||
            error("A guard repair did not exclude its original negative")
        push!(events,c["event_ref"])
    end
    return events
end

"""Rebuild the extra conditions from the frozen role incidence and original
comparison indices. The public auditor separately rereads both arms on pixels."""
function verify_guard_repair_cover(certificate,candidate,position,row)
    proof=row["repair_cover"]
    proof["version"]===1 && length(row["parents"])==1 || error("Invalid guard repair cover")
    comparisons=certificate["comparison"]
    connectivity=candidate["connectivity"]
    view=only(r["view"] for r in certificate["incidence_views"] if r["connectivity"]==connectivity)
    view["objects"]==collect(eachindex(comparisons)) && view["attributes"]==collect(0:15) &&
        length(view["rows"])==length(comparisons) || error("Guard repair changed its observed domain")
    positive=findall(r->r["verdict"]=="proven",comparisons)
    negative=findall(r->r["verdict"]=="disproven",comparisons)
    counts=map(view["rows"]) do text
        length(text)==16 && all(c->c in ('0','1'),text) ? [Int(c=='1') for c in text] : nothing
    end
    missed=Set(proof["negative"])
    primary=[i in missed || i in positive ? proven : disproven for i in eachindex(comparisons)]
    rebuilt=guard_repair_cover(primary,counts,positive,negative,i->comparisons[i]["event_ref"])
    !isnothing(rebuilt) && canonical_bytes(rebuilt)==canonical_bytes(proof) &&
        row["omissions"]==[rebuilt.omit_parent,first(rebuilt.negative)] ||
        error("Guard repair changed its first counterexample or minimal extra conditions")
    selected=rebuilt.columns[rebuilt.cover.selected]
    positions=[rebuilt.omit_parent;getproperty.(rebuilt.cover.deletion,:source)]
    allunique(guard_omission_events(comparisons,position,positions;width=length(selected)+1)) ||
        error("Guard repair repeated a condition witness")
    signature=Dict{String,Any}("sorts"=>Any[],"operators"=>Any[])
    right=repair_condition_query!(signature,connectivity,selected)
    wire=candidate["entry"]["definition"]["body"]
    trace=row["trace"]
    trace["args"][1]["kind"]=="ApplyMethod" && trace["args"][2]==wire["args"][2] &&
        wire["operator"]==right.term.name &&
        render_term(right.term)==wire_text(instantiate_wire(wire["args"][2],[wire_slot(0)])) ||
        error("Guard repair changed its parent, role join, or learned condition order")
    return proof
end

"""Identify a first-generated parent repaired by a necessary two-input join.

Older traces, aliases and post-hoc compression may justify syntax savings,
but cannot supply an observed repair. The two omitted arguments must expose
different false positives on the actual comparison domain.
"""
function guard_repair_source(certificate,candidate,position)
    use=get(candidate,"construction_method",nothing)
    isnothing(use) && return nothing
    origin=get(use,"generation",nothing)
    isnothing(origin) && return nothing
    origin["kind"]=="method_composition" || return nothing
    history=certificate["guard_generation"]
    order=origin["order"]
    proposals=history["proposals"]
    row=proposals[order]
    haskey(row,"omissions") || return nothing
    scope=history["scope"]
    scope isa String || return nothing
    trace=use["term"]
    wire=candidate["entry"]["definition"]["body"]
    row["kind"]=="method_composition" && row["outcome"]=="supported" &&
        row["order"]==row["first"]==origin["first"]==order &&
        row["trace"]==trace && row["program"]==content_hash(candidate["program"]) &&
        trace["kind"]=="Call" && trace["operator"]==wire["operator"] &&
        length(trace["args"])==length(wire["args"])==length(row["omissions"])==2 &&
        history["port"]==use["port"] || error("Guard repair lost its actual composition")
    events=guard_omission_events(certificate["comparison"],position,row["omissions"])
    allunique(events) || return nothing
    slots=findall(a->a["kind"]=="ApplyMethod",trace["args"])
    !isempty(slots) && length(slots)==length(row["parents"]) || error("Guard repair lost its parent calls")
    for (slot,prior) in zip(slots,row["parents"])
        strict_integer(prior) && 0<prior<order || error("Guard parent followed its repair")
        parent=proposals[prior]
        original=wire_text(instantiate_wire(wire["args"][slot],[wire_slot(0)]))
        parent["kind"]=="first_generation" && parent["order"]==parent["first"]==prior &&
            parent["outcome"]=="counterexample" && parent["trace"]==trace["args"][slot] &&
            parent["program"]==content_hash(original) && parent["connectivity"]==row["connectivity"] &&
            parent["counterexample"]["index"]==row["omissions"][3-slot] &&
            parent["counterexample"]["observed"]=="proven" ||
            error("Guard repair did not remedy a first-generated parent's failure")
    end
    repair=Dict{String,Any}("scope"=>scope,"port"=>use["port"],"order"=>order,
        "parents"=>row["parents"],"omissions"=>events)
    if haskey(row,"repair_cover")
        repair["repair_cover"]=verify_guard_repair_cover(certificate,candidate,position,row)
    end
    return repair
end

function guard_method_source(row,guard_reader)
    cert=get(row,"guard_certificate",nothing)
    (isnothing(guard_reader) || isnothing(cert)) && return nothing
    packet=guard_reader(cert)
    certificate=packet["certificate"]
    candidates=certificate["candidates"]
    position=findfirst(c->c["entry"]["stable_id"]==row["stable_id"],candidates)
    isnothing(position) && error("Guard publication lacks its original query")
    candidate=candidates[position]
    def=candidate["entry"]["definition"]
    haskey(candidate,"composition") && !all(==(candidate["composition"]["port"]),row["ports"]) &&
        error("Guard method changed its original effect port")
    all(==(candidate["program"]),row["inputs"]) ||
        error("Guard method changed its original program")
    compared=unique(r->r["event_ref"],filter(r->r["verdict"] in ("proven","disproven") &&
        !isnothing(r["witnesses"][position]),certificate["comparison"]))
    [r["event_ref"] for r in compared]==row["events"] &&
        length(unique(r["verdict"] for r in compared))==2 ||
        error("Guard method lacks its actual positive and negative comparisons")
    params=def["parameter_sorts"]
    header=guard_method_header(params,def["result_sort"],get(certificate,"count_domain",nothing),candidate["connectivity"])
    use=get(candidate,"construction_method",nothing)
    use==get(row,"guard_method_application",nothing) || error("Guard publication changed its method application")
    isnothing(use) || all(==(use["port"]),row["ports"]) || error("Guard method changed its effect port")
    wires=[def["body"]]
    traces=isnothing(use) ? wires : [use["term"]]
    roots=isnothing(use) ? Set{Int}() : Set([1])
    refs=[cert;get(get(candidate,"composition",Dict()),"certificates",())...]
    reads=sort!(unique!([r[k] for ref in refs for r in guard_reader(ref)["certificate"]["comparison"]
        for k in ("event_ref","before_ref")]))
    ref=guard_method_source_identity(row)
    repair=guard_repair_source(certificate,candidate,position)
    generation=get(certificate,"guard_generation",nothing)
    return (;ref,question=cert,header,reads,wires,traces,roots,params,repair,generation,
        position,comparisons=certificate["comparison"],
        lengths=[ncodeunits(canonical_bytes(only(traces)))],guard_use=use)
end

include("ConstructionSupports.jl")

function method_source(row,signature,registry;guard_reader=nothing)
    proof=get(row,"typed_evidence",nothing)
    isnothing(proof) && return guard_method_source(row,guard_reader)
    entry=proof["structure"]["definition"]
    op=registry[entry["definition"]["body"]["operator"]]
    layout=op["descriptor"]["layout"]
    columns=[column for sort in op["inputs"] for column in query_columns(signature,sort)]
    header=query_sort!(Dict("sorts"=>Any[]),columns)
    wires=[layout["head"];[layout["constraint"]]]
    traces=copy(wires)
    roots=Set{Int}()
    supports=Dict{Int,Any}()
    for application in get(proof,"method_applications",())
        root=application["root"]
        strict_integer(root) && checkbounds(Bool,traces,root) && root ∉ roots ||
            error("Construction method changed its published output port")
        traces[root]=application["term"]
        isempty(construction_method_calls(traces[root])) && error("Missing construction method invocation")
        if haskey(application,"supports")
            chosen=application["supports"]
            chosen isa AbstractDict && !isempty(chosen) && all(in(construction_method_calls(traces[root])),keys(chosen)) ||
                error("Construction method support has no corresponding invocation")
            supports[root]=chosen
        end
        push!(roots,root)
    end
    ref=semantic_hash([row["stable_id"],proof["question"],proof["evidence_ref"],get(proof,"catalog",nothing),
        get(proof["structure"],"role_layout",nothing),get(proof,"method_applications",())])
    return (;ref,question=proof["question"],header,reads=typed_publication_training_reads(proof),
        wires,traces,roots,supports,params=first.(columns),lengths=[ncodeunits(canonical_bytes(trace)) for trace in traces],guard_use=nothing)
end

# Lower bound from three method identifiers, one ordered header and two
# source identifiers in any selected definition and its two invocations.
const MINIMUM_CONSTRUCTION_METHOD_LENGTH=3*(length("method_")+64)+length("rel_")+3*64

guard_source_width(source) = haskey(source,"repair_cover") ? length(source["repair_cover"]["cover"]["selected"]) : 0

function guard_repair_width(method)
    a,b=method["repair"]["sources"]
    width=guard_source_width(a)
    width==guard_source_width(b) && (width==0 || 2<=width<=16) ||
        error("Guard repair changed the arity of its learned conditions")
    return width
end

function paired_guard_repair(left,right)
    a,b=get(left,:repair,nothing),get(right,:repair,nothing)
    (isnothing(a) || isnothing(b) || a["port"]!=b["port"] || a["scope"]==b["scope"]) && return nothing
    guard_source_width(a)==guard_source_width(b) || return nothing
    return Dict{String,Any}("version"=>1,"sources"=>[a,b])
end

function verify_guard_repair_use(source,ids,methods)
    generation=source.generation
    for id in ids
        lineage=guard_repair_dependencies(methods[id],methods)
        isempty(lineage) && continue
        policy=generation["repairs"]
        policy["version"]===1 && policy["lineage"][id]==lineage && id in generation["available"] &&
            generation["port"]==source.guard_use["port"] &&
            independent_guard_repair(lineage,methods,generation["scope"],generation["port"]) &&
            all(r->r["method"] ∉ lineage,policy["failures"]) ||
            error("Guard repair has a withdrawn or ineligible ancestor")
    end
    use=source.guard_use
    origin=get(use,"generation",Dict())
    if !isempty(origin)
        proposal=generation["proposals"][origin["order"]]
        get(proposal,"joint_binding",nothing)==get(origin,"joint_binding",nothing) ||
            error("Guard application changed its joint replacement position")
    end
    direct=get(origin,"kind",nothing)=="first_generation" && use["term"]["kind"]=="ApplyMethod" &&
        haskey(methods[use["term"]["method"]],"repair")
    direct==haskey(origin,"repair_transfer") || error("Guard changed its original repair attribution")
    direct || return
    proposal=generation["proposals"][origin["order"]]
    transfer=origin["repair_transfer"]
    pair=transfer["omissions"]
    width=guard_repair_width(methods[use["term"]["method"]])
    conditions=get(transfer,"condition_omissions",nothing)
    version=width==0 ? 1 : 2
    witnessed=!isnothing(pair) && (width==0 || !isnothing(conditions))
    proposal["outcome"]=="supported" && proposal["trace"]==use["term"] && proposal["kind"]=="first_generation" &&
        proposal["order"]==proposal["first"]==origin["first"]==origin["order"] &&
        proposal["repair_transfer"]==transfer && transfer["version"]===version &&
        haskey(transfer,"condition_omissions")==(!iszero(width)) &&
        transfer["status"]==(witnessed ? "witnessed" : "unproven") &&
        (isnothing(pair) || allunique(guard_omission_events(source.comparisons,source.position,pair))) ||
        error("Guard transfer lost its independent omission witnesses")
    if !isnothing(conditions)
        allunique(guard_omission_events(source.comparisons,source.position,conditions;width=width+1)) &&
            (isnothing(pair) || first(conditions)==first(pair)) ||
            error("Guard transfer lost a condition omission witness")
    end
end

function learn_construction_method(left,lport,right,rport,registry,methods)
    before=left.lengths[lport]+right.lengths[rport]
    repair=paired_guard_repair(left,right)
    !isnothing(repair) || before>MINIMUM_CONSTRUCTION_METHOD_LENGTH || return nothing
    left.header==right.header && left.question!=right.question && isempty(intersect(left.reads,right.reads)) || return nothing
    l,r=left.traces[lport],right.traces[rport]
    candidate=anti_unify_construction_calls(l,r,registry,methods)
    isnothing(candidate) && return nothing
    parameters,body=candidate.parameters,candidate.body
    parents=construction_method_calls(body)
    if !isnothing(repair)
        # A direct call through another name does not change the procedure.
        !isempty(parents) && body["kind"]=="Call" && body["operator"] isa String &&
            registry[body["operator"]]["descriptor"]["kind"]=="Join" || return nothing
    end
    paths=construction_parent_supports(left,lport,right,rport,parents,methods)
    reads=sort!(unique!([left.reads;right.reads;[r for path in paths for r in path["reads"]]]))
    questions=sort!(unique!([left.question;right.question;[q for path in paths for q in path["questions"]]]))
    result=wire_sort(left.wires[lport],registry;params=left.params)
    wire_sort(right.wires[rport],registry;params=right.params)==result || return nothing
    id="method_"*semantic_hash([left.header,result,parameters,body])
    sources=[Dict("row"=>left.ref,"root"=>lport),Dict("row"=>right.ref,"root"=>rport)]
    method=Dict{String,Any}("id"=>id,"header"=>left.header,"parameters"=>parameters,"body"=>body,"result"=>result,
        "sources"=>sources,"reads"=>reads,"questions"=>questions)
    startswith(left.header,"guard_") && (method["bindings"]=[candidate.lvalues,candidate.rvalues])
    isnothing(repair) || (method["repair"]=repair)
    for (source,port,operators) in ((left,lport,candidate.lvalues),(right,rport,candidate.rvalues))
        expand_construction_calls(body,methods,registry,source.header,operators)==source.wires[port] || return nothing
    end
    # Charge a shared definition, its source proof and both actual bindings.
    # This compares description length over this pair, not online run time.
    after=ncodeunits(canonical_bytes(method))+sum(ops->ncodeunits(canonical_bytes(construction_method_call(id,ops))),
        (candidate.lvalues,candidate.rvalues))
    # The signed difference is only for ordering proposals. A witnessed repair
    # can enter the ordinary generator even when it made the encoding longer.
    return after<before || !isnothing(repair) ? (;method,saved=before-after) : nothing
end

function verify_guard_binding_ports(generation,methods,registry)
    (isnothing(generation) || !haskey(generation,"joint_bindings")) && return
    record=generation["joint_bindings"]
    record["version"]===1 || record["version"]===2 || error("Unknown joint guard binding version")
    for block in record["blocks"]
        id=block["method"]
        method=methods[id]
        options=block["options"]
        identity=guard_joint_identity(generation["scope"],generation["port"],id,method["bindings"],options)
        block["identity"]==identity && method["bindings"]==block["sources"] &&
            length(method["parameters"])==length(options)>1 && id in generation["available"] &&
            all(names->!isempty(names) && issorted(names) && allunique(names),options) ||
            error("Joint guard changed its operator vocabulary")
        for (names,parameter) in zip(options,method["parameters"]), name in names
            op=registry[name]
            op["inputs"]==parameter["inputs"] && op["output"]==parameter["output"] ||
                error("Joint guard changed an original method port")
        end
        previous,work,position=block["previous"],block["work"],block["position"]
        all(strict_integer,(previous,work,position)) && work>0 && 0<=previous<=position &&
            position==length(block["attempted"])>0 && position-previous<=work &&
            (block["exhausted"]===true || block["exhausted"]===false && position-previous==work) ||
            error("Joint guard binding frontier changed its position")
        record["version"]==2 || continue
        schedules=filter(s->get(s,"joint",false) && s["method"]==id,generation["search"]["schedules"])
        suffix=previous+1:position
        order=if isempty(schedules)
            collect(suffix)
        else
            schedule=only(schedules)
            schedule["attempted"]==block["attempted"][suffix] &&
                sort(schedule["order"])==collect(1:position-previous) ||
                error("Joint guard preference escaped its new bindings")
            previous .+ schedule["order"]
        end
        for (i,attempt) in enumerate(block["attempted"])
            iszero(attempt) && continue
            proposal=generation["proposals"][attempt]
            serial=i<=previous ? i : order[i-previous]
            proposal["trace"]["method"]==id && proposal["joint_binding"]==
                Dict("kind"=>(i<=previous ? "recheck" : "new"),"position"=>serial) ||
                error("Joint guard changed an existing binding into a new proposal")
        end
    end
end

function verify_construction_methods(rows,signature,registry,definitions,methods;guard_reader=nothing)
    if isempty(methods) && all(row->!haskey(get(row,"typed_evidence",Dict()),"method_applications") &&
            !haskey(row,"guard_method_application"),rows)
        return true
    end
    guards=Set(s["row"] for m in methods if startswith(m["header"],"guard_")
        for path in construction_paths(m) for s in path["sources"])
    revealed=Dict{String,Any}()
    checked_domains=Set{String}()
    source_rows=Dict{String,NamedTuple}()
    pending=Dict{String,Vector{Any}}()
    claimed=Set{Tuple{String,Int}}()
    for published in methods, (ordinal,method) in enumerate(construction_derivations(published))
        length(method["sources"])==2 || error("Construction method lacks its two source traces")
        for source in method["sources"]
            key=(source["row"],source["root"])
            key ∉ claimed || error("A construction trace contributes savings to two methods")
            push!(claimed,key)
        end
        push!(get!(Vector{Any},pending,last(method["sources"])["row"]),(ordinal,method))
    end
    for row in rows
        needed=haskey(row,"guard_method_application") ||
            haskey(row,"guard_certificate") && guard_method_source_identity(row) in guards
        source=method_source(row,signature,registry;guard_reader=needed ? guard_reader : nothing)
        haskey(row,"guard_method_application") && isnothing(source) &&
            error("Construction method lacks its original guard publication")
        isnothing(source) && continue
        if startswith(source.header,"guard_")
            before_guard_method_wire(only(source.wires),signature,registry,definitions) ||
                error("Construction method source escaped its original before-relation language")
        end
        for root in source.roots
            trace=source.traces[root]
            ids=construction_method_calls(trace)
            selected=haskey(source,:supports) ? get(source.supports,root,()) : ()
            for id in ids
                method=revealed[id]
                all(path->source.question ∉ path["questions"] && isdisjoint(source.reads,path["reads"]),
                    construction_paths(method)) ||
                    error("Construction method used its own source evidence")
                construction_support(method,selected)
            end
            expanded=expand_construction_calls(trace,revealed,registry,source.header)
            expanded==source.wires[root] || error("Construction method does not recreate its published query")
            if isnothing(source.guard_use)
                expected_scalar_dependencies([expanded],source.params,registry,definitions)
            else
                isempty(ids) && error("Guard proof lacks its method call")
                verify_guard_repair_use(source,ids,revealed)
                if source.question ∉ checked_domains
                    verify_guard_binding_ports(source.generation,revealed,registry)
                    push!(checked_domains,source.question)
                end
                reads=sort!(unique!([r for id in ids for r in revealed[id]["reads"]]))
                source.guard_use["reads"]==reads || error("Guard method changed its source dependencies")
                before_guard_method_wire(expanded,signature,registry,definitions) ||
                    error("Guard method expanded outside its before-relation language")
            end
        end
        source_rows[source.ref]=source
        for (ordinal,method) in pop!(pending,source.ref,())
            left,right=method["sources"]
            prior=source_rows[left["row"]]
            checked=learn_construction_method(prior,left["root"],source,right["root"],registry,revealed)
            !isnothing(checked) && canonical_bytes(checked.method)==canonical_bytes(method) ||
                error("Construction method does not reconstruct its source traces")
            id=method["id"]
            if ordinal==1
                haskey(revealed,id) && error("Duplicate construction method")
                revealed[id]=method
            else
                haskey(revealed,id) && ordinal==length(get(revealed[id],"support_paths",()))+2 ||
                    error("Construction proof changed its publication order")
                revealed[id]=add_construction_path(revealed[id],method)
            end
        end
    end
    isempty(pending) || error("Construction method lacks its original typed publication")
    return true
end

function extend_construction_methods(old,rows,first_new,signature,entries;guard_reader=nothing)
    methods=collect(Dict{String,Any},old)
    any(i->haskey(rows[i],"typed_evidence") || haskey(rows[i],"guard_certificate"),first_new:length(rows)) || return methods
    read_guards=any(i->haskey(rows[i],"guard_certificate"),first_new:length(rows))
    registry,_=registry_from(signature,entries)
    known=Dict(method["id"]=>method for method in methods)
    positions=Dict(m["id"]=>i for (i,m) in enumerate(methods))
    claimed=Set{Tuple{String,Int}}((s["row"],s["root"]) for m in methods for path in construction_paths(m)
        for s in path["sources"])
    sources=Dict{Tuple{String,String},Vector{Tuple{NamedTuple,Int}}}()
    function shape(trace)
        kind=trace["kind"]
        if kind=="Call"
            op=registry[trace["operator"]]
            return [kind,op["inputs"],op["output"],map(shape,trace["args"])]
        end
        return kind=="ApplyMethod" ? [kind,trace["method"]] : trace
    end
    for (i,row) in enumerate(rows)
        source=method_source(row,signature,registry;guard_reader=read_guards ? guard_reader : nothing)
        isnothing(source) && continue
        ports=[get!(Vector{Tuple{NamedTuple,Int}},sources,(source.header,semantic_hash(shape(trace))))
            for trace in source.traces]
        if i>=first_new
            # A single original expression cannot contribute its description
            # savings twice to the same publication.
            best=Dict{Int,NamedTuple}()
            for (rport,peers) in enumerate(ports), (peer,lport) in peers
                (peer.ref,lport) in claimed && continue
                candidate=learn_construction_method(peer,lport,source,rport,registry,known)
                isnothing(candidate) && continue
                # A direct rebinding of a method adds no new procedure. Old
                # compressed definitions still expand during library recovery.
                candidate.method["body"]["kind"]=="ApplyMethod" && continue
                found=get(known,candidate.method["id"],nothing)
                !isnothing(found) && !independent_construction_path(found,candidate.method) && continue
                prior=get(best,rport,nothing)
                if isnothing(prior) || (isnothing(found),candidate.saved)>
                        (!haskey(known,prior.method["id"]),prior.saved)
                    best[rport]=candidate
                end
            end
            for rport in sort!(collect(keys(best));by=i->(haskey(known,best[i].method["id"]),-best[i].saved,i))
                method=best[rport].method
                id=method["id"]
                roots=[(s["row"],s["root"]) for s in method["sources"]]
                any(in(claimed),roots) && continue
                if haskey(known,id)
                    independent_construction_path(known[id],method) || continue
                    known[id]=methods[positions[id]]=add_construction_path(known[id],method)
                    union!(claimed,roots)
                    continue
                end
                union!(claimed,roots)
                push!(methods,method)
                positions[id]=length(methods)
                known[id]=method
            end
        end
        for (port,peers) in enumerate(ports)
            push!(peers,(source,port))
        end
    end
    return methods
end

"""The writer prepares immutable library blocks. Only the cognitive manifest publishes their references."""
mutable struct LibraryTransaction
    directory::String
    base::Dict{String,Any}
    head::Dict{String,Any}
    added::Set{String}
    lock::ReentrantLock
end
const LIBRARY_TRANSACTION=Base.ScopedValues.ScopedValue{Union{Nothing,LibraryTransaction}}(nothing)

function committed_library_head(directory)
    basename(abspath(directory))=="publication" || return nothing
    public_dir=dirname(abspath(directory))
    session=joinpath(public_dir,"learning","session.json")
    current=joinpath(public_dir,"learning","cognitive-current.json")
    if isfile(current)
        store=RunStore(public_dir)
        manifest=parse_json(String(read_blob(store,read_json(current)["manifest"])))
        haskey(manifest,"knowledge_release") && return Dict{String,Any}(manifest["knowledge_release"]["library"])
        isfile(session) && get(read_json(session),"knowledge_release_version",0)==1 &&
            error("Missing library reference in a cognitive publication root")
    end
    isfile(session) && get(read_json(session),"knowledge_release_version",0)==1 && return Dict{String,Any}()
    return nothing
end

function library_transaction(directory)
    tx=LIBRARY_TRANSACTION[]
    return !isnothing(tx) && tx.directory==abspath(directory) ? tx : nothing
end

function with_library_writer(f,store)
    dir=store_path(store,"publication")
    isnothing(library_transaction(dir)) || return f()
    session=store_path(store,"learning","session.json")
    committed=committed_library_head(dir)
    isnothing(committed) && isfile(session) && !haskey(read_json(session),"knowledge_release_version") && return f()
    base=something(committed,Dict{String,Any}())
    tx=LibraryTransaction(dir,base,copy(base),Set{String}(),ReentrantLock())
    return Base.ScopedValues.with(f,LIBRARY_TRANSACTION=>tx)
end

function with_knowledge_run(f,directory)
    return with_run(directory) do store
        with_library_writer(()->f(store),store)
    end
end

function learning_head(directory)
    tx=library_transaction(directory)
    isnothing(tx) || return lock(()->copy(tx.head),tx.lock)
    head=committed_library_head(directory)
    isnothing(head) || return head
    pointer=joinpath(directory,"current.json")
    return isfile(pointer) ? read_json(pointer) : Dict{String,Any}()
end

function stage_library_block!(directory,kind,ref,added)
    tx=library_transaction(directory)
    if !isnothing(tx)
        lock(tx.lock) do
            tx.head[kind]=ref
            union!(tx.added,added)
        end
        return
    end
    isnothing(committed_library_head(directory)) || error("Online publication requires its cognitive writer")
    # Standalone library jobs have no cognitive run or scientific owners.
    head=learning_head(directory)
    head[kind]=ref
    atomic_json(joinpath(directory,"current.json"),head)
end

function read_construction_record(directory,ref)
    occursin(r"^[a-f0-9]{64}\z",ref) || error("Invalid construction identity")
    bytes=read(joinpath(directory,"construction-"*ref*".json"))
    content_hash(bytes)==ref || error("Construction digest differs")
    record=parse_json(String(bytes))
    record["schema_version"]==1 || error("Unknown construction record")
    return record
end

function current_learning_library(directory;head=learning_head(directory))
    job=get(head,"publication",nothing)
    current=isnothing(job) ? nothing : read_published_stitch(directory;publication=job)
    base=isnothing(current) ? LibrarySnapshot() : current.snapshot
    signature=isnothing(current) ? nothing : deepcopy(published_signature(current))
    ref=get(head,"construction",nothing)
    isnothing(ref) && return (;snapshot=base,signature,evidence=Dict{String,Any}[],methods=Dict{String,Any}[],ref)
    record=read_construction_record(directory,ref)
    methods=get(record,"methods",Dict{String,Any}[])
    verify_constructed_sources(record["evidence"],record["signature"],record["entries"];methods,
        guard_reader=guard_certificate_reader(directory))
    merged=isnothing(signature) ? record["signature"] : merge_semantic_signature!(signature,record["signature"])
    entries=copy(base.entries)
    by_id=Dict(e["stable_id"]=>e for e in entries)
    for e in record["entries"]
        id=e["stable_id"]
        if haskey(by_id,id)
            e["definition"]["body"]==by_id[id]["definition"]["body"] || error("Conflicting construction")
        else
            push!(entries,e);by_id[id]=e
        end
    end
    registry_from(merged,entries)
    return (;snapshot=LibrarySnapshot(library_version(entries),entries),signature=merged,evidence=record["evidence"],methods,ref)
end

function typed_publication_training_reads(proof)
    layout=get(proof["structure"],"role_layout",nothing)
    reads=isnothing(layout) ? String[] : String[layout["reads"]...]
    for sample in proof["samples"]
        append!(reads,[sample["before"],sample["event"]])
        for residual in get(sample,"residual_sources",())
            append!(reads,[residual["event"],residual["source_before"],residual["before_ref"]])
        end
        for window in get(sample,"observed_windows",()), residual in get(window,"proofs",())
            append!(reads,[residual["event"],residual["source_before"],residual["before_ref"]])
        end
        scope=get(sample,"numeric_scope",nothing)
        if !isnothing(scope)
            source=scope["source"]
            bindings=scope["family"]=="count" ? [source["exclusions"];scope["meters"]] : (source["binding"],)
            for binding in bindings
                append!(reads,[binding["face"]["source"],binding["calibrated_at"]])
            end
        end
    end
    return sort!(unique!(reads))
end

"""Read the original publication of each typed prediction called by a constructed output."""
function typed_prediction_training_reader(directory)
    loaded=Ref{Union{Nothing,String}}(nothing)
    sources=Dict{String,NamedTuple}()
    return function (structure)
        registry=Dict(op["symbol"]=>op for op in structure.signature["operators"])
        parents=sort!([e["stable_id"] for e in structure.library if scene_prediction_definition(e["definition"],registry)])
        isempty(parents) && return (;evidence=NamedTuple[],reads=String[],families=Dict{String,String}())
        ref=get(learning_head(directory),"construction",nothing)
        isnothing(ref) && error("Prediction parents lack their original construction publication")
        if loaded[]!=ref
            record=read_construction_record(directory,ref)
            methods=Dict(m["id"]=>m for m in get(record,"methods",()))
            empty!(sources)
            for row in record["evidence"]
                proof=get(row,"typed_evidence",nothing)
                isnothing(proof) && continue
                definition=row["stable_id"]
                get!(sources,definition) do
                    evidence=(;definition,question=proof["question"],evidence=proof["evidence_ref"])
                    reads=typed_publication_training_reads(proof)
                    for use in get(proof,"method_applications",()), id in construction_method_calls(use["term"])
                        union!(reads,construction_support(methods[id],get(use,"supports",()))["reads"])
                    end
                    (;evidence,reads=sort!(reads),family=proof["structure"]["family"])
                end
            end
            loaded[]=ref
        end
        all(haskey(sources,p) for p in parents) || error("Prediction parent lacks its original typed proof")
        return (evidence=[sources[p].evidence for p in parents],
                reads=sort!(unique([r for p in parents for r in sources[p].reads])),
                families=Dict(p=>sources[p].family for p in parents))
    end
end

function constructed_source_record(schema)
    row=Dict{String,Any}("stable_id"=>schema.ref,"events"=>schema.sources,
        "inputs"=>schema.inputs,"substitutions"=>schema.substitutions,"slot_sorts"=>schema.slot_sorts,"ports"=>schema.ports)
    isempty(get(schema,:residual_sources,())) || (row["residual_sources"]=schema.residual_sources)
    hasproperty(schema,:derived_head) && (row["derived_head"]=parse_json(JSON.json(schema.derived_head)))
    hasproperty(schema,:typed_evidence) && (row["typed_evidence"]=parse_json(JSON.json(schema.typed_evidence)))
    hasproperty(schema,:joint_evidence) && (row["joint_evidence"]=parse_json(JSON.json(schema.joint_evidence)))
    hasproperty(schema,:guard_certificate) && (row["guard_certificate"]=schema.guard_certificate)
    hasproperty(schema,:guard_method_application) &&
        (row["guard_method_application"]=parse_json(JSON.json(schema.guard_method_application)))
    return row
end

function publish_constructed_definitions!(directory,schemas,signature)
    isempty(schemas) && return current_learning_library(directory)
    return with_run(directory;wait=true) do store
        base=current_learning_library(store.public_dir)
        merged=deepcopy(signature)
        isnothing(base.signature) || merge_semantic_signature!(merged,base.signature)
        entries=copy(base.snapshot.entries)
        registered=Set(e["stable_id"] for e in entries)
        evidence=collect(Dict{String,Any},base.evidence)
        proofs=Set(semantic_hash(row) for row in evidence)
        added=false
        for schema in schemas
            if schema.ref ∉ registered
                push!(entries,schema.entry)
                push!(registered,schema.ref)
            end
            row=constructed_source_record(schema)
            key=semantic_hash(row)
            key in proofs && continue
            push!(proofs,key);push!(evidence,row);added=true
        end
        added || return base
        guard_reader=guard_certificate_reader(store.public_dir)
        methods=extend_construction_methods(base.methods,evidence,length(base.evidence)+1,merged,entries;guard_reader)
        verify_constructed_sources(evidence,merged,entries;methods,guard_reader)
        record=(;schema_version=1,entries,signature=merged,evidence)
        isempty(methods) || (record=merge(record,(;methods)))
        content=JSON.json(record)
        ref=content_hash(content)
        atomic_write(store_path(store,"construction-"*ref*".json"),content)
        new_definitions=setdiff(registered,Set(e["stable_id"] for e in base.snapshot.entries))
        stage_library_block!(store.public_dir,"construction",ref,new_definitions)
        new_methods=methods[length(base.methods)+1:end]
        supported_methods=[methods[i] for i in eachindex(base.methods) if methods[i]!==base.methods[i]]
        return (;snapshot=LibrarySnapshot(library_version(entries),entries),signature=merged,evidence,methods,new_methods,supported_methods,ref,
            new_definitions,new_evidence=length(evidence)-length(base.evidence))
    end
end

function read_published_stitch(directory; publication=nothing)
    if isnothing(publication)
        publication = get(learning_head(directory),"publication",nothing)
        isnothing(publication) && return nothing
    end
    occursin(r"^[a-f0-9]{64}\z", publication) || error("Invalid publication identity")
    path = joinpath(directory, publication * ".json")
    bytes = read(path)
    content_hash(bytes) == publication || error("Published artifact digest mismatch")
    bundle = parse_json(String(bytes))
    verify_published_stitch(bundle)
    return published_result(publication,bundle)
end

published_signature(current) = get(get(current.bundle,"global_library",Dict()),"signature",current.bundle["signature"])

function published_result(publication,bundle)
    state = get(bundle,"global_library",nothing)
    snapshot = isnothing(state) ? LibrarySnapshot(bundle["library_version"],collect(Dict{String,Any},bundle["library"])) :
        LibrarySnapshot(state["version"],collect(Dict{String,Any},state["entries"]))
    return (; publication,bundle,snapshot)
end

publication_in_snapshot(head,id)=!isnothing(head) &&
    (id==head.publication || id in values(get(head.bundle,"applied_jobs",Dict())))

function visible_assessment(job)
    path=joinpath(job,"assessment.json")
    isfile(path) || return nothing
    row=read_json(path)
    id=get(row,"publication",nothing)
    isnothing(id) && return row
    dir=joinpath(dirname(dirname(job)),"publication")
    isnothing(library_transaction(dir)) && isnothing(committed_library_head(dir)) && return row
    return publication_in_snapshot(read_published_stitch(dir),id) ? row : nothing
end

function verify_published_stitch(bundle)
    bundle["schema_version"] == 1 && bundle["protocol_version"] == LEARN_PROTOCOL ||
        error("Unknown publication schema or learning protocol")
    slots = String[slot["sort"] for slot in bundle["slot_context"]]
    signature, entries, texts = bundle["signature"], bundle["library"], bundle["source_programs"]
    older = bundle["initial_library_count"]
    strict_integer(older) && 0 <= older <= length(entries) || error("Invalid frozen library boundary")
    old_registry, _ = registry_from(signature, entries[1:older])
    context = bundle["semantic_context"]
    origins, expected_context = describe_learning_context(signature,entries[1:older],texts,bundle["origins"],
        bundle["slot_context"]; intent=context["intent"],consumer=context["consumer"],
        obligation_refs=context["obligation_refs"])
    origins == bundle["origins"] && context == expected_context || error("Published semantic derivation differs")
    for text in texts
        wire_sort(decode_program(text, old_registry), old_registry; slots)
    end
    (; original, rewritten) = check_stitch_semantics(bundle, signature, entries, texts, bundle["origins"], slots)
    definition_depths(entries) == bundle["definition_depths"] || error("Published dependency depths differ")
    input_cost = 1 + sum(wire_cost, original; init=0)
    corpus_cost = 1 + sum(wire_cost, rewritten; init=0)
    old_cost = sum(entry -> wire_cost(entry["definition"]["body"]), entries[1:older]; init=0)
    new_cost = sum(entry -> wire_cost(entry["definition"]["body"]), entries[older+1:end]; init=0)
    final_cost = corpus_cost + old_cost + new_cost
    for (key, value) in (
        ("pre_rewrite_input", input_cost), ("output_programs", corpus_cost),
        ("initial_library", old_cost), ("new_definitions", new_cost), ("final_total", final_cost),
        ("ratio_numerator", input_cost + old_cost), ("ratio_denominator", final_cost),
    )
        decimal_cost(bundle["cost"][key]) == value || error("Published cost mismatch at " * key)
    end
    decimal_cost(bundle["cost"]["engine_reported_post_rewrite_baseline"])
    if haskey(bundle,"global_library")
        state = bundle["global_library"]
        state["version"] == library_version(state["entries"]) || error("Global library version differs")
        state["prelude_digest"] == semantic_hash(entries[1:older]) || error("Published prelude digest differs")
        _,global_defs = registry_from(get(state,"signature",signature),state["entries"])
        all(entry->get(global_defs,entry["stable_id"],nothing) == entry["definition"],entries) ||
            error("Global library does not contain the verified job definitions")
        total = sum(entry->wire_cost(entry["definition"]["body"]),state["entries"];init=0)
        decimal_cost(state["storage_cost"]) == total || error("Global library storage cost differs")
    end
    return bundle
end

function publish_stitch!(directory, checkpoint; current_evidence,validate_consumer=nothing)
    return with_run(directory;wait=true) do store
        current = read_published_stitch(store.public_dir)
        head=current_learning_library(store.public_dir)
        global_base=head.snapshot
        isempty(checkpoint.verified) && error("No verified round to publish")
        current_evidence == checkpoint.manifest["evidence_snapshot_id"] || error("Stale publication evidence")
        job = compute_digest(parse_json(JSON.json([checkpoint.manifest,last(checkpoint.verified)])))
        earlier = isnothing(current) ? Dict{String,String}() :
            Dict{String,String}(get(current.bundle,"applied_jobs",Dict()))
        if !isnothing(current) && haskey(current.bundle,"frozen_job_sha256")
            earlier[current.bundle["frozen_job_sha256"]] = current.publication
        end
        selected = Set(entry["stable_id"] for entry in checkpoint.entries)
        frozen = filter(entry->entry["stable_id"] in selected,global_base.entries)
        function receipt(status;publication=nothing)
            record_operation!("publications",status,length(checkpoint.entries)+length(global_base.entries)) do
                (;job,frozen_version=checkpoint.manifest["library_base_version"],current_version=global_base.version,
                    evidence=current_evidence,inputs=checkpoint.manifest["evidence_snapshot_id"],
                    frozen=[(id=e["stable_id"],digest=semantic_hash(e)) for e in checkpoint.entries],
                    current=[(id=e["stable_id"],digest=semantic_hash(e)) for e in global_base.entries],
                    acquired=checkpoint.manifest,round=last(checkpoint.verified),publication,
                    rechecked=!isnothing(validate_consumer))
            end
        end
        if frozen != checkpoint.entries
            receipt("changed_dependency")
            error("Frozen library dependencies differ from the current version")
        end
        if haskey(earlier,job)
            original = read_published_stitch(store.public_dir;publication=earlier[job])
            if !isnothing(validate_consumer) && validate_consumer(original) === false
                receipt("rejected_consumer";publication=original.publication)
                return nothing
            end
            return original.publication
        end
        base = LibrarySnapshot(checkpoint.manifest["library_base_version"],frozen)
        result = last(checkpoint.verified)
        bundle = publication_from(base, checkpoint, result; current_version=base.version, current_evidence)
        bundle["frozen_job_sha256"] = job
        bundle["applied_jobs"] = earlier
        if base.version != global_base.version || frozen != global_base.entries
            existing = Set(entry["stable_id"] for entry in global_base.entries)
            added = filter(entry->entry["stable_id"] ∉ existing,bundle["library"])
            entries = vcat(global_base.entries,added)
            combined = deepcopy(checkpoint.signature)
            isnothing(head.signature) || merge_semantic_signature!(combined,head.signature)
            bundle["global_library"] = Dict("version"=>library_version(entries),"entries"=>entries,"signature"=>combined,
                "parent_version"=>global_base.version,"frozen_version"=>base.version,
                "prelude_digest"=>semantic_hash(frozen),"storage_cost"=>string(sum(
                    entry->wire_cost(entry["definition"]["body"]),entries;init=0)))
        end
        verify_published_stitch(bundle)
        bytes = JSON.json(bundle)
        digest = content_hash(bytes)
        if !isnothing(validate_consumer)
            if validate_consumer(published_result(digest,bundle)) === false
                receipt("rejected_consumer";publication=digest)
                return nothing
            end
            content_hash(JSON.json(bundle)) == digest || error("Consumer mutated the staged publication")
        end
        path = store_path(store, digest * ".json")
        if isfile(path)
            read(path, String) == bytes || error("Publication ID collision")
        else
            atomic_write(path, bytes)
        end
        published=published_result(digest,bundle)
        added_ids=setdiff(Set(e["stable_id"] for e in published.snapshot.entries),Set(e["stable_id"] for e in global_base.entries))
        stage_library_block!(store.public_dir,"publication",digest,added_ids)
        receipt(haskey(bundle,"global_library") ? "published_rebased" : "published";publication=digest)
        return digest
    end
end
