"""Comparisons belonging to one sequential, dynamically re-evaluated public experiment."""
mutable struct EffectSeries
    action::PublicActionKey
    frame::Matrix{UInt8}
    available::Vector{Int}
    response::NamedTuple
    footprint::BitMatrix
    reads::Vector{String}
    ancestors::Vector{String}
    judgments::Vector{Symbol}
    stage::Symbol
    transfer_ready::Bool
    contrast_strength::Int
    local_candidates::Set{String}  # witnessed at the seed, held fixed for both repeats
    local_checks::Vector{Dict{Tuple{String,String},Symbol}}
    transfer_candidates::Set{Tuple{String,String}}
    contrast::Union{Nothing,NamedTuple}
end

mutable struct EffectComparisons
    pending::Union{Nothing,EffectSeries}
    completed::Vector{EffectSeries}
    indexed::Set{Tuple}
    tested::Set{Tuple}
    conditionals::Dict{Tuple,Vector{NamedTuple}}
    withdrawn::Set{String}
end
EffectComparisons() = EffectComparisons(nothing,EffectSeries[],Set{Tuple}(),Set{Tuple}(),Dict{Tuple,Vector{NamedTuple}}(),Set{String}())

# The signature retains signed pigment changes and their order across frames.
# A single origin for the whole trace preserves relative motion between phases.
function response_fingerprint(phases;indexed=false)
    first_change=findfirst(!isempty,phases)
    origin=isnothing(first_change) ? (0,0) : first(phases[first_change])[1:2]
    bytes=UInt8[]
    for cells in phases
        isempty(cells) && !indexed && continue
        push!(bytes,0)
        for (x,y,old,new) in cells
            append!(bytes,(x-origin[1]+64,y-origin[2]+64,old,new))
        end
    end
    return (;pattern=content_hash(bytes),origin,changed=!isnothing(first_change))
end

function confirmation_response(before,after)
    initial=last(before.frames)
    footprint=falses(size(initial))
    gained=sort(setdiff(after.available_actions,before.available_actions))
    lost=sort(setdiff(before.available_actions,after.available_actions))
    boundary=receipt_query_boundary(before,after)
    function differences(a,b)
        return [(i[2]-1,i[1]-1,Int(a[i]),Int(b[i])) for i in CartesianIndices(a) if a[i]!=b[i]]
    end
    unavailable=(pattern=nothing,origin=nothing,changed=nothing)
    final=if query_window(boundary,:final,-1;global_extent=true).readable
        response_fingerprint([differences(initial,last(after.frames))])
    else
        unavailable
    end
    phases=Vector{NTuple{4,Int}}[]
    ordered=indexed=unavailable
    if boundary.reason==:continuous && all(==(size(initial)),boundary.sizes)
        prior=initial
        for frame in after.frames
            cells=differences(prior,frame)
            for (x,y,_,_) in cells
                footprint[y+1,x+1]=true
            end
            push!(phases,cells); prior=frame
        end
        ordered=response_fingerprint(phases)
        indexed=response_fingerprint(phases;indexed=true)
    end
    changed=any(!isempty,phases) || !isempty(gained) || !isempty(lost) || boundary.advanced ||
        boundary.terminal || isnothing(ordered.pattern)
    return (;changed,ordered.pattern,ordered.origin,gained,lost,final,ordered,indexed,
        public_result=(advanced=boundary.advanced,state=boundary.state,gained,lost,win_levels=after.win_levels)),footprint
end

function compare_response(expected,actual;window=get(expected,:window,:ordered))
    if window==:public_result
        return expected.public_result==actual.public_result ? :same_at_origin : :different
    end
    lhs=hasproperty(expected,window) ? getproperty(expected,window) : expected
    rhs=hasproperty(actual,window) ? getproperty(actual,window) : actual
    (isnothing(lhs.pattern) || isnothing(rhs.pattern)) && return :unresolved
    if lhs.pattern!=rhs.pattern
        return get(rhs,:changed,actual.changed)===false && get(lhs,:changed,expected.changed)===true ? :no_change : :different
    end
    get(rhs,:changed,actual.changed)===false && return :same_no_change
    return lhs.origin==rhs.origin ? :same_at_origin : :same_displaced
