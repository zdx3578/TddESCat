function sequence_observation_key(obs)
    frame = last(obs.frames)
    return semantic_hash([obs.levels_completed,obs.available_actions,size(frame),content_hash(vec(frame))])
end

function confirmed_segments(events; close_revisits=false)
    segments = Vector{Tuple}[]
    pending = Tuple[]
    boundaries = Dict{String,Any}[]
    previous = nothing
    seen = Dict{String,Int}()
    for current in events
        ref = current.event["event_id"]
        action = current.observation.action["id"]
        adjacent = !isnothing(previous) && current.event["before_ref"] == previous.event["event_id"] &&
            current.observation.guid == previous.observation.guid &&
            current.event["sequence"] == previous.event["sequence"] + 1
        if action == 0 || !adjacent
            isempty(pending) || push!(segments,pending)
            pending = Tuple[]
            empty!(seen)
            push!(boundaries,Dict("event_ref"=>ref,"reason"=>action == 0 ? "reset" : "missing_predecessor"))
        else
            a,b = previous.observation,current.observation
            if close_revisits && isempty(pending)
                seen[sequence_observation_key(a)] = 0
            end
            push!(pending,(previous,current))
            reason = b.levels_completed != a.levels_completed ? "level_changed" :
                b.state in ("WIN","GAME_OVER") ? "terminal" :
                a.available_actions != b.available_actions ? "action_domain_changed" : nothing
            if !isnothing(reason)
                push!(segments,pending)
                pending = Tuple[]
                empty!(seen)
                push!(boundaries,Dict("event_ref"=>ref,"reason"=>reason))
            elseif close_revisits
                key = sequence_observation_key(b)
                start = get!(seen,key,length(pending))
                if length(pending)-start >= 2
                    start == 0 || push!(segments,pending[1:start])
                    push!(segments,pending[start+1:end])
                    pending = Tuple[]
                    empty!(seen)
                    push!(boundaries,Dict("event_ref"=>ref,"reason"=>"observed_revisit"))
                end
            end
        end
        previous = current
    end
    isempty(pending) || push!(segments,pending)
    return (; segments,boundaries,pending)
end

function compile_evidence_sequences(directory, destination)
    locations = isdir(joinpath(directory,"commands")) ? [directory] :
        [path for path in readdir(directory;join=true) if isdir(joinpath(path,"commands"))]
    isempty(locations) && error("No confirmed evidence directories for sequence compilation")
    episodes = [recover_run(RunStore(path);read_only=true) for path in locations]
    return persist_sequence_corpus(episodes,destination)
end

function persist_sequence_corpus(episodes,destination; corpus=compile_sequence_corpus(episodes))
    sources, context = describe_learning_context(corpus.signature,[],corpus.programs,corpus.origins,corpus.slots;
        intent="program",consumer="sequence-corpus",obligation_refs=String[])
    records = [record for episode in episodes for record in episode if record.observation.action["id"] != 0]
    qualified = Set(ref for scope in corpus.scopes for ref in scope["events"])
    unresolved = Set(item["event_ref"] for item in corpus.obligations)
    allunique(record.event["event_id"] for record in records) || error("Repeated source event across sequence episodes")
    for record in records
        ref = record.event["event_id"]
        ref in qualified || ref in unresolved || push!(corpus.obligations,Dict("event_ref"=>ref,
            "reason"=>"missing_verified_predecessor"))
    end
    artifact = merge(corpus,(;origins=sources,semantic_context=context))
    atomic_json(destination,artifact)
    return (; episode_count=length(episodes),confirmed_actions=length(records),
        approved_program_actions=corpus.confirmed_program_actions,programs=length(corpus.programs),
        pending_actions=length(setdiff(Set(record.event["event_id"] for record in records),qualified)))
end

program_sort!(signature, before, after) = semantic_sort!(signature,"prog",
    Dict("kind"=>"program","version"=>"program-ports-v1","before"=>before,"after"=>after))

function add_sequence_slot!(slots,positions,sort,phase,offset,port=0)
    index = get!(positions,(offset,sort,port)) do
        index = length(slots)
        push!(slots,Dict("index"=>index,"sort"=>sort,"time_role"=>phase,"role_constraints"=>[]))
        index
    end
    return Slot(index)
end

relative_click(xy,shape) = relative_click(xy,anchor(shape),support_grid(shape).unit)

function relative_click(xy,origin,unit)
    offset = Tuple(xy) .- origin
    divisor = gcd(unit,offset...)
    return (;offset=div.(offset,divisor),denominator=div(unit,divisor))
end

click_descriptor(binding) = Dict("kind"=>"ClickBinding",
    "layout"=>Dict("view"=>"target-support-grid","denominator"=>binding.denominator))

