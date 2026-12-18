# Read-only audit of confirmed original-game command prefixes. No server or solver is started.
using TddESCat, TOML

const T = TddESCat
const ROOT = normpath(joinpath(@__DIR__, "../.."))

function pinned_source(public)
    pins = T.read_json(joinpath(ROOT, "config/official-public25-sources.json"))
    source = T.read_json(joinpath(public, "arc-source.json"))
    game = source["game_id"]
    expected = pins["games"][game]
    source["environment"] == "official_offline_http" && source["game_source_sha256"] == expected["source_sha256"] &&
        source["metadata_sha256"] == expected["metadata_sha256"] && source["catalog_sha256"] == pins["catalog_sha256"] ||
        error("Original public source identity mismatch: $public")
    return game
end

function each_receipt(visit, public, limit;before_action=nothing)
    store = T.RunStore(public)
    prior = joinpath(public, "prior-events.json")
    sequences = isfile(prior) ? T.prior_sequence_index(T.read_json(prior)) : Dict{String,Int}()
    previous = nothing
    for sequence in 1:limit
        id = T.command_id(sequence)
        path = joinpath(public, "commands", id * ".json")
        isfile(path) || break
        command = T.read_json(path)
        command["completion"] == "confirmed" || break
        command["sequence"] == sequence && command["command_id"] == id &&
            T.content_hash(codeunits(command["request_body"])) == command["request_sha256"] || error("Request identity mismatch")
        if !isnothing(before_action) && T.is_action_command(command)
            command["before_ref"]==previous || error("Broken command predecessor")
            # Do not expose the event, response digest or receipt to the predictor.
            before_action((;sequence,id,before=previous,action=T.action_from_request(command)))
        end
        observation = T.checked_receipt(store, command)
        observation isa T.PublicObservation || continue
        event = T.read_json(joinpath(public, "events", command["event_id"] * ".json"))
        T.check_frozen_prediction(store, command, observation.action, sequences)
        event == T.event_record(command, observation) && event["before_ref"] == previous || error("Broken public receipt chain")
        previous = event["event_id"]
        sequences[previous] = sequence
        visit((; event, observation))
    end
end

# Independent four-neighbour flood fill for querying the original public pixels.
function pixel_components(frame)
    seen = falses(size(frame))
    components = Set{Tuple{Int,Int,UInt8}}[]
    for cell in CartesianIndices(frame)
        seen[cell] && continue
        x, y = cell[2]-1, cell[1]-1
        color = frame[cell]
        found = Set([(x,y,color)])
        frontier = [(x,y)]
        seen[cell] = true
        while !isempty(frontier)
            fx, fy = pop!(frontier)
            for (a,b) in ((fx+1,fy),(fx-1,fy),(fx,fy+1),(fx,fy-1))
                checkbounds(Bool,frame,b+1,a+1) && !seen[b+1,a+1] && frame[b+1,a+1] == color || continue
                seen[b+1,a+1] = true
                push!(found,(a,b,color))
                push!(frontier,(a,b))
            end
        end
        push!(components,found)
    end
    return components
end

function local_pixel_answer(part, model, before, after, actual)
    if part.family == :translation
        original = Set(part.basis)
        target = Set((x+actual[1],y+actual[2],c) for (x,y,c) in part.basis)
        original in before && target in after || return false
        return target == original || (original ∉ after && target ∉ before)
    elseif part.family == :pigment
        return Set(part.basis) in before && Set((x,y,UInt8(actual)) for (x,y,_) in part.basis) in after
    elseif part.family == :count
        # A displayed run can coincide with the counted prototype. These runs are
        # outside the definition of its discrete-object count in both frames.
        boxes = model.count_domain.include_displays ? () : [b.face.box for b in model.count_domain.exclusions]
        function matches(shape)
            length(shape) == length(model.template) || return false
            x0, y0 = minimum(first,shape), minimum(c->c[2],shape)
            normalized = Set((x-x0,y-y0,c) for (x,y,c) in shape)
            normalized == Set(model.template) || return false
            return !any(b->all(p->b.x<=p[1]<b.x+b.width && b.y<=p[2]<b.y+b.height,shape),boxes)
        end
        return count(matches,before)==part.basis && count(matches,after)==actual
    end
    return nothing
end

