"""Exact public atoms available to a policy at a committed observation."""
function policy_scene_atoms(observation;groups=public_components(last(observation.frames)))
    frame = last(observation.frames)
    types = Dict{String,NamedTuple}()
    function accept(atom)
        id = semantic_hash(parse_json(JSON.json(atom)))
        types[id] = atom
    end
    for action in observation.available_actions
        accept((kind="available_action",value=action))
    end
    accept((kind="previous_action",value=observation.action["id"]))
    if haskey(observation.action,"x")==haskey(observation.action,"y")
        accept((kind="previous_command",value=action_key(observation.action)))
    end
    shape_counts = Dict{String,Int}()
    visible_colors = Set{Int}()
    for group in groups
        push!(visible_colors,Int(first(group)[3]))
        4length(group) <= length(frame) || continue
        shape = semantic_hash(shape_template(group))
        shape_counts[shape] = get(shape_counts,shape,0)+1
    end
    for color in visible_colors
        accept((kind="color_present",value=color))
    end
    for (shape,count) in shape_counts, threshold in 1:count
        accept((kind="shape_count_at_least",shape,threshold))
    end
    return types
end

function policy_role_context(observation,outputs;suggest=false)
    isempty(outputs) && return policy_scene_atoms(observation)
    frame = last(observation.frames)
    parts = color_components(frame)
    atoms = policy_scene_atoms(observation;groups=parts.groups)
    bindings = map(outputs) do role
        role isa MotionShape && !isempty(role) || return nothing
        present = all(((x,y,c),)->checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1] == c,role)
        return present ? MotionBinding(role,anchor(role)) : nothing
    end
    if suggest
        for (port,binding) in enumerate(bindings)
            isnothing(binding) && continue
            for group in parts.groups
                at = anchor(group)
                at == binding.anchor && continue
                atom = (kind="relative_component_color",port,offset=at .- binding.anchor,
                    offsets=position_offsets(group),color=Int(first(group)[3]))
                atoms[semantic_hash(parse_json(JSON.json(atom)))] = atom
            end
        end
    end
    return (;atoms,frame,parts,bindings)
end

policy_atom_definitions(scene::AbstractDict) = scene
policy_atom_definitions(scene::NamedTuple) = scene.atoms
policy_atom_field(atom::NamedTuple,key) = getproperty(atom,key)
policy_atom_field(atom::AbstractDict,key) = atom[string(key)]

function policy_command(scene)
    commands = [policy_atom_field(a,:value) for a in values(policy_atom_definitions(scene))
        if policy_atom_field(a,:kind)=="previous_command"]
    return length(commands)==1 ? Tuple(only(commands)) : nothing
end

function policy_atom_value(scene,atom)
    kind = policy_atom_field(atom,:kind)
    if kind == "all"
        values = [policy_atom_value(scene,member) for member in policy_atom_field(atom,:members)]
        return boolean_connective(values,false)
    elseif kind == "previous_command"
        command = policy_command(scene)
        return isnothing(command) ? nothing : command==Tuple(policy_atom_field(atom,:value))
    elseif kind == "relative_component_color"
        scene isa NamedTuple || return nothing
        port = policy_atom_field(atom,:port)
        checkbounds(Bool,scene.bindings,port) || return nothing
        binding = scene.bindings[port]
        isnothing(binding) && return nothing
        predicate = RelativeComponentColor(Tuple(policy_atom_field(atom,:offset)),
            Pixel[Tuple(item) for item in policy_atom_field(atom,:offsets)],UInt8(policy_atom_field(atom,:color)))
        observed = evaluate_predicate(predicate,scene.frame,binding,(0,0),Int[],scene.parts)
        return observed == unknown_truth ? nothing : observed == proven
    end
    return haskey(policy_atom_definitions(scene),semantic_hash(parse_json(JSON.json(atom))))
end

include("PolicyProjections.jl")
include("PolicyEvidence.jl")