# The command reads a component in the predecessor frame. Its causal output
# may be elsewhere, or may be a scalar with no component output at all.
function recorded_program_click(step)
    action = step["action"]
    action["id"] == 6 && haskey(action,"x") && haskey(action,"y") || return nothing
    point = (action["x"],action["y"])
    legacy = !haskey(step,"command_role")
    support = if legacy
        # The old selection producer required the exact pre-action hit to
        # equal its selected output. No other old effect proves a command hit.
        selected = filter(e->e["family"] == "selection",step["effects"])
        length(selected) == 1 && Tuple(only(selected)["values"]) == point || return nothing
        only(selected)["after"]
    else
        witness = step["command_role"]
        !isnothing(witness) && witness["before_ref"] == step["before_ref"] || return nothing
        witness["support"]
    end
    any(c->(c[1],c[2]) == point,support) || return nothing
    grid = support_grid(support)
    click = relative_click(point,anchor(support),grid.unit)
    contract = Dict("view"=>legacy ? "selection-witness" : "public-component-before",
        "geometry"=>semantic_hash([(x,y) for (x,y,_) in grid.canonical]),
        "appearance"=>legacy ? nothing : semantic_hash(grid.canonical),
        "offset"=>collect(click.offset),"denominator"=>click.denominator)
    return (;support,contract)
end

function step_effect_contract(family,values,after)
    descriptor = Dict{String,Any}("family"=>string(family),
        "before_sort"=>effect_sort(family,false),"after_sort"=>effect_sort(family,true))
    if family == :selection
        binding = relative_click(values,after)
        descriptor["click"] = click_descriptor(binding)
        values = collect(binding.offset)
    elseif family == :measurement
        descriptor["measurement"] = meter_contract()
    elseif family ∉ (:translation,:pigment,:count)
        error("No typed program port for " * string(family))
    end
    sort = family == :pigment ? "Color" : "Integer"
    return (;descriptor,sorts=fill(sort,length(values)),args=[Literal(sort,value) for value in values])
end

function measured_sequence_step!(signature,slots,positions,output,action,offset,ports,command)
    contracts = [step_effect_contract(effect.family,effect.values,effect.after) for effect in output.effects]
    layout = Dict("encoding"=>"bound-effects-v1","input_ports"=>ports,"output_ports"=>ports,
        "effects"=>[item.descriptor for item in contracts])
    role_slots = [(add_sequence_slot!(slots,positions,effect_sort(effect.family,false),"before",offset,i).index,
        add_sequence_slot!(slots,positions,effect_sort(effect.family,true),"after",offset,i).index)
        for (i,effect) in enumerate(output.effects)]
    inputs = isnothing(command) ? ports : [ports;"command-target"]
    layout["input_ports"] = inputs
    isnothing(command) || (layout["command_role"] = command.contract)
    sort = program_sort!(signature,inputs,ports)
    parameters = reduce(vcat,(item.sorts for item in contracts);init=String[])
    command_slot = isnothing(command) ? nothing : add_sequence_slot!(slots,positions,"RoleBefore","before",offset,-1)
    head = isnothing(command) ? ["Integer"] : ["Integer","RoleBefore"]
    op = semantic_operator!(signature,[head;parameters],sort,
        Dict("kind"=>"Step","layout"=>layout);version=isnothing(command) ? "sequence-operators-v2" : "sequence-operators-v3")
    args = reduce(vcat,(item.args for item in contracts);init=Literal[])
    args = isnothing(command_slot) ? args : ConceptTerm[command_slot;args]
    return (;term=Call(op,Literal("Integer",action["id"]),args...),sort,output,command_slot,
        input_ports=inputs,output_ports=ports,role_slots,first_step=offset,last_step=offset)
end

function sequence_step!(signature, slots, positions, output, action, offset, command=nothing)
    ports = [string(effect.family) for effect in output.effects]
    if :measurement in (effect.family for effect in output.effects)
        return measured_sequence_step!(signature,slots,positions,output,action,offset,ports,command)
    end
    before = add_sequence_slot!(slots,positions,"SceneBefore","before",offset)
    after = add_sequence_slot!(slots,positions,"SceneAfter","after",offset)
    pre = relation_atom!(signature,"step-inputs",[(effect_sort(effect.family,false),"before")
        for effect in output.effects];slot=before.index)
    post = relation_atom!(signature,"step-results",[(effect_sort(effect.family,true),"after")
        for effect in output.effects];
        phase="after",slot=after.index)
    action_term = Literal("Integer",action["id"])
    effects = ConceptTerm[]
    role_slots = Tuple{Int,Int}[]
    for (i,effect) in enumerate(output.effects)
        input = add_sequence_slot!(slots,positions,effect_sort(effect.family,false),"before",offset,i)
        result = add_sequence_slot!(slots,positions,effect_sort(effect.family,true),"after",offset,i)
        push!(role_slots,(input.index,result.index))
        term = if effect.family == :selection
            binding = relative_click(effect.values,effect.after)
            op = semantic_operator!(signature,["RoleBefore","RoleAfter","Integer","Integer"],"Relation",
                click_descriptor(binding);version="sequence-operators-v1")
            Call(op,input,result,(Literal("Integer",d) for d in binding.offset)...)
        else
            effect_program(effect,input,result)
        end
        push!(effects,term)
    end
    inputs = isnothing(command) ? ports : [ports;"command-target"]
    sort = program_sort!(signature,inputs,ports)
    layout = Dict{String,Any}("input_ports"=>inputs,"output_ports"=>ports,"click_binding"=>
        "selection" in ports ? "target-support-grid" : nothing)
    command_slot = isnothing(command) ? nothing : add_sequence_slot!(slots,positions,"RoleBefore","before",offset,-1)
    isnothing(command) || (layout["command_role"] = command.contract)
    parameters = isnothing(command) ? ["Integer"] : ["Integer","RoleBefore"]
    op = semantic_operator!(signature,[parameters;pre.sort;"Relation";post.sort],sort,
        Dict("kind"=>"Step","layout"=>layout);version=isnothing(command) ? "sequence-operators-v1" : "sequence-operators-v3")
    args = ConceptTerm[pre.term,compose_effects(effects),post.term]
    isnothing(command_slot) || pushfirst!(args,command_slot)
    return (;term=Call(op,action_term,args...),sort,output,command_slot,
        input_ports=inputs,output_ports=ports,role_slots,first_step=offset,last_step=offset)