end

# Match one changed cell first, then a recoloring of one intact connected region.
# Exclude the seed's response footprint to keep a consequence of that action
# from being called an independent external condition.
function single_visible_condition(series,frame,groups)
    size(series.frame) == size(frame) || return nothing
    point = nothing
    pigments = (0,0)
    count = 0
    for i in CartesianIndices(frame)
        old,new = series.frame[i],frame[i]
        old == new && continue
        series.footprint[i] && return nothing
        if count == 0
            point = (i[2]-1,i[1]-1)
            pigments = (Int(old),Int(new))
        elseif pigments != (old,new)
            return nothing
        end
        count += 1
    end
    count == 0 && return nothing
    if count > 1
        component = point_component(groups,point)
        (isnothing(component) || length(component) != count ||
            !all(cell->series.frame[cell[2]+1,cell[1]+1]==pigments[1],component)) && return nothing
        prior = point_component(public_components(series.frame),point)
        length(prior) == count || return nothing
    end
    return (;point,pigments,pixels=count)
end

# Evidence within one sequential intervention. Missing tests do not count as
# counterexamples. A changed model version starts a separate contract history.
function repeat_support(outcomes)
    matches = count(==(:supported),outcomes)
    refutations = count(==(:refuted),outcomes)
    grade = if refutations > 0
        matches > 0 ? :mixed : :refuted
    elseif matches >= 2
        :supported_twice
    elseif matches == 1
        :supported_once
    elseif isempty(outcomes)
        :seed_only
    else
        :unresolved
    end
    return (;grade,matches,refutations,unresolved=length(outcomes)-matches-refutations)
end

response_support(verdict) = verdict in (:same_at_origin,:same_displaced,:same_no_change) ?
    :supported : verdict == :unresolved ? :unresolved : :refuted

function offline_repeat_confidence(series)
    response = repeat_support(response_support.(series.judgments))
    contracts = NamedTuple[]
    identifiers = Set{Tuple{String,String}}()
    for checks in series.local_checks
        union!(identifiers,keys(checks))
    end
    for (key,version) in sort!(collect(identifiers))
        support = repeat_support([get(checks,(key,version),:unresolved) for checks in series.local_checks])
        push!(contracts,(;key,version,support...))
    end
    return (;origin=series.reads[2],repeat_events=series.reads[3:end],
        scope=:sequential_same_action,response,contracts)
end

function offline_supported_versions(series)
    isempty(series.local_checks) && return Set{Tuple{String,String}}()
    return Set(id for (id,status) in first(series.local_checks) if status == :supported &&
        all(checks->get(checks,id,:unresolved) == :supported,series.local_checks))
end

