function open_repair_evaluation(model,frame,groups,action,history,meters,before;transients=nothing)
    return candidate_evaluation(model,frame,groups,enclosure_pairs(groups),action,history;
        source=before,meters,transients,components=color_components(frame))
end

function open_repair_consumer(model,frame,groups,action,history,meters,before;transients=nothing)
    result=open_repair_evaluation(model,frame,groups,action,history,meters,before;transients)
    return (;version=active_id(model),meaning=mechanism_digest(model),model.condition.feasible,
        truth=result.truth,reason=result.reason)
end

function effect_key_values(model)
    if !isnothing(model.output_relation)
        return model.family==:pigment ? [first(model.values)] : Int[]
    end
    return model.family in (:selection,:count,:measurement) ? Int[] : model.values
end

function joint_output_revision(scope,rows)
    return semantic_hash([scope,rows])
end

"""Read the compatible measured tuples on the original published output carrier."""
function joint_prediction_with_observations(prediction,observed)
    length(observed)>1 && any(r->r.row==prediction.row,observed) || return prediction
    alternatives=sort!(copy(observed);by=r->r.row)
    revision=joint_output_revision(prediction.scope,getproperty.(alternatives,:row))
    return merge(prediction,(;alternatives,revision))
end

function observed_joint_alternatives(selected,rule,access,domain,frame_ref,action,groups)
    parts=selected.fragments
    isempty(parts) && return selected
    first_part=first(parts)
    hasproperty(first_part,:joint_prediction) || return selected
    # The visual read must distinguish the bound support without assuming the predicted endpoint.
    all(p->p.family==:translation ? unique_joint_motion_source(p.basis,groups) :
        p.family==:pigment || quantity_output(p.family),parts) || return selected
    image=typed_joint_image(rule)
    input=joint_input_tables(rule.effects,parts,image)
    scope=semantic_hash([rule.id,domain,frame_ref,action,program_input.(parts),input])
    prediction=joint_prediction_with_observations(merge(first_part.joint_prediction,(;scope)),
        get(access.joint_output_events,scope,()))
    if joint_alternatives(prediction)
        widths=image.widths
        ends=cumsum(widths)
        fragments=map(eachindex(parts)) do i
            columns=ends[i]-widths[i]+1:ends[i]
            projection=unique([r.row[columns] for r in prediction.alternatives])
            merge(parts[i],(;joint_prediction=prediction,expected_rows=projection))
        end
        return (;truth=unknown_truth,fragments,reason="competing_joint_outputs")
    end
    return merge(selected,(;fragments=[merge(p,(joint_prediction=prediction,)) for p in parts]))
end

function candidate_evaluation(active, before, groups, enclosure, action, history; transients=nothing,meters=(),components=nothing,
                              observed_click=nothing,trained_click=nothing,role_index=nothing,relative_transfer=false,source=nothing,
                              rule=active.rule,numeric_cache=nothing,guard_leaves_cache=nothing)
    history=guard_input(history,action["id"])
    binding_guard = isempty(active.condition.atoms) || !active.condition.feasible ? nothing :
        parts -> effect_condition_truth(active.condition.atoms,parts,before,history;transients,source,components,default=default_effect_port(rule.effects))
    role_condition = binding_role(active.condition,guard_leaves_cache)
    if source isa GuardQueryFrame
        source.frame === before || error("Open prediction belongs to another before frame")
    end
    before_ref=source isa GuardQueryFrame ? source.event : source
    result = evaluate_joint_rule(rule,before,groups,enclosure,action;
        meters,observed_click,trained_click,role_index,relative_transfer,binding_guard,role_condition,history,before_ref,numeric_cache)
    assessable_binding(result) || return result
    scope = measured_scope(result.fragments)
    if !isnothing(scope) && scope ∉ active.meter_scopes
        return (truth=unknown_truth,fragments=result.fragments,reason="measurement_interaction_unproved")
    end
    active.condition.feasible ||
        return (truth=unknown_truth,fragments=result.fragments,reason="unresolved_condition")
    truth = effect_condition_truth(active.condition.atoms,result.fragments,before,history;transients,source,components)
    truth == proven && return result
    return (truth, fragments=result.fragments, reason=
        truth == disproven ? "learned_condition_false" : "learned_condition_unknown")
end

function effect_qualification_withdrawal(feedback,definition,qualification)
    previous=get(feedback,(definition,qualification),nothing)
    return !isnothing(previous) && previous.status==:refuted ? previous.event : nothing
end

function effect_control_support(evidence)
    (isnothing(evidence) || evidence.status!=:supported) && return nothing
    return get(evidence,:control_validation,evidence)
end

control_training_reads(claim) = view(claim.reads,1:claim.qualification_origin.read_count)

function freeze_parent_predictions(item,training)
    forecasts=map(item.forecasts) do group
        group.claims isa ProjectedClaims &&
            all(q->!hasproperty(q,:qualification_origin),group.claims.bodies) && return group
        parents=Dict{Int,Vector{NamedTuple}}()
        claims=map(group.claims) do q
            q.holds===true && !isempty(get(get(q,:qualification_origin,(;)),:ancestor_evidence,())) || return q
            comparisons=get!(parents,q.port) do
                part=group.choice.fragments[q.port]
                relation=group.choice.model.effects[q.port].output_relation
                sources=training(relation.structure)
                sources.evidence==q.qualification_origin.ancestor_evidence ||
                    error("Parent comparison changed the original prediction sources")
                NamedTuple[bound_parent_predictions(relation,part.output_inputs,q.output_reads,q.before_ref,sources.families)...]
            end
            return isempty(comparisons) ? q : merge(q,(parent_predictions=comparisons,))
        end
        return merge(group,(;claims))
    end
    return merge(item,(;forecasts))
end

function residual_omission_probe(q)
    comparison=q.residual_omissions
    head=first(q.output_reads)
    # Other guards or receipts supporting this same bound comparison do not add votes.
    scope=semantic_hash(["residual_omission",q.definition_version,q.context,q.port,head.scope,q.value,
        comparison.values,comparison.baseline,[(r.column,r.expected) for r in comparison.rivals]])
    return (;scope,query=q.query_ref,head.definition)
end

function residual_omission_for_action(effect,action)
    relation=effect.output_relation
    return hasproperty(relation,:residual_partition) &&
        any(w->w.same_action && w.action==action,relation.residual_partition.minimality.omissions)
end

Base.@nospecializeinfer function residual_omission_comparison(@nospecialize(q),@nospecialize(choice),
        tasks,domain,action,groups,historical)
    historical || q.before_ref ∉ control_training_reads(q) || return nothing
    part=choice.fragments[q.port]
    hasproperty(part,:output_inputs) || return nothing
    effect=choice.model.effects[q.port]
    rel=effect.output_relation
    hasproperty(rel,:residual_partition) || return nothing
    task=get(tasks,q.qualification_origin.question,nothing)
    isnothing(task) && return nothing
    scope=quantity_output(effect.family) ? numeric_read_contract(effect,part;value_only=true) : nothing
    function scoped(s)
        get(s,:domain,nothing)==domain || return false
        isnothing(scope) && return true
        source=get(s,:numeric_scope,nothing)
        return !isnothing(source) && (source.instance,source.unit,source.capacity,source.source)==
            (scope.instance,scope.unit,scope.capacity,scope.source)
    end
    witnesses=filter(rel.residual_partition.minimality.omissions) do w
        w.same_action && w.action==action && all(ref->any(s->s.event==ref && scoped(s),task.front.sources),w.events)
    end
    isempty(witnesses) && return nothing
    effect.family==:translation && !unique_joint_motion_source(part.basis,groups) && return nothing
    capacity=isnothing(scope) ? nothing : scope.capacity
    try
        return bound_residual_omissions(rel,part.output_inputs,q.value,witnesses,q.before_ref;capacity)
    catch ex
        ex isa OverflowError || rethrow()
        return nothing
    end
end

function freeze_residual_omissions(item,knowledge,observation,groups;historical=false)
    domain=trial_domain(observation)
    action=action_key(item.action)
    forecasts=nothing
    for (i,group) in enumerate(item.forecasts)
        any(effect->residual_omission_for_action(effect,action),group.choice.model.effects) || continue
        claims=nothing
        for (j,q) in enumerate(group.claims)
            !hasproperty(q,:residual_omissions) && q.holds===true && q.semantics==:sufficient &&
                hasproperty(q,:qualification_origin) || continue
            comparison=residual_omission_comparison(q,group.choice,knowledge.constructions.tasks,
                domain,action,groups,historical)
            isnothing(comparison) && continue
            # These heterogeneous records stay in declaration order. Use a fixed
            # element type to avoid joining their types as variants are added.
            isnothing(claims) && (claims=NamedTuple[row for row in group.claims])
            claims[j]=merge(q,(residual_omissions=comparison,))
        end
        isnothing(claims) && continue
        isnothing(forecasts) && (forecasts=NamedTuple[row for row in item.forecasts])
        forecasts[i]=merge(group,(;claims))
    end
    return isnothing(forecasts) ? item : merge(item,(;forecasts))
end

function residual_omission_actions(knowledge)
    actions=Set{PublicActionKey}()
    for model in Iterators.flatten((knowledge.active,values(knowledge.observed_conditions))), effect in model.rule.effects
        relation=effect.output_relation
        hasproperty(relation,:residual_partition) || continue
        for witness in relation.residual_partition.minimality.omissions
            witness.same_action && !isnothing(witness.action) && push!(actions,witness.action)
        end
    end
    return sort!(collect(actions))
end

const REVALIDATE_TYPED_OUTPUT_HEAD = Base.ScopedValues.ScopedValue(true)

function typed_output_revalidation(feedback,definition,qualification,reads,sequences;include_head)
    support=effect_control_support(get(feedback,(definition,qualification),nothing))
    cutoff(e)=isnothing(sequences) ? get(e,:sequence,0) : get(sequences,e.event,get(e,:sequence,0))
    pending=NamedTuple[]
    events=String[]
    for dependency in Iterators.drop(reads,Int(!include_head))
        refutation=get(feedback,(dependency.definition,dependency.scope),nothing)
        isnothing(refutation) && continue
        push!(events,refutation.event)
        if !isnothing(support) &&
                (support.event==refutation.event || cutoff(support)>=cutoff(refutation)>0)
            push!(events,support.event)
            continue
        end
        push!(pending,(;dependency...,refutation.event,refutation.query))
    end
    return (;pending,events)
end

const ScalarEffectExpression = NamedTuple{(:code,:ports,:guard),T} where {T<:Tuple{String,Tuple{Vararg{String}},Tuple{Vararg{NumericAtom}}}}
const EffectDefinitionBucket = Dict{String,NTuple{2,String}}

struct EffectExpressionEncoding
    bytes::Vector{UInt8}
    key::String
end

struct EffectDefinitionPass
    encodings::Dict{ScalarEffectExpression,EffectExpressionEncoding}
    hashes::Dict{Tuple{String,String},EffectDefinitionBucket}
end
EffectDefinitionPass() = EffectDefinitionPass(Dict{ScalarEffectExpression,EffectExpressionEncoding}(),
    Dict{Tuple{String,String},EffectDefinitionBucket}())

include("RankingAttempts.jl")
include("CountPlan.jl")

mutable struct EffectDefinitionMemo
    owner::Task
    previous::EffectDefinitionPass
    current::EffectDefinitionPass
    projection::DeclarationProjectionMemory
    feedback_keys::Set{Tuple{String,String}}
    feedback_digests::Set{String}
    budget::Int
    remaining::Int
    planner::Union{Nothing,CountPlanMemory}
end
EffectDefinitionMemo(;budget=16*1024^2,plan_version=0,compare_definitions=false) =
    EffectDefinitionMemo(current_task(),EffectDefinitionPass(),EffectDefinitionPass(),DeclarationProjectionMemory(),
        Set{Tuple{String,String}}(),Set{String}(),budget,budget,plan_version==1 ? CountPlanMemory(;compare_definitions) : nothing)

const EFFECT_DEFINITION_MEMO = Base.ScopedValues.ScopedValue{Union{Nothing,EffectDefinitionMemo}}(nothing)

function effect_definition_memo()
    memo=EFFECT_DEFINITION_MEMO[]
    # Scoped values are inherited by child tasks. Sharing the mutable cache
    # is unnecessary for their independent evaluation of the same recipes.
    return isnothing(memo) || memo.owner !== current_task() ? nothing : memo
end

function next_effect_definition_prefix!()
    memo=effect_definition_memo()
    isnothing(memo) && return
    # Retain only definitions revisited at adjacent public prefixes.
    if !isnothing(memo.planner) && !isnothing(memo.planner.definition_reads)
        empty!(memo.planner.definition_reads)
    end
    memo.previous=memo.current
    memo.current=EffectDefinitionPass()
    memo.remaining=memo.budget
end

function reserve_effect_definition_bytes!(memo,bytes)
    bytes<=memo.remaining || return false
    memo.remaining-=bytes
    return true
end

function effect_expression_wire(expression)
    bytes=JSON.json(Vector{UInt8},expression)
    return EffectExpressionEncoding(bytes,String(copy(bytes)))
end

# Scalar syntax contains only strings, tuples and integer guard literals.
# Other expression objects can borrow mutable data and are lowered afresh.
effect_expression_encoding(expression,::EffectDefinitionMemo) = effect_expression_wire(expression)
effect_expression_encoding(expression,::Nothing) = JSON.json(Vector{UInt8},expression)

function effect_expression_encoding(expression::ScalarEffectExpression,memo::EffectDefinitionMemo)
    current=memo.current.encodings
    previous=memo.previous.encodings
    cached=get(current,expression,nothing)
    isnothing(cached) || return cached
    encoded=get(previous,expression,nothing)
    isnothing(encoded) && (encoded=effect_expression_wire(expression))
    reserve_effect_definition_bytes!(memo,2*length(encoded.bytes)+128) && (current[expression]=encoded)
    return encoded
end

effect_definition_groups(::Nothing,head,guard) = (nothing,nothing)

function effect_definition_groups(memo::EffectDefinitionMemo,head,guard)
    # These are the exact bytes that precede the per-outcome JSON in the
    # definition hash. Receipt identity and qualifications are bound below.
    key=(head,String(copy(guard)))
    current=get(memo.current.hashes,key,nothing)
    if isnothing(current) && reserve_effect_definition_bytes!(memo,sizeof(head)+length(guard)+128)
        current=get!(EffectDefinitionBucket,memo.current.hashes,key)
    end
    return current,get(memo.previous.hashes,key,nothing)
end

include("DefinitionDigests.jl")

function effect_definition_pair(prefix,encoded::Vector{UInt8})
    expression_prefix=copy(prefix)
    SHA.update!(expression_prefix,encoded)
    return (complete_query_hash(expression_prefix,",\"sufficient\"]"),
            complete_query_hash(expression_prefix,",\"total\"]"))
end

effect_definition_ids!(::Nothing,groups,prefix,encoded) = effect_definition_pair(prefix,encoded)

function effect_definition_ids!(memo::EffectDefinitionMemo,groups,prefix,encoded::EffectExpressionEncoding)
    current,previous=groups
    cached=isnothing(current) ? nothing : get(current,encoded.key,nothing)
    isnothing(cached) || return cached
    ids=isnothing(previous) ? nothing : get(previous,encoded.key,nothing)
    isnothing(ids) && (ids=effect_definition_pair(prefix,encoded.bytes))
    if !isnothing(current) && reserve_effect_definition_bytes!(memo,length(encoded.bytes)+192)
        current[encoded.key]=ids
    end
    return ids