end

# Number complete typed values independently of member labels. Distinct
# occurrences of a port stay in the diagram, even for equal values.
mutable struct ProgramPortLabels
    values::Dict{Any,Int}
    members::Dict{Any,Int}
end
ProgramPortLabels()=ProgramPortLabels(Dict{Any,Int}(),Dict{Any,Int}())
program_label!(ids,x)=get!(ids,x,length(ids)+1)

function write_program_port!(input,labels,port,members)
    cells=members && port isa AbstractVector ? port : ()
    println(input,program_label!(labels.values,port),' ',length(cells))
    isempty(cells) || println(input,join((program_label!(labels.members,c) for c in cells),' '))
end

function program_wire_reasons(worker,requests)
    isempty(requests) && return Int[]
    input=IOBuffer()
    println(input,length(requests))
    println(input,"-1 0 0")
    for (links,outgoing,incoming) in requests
        labels=ProgramPortLabels()
        println(input,length(outgoing),' ',length(incoming),' ',length(links))
        for (a,b) in links
            println(input,Int(a)+1,' ',Int(b)+1)
        end
        for ports in (outgoing,incoming),port in ports
            write_program_port!(input,labels,port,length(links)>1)
        end
    end
    raw=NativeActionCategory.exchange(worker,input,"wire_schedule")
    length(raw)==length(requests) && all(x->0<=x<=6,raw) || error("Invalid program boundary reply")
    raw
end

"""Check shared roles as one boundary, including a partition or union of supports."""
function program_interfaces_match(pairs,outgoing,incoming)
    isempty(pairs) && return true
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        return only(program_wire_reasons(worker,((pairs,outgoing,incoming),)))==0
    end
    isnothing(LIVE_AUTHORITY[]) || error("Missing native program boundary solver")
    recorded_program_interfaces_match(pairs,outgoing,incoming)
end

function recorded_program_interfaces_match(pairs,outgoing,incoming)
    pending = Set((Int(i)+1,Int(j)+1) for (i,j) in pairs)
    while !isempty(pending)
        i,j = first(pending)
        left,right = Set([i]),Set([j])
        last_count = 0
        while last_count != length(left)+length(right)
            last_count = length(left)+length(right)
            for (a,b) in pending
                if a in left || b in right
                    push!(left,a)
                    push!(right,b)
                end
            end
        end
        filter!(p->p[1] ∉ left,pending)
        all(i->checkbounds(Bool,outgoing,i),left) && all(i->checkbounds(Bool,incoming,i),right) || return false
        if length(left) == length(right) == 1
            outgoing[only(left)] == incoming[only(right)] || return false
        else
            # Scalar measurements and counts keep their full typed identity.
            shapes = [outgoing[collect(left)];incoming[collect(right)]]
            all(x->x isa AbstractVector && !isempty(x),shapes) || return false
            lhs = reduce(union,(Set(outgoing[i]) for i in left))
            rhs = reduce(union,(Set(incoming[j]) for j in right))
            lhs == rhs || return false
            # A partition is a positive role correspondence. Overlapping
            # aliases on either side require a separate identity witness.
            sum(i->length(Set(outgoing[i])),left)==length(lhs) || return false
            sum(j->length(Set(incoming[j])),right)==length(rhs) || return false
            # Every claimed connection must carry real public support.
            all(!isdisjoint(outgoing[Int(a)+1],incoming[Int(b)+1]) for (a,b) in pairs
                if Int(a)+1 in left && Int(b)+1 in right) || return false
        end
    end
    return true
end

function match_command_interface(pairs,outgoing,support,index)
    links = [(i,0) for (i,j) in pairs if j == index]
    isempty(links) && return true
    return !isnothing(support) && program_interfaces_match(links,outgoing,[support])
end

function shared_sequence_ports(left,right,command=nothing)
    outputs = [observed_port(e,true) for e in left.effects]
    inputs = [observed_port(e,false) for e in right.effects]
    pairs = Tuple{Int,Int}[]
    for (i,source) in enumerate(left.effects), (j,target) in enumerate(right.effects)
        target.family == :selection && continue
        if source.family in (:measurement,:count) || target.family in (:measurement,:count)
            source.family == target.family && outputs[i] == inputs[j] || continue
        else
            isdisjoint(outputs[i],inputs[j]) && continue
        end
        push!(pairs,(i-1,j-1))
    end
    program_interfaces_match(pairs,outputs,inputs) || return nothing
    if !isnothing(command)
        index = length(inputs)
        for (i,source) in enumerate(left.effects)
            source.family in (:measurement,:count) && continue
            isdisjoint(outputs[i],command.support) || push!(pairs,(i-1,index))
        end
        # A command and an effect input can coincide. Check both against
        # the same outgoing assignment without treating the alias as a split.
        match_command_interface(pairs,outputs,command.support,index) || return nothing
    end
    return pairs
end