# Keep the exact receipt order and port versions on the Julia side. A
# contract absent from a repeat has no row; GAP accounts for the missing
# observation without a receipt-by-contract Cartesian product.
function series_evidence(series)
    w=NativeActionCategory.CHANNEL[]
    if isnothing(w)
        isnothing(LIVE_AUTHORITY[]) || error("Live comparison lost the native owner")
        confidence=offline_repeat_confidence(series)
        return (;confidence,versions=offline_supported_versions(series),
            reproduced=repeated_response(series.judgments),strength=comparison_strength(confidence))
    end
    n=length(series.judgments)
    n==length(series.local_checks)==length(series.reads)-2 || error("Mismatched repeat observations")
    labels=sort!(unique([id for checks in series.local_checks for id in keys(checks)]))
    slots=Dict(id=>i for (i,id) in pairs(labels))
    vote(x)=x===:supported ? 1 : x===:refuted ? -1 : 0
    rows=NTuple{3,Int}[(0,n,length(labels))]
    for (i,v) in pairs(series.judgments)
        push!(rows,(0,i,vote(response_support(v))))
    end
    for (i,checks) in pairs(series.local_checks), (id,v) in checks
        push!(rows,(slots[id],i,vote(v)))
    end
    # Local Dict iteration order must not split equal sparse diagrams.
    length(rows)>n+2 && sort!(@view rows[n+2:end])
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native comparison worker")
        get!(w.ledger.series_proofs,rows) do
            result=authority_request(15,rows).reply
            length(result)==8+5*length(labels) && result[1]==15 && result[2] in 0:3 &&
                result[3] in (0,1) || error("Invalid native comparison proof")
            result
        end
    end
    versions=Set{Tuple{String,String}}()
    contracts=NamedTuple[]
    grades=(:seed_only,:unresolved,:supported_once,:supported_twice,:refuted,:mixed)
    function grade(i)
        code,matches,refutations,unresolved,all_support=@view answer[4+5i:8+5i]
        code in eachindex(grades) && minimum((matches,refutations,unresolved))>=0 &&
            matches+refutations+unresolved==n && all_support in (0,1) ||
            error("Invalid native confirmation counts")
        i>0 && all_support==1 && push!(versions,labels[i])
        (;grade=grades[code],matches,refutations,unresolved)
    end
    response=grade(0)
    for (i,(key,version)) in pairs(labels)
        push!(contracts,(;key,version,grade(i)...))
    end
    confidence=(;origin=series.reads[2],repeat_events=series.reads[3:end],
        scope=:sequential_same_action,response,contracts)
    (;confidence,versions,reproduced=Bool(answer[3]),strength=answer[2])
end

repeat_confidence(series)=series_evidence(series).confidence
supported_versions(series)=series_evidence(series).versions
supported_keys(series,evidence=series_evidence(series))=isempty(series.local_checks) ?
    copy(series.local_candidates) : Set{String}(first(id) for id in evidence.versions)

function study_step(series,proof,confirmation_done,terminal,remaining,available,versions)
    if isnothing(NativeActionCategory.CHANNEL[])
        isnothing(LIVE_AUTHORITY[]) || error("Live study lost the native owner")
        if something(confirmation_done,proof.reproduced)
            qualified=series.transfer_ready && proof.reproduced && (series.stage!=:one_condition ||
                comparison_history_equivalent(series.contrast.original,series))
            transferable=qualified || !isempty(versions)
            return (;status=:completed,qualified,transferable,keep=series.stage==:seed || transferable)
        end
        status=terminal ? :terminal_observation : remaining==0 ? :budget_exhausted :
            available ? :pending : :action_unavailable
        return (;status,qualified=false,transferable=false,keep=false)
    end
    stage=series.stage==:seed ? 1 : series.stage==:one_condition ? 2 : series.stage==:other_binding ? 3 : 0
    history=stage==2 && series.transfer_ready && proof.reproduced &&
        comparison_history_equivalent(series.contrast.original,series)
    row=(isnothing(confirmation_done) ? -1 : Int(confirmation_done),Int(proof.reproduced),
        Int(terminal),remaining,Int(available),stage,Int(series.transfer_ready),Int(history),Int(!isempty(versions)))
    answer=authority_request(16,(row,)).reply
    statuses=(:completed,:terminal_observation,:budget_exhausted,:action_unavailable,:pending)
    length(answer)==5 && answer[1]==16 && answer[2] in eachindex(statuses) &&
        all(in((0,1)),answer[3:end]) || error("Invalid native comparison lifecycle")
    (;status=statuses[answer[2]],qualified=Bool(answer[3]),transferable=Bool(answer[4]),keep=Bool(answer[5]))
end

# Prefer a reproducible source effect when several experiments change equally
# little. A contradicted source remains available for a distinguishing test.
function comparison_strength(confidence)
    grades = [confidence.response.grade; [claim.grade for claim in confidence.contracts]]
    :supported_twice in grades && return 3
    :supported_once in grades && return 2
    :unresolved in grades && return 1
    return 0
end