end

# Keep latent explanations on their source frontier. Only the present
# action's declaration agenda can omit new questions. Neither knowledge nor
# previous answers, exclusions, or control grants are rewritten here.
include("CountDemand.jl")
include("CountComparisons.jl")

mutable struct MeterActivation
    projection::MeterRoleProjection
    channels::Dict{String,Int}
    eligible::Dict{String,Bool}
    ports::Int
    candidates::Int
    protected::Int
    dormant::Int
    version::Int
    digests::Union{Nothing,Set{String}}
    mixed::Int
    prefiltered::Int
end
MeterActivation(plan,channels;version=1,digests=nothing)=
    MeterActivation(plan,channels,Dict(),0,0,0,0,version,digests,0,0)

# Record only keys that were actually adjudicated. A missing cache, a
# restored or foreign key, or the size bound disables the shortcut. No
# feedback answer or withdrawal is ever read from this transient index.
function index_effect_feedback!(memo,key,query)
    isnothing(memo) && return
    hasproperty(query,:semantic_digest) && hasproperty(query,:qualification) || return
    length(memo.feedback_keys)<memo.budget÷128 || return
    push!(memo.feedback_keys,key)
    push!(memo.feedback_digests,query.semantic_digest)
end

function covered_feedback_digests(feedback,memo)
    isempty(feedback) && return Set{String}()
    isnothing(memo) && return nothing
    length(feedback)<=length(memo.feedback_keys) && all(in(memo.feedback_keys),keys(feedback)) || return nothing
    return memo.feedback_digests
end

# Classify once per proposal, not once per predicate. An empty string in a
# numeric port list denotes the current primary input. Only the other,
# named operands can be verified absences. A mixed expression is eligible
# only when every named operand is such an absence.
option_applicability(o)=get(o,:applicable,get(o,:applicability,proven))

# Delay hashing, proof-column construction and read-set merging until a
# formula really needs an identity. A rejected projection or previously
# seen feedback key still demands the original formula in ordinal order.
function effect_option!(p,pos,memo)
    isassigned(p.materialized,pos) && return p.materialized[pos]
    o=p.alternatives[pos]
    refs=get(o,:reads,nothing)
    if p.direct
        # Display predicates still depend on the calibrated portfolio.
        if any(t->startswith(first(t),"display/"),o.expression.guard)
            refs=p.portfolio
        end
    elseif !isnothing(refs) && all(in(p.portfolio),refs)
        refs=nothing
    end
    return p.materialized[pos]=(;expression=o.expression,value=o.value,applicability=option_applicability(o),
        encoding=effect_expression_encoding(o.expression,memo),reads=refs,
        direct_reads=p.direct ? singleton_count_reads(p.singleton,o.expression,refs) : refs,
        definitions=union(p.references,get(o,:definitions,())))
end

function direct_count_port(effect,part,images)
    effect.family==:count && isnothing(effect.output_relation) && effect.count_domain.include_displays &&
        isempty(effect.count_domain.exclusions) && !isnothing(images) && !isempty(images) &&
        hasproperty(part,:reads) && hasproperty(part,:numeric_state) || return false
    # Only the unmodified union produced by result_model may be factored.
    # A fragment with an extra dependency stays indivisible.
    all(o->o.expression isa ScalarEffectExpression && !isempty(get(o,:reads,())),images) || return false
    return Set(part.reads)==Set(r for o in images for r in o.reads)
end

# A singleton count literal has a proof independent of the other columns
# examined while finding it. Keep that search portfolio in the decision.
# A joint cover, calibrated domain, shifted binding or relation reader must
# retain its original evidence. Never subtract refs from a union: an origin
# can be both a calibration and a necessary training or role event.
const COUNT_SINGLETON_SOURCES=Base.ScopedValues.ScopedValue(false)
function singleton_count_scope(effect,part)
    f=effect.numeric
    (isnothing(f) || isempty(f.order) || get(part,:visibility,nothing)!=effect.visibility) && return nothing
    first_input=get(f.rows[first(f.order)],:guard_input,nothing)
    (isnothing(first_input) || first_input.instance!=part.instance) && return nothing
    training=String[]
    calibration=String[]
    for e in f.order
        row=f.rows[e]
        input=get(row,:guard_input,nothing)
        (isnothing(input) || input.instance!=part.instance) && return nothing
        union!(training,row.reads)
        for meter in input.meters
            union!(calibration,(meter.face.source,meter.calibrated_at))
        end
    end
    all(in(training),calibration) && return nothing
    return (;f,training,calibration)
end

function singleton_count_reads(scope,expr,reads)
    isnothing(scope) && return reads
    length(expr.guard)==1 || return reads
    name,expected=only(expr.guard)
    f=scope.f
    raw(name)=name in COMPONENT_COUNT_FEATURES || haskey(f.role_language,name)
    (raw(name) || name in ("value","command","previous-public-action","role-members","selected-member")) &&
        all(port->isempty(port) || raw(port),expr.ports) || return reads
    term=ScalarProgram(parse(BigInt,expr.code),expr.ports)
    proof=get(get(f.claims,(term,expr.guard),(;)),:numeric_cover,nothing)
    !isnothing(proof) && proof.path=="singleton" && proof.expression==expr &&
        Tuple(proof.literals)==expr.guard || return reads
    # An independent singleton must actually exclude every negative in the
    # original scope, without consulting any other meter feature.
    get(f.rows[proof.anchor].state.features,name,nothing)==expected &&
        all(e->haskey(f.rows[e].state.features,name) && f.rows[e].state.features[name]!=expected,
            proof.negatives) || error("Invalid count singleton witness")
    refs=copy(scope.training)
    for role in (expr.ports...,name)
        haskey(f.role_language,role) && union!(refs,f.role_language[role].reads)
    end
    issetequal(reads,union(refs,scope.calibration)) || error("Unexplained count source")
    return length(refs)<length(reads) ? refs : reads
end

function meter_value_classes(a,options,inactive,digest)
    ordinary=Dict{Int,Vector{Int}}()
    flags=falses(length(options))
    mixed=falses(length(options))
    for (i,o) in enumerate(options)
        o.expression isa ScalarEffectExpression || return nothing
        option_applicability(o)===proven && o.value isa Int || continue
        ports=o.expression.ports
        has_old=false
        other=false
        for name in ports
            isempty(name) && continue
            if inactive(name)
                has_old=true
            else
                other=true
            end
        end
        if !has_old
            push!(get!(Vector{Int},ordinary,o.value),i)
        elseif !other
            flags[i]=true
            mixed[i]=any(isempty,ports)
        end
    end
    for i in eachindex(flags)
        flags[i] && !haskey(ordinary,options[i].value) && (flags[i]=false)
    end
    any(flags) || return nothing
    a.ports+=1
    # The qualification hash includes the semantic digest. In a new scope
    # we can omit entire expression columns before entering the guard loop.
    fresh=!isnothing(a.digests) && digest ∉ a.digests
    return (;flags,account=a,ordinary,mixed,active=fresh ? findall(!,flags) : nothing,
        mixed_count=count(flags .& mixed),size=count(flags))
end

function available_meter_proofs(dormant,p,feedback,memo,groups,prefix,qualification_prefix)
    result=Dict{Int,Int}()
    for (value,positions) in dormant.ordinary
        bits=0
        for pos in positions
            ids=effect_definition_ids!(memo,groups,prefix,effect_option!(p,pos,memo).encoding)
            for (i,definition) in enumerate(ids)
                qualification=complete_query_hash(qualification_prefix,definition,p.qualification_tail)
                isnothing(effect_qualification_withdrawal(feedback,definition,qualification)) && (bits |= i)
            end
            bits==3 && break
        end
        result[value]=bits
    end
    return result
end

function uniquely_absent_meter_role(plan,name)
    record=get(plan.names,name,nothing)
    isnothing(record) && return false
    template,n,verified=record
    verified && n==0 && !isempty(template) && isempty(get(plan.observed,template,())) || return false
    # A second compatible instrument or any incomplete calibration can
    # invalidate attribution even when the raw count happens to be zero.
    length(plan.displays)==plan.bindings && plan.rejected==0 || return false
    width=maximum(first,template)+1
    height=maximum(c->c[2],template)+1
    ink=first(template)[3]
    return count(plan.displays) do d
        m=d.binding
        axis,thickness=meter_axis(m.face.box)==1 ? (width,height) : (height,width)
        ink in (m.face.fill,m.blank) && axis<=d.capacity && thickness==d.thickness
    end == 1
end

function dormant_meter_inputs(a,part,channel,options,digest)
    isnothing(a) && return nothing
    !isnothing(part) && part.family==:count && get(a.channels,channel,0)==1 &&
        hasproperty(part,:numeric_state) && length(options)>1 || return nothing
    slots=part.numeric_state.slots
    function inactive(name)
        get(slots,name,nothing)===0 || return false
        return get!(() -> uniquely_absent_meter_role(a.projection,name),a.eligible,name)
    end
    a.version>=2 && return meter_value_classes(a,options,inactive,digest)
    target=first(options).value
    target isa Int && all(o->o.value===target && option_applicability(o)===proven &&
        o.expression isa ScalarEffectExpression,options) || return nothing
    # An ordinary, independently readable alternative must remain available.
    # Empty or implicit primary inputs are not dormant roles.
    flags=BitVector(!isempty(o.expression.ports) && all(inactive,o.expression.ports) for o in options)
    any(flags) && !all(flags) || return nothing
    a.ports+=1
    return (;flags,account=a)
end

function action_meter_activation(models,work,frame,groups,meters,version,digests)
    isempty(meters) && return nothing
    channels=Dict{String,Int}()
    for model in models, effect in model.rule.effects
        effect.family==:count || continue
        channel=effect_channel(:count,count_domain_ref(effect.count_domain,effect.template))
        channels[channel]=get(channels,channel,0)+1
    end
    isempty(channels) && return nothing
    plan=get(work.projections,(frame,groups,meters),nothing)
    return isnothing(plan) ? nothing : MeterActivation(plan,channels;version,digests)
end

function port_applicability(scoped,truth,applicability)
    return !scoped ? unknown_truth : disproven in (truth,applicability) ? disproven :
        unknown_truth in (truth,applicability) ? unknown_truth : proven
end

function port_projection(queries,p,truth,memo)
    queries isa ProjectedClaims && length(p.alternatives)>1 && isnothing(p.open_owner) &&
        isnothing(p.joint_prediction) && isempty(p.output_reads) || return nothing
    # The ordered alternatives and scope belong to this single frozen port.
    # Equal truth gives equal applicability for this single port. Share only
    # the immutable prediction cells. Keep a fresh matrix of local admissions
    # so a withdrawal or a dormant row never inherits a sibling's authority.
    partitions=p.partitions
    if haskey(partitions,truth)
        saved=partitions[truth]
        isnothing(saved) && return nothing
        prior=queries.programs[saved.index]
        queries.programs[saved.index]=merge(prior,(reuses=prior.reuses+1,))
        return (slots=saved.slots,bindings=zeros(Int,size(saved.bodies)),bodies=saved.bodies)
    end
    partitions[truth]=nothing
    rows=Tuple{Union{Int,Nothing},Truth}[]
    for o in p.alternatives
        o.expression isa ScalarEffectExpression && o.value isa Union{Int,Nothing} || return nothing
        push!(rows,(o.value,port_applicability(p.scoped,truth,option_applicability(o))))
    end
    memory=isnothing(memo) ? DeclarationProjectionMemory() : memo.projection
    plan=discover_projection!(memory,rows)
    # For a proven, readable pair one shared body can represent both values.
    # An unresolved total is a control dispute, even if both abstain. Compare actual
    # column counts, not just a fraction of the original expression count.
    if COUNT_BRANCH_DEMAND[]
        bodies=sum(i->rows[i][2]===proven && !isnothing(rows[i][1]) ? 1 : 2,plan.leaders)
        bodies<length(rows)*2 || return nothing
    else
        2length(plan.leaders)<=length(rows) || return nothing
    end
    push!(queries.programs,(;plan.columns,plan.transferred,plan.refinements,verified=length(rows),reuses=0))
    bodies=zeros(Int,2,length(plan.leaders))
    partitions[truth]=(;plan.slots,index=length(queries.programs),bodies)
    return (;plan.slots,bindings=zeros(Int,size(bodies)),bodies)
end

# A direct count port reads one formula at each position. Consecutive
# predicates can have identical evidence, even when they disagree. Cache
# just the ordered union, never a predicate, qualification or conclusion.
mutable struct CountReadUnion
    formula::Vector{String}
    frozen::Vector{String}
    output::Vector{String}
    generation::Int
end

mutable struct CountReadBatch
    base::Union{Nothing,Vector{String}}
    direct::Bool
    generation::Int
    rows::Vector{Union{Nothing,CountReadUnion}}
    groups::Dict{Vector{String},CountReadUnion}
    lookups::Int
    hits::Int
    unions::Int
    outputs::Int
end

CountReadBatch(n)=CountReadBatch(nothing,false,0,Vector{Union{Nothing,CountReadUnion}}(nothing,n),Dict(),0,0,0,0)

function bind_count_reads!(batch::CountReadBatch,reads,direct)
    if batch.base!=reads || batch.direct!=direct
        if !isnothing(batch.base)
            empty!(batch.groups)
            fill!(batch.rows,nothing)
        end
        batch.base=copy(reads)
        batch.direct=direct
    end
    batch.generation+=1
end

function count_position_reads!(batch::CountReadBatch,position,formula)
    column=batch.rows[position]
    if !isnothing(column) && column.formula==formula
        batch.hits+=1
    else
        batch.lookups+=1
        column=get(batch.groups,formula,nothing)
        if isnothing(column)
            key=copy(formula)
            merged=union(batch.base::Vector{String},key)
            column=CountReadUnion(key,copy(merged),merged,batch.generation)
            batch.groups[key]=column
            batch.unions+=1
            batch.outputs+=1
        end
        batch.rows[position]=column
    end
    # Equal formulas in one predicate shared an output before this optimization.
    # A different predicate must still own its own mutable vector.
    if column.generation!=batch.generation
        column.output=copy(column.frozen)
        column.generation=batch.generation
        batch.outputs+=1
    end
    column.output
end

function append_effect_port_queries!(queries,retired,feedback,p,reads,guard_bytes,predicate,truth,
                                    relation_reads,scope,recipes=nothing,columns=nothing)
    emit(prefix)=emit_effect_port_queries!(prefix,queries,retired,feedback,p,reads,guard_bytes,
        predicate,truth,relation_reads,scope,recipes,columns)
    length(p.alternatives)>1 && return with_definition_prefix(emit,p.definition_head,guard_bytes)
    emit(query_hash_prefix(p.definition_head,guard_bytes,","))
end