function role_checks!(counts, model, selected, frame, history, source)
    default = findfirst(e->e.family == :translation, model.rule.effects)
    for terms in T.guard_alternatives(model.condition.atoms), atom in terms
        inner = T.inner_predicate(atom)
        if atom isa T.EffectPortPredicate
            port = atom.port
        elseif inner isa Union{T.RelativeComponentColor,T.DestinationColor,T.RelationPredicate}
            port = default
        else
            continue
        end
        isnothing(port) && continue
        isnothing(selected.fragments[port]) || continue
        answers = T.effect_guard_predictions([atom],selected.fragments,frame,history;source,default)
        all(a->a.truth==T.unknown_truth,answers) || error("Guard used an unavailable role at port $port")
        counts["guard_on_missing_port"] += 1
        if !(atom isa T.EffectPortPredicate) && any(p->!isnothing(p) && p.family==:translation, selected.fragments)
            counts["implicit_mover_missing_with_another_visible"] += 1
        end
    end
end

function forecast!(entry, active_conditions, limits, frame, groups, enclosure, action, history, meters, source, counts)
    rule = entry.rule
    action["id"] == rule.action_id || return
    first = T.evaluate_joint_rule(rule,frame,groups,enclosure,action;meters)
    first.reason=="incomplete_effect_binding" && any(!isnothing,first.fragments) || return
    active = get!(() -> T.fit_joint_condition(rule,entry.prefix,limits),active_conditions,rule.id)
    selected = T.candidate_evaluation(active,frame,groups,enclosure,action,history;meters,source)
    selected.reason=="incomplete_effect_binding" && any(!isnothing,selected.fragments) || return
    selected.truth == T.unknown_truth || error("Partially bound mechanism received joint control qualification")
    role_checks!(counts,active,selected,frame,history,source)
    claims = T.frozen_effect_queries(active,selected,frame,history,source.event,Dict();
        source,transients=nothing,components=T.color_components(frame),origin=entry.receipt,source_frame=entry.frame,action)
    for q in claims
        if isnothing(selected.fragments[q.port])
            isnothing(q.holds) || error("Unbound port declared an outcome")
        elseif !isnothing(q.holds)
            !isnothing(q.source_slice) && q.source_slice.event==rule.training_event && !isnothing(q.binding) ||
                error("Partial query lacks its own witnessed source and role binding")
        end
        if q.guard=="disproven"
            if q.semantics==:sufficient
                isnothing(q.holds) || error("An inapplicable sufficient rule declared an outcome")
            elseif q.semantics==:total
                if isnothing(q.value) || isnothing(q.source_slice) || isnothing(q.binding)
                    isnothing(q.holds) || error("An unidentified local effect declared a negative forecast")
                else
                    q.holds===false || error("A total rule with a false guard must predict absence within its query")
                end
            end
        end
    end
    return (;model=active.rule,fragments=selected.fragments,claims)
end