function comparison_proposal(series,stage,key;condition=nothing)
    ordinal = stage == :repeat ? length(series.judgments)+1 : 0
    return (;series,action=concrete_action(key),stage,ordinal,condition)
end

function certified_condition_change(store,entry)
    event=entry.event
    event["action"]["id"]>0 || return nothing
    name=event["command_ref"]*".json"
    path=store_path(store,"checks",name)
    isfile(path) || return nothing
    check=read_json(path)
    selected=findfirst(get(check,"control_qualifications",())) do use
        use["participation"]=="dispatch" && use["status"]=="supported" && use["source_outside"]===true &&
            !isnothing(use["grant"])
    end
    isnothing(selected) && return nothing
    use=check["control_qualifications"][selected]
    use["event"]==event["event_id"] || error("Condition preparation changed its original receipt")
    decision=read_public_decision(store,name)
    before=read_json(store_path(store,"events",event["before_ref"]*".json"))
    command=read_json(store_path(store,"commands",before["command_ref"]*".json"))
    observed=checked_receipt(store,command)
    receipt_source_boundary(observed,entry.observation)==:continuous || return nothing
    start=last(observed.frames)
    frames=entry.observation.frames
    all(f->size(f)==size(start),frames) || return nothing
    changed=Set((i[2]-1,i[1]-1) for i in CartesianIndices(start) if start[i]!=last(frames)[i])
    isempty(changed) && return nothing
    all(CartesianIndices(start)) do i
        here=(i[2]-1,i[1]-1)
        all(f->f[i]==start[i] || (here in changed && f[i]==last(frames)[i]),frames)
    end || return nothing
    ports=Set(p["query"] for p in use["ports"] if p["status"]=="supported")
    adopted=Set(p["query_ref"] for p in decision["adopted_proofs"] if p["kind"]=="effect")
    for q in decision["effect_declarations"]
        query=q["query_ref"]
        query in ports && query in adopted && startswith(q["channel"],"pigment-") && strict_integer(q["value"]) &&
            q["before_ref"]==event["before_ref"] && q["action"]==event["action"] && q["window"]=="final" || continue
        operand=q["operand"]
        construction_operand_points(operand)==changed && length(operand)==length(changed) &&
            all(Int(start[y+1,x+1])==color && Int(last(frames)[y+1,x+1])==q["value"] for (x,y,color) in operand) || continue
        proof=(;event=event["event_id"],before=event["before_ref"],scope=use["scope"],query,version=q["definition_version"],
            reads=sort!(unique([event["before_ref"];event["event_id"];q["reads"]])))
        return (;start,proof)
    end
    return nothing
end