function emit_effect_port_queries!(definition_prefix,queries,retired,feedback,p,reads,guard_bytes,
                                   predicate,truth,relation_reads,scope,recipes,columns)
    (;version,digest,context,before_ref,action,qualification_prefix,definition_memo) = scope
    definition_groups=effect_definition_groups(definition_memo,p.definition_head,guard_bytes)
    isnothing(scope.attempted) || (scope.attempted[]+=2length(p.alternatives))
    plan=port_projection(queries,p,truth,definition_memo)
    branch=isnothing(plan) ? nothing : (;predicate,relation_reads)
    dormant=isnothing(plan) || !p.scoped ? nothing : get(p,:dormant,nothing)
    represented=0
    available=nothing
    positions=eachindex(p.alternatives)
    if !isnothing(dormant)
        a=dormant.account
        if a.version==1
            truth==unknown_truth && (dormant=nothing)
        elseif isnothing(dormant.active)
            available=available_meter_proofs(dormant,p,feedback,definition_memo,definition_groups,
                definition_prefix,qualification_prefix)
        else
            # An unresolved outer predicate stays unresolved for its
            # representative. No positive answer is inferred from it.
            positions=dormant.active
            a.candidates+=2*dormant.size
            a.dormant+=2*dormant.size
            a.prefiltered+=2*dormant.size
            a.mixed+=2*dormant.mixed_count
        end
    end
    combined_reads=isnothing(columns) && p.direct ? Dict{Vector{String},Vector{String}}() : nothing
    isnothing(columns) || bind_count_reads!(columns,reads,isempty(relation_reads))
    for position in positions
        # A second mixed anchor has the same verified witnesses and ordered
        # alternatives. It only needs the leading pair to expose its truth.
        !isnothing(recipes) && truth===unknown_truth && position!=first(positions) && break
        outcome=effect_option!(p,position,definition_memo)
        all_reads = if !isnothing(columns)
            count_position_reads!(columns,position,columns.direct ? outcome.direct_reads : outcome.reads)
        elseif !isnothing(combined_reads)
            formula=isempty(relation_reads) ? outcome.direct_reads : outcome.reads
            get!(() -> union(reads,formula),combined_reads,formula)
        else
            isnothing(outcome.reads) || all(ref->ref in reads,outcome.reads) ? reads : union(reads,outcome.reads)
        end
        if !isnothing(recipes) && position!=first(positions)
            push!(recipes,CountFormula(outcome.expression,all_reads,outcome.definitions))
            continue
        end
        definitions=effect_definition_ids!(definition_memo,definition_groups,definition_prefix,outcome.encoding)
        combined=port_applicability(p.scoped,truth,outcome.applicability)
        guard = string(combined)
        qualification_origin=isnothing(p.output_origin) ? nothing :
            (;p.output_origin...,read_count=length(all_reads),read_sha256=semantic_hash(all_reads))
        for (semantics,definition) in zip((:sufficient,:total),definitions)
            # The index covers all prior qualifications, including withdrawals.
            # An exact definition may be absent even when its channel is not.
            untried=!isnothing(plan) && !isnothing(scope.feedback_definitions) && definition ∉ scope.feedback_definitions
            qualification = untried ? AliasScope(qualification_prefix,p.qualification_tail) :
                complete_query_hash(qualification_prefix,definition,p.qualification_tail)
            if !isnothing(dormant) && dormant.flags[position]
                a=dormant.account
                a.candidates+=1
                # Protected keys remain distinct. A revoked replacement can
                # cover neither its own semantic nor a different prediction.
                bit=semantics==:total ? 2 : 1
                proofs=isnothing(available) ? represented : available[outcome.value]
                if (proofs & bit)!=0 && (untried || !haskey(feedback,(definition,qualification)))
                    a.dormant+=1
                    a.version>=2 && dormant.mixed[position] && (a.mixed+=1)
                    continue
                end
                a.protected+=1
            end
            cause=untried ? nothing : effect_qualification_withdrawal(feedback,definition,qualification)
            revoked=!isnothing(cause)
            revoked && isnothing(retired) && continue
            holds = isnothing(outcome.value) || joint_alternatives(p.joint_prediction) ? nothing : combined==proven ? true :
                combined==disproven && semantics==:total ? false : nothing
            if !revoked && !isnothing(dormant) && !dormant.flags[position]
                represented |= semantics==:total ? 2 : 1
            end
            if !revoked && !isnothing(plan)
                row,column=semantics==:total ? 2 : 1,plan.slots[position]
                # Only the pure answer is common. Definition, qualification,
                # evidence, withdrawal and receipt identities stay separate.
                paired=COUNT_BRANCH_DEMAND[] && semantics===:total && holds===true &&
                    plan.bindings[1,column]!=0
                paired && (row=1)
                local_slot=plan.bindings[row,column]
                slot=iszero(local_slot) ? plan.bodies[row,column] : local_slot
                if slot!=0
                    ref=AliasScope(p.frozen_scope.head,p.frozen_scope.tail)
                    alias=DeclarationAlias(definition,qualification,ref,outcome.expression,
                        all_reads,outcome.definitions,paired ? (;predicate,relation_reads,semantics) :
                            iszero(local_slot) ? branch : nothing)
                    append_alias!(queries,slot,alias)
                    continue
                end
            end
            if untried
                qualification=complete_query_hash(qualification_prefix,definition,p.qualification_tail)
            end
            query_ref=frozen_query_ref(p.frozen_scope,definition)
            query = (;definition,definition_version=version,semantic_digest=digest,qualification,query_ref,before_ref,
                action,p.operand,window=:final,phase=-1,predicate,semantics,p.channel,context,guard,holds,
                value=outcome.value,reads=all_reads,port=p.slot,source_slice=p.slice,binding=p.witness,p.numeric_scope,
                expression=outcome.expression,relation_reads,definition_reads=outcome.definitions)
            isnothing(p.open_owner) || (query=merge(query,(;p.open_owner)))
            isnothing(p.joint_prediction) || (query=merge(query,(;p.joint_prediction)))
            if !isempty(p.output_reads)
                validation=typed_output_revalidation(feedback,definition,qualification,p.output_reads,scope.sequences;
                    include_head=scope.revalidate_output_head)
                query=merge(query,(;p.output_reads,output_revalidation=validation.pending,reads=union(query.reads,validation.events)))
                isnothing(qualification_origin) || (query=merge(query,(;qualification_origin)))
                if holds===true && isnothing(p.joint_prediction) && !isempty(p.output_count_reads) &&
                        hasproperty(outcome.expression,:definition) &&
                        outcome.expression.definition["stable_id"]==first(p.output_reads).definition
                    query=merge(query,(;p.output_count_reads))
                end
            end
            if hasproperty(outcome.expression,:joint_output)
                confirmation=get(feedback,(definition,qualification),nothing)
                support=effect_control_support(confirmation)
                if !isnothing(support) && get(confirmation,:joint,false)
                    query=merge(query,(;reads=union(query.reads,[support.event])))
                end
            end
            if revoked
                push!(retired,(;query,cause))
            else
                push!(queries,query)
                if !isnothing(plan)
                    plan.bindings[row,column]=plan.bodies[row,column]=length(queries.bodies)
                end
            end
        end
    end
end

# Build this projection once for the read-only ranking pass. Bind it to
# the exact ledger it was derived from, never to an independently supplied
# set of candidate definitions. Settlement happens after ranking returns.
struct EffectFeedbackDomain{D}
    ledger::D
    definitions::Set{String}
    function EffectFeedbackDomain(ledger::D) where D
        new{D}(ledger,Set{String}(first(k) for k in keys(ledger)))
    end
end

# Binding failures cannot emit, retire or defer a declaration. Check the
# same precondition before opening an otherwise empty query in a ranking.
function eligible_effect_binding(active,selected)
    parts=selected.fragments
    reason=selected.reason
    joint=reason=="competing_joint_outputs"
    (active.condition.feasible || joint) && length(parts)==length(active.rule.effects) &&
        (joint || reason in ("joint_role_placement","incomplete_effect_binding","unresolved_joint_output") ||
         (reason in ("published_joint_effects","learned_condition_false","learned_condition_unknown",
            "competing_measurement_successors","measurement_interaction_unproved") && !any(isnothing,parts)))
end

# Each declaration owns one effect query. A sufficient rule with a false guard
# abstains, while a total rule with the same guard predicts absence of this effect.
function frozen_effect_queries(active,selected,frame,history,context,prior;source,transients,components=nothing,
                               origin=nothing,source_frame=nothing,slice_cache=nothing,action=nothing,
                               retired=nothing,state_history=nothing,version=active_id(active),digest=mechanism_digest(active),
                               output_domain=nothing,output_plans=Dict(),sequences=nothing,typed_control_sources=false,
                               prediction_training=nothing,project_declarations=false,activation=nothing,attempted=nothing,
                               count_bases=nothing,demand=nothing,guard_work=nothing,required=false)
    feedback=prior isa EffectFeedbackDomain ? prior.ledger : prior
    feedback_definitions=prior isa EffectFeedbackDomain ? prior.definitions : nothing
    parts, rule = selected.fragments, active.rule
    joint=selected.reason=="competing_joint_outputs"
    eligible_effect_binding(active,selected) || return NamedTuple[]
    separate = selected.reason=="joint_role_placement"
    local_ports=separate ? separated_motion_ports(rule,parts,frame,origin,action) : nothing
    separate && !any(local_ports) && return NamedTuple[]
    partial = separate || selected.reason in ("incomplete_effect_binding","unresolved_joint_output")
    default = default_effect_port(rule.effects)
    local_slices() = [independent_effect_slice(rule,slot,origin,source_frame) for slot in eachindex(parts)]
    need_slices = partial || length(parts)>1
    slices = if need_slices
        if all(isnothing,parts)
            fill(nothing,length(parts))
        else
            isnothing(slice_cache) ? local_slices() : get!(local_slices,slice_cache,rule.id)
        end
    end
    witnesses = need_slices ? [partial_effect_witness(part,model,frame,slice) for (part,model,slice) in zip(parts,rule.effects,slices)] : nothing
    channels = [isnothing(p) ? nothing : scope_key(p) for p in parts]
    operands = [isnothing(p) ? nothing : program_input(p) for p in parts]
    before_ref = source isa GuardQueryFrame ? source.event : source isa AbstractString ? source : nothing
    queries = project_declarations && !joint ? ProjectedClaims() : NamedTuple[]
    history_cell = history_read_binding(state_history)
    scope=(;version,digest,context,before_ref,action,sequences,typed_control_sources,attempted,feedback_definitions,
        revalidate_output_head=REVALIDATE_TYPED_OUTPUT_HEAD[],
        qualification_prefix=query_hash_prefix("[",canonical_bytes(digest),",\""),definition_memo=effect_definition_memo())
    qual_scope=string("\",",canonical_bytes(context),",",canonical_bytes(history_cell),",")
    ports=map(eachindex(parts)) do slot
        part=parts[slot]
        channel=isnothing(part) ? string("unbound:",rule.id,":",slot) : channels[slot]
        slice=need_slices ? slices[slot] : nothing
        witness=need_slices ? witnesses[slot] : nothing
        scoped=!partial || (!isnothing(slice) && !isnothing(witness) && count(==(channel),channels)==1)
        images=isnothing(part) ? nothing : get(part,:images,nothing)
        expected=isnothing(part) ? nothing : part.expected
        expression=isnothing(part) ? nothing : get(part,:expression,nothing)
        options=isnothing(images) ? [(;expression,value=expected)] : images
        common_reads=isnothing(part) ? String[] : get(part,:reads,String[])
        direct=!isnothing(count_bases) && !partial && !joint && length(parts)==1 &&
            direct_count_port(rule.effects[slot],part,images)
        alternatives=options
        materialized=Vector{NamedTuple}(undef,length(options))
        operand=operands[slot]
        output_reads=NamedTuple[]
        output_count_reads=()
        training=nothing
        if !isnothing(output_domain) && !isnothing(action) && hasproperty(part,:output_inputs) &&
                hasproperty(expression,:definition)
            plan=get!(output_plans,expression.definition["stable_id"]) do
                parents=isnothing(prediction_training) ? nothing : prediction_training(expression)
                (;reads=typed_output_read_plan(expression),parents)
            end
            output_reads=bound_output_reads(plan.reads,part.output_inputs,output_domain,action,operand)
            captured=get(part,:count_reads,())
            if !isempty(captured) && !isempty(output_reads)
                head=first(output_reads)
                output_count_reads=Tuple(merge(head,read) for read in captured)
            end
            training=plan.parents
        end
        output_origin=if typed_control_sources && !isempty(output_reads)
            certificate=output_task_certificate(rule.effects[slot].output_relation)
            isnothing(certificate) && error("Typed output reads lack a construction question and evidence")
            evidence_source=(question=certificate.question,evidence=certificate.evidence_ref)
            isnothing(training) || isempty(training.evidence) ? evidence_source :
                merge(evidence_source,(ancestor_evidence=training.evidence,))
        end
        reads=direct ? String[] : common_reads
        isnothing(training) || isempty(training.reads) || (reads=union(reads,training.reads))
        partitions=queries isa ProjectedClaims && length(alternatives)>1 ? Dict{Truth,Union{Nothing,NamedTuple}}() : nothing
        dormant=isnothing(partitions) || !scoped || !isempty(output_reads) || !isnothing(rule.effects[slot].output_relation) ?
            nothing : dormant_meter_inputs(activation,part,channel,alternatives,digest)
        return (;slot,channel,slice,witness,scoped,operand,alternatives,partitions,dormant,output_reads,output_count_reads,output_origin,
            singleton=direct && COUNT_SINGLETON_SOURCES[] ? singleton_count_scope(rule.effects[slot],part) : nothing,
            materialized,direct,portfolio=common_reads,references=rule.references,
            joint_prediction=isnothing(part) ? nothing : get(part,:joint_prediction,nothing),
            open_owner=isnothing(rule.effects[slot].output_relation) ? nothing : rule.id,
            numeric_scope=isnothing(images) && (isnothing(expression) || !quantity_output(part.family)) ?
                nothing : semantic_hash([version,slot,channel]),
            reads,
            slice_reads=isnothing(slice) ? String[] : [slice.before;slice.reads],
            definition_head=string("[",JSON.json(rule.id),",",JSON.json(channel),","),
            qualification_tail=sha_input(string(qual_scope,canonical_bytes(operand),"]")),
            frozen_scope=frozen_port_scope(version,operand,before_ref,action,context,slot))
    end
    if joint
        prediction=first(parts).joint_prediction
        evidence=String[ref for row in prediction.alternatives for ref in (row.event,row.before)]
        guard=JSON.json(Vector{UInt8},["joint_output",prediction.revision])
        predicate=content_hash(guard)
        for p in ports
            reads=unique([rule.training_event;p.reads;p.slice_reads;evidence])
            append_effect_port_queries!(queries,retired,feedback,p,reads,guard,predicate,proven,(),scope)
        end
        return queries
    end
    guards=guard_alternatives(active.condition.atoms)
    inputs=guard_input(history,isnothing(action) ? rule.action_id : action["id"])
    probe(g)=effect_guard_predictions(g,parts,frame,inputs;source,transients,parts=components,default)
    evaluated=forecast=nothing
    started=zero(UInt64)
    if !isnothing(demand) && length(ports)==1 && !partial && only(rule.effects).family==:count
        if isnothing(guard_work)
            evaluated=count_branch_plan!(demand,only(ports),only(rule.effects),activation,digest,guards,active.condition,probe)
        else
            evaluated,forecast=begin_count_plan!(guard_work,demand,only(ports),only(rule.effects),activation,
                digest,guards,active.condition,probe,frame)
            started=time_ns()
        end
    end
    partition=isnothing(evaluated) || !COUNT_PARTITION[] || isnothing(forecast) ||
        !(queries isa ProjectedClaims) ? nothing :
        count_partition(only(ports),evaluated,guards,active.condition,demand[])
    recipes=nothing
    if !isnothing(forecast) && !isnothing(scope.definition_memo) && !isnothing(scope.definition_memo.planner)
        physical=isnothing(partition) ? nothing :
            count_physical_plan(scope.definition_memo.planner,only(ports),demand[],action,required)
        demand[]=merge(demand[],(;physical))
        if !isnothing(physical)
            if physical.reason=="on_demand"
                recipes=CountFormula[]
            else
                partition=nothing
            end
        end
    end
    columns=length(ports)==1 && only(ports).direct && length(guards)>1 &&
        length(only(ports).alternatives)>1 && isnothing(recipes) &&
        (isnothing(evaluated) || isempty(demand[].deferred)) ?
        CountReadBatch(length(only(ports).alternatives)) : nothing
    for (index,terms) in enumerate(guards)
        # A guard that depends on a joint role binding cannot be transferred
        # to a different spacing. Re-read only the same local role below.
        separate && any(t->inner_predicate(t) isa Union{RelationPredicate,RoleBoundary},terms) && continue
        !isnothing(evaluated) && index>1 && !isempty(demand[].deferred) && continue
        witnesses_for_guard=guard_witnesses(active.condition,terms)
        reads_by_port=[unique([rule.training_event;witnesses_for_guard;active.condition.excluded;p.reads;p.slice_reads])
            for p in ports]
        branches=isnothing(evaluated) ? probe(terms) : (evaluated[index],)
        for branch in branches
            guard_bytes=JSON.json(Vector{UInt8},branch.guard)
            predicate=content_hash(guard_bytes)
            relation_reads=get(branch,:relations,())
            method_reads=String[ref for r in relation_reads for ref in get(r,:method_reads,())]
            for p in ports
                if separate
                    local_ports[p.slot] && p.scoped || continue
                    any(terms) do t
                        t isa EffectPortPredicate && return t.port!=p.slot
                        spatial=t isa Union{RelativeComponentColor,DestinationColor} ||
                            t isa Union{ContrastGuard,GapGuard} && t.op!=:command_count
                        spatial && default!=p.slot
                    end && continue
                end
                reads=isempty(method_reads) ? reads_by_port[p.slot] : union(reads_by_port[p.slot],method_reads)
                if p.direct
                    # One frozen base per predicate. Never subtract sibling
                    # evidence from a union that also contains guard reads.
                    base=isnothing(state_history) ? reads : union(reads,state_history.reads)
                    push!(count_bases,(;predicate,reads=base))
                end
                if !isnothing(partition) && partition.leaders[index]!=index
                    postpone_count_branch!(partition,index,guard_bytes,predicate,branch.truth,p,attempted)
                    continue
                end
                isnothing(recipes) || push!(partition.anchors,(;index,predicate,truth=branch.truth,bytes=guard_bytes))
                append_effect_port_queries!(queries,retired,feedback,p,reads,guard_bytes,predicate,
                    branch.truth,relation_reads,scope,recipes,columns)
            end
        end
    end
    if !isnothing(columns) && !isnothing(ACTIVE_EXECUTION[])
        count_work!("count_read_column_lookups",columns.lookups)
        count_work!("count_read_column_reuses",columns.hits)
        count_work!("count_read_unions",columns.unions)
        count_work!("count_read_union_reuses",columns.outputs-columns.unions)
    end
    if !isnothing(partition)
        attach_count_partition!(queries,partition,only(ports),scope,demand,recipes)
    end
    if !isnothing(forecast)
        generation_ns=time_ns()-started
        isnothing(forecast.attempted) || attempted[]==forecast.attempted ||
            error("Count generation disagrees with its preflight")
        if COUNT_PARTITION[] && isnothing(partition)
            demand[]=merge(demand[],(partition=nothing,))
        end
        demand[]=merge(demand[],(;forecast,generation_ns))
    end
    return queries isa ProjectedClaims && isempty(queries.programs) ? queries.bodies : queries