function unresolved_sequence_reads(origins::Dict{Pixel,Set{Source}},effects,command) where Source
    isempty(origins) && return Source[]
    refs = Set{Source}()
    for effect in effects
        if effect.family == :count
            for sources in values(origins)
                union!(refs,sources)
            end
        elseif effect.family == :measurement
            box = effect.context.binding.face.box
            for ((x,y),sources) in origins
                box.x-1 <= x <= box.x+box.width && box.y-1 <= y <= box.y+box.height && union!(refs,sources)
            end
        else
            for (x,y,_) in effect.before
                haskey(origins,(x,y)) && union!(refs,origins[(x,y)])
            end
        end
    end
    if !isnothing(command)
        # Four-neighbor component membership also reads its boundary.
        for (x,y,_) in command.support, delta in ((0,0),(1,0),(-1,0),(0,1),(0,-1))
            point = (x+delta[1],y+delta[2])
            haskey(origins,point) && union!(refs,origins[point])
        end
    end
    return sort!(collect(refs))
end

function sequence_write_evidence!(sources,result,command,raw,discharges)
    if isempty(sources)
        for point in result.residual
            sources[point] = Set([result.event_id])
        end
        return
    end
    writes = Dict{Pixel,Set{String}}()
    command_reads = if result.action["id"] == 6 && isnothing(command)
        # The target is unresolved, so no write can rule out an alias.
        Set(ref for refs in values(sources) for ref in refs)
    else
        Set(unresolved_sequence_reads(sources,(),command))
    end
    for effect in result.effects
        isempty(effect.changed) && continue
        reads = union(command_reads,unresolved_sequence_reads(sources,(effect,),nothing))
        for point in effect.changed
            isempty(reads) && !haskey(sources,point) && continue
            union!(get!(Set{String},writes,point),reads)
        end
    end
    residual = Set(result.residual)
    cleared = Dict{String,Vector{Pixel}}()
    for (point,reads) in writes
        # An independently read local output certifies only its own changed
        # cells. A write that reads an unresolved source carries that source
        # forward, including into a different output location.
        for ref in get(sources,point,())
            if point ∉ residual && ref ∉ reads
                push!(get!(Vector{Pixel},cleared,ref),point)
            elseif point in residual
                push!(reads,ref)
            end
        end
        isempty(reads) ? delete!(sources,point) : (sources[point] = reads)
    end
    for point in residual
        push!(get!(Set{String},sources,point),result.event_id)
    end
    for (ref,points) in sort!(collect(cleared);by=first)
        sort!(points)
        affected = Set(points)
        witnesses = [(;effect=local_effect_key(e),points=sort!([p for p in e.changed if p in affected]))
            for e in result.effects if !isdisjoint(e.changed,affected)]
        push!(discharges,Dict("event_ref"=>result.event_id,"before_ref"=>result.before_id,
            "response_blob"=>raw["response_blob"],"phase"=>result.frame_after,"source_event"=>ref,
            "points"=>points,"writes"=>witnesses,"source_remains"=>any(refs->ref in refs,values(sources))))
    end
end

function sequence_phase_sources!(sources,result)
    pattern=result.pattern
    (isnothing(pattern) || length(pattern.windows)<2 || pattern.boundary!=:continuous ||
        any(w->w.alignment!=:aligned,pattern.windows)) && return
    endpoints=receipt_endpoint_edits(pattern)
    final=receipt_edit_map(last(endpoints))
    for (i,edits) in enumerate(@view(endpoints[1:end-1])), j in 1:4:length(edits)
        point=(Int(edits[j]),Int(edits[j+1]))
        old,at_phase=edits[j+2],edits[j+3]
        _,after=get(final,point,(old,old))
        at_phase==after && continue
        push!(get!(Set{Tuple{String,Int}},sources,point),(result.event_id,i-1))
    end
end

function sequence_dependency_boundary!(sources,phases,entry,reason,boundaries)
    isempty(sources) && isempty(phases) && return
    by_source = Dict{String,Vector{Pixel}}()
    for (point,refs) in sources, ref in refs
        push!(get!(Vector{Pixel},by_source,ref),point)
    end
    row=Dict("event_ref"=>entry.event["event_id"],"reason"=>string(reason),
        "sources"=>Dict(ref=>sort!(points) for (ref,points) in by_source))
    if !isempty(phases)
        earlier=Dict{Tuple{String,Int},Vector{Pixel}}()
        for (point,refs) in phases, ref in refs
            push!(get!(Vector{Pixel},earlier,ref),point)
        end
        row["phase_sources"]=[(;event,phase,points=sort!(earlier[(event,phase)]))
            for (event,phase) in sort!(collect(keys(earlier)))]
    end
    push!(boundaries,row)
    empty!(sources)
    empty!(phases)
end

function program_source_operands(effect)
    effect["family"]=="selection" && return collect(relative_click(effect["values"],effect["after"]).offset)
    return Int.(effect["values"])
end

function sequence_effect_record(effect)
    prototype = effect.family == :measurement ? meter_pattern(effect.context.binding) :
        effect.family == :count ? effect.context.prototype : shape_template(effect.before)
    values = effect.family == :selection ? Tuple(relative_click(effect.values,effect.after)) : effect.values
    record = effect_record(effect)
    record["output_relation"] = program_effect_relation(effect.family,prototype,values,get(effect.context,:domain,nothing))
    effect.family == :count && (record["count_domain"] = count_domain_ref(
        get(effect.context,:domain,CountDomain()),effect.context.prototype))
    return record