function next_effect_comparison(memory,obs,groups;context,confirmation,distinction=nothing,condition_change=nothing,compact=false)
    series = memory.pending
    if !isnothing(series)
        # The lifecycle owner alone authorizes another public repeat. This
        # component retains response judgments and proposes later contrasts.
        isnothing(confirmation) && return nothing
        if native_confirmation_active()
            seed=authority_id(series.reads[2])
            expected=authority_id(response_digest(concrete_action(series.action)))
            row=(3,seed,authority_id(confirmation.origin),authority_id(get(confirmation,:group,confirmation.origin)),
                0,0,0,0,confirmation.ordinal,length(series.judgments),expected,
                authority_id(response_digest(confirmation.action)),expected,0,0,0,0)
            authority_request(18,(row,)).reply==[18,3] || error("Invalid native response authorization")
        else
            confirmation.origin==get(confirmation,:group,confirmation.origin)==series.reads[2] &&
                confirmation.action==concrete_action(series.action) &&
                confirmation.ordinal==length(series.judgments)+1 ||
                error("Response comparison does not match its authorized confirmation")
        end
        return comparison_proposal(series,:repeat,series.action)
    end
    isnothing(confirmation) || return nothing
    best = nothing
    best_strength = -1
    contrasts=NamedTuple[]
    preparation=nothing
    preparation_checked=false
    frame = last(obs.frames)
    domain=(obs.game_id,obs.guid,obs.levels_completed)
    for study in memory.completed
        study.reads[2] in memory.withdrawn && continue
        get(study.response,:source_domain,domain)==domain || continue
        id,x,y = study.action
        id in obs.available_actions && issetequal(obs.available_actions,study.available) || continue
        size(frame) == size(study.frame) || continue
        if study.transfer_ready && frame == study.frame && id == 6
            source = point_component(groups,(x,y))
            isnothing(source) && continue
            template = shape_template(source)
            offset = (x,y) .- anchor(source)
            for group in groups
                group === source && continue
                length(group) == length(source) && shape_template(group) == template || continue
                target = (6,(anchor(group) .+ offset)...)
                (study.reads[2],:other_binding,target,context) in memory.tested && continue
                isnothing(best) && (best=comparison_proposal(study,:other_binding,target))
                break
            end
        elseif study.stage == :seed
            (study.reads[2],:one_condition,study.action,context) in memory.tested && continue
            source_answer=get(study.response,:ordered,nothing)
            !isnothing(distinction) && (isnothing(source_answer) || isnothing(source_answer.pattern)) && continue
            condition = single_visible_condition(study,frame,groups)
            isnothing(condition) && continue
            if id == 6
                old = point_component(public_components(study.frame),(x,y))
                now = point_component(groups,(x,y))
                (isnothing(old) || isnothing(now) || old != now) && continue
            end
            strength = study.contrast_strength
            if !isnothing(distinction)
                certificate=distinction(study.action)
                proposal=comparison_proposal(study,:one_condition,study.action;condition)
                if !preparation_checked && !isnothing(condition_change)
                    preparation=condition_change()
                    preparation_checked=true
                end
                proof=isnothing(preparation) || preparation.start!=study.frame ||
                    get(study.response,:source_domain,nothing)!=domain ? nothing : preparation.proof
                origin=isnothing(proof) ? :naturally_observed : :controlled_preparation
                changed_conditions=isnothing(proof) ? nothing : 1
                push!(contrasts,(;proposal,certificate,strength,changed_conditions,origin,preparation=proof))
                continue
            end
            if isnothing(best) || best.stage != :one_condition ||
                    (condition.pixels,-strength) < (best.condition.pixels,-best_strength)
                best = comparison_proposal(study,:one_condition,study.action;condition)
                best_strength = strength
            end
        end
    end
    if !isempty(contrasts)
        certs=[c.certificate for c in contrasts]
        shared=all(c->!isnothing(c) && c.status==:compared,certs) && all(c->c.domain==first(certs).domain,certs) &&
            (!compact || same_distinction_readers(certs))
        key(c)=shared ? (-c.certificate.guaranteed,-c.certificate.conditional,isnothing(c.preparation),-c.strength,c.proposal.condition.pixels) :
            (0,0,false,-c.strength,c.proposal.condition.pixels)
        chosen=argmin(key,contrasts)
        comparison=(;shared,selected=chosen.proposal.series.reads[2],
            candidates=[(;seed=c.proposal.series.reads[2],c.proposal.action,c.proposal.condition,c.strength,
                c.changed_conditions,c.origin,c.certificate,c.preparation,source_confidence=repeat_confidence(c.proposal.series)) for c in contrasts])
        return merge(chosen.proposal,(;comparison))
    end
    return best
end

function expected_comparison(proposal)
    expected = comparison_response_value(proposal.series)
    if proposal.stage == :other_binding && expected.changed && !isnothing(expected.origin)
        displacement = action_key(proposal.action)[2:3] .- proposal.series.action[2:3]
        return merge(expected,(;rebound_origin=expected.origin .+ displacement))
    end
    return expected
end