function policy_guard_value(layout,scene)
    proof = get(layout,"determinacy",nothing)
    if !isnothing(proof) && proof["version"] in (2,3,4) && !isnothing(proof["history"])
        # Otherwise a novel command aliases the all-false class of the
        # retained one-hot columns, which may carry a definite answer.
        command = policy_command(scene)
        any(c->Tuple(c)==command,proof["history"]["domain"]) || return nothing
    end
    valuation = Dict(name=>policy_atom_value(scene,atom) for (name,atom) in layout["atoms"])
    return evaluate_constraint(layout["guard"],valuation)
end

function policy_factor_inputs(atoms,votes,positive_count,n)
    vocabulary = sort!(collect(keys(atoms)))
    features = filter(vocabulary) do key
        observed = votes[key]
        !any(isnothing,observed) && count(==(true),observed) ∉ (0,n)
    end
    definitions = NamedTuple[atoms[feature] for feature in features]
    valuations = [Bool[votes[key][i] for key in features] for i in 1:n]
    # Closed intents over real public observations are additional guard inputs.
    # Their definitions expand to ordinary observable atoms at execution.
    incidence = Dict((i,k)=>(isnothing(votes[k][i]) ? unknown_truth : votes[k][i] ? proven : disproven)
        for i in 1:n for k in vocabulary)
    rectangles = relational_factors(1:n,vocabulary,incidence,[1:positive_count,positive_count+1:n])
    for factor in rectangles.concepts
        length(factor.intent) >= 2 || continue
        # The Boolean synthesis back end may consume this feature only when
        # the conjunction itself is decidable on every training row. A false
        # member can decide a conjunction even with other unknown members.
        factor.possible==factor.extent && length(factor.extent)<n || continue
        push!(definitions,(kind="all",members=[atoms[key] for key in factor.intent]))
        for (index,values) in enumerate(valuations)
            push!(values,index in factor.extent)
        end
    end
    return (;definitions,valuations,rectangles,certificate=factor_certificate(rectangles,incidence,[1:positive_count,positive_count+1:n]))
end

# Directional questions may start before the two-sided classifier is
# eligible. Reserve held-out events before learning any atoms or programs.
function policy_implications(rows,held;limit=nothing)
    allunique([r.event for set in (rows,held) for r in set]) && !isempty(rows) ||
        throw(ArgumentError("No independent policy comparison"))
    atoms=reduce(merge,[policy_atom_definitions(r.scene) for r in rows])
    definitions=[atoms[k] for k in sort!(collect(keys(atoms)))]
    features(r)=[policy_atom_value(r.scene,a) for a in definitions]
    columns=[[policy_atom_value(r.scene,a) for r in rows] for a in definitions]
    dc=DirectionalConditions
    learned=dc.propose(columns,[r.effect for r in rows],[r.event for r in rows];limit)
    checks=map(held) do r
        values=features(r)
        forecasts=[dc.evaluate(c,values) for c in learned.candidates]
        [getproperty(dc.directions(p,r.effect),c.side) for (p,c) in zip(forecasts,learned.candidates)]
    end
    (;definitions,learned,checks)
end

function typed_policy_guard(worker,positives,negatives,snapshot)
    min(length(positives),length(negatives)) >= 2 || return nothing
    examples = [positives[1:end-1];negatives[1:end-1]]
    held = [last(positives),last(negatives)]
    grounded = all(e->e isa NamedTuple && hasproperty(e,:event),[examples;held])
    if grounded
        held[1].event!=held[2].event && all(e->all(h->e.event!=h.event,held),examples) || return nothing
    end
    return fit_policy_guard(worker,examples,length(positives)-1,held,Bool[true,false],snapshot,grounded,nothing)
end