end

function sequence_term!(signature, steps, shared, lo=firstindex(steps), hi=lastindex(steps))
    lo == hi && return steps[lo]
    middle = (lo + hi) ÷ 2
    left = sequence_term!(signature,steps,shared,lo,middle)
    right = sequence_term!(signature,steps,shared,middle+1,hi)
    bridges = shared[middle]
    sort = program_sort!(signature,left.input_ports,right.output_ports)
    op = semantic_operator!(signature,[left.sort,right.sort],sort,
        Dict("kind"=>"Seq","layout"=>Dict("shared"=>bridges,
            "left_output"=>left.output_ports,"right_input"=>right.input_ports));version="sequence-operators-v1")
    return (; term=Call(op,left.term,right.term),sort,input_ports=left.input_ports,
        output_ports=right.output_ports,first_step=left.first_step,last_step=right.last_step)
end

function program_shape_facts(frame;groups=public_components(frame))
    return sort!(unique(semantic_hash(shape_template(g)) for g in groups))
end

template_holds(c,facts) = (c.template in facts) == c.present

# Exact public feature values used by the shared interface guard search. A
# missing learned-history definition is an unknown observation, not a negative.
function program_template_counts(names)
    counts=Dict{String,Int}()
    for key in names
        counts[key]=get(counts,key,0)+1
    end
    return counts
end

# A public receipt names the last command even when it ended a level. Only
# the confirmed causal chain (or an explicitly supplied command suffix) can
# license its use as a condition. A frontier cell is a variable-length suffix.
const TEMPORAL_INPUT_VERSION = 2

function program_history_input(cell)
    known=qualified_history_read(cell)
    (isnothing(known) || isnothing(known.value) || isempty(known.value)) && return nothing
    all(v->guard_command(first(known.scope.receipts ? first(v) : v)),known.value) || return nothing
    return known
end

function program_previous_action(obs,cell,history=())
    known=program_history_input(cell)
    previous=if !isnothing(known)
        key=last(known.value)
        first(known.scope.receipts ? first(key) : key)
    elseif settled_commands(history,1)
        last(history)
    else
        return nothing
    end
    hasproperty(obs,:action) && obs.action["id"]!=previous && return nothing
    return previous
end

function program_interface_snapshot(frame;regions=frame_regions(frame),previous_action=nothing,state_history=nothing)
    previous_action=guard_command(previous_action) ? previous_action : nothing
    state_history=isnothing(previous_action) ? nothing : program_history_input(state_history)
    names=[semantic_hash(shape_template(g)) for g in regions.groups]
    counts=program_template_counts(names)
    pairs=Set{Tuple{String,String}}(minmax(names[a],names[b]) for (a,b) in keys(regions.boundaries))
    value=isnothing(state_history) ? nothing : Dict("definition"=>state_history.definition,
        "value"=>content_hash(JSON.json(state_history.value)),"reads"=>collect(state_history.reads))
    return Dict{String,Any}("counts"=>counts,"adjacent"=>sort!(collect(pairs)),
        "previous_action"=>previous_action,"history"=>value)
end

function program_query_truth(snapshot,q)
    if q["kind"]=="component_count"
        return get(snapshot["counts"],q["template"],0)==q["count"] ? proven : disproven
    elseif q["kind"]=="template_membership"
        return haskey(snapshot["counts"],q["template"]) ? proven : disproven
    elseif q["kind"]=="adjacent_4"
        return any(p->Tuple(p)==(q["left"],q["right"]),snapshot["adjacent"]) ? proven : disproven
    elseif q["kind"]=="history_cell"
        h=snapshot["history"]
        (isnothing(h) || h["definition"]!=q["definition"]) && return unknown_truth
        return h["value"]==q["value"] ? proven : disproven
    elseif q["kind"]=="previous_public_action"
        action=snapshot["previous_action"]
        guard_command(action) && guard_command(q["action"]) || return unknown_truth
        return action==q["action"] ? proven : disproven
    end
    return unknown_truth
end

function program_conditions(snapshot)
    queries=Dict{String,Any}[]
    for (key,n) in snapshot["counts"]
        push!(queries,Dict("kind"=>"template_membership","template"=>key))
        push!(queries,Dict("kind"=>"component_count","domain"=>"all-visible-components","template"=>key,"count"=>n))
    end
    append!(queries,[Dict("kind"=>"adjacent_4","left"=>a,"right"=>b) for (a,b) in snapshot["adjacent"]])
    a=snapshot["previous_action"]
    guard_command(a) && push!(queries,Dict("kind"=>"previous_public_action","action"=>a))
    h=snapshot["history"]
    isnothing(h) || push!(queries,Dict("kind"=>"history_cell","definition"=>h["definition"],"value"=>h["value"]))
    return queries
end