function comparison_record(proposal,obs)
    s = proposal.series
    frame = last(obs.frames)
    drift = size(frame) == size(s.frame) ? count(i->frame[i]!=s.frame[i],eachindex(frame)) : nothing
    proof=series_evidence(s)
    record=(;stage=proposal.stage,ordinal=proposal.ordinal,seed=s.reads[2],action=proposal.action,
        source_action=concrete_action(s.action),reads=unique([s.ancestors;s.reads]),expected=expected_comparison(proposal),
        visible_pixels_different=drift,available_actions_different=!issetequal(s.available,obs.available_actions),
        condition=proposal.condition,local_candidates=sort!(collect(supported_keys(s,proof))),
        source_confidence=proof.confidence)
    hasproperty(proposal,:comparison) || return record
    reads=unique([record.reads;[ref for c in proposal.comparison.candidates if !isnothing(c.preparation) for ref in c.preparation.reads]])
    return merge(record,(;reads,condition_comparison=proposal.comparison))
end

# Reuse the prospective endpoint contracts and the ordinary mechanism learner's
# pixel judgments. A partial slot forecast cannot confirm the entire transform.
function comparison_local_checks(proposal,relation)
    outcomes = Dict{Tuple{String,String},Symbol}()
    matched=Set{String}()
    isnothing(relation) && return (;witnessed=String[],matched,outcomes)
    trials = isnothing(proposal) ? () : get(proposal,:transitions,())
    complete = Set((t.key,t.version) for t in trials if t.expected.known == t.expected.total && t.expected.known > 0)
    feedback = relation.feedback
    checks = isnothing(feedback) ? () : get(feedback,:transition_checks,())
    observed_ports=Set{String}()
    for check in checks
        for q in get(check,:queries,())
            q.independent || continue
            # The issue persists across receipts; each query_ref still names just
            # this frozen intervention, phase, binding and definition version.
            port=semantic_hash(["endpoint-port",check.key,string(q.window),q.phase,q.operand,q.expected])
            grade=q.agreement==:established ? :supported : q.agreement==:refuted ? :refuted : :unresolved
            outcomes[(port,check.version)]=grade
            if grade==:supported
                push!(matched,port); push!(observed_ports,port)
            end
        end
        id = (check.key,check.version)
        id in complete || continue
        if check.status == :established
            outcomes[id] = :supported
            push!(matched,check.key)
        elseif check.status == :refuted && check.query_status == :refuted
            outcomes[id] = :refuted
        else
            outcomes[id] = :unresolved
        end
    end
    return (;witnessed=union(relation.witnessed_transitions,observed_ports),matched,outcomes)
end

repeated_response(judgments) = length(judgments)>=2 && all(in((:same_at_origin,:same_displaced,:same_no_change)),judgments)
comparison_response_value(series) = Base.structdiff(series.response,(state_history=nothing,source_domain=nothing))

function comparison_history_equivalent(left,right)
    lhs=get(left.response,:state_history,nothing)
    rhs=get(right.response,:state_history,nothing)
    isnothing(lhs) && isnothing(rhs) && return true
    lhs,rhs=qualified_history_read(lhs),qualified_history_read(rhs)
    return !isnothing(lhs) && !isnothing(rhs) && lhs.scope==rhs.scope && lhs.value==rhs.value
end

function conditional_scope(action,frame,available,state_history=nothing)
    history=isnothing(state_history) ? () : history_read_binding(state_history)
    isnothing(history) && return nothing
    return (action,size(frame),content_hash(vec(frame)),Tuple(sort(available)),history)
end

function register_controlled_pair!(memory,variant)
    original = variant.contrast.original
    comparison_history_equivalent(original,variant) || return nothing
    distinct = compare_response(original.response,variant.response) ∉ (:same_at_origin,:same_no_change)
    for (branch,s) in ((:original,original),(:variant,variant))
        history = get(s.response,:state_history,nothing)
        scope = conditional_scope(s.action,s.frame,s.available,history)
        isnothing(scope) && continue
        reads = unique([variant.ancestors;variant.reads;isnothing(history) ? String[] : history.reads])
        model = (;pair=variant.reads[2],branch,condition=variant.contrast.difference,
            expected=comparison_response_value(s),distinct,reads)
        push!(get!(Vector{NamedTuple},memory.conditionals,scope),model)
    end
end