end

"""Record only the necessary ports actually read by the winning controller."""
function surviving_control_proofs(expected,claims,retired,source,sequences)
    proofs = Dict{String,NamedTuple}()
    matches(q) = q.holds===true && haskey(expected,q.channel) && isequal(q.value,expected[q.channel])
    for q in comparison_bodies(claims)
        matches(q) && get!(proofs,q.channel,q)
    end
    rejected = filter(r->matches(r.query),retired)
    (isempty(rejected) || isnothing(sequences) || isnothing(source)) && return proofs
    cutoff=get(sequences,source,0)+1
    all(q->all(ref->get(sequences,ref,cutoff)<cutoff,q.reads),Iterators.flatten((values(proofs),(r.query for r in rejected)))) ||
        return Dict{String,NamedTuple}()
    scope=RelationScope("control",source,"required_effects","bound_action","before")
    evaluation=RelationEvaluation(scope,sequences,cutoff)
    ports=Dict(channel=>String[] for channel in keys(expected))
    choices=Dict{String,NamedTuple}()
    function witness(q)
        id=relation_witness!(evaluation,"control_claim",();detail=(q.definition,q.qualification),events=q.reads)
        push!(ports[q.channel],id)
        return id
    end
    for q in claims
        if matches(q) && all(ref->get(sequences,ref,cutoff)<cutoff,q.reads)
            choices[witness(q)]=q
        end
    end
    removals=[(witness(r.query),r.cause) for r in rejected]
    any(isempty,values(ports)) && return Dict{String,NamedTuple}()
    joined=[relation_witness!(evaluation,"or",nodes;detail=channel) for (channel,nodes) in ports]
    root=relation_witness!(evaluation,"and",joined;detail=sort!(collect(keys(ports))))
    support_ref=length(removals)>1 ? Ref{Union{Nothing,RelationSupportCache}}(nothing) : nothing
    for (id,cause) in removals
        withdraw_relation_premises!(evaluation,[id];cause,support_ref)
    end
    inputs=relation_support_inputs(evaluation,isnothing(support_ref) ? nothing : support_ref[])
    relation_support(evaluation,root;inputs...).valid || return Dict{String,NamedTuple}()
    empty!(proofs)
    for (channel,nodes) in ports
        alternative=findfirst(id->haskey(choices,id) && relation_support(evaluation,id;inputs...).valid,nodes)
        isnothing(alternative) || (proofs[channel]=choices[nodes[alternative]])
    end
    return proofs
end

function required_effect_queries(choice,ports,action;before_ref=nothing)
    hasproperty(choice,:proofs) || return NamedTuple[]
    queries=NamedTuple[]
    for i in ports
        part=choice.fragments[i]
        isnothing(part) && return NamedTuple[]
        q=get(choice.proofs,scope_key(part),nothing)
        isnothing(q) && return NamedTuple[]
        q.port==i && q.action==action && (isnothing(before_ref) || q.before_ref==before_ref) ||
            error("A required effect port belongs to a different public dispatch")
        push!(queries,q)
    end
    return queries
end

function adopted_control_proofs(selected,item,before_ref,goal_note,relation_task)
    selected.control && selected.action == item.action || return NamedTuple[]
    result = NamedTuple[]
    operation = isnothing(goal_note) ? nothing : get(goal_note,"operation",nothing)
    if selected.source == :public_goal && endpoint_preparation_note(goal_note)
        # Scoped control uses have their own frozen required endpoint receipts.
        hasproperty(selected,:control_use) && return result
        needed = Dict((t.key,t.version,t.signature)=>Set(t.required_ports) for t in goal_note["endpoint_queries"])
        !isempty(needed) && !any(isempty,values(needed)) || error("A ready endpoint goal has no required output proof")
        for t in get(something(relation_task,(;)),:transitions,())
            required=get(needed,(t.key,t.version,t.signature),nothing)
            isnothing(required) && continue
            found=Set{Tuple}()
            for q in get(t,:query_refs,())
                q.window==:final && q.operand in required || continue
                q.before_ref==before_ref && q.domain_ref==t.domain_ref && endpoint_port_qualified(t,q) ||
                    error("A required endpoint proof belongs to a different control domain")
                push!(found,q.operand)
                proof=(;kind=:endpoint,q.query_ref,q.definition_version,q.semantic_digest,
                    q.operand,q.before_ref,q.context,q.phase,q.window,q.domain_ref,action=item.action,
                    consumer=selected.source,question=selected.question)
                hasproperty(q,:variable) && (proof=merge(proof,(;q.variable,q.predicted_value)))
                hasproperty(q,:slot) && (proof=merge(proof,(;q.slot)))
                push!(result,proof)
            end
            found==required || error("A selected endpoint goal lost a necessary query")
            delete!(needed,(t.key,t.version,t.signature))
        end
        isempty(needed) || error("A selected endpoint goal has an incomplete dispatch ticket")
        return result
    end
    selected.source in (:base,:program,:public_goal) || return result
    if selected.source == :base
        goal=get(selected,:receipt_goal,nothing)
        if isnothing(goal)
            selected.reason in ("published_joint_effects","establishes_observed_condition","revalidated_policy_step") ||
                return result
        else
            projection=get(item,:projection_contract,nothing)
            hasproperty(projection,:receipt_successor) && projection.id==goal.contract && projection.version==goal.version &&
                !isnothing(goal_note) && get(goal_note,"receipt_goal",nothing)==goal &&
                get(goal_note,"projected_state",nothing)==goal.state || error("The selected goal changed its frozen successor")
            control_service_outputs((;item.action,item.chosen),nothing)==selected.model_outputs &&
                projected_effect_proofs(item.chosen)==projection.receipt_control_proofs ||
                error("The selected goal changed its necessary effect ports")
        end
    elseif selected.source == :public_goal
        (operation=="regress_public_goal" ||
            operation=="observe_goal_preimage" && hasproperty(selected,:control_use)) || return result
    end
    choice = selected.source == :program ? program_choice(item) : item.chosen
    isnothing(choice) && return result
    ports = selected.source == :program ? get(item,:program_ports,eachindex(choice.fragments)) : eachindex(choice.fragments)
    for q in required_effect_queries(choice,ports,item.action;before_ref)
        proof=(;kind=:effect,q.query_ref,q.definition,q.qualification,q.definition_version,q.semantic_digest,q.channel,
            q.port,q.operand,q.before_ref,q.context,q.phase,q.window,q.action,
            consumer=selected.source,question=selected.question)
        hasproperty(q,:control_validation) && (proof=merge(proof,(;q.control_validation)))
        push!(result,proof)
    end
    return result
end

query_value_uses_hash_equality(value) = value isa Union{Integer,AbstractString,Nothing} ||
    value isa Union{AbstractVector,Tuple,NamedTuple} && all(query_value_uses_hash_equality,value)

query_identity(q) = (get(q,:definition,q),get(q,:context,nothing))

query_disagreement(queries) = query_disagreement(queries,query_identity,Any)

function record_statement!(statements,identity,q)
    answer=(q.holds,q.value)
    prior=get!(statements,identity,answer)
    !isnothing(prior) && prior!=answer && (statements[identity]=nothing)
    return nothing
end

function query_disagreement(queries,identify,::Type{Key}) where Key
    domains=Dict{String,Dict{Key,Union{Nothing,Tuple{Any,Any}}}}()
    for q in queries
        statements=get!(Dict{Key,Union{Nothing,Tuple{Any,Any}}},domains,q.channel)
        record_statement!(statements,identify(q),q)
    end
    return worst_disagreement(domains)
end

function worst_disagreement(domains)
    best=0
    for statements in values(domains)
        counts=Dict{Any,Tuple{Int,Int}}()
        positives=0
        for answer in values(statements)
            (isnothing(answer) || isnothing(first(answer))) && continue
            holds,value=answer
            yes,no=get(counts,value,(0,0))
            counts[value]=(yes+holds,no+!holds)
            positives+=holds
        end
        isempty(counts) && continue
        # With an unseen outcome all positive claims fail. Matching this
        # outcome removes its positive failures and adds its negative ones.
        # Keep the old equality semantics even for values such as signed zero.
        worst=if all(query_value_uses_hash_equality,keys(counts))
            y,n=get(counts,nothing,(0,0))
            positives+min(n-y,minimum(negative-positive for (positive,negative) in values(counts)))
        else
            outcomes=Iterators.flatten(((nothing,),keys(counts)))
            minimum(sum(v==value ? no : yes for (value,(yes,no)) in counts) for v in outcomes)
        end
        best=max(best,worst)
    end
    return best
end

independent_effect_port(q) = get(q,:independent_port,
    !isnothing(get(q,:source_slice,nothing)) && !isnothing(get(q,:binding,nothing)))

# All claims in one action ranking share the public context. A channel
# with only integer exclusions can choose the unseen outcome. One positive
# value is compatible with every exclusion except a denial of that value.
# Removing contradictory identities only removes constraints. A conflict
# reopens the entire channel, including prior abstentions.
function disputed_ranking_channels(forecasts)
    asserted=Dict{String,Int}()
    excluded=Set{Tuple{String,Int}}()
    disputed=Set{String}()
    for group in forecasts, q in comparison_bodies(group.claims)
        (isnothing(q.holds) || q.channel in disputed) && continue
        if !(q.value isa Int)
            push!(disputed,q.channel)
        elseif q.holds
            prior=get!(asserted,q.channel,q.value)
            (prior!=q.value || (q.channel,q.value) in excluded) && push!(disputed,q.channel)
        else
            get(asserted,q.channel,nothing)==q.value && push!(disputed,q.channel)
            push!(excluded,(q.channel,q.value))
        end
    end
    return disputed
end

# The group exists even when every qualification was withdrawn. Protection
# is an attribute of a tried key, never a fourth disposition.
activation_counts(a)=isnothing(a) ? (0,0) : (a.dormant,a.protected)
function record_attempt!(groups,version,claims,retired,activation,start,attempted;demand=nothing,slot=nothing)
    dormant,protected=activation_counts(activation) .- start
    active=length(claims)
    withdrawn=length(retired)
    programs=claims isa ProjectedClaims ? length(claims.programs) : 0
    aliases=claims isa ProjectedClaims ? active-length(claims.bodies) : 0
    attempted==active+withdrawn+dormant || error("Unaccounted logical declaration")
    row=(;version,attempted,active,withdrawn,dormant,protected,programs,aliases)
    save_attempt!(groups,slot,isnothing(demand) ? row : merge(row,(demand=demand[],)))
end

function record_disputed_claims!(domains,claims)
    expanded=0
    for q in claims
        statements=get(domains,q.channel,nothing)
        isnothing(statements) && continue
        record_statement!(statements,q.definition,q)
        expanded+=1
    end
    expanded
end

# Bind channels to bodies before inspecting positions. Keep the order and every
# alias definition, including abstentions and contradictory definitions.
function record_disputed_claims!(domains,c::ProjectedClaims)
    any(q->haskey(domains,q.channel),c.bodies) || return 0
    isnothing(c.pending) || restore_count_identities!(c)
    by_body=map(q->get(domains,q.channel,nothing),c.bodies)
    expanded=0
    for i in eachindex(c.slots)
        slot=c.slots[i]
        statements=by_body[slot]
        isnothing(statements) && continue
        q=c.bodies[slot]
        alias=c.aliases[i]
        identity=isnothing(alias) ? q.definition : alias.definition
        record_statement!(statements,identity,q)
        expanded+=1
    end
    expanded
end