"""Freeze open final-frame comparisons without assigning them a cause.

The event is the unit of evidence even when it changes many cells or produces
several color-pair questions. Both the program corpus and endpoint constructor
use these same source coordinates and their declared observation window.
"""
function sequence_residual_queries(before,after,result)
    isempty(result.residual) && return NamedTuple[]
    left,right=before.observation,after.observation
    receipt_query_boundary(left,right).reason==:continuous || return NamedTuple[]
    a,b=last(left.frames),last(right.frames)
    size(a)==size(b) || return NamedTuple[]
    groups=Dict{Tuple{Int,Int},Vector{Pixel}}()
    for (x,y) in result.residual
        checkbounds(Bool,a,y+1,x+1) || continue
        old,new=Int(a[y+1,x+1]),Int(b[y+1,x+1])
        old==new || push!(get!(Vector{Pixel},groups,(old,new)),(x,y))
    end
    output=NamedTuple[]
    for ((old,new),points) in sort!(collect(groups);by=first)
        sort!(unique!(points))
        body=(;game=left.game_id,level=left.levels_completed,shape=size(a),available=sort(left.available_actions),
            action=result.action,before_ref=result.before_id,event=result.event_id,window="final",phase=-1,
            blob=after.event["response_blob"],old,new,points)
        push!(output,merge(body,(;id=semantic_hash(body))))
    end
    return output
end

"""Compile pre-action-to-phase questions for changes hidden by the final image.

Only comparable phases can establish a recovery. Each question uses a
closed, typed read of the original addresses and keeps its own output phase.
"""
function transient_residual_queries(before,after,result;endpoint_view=nothing)
    pattern=result.pattern
    (isnothing(pattern) || length(pattern.windows)<2 ||
        any(w->w.alignment!=:aligned,pattern.windows)) && return NamedTuple[]
    frames=after.observation.frames
    final=last(frames)
    output=NamedTuple[]
    signature=nothing
    for (i,edits) in enumerate(receipt_endpoint_edits(pattern,endpoint_view))
        i==length(frames) && break
        points=Pixel[]
        for j in 1:4:length(edits)
            x,y=Int(edits[j]),Int(edits[j+1])
            final[y+1,x+1]==edits[j+3] || push!(points,(x,y))
        end
        isempty(points) && continue
        isnothing(signature) && (signature=typed_motion_signature([]))
        material=receipt_relation_material(pattern,i-1,before,after,points;from_before=true,signature)
        table=evaluate_relation(material.expression.term,material.evaluation,signature;slots=["ReceiptTransition"])
        isnothing(table.completion_ref) && error("Transient query lost its aligned source domain")
        groups=Dict{Tuple{Int,Int},Vector{Pixel}}()
        for (x,y,old,new) in keys(table.rows)
            old!=new || error("Transient source did not change at the declared phase")
            push!(get!(Vector{Pixel},groups,(old,new)),(x,y))
        end
        obs=before.observation
        for ((old,new),cells) in sort!(collect(groups);by=first)
            body=(;game=obs.game_id,level=obs.levels_completed,shape=size(final),available=sort(obs.available_actions),
                action=result.action,before_ref=pattern.before,event=pattern.event,window="indexed",phase=i-1,
                blob=after.event["response_blob"],old,new,points=sort!(cells))
            push!(output,merge(body,(;id=semantic_hash(body))))
        end
    end
    return output
end

"""Read surviving, source-independent observations of previously proposed residual queries.

Legacy prefixes have no frozen residual contract. They still provide their
original raw observations and cannot retroactively validate a new hypothesis.
"""
function recorded_residual_sources(store,pairs)
    proofs=Dict{String,Vector{Dict{String,Any}}}()
    for (before,after) in pairs
        event=after.event
        file=event["command_ref"]*".json"
        path=store_path(store,"checks",file)
        isfile(path) || continue
        check=read_json(path)
        feedback=something(get(check,"public_relation_feedback",nothing),Dict())
        outcome=something(get(feedback,"feedback",nothing),Dict())
        results=[r for t in get(outcome,"transition_checks",()) for r in get(t,"residual_checks",())
            if r["status"]=="supported"]
        isempty(results) && continue
        pred=read_public_prediction(store,file;expand_claims=false)
        check["event_ref"]==event["event_id"] && pred["action"]==event["action"] &&
            pred["created_before_command"]==Dict("command_id"=>event["command_ref"],"sequence"=>event["sequence"]) ||
            error("Residual receipt differs")
        frame=last(before.observation.frames)
        for r in results
            r["consumer_event"]==event["event_id"] && r["before_ref"]==event["before_ref"] ||
                error("Residual check belongs to another public action")
            source_path=store_path(store,"events",r["event"]*".json")
            # A transfer may name a prior episode whose receipt has not been
            # imported into this store. Its construction provenance remains open.
            isfile(source_path) || continue
            source=read_json(source_path)
            source["sequence"]<event["sequence"] && source["before_ref"]==r["source_before"] ||
                error("Residual construction lost the earlier intervention")
            source_check_path=store_path(store,"checks",source["command_ref"]*".json")
            isfile(source_check_path) || continue
            source_check=read_json(source_check_path)
            notes=get(something(get(source_check,"public_relation_feedback",nothing),Dict()),"residual_questions",())
            isempty(notes) && continue
            question=only(p for p in notes if p["id"]==r["problem"])
            window,phase=question["window"],question["phase"]
            frames=after.observation.frames
            observed=if window=="final" && phase==-1
                last(frames)
            elseif window=="indexed" && 0<=phase<length(frames)
                frames[phase+1]
            else
                error("Residual proof lost its declared public phase")
            end
            semantic_hash(Dict(k=>v for (k,v) in question if k!="id"))==r["problem"] &&
                question["points"]==r["points"] && question["blob"]==source["response_blob"] &&
                question["event"]==source["event_id"] && question["before_ref"]==source["before_ref"] &&
                question["action"]==source["action"]==event["action"] && question["old"]==r["old"] && question["new"]==r["new"] &&
                all(ref->ref in pred["event_reads"],[source["event_id"],source["before_ref"]]) ||
                error("Residual source identity differs")
            frozen=get(pred["predicted_values"],"residual-"*r["candidate"],())
            any(c->all(get(r,k,nothing)==v for (k,v) in c) && c["problem"]==r["problem"],frozen) ||
                error("Residual proof has no prospective declaration")
            all(p->frame[p[2]+1,p[1]+1]==r["old"] && observed[p[2]+1,p[1]+1]==r["new"],r["points"]) ||
                error("Residual proof differs from the public pixels")
            push!(get!(Vector{Dict{String,Any}},proofs,event["event_id"]),merge(r,Dict("window"=>window,"phase"=>phase)))
        end
    end
    return proofs