function controlled_response(memory,obs,action;state_history=nothing)
    isempty(memory.conditionals) && return nothing
    !isnothing(state_history) && get(state_history,:qualification,:declared)!=:observed_public_prefix && return nothing
    scope = conditional_scope(action_key(action),last(obs.frames),obs.available_actions,state_history)
    isnothing(scope) && return nothing
    models = get(memory.conditionals,scope,nothing)
    isnothing(models) && return nothing
    applicable = filter(m->m.pair ∉ memory.withdrawn,models)
    isempty(applicable) && return nothing
    model = last(applicable)
    all(m->m.expected == model.expected,applicable) || return nothing
    history_reads=isnothing(state_history) ? String[] : state_history.reads
    return (;model.branch,model.condition,model.expected,model.distinct,pairs=[m.pair for m in applicable],
        history=last(scope),reads=union(reduce(vcat,(m.reads for m in applicable)),history_reads))
end

function add_response_prediction(rec,item,prediction,query,test)
    reads = unique([rec.before_ref;test.reads])
    if isnothing(prediction)
        prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
            "model_version"=>nothing,"binding"=>[],"action"=>item.action,"guard_truth"=>"unknown",
            "query_scope"=>String[],"predicted_values"=>Dict{String,Any}(),"event_reads"=>reads,
            "enumeration_complete"=>false,"assumptions"=>["test_observed_response"]))
    else
        union!(prediction.payload["event_reads"],reads)
    end
    prediction.payload["predicted_values"][query] = test.expected
    prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
    return prediction
end