function ranking_disagreement(forecasts;work=nothing,action=nothing,activation=nothing,attempts=nothing)
    channels=disputed_ranking_channels(forecasts)
    domains=Dict(c=>Dict{String,Union{Nothing,Tuple{Any,Any}}}() for c in channels)
    expanded=0
    if !isempty(channels)
        for group in forecasts
            expanded+=record_disputed_claims!(domains,group.claims)
        end
    end
    if !isnothing(work) && work.version==2
        total=sum(length(g.claims) for g in forecasts;init=0)
        report=(;action=action_key(action),total,expanded,deferred=total-expanded,disputed=length(channels))
        summary=declaration_summary(forecasts)
        if summary.programs>0
            report=merge(report,(projection=merge(summary,(bodies=total-summary.aliases,)),))
        end
        if !isnothing(attempts)
            sum(g->g.active,recorded_attempts(attempts);init=0)==total || error("Live forecasts changed group")
            report=merge(report,(;attempts))
        end
        if !isnothing(activation)
            a=activation
            withdrawn=isnothing(attempts) ? 0 : sum(g->g.withdrawn,recorded_attempts(attempts);init=0)
            record=(;a.version,a.ports,a.candidates,a.protected,a.dormant,before_filter=total+a.dormant+withdrawn)
            a.version>=2 && (record=merge(record,(;a.mixed,a.prefiltered)))
            report=merge(report,(meter_activation=record,))
        end
        push!(work.competition,report)
    end
    return isempty(channels) ? 0 : worst_disagreement(domains)
end

# Choose the public domain once. Mandatory task positions survive any
# optional cap. Preserve the former visible ordering for shared positions.
function public_click_domain(frame,limit,components,mandatory,object_points)
    limit>=0 || throw(ArgumentError("negative click capacity"))
    legal(p)=length(p)==2 && all(coord,p) && checkbounds(Bool,frame,p[2]+1,p[1]+1)
    all(legal,components) && all(legal,mandatory) && all(legal,object_points) ||
        throw(ArgumentError("out-of-domain click"))
    protected=unique(collect(Pixel,mandatory))
    visible=unique(collect(Pixel,components))
    introduced=unique(collect(Pixel,object_points))
    prior=unique!(vcat(visible[1:min(limit,end)],protected))
    # An unrestricted question may need more protected positions than
    # the optional budget. Keep them, and record the exact excess.
    spare=max(0,limit-length(protected))
    priority=unique!(vcat(introduced,visible))
    eligible=Set(protected)
    for p in priority
        p in eligible && continue
        spare<=0 && break
        push!(eligible,p)
        spare-=1
    end
    selected=filter(in(eligible),unique!(vcat(visible,protected,introduced)))
    dropped=filter(!in(eligible),priority)
    (;selected,prior,protected,visible,introduced,dropped,excess=max(0,length(protected)-limit))
end

# Transport the unranked image and each source separately. In particular
# the mandatory set cannot be inferred from the result of a budget cut.
function native_public_candidates(worker,frame,groups,menu,limit,probe,required,program_points,objects)
    h,w=size(frame)
    click=6 in menu
    programs=click && !isnothing(program_points) ? program_points(groups) : Pixel[]
    limit>=0 && allunique(menu) && all(id->id in 1:7,menu) ||
        throw(ArgumentError("invalid public menu or click capacity"))
    legal(p)=length(p)==2 && all(coord,p) && checkbounds(Bool,frame,p[2]+1,p[1]+1)
    all(source->all(legal,source),(required,programs,objects)) ||
        throw(ArgumentError("out-of-domain click"))
    input=IOBuffer()
    println(input,length(menu))
    println(input,h,' ',w,' ',limit,' ',Int(probe),' ',length(required),' ',length(programs),' ',length(objects))
    println(input,join(menu,' '))
    if click
        for y in axes(frame,1), x in axes(frame,2)
            print(input,Int(frame[y,x]),' ')
        end
        println(input)
        for source in (required,programs,objects)
            isempty(source) || println(input,join((y*w+x for (x,y) in source),' '))
        end
    end
    fields=NativeActionCategory.exchange(worker,input,"public_domain")
    actions=Dict{String,Int}[]
    if !click
        fields==[-id for id in menu] || error("Changed non-coordinate action domain")
        for code in fields
            push!(actions,Dict("id"=>-code))
        end
        return (;frame,groups,enclosure=enclosure_pairs(groups),actions,click_count=0,click_domain=nothing)
    end
    count,excess=fields[1:2]
    count==length(groups) && excess>=0 || error("Changed public partition")
    cursor=3
    function readrow()
        n=fields[cursor]
        0<=n<=length(fields)-cursor || error("Broken public candidate row")
        cursor+=n+1
        @view fields[cursor-n:cursor-1]
    end
    point(p)=0<=p<h*w ? (p%w,p÷w) : error("Native click outside public frame")
    pairs=readrow()
    iseven(length(pairs)) && all(i->1<=i<=count,pairs) || error("Invalid enclosure reference")
    enclosure=Any[(signal=groups[pairs[i]],target=groups[pairs[i+1]]) for i in 1:2:length(pairs)]
    selected=Pixel[]
    ids=Int[]
    for code in readrow()
        if code<0
            -code!=6 || error("Missing native click position")
            push!(ids,-code)
            push!(actions,Dict("id"=>-code))
        else
            x,y=point(code)
            push!(selected,(x,y))
            push!(actions,Dict("id"=>6,"x"=>x,"y"=>y))
        end
    end
    visible,protected,introduced,prior,dropped=ntuple(_->map(point,readrow()),5)
    cursor==length(fields)+1 && ids==filter(!=(6),collect(menu)) && allunique(selected) &&
        allunique(visible) && length(visible)==count && issubset(required,protected) &&
        issubset(programs,protected) && issubset(protected,selected) &&
        excess==max(0,length(protected)-limit) && length(selected)<=limit+excess &&
        isdisjoint(selected,dropped) || error("Inconsistent native public domain")
    domain=(;selected,prior,protected,visible,introduced,dropped,excess)
    (;frame,groups,enclosure,actions,click_count=length(selected),click_domain=domain)
end

function public_action_candidates(observation, max_action_coordinates;object_probes=false,regions=nothing,
                                  role_points=Pixel[],required_points=Pixel[],program_points=nothing,
                                  partition=isnothing(regions) ? nothing : last(regions.frames),
                                  menu=observation.available_actions)
    frame = last(observation.frames)
    groups = isnothing(partition) ? public_components(frame) :
        sort(guard_partition(frame,partition).groups;by=public_component_order)
    6 in menu || (isempty(role_points) && isempty(required_points)) ||
        throw(ArgumentError("missing click permission"))
    if !isempty(menu)
        worker=NativeActionCategory.CHANNEL[]
        isnothing(worker) || return native_public_candidates(worker,frame,groups,menu,max_action_coordinates,
            object_probes,required_points,program_points,role_points)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live public menu without GAP")
    end
    # Standalone reference and frozen replay cannot use a live service.
    enclosure = enclosure_pairs(groups)
    actions = Dict{String,Int}[]
    click_count = 0
    domain=nothing
    for id in menu
        if id != 6
            push!(actions,Dict("id"=>id))
            continue
        end
        hinted = [position_offsets(item.target) for item in enclosure]
        visually_bound = sort(groups; by=s->(any(item->item.target == s,enclosure),
            position_offsets(s) ∉ hinted,length(s),anchor(s)))
        coordinates = unique(object_probes ? component_probe(shape) : (first(shape)[1],first(shape)[2])
            for shape in visually_bound)
        isempty(coordinates) && (coordinates = Pixel[(0,0)])
        mandatory=isnothing(program_points) ? required_points : vcat(required_points,program_points(groups))
        domain=public_click_domain(frame,max_action_coordinates,coordinates,mandatory,role_points)
        for (x,y) in domain.selected
            push!(actions,Dict("id"=>6,"x"=>x,"y"=>y))
            click_count += 1
        end
    end
    return (; frame,groups,enclosure,actions,click_count,click_domain=domain)
end

action_key(a) = (a["id"],get(a,"x",-1),get(a,"y",-1))

function enabled_condition(knowledge, item, current, history; meters=(),numeric_cache=nothing)
    selected = filter(part -> part.family == :pigment, item.fragments)
    isempty(selected) && return nothing
    result = copy(current.frame)
    for part in selected, (x,y,_) in part.basis
        result[y+1,x+1] = UInt8(part.expected)
    end
    groups = public_components(result)
    enclosures = enclosure_pairs(groups)
    for other in knowledge.active
        joint_model_live(knowledge,other) || continue
        isempty(other.condition.atoms) && continue
        for action in current.actions
            other.rule.action_id == action["id"] || continue
            original = candidate_evaluation(other,current.frame,current.groups,current.enclosure,action,history;meters,numeric_cache)
            original.reason == "learned_condition_false" || continue
            hypothetical = candidate_evaluation(other,result,groups,enclosures,action,[history;item.model.rule.action_id];meters,numeric_cache)
            hypothetical.truth == proven || continue
            target = plan_channels(hypothetical.fragments)
            isnothing(target) || return (; action, model=other, expected=target)
        end
    end
    return nothing
end

function resource_binding(rule, fragments)
    movers = [item for item in fragments if !isnothing(item) && item.family == :translation]
    isempty(movers) && return nothing
    [item.value for item in movers] == rule.anchors || return nothing
    return Tuple(sort!(scope_key.(movers)))
end

"""Queries for which the live alternatives prevent a definite control prediction."""
function disputed_control_channels(supports,forecasts)
    values = Dict{String,Any}()
    disputed = Set{String}()
    for choice in supports, (channel,value) in choice.expected
        known = get!(values,channel,value)
        isequal(known,value) || push!(disputed,channel)
    end
    for group in forecasts, claim in comparison_bodies(group.claims)
        haskey(values,claim.channel) || continue
        if isnothing(claim.holds)
            # A sufficient condition can abstain. An unresolved total
            # prediction still supplies a competing successor on this query.
            claim.semantics == :total && push!(disputed,claim.channel)
        elseif isnothing(claim.value) || isequal(values[claim.channel],claim.value) != claim.holds
            push!(disputed,claim.channel)
        end
    end
    return disputed
end

# Send source identities before any local supersession, resource veto
# or control proof expansion. Negative return codes refer to the original
# occurrence, including identical rules with different owners.
function public_sources(rows,id,composing)
    isempty(rows) && return id==0 ? Int[] : [0,0]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live public sources without GAP")
        if iszero(id)
            active=Set(row[3] for row in rows if iszero(row[2]))
            return [r[2] in active ? -1 : Int(r[3] in active) for r in rows]
        end
        parents=Set(r[1] for r in rows if r[5]==1)
        resources=Set(r[7] for r in rows if composing && r[6]==1 && r[5]!=0 && r[7]!=0)
        codes=Int[any(r->r[3]==-1,rows),!isempty(resources)]
        for r in rows
            push!(codes,r[3]!=1 ? r[3] : r[4]==0 ? -2 :
                r[2] in parents ? -3 : r[8] in resources ? -4 : 1)
        end
        return codes
    end
    request=IOBuffer()
    println(request,1)
    println(request,"-4 ",length(rows),' ',Int(composing)," 0 0 0 0")
    println(request,id)
    for row in rows
        println(request,join(row,' '))
    end
    result=NativeActionCategory.exchange(worker,request,"public_domain")
    if iszero(id)
        length(result)==length(rows) && all(x->-1<=x<=1,result) || error("Incomplete public catalogue")
    else
        length(result)==length(rows)+2 && all(x->0<=x<=1,@view(result[1:2])) &&
            all(x->-4<=x<=1,@view(result[3:end])) || error("Incomplete public proof demand")
    end
    result
end

function public_model_catalog(knowledge)
    models=ActiveMechanism[]
    rows=NTuple{3,Int}[]
    conditions=Dict{String,Int}()
    index(k)=get!(conditions,k,length(conditions)+1)
    for model in knowledge.active
        joint_model_live(knowledge,model) || continue
        push!(models,model)
        push!(rows,(model.rule.action_id,0,index(relation_condition_key(model.rule))))
    end
    for (key,model) in knowledge.observed_conditions
        joint_model_live(knowledge,model) || continue
        push!(models,model)
        push!(rows,(model.rule.action_id,index(key),index(relation_condition_key(model.rule))))
    end
    eligibility=public_sources(rows,0,false)
    by_action=Dict{Int,Vector{ActiveMechanism}}()
    licensed=Dict{Int,BitVector}()
    for (model,code) in zip(models,eligibility)
        code==-1 && continue
        id=model.rule.action_id
        push!(get!(Vector{ActiveMechanism},by_action,id),model)
        push!(get!(BitVector,licensed,id),code==1)
    end
    by_action,licensed
end

# The memo is scoped to a single frozen ranking. Its keys contain the
# entire equality diagram and every truth value, its answers only the
# ordered flags for requesting proofs. Never store the proofs themselves.
const PublicSourceDiagram=Dict{Tuple{Int,Bool,Vector{NTuple{8,Int}}},Vector{Int}}
function public_demand_codes(rows,id,composing,diagrams)
    isnothing(diagrams) && return public_sources(rows,id,composing)
    get!(diagrams,(id,composing,rows)) do
        public_sources(rows,id,composing)
    end
end

# This check precedes successor lookup. In particular, an occurrence
# with no proof must not invoke the qualified receipt reader.
function public_proof_coverage(pending,id)
    isempty(pending) && return Int[]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live proof coverage without GAP")
        return Int[issubset(keys(s.expected),keys(s.proofs)) for s in pending]
    end
    request=IOBuffer()
    n=sum(s->length(s.expected)+length(s.proofs),pending)
    println(request,1)
    println(request,"-4 ",length(pending)," 0 1 ",n," 0 0")
    println(request,id)
    channels=Dict{String,Int}()
    for (i,item) in pairs(pending)
        for (kind,table) in enumerate((item.expected,item.proofs)), channel in keys(table)
            port=get!(channels,channel,length(channels)+1)
            println(request,i,' ',port,' ',kind-1)
        end
    end
    fields=NativeActionCategory.exchange(worker,request,"public_domain")
    length(fields)==length(pending) && all(x->x in (0,1),fields) || error("Invalid proof coverage")
    fields
end

function public_proof_demand(sources,licensed,id,composing,diagrams=nothing)
    length(sources)==length(licensed) || error("Misaligned public sources")
    ids=Dict{String,Int}()
    scopes=Dict{Tuple,Int}()
    identify(key)=isnothing(key) ? 0 : get!(ids,key,length(ids)+1)
    number(key)=isnothing(key) ? 0 : get!(scopes,key,length(scopes)+1)
    rows=NTuple{8,Int}[]
    for (i,item) in pairs(sources)
        (;model,selected)=item
        rule=model.rule
        truth=selected.truth==proven ? 1 : selected.truth==disproven ? -1 : 0
        reason=selected.reason
        cause=reason=="resource_precondition" ? 1 : reason=="incomplete_effect_binding" ? 2 :
            reason=="measurement_interaction_unproved" ? 3 : 0
        consumes=composing && any(e->e.family in (:count,:measurement) && only(e.values)<0,rule.effects)
        anchored=consumes && cause!=0 ? resource_binding(rule,selected.fragments) : nothing
        scope=if composing && truth==1
            movers=filter(part->!isnothing(part) && part.family==:translation,selected.fragments)
            isempty(movers) ? nothing : Tuple(sort!(scope_key.(movers)))
        end
        push!(rows,(identify(rule.id),identify(rule.parent),truth,Int(licensed[i]),cause,
            Int(consumes),number(anchored),number(scope)))
    end
    public_demand_codes(rows,id,composing,diagrams)
end