end

sequence_previous_action(prior,before,after)=sequence_previous_action(prior,before,after.observation.action["id"])
function sequence_previous_action(prior,before,current::Integer)
    guard_command(current) && !isnothing(prior) &&
        before.event["before_ref"]==prior.event["event_id"] &&
        before.event["sequence"]==prior.event["sequence"]+1 &&
        receipt_query_boundary(prior.observation,before.observation).history==:continuous || return nothing
    return before.observation.action["id"]
end

function sequence_evidence(before,after,result;prior=nothing)
    frame = last(before.observation.frames)
    regions=frame_regions(frame)
    groups=regions.groups
    previous_action=sequence_previous_action(prior,before,after)
    history=isnothing(previous_action) ? nothing : program_history_input(get(after,:pre_history,nothing))
    row = Dict{String,Any}("before_ref"=>before.event["event_id"],"event_ref"=>after.event["event_id"],
        "response_blob"=>after.event["response_blob"],"action"=>after.observation.action,
        "frame_count"=>length(after.observation.frames),"read_cutoff"=>after.event["sequence"],
        "before_frame"=>result.frame_before,"after_frame"=>result.frame_after,
        "level"=>before.observation.levels_completed,"action_domain"=>before.observation.available_actions,
        "interface_inputs"=>program_shape_facts(frame;groups),
        "interface_observation"=>program_interface_snapshot(frame;regions,previous_action,state_history=history),
        "interface_reads"=>unique([before.event["event_id"];isnothing(history) ? String[] : history.reads]),
        "effects"=>sequence_effect_record.(result.effects),"unexplained"=>result.residual,
        "public_changes"=>result.public_delta,"alternatives"=>result.alternatives)
    problems=sequence_residual_queries(before,after,result)
    isempty(problems) || (row["residual_queries"]=problems)
    if result.action["id"] == 6
        point = (result.action["x"],result.action["y"])
        hits = filter(g->any(c->(c[1],c[2]) == point,g),groups)
        row["command_role"] = length(hits) == 1 ? Dict("before_ref"=>row["before_ref"],
            "response_blob"=>before.event["response_blob"],"support"=>only(hits)) : nothing
    end
    return row
end