function fit_policy_guard(worker,examples,positive_count,held,expected,snapshot,grounded,partition)
    atoms = reduce(merge,policy_atom_definitions.(examples))
    # Full commands are read only after the original vocabulary is refuted.
    filter!(p->last(p).kind!="previous_command",atoms)
    votes = Dict(key=>(atom.kind == "relative_component_color" ?
        [policy_atom_value(scene,atom) for scene in examples] :
        [haskey(policy_atom_definitions(scene),key) for scene in examples]) for (key,atom) in atoms)
    (;definitions,valuations,certificate) = policy_factor_inputs(atoms,votes,positive_count,length(examples))
    samples = [(features=row,expected=index<=positive_count)
        for (index,row) in enumerate(valuations)]
    source(e) = (;event=e.event,support=[isnothing(b) ? nothing : b.support for b in e.bindings])
    incidence = grounded ? (;view=certificate,atoms,operands=source.(examples)) : nothing
    initial = constraint_determinacy!(worker,snapshot,samples)
    proof = Dict{String,Any}("version"=>3,"domain"=>"observed_policy_rows","initial"=>initial,"history"=>nothing,
        "projection"=>nothing,
        "refined"=>nothing,"rewrite"=>nothing,"held_out"=>grounded ? source.(held) : nothing)
    if !isnothing(partition)
        proof["version"]=4
        proof["partition"]=partition
    end
    function reject(reason;guard=nothing,reads=nothing)
        if grounded && !isnothing(OPERATION_RECEIPTS[])
            body = (;incidence,determinacy=proof,guard,atoms=reads)
            if isnothing(partition)
                record_operation!("policy_determinacy",reason,()->bounded_wire_size(body)) do
                    body
                end
            else
                policy_source_receipt("policy_determinacy",reason,body)
            end
        end
        return nothing
    end
    if initial.status=="insufficient"
        commands = policy_command.(examples)
        history = constraint_command_cover(samples,commands)
        isnothing(history) && return reject("unreadable_command")
        proof["history"] = history
        history.cover.status==:covered || return reject("unseparated")
        for column in history.cover.selected
            command = history.domain[column]
            push!(definitions,(kind="previous_command",value=command))
            for (row,value) in zip(valuations,commands)
                push!(row,value==command)
            end
        end
        proof["refined"] = constraint_determinacy!(worker,snapshot,samples)
        proof["refined"].status=="determined" || return reject(proof["refined"].status)
    elseif initial.status!="determined"
        return reject(initial.status)
    end
    names = ["atom_" * string(i) for i in eachindex(definitions)]
    operands = grounded ? incidence.operands : collect(eachindex(samples))
    solved = policy_synthesis_request(names,samples,definitions,operands) do request
        compute_request!(worker,snapshot,"synthesize_guard",request)
    end
    proof["projection"] = solved.proof
    solution = solved.result
    compute_has_value(solution) || return reject("synthesis_pending")
    solution.value["status"] == "solution" || return reject("no_solution")
    guard = solution.value["guard"]
    used = Set{String}()
    function collect_atoms(node)
        if haskey(node,"var")
            push!(used,node["var"])
        end
        foreach(collect_atoms,get(node,"args",[]))
    end
    collect_atoms(guard)
    issubset(used,solved.grammar) || error("Guard uses an undeclared observation")
    reads = Dict(name=>atom for (name,atom) in zip(names,definitions) if name in used)
    proof["rewrite"] = constraint_guard_rewrite!(worker,snapshot,samples,names,used,guard)
    proof["rewrite"].status=="verified" || return reject(proof["rewrite"].status;guard,reads)
    layout = Dict("guard_schema"=>"public-atoms-v1","guard"=>guard,
        "atoms"=>parse_json(JSON.json(reads)),"synthesis"=>"cvc5","validation"=>"held_out",
        "determinacy"=>parse_json(JSON.json(proof)))
    grounded && (layout["incidence"]=parse_json(JSON.json(incidence)))
    if isnothing(partition)
        all(i->policy_guard_value(layout,held[i])===expected[i],eachindex(held)) ||
            return reject("held_out_failed";guard,reads)
    else
        validation=policy_held_assessment(layout,held,expected)
        proof["held_assessment"]=validation
        layout["determinacy"]["held_assessment"]=parse_json(JSON.json(validation))
        validation.status==:verified || return reject(string(validation.status);guard,reads)
    end
    return layout
end

function evaluate_policy_guard(layout,observation,outputs=())
    observation isa PublicObservation || return nothing
    return policy_guard_value(layout,policy_role_context(observation,outputs))
end