# Only the section code is read back from GAP. Within one forecast, an
# identical allowed set repeated at another position has the same meet;
# two identical missing positions still make one gap. Keep the source
# ordinal, channel, value, polarity and missing-total flag in the key.
# No identity, alias, evidence or occurrence in the forecast is changed.
function public_support_relations(forecasts,channels,code)
    rows=NTuple{5,Int}[]
    seen=Set{NTuple{5,Int}}()
    logical=bodies=admitted=0
    for (i,group) in pairs(forecasts)
        logical+=length(group.claims)
        comparisons=comparison_bodies(group.claims)
        bodies+=length(comparisons)
        for claim in comparisons
            j=get(channels,claim.channel,0)
            iszero(j) && continue
            admitted+=1
            known=!isnothing(claim.holds)
            value=known && !isnothing(claim.value) ? code(claim.value) : 0
            row=(i,j,value,known ? Int(claim.holds) : -1,Int(!known && claim.semantics==:total))
            in!(row,seen) || push!(rows,row)
        end
    end
    if !isnothing(ACTIVE_EXECUTION[])
        count_work!("public_support_declarations",logical)
        count_work!("public_support_bodies",bodies)
        count_work!("public_support_channel_rows",admitted)
        count_work!("public_support_relations",length(rows))
    end
    rows
end

# Preserve every offer and every forecast occurrence on the offered domain.
function public_support!(supports,forecasts,version,composing,id)
    isempty(supports) && return (;chosen=nothing,sections=Dict{String,Int}(),covers=false)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live public support without GAP")
        sort!(supports;by=choice->(-length(choice.expected),version(choice.model)))
        disputed=disputed_control_channels(supports,forecasts)
        eligible=isempty(disputed) ? supports : filter(s->isdisjoint(keys(s.expected),disputed),supports)
        chosen=!isempty(eligible) && (!composing || isempty(disputed)) ? first(eligible) : nothing
        covers=!isnothing(chosen) && all(s->issubset(keys(s.expected),keys(chosen.expected)),supports)
        return (;chosen,sections=nothing,covers)
    end
    channels=Dict{String,Int}()
    labels=Dict{Any,Int}()
    code(value)=get!(labels,value,length(labels)+1)
    positive=NTuple{3,Int}[]
    for (i,offer) in pairs(supports), (channel,value) in offer.expected
        j=get!(channels,channel,length(channels)+1)
        push!(positive,(i,j,code(value)))
    end
    claims=public_support_relations(forecasts,channels,code)
    request=IOBuffer()
    println(request,1)
    println(request,"-3 ",length(supports),' ',length(channels),' ',length(forecasts),' ',
        length(positive),' ',length(claims),' ',Int(composing))
    println(request,id)
    for offer in supports
        # A singleton cannot have a competing version. Avoid demanding
        # an otherwise unused model digest in a cold projection.
        bytes=length(supports)>1 ? codeunits(version(offer.model)) : (0,)
        println(request,length(bytes))
        println(request,join(bytes,' '))
    end
    for row in positive
        println(request,join(row,' '))
    end
    for row in claims
        println(request,join(row,' '))
    end
    result=NativeActionCategory.exchange(worker,request,"public_domain")
    n=length(supports)
    length(result)==2+n+length(channels) && last(result) in (0,1) || error("Incomplete public support")
    winner=first(result)
    order=result[2:n+1]
    isperm(order) && 0<=winner<=n || error("Invalid public source order")
    sections=Dict(name=>result[1+n+j] for (name,j) in channels)
    all(c->-2<=c<=length(labels),values(sections)) || error("Invalid public section")
    chosen=iszero(winner) ? nothing : supports[winner]
    supports[:]=supports[order]
    (;chosen,sections,covers=last(result)==1)
end

# An open relation's rank factorization is a prediction witness, not a
# typed construction question. Only the latter owns an observation port.
function output_task_certificate(relation)
    hasproperty(relation,:certificate) || return nothing
    certificate=relation.certificate
    isnothing(certificate) && return nothing
    hasproperty(certificate,:question) && hasproperty(certificate,:evidence_ref) &&
        hasproperty(relation,:structure) && hasproperty(relation.structure,:definition) || return nothing
    return certificate
end

function output_observation_port(knowledge,effect,part,groups,role_index,domain,before,expected)
    (isnothing(part) || !hasproperty(part,:output_inputs)) && return nothing
    quantity=quantity_output(effect.family)
    (quantity || effect.family in (:translation,:pigment)) || return nothing
    relation=effect.output_relation
    certificate=output_task_certificate(relation)
    isnothing(certificate) && return nothing
    origin=certificate.question
    task=get(knowledge.constructions.tasks,origin,nothing)
    isnothing(task) && return nothing
    # Only extend the original comparison domain. Older tasks have their
    # domain identified by the still-present local intervention sources.
    get(task,:domain,nothing)==domain ||
        (isnothing(get(task,:domain,nothing)) &&
         all(ref->any(t->t.sample.event_id==ref,knowledge.trials),relation.sources)) || return nothing
    effect.family==:translation && !unique_joint_motion_source(part.basis,groups) && return nothing
    cell=isnothing(expected) ? unobserved_output_cell(relation,part.output_inputs,before) : nothing
    isnothing(expected) && isnothing(cell) && return nothing
    definition=relation.structure.definition["stable_id"]
    reads=copy(relation.reads)
    numeric_scope=nothing
    interface_rows=nothing
    if quantity
        numeric_scope=numeric_read_contract(effect,part;value_only=true)
        same_source(s)=!isnothing(s) && s.instance==numeric_scope.instance && s.unit==numeric_scope.unit &&
            s.capacity==numeric_scope.capacity && s.source==numeric_scope.source
        any(s->s.event in relation.sources && same_source(get(s,:numeric_scope,nothing)),task.front.sources) || return nothing
        !isnothing(expected) && (expected<0 || !isnothing(numeric_scope.capacity) && expected>numeric_scope.capacity) &&
            return nothing
        union!(reads,quantity_scope_reads(numeric_scope))
    else
        other=selected_before_role(only(relation.structure.selectors),part.basis,groups,role_index;
            layout=get(relation.structure,:role_layout,nothing))
        isnothing(other) && return nothing
        interface_rows=[interface_component_count(other,groups)]
    end
    operand=quantity ? program_input(part) : sort(part.basis)
    probe=(;definition,evidence=certificate.evidence_ref,origin,cell,operand,family=effect.family,reads)
    isnothing(numeric_scope) || (probe=merge(probe,(;numeric_scope)))
    return (;probe,inputs=part.output_inputs,interface_rows)
end

function output_observation(knowledge,rule,selected,frame,groups,enclosure,action,history,domain,before;
                            meters,observed_click,trained_click,role_index,numeric_cache=nothing)
    selected.reason in ("incomplete_effect_binding","unresolved_joint_output") || return nothing
    joint=typed_joint_image(rule)
    length(rule.effects)==1 || !isnothing(joint) || return nothing
    binding=evaluate_joint_rule(rule,frame,groups,enclosure,action;
        meters,observed_click,trained_click,role_index,history,before_ref=before,output_binding_only=true,numeric_cache)
    !isnothing(joint) && return joint_output_observation(knowledge,rule,joint,selected,binding,groups,role_index,action,domain,before)
    observation=output_observation_port(knowledge,only(rule.effects),only(binding.fragments),groups,role_index,domain,before,nothing)
    isnothing(observation) && return nothing
    p=observation.probe
    scope_fields=Any[p.definition,p.evidence,domain,action,p.cell]
    hasproperty(p,:numeric_scope) && push!(scope_fields,p.numeric_scope.instance)
    scope=semantic_hash(scope_fields)
    earlier=get(knowledge.constructions.output_observations,scope,())
    length(earlier)>=2 && return nothing
    previous=getproperty.(earlier,:event)
    reads=union(p.reads,[r.before for r in earlier],previous)
    return merge(observation,(probe=merge(p,(;rule=rule.id,domain,scope,before,action,previous=collect(previous),reads)),))
end

function joint_output_observation(knowledge,rule,image,selected,binding,groups,role_index,action,domain,before)
    composition=typed_joint_proof(first(rule.effects))
    isnothing(composition) && return nothing
    owner_key=semantic_hash([domain,action,Tuple(typed_joint_port_key.(rule.effects))])
    # The original composition's displayed rule can itself be a prior refinement.
    owner=get(knowledge.constructions.joint_problems,get(composition,:problem,owner_key),nothing)
    isnothing(owner) && return nothing
    inputs=joint_input_tables(rule.effects,binding.fragments,image)
    !isnothing(inputs) && all(t->t.complete,inputs) && allunique(scope_key.(binding.fragments)) || return nothing
    observations=NamedTuple[]
    for (i,(effect,part,forecast)) in enumerate(zip(rule.effects,binding.fragments,selected.fragments))
        expected=isnothing(forecast) ? nothing : forecast.expected
        observation=output_observation_port(knowledge,effect,part,groups,role_index,domain,before,expected)
        isnothing(observation) && return nothing
        push!(observations,merge(observation,(probe=merge(observation.probe,(;port=i,expected)),)))
    end
    ports=getproperty.(observations,:probe)
    any(p->!isnothing(p.cell),ports) || return nothing
    keys=[(p.definition,p.evidence,p.origin,p.cell,get(get(p,:numeric_scope,(;)),:instance,nothing)) for p in ports]
    definition=composition.definition
    certificate=composition.certificate
    scope=semantic_hash([definition,certificate,domain,action,keys])
    earlier=get(knowledge.constructions.output_observations,scope,())
    length(earlier)>=2 && return nothing
    previous=collect(getproperty.(earlier,:event))
    reads=unique([String[r for s in composition.sources for r in (s.before,s.event)];
        [r for p in ports for r in p.reads];[r.before for r in earlier];previous])
    probe=(;rule=rule.id,definition,certificate,domain,scope,before,action,ports,image.widths,inputs,previous,reads)
    return (;probe,observations)
end

# The two names depend on the complete frozen model, never on the
# candidate action or projected frame. A rule id by itself is insufficient
# because guards, calibration and the fitted numeric frontier can change.
const MechanismIdentityTable=ScopedReuse{ActiveMechanism,Tuple{String,String}}

function mechanism_names!(table::MechanismIdentityTable,knowledge,model;mode=:reuse,reader=nothing)
    require_scope(table)
    table.work.requests==0 && (table.binding=knowledge)
    reuse_value!(table,model;binding=knowledge,mode) do
        ranking_names!(mode===:reuse ? reader : nothing,model)
    end
end

const PUBLIC_RANK_REASONS=("discriminates_competing_predictions",
    "establishes_observed_condition","tests_changed_role_selection")

# The standalone replay path is an independent check of the policy. A live
# solver cannot use it to fill a missing or failed native decision.
function replay_public_rank(row,composing,clicked,last_click)
    chosen=!isnothing(row.chosen)
    priority=chosen ? 1 : row.rejected ? 4 : 3
    trials=last(row.rank)
    reason=row.reason
    if !isnothing(row.experiment)
        trials==0 && (priority=2)
        reason=PUBLIC_RANK_REASONS[1]
    end
    if chosen && !composing
        if !isnothing(row.follow)
            priority=0
            reason=PUBLIC_RANK_REASONS[2]
        elseif !clicked && any(f->f.family==:selection,row.chosen.fragments)
            priority=0
            reason=PUBLIC_RANK_REASONS[3]
        end
    elseif !chosen && row.action["id"]==6 && last_click
        priority+=1
    end
    merge(row,(;reason,rank=(priority,trials)))
end

# Send every occurrence, not one representative per tied score. The
# initial ranking receives evidence only. A later supplement is judged
# on the same prefix first, then inserted without reevaluating old rows.
function rank_public!(rows,history=nothing,composing=false)
    isempty(rows) && return rows
    insert=isnothing(history)
    clicked=!insert && 6 in history
    last_click=!insert && !isempty(history) && last(history)==6
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live public ranking without GAP")
        insert || map!(row->replay_public_rank(row,composing,clicked,last_click),rows,rows)
        return sort!(rows;by=row->row.rank,alg=Base.Sort.MergeSort)
    end
    menu=unique([r.action["id"] for r in rows])
    request=IOBuffer()
    println(request,length(menu))
    println(request,insert ? -2 : -1,' ',length(rows),' ',Int(composing),' ',Int(clicked),' ',Int(last_click)," 0 0")
    println(request,join(menu,' '))
    for row in rows
        print(request,row.action["id"],' ',last(row.rank),' ')
        if insert
            println(request,first(row.rank))
        else
            chosen=!isnothing(row.chosen)
            selection=chosen && any(f->f.family==:selection,row.chosen.fragments)
            println(request,Int(chosen),' ',Int(row.rejected),' ',Int(!isnothing(row.experiment)),
                ' ',Int(!isnothing(row.follow)),' ',Int(selection))
        end
    end
    reply=NativeActionCategory.exchange(worker,request,"public_domain")
    length(reply)==3length(rows) || error("Incomplete public competition")
    order=reply[1:3:end]
    isperm(order) || error("Lost public candidate")
    for i in eachindex(order)
        index=order[i]
        priority=reply[3i-1]
        code=reply[3i]
        0<=priority<=5 && 0<=code<=length(PUBLIC_RANK_REASONS) || error("Invalid public rank")
        row=rows[index]
        if insert
            priority==first(row.rank) && code==0 || error("Frozen public rank changed")
        else
            reason=iszero(code) ? row.reason : PUBLIC_RANK_REASONS[code]
            rows[index]=merge(row,(;reason,rank=(priority,last(row.rank))))
        end
    end
    rows[:]=rows[order]
    rows
end

# A single walk of a frozen condition serves both the binding guard and
# the subsequent relation consumer. Preserve absent and ambiguous roles,
# ordered occurrences and ports. No truth value or authority is cached.
const RankingGuardLeaves=@NamedTuple{role::Union{Nothing,RoleBoundary},relations::Vector{MotionPredicate}}
relation_leaf_cache()=IdDict{Vector{MotionPredicate},RankingGuardLeaves}()

function binding_role(condition,cache)
    isnothing(cache) && return role_boundary_condition(condition)
    ranking_guard_leaves!(cache,condition.atoms).role
end

function ranking_guard_leaves!(cache,terms)
    get!(cache,terms) do
        relations=MotionPredicate[]
        role=read_role_boundary(terms,relations)
        (;role,relations)
    end
end

ranking_relation_leaves!(cache,terms)=ranking_guard_leaves!(cache,terms).relations