function compile_sequence_corpus(episodes; observations=Dict{String,PublicEffects}(),
        close_revisits=false, include_open=true, context_records=nothing)
    partitions = []
    obligations = Dict{String,Any}[]
    boundaries = Dict{String,Any}[]
    dependency_discharges = Dict{String,Any}[]
    dependency_boundaries = Dict{String,Any}[]
    phase_dependencies = NamedTuple[]
    values = Set(-64:64)
    replay_effects!(observations,episodes)
    for events in episodes
        chained = confirmed_segments(events;close_revisits)
        append!(boundaries,chained.boundaries)
        residual_sources = Dict{Pixel,Set{String}}()
        phase_sources = Dict{Pixel,Set{Tuple{String,Int}}}()
        previous = nothing
        # A cohort can start mid-episode. Preserve the first interface's
        # temporal context without adding an extra effect to the training set.
        prior = isnothing(context_records) || isempty(events) ? nothing :
            get(context_records,first(events).event["before_ref"],nothing)
        for segment in chained.segments
            ready = []
            for (before,after) in segment
                if !isnothing(previous) && before.event["event_id"] != previous.event["event_id"]
                    reason = before.observation.action["id"] == 0 ? :reset : :missing_predecessor
                    sequence_dependency_boundary!(residual_sources,phase_sources,before,reason,dependency_boundaries)
                end
                previous = after
                result = observations[after.event["event_id"]]
                pattern = result.pattern
                if !isnothing(pattern) && (pattern.boundary != :continuous ||
                        any(w->w.alignment != :aligned,pattern.windows))
                    reason = pattern.boundary != :continuous ? pattern.boundary : :changed_frame_extent
                    sequence_dependency_boundary!(residual_sources,phase_sources,after,reason,dependency_boundaries)
                end
                raw = sequence_evidence(before,after,result;prior)
                prior = before
                slice = local_effect_slice(result)
                if !isempty(slice.residual) || length(slice.effects) < length(result.effects)
                    push!(obligations,merge(raw,Dict("reason"=>"unresolved_outside_verified_outputs")))
                end
                if slice !== result
                    result = slice
                    raw = merge(raw,Dict("effects"=>sequence_effect_record.(result.effects),
                        "unexplained"=>result.residual))
                end
                command = recorded_program_click(raw)
                dependencies = unresolved_sequence_reads(residual_sources,result.effects,command)
                time_sources = unresolved_sequence_reads(phase_sources,result.effects,command)
                if !isempty(time_sources)
                    candidates=[(;event,phase,qualification="possible_history_input") for (event,phase) in time_sources]
                    raw["possible_phase_sources"]=candidates
                    push!(phase_dependencies,(;event=result.event_id,before=result.before_id,candidates))
                end
                # A visible overwrite only resolves its declared endpoint. It
                # cannot disprove the role of an earlier intermediate phase.
                sequence_write_evidence!(residual_sources,result,command,raw,dependency_discharges)
                sequence_phase_sources!(phase_sources,result)
                if isempty(result.effects) || (result.action["id"] == 6 && isnothing(command))
                    isempty(ready) || push!(partitions,ready)
                    ready = []
                    push!(obligations,merge(raw,Dict("reason"=>"step_effect_or_binding_unresolved")))
                    continue
                end
                if !isempty(dependencies)
                    isempty(ready) || push!(partitions,ready)
                    ready = []
                    push!(obligations,merge(raw,Dict("reason"=>"suffix_read_unresolved",
                        "dependency_event"=>first(dependencies),"dependency_events"=>dependencies)))
                    continue
                end
                for effect in result.effects, value in effect.values
                    push!(values,value)
                end
                if !isempty(ready)
                    # The last accepted effect owns ports. Timing always reads
                    # the previous public receipt, even across a partition.
                    prior_effect = last(ready).result
                    if isnothing(shared_sequence_ports(prior_effect,result,command))
                        push!(partitions,ready)
                        ready = []
                        push!(obligations,merge(raw,Dict("reason"=>"ambiguous_shared_role",
                            "dependency_event"=>prior_effect.event_id,"dependency_events"=>[prior_effect.event_id])))
                    end
                end
                push!(ready,(; before,after,result,raw,command))
            end
            if (include_open || segment !== chained.pending) && !isempty(ready)
                push!(partitions,ready)
            end
        end
        if !isnothing(previous)
            final = last(events)
            if previous.event["event_id"] != final.event["event_id"]
                reason = final.observation.action["id"] == 0 ? :reset : :missing_predecessor
                sequence_dependency_boundary!(residual_sources,phase_sources,final,reason,dependency_boundaries)
            elseif final.observation.state in ("WIN","GAME_OVER")
                sequence_dependency_boundary!(residual_sources,phase_sources,final,:terminal,dependency_boundaries)
            end
        end
    end
    signature = typed_motion_signature(((i,0) for i in values))
    slot_context = Dict{String,Any}[]
    positions = Dict{Tuple{Int,String,Int},Int}()
    programs = String[]
    origins = Dict{String,Any}[]
    scopes = Dict{String,Any}[]
    independent = Set{String}()
    for rows in partitions
        length(rows) >= 2 || begin
            push!(obligations,merge(only(rows).raw,Dict("reason"=>"no_verified_neighbor")))
            continue
        end
        share = [shared_sequence_ports(rows[i].result,rows[i+1].result,rows[i+1].command) for i in 1:length(rows)-1]
        steps = [sequence_step!(signature,slot_context,positions,row.result,row.after.observation.action,i,row.command)
            for (i,row) in enumerate(rows)]
        syntax = sequence_term!(signature,steps,share)
        text = render_term(syntax.term)
        index = length(programs)
        push!(programs,text)
        ids = String[row.raw["event_ref"] for row in rows]
        isdisjoint(independent,ids) || error("Overlapping sequence coverage in the same corpus")
        union!(independent,ids)
        scope_ref = "program-scope-" * semantic_hash(ids)
        function trace(term,path,lo,hi)
            row = rows[lo]
            push!(origins,Dict("program_index"=>index,"expression_path"=>path,
                "occurrence_id"=>"program-occ-" * join([index;path],"."),
                "event_ref"=>row.raw["event_ref"],
                "interpretation_ref"=>isnothing(row.command) ? "sequence-evidence-v1" : "sequence-evidence-v2",
                "slot_bindings_ref"=>scope_ref,"support_ref"=>row.raw["before_ref"]))
            term isa Call || return
            if lo == hi
                for (arg,child) in enumerate(term.children)
                    trace(child,[path;arg-1],lo,hi)
                end
            else
                middle = (lo + hi) ÷ 2
                trace(term.children[1],[path;0],lo,middle)
                trace(term.children[2],[path;1],middle+1,hi)
            end
        end
        trace(syntax.term,Int[],1,length(steps))
        scope = Dict{String,Any}("scope_ref"=>scope_ref,"events"=>ids,"steps"=>[row.raw for row in rows],
            "shared"=>share,"role_slots"=>[step.role_slots for step in steps],
            "program_sort"=>syntax.sort,"covered_interval"=>[1,length(steps)],
            "candidate_intervals"=>length(steps)*(length(steps)+1)÷2)
        if any(s->!isnothing(s.command_slot),steps)
            scope["command_slots"] = [isnothing(s.command_slot) ? nothing : s.command_slot.index for s in steps]
        end
        push!(scopes,scope)
    end
    return (; signature,programs,origins,slots=slot_context,scopes,obligations,boundaries,
        dependency_discharges,dependency_boundaries,phase_dependencies,
        confirmed_program_actions=length(independent))
end