function audit(public, limit)
    game = pinned_source(public)
    profile = TOML.parsefile(joinpath(ROOT,"config/v14_public25.toml"))
    search = profile["search"]
    limits = (context_radii=Tuple(search["context_radii"]),history_lengths=Tuple(search["history_lengths"]),
        allow_full_frame=search["allow_full_frame_context"],association=get(profile["learning"],"association",false),
        guard_work=get(search,"guard_work_per_receipt",nothing))
    counts = Dict(key=>0 for key in ("confirmed_records","partial_bindings","guard_on_missing_port",
        "implicit_mover_missing_with_another_visible","supported","refuted","inapplicable","unknown","pixel_checks",
        "raw_during_inapplicable","supported_absence","raw_negative","raw_with_unknown_agreement"))
    pixel_events, positive, negative = Set{String}(), Set{String}(), Set{String}()
    witnesses = Dict[]
    active_conditions, models, trials = Dict{String,Any}(), NamedTuple[], T.PublicTrial[]
    previous, meters, history = nothing, T.MeterContext(), Int[]
    each_receipt(public,limit) do current
        counts["confirmed_records"] += 1
        obs, ref = current.observation, current.event["event_id"]
        action = obs.action
        if isnothing(previous) || action["id"] == 0 || T.trial_domain(previous.observation) != T.trial_domain(obs)
            previous = current
            T.meter_context!(meters,obs)
            empty!(models); empty!(active_conditions); empty!(trials); empty!(history)
            push!(history,action["id"])
            return
        end
        frame = last(previous.observation.frames)
        groups = T.public_components(frame)
        enclosed = T.enclosure_pairs(groups)
        source = T.GuardQueryFrame(previous.event["event_id"],frame)
        # Freeze all eligible claims on this public prefix before extracting any
        # local effect, binding or measurement from the next receipt.
        live = collect(values(meters.bindings))
        frozen = filter(!isnothing,[forecast!(entry,active_conditions,limits,frame,groups,enclosed,
            action,history,live,source,counts) for entry in models])
        after = last(obs.frames)
        output = T.observed_effects(previous,current;meters)
        sample = T.motion_example(previous,current;history)
        trial = T.PublicTrial(sample,action,output)
        raw = nothing
        after_groups = isempty(frozen) ? nothing : T.public_components(after)
        for prediction in frozen
            counts["partial_bindings"] += 1
            choice = (;prediction.model,prediction.fragments)
            measured = T.measure_joint(choice,after;effects=output,groups=after_groups)
            missing = findall(isnothing,choice.fragments)
            all(in(measured.unresolved_ports),missing) || error("Missing port was measured as resolved")
            checks = T.settle_effect_queries!(nothing,[(;choice,prediction.claims)],after,output,after_groups;learn=false,boundary=T.receipt_query_boundary(previous.observation,obs))
            pixel_answers = Dict{Int,Union{Bool,Nothing}}()
            for (q,result) in zip(prediction.claims,checks)
                counts[string(result.status)] += 1
                @assert result.query_ref==q.query_ref && result.definition_version==q.definition_version
                @assert result.observable==!isnothing(result.raw_value)
                if !isnothing(result.raw_effect)
                    @assert result.raw_effect==(result.raw_value==q.value)
                end
                result.raw_effect===false && (counts["raw_negative"]+=1)
                result.observable && result.status==:inapplicable && (counts["raw_during_inapplicable"]+=1)
                result.observable && result.status==:unknown && (counts["raw_with_unknown_agreement"]+=1)
                if q.holds===false && result.status==:supported
                    @assert result.raw_effect===false && q.semantics==:total
                    counts["supported_absence"]+=1
                end
                result.status in (:refuted,:supported) || continue
                push!(result.status==:refuted ? negative : positive,ref)
                if !haskey(pixel_answers,q.port)
                    isnothing(raw) && (raw=(pixel_components(frame),pixel_components(after)))
                    pixel_answers[q.port] = local_pixel_answer(choice.fragments[q.port],choice.model.effects[q.port],raw...,result.actual)
                    pixel_answers[q.port]===false && error("Pixel mismatch in $game, event $ref, port $(q.port)")
                    if pixel_answers[q.port]===true
                        push!(pixel_events,ref); counts["pixel_checks"] += 1
                        if length(witnesses)<10
                            push!(witnesses,Dict("source"=>q.source_slice.event,"prefix"=>source.event,"receipt"=>ref,
                                "channel"=>q.channel,"missing_ports"=>missing,"port"=>q.port,"role_witness"=>q.binding,
                                "semantics"=>string(q.semantics),"holds"=>q.holds,"expected"=>q.value,
                                "observed"=>result.actual,"status"=>string(result.status)))
                        end
                    end
                end
            end
        end
        push!(trials,trial)
        if length(output.effects)>=2 && (T.endpoint_effects_observed(output) || all(e->T.local_output_observed(output,e),output.effects))
            rule = T.observed_joint_model(output,frame,after;before_groups=groups)
            (rule.action_id!=6 || !isnothing(rule.click)) && push!(models,(;rule,receipt=output,frame,prefix=copy(trials)))
        end
        previous = current
        push!(history,action["id"])
    end
    return (;game,public=abspath(public),counts,independent_pixel_receipts=sort!(collect(pixel_events)),
        supported_receipts=sort!(collect(positive)),refuted_receipts=sort!(collect(negative)),witnesses)
end

function main(args)
    length(args)>=2 || error("Usage: audit_partial_public_queries.jl MAX_CONFIRMED_COMMANDS ORIGINAL_PUBLIC_DIR [...]")
    limit = parse(Int,first(args))
    limit>0 || error("The confirmed command limit must be positive")
    covered = false
    for public in args[2:end]
        report = audit(public,limit)
        println(T.JSON.json(report)); flush(stdout)
        covered |= !isempty(report.independent_pixel_receipts)
    end
    covered || exit(2)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && main(ARGS)