function ranked_public_actions(knowledge, observation, history, attempts, max_action_coordinates;
        composing=false, required_action=nothing,sequence_by_event=nothing, programs_pending=false, program_cursor=nothing,meters=(),
        program_continuations=(),include_program_starts=isnothing(program_cursor),
        object_probes=false, regions=nothing,competition=nothing,guard_source=nothing,state_history=nothing,
        observe_unseen_outputs=true,confirmation_groups=nothing,trace_effect_choices=false,complete_effect_choices=false,
        compare_residual_omissions=false,prediction_training=nothing,committed_effect_refits=nothing,
        receipt_successors=nothing,review_successors=false,scalar_work_version=0,meter_activation=false,
        step_demand=false,identities=nothing,identity_mode=:reuse,goal_versions=nothing,role_points=Pixel[])
    isnothing(goal_versions) || isempty(goal_versions) || error("Goal versions crossed a ranking")
    isnothing(identities) || composing || error("Only frozen projections may share mechanism names")
    isnothing(NUMERIC_TRIAL_PROJECTIONS[]) || empty!(NUMERIC_TRIAL_PROJECTIONS[])
    qualified_state_history=qualified_history_read(state_history)
    partition = isnothing(regions) ? GuardPartition(:guard_components,last(observation.frames)) : last(regions.frames)
    # A private program projection consumes only commands admitted by its
    # current substitution. The public menu and shared first ranking stay whole.
    if step_demand
        composing && programs_pending && !isnothing(program_cursor) && isnothing(required_action) &&
            !include_program_starts && isempty(program_continuations) && scalar_work_version==0 ||
            error("A private program demand cannot limit a public competition")
    end
    menu=step_demand ? () : observation.available_actions
    step_demand && !isempty(role_points) && error("Private program step cannot add public role candidates")
    required_points=isnothing(required_action) || required_action["id"]!=6 ?
        Pixel[] : Pixel[Base.tail(action_key(required_action))]
    program_points=if !step_demand && programs_pending
        groups->Pixel[Base.tail(action_key(a)) for a in program_click_actions(knowledge,program_cursor,
            groups,observation.available_actions;continuations=program_continuations,include_starts=include_program_starts)]
    end
    values = public_action_candidates(observation,max_action_coordinates;
        object_probes,partition,menu,role_points,required_points,program_points)
    transients = isnothing(regions) ? receipt_transient_colors(observation.frames) : regions.transients
    if step_demand
        append!(values.actions,program_step_actions(program_cursor,observation,values.groups))
    end
    if !isnothing(required_action) && required_action ∉ values.actions
        required_action["id"] in observation.available_actions || error("Unavailable experiment action")
        isnothing(NativeActionCategory.CHANNEL[]) || error("Mandatory command missing from GAP domain")
        push!(values.actions,required_action)
    end
    models_by_action,licenses=public_model_catalog(knowledge)
    scene = hasproperty(observation,:levels_completed) ? relation_context(observation) :
        content_hash(JSON.json([frame_key(values.frame),sort(observation.available_actions)]))
    history_key = history_read_binding(qualified_state_history)
    effect_choice_context=(;scene,history=last(history,min(length(history),goal_history_width(knowledge))),cell=history_key)
    context = content_hash(JSON.json([effect_choice_context.scene,effect_choice_context.history,effect_choice_context.cell]))
    pending=trace_effect_choices && has_pending_effect_choices(knowledge.dependencies) ?
        pending_effect_choices(knowledge.dependencies,context) : nothing
    revision_inputs=isnothing(committed_effect_refits) ? nothing : (;knowledge.query_feedback,committed=committed_effect_refits)
    versions = Dict{String,String}()
    digests = Dict{String,String}()
    function version(model,reader=nothing)
        get!(versions,model.rule.id) do
            isnothing(reader) && return active_id(model)
            name,meaning=ranking_names!(reader,model)
            digests[model.rule.id]=meaning
            name
        end
    end
    digest(model) = get!(() -> mechanism_digest(model),digests,model.rule.id)
    click_roles = Dict{String,NamedTuple}()
    click_bindings = IdDict{Vector{ColorCell},NamedTuple}()
    role_index = EffectRoleIndex(competition)
    frame_regions = isnothing(regions) ? nothing : last(regions.frames)
    no_models = ActiveMechanism[]
    slice_cache = Dict{String,Any}()
    output_plans = Dict{String,Any}()
    output_domain = hasproperty(observation,:game_id) && hasproperty(observation,:levels_completed) ? trial_domain(observation) : nothing
    refuted_actions=review_successors && !isnothing(output_domain) ?
        projection_refutation_actions(knowledge.projections,observation) : Set{ConcreteAction}()
    before=guard_source isa GuardQueryFrame ? guard_source.event : guard_source
    inspect_unseen=observe_unseen_outputs && !isnothing(output_domain) && before isa AbstractString && !composing
    read_joint_observations=!isnothing(output_domain) &&
        (!isnothing(guard_source) || (composing && !isnothing(confirmation_groups)))
    joint_frame_ref = Ref{Union{Nothing,String}}(nothing)
    source_frames = Ref{Union{Nothing,Dict}}(nothing)
    function source_frame(rule,selected)
        (length(rule.effects)>1 || selected.reason=="incomplete_effect_binding") && any(!isnothing,selected.fragments) || return nothing
        if isnothing(source_frames[])
            source_frames[]=Dict(t.sample.event_id=>t.sample.before for t in knowledge.trials)
        end
        return get(source_frames[],rule.training_event,nothing)
    end
    prior_feedback=scalar_work_version==2 ? EffectFeedbackDomain(knowledge.query_feedback) : knowledge.query_feedback
    feedback_digests=meter_activation>=2 ? covered_feedback_digests(knowledge.query_feedback,effect_definition_memo()) : nothing
    attempt_columns=Dict{Int,Vector{String}}()
    function project_action(action,numeric_cache=nothing,shared_work=nothing,required=false,
                             guard_components=frame_regions,identity_table=nothing,diagrams=nothing,
                             relation_leaves=relation_leaf_cache(),name_reader=nothing)
        action["id"] in observation.available_actions || error("Unavailable public action")
        supports = []
        forecasts = NamedTuple[]
        output_observations = NamedTuple[]
        meter_predictions = NamedTuple[]
        reasons = String[]
        sources=NamedTuple[]
        relation_reads = []
        key=action_key(action)
        pending_choices=isnothing(pending) ? () : get(pending,key,())
        recheck_scopes=if isempty(pending_choices)
            ()
        elseif complete_effect_choices
            index=knowledge.dependencies
            Set(o.scope for impact in pending_choices for o in original_effect_use(index,index.owners[impact.source].origin))
        else
            Set(impact.scope for impact in pending_choices)
        end
        rechecked_queries=isempty(pending_choices) ? () : NamedTuple[]
        first_comparison = length(role_index.comparisons)+1
        models = get(models_by_action,action["id"],no_models)
        activation=nothing
        ledger=if meter_activation==3 && !isnothing(shared_work)
            action["id"]==6 && !required && !isempty(models) ?
                ranking_attempts(attempt_columns,6,length(models),COUNT_BRANCH_DEMAND[]) : NamedTuple[]
        end
        unbound=0
        guard_work=COUNT_GUARD_PLAN[] && !isnothing(ledger) ? CountGuardWork() : nothing
        can_activate=meter_activation!=0 && !isnothing(shared_work) && isempty(pending_choices) && !isempty(meters)
        observed_click = action["id"] == 6 && any(model->!isnothing(model.rule.click),models) ?
            role_at_click(values.groups,(action["x"],action["y"]),frame_regions,click_bindings) : nothing
        for (model_slot,model) in enumerate(models)
            if !isnothing(identity_table) && !haskey(versions,model.rule.id)
                versions[model.rule.id],digests[model.rule.id]=
                    mechanism_names!(identity_table,knowledge,model;mode=identity_mode,reader=name_reader)
            end
            scope = model.rule.click
            trained_click = isnothing(scope) ? nothing : get!(
                () -> click_role_signature(click_support_signature(scope.support),scope.point),click_roles,model.rule.id)
            # Only the ordinary candidate uses this meter. Hypothetical and
            # deferred evaluations keep their separate original read paths.
            cache=isnothing(shared_work) ? numeric_cache :
                (;profiles=numeric_cache,work=shared_work,version=version(model,name_reader))
            selected = candidate_evaluation(model,values.frame,values.groups,values.enclosure,action,history;
                transients,meters,observed_click,trained_click,role_index,
                source=guard_source,components=guard_components,numeric_cache=cache,guard_leaves_cache=relation_leaves)
            if inspect_unseen
                novel_output=output_observation(knowledge,model.rule,selected,values.frame,values.groups,values.enclosure,
                    action,history,output_domain,before;meters,observed_click,trained_click,role_index,numeric_cache)
                if !isnothing(novel_output) && all(o->o.probe.scope!=novel_output.probe.scope,output_observations)
                    push!(output_observations,novel_output)
                end
            end
            if read_joint_observations && !isnothing(typed_joint_image(model.rule))
                isnothing(joint_frame_ref[]) && (joint_frame_ref[]=content_hash(vec(values.frame)))
                selected=observed_joint_alternatives(selected,model.rule,knowledge.access,output_domain,
                    joint_frame_ref[],action,values.groups)
            end
            selected.truth == disproven || append!(meter_predictions,measurement_trials(model.rule,selected.fragments;freeze_read=true))
            if can_activate && isnothing(activation) && !isempty(shared_work.projections)
                activation=action_meter_activation(models,shared_work,values.frame,values.groups,meters,Int(meter_activation),feedback_digests)
                can_activate=false
            end
            # A failed binding cannot declare a claim or owe a recheck.
            # Keep its public source for the independent proof and veto.
            if ledger isa RankingAttempts
                bind_attempt!(ledger,model_slot,version(model,name_reader))
            end
            if ledger isa RankingAttempts && !eligible_effect_binding(model,selected)
                unbound+=1
                claims=retired=()
                count_bases=nothing
            else
                retired=NamedTuple[]
                start=activation_counts(activation)
                attempted=isnothing(ledger) ? nothing : Ref(0)
                count_bases=COUNT_EXPRESSION_READS[] ? NamedTuple[] : nothing
                demand=COUNT_BRANCH_DEMAND[] && !isnothing(ledger) ? Ref{Any}(nothing) : nothing
                claims = frozen_effect_queries(model,selected,values.frame,history,context,prior_feedback;count_bases,
                    source=guard_source,transients,components=guard_components,
                    origin=get(knowledge.observations,model.rule.training_event,nothing),
                    source_frame=source_frame(model.rule,selected),slice_cache,action,retired,state_history=qualified_state_history,
                    version=version(model,name_reader),digest=digest(model),output_domain,output_plans,sequences=sequence_by_event,
                    typed_control_sources=!isnothing(confirmation_groups),prediction_training,
                    project_declarations=scalar_work_version==2,activation,attempted,demand,guard_work,required)
                isnothing(ledger) || record_attempt!(ledger,version(model),claims,retired,activation,start,attempted[];demand,slot=model_slot)
                if !isnothing(qualified_state_history)
                    with_history(q) = merge(q,(;reads=union(q.reads,qualified_state_history.reads)))
                    claims = claims isa ProjectedClaims ? add_history_reads!(claims,qualified_state_history.reads) :
                        with_history.(claims)
                    retired = [merge(r,(;query=with_history(r.query))) for r in retired]
                end
                if !isempty(recheck_scopes)
                    relevant=any(q->effect_read_scope(q) in recheck_scopes,comparison_bodies(claims)) ? claims : ()
                    for q in Iterators.flatten((relevant,(r.query for r in retired)))
                        effect_read_scope(q) in recheck_scopes || continue
                        if !isnothing(q.numeric_scope)
                            numeric=numeric_read_contract(model.rule.effects[q.port],selected.fragments[q.port];
                                value_only=hasproperty(q,:open_owner))
                            q=merge(q,(candidate_numeric=numeric,))
                        end
                        push!(rechecked_queries,q)
                    end
                end
                if !isempty(claims)
                    forecast_choice=(model=model.rule,fragments=selected.fragments)
                    if !isnothing(count_bases) && !isempty(count_bases)
                        forecast_choice=merge(forecast_choice,(;count_bases))
                    end
                    push!(forecasts,(choice=forecast_choice,claims,qualification=selected.reason))
                end
            end
            if selected.reason in ("published_joint_effects","learned_condition_false","learned_condition_unknown")
                for atom in ranking_relation_leaves!(relation_leaves,model.condition.atoms)
                    push!(relation_reads,merge(predicate_record(atom),Dict("truth"=>string(selected.truth),
                        "model"=>version(model))))
                end
            end
            push!(reasons,selected.reason)
            push!(sources,(;model,selected,claims,retired,count_bases))
        end
        if ledger isa RankingAttempts
            count_work!("ranking_attempt_candidates",length(ledger))
            count_work!("ranking_attempt_unbound",unbound)
            count_work!("ranking_attempt_records",length(ledger.rows))
        end
        proof_codes=public_proof_demand(sources,get(licenses,action["id"],()),action["id"],composing,diagrams)
        obligations=NamedTuple[]
        rejected=proof_codes[1]==1
        proof_codes[2]==1 && push!(reasons,"shared_resource_binding_unproved")
        for (i,item) in pairs(sources)
            proof_codes[i+2]==1 || continue
            (;model,selected,claims,retired,count_bases)=item
            expected = plan_channels(selected.fragments)
            isnothing(expected) && continue
            # A refuted declaration is excluded from the frozen set above.
            # Each positive effect used for control needs a surviving declaration.
            prefix = guard_source isa GuardQueryFrame ? guard_source.event : guard_source
            candidates=qualified_control_claims(model.rule,claims,knowledge.query_feedback;confirmation_groups,index=hasproperty(knowledge,:dependencies) ? knowledge.dependencies : nothing)
            proofs = surviving_control_proofs(expected,candidates,retired,prefix,sequence_by_event)
            push!(obligations,(;model,selected,expected,proofs,count_bases))
        end
        coverage=public_proof_coverage(obligations,action["id"])
        for (i,item) in pairs(obligations)
            coverage[i]==1 || continue
            (;model,selected,expected,proofs,count_bases)=item
            if !isnothing(count_bases) && !isempty(count_bases)
                # Control uses consensus, so its proof retains the whole input.
                for (key,q) in proofs
                    proofs[key]=merge(q,(reads=union(q.reads,only(selected.fragments).reads),))
                end
            end
            support=(;model,selected.fragments,expected,proofs)
            if !isnothing(receipt_successors)
                support=project_qualified_receipt(knowledge.projections,support,observation,action,history,receipt_successors)
            end
            push!(supports,support)
        end
        ruling=public_support!(supports,forecasts,version,composing,action["id"])
        chosen=ruling.chosen
        agreed=!isnothing(chosen)
        reason=proposal_reason(supports,reasons,agreed)
        projection = nothing
        projection_contract = nothing
        projection_probe = nothing
        successor_review = nothing
        projection_conflicts = NamedTuple[]
        if (composing || key in refuted_actions) && !isnothing(chosen)
            if ruling.covers
                evaluated = compatible_frame_projection(supports,chosen.expected,values.frame;
                    memory=knowledge.projections,history,action,public_input=observation,forecasts,
                    review_successors=key in refuted_actions,state_history)
                successor_review=evaluated.review
                if composing
                    projection_probe = evaluated.probe
                    projection_conflicts = evaluated.conflicts
                    if evaluated.conflict
                        agreed = false
                        reason = "competing_frame_projections"
                    elseif isnothing(evaluated.choice)
                        agreed = false
                        reason = isnothing(projection_probe) ? "unproved_frame_projection" : last(projection_probe).status
                    else
                        chosen,projection = evaluated.choice,evaluated.frame
                        projection_contract = evaluated.contract
                    end
                elseif !isnothing(successor_review)
                    if projection_allowed(evaluated.contract;require_actions=true)
                        chosen,projection = evaluated.choice,evaluated.frame
                        projection_contract = evaluated.contract
                    end
                end
            elseif composing
                agreed = false
                reason = "uncombined_effect_scopes"
            end
            agreed || (chosen = nothing)
        end
        follow = nothing
        trial_count = get(attempts,key,0)
        experiment = nothing
        if isnothing(chosen) && length(supports) > 1
            split = distinguish_predictions([choice.expected for choice in supports])
            if split.separated > 0
                experiment = Dict("mechanism_versions"=>[version(choice.model) for choice in supports],
                    "witnesses"=>split.witnesses,"complete"=>split.complete,"work"=>split.work)
            end
        end
        if !isnothing(chosen) && !composing
            follow = enabled_condition(knowledge,chosen,values,history;meters,numeric_cache)
        end
        separation = ranking_disagreement(forecasts;work=shared_work,action,activation,attempts=ledger)
        effect_rechecks=isempty(pending_choices) ? () :
            effect_choice_rechecks(knowledge.dependencies,pending_choices,rechecked_queries,chosen;
                complete_uses=complete_effect_choices,revision_inputs)
        item=(;action,chosen,reason,rejected,follow,experiment,forecasts,effect_sources=supports,meter_predictions,state_history=qualified_state_history,
            separation,unvisited=trial_count==0,projection,projection_contract,
            projection_probe,projection_conflicts,relation_reads,output_observations,review_successors,successor_review,
            role_comparisons=role_index.comparisons[first_comparison:end],
            rank=(0,trial_count),effect_rechecks)
        return compare_residual_omissions && !isnothing(output_domain) ?
            freeze_residual_omissions(item,knowledge,observation,values.groups) : item
    end
    # Every candidate reads the same frontier during this ranking. The
    # callable returned below creates no shared state for later evaluations.
    numeric_cache = IdDict{ScalarFrontier,Dict{Any,NamedTuple}}()
    scalar_work_version in (0,1,2) || error("Unknown ordinary scalar work version")
    function proposal_work()
        scalar_work_version>0 || return nothing
        work=ScalarWork(before,scalar_work_version)
        if meter_activation==3 && !isempty(meters)
            roles=[(name,role.template) for id in unique(observation.available_actions)
                for model in get(models_by_action,id,no_models) for e in model.rule.effects
                if !isnothing(e.numeric) for (name,role) in e.numeric.role_language]
            if !isempty(roles)
                plan=meter_role_projection(values.frame,values.groups,meters)
                work.projections[(values.frame,values.groups,meters)]=freeze_role_projection!(plan,roles)
            end
        end
        return work
    end
    evaluate_action(action)=only(rank_public!([project_action(action)],history,composing))
    function supplement(action)
        started=time_ns()
        additional=proposal_work()
        projected=project_action(action,IdDict{ScalarFrontier,Dict{Any,NamedTuple}}(),additional,true)
        item=only(rank_public!([projected],history,composing))
        snapshot=scalar_work_snapshot(additional)
        return (;item,record=(;elapsed_ns=Int(time_ns()-started),work=snapshot))
    end
    work=proposal_work()
    judged = try
        diagrams=PublicSourceDiagram()
        leaves=relation_leaf_cache()
        reader=ranking_name_inputs()
        # Later goal bindings and the selected supplement can have a model
        # even when every row in the initial menu has chosen=nothing.
        rows=NamedTuple[project_action(action,numeric_cache,work,false,partition,identities,diagrams,leaves,reader)
                        for action in values.actions]
        report_ranking_names!(reader)
        rows
    finally
        partition isa GuardPartition && close(partition)
    end
    if !isnothing(goal_versions)
        # Export names already read on this prefix only. Never force a
        # version for an excluded action or share any projected results.
        for group in Base.values(models_by_action), model in group
            id=model.rule.id
            haskey(versions,id) && (goal_versions[model]=versions[id])
        end
    end
    rank_public!(judged,history,composing)
    decision=(;ranked=judged,values.click_count,values.click_domain,values.groups,values.enclosure,evaluate_action,supplement,
        public_observation=observation,public_history=history,state_history,effect_choice_context)
    return isnothing(work) ? decision : merge(decision,(;scalar_work=scalar_work_snapshot(work)))