function settle_effect_comparison!(memory,before,after,proposal;remaining,context,conditional=nothing,
                                   allow_seed=true,confirmation_done=nothing,local_checks=comparison_local_checks(nothing,nothing),
                                   response_window=:ordered,state_history=nothing)
    obs,next = before.observation,after.observation
    action = action_key(next.action)
    ref = after.event["event_id"]
    boundary = receipt_query_boundary(obs,next)
    actual,footprint = confirmation_response(obs,next)
    window=isnothing(proposal) ? response_window : get(proposal.series.response,:window,:ordered)
    actual=merge(actual,(;window))
    if boundary.reason!=:continuous
        prior = memory.pending
        empty!(memory.completed); empty!(memory.indexed); empty!(memory.tested)
        empty!(memory.conditionals); empty!(memory.withdrawn)
        memory.pending = nothing
        return (;status=:scene_boundary,reason=boundary.reason,seed=isnothing(prior) ? nothing : prior.reads[2],
            event=ref,actual,local_checks)
    end
    # The same isolation rule as observe_effect_confirmation!: a visible
    # change is still evidence, but no repeat group can ever consume it.
    if next.action["id"]==7
        isnothing(memory.pending) && isnothing(proposal) && isnothing(conditional) ||
            error("An isolated intervention entered a response study")
        return (;status=:isolated_observation,event=ref,actual,local_checks)
    end
    conditional_result = if !isnothing(conditional)
        check = compare_response(conditional.expected,actual)
        if check ∉ (:same_at_origin,:same_no_change,:unresolved)
            union!(memory.withdrawn,conditional.pairs)
        end
        (;conditional.pairs,verdict=check)
    end
    if !allow_seed
        isnothing(proposal) && isnothing(memory.pending) ||
            error("Confirmation without a response study cannot bypass a pending comparison")
        return (;status=:confirmation_without_study,event=ref,actual,conditional_result)
    end
    verdict = isnothing(proposal) ? :unjudged : compare_response(proposal.series.response,actual)
    stage = isnothing(proposal) ? :seed : proposal.stage
    if stage == :other_binding && verdict in (:same_at_origin,:same_displaced)
        verdict = actual.origin == expected_comparison(proposal).rebound_origin ? :matches_rebound :
            verdict == :same_at_origin ? :same_fixed_response : :other_displacement
    end
    original=stage==:one_condition ? series_evidence(proposal.series) : nothing
    transferable = Set{Tuple{String,String}}()
    if stage in (:one_condition,:other_binding)
        source_versions = stage == :one_condition ? original.versions : proposal.series.transfer_candidates
        union!(transferable,(id for id in source_versions if get(local_checks.outcomes,id,:unresolved) == :supported))
    end
    shared = stage == :repeat ? intersect(supported_keys(proposal.series),local_checks.matched) :
        Set{String}(first(id) for id in transferable)
    series = memory.pending
    if stage == :repeat
        series === proposal.series && series.action == action && proposal.ordinal == length(series.judgments)+1 ||
            error("Confirmation receipt does not match its pending intervention")
        push!(series.reads,ref)
        push!(series.judgments,verdict)
        push!(series.local_checks,Dict(id=>status for (id,status) in local_checks.outcomes
            if first(id) in series.local_candidates))
    else
        isnothing(series) || error("A pending confirmation was bypassed")
        if !isnothing(proposal)
            action_key(proposal.action) == action || error("Contrast action changed")
            push!(memory.tested,(proposal.series.reads[2],stage,action,context))
        end
        if boundary.terminal
            return (;status=:terminal_observation,stage,verdict,event=ref,actual,conditional_result,matched_local=sort!(collect(shared)))
        end
        if !actual.changed && stage != :one_condition
            return (;status=:no_change,stage,verdict,event=ref,conditional_result,matched_local=sort!(collect(shared)))
        end
        reads = [before.event["event_id"],ref]
        # A new binding is comparable only after the controlled condition and
        # both of its subsequent repeats have reproduced the response.
        ready = stage == :one_condition && original.reproduced
        if !isnothing(state_history) && (get(state_history,:at,nothing)!=first(reads) ||
                get(state_history,:qualification,:declared)!=:observed_public_prefix)
            state_history=merge(state_history,(qualification=:unknown_update,value=nothing))
        end
        source_domain=(obs.game_id,obs.guid,obs.levels_completed)
        saved=merge(actual,(;source_domain))
        isnothing(state_history) || (saved=merge(saved,(;state_history)))
        series = EffectSeries(action,last(obs.frames),copy(obs.available_actions),saved,footprint,
            reads,isnothing(proposal) ? String[] : unique([proposal.series.ancestors;proposal.series.reads]),
            Symbol[],stage,ready,0,Set{String}(local_checks.witnessed),Dict{Tuple{String,String},Symbol}[],
            stage == :one_condition ? transferable : Set{Tuple{String,String}}(),
            stage == :one_condition ? (;original=proposal.series,difference=proposal.condition) : nothing)
        memory.pending = series
    end
    repeats = length(series.judgments)
    proof=series_evidence(series)
    confidence=proof.confidence
    versions=intersect(series.transfer_candidates,proof.versions)
    step=study_step(series,proof,confirmation_done,boundary.terminal,remaining,
        action[1] in next.available_actions,versions)
    status=step.status
    if status==:completed
        series.contrast_strength=proof.strength
        series.transfer_candidates=versions
        series.transfer_ready=step.transferable
        if step.keep
            key = (series.stage,series.action,content_hash(vec(series.frame)),size(series.frame),
                Tuple(sort(series.available)),comparison_response_value(series),Tuple(series.judgments),
                history_read_binding(get(series.response,:state_history,nothing)),
                Tuple(Tuple(sort!(collect(checks))) for checks in series.local_checks),
                Tuple(sort!(collect(series.transfer_candidates))),
                isnothing(series.contrast) ? nothing : series.contrast.original.reads[2])
            if key ∉ memory.indexed
                push!(memory.indexed,key)
                push!(memory.completed,series)
                step.qualified && register_controlled_pair!(memory,series)
            end
        end
    end
    status == :pending || (memory.pending = nothing)
    return (;status,stage,verdict,event=ref,seed=series.reads[2],repeats,judgments=copy(series.judgments),actual,conditional_result,matched_local=sort!(collect(shared)),
        confidence,twice_supported_local=repeats >= 2 ? sort!(collect(supported_keys(series,proof))) : String[])
end