end

# Goal binding can insert a preliminary candidate between ranking and
# arbitration. Only the frozen competition proves that a command has
# already been metered. Demand the selected ports once the winner is known.
function selected_scalar_supplement!(decision,action)
    key=action_key(action)
    any(v->v.action==key,decision.scalar_work.competition) && return nothing
    extra=decision.supplement(action)
    work=extra.record.work
    extra.item.action==action && work.before==decision.scalar_work.before &&
        length(work.competition)==1 && only(work.competition).action==key ||
        error("Selected scalar supplement changed its command or prefix")
    slot=findfirst(p->p.action==action,decision.ranked)
    if isnothing(slot)
        push!(decision.ranked,extra.item)
    else
        decision.ranked[slot]=extra.item
    end
    rank_public!(decision.ranked)
    return extra.record
end

function recovery_reads(rec, model)
    own_sources = [model.rule.training_event; guard_support_reads(model.condition); model.counterexamples;
        contrast_guard_reads(model.condition)]
    for p in model.condition.atoms, atom in guard_leaves(p)
        atom isa RoleBoundary && append!(own_sources,atom.reads)
    end
    count = maximum((guard_history_width(atom)
        for p in model.condition.atoms for atom in guard_leaves(p));init=0)
    for study in values(model.port_conditions)
        isnothing(study.guard) && continue
        for p in study.guard.atoms, atom in guard_leaves(p)
            count=max(count,guard_history_width(atom))
        end
    end
    recent = min(count,length(rec.confirmed_refs))
    tail = @view rec.confirmed_refs[end-recent+1:end]
    return sort!(unique([rec.before_ref; own_sources; tail]))
end

function relation_condition_view(knowledge,rec,history,obs)
    models = Dict{String,Vector{ActiveMechanism}}()
    for model in knowledge.active
        joint_model_live(knowledge,model) || continue
        push!(get!(Vector{ActiveMechanism},models,relation_condition_key(model.rule)),model)
    end
    for (key,model) in knowledge.observed_conditions
        joint_model_live(knowledge,model) || continue
        haskey(models,key) || (models[key] = [model])
    end
    receipts = IdDict{ActiveMechanism,Vector{String}}()
    reads(model) = get!(() -> recovery_reads(rec,model),receipts,model)
    # This view lives for one public observation. Values of a numeric
    # program are shared only under its full bound input. Neither the
    # action's scope nor any effect witness is a cacheable conclusion.
    keys = IdDict{JointMechanism,String}()
    versions = IdDict{ActiveMechanism,String}()
    condition_key(rule) = get!(() -> relation_condition_key(rule),keys,rule)
    reader=relation_version_inputs()
    version(model) = get!(() -> relation_version!(reader,model),versions,model)
    numeric_cache = RelationNumericInputs()
    components=isnothing(knowledge.receipt) || knowledge.receipt.event!=rec.before_ref ? nothing : last(knowledge.receipt.frames)
    return (;models,history,reads,condition_key,version,numeric_cache,guard_leaves_cache=relation_leaf_cache(),
        source=rec.before_ref,components,
        transients=isnothing(knowledge.receipt) ?
        receipt_transient_colors(obs.frames) : knowledge.receipt.transients)
end

function predict_public(rec, item; plan_reads=String[],intervention_goal=nothing)
    choice = item.chosen
    if isnothing(choice)
        isnothing(intervention_goal) && return nothing
        return (before_ref=rec.before_ref,payload=Dict("model_version"=>intervention_goal.model,
            "binding"=>[Dict("slot"=>0,"ref"=>rec.before_ref * "-clicked-object")],
            "action"=>item.action,"guard_truth"=>true,"query_scope"=>["public_advancement"],
            "predicted_values"=>Dict{String,Any}("public_advancement"=>true),
            "event_reads"=>sort!(unique([rec.before_ref;plan_reads])),"enumeration_complete"=>false,
            "assumptions"=>[item.reason]))
    end
    measurements = String[ref for part in choice.fragments if part.family == :measurement
        for ref in (part.binding.face.source,part.binding.calibrated_at)]
    reads = sort!(unique([recovery_reads(rec,choice.model);plan_reads;measurements]))
    binding = [
        Dict("slot"=>i-1,"ref"=>rec.before_ref * "-query-" * key)
        for (i,key) in enumerate(sort!(collect(keys(choice.expected))))
    ]
    values = copy(choice.expected)
    if !isnothing(intervention_goal)
        values["public_advancement"] = true
        push!(binding,Dict("slot"=>length(binding),"ref"=>rec.before_ref * "-clicked-object"))
    end
    return (before_ref=rec.before_ref,payload=Dict("model_version"=>active_id(choice.model),
        "binding"=>binding,"action"=>item.action,"guard_truth"=>true,
        "query_scope"=>sort!(collect(keys(values))),"predicted_values"=>values,
        "event_reads"=>reads,"enumeration_complete"=>choice.model.condition.complete,
        "assumptions"=>[item.reason]))
end

function evaluate_output_image(relation,bindings,interfaces,previous_action,before_ref;defer=false)
    relation.image.program==relation.structure.row_program || error("Open prediction changed its row program")
    name=primary_output_atom(relation.family)
    inputs=(;name,bindings,counts=interfaces,previous_action)
    defer && return (;value=nothing,expression=relation.structure,output_inputs=inputs)
    count_reads=isnothing(before_ref) || !hasproperty(relation.structure,:definition) ? nothing :
        count_read_buffer(relation.image.signature,before_ref)
    table=try
        evaluate_relation_effect(relation.image,bindings,before_ref;name,interface_rows=interfaces,previous_action,count_reads)
    catch ex
        ex isa OverflowError || rethrow()
        return nothing
    end
    row=singleton_output_row(table)
    isnothing(row) && return nothing
    value=relation.family==:translation ? row : only(row)
    result=(;value,expression=relation.structure,expected_rows=[row],output_complete=true)
    if hasproperty(relation.structure,:definition)
        result=merge(result,(;output_inputs=inputs))
        certified=frozen_count_reads(count_reads,before_ref,relation.structure.row_program)
        isempty(certified) || (result=merge(result,(count_reads=certified,)))
    end
    return result
end

function open_effect_value(relation,bound,groups,index=nothing;before_ref=nothing,history=nothing,defer=false)
    value=nothing
    bindings=NTuple{5,Int}[]
    interfaces=NTuple{3,Int}[]
    needs_count=get(relation.structure,:input_atoms,())
    basis=anchor(bound)
    for selector in relation.structure.selectors
        other=selected_before_role(selector,bound,groups,index;layout=get(relation.structure,:role_layout,nothing))
        isnothing(other) && return nothing
        if hasproperty(relation,:image)
            push!(bindings,(basis...,anchor(other)...,Int(first(other)[3])))
            "interface-component-count" in needs_count && push!(interfaces,interface_component_count(other,groups))
            continue
        end
        read=open_effect_reader(relation.family,bound,other)
        (isnothing(value) || value==read) || return nothing
        value=read
    end
    if hasproperty(relation,:image)
        previous_action=isnothing(history) || isempty(history) ? nothing : last(history)
        return evaluate_output_image(relation,bindings,interfaces,previous_action,before_ref;defer)
    end
    return isnothing(value) ? nothing : (;value,expression=relation.structure)
end

function open_joint_output(part)
    if part.family==:translation
        dx,dy=part.expected
        return ColorCell[(x+dx,y+dy,c) for (x,y,c) in part.basis]
    elseif part.family==:pigment
        return ColorCell[(x,y,UInt8(part.expected)) for (x,y,_) in part.basis]
    elseif part.family==:selection
        return part.basis
    end
    return nothing
end

function open_joint_bindings_agree(rule,fragments)
    for model in rule.effects
        isnothing(model.output_relation) && continue
        for link in get(model.output_relation.structure,:joint_links,())
            left,right=fragments[link.left],fragments[link.right]
            roles=link.phase=="before" ? (left.basis,right.basis) : (open_joint_output(left),open_joint_output(right))
            any(isnothing,roles) && return false
            sort(roles[1])==sort(roles[2]) || return false
        end
    end
    return true
end

function qualified_control_claims(rule,claims,feedback;confirmation_groups=nothing,index=nothing)
    any(m->!isnothing(m.output_relation),rule.effects) || return claims
    joint_publication_live(index,rule) || return NamedTuple[]
    candidates=NamedTuple[]
    joint=Dict(i=>Set{String}() for (i,m) in enumerate(rule.effects) if !isnothing(typed_joint_proof(m)))
    for claim in claims
        claim.holds===true || continue
        effect=rule.effects[claim.port]
        relation=effect.output_relation
        if isnothing(relation)
            push!(candidates,claim)
            continue
        end
        isempty(get(claim,:output_revalidation,())) || continue
        scoped_qualified(index,claim) || continue
        row=get(feedback,(claim.definition,claim.qualification),nothing)
        support=effect_control_support(row)
        (isnothing(support) || support.event in relation.sources) && continue
        if hasproperty(claim,:qualification_origin)
            hasproperty(row,:control_validation) &&
                outside_confirmation_sources(confirmation_groups,support.event,control_training_reads(claim)) || continue
        end
        if haskey(joint,claim.port)
            composition=typed_joint_proof(effect)
            get(row,:joint,false) && support.event in claim.reads && all(s->s.event!=support.event,composition.sources) || continue
            push!(joint[claim.port],support.event)
        end
        push!(candidates,claim)
    end
    common=isempty(joint) ? nothing : reduce(intersect,values(joint))
    !isnothing(common) && isempty(common) && return NamedTuple[]
    source=isnothing(common) ? nothing : minimum(common)
    return map(filter(c->!haskey(joint,c.port) || effect_control_support(feedback[(c.definition,c.qualification)]).event==source,
                      candidates)) do claim
        row=get(feedback,(claim.definition,claim.qualification),nothing)
        validation=isnothing(row) ? nothing : get(row,:control_validation,nothing)
        return isnothing(validation) ? claim : merge(claim,(control_validation=validation,reads=union(claim.reads,[validation.event])))
    end
end

function open_outputs_confirmed(rule,fragments,proofs,feedback)
    required=NamedTuple[]
    for (effect,fragment) in zip(rule.effects,fragments)
        isnothing(effect.output_relation) && continue
        claim=get(proofs,scope_key(fragment),nothing)
        isnothing(claim) && return false
        push!(required,claim)
    end
    return length(qualified_control_claims(rule,required,feedback))==length(required)
end

# A relation task emits all witnessed cells. A scalar output still uses
# singleton_output_row, including when publication or execution is deferred.
function evaluate_effect_task(input,task;chunk=prod(input.scope.extent))
    positive_integer(chunk) || throw(ArgumentError("Invalid effect chunk"))
    frame=reshape(codeunits(input.pixels),input.scope.extent)
    by_old=Dict{Int,Dict{Tuple,Int}}()
    ports=Dict{Int,Vector{Int}}()
    for (i,r) in pairs(task.rules)
        get!(ports,r.old,r.ports)==r.ports || error("Inconsistent effect ports")
        group=get!(by_old,r.old,Dict{Tuple,Int}())
        haskey(group,r.guard) && error("Ambiguous effect rule")
        group[r.guard]=i
    end
    rows=Tuple{Int,Int,Int,String}[]
    reads=0
    if !isempty(by_old)
        for part in Iterators.partition(CartesianIndices(frame),chunk),loc in part
            x,y=loc[2]-1,loc[1]-1
            old=Int(frame[loc])
            reads+=1
            haskey(ports,old) || continue
            guard=Tuple(effect_read(frame,x,y,i) for i in ports[old])
            reads+=length(guard)
            rule=get(by_old[old],guard,0)
            rule==0 && continue
            push!(rows,(x,y,task.rules[rule].value,string(rule)))
        end
    end
    return (;relation=phase_write_relation(input,task.phase,rows),reads)
end
