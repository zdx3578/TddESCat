mutable struct OnlineKnowledge
    rules::Vector{JointMechanism}
    active::Vector{ActiveMechanism}
    observed_conditions::Dict{String,ActiveMechanism}
    trials::Vector{PublicTrial}
    learning_jobs::Int
    definition_depths::Dict{String,Int}
    programs::Vector{Any}
    program_producers::Dict{String,Vector{Any}}
    policies::Vector{Any}
    policy_reads::Dict{Tuple{String,PublicActionKey},Vector{NamedTuple}}
    observations::Dict{String,PublicEffects}
    projections::ProjectionMemory
    trial_scope::Union{Nothing,Tuple}
    trial_archive::Dict{Tuple,Vector{PublicTrial}}
    condition_archive::Dict{Tuple,Dict{String,ActiveMechanism}}
    receipt::Union{Nothing,ReceiptRegions}
    query_feedback::Dict{Tuple{String,String},NamedTuple}
    relation_publications::Dict{String,Any}
    association_indexes::Dict{Tuple,Any}
    numeric_rotation::Vector{Tuple{Symbol,String,Int}}
    role_language::Dict{String,NamedTuple}
    open_repairs::Dict{String,NamedTuple}
    dependencies::DependencyIndex
    constructions::RelationConstructionBank
    access::KnowledgeAccess
end

OnlineKnowledge() = OnlineKnowledge(JointMechanism[],ActiveMechanism[],Dict(),PublicTrial[],0,Dict{String,Int}(),
    Any[],Dict(),Any[],Dict(),Dict{String,PublicEffects}(),ProjectionMemory(),nothing,Dict(),Dict(),nothing,Dict(),Dict(),Dict(),Tuple{Symbol,String,Int}[],Dict(),Dict(),DependencyIndex(),RelationConstructionBank(),KnowledgeAccess())

# Keep the checks type-specialized even when a dispatch contains multiple
# claim layouts. A shared template need not be expanded into a wide row here.
function verify_coverage_row!(seen,bindings,q,c,ref,definition,qualification)
    ref==c.query_ref && definition==c.definition && q.definition_version==c.definition_version &&
        q.context==c.context && q.channel==c.channel || error("Coverage verdict changed its frozen declaration")
    if hasproperty(c,:semantic_digest)
        q.semantic_digest==c.semantic_digest && qualification==c.qualification ||
            error("Changed verdict qualification or semantics")
    end
    bindings[q.port]==effect_operand_digest(q) || error("Coverage binding changed after dispatch")
    push!(seen,ref)
    return nothing
end

function verify_coverage_group!(seen,bindings,claims,checks,offset)
    offset+length(claims)<=length(checks) || error("Missing coverage verdict")
    for j in eachindex(claims)
        c=checks[offset+j]
        if claims isa SharedReceiptClaims
            q=claims.templates[claims.slots[j]]
            verify_coverage_row!(seen,bindings,q,c,claims.references[j],claims.definitions[j],claims.qualifications[j])
        else
            q=claims[j]
            verify_coverage_row!(seen,bindings,q,c,q.query_ref,q.definition,get(q,:qualification,nothing))
        end
    end
    return offset+length(claims)
end

# The dispatched declaration already contains the full operand, guard,
# prediction and source order. Reuse it only after checking the concrete
# binding and the exact one-to-one settlement order. Never omit a verdict.
function coverage_queries(forecasts,checks,decision_sha256)
    if !isnothing(decision_sha256) && length(checks)>EFFECT_DECLARATIONS_CHUNK_ROWS
        length(decision_sha256)==64 && occursin(r"^[0-9a-f]+$",decision_sha256) ||
            error("Missing sealed coverage decision")
        refs=Set{String}()
        i=0
        for f in forecasts
            bindings=[semantic_hash(isnothing(part) ? nothing : program_input(part)) for part in f.choice.fragments]
            i=verify_coverage_group!(refs,bindings,f.claims,checks,i)
        end
        i==length(checks) || error("Extra coverage verdict")
        length(refs)==i || error("Repeated coverage verdict")
        return (;format="sealed-effect-coverage/v1",decision_sha256,count=i)
    end
    verdicts = Dict(get(c,:query_ref,nothing)=>c.status for c in checks)
    units = NamedTuple[]
    for f in forecasts
        bindings = [isnothing(part) ? nothing : program_input(part) for part in f.choice.fragments]
        for q in f.claims
            push!(units,(;q.definition,q.query_ref,q.definition_version,q.channel,q.context,guard=q.predicate,q.semantics,
                role=bindings[q.port],pre_action_references=q.reads,expected=q.value,asserted=q.holds,
                verdict=get(verdicts,q.query_ref,:unknown)))
        end
    end
    return units
end

function coverage_record(decision, item, effects, assessment;checks=(),service=nothing,confirmation=nothing,decision_sha256=nothing,
                         public_input=nothing,context_coverage=nothing,history=(),frames=nothing,program=nothing,
                         relation_task=nothing,relation_result=nothing,action_domain_version=0)
    scope = if isnothing(item.chosen)
        "unresolved"
    elseif !item.chosen.model.condition.complete
        "bounded_prediction_with_incomplete_conditions"
    else
        "predicted_queries_only"
    end
    obligations = copy(effects.alternatives)
    isempty(effects.residual) || push!(obligations,"unexplained_pixel_changes")
    isempty(effects.public_delta) || push!(obligations,"public_state_or_trace_needs_effect_model")
    isempty(assessment.assessments) && push!(obligations,"insufficient_public_support_for_prediction")
    if !isnothing(item.chosen) && !isnothing(item.chosen.model.rule.parent)
        push!(obligations,"unbound_joint_channels")
    end
    action_domain = action_domain_version==1 && !isnothing(public_input) ?
        confirmed_action_coverage(public_input.available_actions,context_coverage,action_key(item.action)) : nothing
    if isnothing(action_domain) && 6 in (candidate.action["id"] for candidate in decision.ranked) ||
            !isnothing(action_domain) && any(r->r.id==6 && !isnothing(r.unvisited) && r.unvisited>0,action_domain.actions)
        push!(obligations,"unprobed_click_coordinates")
    end
    units=coverage_queries(get(item,:forecasts,()),checks,decision_sha256)
    transitions = NamedTuple[]
    feedback = isnothing(relation_result) ? nothing : relation_result.feedback
    contrasts = isnothing(feedback) ? () : get(feedback,:transition_checks,())
    checks_by_version = Dict((row.key,row.version)=>row for row in contrasts)
    if !isnothing(relation_task)
        for prediction in get(relation_task,:transitions,())
            result = get(checks_by_version,(prediction.key,prediction.version),nothing)
            push!(transitions,(;definition=prediction.key,prediction.version,prediction.scope,
                prediction.expected,prediction.reads,verdict=isnothing(result) ? :unknown : get(result,:query_status,result.status),
                phase=isnothing(result) ? nothing : get(result,:phase,nothing),actual=isnothing(result) ? nothing : result.actual))
        end
    end
    scoped = if !isnothing(context_coverage)
        key = action_key(item.action)
        fresh = all(r->r.key!=key,context_coverage.previous)
        (;context_coverage...,confirmed_key=key,event=effects.event_id,new_binding=fresh,remaining=context_coverage.unvisited-fresh)
    end
    domain = isnothing(public_input) ? nothing : (;scene=relation_context(public_input),context_coverage=scoped,
        level=public_input.levels_completed,available=sort(public_input.available_actions),
        parameter_count=sum(id->id==6 ? 4096 : 1,public_input.available_actions;init=0))
    isnothing(action_domain) || (domain=merge(domain,(;confirmed_actions=action_domain)))
    return Dict("qualification"=>scope,"candidate_status"=>item.reason,
        "checked_queries"=>sort!(collect(keys(assessment.assessments))),"queries"=>units,
        "transition_queries"=>transitions,"relation_contracts"=>isnothing(relation_task) ? () : relation_task.contracts,
        "relation_checks"=>isnothing(feedback) ? () : get(feedback,:tests,()),
        "intervention"=>effects.event_id,"before"=>effects.before_id,"action"=>item.action,"domain"=>domain,
        "pre_action_history"=>history,"learned_history"=>get(item,:state_history,nothing),"ordered_frames"=>frames,"role_alternatives"=>effects.alternatives,
        "unexplained_pixels"=>length(effects.residual),"unresolved_measurements"=>effects.uncertain_meters,
        "confirmation_group"=>isnothing(confirmation) ? nothing : confirmation.origin,
        "decision_source"=>isnothing(service) ? nothing : service.choice.source,
        "served_questions"=>isnothing(service) ? () : service.served,
        "program_use"=>isnothing(program) ? nothing : get(program,"execution",get(program,"status",nothing)),
        "obligations"=>unique!(obligations))
end

function wait_worker(job, public_dir)
    path = joinpath(job,"worker-status.json")
    return open(joinpath(public_dir, "supervisor.lock"), "r") do lock
        while !isfile(path)
            ccall(:flock, Cint, (Cint, Cint), fd(lock), 6) == 0 &&
                error("Learning supervisor exited before reporting a worker result")
            systemerror("Unable to check supervisor liveness", Base.Libc.errno() != Base.Libc.EAGAIN)
            sleep(0.05)
        end
        read_json(path)
    end
end

function save_learning_input(store,path,input)
    blob = write_cognitive_owner(store,codeunits(JSON.json(pack_cognition(input;store))))
    atomic_json(path,blob)
end

function load_learning_input(store,path)
    wire = parse_json(String(read_cognitive_owner(store,read_json(path))))
    return unpack_cognition(wire;store)
end

function pending_learning_work(store)
    work = NamedTuple[]
    for job in learning_jobs(store)
        path = joinpath(job,"input","manifest.json")
        isfile(path) && isnothing(visible_assessment(job)) || continue
        manifest = read_json(path)
        push!(work,(job=basename(job),source=manifest["evidence_snapshot_id"],
            manifest=content_hash(read(path)),frontier=joinpath(basename(job),"output","search-state")))
    end
    return work
end

function finalize_learning!(knowledge, config, store, pairs, repo_root; frozen)
    publications = String[]
    if !frozen
        for batch in Iterators.partition(pairs,config.learning["batch_confirmed_events"])
            publication = online_learn!(knowledge,config,store,batch,repo_root)
            isnothing(publication) || push!(publications,publication)
        end
    end
    pending = summarize_learning!(store)
    return (; publications,pending)
end

function collect_online_job!(knowledge,config,rec,job,status,publications,program_jobs,completed_cohorts;
                             live_agenda=nothing)
    if job.kind == :effect
        publication = collect_effect_learning!(knowledge,config,rec.store,job.prepared,status)
        isnothing(publication) || push!(publications,publication)
    elseif job.kind == :relation
        publication = collect_relation_learning!(knowledge,rec.store,job.prepared,status)
        isnothing(publication) || push!(publications,publication)
    elseif job.kind == :policy
        assessment = collect_policy_learning!(knowledge,rec.store,job.prepared,status;
            available_after=rec.before_ref,live_agenda)
        haskey(assessment,"publication") && push!(publications,assessment["publication"])
    else
        assessment = collect_program_learning!(knowledge,rec.store,job.prepared,status;
            available_after=rec.before_ref)
        push!(program_jobs,assessment)
        haskey(assessment,"publication") && push!(publications,assessment["publication"])
        if haskey(assessment,"cohort") && assessment["search_complete"] &&
                !isempty(get(assessment,"programs",[]))
            push!(completed_cohorts,assessment["cohort"])
        end
    end
end

"""Retain the decision fields consumed by settlement and bind them to the full public record."""
function receipt_dispatch_inputs(record, content, before, prediction, choice)
    keys_read = ("unified_search", "reverse_experiment", "step_review", "generated_objects", "search_experiment", "factor_uses", "capability", "generated_reads", "command_id", "before_ref", "action", "definition_refs", "circuit_prediction", "joint_role_method",
                 "history_prediction", "context_coverage", "click_binding_domain", "public_relation_task", "adopted_proofs",
                 "control_experiment_sources", "effect_choice_rechecks", "effect_control_alternatives",
                 "effect_control_primary", "window_preservation", "window_construction_request", "visual_preparation", "construction_use_lineage", "scoped_uses", "scoped_history", "quotient_bindings",
                 "abstract_query_obligations", "discovery_obligations", "discovery_offers", "query_batch", "receipt_dimensions", "action_effect_task", "adjacent_effect", "generated_route", "self_application", "effect_invention", "member_observer", "response_operator", "timing_effects", "timing_experiment", "operator_judgment", "regulation_research", "observation_forecast", "member_forecast", "frontier_forecast", "exact_response", "motion_priority", "generated_methods", "isolated_probe")
    compact = content isa AbstractString
    chosen=(;choice.action,choice.source,choice.question,choice.control)
    hasproperty(choice,:receipt_goal) && (chosen=merge(chosen,(;choice.receipt_goal)))
    # The receipt ticket, including a restored one, is the only argument
    # delivered to observation. Keep the bindings needed to measure the gap
    # without retaining unrelated candidates or the full motion history.
    sweeps=get(get(choice,:operator_probe,(;)),:sweeps,())
    if !isempty(sweeps)
        evidence=map(sweeps) do s
            landing=isnothing(s.landing) ? nothing : (target=s.landing.target,)
            (;s.trigger,s.box,s.gap,s.remaining,track=(area=s.track.area,),landing)
        end
        chosen=merge(chosen,(operator_probe=(sweeps=evidence,),))
    end
    arbitration_record=get(record,"task_arbitration",(;))
    review=response_field(arbitration_record,:window_history_review,nothing)
    window_history_request=isnothing(review) ? nothing : response_field(review,:request)
    window_history_wait=response_field(arbitration_record,:window_history_wait,nothing)
    # Preserve protocol selectors even when their consumers are added after
    # this projection. A mechanism's string identifier is not a protocol.
    retained=Dict{String,Any}(k=>v for (k,v) in record if k in keys_read ||
        (endswith(k,"_version") && v isa Int))
    if haskey(record,"search_experiment")
        proof=ExperimentSearch.supplement_proof(record)
        isnothing(proof) || (retained["search_supplement"]=proof)
    end
    haskey(record,"dispatch_inventory") &&
        (retained["inventory_root"]=semantic_hash(parse_json(JSON.json(record["dispatch_inventory"]))))
    if get(record,"control_components_version",0)==2 && haskey(record,"public_goal_recheck")
        retained["goal_offer"]=frozen_goal_offer(record["public_goal_recheck"],arbitration_record)
    end
    obligation=stationary_obligation(record)
    isnothing(obligation) || (retained["stationary_obligation"]=obligation)
    return (;decision_record=retained,
            decision_sha256=compact ? String(content) : content_hash(content),fit_format=compact ? 2 : 1,
            read_events=isnothing(prediction) ? union([before],get(get(record,"adjacent_effect",(;)),:reads,String[]),
                get(get(record,"generated_reads",(;)),:reads,String[]),
                get(get(record,"generated_methods",(;)),:reads,String[]),
                get(get(record,"generated_route",(;)),:reads,String[])) :
                prediction.payload["event_reads"],
            choice=chosen,window_history_request,window_history_wait)
end

function ticket_context_review(ticket)
    version=get(ticket,:context_source_version,0)
    version isa Int && version in (0,1) &&
        get(ticket.decision_record,"context_source_version",0)===version ||
        error("Context source protocol differs from its frozen ticket")
    return version==1
end

struct FrozenReceiptClaims{T} <: AbstractVector{T}
    rows::Vector{T}
end

FrozenReceiptClaims(rows::Tuple) = FrozenReceiptClaims(collect(rows))
Base.size(claims::FrozenReceiptClaims) = size(claims.rows)
Base.IndexStyle(::Type{<:FrozenReceiptClaims}) = IndexLinear()
Base.getindex(claims::FrozenReceiptClaims,index::Int) = claims.rows[index]

"""Share only the frozen inputs. Every qualification retains its own ordered identity."""
struct SharedReceiptClaims <: AbstractVector{NamedTuple}
    templates::Vector{NamedTuple}
    slots::Vector{Int}
    definitions::Vector{String}
    qualifications::Vector{String}
    references::Vector{String}
    function SharedReceiptClaims(templates,slots,definitions,qualifications,references)
        length(slots)==length(definitions)==length(qualifications)==length(references) &&
            all(i->1<=i<=length(templates),slots) &&
            all(q->q.definition==q.qualification==q.query_ref=="" && plain_scalar_receipt(q),templates) ||
            error("Invalid shared receipt layout")
        new(templates,slots,definitions,qualifications,references)
    end
end

Base.size(claims::SharedReceiptClaims)=size(claims.slots)
Base.IndexStyle(::Type{SharedReceiptClaims})=IndexLinear()
function Base.getindex(claims::SharedReceiptClaims,i::Int)
    return merge(claims.templates[claims.slots[i]],(definition=claims.definitions[i],
        qualification=claims.qualifications[i],query_ref=claims.references[i]))
end

plain_scalar_receipt(q) = hasproperty(q,:operand_digest) && q.value isa Int &&
    q.definition isa String && q.qualification isa String && q.query_ref isa String &&
    !any(k->hasproperty(q,k),(:open_owner,:parent_predictions,:residual_omissions,:output_reads,:joint_prediction))

function freeze_receipt_claims(rows)
    # One index and three identity columns replace wide records. Recover the
    # ordinary layout when there is too little repetition to pay for the columns.
    (length(rows)<8 || !all(plain_scalar_receipt,rows)) && return FrozenReceiptClaims(rows)
    templates=NamedTuple[]
    positions=IdDict{Any,Int}()
    slots=Int[]
    reads=Dict{Vector{String},Vector{String}}()
    intern(v)=v isa Vector{String} ? get!(reads,v,v) : v
    for q in rows
        template=merge(q,(definition="",qualification="",query_ref="",
            reads=intern(q.reads),definition_reads=intern(q.definition_reads)))
        # Identity comparison deliberately retains distinct mutable bindings.
        index=get!(positions,template) do
            push!(templates,template)
            length(templates)
        end
        2length(templates)>length(rows) && return FrozenReceiptClaims(rows)
        push!(slots,index)
    end
    return SharedReceiptClaims(templates,slots,String[q.definition for q in rows],
        String[q.qualification for q in rows],String[q.query_ref for q in rows])
end

"""Count the actual claim mix in the existing read pass, without expanding any additional terms."""
function append_forecast_reads!(plan_reads,claims)
    count_queries=role_count_queries=translations=0
    # Consumers require event membership. Preserve first occurrence order and
    # keep each individual claim's read sequence intact for proof recovery.
    seen=Set{String}(plan_reads)
    blocks=Base.IdSet{Any}()
    for group in (claims isa ForecastClaims ? claims.groups : (claims,)), i in eachindex(group)
        id=claim_identity(group,i)
        if id.reads ∉ blocks
            push!(blocks,id.reads)
            for ref in id.reads
                ref in seen && continue
                push!(plan_reads,ref)
                push!(seen,ref)
            end
        end
        channel=claim_body(group,i).channel
        if startswith(channel,"count-") || startswith(channel,"count:") || channel=="count"
            count_queries+=1
            expression=hasproperty(id,:expression) ? id.expression : nothing
            expression isa Union{NamedTuple,AbstractDict} || continue
            ports=response_field(expression,:ports)
            ports isa Union{Tuple,AbstractVector} || continue
            role_count_queries+=any(name->name isa AbstractString && startswith(name,"definition-role/"),ports)
        elseif startswith(channel,"translation-") || startswith(channel,"translation:") || channel=="translation"
            translations+=1
        end
    end
    return (;queries=length(claims),count_queries,role_count_queries,translations)
end

function receipt_claim(q,operands)
    compact=(;q.definition,q.definition_version,q.semantic_digest,q.context,q.qualification,q.query_ref,
        before_ref=get(q,:before_ref,nothing),action=get(q,:action,nothing),
        q.window,q.phase,q.predicate,q.semantics,q.channel,q.guard,q.holds,q.value,q.reads,q.port,
        definition_reads=get(q,:definition_reads,()),relation_reads=get(q,:relation_reads,()),
        independent_port=independent_effect_port(q))
    joint_effect_proof(q) && (compact=merge(compact,(joint_effect_proof=true,)))
    isnothing(get(q,:open_owner,nothing)) && return merge(compact,(operand_digest=effect_operand_digest(q,operands),))
    open=merge(compact,(;q.open_owner,q.operand,output_interface=effect_query_interface(q)))
    hasproperty(q,:joint_prediction) && (open=merge(open,(;q.joint_prediction)))
    hasproperty(q,:qualification_origin) && (open=merge(open,(;q.qualification_origin,q.output_revalidation)))
    hasproperty(q,:parent_predictions) && (open=merge(open,(;q.parent_predictions)))
    hasproperty(q,:residual_omissions) && (open=merge(open,(;q.residual_omissions)))
    hasproperty(q,:output_count_reads) && (open=merge(open,(;q.output_count_reads)))
    return hasproperty(q,:output_reads) ? merge(open,(;q.output_reads)) : open
end

# Project directly into the settlement view. Scope, semantics and operand
# belong to the body. The predicate and its evidence stay branch-local.
# Preserve ordinal identities and independent withdrawals without allocating
# (or deep-copying) one complete receipt record per Cartesian-product cell.
function projected_receipt_claims(c::ProjectedClaims,operands)
    restore_count_identities!(c)
    n=length(c)
    n>=8 && 2length(c.bodies)<=n || return nothing
    skeletons=NamedTuple[receipt_claim(q,operands) for q in c.bodies]
    all(q->plain_scalar_receipt(q) && !hasproperty(q,:joint_effect_proof),skeletons) || return nothing
    reads=Dict{Vector{String},Vector{String}}()
    intern(v)=v isa Vector{String} ? get!(reads,v,v) : v
    templates=NamedTuple[]
    positions=IdDict{Any,Int}()
    slots=Vector{Int}(undef,n)
    definitions=Vector{String}(undef,n)
    qualifications=similar(definitions)
    references=similar(definitions)
    for i in 1:n
        body=c.slots[i]
        template=skeletons[body]
        alias=c.aliases[i]
        identity=isnothing(alias) ? template : alias
        # A typed reader may need extra expression-dependent fields. In that
        # case recover every ordinary record with the established reader.
        if !isnothing(alias) && !isnothing(response_field(alias.expression,:joint_output))
            return nothing
        end
        r=intern(identity.reads)
        d=intern(identity.definition_reads)
        branch=isnothing(alias) ? nothing : alias.branch
        key=(body,branch,r,d)
        index=get(positions,key,0)
        if iszero(index)
            2(length(templates)+1)<=n || return nothing
            isnothing(branch) || (template=merge(template,branch))
            push!(templates,merge(template,(definition="",qualification="",query_ref="",reads=r,definition_reads=d)))
            index=length(templates)
            positions[key]=index
        end
        slots[i]=index
        definitions[i]=identity.definition
        qualifications[i]=identity.qualification
        references[i]=identity.query_ref
    end
    return SharedReceiptClaims(templates,slots,definitions,qualifications,references)
end

"""The original decision carries the full declaration. Retain the fields read by receipt settlement."""
function receipt_action_item(item;contracts=())
    fields = (:state_history,:projected_choices,:program_choice,:program_ports,:program_probe,
              :program_application,:program_interface,:program_command,:program_numeric_probe)
    kept = (;(name=>getproperty(item,name) for name in fields if hasproperty(item,name))...)
    operands = IdDict{Any,String}()
    claim_groups = map(item.forecasts) do group
        if group.claims isa ProjectedClaims
            shared=projected_receipt_claims(group.claims,operands)
            isnothing(shared) || return shared
        end
        map(q->receipt_claim(q,operands),group.claims)
    end
    # Snapshot the retained data once for the whole dispatch. One copy preserves
    # sharing between claims and detaches their evidence from live bindings.
    forecasts = map(item.forecasts,deepcopy(claim_groups)) do group,claims
        frozen=claims isa SharedReceiptClaims ? claims : freeze_receipt_claims(claims)
        (;group.choice,group.qualification,claims=frozen)
    end
    observations=[o for o in get(item,:output_observations,())
        if any(c->get(c,:output_observation,nothing)==o.probe,contracts)]
    compact=(;item.action,item.chosen,item.reason,kept...,forecasts)
    return isempty(observations) ? compact : merge(compact,(output_observations=observations,))
end

# Specialize on the individual check layout. Skip non-refutations before
# hashing the version. A missing status still fails for an addressed row.
function dispatch_revision_refutation!(readers,q,event_id)
    hasproperty(q,:status) && q.status!=:refuted && return
    subscribers=get(readers,get(q,:definition_version,nothing),nothing)
    isnothing(subscribers) && return
    q.status==:refuted && q.event==event_id || return
    for rejected in subscribers
        push!(rejected,q.query_ref)
    end
    return nothing
end

# Active and observed mechanisms can share a prior version. Each revision
# owns its own ordered list, including repeated reads of the same query.
function mechanism_revisions!(syntax,pairs_to_check,checks,event_id,new_scene)
    revisions=Any[]
    readers=Dict{String,Vector{Vector{Any}}}()
    conditions=Dict{String,RevisionConditionBytes}()
    readings=RevisionReadings()
    equal_pairs=shared_candidates=compared_candidates=0
    for (prior,model) in pairs_to_check
        (isnothing(prior) || prior===model) && continue
        same=unchanged_revision_inputs!(readings,prior,model)
        if !isnothing(same)
            equal_pairs+=1
            shared_candidates+=same.shared
            compared_candidates+=same.total-same.shared
            continue
        end
        left=revision_side!(readings,prior)
        right=revision_side!(readings,model)
        parent,replacement=left.version,right.version
        parent==replacement && continue
        rejected=Any[]
        push!(get!(Vector{Vector{Any}},readers,parent),rejected)
        prior_evidence=revision_side_evidence!(syntax,left,conditions,readings)
        next_evidence=revision_side_evidence!(syntax,right,conditions,readings)
        push!(revisions,Dict("withdrawn"=>parent,"replacement"=>replacement,
            "parent_meaning"=>prior_evidence.meaning,"replacement_meaning"=>next_evidence.meaning,
            "parent_semantics"=>prior_evidence.digest,"replacement_semantics"=>next_evidence.digest,
            "refuted_queries"=>rejected,"domain_continuous"=>!new_scene,
            "restored"=>!prior.condition.feasible && model.condition.feasible,
            "event_ref"=>event_id,"counterexamples"=>model.counterexamples,
            "outstanding"=>[model.condition.unresolved; model.condition.excluded; model.unknown]))
    end
    count_work!("revision_numeric_rows",readings.seen_rows)
    count_work!("revision_numeric_row_encodings",length(readings.rows)+readings.separate_rows)
    count_work!("revision_public_slot_reuses",readings.slot_reuses)
    count_work!("revision_guard_record_reuses",readings.guard_reuses)
    count_work!("revision_numeric_columns",readings.columns)
    count_work!("revision_numeric_sorts",length(readings.groups))
    count_work!("revision_numeric_history_images",length(readings.histories))
    count_work!("revision_numeric_ordered_terms",length(readings.rank))
    count_work!("revision_version_columns",length(readings.version_text))
    count_work!("revision_semantic_columns",length(readings.semantic_text))
    count_work!("revision_numeric_claims",readings.claims)
    count_work!("revision_numeric_expressions",length(readings.expressions))
    # These counts concern raw candidates in unchanged pairs. They include
    # out-of-scope claims and cannot be added to the qualified term count.
    count_work!("revision_unchanged_pairs",equal_pairs)
    count_work!("revision_shared_candidates",shared_candidates)
    count_work!("revision_equal_candidates",compared_candidates)
    isempty(readers) && return revisions
    count_work!("revision_condition_encodings",length(conditions))
    count_work!("revision_condition_reuses",2length(revisions)-length(conditions))
    for q in checks
        dispatch_revision_refutation!(readers,q,event_id)
    end
    return revisions
end

# Ordinary learning can run without autonomous spatial control. Numeric
# mechanisms still get their normal share of work in that configuration.
continue_numeric_construction!(knowledge,work,visual::Union{Nothing,VisualControl}) =
    continue_numeric_construction!(knowledge,work;visual_meters=isnothing(visual) ? () : visual.meters)

"""Record the confirmed intervention and score the original frozen decision once."""
Base.@nospecializeinfer function ingest_confirmed_intervention!(store,before,resulting,
                                        @nospecialize(state),@nospecialize(ticket),config,responses,backends;
                                        frozen,remaining,elapsed,replay=false)
    (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
        confirmations,effect_comparisons,exploration_frontier,count,continuation,goal_pending,
        contact_pending,program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,
        measurement,policy_needs_review,policy_refutations,pending_policy,policy_counterexample,
        relation_policy_cursor,attempted_relation_policies,policy_experiment_after,spatial,
        spatial_origin,visual,consumed_depth) = state
    (;item,program_selected,program_attempt,relation_policy,decision_record,arbitration,
        confirmation,certified_repeat,comparison,experiment,intervention,spatial_choice,
        visual_ticket,relation_proposal,policy_gap,projected,projection_choice,program_note,
        program_forecast,contact_domain,plan,policy_note,goal_cursor,policy_task,comparison_context,
        conditional_response,task) = ticket
    decision = ticket.decision
    entry,obs,event = before,before.observation,resulting.event
    reviewing=hasproperty(state,:step_followup)
    if reviewing
        !frozen || error("Frozen step settlement")
        StepReview.checked_order(ticket,event["before_ref"],event["action"],obs,event["sequence"])
    else
        StepReview.require_keys(decision_record,("step_review_version","step_review","generated_objects",
            "search_experiment_version","search_experiment","factor_uses"),false)
    end
    component_version=get(decision_record,"control_components_version",0)
    previous_goal=hasproperty(goal_pending,:link) ? goal_pending.link : nothing
    if component_version==2
        haskey(decision_record,"goal_offer")==!isnothing(previous_goal) ||
            error("Missing or unsolicited public goal follow-up")
    end
    if hasproperty(goal_pending,:link)
        goal_pending.link.event==event["before_ref"] || error("Pending public goal lost its original receipt")
        goal_pending=nothing
    elseif hasproperty(goal_pending,:capability)
        goal_pending.event==event["before_ref"] || error("Effect preparation outlived its receipt")
        goal_pending=nothing
    end
    learned_preparation=get(ticket,:learned_preparation,nothing)
    id = event["command_ref"]
    compact_fit=get(ticket,:fit_format,1)==2
    paid=replay ? paid_check(store,event,ticket) : nothing
    isnothing(paid) || (elapsed=paid.row["round_trip_seconds"])
    review_context_sources=ticket_context_review(ticket)
    learning_changes=compact_fit ? NamedTuple[] : nothing
    decision_record["command_id"] == id && decision_record["action"] == event["action"] &&
        before.event["event_id"] == decision_record["before_ref"] == event["before_ref"] ||
        error("Frozen decision and confirmed intervention differ")
    action_object_version=get(ticket,:action_object_contract_version,0)
    stability_version=get(ticket,:action_object_stability_version,0)
    if stability_version!==0 || haskey(decision_record,"action_object_stability_version")
        stability_version===1 && action_object_version===6 &&
            get(decision_record,"action_object_stability_version",nothing)===1 ||
            error("Frozen action–object stability contract differs from its ticket")
    end
    if action_object_version>=5 || haskey(decision_record,"action_object_contract_version")
        get(decision_record,"action_object_contract_version",nothing)===action_object_version ||
            error("Action–object version differs between the frozen decision and receipt ticket")
    end
    knowledge.receipt.event == event["before_ref"] &&
        !haskey(knowledge.observations,event["event_id"]) ||
        error("The confirmed intervention was already ingested or has a different predecessor")
    boundary = receipt_query_boundary(obs,resulting.observation)
    public_results = (;event=event["event_id"],window=:final,levels_completed=boundary.levels_after,
        advanced=boundary.advanced,state=boundary.state,terminal=boundary.terminal,
        available_actions=resulting.observation.available_actions,object_continuity=boundary.reason)
    limits = mechanism_limits(config)
    relation_tasks = !frozen
    transfer = frozen && get(decision_record,"frozen_relation_version",0)==1
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    history_widths = get(something(config.search,Dict()),"history_lengths",[1,2,4])
    synthesis_work = get(something(config.search,Dict()),"synthesis_work_per_receipt",8)
    program_selected && !isnothing(program_attempt) && push!(program_attempts,program_attempt)
    if !isnothing(relation_policy)
        scope = relation_policy.cursor.policy.body["scope"]
        push!(attempted_relation_policies,(scope,relation_policy.context))
    end
    referenced_definitions = get(decision_record,"definition_refs",String[])
    decision_depth = maximum((knowledge.definition_depths[id] for id in referenced_definitions); init=0)
    consumed_depth = max(consumed_depth,decision_depth)
    if !isnothing(confirmation) && isnothing(certified_repeat)
        persist_effect_confirmation!(store,interrupt_effect_confirmation!(confirmations,"intervening_public_event"))
        isnothing(effect_comparisons) || (effect_comparisons.pending = nothing)
    end
    confirmation_feedback = observe_effect_confirmation!(confirmations,entry,resulting,item.action;
        selected=certified_repeat,history,store,response_window=confirmation_window(relation_proposal),
        controlled_contrast=!isnothing(comparison) && comparison.stage == :one_condition)
    persist_effect_confirmation!(store,confirmation_feedback)
    register_evidence_obligation!(store,resulting;frozen)
    if relation_tasks
        record_experiment_prefix!(experiments,obs.levels_completed,obs.available_actions,history,item.action,event["event_id"];cell=get(item,:state_history,nothing))
    end
    isnothing(experiment) || record_experiment_service!(experiments,store,experiment,event)
    sample = motion_example(entry,resulting;history,previous_regions=knowledge.receipt)
    before_regions = knowledge.receipt
    after_regions = receipt_regions(resulting;previous=entry,previous_regions=knowledge.receipt)
    adjacent_verdict=haskey(decision_record,"adjacent_effect") ?
        adjacent_settlement(decision_record["adjacent_effect"],entry,resulting,after_regions.pattern,boundary) : nothing
    if !frozen && !isnothing(adjacent_verdict)
        process_learning!(learning_changes,decision_record["adjacent_effect"],adjacent_verdict,event["event_id"])
        operational_learning!(learning_changes,adjacent_verdict.operational,event["event_id"])
    end
    endpoint_view = receipt_endpoint_view(after_regions.pattern;
        track_readers=relation_tasks && get(decision_record,"receipt_endpoint_reuse_version",0)==1)
    click_domain=get(decision_record,"click_binding_domain",nothing)
    click_trace=isnothing(click_domain) || item.action["id"]!=6 ? nothing :
        settle_click_binding(click_domain,entry,resulting,boundary;before_regions,after_regions)
    partitioned=!frozen && get(decision_record,"phase_partition_version",0)==1
    partitions=if partitioned
        partition_role_candidates(entry.observation,resulting.observation,after_regions,entry.event["event_id"];
            previous_regions=before_regions,prior=entry,entry=resulting,
            isolated=!isnothing(get(ticket,:cognitive_independence,nothing)))
    elseif !frozen && resulting.observation.action["id"]==6
        clicked_partition_roles(entry.observation,resulting.observation,after_regions,entry.event["event_id"])
    end
    isnothing(partitions) || admit_partition_roles!(knowledge,partitions,store_path(store,"publication"))
    after_groups = last(after_regions.frames).groups
    effects = observed_effects(entry,resulting;meters=measurement,before_regions,after_regions)
    contracts=get(arbitration,:contracts,())
    spatial_probes=Dict(c.question=>spatial_probe_answer(c.spatial_probe,obs,resulting.observation)
        for c in contracts if hasproperty(c,:spatial_probe))
    if get(ticket,:stationary_spatial_effects,false) && !isempty(spatial_probes)
        effects=observe_stationary_spatial_effects(effects,contracts,spatial_probes,last(before_regions.frames).groups,
            [frame.groups for frame in after_regions.frames])
    end
    intervention_feedback = observe_intervention!(intervention_memory,intervention,entry,resulting,effects;
        learn=!frozen,ordinal=count+1,selected=get(arbitration,:choice,nothing),adaptive=haskey(decision_record,"generated_route"))
    knowledge.observations[effects.event_id] = effects
    if sequence_enabled
        push!(sequence_events,merge(resulting,(pre_history=get(item,:state_history,nothing),)))
    end
    spatial_feedback = nothing
    visual_feedback = nothing
    contact_feedback = nothing
    visual_observation = nothing
    visual_preparation_confirmation = nothing
    site_transitions = NamedTuple[]
    motion_revision = nothing
    if !isnothing(spatial)
        contact_feedback = observe_visual_contact!(visual,spatial,entry,resulting;learn=!frozen)
        if obs.levels_completed == resulting.observation.levels_completed
            spatial_feedback = observe_spatial!(spatial,entry,resulting,effects)
            site_transitions = update_contact_sites!(visual,spatial,resulting)
            visual_observation = observe_visual!(visual,spatial,entry,resulting,spatial_feedback,effects)
            if !isnothing(spatial_feedback)
                origin = locate_role(sample.before,spatial)
                key = (origin,item.action["id"])
                if haskey(spatial.conditions,key)
                    evidence = motion_evidence(spatial,origin,item.action["id"],sample.before,obs.action["id"];current=true)
                    motion_revision = (origin,action=item.action["id"],status=evidence.status,
                        reads=evidence.reads,variables=sort!(collect(keys(spatial.conditions[key]));by=repr))
                end
            end
            pose = get(something(spatial_choice,(;)),:pose,nothing)
            region_probe = get(something(spatial_choice,(;)),:region_probe,nothing)
            if !isnothing(pose)
                verdict = if isnothing(spatial_feedback)
                    "unknown"
                else
                    agreement = spatial_feedback.continuable && spatial_feedback.after == spatial_choice.destination &&
                        spatial_feedback.orientation_before == pose.before &&
                        spatial_feedback.orientation_after == pose.after
                    agreement ? "supported" : "refuted"
                end
                visual_feedback = (contract="observed_role_orientation",expected=pose,verdict)
            elseif !isnothing(region_probe) && spatial_choice.destination == region_probe.point
                verdict = isnothing(spatial_feedback) ? "unknown" :
                    spatial_feedback.after == region_probe.point ? "supported" : "refuted"
                visual_feedback = (contract="observed_region_overlap",expected=region_probe,verdict)
            elseif !isnothing(visual.field) && !isnothing(get(something(spatial_choice,(;)),:expected,nothing))
                actual = visual_value(last(resulting.observation.frames),visual.field)
                if isnothing(spatial_feedback) || isnothing(actual)
                    visual_feedback = (actual=actual,verdict="unknown")
                else
                    agreement = spatial_feedback.after == spatial_choice.destination &&
                        actual == spatial_choice.expected
                    visual_feedback = (actual=actual,point=spatial_feedback.after,
                        verdict=agreement ? "supported" : "refuted")
                end
            end
            visual_preparation_version=get(ticket,:visual_preparation_version,0)
            if visual_preparation_version>=1 && !isnothing(visual_ticket) && spatial_choice===visual_ticket.proposal
                get(decision_record,"visual_preparation",nothing)==visual_ticket.preparation ||
                    error("Visual preparation lost its original decision")
            end
            visual_preparation_confirmation=settle_visual_plan!(visual,visual_ticket,spatial_choice,resulting.observation,
                spatial_feedback,visual_feedback;event,boundary,preparation_version=visual_preparation_version)
        else
            begin_visual_level!(visual,spatial)
            spatial = rebind_spatial(spatial,last(resulting.observation.frames),effects.event_id)
            spatial_origin = relation_context(resulting.observation)
        end
    end
    assessment = isnothing(item.chosen) ? (actual=Dict(),assessments=Dict()) :
        measure_joint((model=item.chosen.model.rule,fragments=item.chosen.fragments),sample.after;
            effects,groups=after_groups,boundary)
    confirmed_step = program_selected || !isnothing(relation_policy) ?
        frozen_step_confirmation(before,resulting,ticket) : nothing
    original_program_outputs = if program_selected && !frozen && boundary.reason==:continuous
        read_adopted_program_outputs(store,program_cursor,item,assessment,effects,confirmed_step,
            decision_record["adopted_proofs"],arbitration.choice,program_note["use_scope"])
    else
        Dict{String,NamedTuple}()
    end
    joint_output_gains=NamedTuple[]
    typed_control_gains=NamedTuple[]
    effect_updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
    if !frozen && confirm_effect_choice_rechecks!(knowledge.dependencies,get(decision_record,"effect_choice_rechecks",()))
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
    residual_omission_queries=Set(c.residual_omission_probe.query for c in arbitration.contracts if hasproperty(c,:residual_omission_probe))
    track_joint=get(ticket,:track_joint_validation,false)
    execution_stage!("settle_queries")
    capability=get(decision_record,"source_capability_version",0)
    capability===0 || capability===1 || error("Unsupported source capability version")
    derivations=get(decision_record,"origin_derivations_version",0)
    derivations===0 || (derivations===1 || (derivations===2 || derivations===ORIGIN_FORECAST_VERSION) && !frozen) && capability===1 ||
        error("Unsupported origin derivations")
    pricing=derivations>=2 ? receipt_pricing(confirmations.origin_prices,
        confirmation_group(confirmations.seen,effects.event_id),derivations,paid) : nothing
    source_groups=capability==1 ? receipt_sources(confirmations.seen,effects.event_id;routing=derivations>0,pricing) : confirmations.seen
    settlement_phase!("effect_queries")
    query_checks = settle_effect_queries!(knowledge,item.forecasts,sample.after,effects,after_groups;track_joint,
        learn=!frozen,boundary,before_frame=sample.before,original_program_outputs,sequence=event["sequence"],joint_output_gains,
        dependency_updates=effect_updates,learning_changes,confirmation_groups=source_groups,typed_control_gains,
        residual_omission_queries,remember_residual_omissions=get(ticket,:residual_omission_experiments,false),
        joint_control_receipt=get(ticket,:joint_control_receipt,false),joint_goal_plans=get(ticket,:joint_goal_plans,false))
    settlement_phase!("effect_dependencies")
    typed_control_validations=settle_typed_control_validations(arbitration.contracts,item.forecasts,query_checks,
        knowledge.query_feedback,confirmations.seen,sample.event_id)
    claims = Iterators.flatten(f.claims for f in item.forecasts)
    effect_reads=compact_fit && !frozen ?
        receipt_effect_reads(claims,query_checks,decision_record["adopted_proofs"],arbitration.contracts,event;
            alternatives=get(decision_record,"effect_control_alternatives",()),
            primary=get(decision_record,"effect_control_primary",nothing),
            grouped=get(ticket,:effect_read_grouping,false)) : ()
    effect_read_impacts=apply_effect_read_impacts!(knowledge,effect_updates,event;receipt_reads=effect_reads,track_joint)
    if !isempty(effect_read_impacts) || !isempty(effect_reads)
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
    required_open=frozen ? NamedTuple[] : required_open_effect_repairs(knowledge,item.forecasts,query_checks,
        decision_record["adopted_proofs"],arbitration.choice,arbitration.contracts,sample.event_id)
    continuations=NamedTuple[]
    repair_readings=Dict{String,NamedTuple}()
    for c in arbitration.contracts
        hasproperty(c,:repair_probe) || continue
        fragments=arbitration.repair_bindings[c.question]
        answer=read_open_repair(knowledge,c,fragments,event,effects,sample.after,after_groups,boundary)
        repair_readings[c.question]=answer
        push!(continuations,(;answer,fragments))
    end
    scientific=read_scientific_questions(arbitration,entry,event,effects,sample.after;groups=after_groups,boundary)
    frontier_preparations=nothing
    action_object_history=NamedTuple[]
    action_object_history_distinction=nothing
    settlement_phase!("relation_observation")
    relation_feedback = if transfer
        relations.transitions.dependencies === knowledge.dependencies &&
            error("Target shares source qualification state")
        observation=observe_relations!(relations,entry,resulting,effects,contact_feedback,site_transitions,
            relation_proposal;groups=decision.groups,after_groups,after_regions,scientific,endpoint_view,
            confirmation_group=isnothing(confirmation_feedback) ? nothing : confirmation_feedback.origin)
        finish_relation_dispatch!(relations,relation_proposal;feedback=observation.feedback)
        observation
    elseif relation_tasks
        context_contract = findfirst(c->hasproperty(c,:public_query) && c.public_query.kind==:changed_context_response,
            arbitration.contracts)
        context_obligation = isnothing(context_contract) ? nothing : last(arbitration.contracts[context_contract].subject)
        observation = observe_relations!(relations,entry,resulting,effects,contact_feedback,site_transitions,
            relation_proposal;groups=decision.groups,after_groups,after_regions,context_obligation,scientific,
            confirmation_group=isnothing(confirmation_feedback) ? nothing : confirmation_feedback.origin,
            role_binding_contracts=[c for c in arbitration.contracts if hasproperty(c,:role_binding_probe)],learning_changes,
            click_trace,endpoint_view,partitions,progress_entry=ref->experiment_entry(store,experiment_event(store,ref)))
        settlement_phase!("construction_consumers")
        construction_sources=register_construction_source!(knowledge,observation,entry,resulting,effects,contracts;endpoint_view)
        isempty(construction_sources) || (observation=merge(observation,(;construction_sources)))
        construction_uses=settle_construction_consumers!(knowledge,item.forecasts,query_checks,event,
            observation.confirmation_group,decision_record,contracts;groups=confirmations.seen)
        isempty(construction_uses) || (observation=merge(observation,(;construction_uses)))
        paused=Set(key for work in values(state.intervention_closure.unfinished)
            for key in get(work,:required_endpoints,()))
        if !frozen && !isnothing(observation.feedback)
            endpoints=get(observation.feedback,:transition_checks,())
            union!(paused,required_endpoint_repairs(relations.transitions,endpoints,decision_record["adopted_proofs"],
                arbitration.choice,arbitration.contracts,event["event_id"]))
        end
        settlement_phase!("transition_frontier")
        expanded = expand_transition_frontier!(relations.transitions,synthesis_work;paused)
        historical=NamedTuple[]
        settlement_phase!("history")
        finish_relation_dispatch!(relations,relation_proposal;feedback=observation.feedback)
        if !isnothing(exploration_frontier)
            frontier_options!(exploration_frontier,relation_context(obs),decision.ranked,intervention)
            refined = frontier_observe!(exploration_frontier,relations;
                dynamic_interpretations=get(ticket,:action_object_contract_version,0)>=5,
                minimal_history=get(decision_record,"history_input_carrier_version",0)==2,
                project_history=get(decision_record,"history_projection_version",0)>=1)
            if !frozen && get(decision_record,"recursive_discovery_version",0)>=1
                delayed=observe_delayed_history!(relations)
                isnothing(delayed) || (observation=merge(observation,(delayed_history=delayed,)))
            end
            coverage=get(decision_record,"context_coverage",nothing)
            gain=frontier_binding_gain(exploration_frontier,relations,coverage;changes=learning_changes)
            isnothing(gain) || (observation=merge(observation,(frontier_binding_gain=gain,)))
            if !isnothing(refined)
                observation = merge(observation,(history_refinement=refined,))
                if refined.status=="refined"
                    historical=reinterpret_endpoint_history!(relations,refined)
                    action_object_history_distinction=get(refined,:distinction,nothing)
                    samples = [(;event=relation_ref(row),cell=public_history_cell(relations,row.context,row.preceding))
                        for row in relations.samples if relation_ref(row) in refined.evidence]
                    proof = bind_confirmation_history!(confirmations,first(samples).cell.definition,
                        [(;s.event,cell=content_hash(JSON.json(s.cell.value))) for s in samples])
                    for h in proof
                        persist_effect_confirmation!(store,effect_confirmation_record(confirmations.groups[h.origin]))
                    end
                    observation = merge(observation,(confirmation_history=proof,))
                end
            end
            routes=get(ticket,:frontier_routes,nothing)
            route = if isnothing(routes)
                shared=get(ticket,:frontier_preparation_proposal,nothing)
                confirm_frontier_route!(exploration_frontier,relations,isnothing(shared) ? relation_proposal : shared)
            else
                frontier_preparations=settle_frontier_preparations(relations,arbitration.contracts,event)
                confirm_frontier_routes!(exploration_frontier,routes,frontier_preparations,event["event_id"])
            end
            isnothing(route) || (observation = merge(observation,(frontier_continuation=route,)))
        end
        if !isempty(historical)
            action_object_history=historical
            observation=merge(observation,(history_reinterpretations=historical,))
            expanded=isnothing(expanded) ?
                (;scope="history",frontier=nothing,added=String[],condition=nothing,reinterpretations=historical) :
                merge(expanded,(reinterpretations=[expanded.reinterpretations;historical],))
        end
        if !isnothing(expanded)
            atomic_json(store_path(store,"learning","synthesis",effects.event_id * ".json"),
                (;event=effects.event_id,cursor=relations.transitions.cursor,expanded...))
        end
        observation
    end
    settlement_phase!("response_learning")
    policy_conflicts = if transfer
        filter(c->c.scope ∉ state.target_withdrawals,policy_read_conflicts(knowledge,relations))
    elseif relation_tasks
        invalidate_policy_reads!(knowledge,relations)
    else
        NamedTuple[]
    end
    if !isnothing(policy_gap) && policy_gap.truth == :disproven
        relation_policy_cursor = nothing
    end
    circuit_feedback = if relation_tasks && haskey(decision_record,"circuit_prediction")
        selected_contract=findfirst(c->c.question==arbitration.choice.question,arbitration.contracts)
        preparation=isnothing(selected_contract) ? nothing :
            get(arbitration.contracts[selected_contract],:preparation_probe,nothing)
        control=(;arbitration.choice,proofs=decision_record["adopted_proofs"],program=program_note,preparation)
        settle_circuit_prediction!(responses,store,decision_record["circuit_prediction"],relations;
            event,declarations=get(item,:forecasts,()),checks=query_checks,control,
            response_gate=(groups=confirmations.seen,invalid=knowledge.dependencies.invalid),
            experiment_sources=get(decision_record,"control_experiment_sources",()),
            change_process=circuit_change_process(config),
            control_readable=query_window(boundary,:final,-1;global_extent=true).readable,
            worker=get(backends,"circuit_query",get(backends,"circuit_python",nothing)))
    end
    circuit_ticket=get(decision_record,"circuit_prediction",nothing)
    circuit_read=frozen ? nothing : confirmed_circuit_read(responses,circuit_ticket,circuit_feedback)
    circuit_gain=circuit_weight_learning(responses,circuit_ticket,circuit_feedback;changes=learning_changes,read=circuit_read)
    circuit_effect_gain=frozen ? nothing : circuit_effect_projection_learning(responses,
        circuit_ticket,circuit_feedback;changes=learning_changes)
    circuit_output_gain=get(ticket,:learn_circuit_output,false) ?
        circuit_output_projection_learning(responses,circuit_ticket,circuit_feedback,circuit_read;changes=learning_changes) : nothing
    if relation_tasks && !frozen && event["action"]["id"]==7
        close_history_protocols_at_boundary!(responses,store,event)
    end
    history_feedback = relation_tasks && haskey(decision_record,"history_prediction") ?
        settle_history_prediction!(responses,store,decision_record["history_prediction"],relations;event) : nothing
    history_protocol_version=get(ticket,:history_protocol_learning,0)
    if !frozen && history_protocol_version>0
        history_protocol_learning!(learning_changes,get(decision_record,"history_prediction",nothing),history_feedback,event;
            version=history_protocol_version)
    end
    model_comparison=compare_frozen_response_models(get(decision_record,"circuit_prediction",nothing),
        get(decision_record,"history_prediction",nothing),circuit_feedback,history_feedback,event)
    if relation_tasks && haskey(backends,"circuit_python")
        refinement = get(relation_feedback,:history_refinement,nothing)
        batch = config.learning["batch_confirmed_events"]
        worker = backends["circuit_python"]
        observe_response!(responses,relations;refinement,declarations=get(item,:forecasts,()),checks=query_checks)
        closed_test = !isnothing(history_feedback) && any(r->r.status!="continuation",get(history_feedback,:protocols,()))
        history_conflict=!isnothing(model_comparison) && "history_model" in model_comparison.revisions
        # Preserve existing slots. For newly due work, freeze the same
        # inputs without allowing a task to run ahead of offline recovery.
        request_history_model!(responses,worker,relations,event["event_id"],batch;
            priority=!isnothing(refinement) || closed_test || history_conflict,launch=!replay)
        request_response_model!(responses,worker,relations,event["event_id"],batch;
            policy=get(config.learning,"circuit_policy",nothing),store,launch=!replay)
    end
    settlement_phase!("program_feedback")
    policy_experiment_after = nothing
    relation_policy_feedback = if !isnothing(relation_policy)
        guard_context=get(decision_record,"policy_evidence_version",0)==1 ?
            (;event=sample.event_id,groups=confirmations.seen) : nothing
        feedback = confirm_relation_policy!(relation_policy,relations,relation_feedback,resulting;
            dispatch=confirmed_step,guard_context)
        relation_policy_cursor = feedback.cursor
        policy_experiment_after = feedback.experiment_after
        (;event=sample.event_id,feedback.result,feedback.branches,feedback.experiment_after,
            feedback.claim_scope,feedback.preparation,definition=relation_policy.cursor.policy.definition)
    end
    if transfer
        union!(state.target_withdrawals,(c.scope for c in policy_conflicts))
        if !isnothing(relation_policy_feedback) && relation_policy_feedback.result==:withdrawn
            push!(state.target_withdrawals,relation_policy.cursor.policy.body["scope"])
        end
    end
    if !isnothing(relation_policy_cursor) && any(c->c.scope == relation_policy_cursor.policy.body["scope"],policy_conflicts)
        relation_policy_cursor = nothing
    end
    policy_recoveries = recover_relation_policy_steps!(relations,store,before,resulting)
    if !isnothing(relation_policy_cursor) && !isnothing(relation_policy_cursor.blocked) &&
            relation_policy_cursor.blocked.reason==:historical_policy_requires_replan
        relation_policy_cursor=nothing
    end
    resulting_history = if !isempty(relations.history_scopes)
        context=relation_context(resulting.observation)
        haskey(relations.history_scopes,context) ?
            confirmed_history_read(relations,resulting.observation,sample.event_id;context) : nothing
    end
    typed_observations=[c.typed_observation for c in query_checks if hasproperty(c,:typed_observation)]
    contact_binding=if !isnothing(learned_preparation) && learned_preparation.condition.kind==:admissible_contact
        chosen=get(ticket,:goal_ticket_question,nothing)
        use=only(c.control_use for c in contracts if hasproperty(c,:control_use) &&
            (isnothing(chosen) || c.question==chosen))
        get(use,:contact_binding,nothing)
    end
    settle_public_goal!(policy_note,item.action,obs,resulting.observation,sample.event_id;
        state_history=resulting_history,typed_observations,relations,contact_binding)
    if !isnothing(policy_note) && haskey(policy_note,"effect_route")
        if policy_note["public_goal_feedback"].query_status in (:effect_routed,:effect_prepared)
            goal_pending=next_effect_route(policy_note,ticket.effect_cursor,sample.event_id,resulting.observation)
        end
    elseif get(something(policy_note,Dict()),"operation",nothing) in ("prepare_observed_effect","test_prepared_effect") &&
            policy_note["public_goal_feedback"].query_status in (:effect_prepared,:rebound_prepared)
        goal_pending=next_effect_preparation(policy_note,sample.event_id)
    end
    if !isnothing(policy_note) && get(policy_note,"operation",nothing) == "observe_program_binding"
        settle_program_binding_observation!(policy_note,program_frontier,obs,effects,item.action,query_checks;store)
    end
    goal_readings=Dict{String,NamedTuple}()
    for c in get(arbitration,:contracts,())
        probe=get(c,:preparation_probe,nothing)
        isnothing(probe) && continue
        receipt=Dict{String,Any}("goal"=>probe.goal,"operation"=>probe.operation)
        settle_public_goal!(receipt,item.action,obs,resulting.observation,sample.event_id;state_history=resulting_history,typed_observations)
        goal_readings[c.question]=receipt["public_goal_feedback"]
    end
    program_binding_observations = NamedTuple[]
    for binding in get(arbitration,:program_binding_offers,())
        note=binding.note
        settled=note === policy_note && haskey(note,"command_role_receipt") ? note :
            settle_program_binding_observation!(copy(note),program_frontier,obs,effects,item.action,query_checks;store)
        push!(program_binding_observations,(;binding.question,receipt=settled["command_role_receipt"],
            result=settled["public_goal_feedback"]))
    end
    abstraction = findfirst(c->hasproperty(c,:projected_distinction),arbitration.contracts)
    marker=isnothing(abstraction) ? nothing : arbitration.contracts[abstraction].projected_distinction
    abstraction_feedback = if !isnothing(marker) && marker.phase=="preparation"
        settle_experiment_preparation!(knowledge.projections,policy_note,marker,event,obs,resulting.observation,history;
            before_history=get(decision,:state_history,nothing),after_history=resulting_history)
    elseif isnothing(marker) || boundary.reason==:continuous
        observe_abstraction_trial!(knowledge.projections,policy_note,item.action,
            sample.event_id,obs,resulting.observation,history;before_ref=event["before_ref"],
            before_history=get(decision,:state_history,nothing),store)
    end
    isnothing(abstraction_feedback) || mark_cognitive_write!(:knowledge)
    projection_learning = if !frozen && get(ticket,:learn_projected_changes,false) && !isnothing(abstraction)
        projected_receipt_learning!(learning_changes,knowledge.projections,abstraction_feedback,
            arbitration.contracts[abstraction],event)
    else
        ()
    end
    projection_feedback = if !isnothing(projected)
        local_feedback = projection_choice === item.chosen ? assessment :
            measure_joint((model=projection_choice.model.rule,fragments=projection_choice.fragments),sample.after;
                effects,groups=after_groups,boundary)
        check_projection!(knowledge.projections,projected,sample.before,sample.after,effects,
            local_feedback,limits.history_lengths;frozen,previous=obs,next=resulting.observation)
    end
    settled_cursor = program_selected ? program_cursor : nothing
    required_program = nothing
    program_interface_confirmation = nothing
    program_interface_gain = nothing
    if program_selected
        use_scope = program_note["use_scope"]
        program_assessment = hasproperty(item,:program_probe) ? measure_program_probe(item,sample.after,effects,after_groups;boundary) : assessment
        original_ports=Dict(r.port=>r for r in values(original_program_outputs))
        settled = program_receipt!(program_cursor,item,program_assessment,effects;
            dispatch=confirmed_step,use_scope,original_ports)
        if !frozen && boundary.reason==:continuous
            original=settled
            settled=recheck_repaired_program!(store,program_cursor,original)
            if settled!==original
                program_note["rechecked_observation"]=(;original.response,
                    queries=[r.query for r in original.checks if r.result!="supported" || r.binding!=:observed])
            end
        end
        program_note["query_judgments"] = settled.checks
        program_note["confirmed_bindings"] = (;settled.step,settled.before,settled.event,settled.interface,
            settled.verified_outputs,settled.substitution)
        response = settled.response
        read_interface=get(item,:program_interface,nothing)
        if !isnothing(read_interface) && response in ("advance","completed")
            repaired=read_interface.revision
            if !frozen && boundary.reason==:continuous
                program_interface_confirmation=confirm_program_interface!(program_cursor,item,settled,confirmed_step,
                    program_note,obs;programs=knowledge.programs)
            end
            if !isnothing(program_interface_confirmation)
                c=program_interface_confirmation
                program_note["repaired_interface"]=c
                program_interface_gain=program_interface_learning!(learning_changes,c)
                if haskey(program_refutations,repaired.scope)
                    previous=program_refutations[repaired.scope]
                    program_refutations[repaired.scope]=(;previous.event,previous.queries,repaired_event=sample.event_id)
                end
            end
            program_cursor.repair=nothing
        end
        suffix_valid = true
        if !isnothing(program_forecast) && !isnothing(projection_feedback) && !projection_feedback.matching
            # Refute just this full-frame continuation. A local step can
            # have delivered every interface value it promised.
            program_note["projection_feedback"] = "goal_projection_refuted"
            suffix_valid = false
        end
        if !isnothing(program_forecast) && (length(program_forecast.path)>1 ||
                !isnothing(program_forecast.continuation) || hasproperty(program_forecast,:contact_target) ||
                goal_reads_history(get(program_forecast,:public_goal,nothing)))
            expected_history=qualified_history_read(get(first(program_forecast.path).successor,:state_history,nothing))
            if !isnothing(expected_history)
                matches=history_read_binding(expected_history)==history_read_binding(resulting_history)
                program_note["history_feedback"]=(expected=expected_history,actual=resulting_history,matched=matches)
                suffix_valid &= matches
            end
        end
        if response in ("advance","completed") && !isnothing(program_forecast) && length(program_forecast.path) == 1
            here = last(resulting.observation.frames)
            context = [history;item.action["id"]]
            achieved = if hasproperty(program_forecast,:public_goal) && isnothing(program_forecast.continuation)
                all(==(proven),projected_goal_relations(program_forecast.public_goal,
                    (frame=here,history=context,available_actions=resulting.observation.available_actions,state_history=resulting_history)))
            elseif hasproperty(program_forecast,:contact_target)
                !isnothing(planned_contact_step(contact_domain,program_forecast.contact_target,
                    resulting.observation,sample.event_id))
            elseif !isnothing(program_forecast.role)
                locate_role(here,program_forecast.role) == program_forecast.target
            else
                suffix_valid && here == last(program_forecast.path).frame
            end
            program_note["preparation_established"] = achieved
            program_note["public_outcome"] = resulting.observation.levels_completed > obs.levels_completed ||
                resulting.observation.state == "WIN"
            if achieved
                response = "completed"
                program_note["terminated_at_goal"] = true
                contact_pending = get(program_forecast,:contact_target,nothing)
            else
                suffix_valid = false
            end
        end
        if response in ("advance","completed") && !suffix_valid && !get(program_note,"preparation_established",false)
            program_note["local_feedback"] = response
            response = "goal_projection_refuted"
        end
        program_note["feedback"] = response
        adopted=frozen ? NamedTuple[] : adopted_program_counterexamples(
            query_checks,decision_record["adopted_proofs"],arbitration.choice,sample.event_id)
        isempty(adopted) || response=="effect_refuted" ||
            error("A refuted adopted program postcondition was graded as an unresolved binding")
        if response != "advance"
            if response == "effect_refuted"
                queries = sort!([c.query for c in settled.checks if c.result == "refuted"])
                program_refutations[use_scope] = (;event=sample.event_id,queries)
                if isempty(adopted)
                    gap = reopen_program_interface!(program_cursor,obs,settled,use_scope;
                        programs=knowledge.programs,state_history=get(item,:state_history,nothing),history)
                    if !isnothing(gap)
                        program_note["interface_revision"] = gap
                        if gap.scope == use_scope
                            program_refutations[use_scope] = (;event=sample.event_id,queries,suspended=program_cursor)
                        else
                            program_refutations[use_scope] = (;event=sample.event_id,queries,revision_scope=gap.scope)
                        end
                    end
                else
                    all(p->p.channel in queries,adopted) ||
                        error("A refuted program postcondition did not reach its original step")
                    application=item.program_application
                    step=program_cursor.program.steps[settled.step]
                    root=(;event=sample.event_id,program=program_cursor.program.definition,
                        publication=program_cursor.program.publication,settled.step,settled.interface,use_scope,
                        training_event=step["event_ref"],queries=adopted)
                    required_program=(;root,cursor=program_cursor,judgment=settled,original=confirmed_step,
                        application,state_history=qualified_history_read(get(item,:state_history,nothing)))
                    program_note["interface_refutation"] = root
                end
            elseif response in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved")
                program_note["observation_obligation"] = (;scope=use_scope,event=sample.event_id,reason=response,
                    queries=[c.query for c in settled.checks if c.result != "supported" || c.binding != :observed])
                program_note["confirmed_waiting_observation"]=true
            end
            program_note["withdrawn_suffix"] = response == "completed" ? Int[] :
                collect(settled.step+1:length(program_cursor.program.steps))
            if response == "effect_refuted"
                delete!(program_frontier,program_execution_ref(program_cursor))
            else
                remember_program_prefix!(program_frontier,program_cursor)
            end
            (isnothing(program_cursor.repair) || !isnothing(required_program)) && (program_cursor = nothing)
        else
            remember_program_prefix!(program_frontier,program_cursor)
        end
    end
    program_interruptions = transport_program_frontier!(program_frontier,settled_cursor,effects,after_groups;frame=sample.after)
    required_recovered_programs=NamedTuple[]
    program_recoveries = recover_program_steps!(program_frontier,settled_cursor,store,before,resulting,effects,after_groups;
        programs=knowledge.programs,learn=!frozen,refutations=required_recovered_programs)
    for duty in required_recovered_programs
        program_refutations[duty.root.use_scope]=(;duty.root.event,queries=[r.query for r in duty.refutation.ports])
    end
    recovered_validations=[r.validation for r in program_recoveries if hasproperty(r,:validation)]
    for validation in recovered_validations
        prior=get(program_refutations,validation.scope,nothing)
        isnothing(prior) && continue
        program_refutations[validation.scope]=(;prior.event,prior.queries,repaired_event=validation.proof.event)
    end
    if !isnothing(program_cursor) && any(r->r.origin == program_execution_ref(program_cursor),program_interruptions)
        program_cursor = nothing
    end
    transported = Base.IdSet()
    for prior in values(program_refutations)
        hasproperty(prior,:suspended) || continue
        suspended = prior.suspended
        suspended in transported && continue
        push!(transported,suspended)
        (!isnothing(suspended.repair) && suspended.repair.event != sample.event_id && isnothing(suspended.binding_gap)) || continue
        transport = transport_program_outputs!(suspended,effects,after_groups;frame=sample.after)
        if transport == :unresolved
            suspended.binding_gap = (event=sample.event_id,step=suspended.next_step,observations=String[])
            suspended.repair = merge(suspended.repair,(binding=:unresolved,binding_event=sample.event_id))
        end
    end
    if !isnothing(plan)
        truth = joint_query_truth(assessment.assessments)
        if truth == disproven
            policy_note["feedback"] = "withdrawn_after_feedback"
        else
            continuation = plan
            if truth == unknown_truth
                policy_note["feedback"] = "suspended_unobserved_query"
                policy_note["observation_obligation"] = (;event=sample.event_id,
                    queries=sort!([key for (key,value) in assessment.assessments if value=="unknown"]))
            end
        end
    end
    if !isnothing(goal_cursor) && isnothing(learned_preparation)
        feedback = confirm_goal_step(goal_cursor,resulting.observation,assessment;state_history=resulting_history,
            alternatives=get(item,:projected_choices,()),effects,boundary,groups=after_groups)
        policy_note["feedback"] = feedback.status
        if !isnothing(feedback.invalidation)
            feedback.invalidation["event_ref"] = sample.event_id
            policy_note["invalidation"] = feedback.invalidation
        end
        goal_pending = feedback.next
    end
    level_changed = obs.levels_completed != resulting.observation.levels_completed
    level_changed && (contact_pending = nothing)
    if level_changed
        program_cursor = nothing
        close_program_context!(program_frontier,program_refutations,sample.event_id)
    end
    settlement_phase!("trial_archive")
    new_scene = trial_domain(obs) != trial_domain(resulting.observation)
    old_observed = frozen || new_scene ? empty(knowledge.observed_conditions) : copy(knowledge.observed_conditions)
    trial_frames=trial_component_reader()
    old=update_trial_archive!(knowledge,PublicTrial(sample,item.action,effects),obs,resulting.observation,
        limits,required_open;frozen,new_scene,frame_components=trial_frames)
    settlement_phase!("output_observations")
    output_observation_gains=NamedTuple[]
    output_observations=settle_output_observations!(knowledge,item,arbitration.contracts,
        entry,resulting,effects,after_groups,boundary,store_path(store,"publication");
        learn=!frozen,gains=output_observation_gains)
    settlement_phase!("observed_conditions")
    observed_condition_revisions = !frozen && !new_scene && !isnothing(relation_feedback) ?
        revise_observed_conditions!(knowledge,relations,relation_proposal,relation_feedback,limits;frame_components=trial_frames) : NamedTuple[]
    frozen || report_trial_work!(trial_frames)
    settlement_phase!("output_construction")
    window_construction_feedback=nothing
    path_changes=!frozen && get(decision_record,"recursive_discovery_version",0)>=5 ? NamedTuple[] : nothing
    if !frozen
        continue_numeric_construction!(knowledge,synthesis_work,visual)
        diagnosis=get(decision_record,"window_construction_request",nothing)
        feedback=isnothing(diagnosis) ? nothing : Ref{Any}(nothing)
        recognized=advance_output_constructions!(knowledge,synthesis_work,store_path(store,"publication"),limits;
            diagnosis=new_scene ? nothing : diagnosis,feedback,path_changes)
        if !isnothing(diagnosis)
            window_construction_feedback=isnothing(feedback[]) ? (id=diagnosis["id"],window=diagnosis["window"],
                question=diagnosis["question"],catalog=diagnosis["catalog"],
                status=new_scene ? "public_scope_changed" : "no_construction_work") :
                merge(feedback[],(;constructed_in_intervention=length(recognized)))
        end
    end
    !frozen && !isempty(knowledge.relation_publications) && activate_relation_publications!(knowledge)
    settlement_phase!("certificate_publication")
    frozen || persist_relation_certificates!(store,
        Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)));knowledge)
    settlement_phase!("revision_evidence")
    revision_syntax=RevisionSyntax()
    pairs_to_check = Iterators.flatten((((get(old,m.rule.id,nothing),m) for m in knowledge.active),
        ((get(old_observed,k,nothing),m) for (k,m) in knowledge.observed_conditions)))
    revisions=mechanism_revisions!(revision_syntax,pairs_to_check,query_checks,sample.event_id,new_scene)
    count_refinements=count_scope_changes(old,knowledge.active,sample,item.action)
    settlement_phase!("control_and_service")
    monitored_policy = isnothing(pending_policy) ? policy_task : merge(pending_policy,(recheck=false,))
    policy_result = policy_task_feedback(monitored_policy,contact_feedback,entry,resulting,site_transitions,visual)
    if !isnothing(policy_result) && policy_result.result == :awaiting_visible_result
        pending_policy = policy_task
    elseif !isnothing(pending_policy) && policy_result.result == :continue &&
            !haskey(visual.site_entries,pending_policy.site)
        policy_result = merge(policy_result,(result=:invalidated_variant,))
    end
    if !isnothing(policy_result) && policy_result.result in (:refuted_branch,:invalidated_variant)
        if policy_result.result == :refuted_branch
            policy_refutations[monitored_policy.use_scope] = effects.event_id
        end
        if !isnothing(contact_feedback) && contact_feedback.outcome == :blocked
            policy_counterexample = (definition=monitored_policy.definition,
                event=contact_feedback.event,origin=contact_feedback.origin,action=contact_feedback.action,
                site=contact_feedback.point)
        end
    end
    if !isnothing(policy_result) && policy_result.result ∉ (:awaiting_visible_result,:continue)
        pending_policy = nothing
    end
    comparison_feedback = if !isnothing(effect_comparisons)
        settle_effect_comparison!(effect_comparisons,entry,resulting,comparison;remaining=remaining,response_window=confirmation_window(relation_proposal),
            context=comparison_context,conditional=conditional_response,
            state_history=get(ticket,:effect_history,nothing),
            allow_seed=!(!isnothing(certified_repeat) && isnothing(comparison)),
            confirmation_done=!isnothing(confirmation_feedback) && confirmation_feedback.status == "completed",
            local_checks=comparison_local_checks(relation_proposal,relation_feedback))
    end
    if !isnothing(effect_comparisons) && !isnothing(confirmation_feedback) &&
            confirmation_feedback.status != "pending" && confirmation_feedback.remaining > 0
        effect_comparisons.pending = nothing
    end
    transition_feedback = isnothing(relation_feedback) ? nothing : get(relation_feedback,:feedback,nothing)
    context_comparison = get(something(relation_feedback,(;)),:context_comparison,nothing)
    isnothing(context_comparison) || (public_results=merge(public_results,(;context_comparison)))
    endpoint_checks = [q for t in get(something(transition_feedback,(;)),:transition_checks,()) for q in get(t,:queries,())]
    if any(c->get(something(get(c,:public_query,nothing),(;)),:kind,nothing)==:delayed_response,contracts) &&
            !isnothing(before_regions.pattern) && !isnothing(after_regions.pattern)
        delayed_response=(;initial_action=obs.action,followup_action=resulting.observation.action,
            initial=receipt_window_counts(before_regions.pattern),followup=receipt_window_counts(after_regions.pattern;endpoint_view))
        public_results=merge(public_results,(;delayed_response))
    end
    ordered_controls=ordered_control_readings(relations,contracts)
    isempty(ordered_controls) || (public_results=merge(public_results,(;ordered_controls)))
    rebound_responses=rebound_response_readings(relations,contracts,after_regions.pattern;endpoint_view)
    isempty(rebound_responses) || (public_results=merge(public_results,(;rebound_responses)))
    transfers=context_transfer_readings(contracts,after_regions.pattern,confirmations.seen,event["event_id"],
        resulting.observation.action;agenda=get(decision_record,"recursive_discovery_version",0)>=3 ? relations : nothing,
        retain=get(decision_record,"recursive_discovery_version",0)>=4,
        source_review=review_context_sources)
    isempty(transfers) || (public_results=merge(public_results,(;context_transfers=transfers)))
    if get(decision_record,"recursive_discovery_version",0)>=5 && !frozen
        programs=history_program_readings!(relations.transitions.dependencies,contracts,after_regions.pattern,
            confirmations.seen,event["event_id"],resulting.observation.action)
        isempty(programs) || (public_results=merge(public_results,(;history_programs=programs)))
    end
    suffix_readings=delayed_history_readings(contracts,resulting.observation,confirmations.seen,event["event_id"],boundary)
    isempty(suffix_readings) || (public_results=merge(public_results,(;suffix_readings)))
    history_transfers=history_transfer_readings(contracts,resulting.observation,confirmations.seen,event["event_id"],boundary)
    isempty(history_transfers) || (public_results=merge(public_results,(;history_transfers)))
    prefix_responses=prefix_response_readings(store,contracts,after_regions.pattern;endpoint_view)
    isempty(prefix_responses) || (public_results=merge(public_results,(;prefix_responses)))
    phase_responses=phase_response_readings(contracts,obs,resulting.observation,event,after_regions.pattern;endpoint_view)
    isempty(phase_responses) || (public_results=merge(public_results,(;phase_responses)))
    role_readings=Dict(c.question=>control_role_reading(c.evidence,obs,resulting.observation)
        for c in contracts if hasproperty(c,:evidence) && !isempty(c.evidence.roles))
    reading_checks=endpoint_reading_checks(contracts,obs,resulting.observation,event["event_id"];
        groups=(last(before_regions.frames).groups,after_groups))
    history_routes=settle_history_preparations(relations,contracts,event)
    if isnothing(frontier_preparations)
        frontier_preparations=settle_frontier_preparations(relations,contracts,event)
    end
    control_version=get(ticket,:control_use_collection_version,0)
    multiple_controls=control_version>=1
    control_contracts=filter(c->hasproperty(c,:control_use),contracts)
    role_bindings=get(something(relation_feedback,(;)),:role_bindings,Dict())
    # Resolve the original interpretation before granting control. Revision
    # remains after settlement, so a new definition cannot justify its own data.
    stability_groups=stability_version==1 ? confirmations.seen : nothing
    prepared_object=action_object_version<1 ? nothing :
        read_action_object!(knowledge.dependencies,entry,resulting,after_regions.pattern,
            ticket.decision_sha256,contracts,phase_responses;
            role_answers=action_object_version>=2 ? role_bindings : (;),
            interpretation_reads=action_object_version>=3,dynamic_interpretations=action_object_version>=5,
            endpoint_view,stability_groups)
    control_inputs=(;effects=query_checks,endpoints=get(something(transition_feedback,(;)),:transition_checks,()),
        before_history=get(ticket,:effect_history,nothing),state_history=resulting_history,typed_observations,role_bindings,
        strict_joint_receipt=control_version>=2)
    control_answers_by_question=Dict{String,NamedTuple}()
    if multiple_controls
        replication_version=get(ticket.decision_record,"spatial_replication_version",0)
        for c in control_contracts
            use=c.control_use
            required=replication_version===1 && use.definition.owner==:spatial
            required==hasproperty(use,:replication) || error("Spatial proof missing or out of scope")
            required==hasproperty(use,:replication_basis) || error("Spatial prefix missing or out of scope")
            if required
                expected=replicated_spatial_transition(use,r->experiment_event(store,r),
                    e->experiment_entry(store,e).observation)
                expected==use.replication || error("Spatial proof changed after dispatch")
            end
            get(c.control_use,:object_requirement,nothing)==control_object_requirement(c) ||
                error("Missing frozen object requirement for control")
        end
        control_answers_by_question=settle_control_uses!(knowledge.dependencies,[c.control_use for c in control_contracts],
            obs,resulting.observation,event,entry.event["sequence"],confirmations.seen;
            stability=isnothing(prepared_object) ? nothing : prepared_object.stability,
            control_inputs...,learning_changes,learn=!frozen)
    elseif !isempty(control_contracts)
        use=only(control_contracts).control_use
        control_answers_by_question[use.question]=settle_control_use!(knowledge.dependencies,use,obs,resulting.observation,
            event,entry.event["sequence"],confirmations.seen;control_inputs...,learning_changes,learn=!frozen)
    end
    if any(r->!isnothing(r.admitted) || !isnothing(r.rejection) || !isnothing(r.withdrawal),values(control_answers_by_question))
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
    if !isnothing(learned_preparation)
        chosen=get(ticket,:goal_ticket_question,nothing)
        control=multiple_controls ? only(c for c in control_contracts if c.question==chosen) : only(control_contracts)
        use=control.control_use
        !multiple_controls || use.participation==:dispatch || error("A following use cannot advance the selected goal")
        goal_pending=settle_public_goal_plan!(goal_cursor,policy_note,learned_preparation,use,control_answers_by_question[control.question],
            resulting.observation;state_history=resulting_history)
    end
    role_control_withdrawals=frozen ? NamedTuple[] :
        settle_shared_role_control!(knowledge.dependencies,contracts,role_bindings;changes=learning_changes,
            settled=Set(c.control_use.scope for c in control_contracts))
    if !isempty(role_control_withdrawals)
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
    program_refutation=isnothing(required_program) ? nothing :
        (;required_program.root.event,arbitration.choice.question,required_program.root.queries)
    construction_answers=Dict(c.question=>construction_probe_answer(c.construction_probe,entry,resulting,effects.pattern,
        item.forecasts,confirmations.seen) for c in contracts if hasproperty(c,:construction_probe))
    visual_continuation_answers=read_visual_continuations(contracts,obs,resulting.observation,event,boundary)
    query_feedback=if haskey(decision_record,"query_batch")
        mark_cognitive_write!(:relations)
        settle_query_batch!(relations,decision_record["query_batch"],contracts,obs,resulting.observation,
            event,decision.groups,after_groups,boundary,relation_feedback)
    elseif boundary.history!=:continuous && !isempty(relations.query_heads)
        mark_cognitive_write!(:relations)
        empty!(relations.query_heads)
        nothing
    end
    observe_omissions=!frozen && get(decision_record,"unclaimed_version",0) in 1:UNCLAIMED_VERSION
    observation_readings=observe_omissions ? read_observation_probes(contracts,
        get(decision_record,"observation_forecast",nothing),obs,resulting.observation,event,effects.pattern,
        effects.alternatives) : ()
    operator_verdict=haskey(decision_record,"response_operator") ?
        settle_response_operator(decision_record["response_operator"],entry,resulting,after_regions.pattern) : nothing
    invention=if haskey(decision_record,"effect_invention")
        if !frozen
            mark_cognitive_write!(:knowledge)
            mark_cognitive_write!(:relations)
        end
        read_generation=get(state,:read_generation,nothing)
        get(decision_record,"read_generation_version",0)===(isnothing(read_generation) ? 0 : read_generation.version) ||
            error("Different generation journal at settlement")
        get(decision_record,"read_opportunity_version",0)===read_opportunity_version(read_generation) ||
            error("Different read opportunity policy at settlement")
        isnothing(read_generation) || mark_cognitive_write!(:read_generation)
        transport=get(decision_record,"effect_transport_version",0)
        transport===0 || (!frozen && supported_effect_transport(transport)) ||
            error("Different transport protocol at settlement")
        Base.ScopedValues.with(EFFECT_TRANSPORT=>(transport>0),EFFECT_TRANSPORT_GUARDS=>(transport>=2),
                               EFFECT_DEPARTURES=>(transport>=3),EFFECT_MOTION=>(transport>=4),
                               EFFECT_BOUNDARY=>(transport>=5)) do
            settle_invented_response!(knowledge,decision_record["effect_invention"],entry,resulting,after_regions.pattern,
                confirmations.seen;frozen,endpoint_view,read_generation)
        end
    end
    regulation_test=get(decision_record,"regulation_experiment_version",0)==1 ?
        read_regulation_test(contracts,operator_verdict,event,confirmations.seen) : nothing
    event["action"]["id"]==7 && !frozen && hasproperty(state,:generated_routes) && GeneratedRoutes.clear!(state.generated_routes)
    if haskey(decision_record,"isolated_probe") && haskey(decision_record,"search_experiment_version")
        # The menu-only probe owns no continuation and pays no route. Its
        # confirmed public images remain in the ordinary occurrence history.
        GeneratedRoutes.clear!(state.generated_routes)
        state.generated_routes.last=event["event_id"]
    end
    generated=haskey(decision_record,"generated_route") ?
        GeneratedRoutes.settle!(state.generated_routes,decision_record["generated_route"],entry,resulting) : nothing
    search_experiment=haskey(decision_record,"search_experiment") ?
        ExperimentSearch.measure(decision_record["search_experiment"],entry,resulting,confirmations.seen) : nothing
    reverse_experiment=if haskey(decision_record,"reverse_experiment")
        ReverseExperiments.receipt!(state.reverse_journal,decision_record["reverse_experiment"],
            entry,resulting,arbitration)
    end
    service_result = settle_service!(service,arbitration,event;checks=Iterators.flatten((query_checks,endpoint_checks,reading_checks)),
        recovered_validations,recovered_refutations=getproperty.(required_recovered_programs,:refutation),
        observations=(;generated,search_experiment,reverse_experiment,operational=isnothing(adjacent_verdict) ? () : adjacent_verdict.operational,
            observation_readings,regulation_test,invention,query_feedback,public=public_results,goal_readings,confirmation=confirmation_feedback,circuit=circuit_feedback,history=history_feedback,spatial_probes,role_readings,repair_readings,output_observations,control_answers_by_question,
            history_routes,frontier_preparations,scientific=scientific.responses,abstraction=abstraction_feedback,
            role_bindings,typed_control_validations,construction_answers,click_trace,visual_continuations=visual_continuation_answers,
            program_bindings=Dict(b.question=>b.result for b in program_binding_observations),
            goal=isnothing(policy_note) ? nothing : get(policy_note,"public_goal_feedback",nothing),
            program=isnothing(program_note) ? nothing : get(program_note,"feedback",nothing),
            program_service=isnothing(program_note) ? nothing : get(program_note,"service_question",nothing),
            program_interface=program_interface_confirmation,program_refutation,
            program_numeric=isnothing(program_note) ? () : get(program_note,"query_judgments",())))
    settlement_phase!("verdict")
    check_record = Dict("event_ref"=>sample.event_id,"action"=>item.action,"round_trip_seconds"=>elapsed,
            "definition_refs"=>referenced_definitions,"consumed_definition_depth"=>decision_depth,
            "read_events"=>hasproperty(ticket,:read_events) ? ticket.read_events :
                isnothing(ticket.prediction) ? [sample.before_id] : ticket.prediction.payload["event_reads"],
            "expected"=>isnothing(item.chosen) ? Dict() : item.chosen.expected,
            "actual"=>assessment.actual,"assessments"=>assessment.assessments,"revisions"=>revisions,"count_domain_refinements"=>count_refinements,
            "goal_preimage_observations"=>goal_readings,"public_outcome_facts"=>public_results,"effect_query_checks"=>query_checks,"abstraction_feedback"=>abstraction_feedback,
            "question_settlement"=>service_result,
            "circuit_prediction_feedback"=>circuit_feedback,"history_prediction_feedback"=>history_feedback,
            "independent_response_feedback"=>model_comparison,
            "evidence"=>public_effect_record(effects),"coverage"=>coverage_record(decision,item,effects,assessment;checks=query_checks,
                service=arbitration,confirmation=confirmation_feedback,public_input=obs,history,
                decision_sha256=compact_fit ? ticket.decision_sha256 : nothing,
                context_coverage=get(decision_record,"context_coverage",nothing),
                frames=[(;ordinal=i-1,blob=event["response_blob"],shape=size(frame))
                    for (i,frame) in enumerate(resulting.observation.frames)],program=program_note,
                relation_task=get(decision_record,"public_relation_task",nothing),relation_result=relation_feedback,
                action_domain_version=get(decision_record,"action_domain_coverage_version",0)),
            "policy"=>policy_note,"program"=>program_note,"projection"=>projection_feedback,
            "task_feedback"=>advancement_feedback(task,entry,resulting,contact_feedback),
            "intervention_feedback"=>intervention_feedback,
            "repeat_confirmation"=>confirmation_feedback,
            "effect_comparison"=>comparison_feedback,
            "public_relation_feedback"=>relation_feedback,
            "observed_condition_revisions"=>observed_condition_revisions,
            "relation_policy_feedback"=>relation_policy_feedback,"relation_policy_invalidations"=>policy_conflicts,
            "confirmed_step_recoveries"=>(;programs=program_recoveries,policies=policy_recoveries),
            "learned_policy_feedback"=>policy_result,"program_interruptions"=>program_interruptions,
            "spatial_feedback"=>spatial_feedback,
            "visual_feedback"=>visual_feedback,"contact_feedback"=>contact_feedback,
            "site_transitions"=>site_transitions,
            "site_surveys"=>isnothing(visual) ? [] : take_site_surveys!(visual),
            "visual_observation"=>visual_observation,"motion_revision"=>motion_revision)
    if haskey(decision_record,"stationary_obligation")
        check_record["stationary_response"]=stationary_response(decision_record,obs,resulting.observation,effects.event_id)
    end
    if !isnothing(query_feedback)
        check_record["query_results"]=query_feedback.results
        isempty(query_feedback.endpoint_evidence) ||
            (check_record["query_endpoint_evidence"]=query_feedback.endpoint_evidence)
    end
    isnothing(generated) || (check_record["generated_route"]=generated)
    isnothing(adjacent_verdict) || (check_record["adjacent_effect"]=adjacent_verdict)
    isnothing(invention) || (check_record["effect_invention"]=invention)
    if haskey(decision_record,"action_effect_task") && !hasproperty(decision_record["action_effect_task"],:completion)
        check_record["action_effect_task"]=judge_effect_relation(decision_record["action_effect_task"],
            entry,resulting,after_regions.pattern;endpoint_view)
    end
    if haskey(decision_record,"response_operator")
        check_record["response_operator"]=operator_verdict
        if haskey(decision_record,"timing_effects")
            check_record["timing_effects"]=settle_timing_effects(decision_record["timing_effects"],
                entry,resulting,after_regions.pattern,confirmations.seen)
        end
        if haskey(decision_record,"timing_experiment")
            check_record["timing_experiment"]=settle_timing_experiment(decision_record["timing_experiment"],
                resulting.event,after_regions.pattern,entry.observation,resulting.observation,confirmations.seen;
                initial=get(decision_record["timing_effects"],:initial,missing))
        end
        isnothing(regulation_test) || (check_record["regulation_test"]=regulation_test)
        if haskey(decision_record,"operator_judgment")
            check_record["operator_judgment"]=settle_operator_judgment(decision_record["operator_judgment"],
                check_record["response_operator"],after_regions.pattern,item.action)
        end
    end
    if haskey(decision_record,"receipt_dimensions")
        check_record["receipt_dimensions"]=settle_receipt_dimensions(decision_record["receipt_dimensions"],
            after_regions.pattern,item.action;endpoint_view)
    end
    if !isnothing(spatial_choice) && get(spatial_choice,:executes_contact,false) &&
            !isnothing(get(spatial_choice,:contact,nothing))
        check_record["progress_settlement"]=settle_progress_prediction(spatial_choice.contact,entry,resulting,contact_feedback)
    end
    if transfer
        check_record["target_revalidation"]=(;event=event["event_id"],feedback=relation_policy_feedback,
            withdrawn=sort!(collect(state.target_withdrawals)))
    end
    if !isnothing(path_changes) && !isempty(path_changes)
        check_record["generation_withdrawals"]=path_changes
    end
    if !isnothing(DISCOVERY_TRACES[])
        guard=if get(decision_record,"receipt_guard_version",0)===1 && !haskey(decision_record,"isolated_probe") &&
                any(k->startswith(k,"fold/"),keys(state.generator))
            (;load=ref->parse_json(String(read_blob(store,ref))),ledger=state.generator,
                game=event["version_refs"]["game"],sequence=event["sequence"],deliveries=NamedTuple[])
        end
        ingest_discovery_receipt!(check_record,DISCOVERY_TRACES[],after_regions.pattern,knowledge.dependencies,
            confirmations.seen,event["event_id"],event["before_ref"],get(decision_record,"recursive_discovery_version",0);guard)
    end
    reuse_capture=INGESTION_JOIN_REUSE[]
    if !isnothing(reuse_capture)
        check_record["witness_reuse"]=isnothing(reuse_capture[]) ? nothing :
            merge(reuse_capture[],(;event=sample.event_id))
    end
    if haskey(decision_record,"discovery_offers")
        check_record["discovery_offers"]=decision_record["discovery_offers"]
    end
    if haskey(decision_record,"discovery_obligations")
        check_record["discovery_obligations"]=decision_record["discovery_obligations"]
    end
    if haskey(decision_record,"abstract_query_obligations")
        check_record["abstract_query_obligations"]=decision_record["abstract_query_obligations"]
        settle_lift_searches!(knowledge.projections,check_record["abstract_query_obligations"])
    end
    isnothing(visual_preparation_confirmation) || (check_record["visual_preparation_confirmation"]=visual_preparation_confirmation)
    if action_object_version>=1
        check_record["action_object_unit"]=record_action_object!(knowledge.dependencies,entry,resulting,
            after_regions.pattern,ticket.decision_sha256,action_object_history,contracts,phase_responses;
            role_answers=action_object_version>=2 ? role_bindings : (;),interpretation_reads=action_object_version>=3,
            scoped_interpretations=action_object_version>=4,dynamic_interpretations=action_object_version>=5,
            history_distinction=action_object_history_distinction,endpoint_view,
            stability_groups,prepared=prepared_object)
        phase_response=get(something(relation_feedback,(;)),:phase_response,nothing)
        reuse=receipt_endpoint_reuse(endpoint_view,phase_response,check_record["action_object_unit"])
        isnothing(reuse) || (check_record["receipt_endpoint_reuse"]=reuse)
        if !frozen && get(decision_record,"recursive_discovery_version",0)>=5
            check_record["action_category"]=action_category(relations,check_record["action_object_unit"])
        end
    end
    isempty(program_binding_observations) || (check_record["program_binding_observations"]=program_binding_observations)
    if multiple_controls
        check_record["control_qualifications"]=[control_answers_by_question[k] for k in sort!(collect(keys(control_answers_by_question)))]
        if component_version in (1,2) && !isempty(control_contracts)
            stability=isnothing(prepared_object) ? nothing : prepared_object.stability
            check_record["control_components"]=[control_components(c.control_use,control_answers_by_question[c.question],
                obs,resulting.observation,event,control_inputs,stability;version=component_version)
                for c in sort(collect(control_contracts);by=c->c.question)]
        end
    elseif !isempty(control_answers_by_question)
        check_record["control_qualification"]=only(values(control_answers_by_question))
    end
    if component_version==2 && !isnothing(previous_goal)
        after=resulting.observation
        observed=receipt_query_boundary(obs,after)
        progress=observed.reason in (:continuous,:level_boundary) ?
            (after.state=="WIN" || observed.advanced ? :advanced : :unchanged) : :unread
        check_record["control_followup"]=settle_goal_offer(decision_record["goal_offer"],previous_goal,
            arbitration.choice,event,progress)
    end
    isnothing(click_trace) || (check_record["click_binding"]=click_trace)
    if haskey(decision_record,"joint_role_method")
        check_record["joint_role_method"]=settle_joint_method!(state.joint_methods,
            decision_record["joint_role_method"],event,click_trace,confirmations.seen,knowledge.dependencies)
    end
    isempty(role_control_withdrawals) || (check_record["role_control_withdrawals"]=role_control_withdrawals)
    isnothing(circuit_gain) || (check_record["circuit_weight_gain"]=circuit_gain)
    isnothing(program_interface_gain) || (check_record["program_interface_gain"]=program_interface_gain)
    isnothing(circuit_effect_gain) || (check_record["circuit_effect_projection_gain"]=circuit_effect_gain)
    isnothing(circuit_output_gain) || (check_record["circuit_output_projection_gain"]=circuit_output_gain)
    isempty(joint_output_gains) || (check_record["joint_output_gains"]=sort!(joint_output_gains;by=g->g.scope))
    isempty(typed_control_gains) || (check_record["typed_control_gains"]=typed_control_gains)
    isempty(output_observation_gains) || (check_record["output_observation_gains"]=sort!(output_observation_gains;by=g->g.scope))
    isempty(effect_read_impacts) || (check_record["effect_read_impacts"]=effect_read_impacts)
    isempty(projection_learning) || (check_record["projected_learning"]=projection_learning)
    isnothing(window_construction_feedback) || (check_record["window_construction_feedback"]=window_construction_feedback)
    preserved=get(decision_record,"window_preservation",nothing)
    if !isnothing(preserved)
        check_record["window_preservation_feedback"]=preservation_outcome(preserved,control_answers_by_question,obs,resulting.observation)
        if haskey(check_record,"operator_judgment")
            check_record["preservation_comparison"]=preservation_comparison(preserved,
                check_record["window_preservation_feedback"])
        end
    end
    waiting=get(ticket,:window_history_wait,nothing)
    isnothing(waiting) || (check_record["window_history_wait"]=waiting)
    request=get(ticket,:window_history_request,nothing)
    if !isnothing(request)
        context=relation_context(resulting.observation)
        receipt=relation_receipt(resulting.observation,context)
        status=receipt==request["receipt"] ? "same_public_response" : "different_public_response"
        check_record["window_history_feedback"]=(;id=request["id"],window=request["window"],context,receipt,status)
    end
    if haskey(check_record,"operator_judgment") &&
            (!isnothing(window_construction_feedback) || !isnothing(request)) &&
            decision_record["response_operator"].version>=19
        construction_request=get(decision_record,"window_construction_request",nothing)
        check_record["window_comparisons"]=compare_window_requests(request,construction_request,check_record)
    end
    partitioned && (check_record["phase_partitions"]=partition_role_receipt(partitions))
    if haskey(decision_record,"capability")
        !frozen && get(decision_record,"scoped_use_version",0)==6 || error("Unexpected capability request")
        mark_cognitive_write!(:knowledge)
        check_record["capability"]=settle_portfolio!(knowledge,obs,resulting.observation,event,decision_record["capability"])
    end
    if get(decision_record,"scoped_use_version",0)>=2
        check_record["scoped_settlement"]=settle_scoped_uses!(knowledge,decision_record,contracts,
            claims,query_checks,event,confirmations.seen,service_result,control_answers_by_question,
            get(check_record,"control_components",());learn=!frozen,
            consumers=get(something(relation_feedback,(;)),:construction_uses,()),
            continuation=hasproperty(goal_pending,:link) ? goal_pending.link : nothing,
            followup=get(check_record,"control_followup",nothing),before=obs,after=resulting.observation,
            adjacent=adjacent_verdict,invention,capability=get(check_record,"capability",nothing),withdrawal=get(config.execution,"withdraw_scoped_use",nothing))
    end
    if haskey(decision_record,"generated_reads")
        frozen && error("Generated reader in frozen evaluation")
        check_record["generated_reads"]=settle_generated_reads!(knowledge.dependencies,obs,resulting.observation,
            event,decision_record["generated_reads"])
        if reviewing
            check_record["generated_objects"]=GeneratedObjects.settle!(knowledge.dependencies,obs,
                resulting.observation,event,decision_record["generated_reads"],decision_record["generated_objects"])
        end
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
    if observe_omissions
        check_record["unclaimed"]=close_observations!(knowledge,obs,resulting.observation,event,effects,
            observation_readings,decision_record,check_record)
        if get(decision_record,"unclaimed_version",0)>=5
            check_record["member_concepts"]=settle_members!(knowledge.dependencies,obs,resulting.observation,
                event,confirmations.seen,get(decision_record,"member_forecast",nothing);
                isolated=haskey(decision_record,"isolated_probe"),parts=last(before_regions.frames),
                revise=get(decision_record,"unclaimed_version",0)>=6,
                reuse=get(decision_record,"unclaimed_version",0)>=7)
            if get(decision_record,"exact_response_version",0)==1
                check_record["exact_response"]=settle_exact_response!(knowledge.dependencies,obs,resulting.observation,
                    event,confirmations.seen,get(decision_record,"exact_response",nothing);
                    isolated=haskey(decision_record,"isolated_probe"),parts=last(before_regions.frames))
            end
            if decision_record["unclaimed_version"]>=9
                check_record["role_frontiers"]=settle_frontiers!(knowledge.dependencies,obs,resulting.observation,
                    event,confirmations.seen,get(decision_record,"frontier_forecast",nothing);
                    isolated=haskey(decision_record,"isolated_probe"),parts=last(before_regions.frames),
                    next_parts=last(after_regions.frames))
            end
            mark_cognitive_write!(:knowledge)
            mark_cognitive_write!(:relations)
        end
    end
    if haskey(decision_record,"generated_methods")
        methods=decision_record["generated_methods"]
        !frozen && methods.command==action_key(event["action"]) && methods.before==event["before_ref"] &&
            methods.sequence==event["sequence"] || error("Mismatched revision receipt")
        check_record["generated_methods"]=settle_generated_methods!(knowledge,methods,last(obs.frames),
            last(resulting.observation.frames),event["event_id"],confirmation_group(confirmations.seen,event["event_id"]);
            boundary=boundary.history,frames=resulting.observation.frames,decision_record,
            capability=get(check_record,"capability",nothing),
            generated_reads=get(check_record,"generated_reads",nothing),
            generated_route=get(check_record,"generated_route",nothing))
    end
    reviewing && StepReview.settle!(state,ticket,check_record,entry,resulting,confirmations.seen)
    if haskey(decision_record,SEARCH_TICKET)
        check_record[SEARCH_TICKET]=settle_search!(knowledge,decision_record[SEARCH_TICKET],
            decision_record["generated_reads"],resulting.observation,event,check_record["generated_reads"].status,paid;
            groups=confirmations.seen)
    end
    if haskey(decision_record,"search_experiment_version")
        check_record["search_experiment_version"]=decision_record["search_experiment_version"]
    end
    if !isnothing(search_experiment)
        isnothing(reverse_experiment) || (check_record["reverse_experiment"]=reverse_experiment)
        check_record["search_experiment"]=ExperimentSearch.pay!(knowledge,state.generated_routes,
            decision_record["search_experiment"],entry,resulting,confirmations.seen,search_experiment;
            route=decision_record["generated_route"],generated)
        task=get(decision_record,"action_effect_task",nothing)
        if !isnothing(task) && hasproperty(task,:completion)
            check_record["action_effect_task"]=judge_completed_effect(task,decision_record["search_experiment"],
                check_record["search_experiment"],entry,resulting,after_regions.pattern,knowledge.dependencies.invalid;
                endpoint_view)
        end
    end
    execution_stage!("persist_check")
    if source_groups isa ReceiptSources
        source_groups.requests==length(query_checks) || error("Source coverage lost a claim")
        isnothing(paid) || recorded_source_charges!(source_groups,paid.row["source_independence"])
        check_record["source_independence"]=source_independence_record(source_groups)
    end
    if haskey(decision_record,"self_application")
        check_record["self_assessment"]=settle_self_forecast(decision_record["self_application"],check_record)
    end
    if !isnothing(search_experiment)
        check_record["factor_uses"]=FactorUses.settle!(knowledge,state.generated_routes,
            decision_record,check_record,entry,resulting,confirmations.seen,paid)
    end
    if !isnothing(paid) && haskey(check_record,"receipt_guard")
        check_record["receipt_guard"]=recorded_cost(check_record["receipt_guard"],paid.row["receipt_guard"])
    end
    check_path = store_path(store,"checks",id * ".json")
    stored=pack_effect_verdicts(query_checks,check_record["coverage"]["queries"])
    # A small verdict set may still revise a large numerical vocabulary.
    wire=pack_revision_terms(stored===query_checks ? check_record :
        merge(check_record,Dict("effect_query_checks"=>stored)),revision_syntax)
    check_digest=settle_payment(store,event,ticket,wire,paid,compact_fit)
    !isnothing(paid) && !isnothing(pricing) && accept_paid_prices!(confirmations.origin_prices,pricing.history)
    if !frozen && !isempty(revisions)
        recalculation = stitch_refutation_reads(revisions,claims,query_checks,sample.event_id)
        if !isempty(recalculation)
            atomic_json(store_path(store,"learning","stitch-counterexamples",sample.event_id * ".json"),
                (;event=sample.event_id,command=id,sequence=event["sequence"],decision=ticket.decision_sha256,
                    check=compact_fit ? check_digest : content_hash_file(check_path),reads=recalculation))
        end
    end
    fit = if compact_fit || !isempty(required_recovered_programs)
        results = intervention_fit(check_record,claims,decision_record["adopted_proofs"],
            arbitration.choice,arbitration.contracts,event;frozen,compact=compact_fit,transitions=relations.transitions,
            scientific_questions=keys(get(arbitration,:scientific_readers,Dict())),learning_changes)
        effect_trace=effect_read_trace(store,effect_reads)
        stored_check=compact_fit ? check_digest : write_blob(store,read(check_path))
        (;results...,effect_trace,check=stored_check,required_open,continuations,
            required_program,required_recovered_programs,open_limits=limits)
    end
    haskey(check_record,"operator_judgment") &&
        observe_operator!(state.operator_monitor,check_record["operator_judgment"];regulation_test)
    knowledge.receipt = after_regions
    attempts[action_key(item.action)] = get(attempts,action_key(item.action),0) + 1
    append_command_history!(history,entry,resulting)
    frozen || push!(pairs,(entry,resulting))
    entry = resulting
    count += 1
    policy_needs_review |= !isnothing(contact_feedback) || !isempty(site_transitions)
    if !frozen && hasproperty(state,:common_control)
        issued=get(get(decision_record,"adjacent_effect",(;)),:control,nothing)
        verdict=isnothing(adjacent_verdict) ? nothing : adjacent_verdict.control
        CommonControl.feedback!(state.common_control,issued,verdict)
    end
    return (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
        spatial_origin,consumed_depth,fit)
end

function save_intervention_work!(entry,state,work,commit)
    state.intervention_closure.unfinished[work.event]=work
    commit(entry,state,work)
end

function resume_intervention_semantics!(store,before,resulting,state,work;commit,limit=nothing,defer=false)
    # The confirmed ingestion root precedes this bounded writer. Every subsequent
    # mutation in source evaluation, fitting and settlement declares its owner.
    return Base.ScopedValues.with(INTERVENTION_WRITES=>Set([:intervention_closure])) do
        resume_intervention_writes!(store,before,resulting,state,work;commit,limit,defer)
    end
end

function resume_intervention_writes!(store,before,resulting,state,work;commit,limit,defer)
    event = resulting.event
    work.stage in (:source_semantics,:event_fit) &&
        work.event == event["event_id"] == state.knowledge.receipt.event &&
        work.before == before.event["event_id"] == event["before_ref"] &&
        work.response == event["response_blob"] ||
        error("Unfinished intervention does not match its confirmed receipt")
    pattern = state.knowledge.observations[work.event].pattern
    !isnothing(pattern) && pattern === state.knowledge.receipt.pattern ||
        error("The ingested observation and relation source differ")
    verify_construction_receipt!(state.knowledge,event)
    verify_action_object_source!(state.knowledge.dependencies,before,resulting,work.ticket)
    if work.stage==:source_semantics
        source=complete_intervention_stage!(store,before,resulting,state,work,commit)
        work = merge(work,(;stage=:event_fit,failure=nothing,source))
        save_intervention_work!(resulting,state,work,commit)
    elseif !isnothing(work.failure)
        work=merge(work,(;failure=nothing))
        save_intervention_work!(resulting,state,work,commit)
    end
    if defer && !isempty(work.required_endpoints) && !hasproperty(work,:endpoint_fit_memory)
        memory=isolated_endpoint_fits(state.relations.transitions,work.required_endpoints)
        binding=cognitive_click_binding(before.observation,event["action"])
        work=merge(work,(endpoint_fit_memory=memory,timeout_binding=binding))
        state.intervention_closure.unfinished[work.event]=work
    end
    advance()=save_intervention_work!(resulting,state,work,commit)
    optimize=required_endpoint_optimizer(work.event,limit)
    function remember(change)
        work=merge(work,change)
        state.intervention_closure.unfinished[work.event]=work
    end
    try
        optimize_open=required_endpoint_optimizer(work.event,limit;timing_scope="required_open_effect_optimization")
        optimize_program=required_endpoint_optimizer(work.event,limit;timing_scope="required_program_optimization")
        complete_intervention_stage!(store,before,resulting,state,work,commit;
            advance,optimize,optimize_open,optimize_program,remember)
    catch ex
        if ex isa RequiredCognitionTimeout
            failure=required_timeout_failure(ex)
            work=record_intervention_failure(work,failure)
            obs=resulting.observation
            action=event["action"]
            isolated=defer && ex.timing_scope=="required_endpoint_optimization" &&
                obs.state=="NOT_FINISHED" && (any(!=(action["id"]),obs.available_actions) ||
                    action["id"]==6 && 6 in obs.available_actions)
            if isolated && !hasproperty(work,:endpoint_fit_memory)
                memory=isolated_endpoint_fits(state.relations.transitions,work.required_endpoints)
                binding=cognitive_click_binding(before.observation,action)
                work=merge(work,(endpoint_fit_memory=memory,timeout_binding=binding))
            end
            save_intervention_work!(resulting,state,work,commit)
            isolated && return nothing
        elseif ex isa RequiredEndpointFitFailure
            work=record_endpoint_fit_failure(store,state,event,work,ex)
            save_intervention_work!(resulting,state,work,commit)
            defer && work.frozen && !isnothing(endpoint_failure_evidence(work)) && return nothing
        end
        rethrow()
    end
    Base.ScopedValues.with(GENERATOR_SETTLEMENT=>(work.frozen ? nothing : event["event_id"])) do
        work.frozen || close_member_command!(state,event)
        commit(resulting,state,nothing)
    end
    return nothing
end

function complete_intervention_stage!(store,before,resulting,state,work,commit;
        advance=()->nothing,optimize=run->run(),optimize_open=run->run(),optimize_program=run->run(),remember=_->nothing)
    try
        if work.stage==:source_semantics
            publish_receipt_regions!(state.knowledge,store,resulting,state.knowledge.receipt;previous=before)
            return record_minimum_pattern!(store,state,resulting.event,work)
        else
            adjudicate_intervention!(store,state,resulting.event,work;advance,optimize,optimize_open,optimize_program,remember)
        end
    catch ex
        ex isa Union{InterruptException,RequiredCognitionTimeout,RequiredEndpointFitFailure} && rethrow()
        current=get(state.intervention_closure.unfinished,work.event,work)
        failure = (;owner=String(current.stage),error=sprint(showerror,ex))
        save_intervention_work!(resulting,state,merge(current,(;failure)),commit)
        rethrow()
    end
end

"""Commit ingestion and the original ticket before evaluating source semantics."""
Base.@nospecializeinfer function settle_confirmed_intervention!(store,before,resulting,
        @nospecialize(state),@nospecialize(ticket),config,responses,backends;frozen,remaining,elapsed,commit,replay=false)
    event = resulting.event
    settled,fit = try
        verify_cognitive_decision(store,ticket)
        traces=!frozen && get(ticket.decision_record,"recursive_discovery_version",0)>=1 ?
            Dict{Symbol,NamedTuple}() : nothing
        result=Base.ScopedValues.with(INGESTION_JOIN_REUSE=>Ref{Any}(nothing),DISCOVERY_TRACES=>traces) do
            with_member_review(state,event,ticket.decision_record;frozen,replay) do
                ingest_confirmed_intervention!(store,before,resulting,state,ticket,config,responses,backends;
                    frozen,remaining,elapsed,replay)
            end
        end
        replay && !frozen && recover_member_review!(state,event,ticket.decision_record)
        fit = isnothing(result.fit) ?
            archived_intervention_fit(store,event,(;frozen);transitions=state.relations.transitions) : result.fit
        Base.structdiff(result,(;fit=nothing)),fit
    catch ex
        ex isa InterruptException || record_ingestion_failure!(store,event,ticket,ex)
        rethrow()
    end
    current = merge(state,Base.structdiff(settled,(;entry=nothing)))
    work = (;stage=:source_semantics,event=event["event_id"],before=event["before_ref"],
        response=event["response_blob"],ticket,frozen,required_endpoints=fit.required_endpoints,fit,failure=nothing)
    execution_stage!("source_checkpoint")
    save_intervention_work!(resulting,current,work,commit)
    execution_stage!("fit_and_commit")
    resume_intervention_semantics!(store,before,resulting,current,work;commit,
        limit=get(config.execution,"required_cognition_seconds",nothing),defer=remaining>0)
    return settled
end

Base.@nospecializeinfer function settle_cognitive_reset!(store,entry,reset_entry,
        @nospecialize(state),@nospecialize(ticket),config,responses;frozen)
    (;effect_comparisons,sequence_events,continuation,goal_pending,program_cursor,contact_pending,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,
        measurement,attempts,program_attempts,program_frontier,program_refutations,intervention_memory,visual,relations,
        exploration_frontier,knowledge) = state
    event,obs = reset_entry.event,entry.observation
    ticket.before == entry.event["event_id"] == event["before_ref"] && event["action"]["id"] == 0 ||
        error("Reset settlement lost its public predecessor")
    !frozen && hasproperty(state,:generated_routes) && GeneratedRoutes.clear!(state.generated_routes)
    interruption=frozen ? nothing : interrupt_scoped_goal!(knowledge,event,goal_pending)
    motion_interruption=frozen ? nothing : interrupt_motion!(knowledge,event)
    frozen || close_history_protocols_at_boundary!(responses,store,event)
    (;failed,retry) = ticket
    limits = mechanism_limits(config)
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    isnothing(effect_comparisons) || (effect_comparisons = EffectComparisons())
    register_evidence_obligation!(store,reset_entry;frozen)
    reset_regions = receipt_regions(reset_entry;previous=entry,previous_regions=knowledge.receipt)
    previous_entry = entry
    frozen || activate_trial_domain!(knowledge,reset_entry.observation,limits)
    entry = reset_entry
    sequence_enabled && push!(sequence_events,entry)
    continuation = nothing
    goal_pending = nothing
    program_cursor = nothing
    contact_pending = nothing
    pending_policy = nothing
    policy_counterexample = nothing
    relation_policy_cursor = nothing
    policy_experiment_after = nothing
    program_recoveries = recover_program_steps!(program_frontier,nothing,store,entry,reset_entry)
    empty!(relations.query_heads)
    policy_recoveries = recover_relation_policy_steps!(relations,store,entry,reset_entry)
    close_program_context!(program_frontier,program_refutations,event["event_id"])
    fresh_binding = failed || reset_entry.observation.levels_completed != obs.levels_completed
    reset_context = relation_context(reset_entry.observation)
    if fresh_binding
        if !isnothing(spatial)
            begin_visual_level!(visual,spatial)
            retain_motion = reset_entry.observation.state == "NOT_FINISHED" && reset_context == spatial_origin
            spatial = rebind_spatial(spatial,last(reset_entry.observation.frames),event["event_id"];retain_motion)
        end
        measurement = MeterContext()
        empty!(attempts)
        empty!(program_attempts)
        rebind_interventions!(intervention_memory)
    else
        isnothing(visual) || begin_visual_attempt!(visual)
        intervention_memory.prior_observation = nothing
    end
    spatial_origin = reset_context
    begin_relation_attempt!(relations,retry;observation=reset_entry.observation)
    isnothing(exploration_frontier) || (exploration_frontier.route = nothing)
    boundary=isnothing(interruption) ? (;) : (goal_interruption=interruption,)
    isnothing(motion_interruption) || (boundary=merge(boundary,(;motion_interruption)))
    atomic_json(store_path(store,"attempts",event["command_ref"] * ".json"),(;boundary...,
        event=event["event_id"],prior=event["before_ref"],attempt=relations.attempt,revision=relations.restart,
        previous_level=obs.levels_completed,level=reset_entry.observation.levels_completed,
        confirmed_step_recoveries=(;programs=program_recoveries,policies=policy_recoveries),
        full_reset=reset_entry.observation.full_reset,session=reset_entry.observation.guid,rebound=fresh_binding,
        spatial_role_rebound=fresh_binding && !isnothing(spatial) && !isempty(spatial.role),
        spatial_offset_hypotheses=fresh_binding && !isnothing(spatial) ? length(spatial.offsets) : 0))
    publish_receipt_regions!(knowledge,store,reset_entry,reset_regions;previous=previous_entry)
    # A reset consumes a public command number but never a membership
    # observation. End the provisional read window before the settled graph.
    reset_member_command!(state,event)
    history = [0]

    return (;entry,history,effect_comparisons,continuation,goal_pending,program_cursor,contact_pending,pending_policy,
        policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,measurement)
end

function restore_online_job(store,name)
    isnothing(name) && return nothing
    occursin(r"^job-[0-9]+\z",name) || error("Unknown cognitive job identifier")
    dir = store_path(store,"learning",name)
    owner = load_learning_input(store,joinpath(dir,"frozen-consumer.json"))
    input = joinpath(dir,"input")
    content_hash(read(joinpath(input,"manifest.json"))) == owner.manifest ||
        error("Pending job input differs from its cognitive owner")
    prepared = hasproperty(owner.input,:input) ? merge(owner.input,(;job=dir,input)) : merge(owner.input,(;job=dir))
    return (;owner.kind,job=dir,prepared)
end

function start_policy_synthesis(source,worker)
    task = Threads.@spawn policy_corpus(source.agenda,source.entries;published=source.known,solver=worker,snapshot=source.snapshot,
        confirmation_groups=get(source,:confirmation_groups,nothing))
    return (;task,source...)
end

function dispatch_measurement_key(tests)
    length(tests)==1 || return nothing
    test=only(tests)
    test.scope in (:bound,:replicated) || return nothing
    isempty(test.fragments) && return nothing
    all(test.fragments) do fragment
        !isnothing(fragment) && fragment.family==:measurement &&
            get(fragment,:token_support,nothing)===nothing &&
            get(fragment,:binding,nothing) isa MeterBinding && hasproperty(fragment,:instance) &&
            strict_integer(get(fragment,:basis,nothing)) && strict_integer(get(fragment,:value,nothing)) &&
            strict_integer(get(fragment,:expected,nothing))
    end || return nothing
    return (test.scope,Tuple((f.instance,meter_identity(f.binding),f.binding.calibrated_at,
        f.basis,f.value,f.expected) for f in test.fragments))
end

# Derive the obligations from the proposal before inspecting worker availability.
function dispatch_proof_duties(tests)
    role=any(t->t.scope in (:bound,:replicated),tests)
    resource=role && any(t->t.scope in (:bound,:replicated) &&
        any(f->!isnothing(f) && get(f,:family,nothing)===:measurement,t.fragments),tests)
    (;role,resource)
end

function dispatch_proofs(backends,obs,before_ref,factor_role_memo)
    proofs=IdDict{Any,Any}()
    measurements=Dict{Tuple,NamedTuple}()
    factor=get(backends,"factor_kernel",nothing)
    solver=get(backends,"solver_python",nothing)
    function check(proposal)
        get!(proofs,proposal) do
            # Several candidate commands may read the same calibrated meter on
            # this frozen frame. Only their mathematical proofs are shared.
            live=(isnothing(factor) || factor.available) && (isnothing(solver) || solver.available)
            key=live && (!isnothing(factor) || !isnothing(solver)) ? dispatch_measurement_key(proposal.tests) : nothing
            if !isnothing(key)
                cached=get(measurements,key,nothing)
                isnothing(cached) || return cached
            end
            duties=dispatch_proof_duties(proposal.tests)
            role=!duties.role || isnothing(factor) || !factor.available ? nothing :
                role_factor_proof!(factor,proposal,obs,before_ref;memo=factor_role_memo)
            resource=!duties.resource || isnothing(solver) || !solver.available ? nothing :
                resource_constraint_proof!(solver,proposal,before_ref)
            complete_role=!duties.role || (!isnothing(role) && compute_has_value(role))
            admitted=complete_role && (!duties.role || get(role.value,"entailed",false)===true) &&
                (!duties.resource || (!isnothing(resource) && resource.status==:proven))
            result=(;role,resource,admitted)
            if !isnothing(key) && complete_role &&
                    (isnothing(resource) || resource.status in (:proven,:refuted,:empty_premise))
                measurements[key]=result
            end
            return result
        end
    end
    return check
end

function interleaving_blocked(state,before,obs,remaining;rebound_preparation=false,rebound_refinement_version=0,
                              all_levels=true)
    # The isolated probe has no branch proof. Keep every live cursor for
    # revalidation by the ordinary arbiter after the outstanding fit.
    any(!isnothing,(state.goal_pending,state.contact_pending,state.continuation,state.program_cursor,
        state.pending_policy,state.relation_policy_cursor,state.confirmations.pending)) && return true
    !isnothing(state.exploration_frontier) && !isnothing(state.exploration_frontier.route) && return true
    !isnothing(state.relations.preparing) && return true
    !isnothing(state.relations.restart) && return true
    !isnothing(live_history_continuation(state.relations.transitions.dependencies,before)) && return true
    !isnothing(state.visual) && !isnothing(state.visual.continuation) && return true
    any(r->r.reason==:awaiting_next_input,values(state.service.pending)) && return true
    context=relation_context(obs)
    # Rechecking prerequisites of a grant needs the ordinary control reader.
    # Even a possibly stale grant in this scene must go through that reader.
    any(values(state.knowledge.dependencies.owners)) do entry
        r=entry.origin
        get(r,:kind,nothing)==:control_qualification && !isnothing(r.grant) &&
            isnothing(r.withdrawal) || return false
        get(r,:scene,context)==context && return true
        saved=get(r,:spatial_use,nothing)
        !isnothing(saved) && hasproperty(saved,:motion_experiment) && r.grant.event==before && return true
        return !isnothing(saved) && hasproperty(saved.definition.target,:meter_motion) &&
            saved.definition.context==control_input_context(saved.definition,obs)
    end && return true
    if remaining>1
        opportunities=NamedTuple[]
        effect_preparations!(opportunities,state.relations,obs;all_levels)
        isempty(opportunities) || return true
        if rebound_preparation
            omission=rebound_omission_experiment(state.relations,obs,(;),context)
            isnothing(rebound_effect_preparation(state.relations,obs,omission;rebound_refinement_version,all_levels)) || return true
        end
    end
    trial=get(state.knowledge.projections.abstraction_trials,before,nothing)
    return !isnothing(trial) && get(trial,"phase",nothing)=="preparation" && trial["status"]=="confirmed"
end

# Selectors describe the contract of this session. They are not evidence that a
# computation ran. In particular a deferred fit permits only a public probe.
include("DispatchInventory.jl")

const DISPATCH_SELECTORS=(
    "action_object_contract_version","action_object_stability_version","context_source_version",
    "numeric_relevance_version","numeric_role_demand_version","count_branch_demand_version",
    "count_guard_plan_version","count_partition_version","count_plan_version","count_pair_version","count_capability_version",
    "quotient_path_version","source_capability_version","origin_derivations_version","paid_check_version","count_expression_reads_version",
    "spatial_replication_version","control_object_proof_version","history_input_carrier_version",
    "history_projection_version","receipt_endpoint_reuse_version","dispatch_registration_version","dispatch_inventory_version","metered_motion_version",
    "goal_probability_version","motion_experiment_version","source_route_version","phase_route_version","join_pair_version","component_key_version","effect_transport_version","phase_branch_version","read_generation_version","read_factor_version","read_opportunity_version","information_route_version","policy_evidence_version","regulation_experiment_version")
const LEARNING_SELECTORS=("observation_service_version","exact_response_version","receipt_guard_version","motion_application_version","motion_priority_version","unclaimed_version","phase_partition_version","recursive_discovery_version","control_components_version",
    "coverage_predecessor_version","action_domain_coverage_version","family_audit_version")

function register_dispatch!(record,session,frozen;unfinished=nothing)
    get(session,"frozen",frozen)===frozen || error("Different dispatch mode")
    for (key,value) in (("unified_cognition_version",1),("temporal_input_version",TEMPORAL_INPUT_VERSION),
            ("prefix_history_version",PREFIX_HISTORY_VERSION),("endpoint_history_version",ENDPOINT_HISTORY_VERSION))
        get(session,key,value)===value || error("Unsupported dispatch contract: $key")
        record[key]=value
    end
    if get(session,"step_review_version",0)===1
        frozen && error("Frozen release cannot acquire step review rights")
        record["step_review_version"]=1
    end
    ExperimentSearch.session(session,frozen) && (record["search_experiment_version"]=1)
    for key in (DISPATCH_SELECTORS...,LEARNING_SELECTORS...)
        version=frozen && key in LEARNING_SELECTORS ? 0 : get(session,key,0)
        version isa Int && version>=0 || error("Invalid dispatch selector: $key")
        key=="action_object_contract_version" && version<5 && continue
        get(record,key,version)===version || error("Changed dispatch selector: $key")
        version>0 && (record[key]=version)
    end
    if !isnothing(unfinished)
        get(record,"dispatch_registration_version",0)===1 && !isempty(unfinished) ||
            error("Independent probe has no open work or dispatch contract")
        record["isolated_probe"]=(;version=1,before=record["before_ref"],unfinished=sort!(collect(keys(unfinished))),
            input="public_legal_actions_and_binding",reason="unfinished_endpoint_fit",unread=ISOLATED_READER_OUTPUTS)
        # Real empty obligation inventories are distinct from computed predictions.
        haskey(record,"family_audit_version") && (record["family_searches"]=String[])
        !frozen && get(session,"role_binding_version",0)>=4 && (record["role_readout_scopes"]=String[])
    end
    return record
end

function raw_cognitive_experiment(rec,entry,state,coordinates,ready_at;session_contract,frozen,click_evidence=false,grid_version=0,compatible_service_votes=false,
                                  action_object_contract_version=0,visual_preparation_version=0,
                                  action_object_stability_version=0,control_routing=false,rebound_preparation=false,rebound_refinement_version=0,
                                  all_levels=true)
    isempty(state.intervention_closure.unfinished) && return nothing
    obs=entry.observation
    remaining=remaining_public_actions(rec)
    interleaving_blocked(state,entry.event["event_id"],obs,remaining;rebound_preparation,rebound_refinement_version,
        all_levels) && return nothing
    obs.state=="NOT_FINISHED" && !isempty(obs.available_actions) || return nothing
    started=time_ns()
    view=public_action_candidates(obs,coordinates)
    function independent_action(a)
        binding=cognitive_click_binding(obs,a;groups=view.groups)
        return all(w->independent_of_endpoint_fit(w,a,binding),values(state.intervention_closure.unfinished))
    end
    independent=filter(independent_action,view.actions)
    isempty(independent) && return nothing
    phase_methods=get(session_contract,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION ?
        effect_menu(state.knowledge,entry,[(;action=a) for a in independent];frozen,experiment=false,
            release=get(session_contract,"effect_transport_version",0)===6,
            admitted_only=get(session_contract,"phase_branch_version",0) in (1,2),
            repair_probes=get(session_contract,"phase_branch_version",0)===2) : nothing
    action=argmin(a->(get(state.attempts,action_key(a),0),a==obs.action,action_key(a)),independent)
    item=(;action,chosen=nothing,reason="uncovered",forecasts=NamedTuple[],unvisited=true,experiment=nothing)
    offer=(;round=state.experiments.round,cursor=state.experiments.cursor,action,independent=true)
    ar=task_arbitration(item,nothing,nothing,nothing,offer;program=false,continuing_contact=false,conditional=false,
        object_probes=false,service=state.service,compatible_service_votes)
    before=entry.event["event_id"]
    contracts=freeze_question_contracts(ar,item,before,NamedTuple[],nothing)
    predicted_values=Dict("question-"*c.question=>c for c in contracts)
    prediction=(;before_ref=before,payload=Dict{String,Any}("model_version"=>"public-question","binding"=>[],
        "action"=>action,"guard_truth"=>"unknown","query_scope"=>sort!(collect(keys(predicted_values))),
        "predicted_values"=>predicted_values,"event_reads"=>[before],"enumeration_complete"=>false,
        "assumptions"=>["verify_public_parameter_in_isolated_cognitive_scope"]))
    id=command_id(rec.next_sequence)
    finished=time_ns()
    record=Dict{String,Any}("command_id"=>id,"before_ref"=>before,"action"=>action,"reason"=>ar.choice.reason,
        "decision_seconds"=>(finished-started)/1e9,"confirmed_to_decision_seconds"=>(finished-ready_at)/1e9,
        "timing_seconds"=>(observation=(finished-started)/1e9,),
        "task_arbitration"=>(;ar.choice,ar.baseline,ar.candidates,ar.round,ar.ready,ar.served,ar.blocked,
            ar.endpoint_blocked,ar.retired_controls,ar.service_index,remaining_actions=remaining),
        "question_contracts"=>contracts,"pending_before"=>sort!(collect(keys(state.service.pending))),
        "adopted_proofs"=>[],"grounding_read"=>(event=before,response_blob=entry.event["response_blob"]))
    record_effect_task!(record,session_contract,state.knowledge,entry,action;frozen)
    isnothing(phase_methods) || (record["effect_invention"]=bind_effect_menu(phase_methods.menu,action))
    register_dispatch!(record,session_contract,frozen;unfinished=state.intervention_closure.unfinished)
    seal_dispatch_inventory!(record,ar)
    if get(session_contract,"scoped_use_version",0)==SCOPED_USE_VERSION
        record["scoped_use_version"]=SCOPED_USE_VERSION
        get(session_contract,"quotient_path_version",0)===1 && (record["quotient_path_version"]=1)
        record["scoped_uses"]=freeze_scoped_uses((),contracts,(),())
        attach_scoped_history!(record,state.knowledge.dependencies)
        finalize_scoped_uses!(record,state.knowledge.dependencies)
    end
    if compatible_service_votes
        record["task_arbitration"]=merge(record["task_arbitration"],(;service_vote_version=1,ar.ranking_ready))
    end
    if click_evidence && 6 in obs.available_actions
        sites=click_binding_view(last(state.knowledge.receipt.frames),view.enclosure)
        record["click_binding_domain"]=frozen_click_domain(obs,sites,before,action,nothing;
            candidates=grid_version===1 ? ar.candidates : nothing)
    end
    if control_routing
        record["action_opportunities"]=freeze_action_opportunities(obs,before,action,ar,contracts,
            get(record,"click_binding_domain",nothing);groups=view.groups)
    end
    goal_recheck=public_goal_recheck(state.goal_pending,"interleaved_public_observation",ar.choice,before)
    isnothing(goal_recheck) || (record["public_goal_recheck"]=goal_recheck)
    cancelled=unsent_revisions(rec)
    isempty(cancelled) || (record["unsent_revisions"]=cancelled)
    record_member_decision!(record;tentative=true)
    if hasproperty(state,:step_followup)
        StepReview.bind!(record,state.knowledge.dependencies,obs,rec.next_sequence,true)
    end
    bind_self_forecast!(record,session_contract,rec.store,nothing,state,obs)
    bytes=JSON.json(Vector{UInt8},record)
    push!(bytes,0x0a)
    receipt=receipt_dispatch_inputs(record,content_hash(bytes),before,prediction,ar.choice)
    cognitive_independence=independent_action_scope(entry,state.intervention_closure,record,receipt,ar.choice,contracts)
    isnothing(cognitive_independence) && return nothing
    seal_member_decision!(record)
    atomic_write(store_path(rec.store,"decisions",id * ".json"),bytes)
    omitted=(;(name=>nothing for name in (:program_attempt,:relation_policy,:certified_repeat,
        :comparison,:intervention,:spatial_choice,:visual_ticket,:relation_proposal,:policy_gap,:projected,
        :projection_choice,:program_note,:program_forecast,:contact_domain,:plan,:policy_note,:goal_cursor,
        :policy_task,:conditional_response,:effect_history,:task))...)
    ticket=(;kind=:action,before,item=receipt_action_item(item),program_selected=false,omitted...,
        receipt.decision_record,receipt.decision_sha256,receipt.read_events,receipt.fit_format,experiment=ar.experiment_offer,
        confirmation=state.confirmations.pending,
        comparison_context=relation_context(obs),decision=(;view.groups,ranked=[(;action)]),
        arbitration=(;receipt.choice,ar.round,ar.ready,ar.served,ar.blocked,ar.endpoint_blocked,contracts),
        cognitive_independence,action_object_contract_version,action_object_stability_version,visual_preparation_version,all_levels,
        dispatch_scope=(;before,command=action_key(action),remaining,grants=()))
    rebound_preparation && (ticket=merge(ticket,(;rebound_preparation,rebound_refinement_version)))
    return (;ticket,prediction)
end

"""Dispatch the already recorded public decision and return its original confirmed receipt."""
function dispatch_recorded_action!(rec,before_ref,action;prediction=nothing,decision_sha256=nothing)
    rec.before_ref==before_ref || error("Dispatch predecessor differs from the selected action")
    id=command_id(rec.next_sequence)
    path=store_path(rec.store,"decisions",id*".json")
    bytes=read(path)
    recorded_digest=content_hash(bytes)
    isnothing(decision_sha256) || recorded_digest==decision_sha256 ||
        error("Frozen decision changed before dispatch")
    decision=parse_json(String(bytes))
    decision["command_id"]==id && decision["before_ref"]==before_ref && decision["action"]==action ||
        error("Recorded and selected public commands differ")
    check_decision_blobs(rec.store,decision)
    if !isnothing(prediction) && haskey(prediction.payload,"effect_claim_view")
        view=prediction.payload["effect_claim_view"]
        effect_claim_view_matches(view,effect_declarations_storage(decision),recorded_digest) ||
            error("Prediction effect claim view differs from its original sealed decision")
    end
    args=action["id"]==6 ? (x=action["x"],y=action["y"]) : (;)
    start=time_ns()
    execution_stage!("public_roundtrip")
    command=submit_action!(rec,action["id"];args...,prediction,decision_sha256=recorded_digest)
    execution_stage!("validate_receipt")
    elapsed=(time_ns()-start)/1e9
    resulting=if command["completion"]=="confirmed"
        event=read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
        event["before_ref"]==before_ref && event["action"]==action && event["command_ref"]==command["command_id"] ||
            error("Confirmed receipt differs from its original dispatch")
        (;event,observation=rec.observation)
    end
    return (;command,resulting,elapsed)
end

# The sealed arbitration is the sole contract owner in a compact ticket.
# Both restored and ordinary dispatch must use the same checked objects.
function check_dispatch_permissions(index,ticket,action,before;obs=nothing,known=(),withhold_priority=nothing,context=nothing,withdraw=false)
    arbitration=ticket.arbitration
    check_served_contracts(arbitration.served,arbitration.contracts,action,before)
    record=ticket.decision_record
    get(record,"scoped_use_version",0)>=2 && check_scoped_permission(index,record,arbitration.contracts;obs)
    get(record,"unclaimed_version",0)>=4 && check_role_permissions(index,arbitration.contracts)
    check_observation_services(index,record,arbitration.contracts,action,before)
    check_effect_permissions(index,record,action,before;context)
    check_motion_priority(index,record,withhold_priority)
    if haskey(record,"generated_methods")
        methods=record["generated_methods"]
        check_method_permission(index,methods,before,action_key(action))
        if !isnothing(obs) && !isnothing(context) && hasproperty(context,:knowledge)
            methods==freeze_generated_methods(context.knowledge,last(obs.frames),before,methods.command,
                methods.sequence;decision_record=record,version=methods.version) || error("Revision reads no longer authorized")
        end
    end
    check_member_permissions(index,record,action,before;obs,known)
    if haskey(record,"generated_reads") || haskey(record,"generated_read_version")
        get(record,"generated_read_version",0)===GeneratedReads.VERSION &&
            GeneratedReads.permissions(index,obs,before,action,record["generated_reads"]) ||
            error("Missing generated reader permission")
    end
    if haskey(record,"capability")
        plan=record["capability"]
        plan.reads==record["generated_reads"].reads && plan.command==action_key(action) && plan.before==before &&
            isdisjoint([plan.proof.sources;plan.reads],index.invalid) || error("Withdrawn portfolio")
        if !isnothing(obs) && !isnothing(context) && hasproperty(context,:knowledge)
            k=context.knowledge
            # Recheck the contiguous source range even on the live path.
            # Recovery starts from the sealed events with an empty projection.
            history=get(context,:discovery,nothing)
            isnothing(history) && (history=GeneratedReads.History())
            GeneratedReads.refresh!(history,k,obs,before)
            forecasts=generated_prediction_pair(history,before,action)
            expected=freeze_portfolio(k,last(obs.frames),before,action,plan.at,forecasts,GeneratedReads.source_ids(history))
            plan==expected || error("Portfolio changed before issue")
        end
    end
    if !isnothing(context) && hasproperty(context,:step_review)
        if context.step_review
            supplied=haskey(record,"capability") && !isnothing(obs) && hasproperty(context,:knowledge)
            StepReview.authorize(index,ticket,obs,before,action,context.sequence,supplied ? history : nothing)
            if hasproperty(context,:knowledge)
                verify_search(context.knowledge,obs,record,context.sequence)
            end
            if hasproperty(context,:state)
                ReverseExperiments.check_owner(context.state,record,before,action_key(action),ticket.arbitration;
                    invalid=index.invalid)
            end
            if haskey(record,"search_experiment")
                supplied || error("Experimental vote has no source history")
                ExperimentSearch.authorize(context.knowledge,context.state.generated_routes,history,
                    context.state.confirmations.seen,ticket,obs,before,action)
                authorize_effect_completion(record,context,action)
                FactorUses.authorize(context.knowledge,context.state.generated_routes,record,context.entry;prefix=history)
            end
        else
            StepReview.require_keys(record,("step_review_version","step_review","generated_objects",
                "search_experiment_version","search_experiment","factor_uses"),false)
        end
    end
    check_exact_permissions(index,obs,before,action,record)
    check_operational_permissions(index,obs,before,action,record,arbitration;context,withdraw)
end

include("ActionAuthority.jl")
include("UnsentDecisions.jl")

function authorize_and_issue!(rec,entry,state,ticket,prediction,config;discovery=nothing)
    action=ticket.item.action
    check_member_dispatch!(state,ticket.decision_record,rec.next_sequence,entry.event["event_id"])
    if hasproperty(ticket,:dispatch_scope)
        gate=ticket.dispatch_scope
        gate.before==rec.before_ref==entry.event["event_id"] && gate.command==action_key(action) &&
            gate.remaining==remaining_public_actions(rec) && action["id"] in rec.observation.available_actions ||
            error("Frozen action opportunity no longer matches its public prefix")
        if isnothing(NATIVE_PERMISSION[])
            for (scope,grant) in gate.grants
                live=active_control_grant(state.knowledge.dependencies,scope)
                if isnothing(live) || live.id!=grant
                    change=(;reason=:grant,scope,previous=grant,current=isnothing(live) ? nothing : live.id)
                    return archive_unissued!(rec,entry,ticket,change)
                end
            end
        end
    end
    if !isnothing(get(ticket,:cognitive_independence,nothing))
        ticket.cognitive_independence.unfinished==sort!(collect(keys(state.intervention_closure.unfinished))) ||
            error("Open work changed between independent probe and dispatch")
        Base.invokelatest(interleaving_blocked,state,entry.event["event_id"],entry.observation,remaining_public_actions(rec);
            all_levels=get(ticket,:all_levels,false),
            rebound_preparation=get(ticket,:rebound_preparation,false),
            rebound_refinement_version=get(ticket,:rebound_refinement_version,0)) &&
            error("An isolated action would interrupt a continuation")
    end
    change=check_dispatch_permissions(state.knowledge.dependencies,ticket,action,entry.event["event_id"];withdraw=true,
        context=(;state,state.knowledge,entry,discovery,step_review=hasproperty(state,:step_followup),sequence=rec.next_sequence),
        obs=entry.observation,known=keys(state.knowledge.role_language),
        withhold_priority=get(config.execution,"withhold_motion_priority_sequence",nothing))
    isnothing(change) || return archive_unissued!(rec,entry,ticket,change)
    offer=get(ticket.decision_record,"goal_offer",nothing)
    if !isnothing(offer) && !isnothing(offer.offer) && get(ticket.decision_record,"scoped_use_version",0)>=3
        offer.link.event==rec.before_ref && isnothing(blocked_goal_reason(state.knowledge.dependencies,rec.before_ref)) ||
            error("Goal permission changed before dispatch")
    end
    execution_stage!("verify_ticket")
    dispatch_recorded_action!(rec,entry.event["event_id"],action;prediction,decision_sha256=ticket.decision_sha256)
end

function dispatch_cognitive_action!(rec,entry,state,ticket,prediction,config,responses,backends;
                                    frozen::Bool,commit,discovery=nothing)
    issued=dispatch_claimed_action!(rec,entry,state,ticket,prediction,config;discovery)
    hasproperty(issued,:withdrawal) && return issued
    (;command,resulting,elapsed)=issued
    if isnothing(resulting)
        persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(state.confirmations,
            command["completion"];command=command["command_id"],status=:blocked))
        return nothing
    end
    # A receipt is required before ingestion. Avoid compiling its transitive
    # fitting and repair methods on the pre-dispatch path of every ticket type.
    execution_stage!("ingest")
    return Base.invokelatest(settle_confirmed_intervention!,rec.store,entry,resulting,state,ticket,config,responses,backends;
        frozen=frozen::Bool,remaining=remaining_public_actions(rec),elapsed,commit)
end

# Replay must use the same relevance filters, proofs, demand settings and
# output validation as online ingestion. Caches always belong to this
# invocation. Offline replay never inherits a live transport recorder.
function with_session_learning(f,session_contract,frozen;capture=nothing)
    revalidate_output_head=get(session_contract,"typed_output_revalidation_version",0)>=2
    relevance=get(session_contract,"numeric_relevance_version",0)
    relevance===0 || relevance===1 || error("Unsupported numeric relevance version")
    demand=get(session_contract,"numeric_role_demand_version",0)
    branch_demand=get(session_contract,"count_branch_demand_version",0)
    demand===0 || (demand===1 && relevance===1) || error("Unsupported role demand version")
    branch_demand===0 || (branch_demand===1 && relevance===1 && get(session_contract,"meter_activation_version",0)===3) ||
        error("Unsupported count branch demand version")
    guard_plan=get(session_contract,"count_guard_plan_version",0)
    partition_version=get(session_contract,"count_partition_version",0)
    partition_version===0 || (partition_version===1 && guard_plan===1) || error("Unsupported count partition protocol")
    guard_plan===0 || (guard_plan===1 && branch_demand===1) || error("Unsupported guard planning protocol")
    source_version=get(session_contract,"source_capability_version",0)
    source_version===0 || (source_version===1 && get(session_contract,"confirmation_source_version",0)===CONFIRMATION_SOURCE_VERSION) ||
        error("Source capability requires a strict confirmation ledger")
    paid_version=get(session_contract,"paid_check_version",0)
    paid_version===0 || paid_version===PAID_CHECK_VERSION && source_version===1 || error("Invalid paid check protocol")
    derivations=get(session_contract,"origin_derivations_version",0)
    derivations===0 || (derivations===1 || (derivations===2 || derivations===ORIGIN_FORECAST_VERSION) && !frozen) && source_version===1 || error("Missing confirmation reader")
    count_version=get(session_contract,"count_expression_reads_version",0)
    relevance==1 && count_version!=1 && error("Numeric relevance requires per-expression evidence")
    count_version===0 || count_version===1 || error("Unsupported count expression read version")
    numeric_guard_version=get(session_contract,"numeric_guard_cover_version",0)
    numeric_guard_version===0 || numeric_guard_version===1 || error("Unsupported numerical guard cover version")
    count_version==1 && numeric_guard_version!=1 && error("Count sources require frozen numerical guards")
    guard_attribution_version=get(session_contract,"guard_attribution_version",0)
    guard_attribution_version===0 || guard_attribution_version===1 || error("Unknown guard attribution contract")
    direction_version=get(session_contract,"guard_direction_version",0)
    direction_version===0 || direction_version===1 || error("Unknown guard direction protocol")
    repair_cover_version=get(session_contract,"guard_repair_cover_version",0)
    repair_cover_version===0 || repair_cover_version===1 || error("Unsupported guard repair cover version")
    joint_count_reads_version=get(session_contract,"joint_count_reads_version",0)
    joint_count_reads_version===0 || (joint_count_reads_version===1 &&
        get(session_contract,"count_dependency_version",0)===2) || error("Unsupported joint count protocol")
    plan_version=get(session_contract,"count_plan_version",0)
    plan_version===0 || (plan_version===1 && partition_version===1) || error("Unsupported count plan protocol")
    pair_version=get(session_contract,"count_pair_version",0)
    pair_version===0 || (pair_version===COUNT_PAIR_VERSION && plan_version===1) ||
        error("Unsupported count comparison protocol")
    capability_version=get(session_contract,"count_capability_version",0)
    capability_version===0 || (capability_version===1 && pair_version===COUNT_PAIR_VERSION) ||
        error("Unsupported count producer protocol")
    definition_memo=EffectDefinitionMemo(;plan_version,compare_definitions=pair_version===COUNT_PAIR_VERSION)
    role_memo=!frozen && get(session_contract,"recursive_discovery_version",0)>=6 ? RoleCoverMemory() : nothing
    search=search_protocol(session_contract,frozen)
    return Base.ScopedValues.with(f,SEARCH_MODE=>search.mode,SEARCH_HISTORY=>search.history,SEARCH_BUILD=>search.build,
                                  OPERATION_RECEIPTS=>capture,REVALIDATE_TYPED_OUTPUT_HEAD=>revalidate_output_head,
                                  JOIN_PAIR_PROTOCOL=>join_pair_protocol(session_contract),
                                  COMPONENT_KEY_PROOFS=>component_key_protocol(session_contract,frozen),
                                  NUMERIC_GUARD_COVER=>(numeric_guard_version==1),
                                  COUNT_EXPRESSION_READS=>(count_version==1),
                                  COUNT_SINGLETON_SOURCES=>(source_version==1),
                                  NUMERIC_RELEVANCE=>(relevance==1),
                                  NUMERIC_ROLE_DEMAND=>(demand==1),
                                  NUMERIC_TRIAL_PROJECTIONS=>(demand==1 ? IdDict{Any,Any}() : nothing),
                                  COUNT_BRANCH_DEMAND=>(branch_demand==1),
                                  COUNT_GUARD_PLAN=>(guard_plan==1),
                                  COUNT_PARTITION=>(partition_version==1),
                                  GUARD_REPAIR_COVER=>(repair_cover_version==1),
                                  GUARD_ATTRIBUTION=>(guard_attribution_version==1),
                                  GUARD_DIRECTIONS=>(direction_version==1),
                                  GUARD_PHASE_RECOVERY=>(!frozen && get(session_contract,"common_action_version",0)==COMMON_ACTION_VERSION),
                                  JOINT_COUNT_READS_VERSION=>joint_count_reads_version,
                                  ROLE_COVER_MEMORY=>role_memo,
                                  EFFECT_DEFINITION_MEMO=>definition_memo)
end

function run_online!(rec, entry, config, repo_root; knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    record_startup_point!()
    capture = OperationReceipts(rec,ReentrantLock(),Dict(),Set())
    session_path=store_path(rec.store,"learning","session.json")
    session_contract=isfile(session_path) ? read_json(session_path) : Dict{String,Any}()
    return with_session_learning(session_contract,frozen;capture) do
        with_library_writer(rec.store) do
            with_member_router(session_contract,frozen,restored) do
                NativeActionCategory.with_backend(get(session_contract,"native_action_category",nothing);frozen) do
                    V22Transfer.with_prior(config,session_contract,frozen) do
                        with_live_authority(rec,frozen) do
                            run_online_recorded!(rec,entry,config,repo_root;session_contract,knowledge,frozen,visual_state,backends,restored)
                        end
                    end
                end
            end
        end
    end
end

"""Verify a checkpointed pre-action cell against its sealed decision and raw suffix."""
function recovered_sequence_history(store,sources,index,cell)
    event=sources[index].event
    # recover_run checked this dispatch against the command before recovery.
    # An undeclared or unreadable history can be absent. A declared and
    # qualified read cannot disappear even if its checkpoint value is null.
    seal=get(event,"dispatch",nothing)
    isnothing(seal) && isnothing(cell) && return nothing
    !isnothing(seal) || error("No sealed decision for sequence history")
    raw=read(store_path(store,"decisions",event["command_ref"]*".json"))
    content_hash(raw)==seal["decision_sha256"] || error("Sequence history decision changed")
    text=String(raw)
    # The public writer uses literal field names. Avoid materializing all
    # unrelated decision branches when no history was declared.
    isnothing(cell) && !occursin("\"state_definition\"",text) && return nothing
    declared=get(parse_json(text),"state_definition",nothing)
    if isnothing(cell)
        isnothing(declared) || get(declared,"qualification",nothing)=="unknown_update" ||
            error("Sequence checkpoint dropped a declared history")
        return nothing
    end
    index>1 && event["action"]["id"]!=0 && cell.qualification==:observed_public_prefix &&
        cell.at==event["before_ref"]==sources[index-1].event["event_id"] ||
        error("Sequence history lost its original public predecessor")
    scope=cell.scope
    scope isa RelationHistoryScope && scope.width>0 || error("Invalid sequence history scope")
    context=relation_context(sources[index-1].observation)
    definition=content_hash(JSON.json(("public_pre_action_suffix",context,scope.width,scope.receipts)))
    reads=String[]
    values=Tuple[]
    for position in index-1:-1:max(2,index-scope.width)
        entry=sources[position]
        obs=entry.observation
        receipt_query_boundary(sources[position-1].observation,obs).history==:continuous || break
        action=action_key(obs.action)
        push!(reads,entry.event["event_id"])
        push!(values,scope.receipts ? (action,relation_receipt(obs,relation_context(obs))) : action)
    end
    expected=(;definition,value=Tuple(reverse!(values)),reads=reverse!(reads),scope,
        at=event["before_ref"],qualification=:observed_public_prefix)
    isequal(expected,cell) || error("Sequence history differs from its confirmed command suffix")
    canonical_bytes(declared)==canonical_bytes(parse_json(JSON.json(expected))) ||
        error("Sequence history changed its pre-dispatch declaration")
    return expected
end

function recovered_sequence_records(store,sources,restored;enabled)
    rows=Dict{String,NamedTuple}(s.event["event_id"]=>s for s in sources)
    (isnothing(restored) || !enabled) && return rows
    saved=restored.state.sequence_events
    length(saved)==length(sources)==length(rows) && !isempty(saved) &&
        restored.report.watermark==last(sources).event["event_id"] ||
        error("Sequence checkpoint lost its confirmed source prefix")
    for (i,(entry,source)) in enumerate(zip(saved,sources))
        entry.event==source.event && all(k->isequal(getfield(entry.observation,k),getfield(source.observation,k)),
            fieldnames(PublicObservation)) || error("Sequence checkpoint substituted a public receipt")
        ref=source.event["event_id"]
        if source.observation.action["id"]==0
            isnothing(get(entry,:pre_history,nothing)) || error("Reset acquired sequence history")
            continue
        end
        hasproperty(entry,:pre_history) || error("Checkpoint omitted sequence pre-action inputs")
        cell=recovered_sequence_history(store,sources,i,entry.pre_history)
        rows[ref]=merge(source,(pre_history=cell,))
    end
    return rows
end

function recover_learning!(store, config, repo_root)
    config.learning === nothing && error("The run does not have a learning policy")
    session = read_json(store_path(store,"learning","session.json"))
    sources = recover_run(store)
    restored = recover_cognitive_watermarks!(store,sources,config;frozen=session["frozen"])
    recover_effect_confirmations!(store,sources)
    prior = prior_trials(config)
    if isnothing(restored)
        knowledge = OnlineKnowledge()
        initialize_trial_evidence!(knowledge,prior)
        replay_effects!(knowledge.observations,[sources])
        pairs = copy(prior.pairs)
        previous = nothing
        history = Int[]
        view = nothing
        limits = mechanism_limits(config)
        for item in sources
            register_evidence_obligation!(store,item; frozen=session["frozen"])
            action = item.observation.action
            current_view = if action["id"] == 0 && isnothing(item.event["before_ref"])
                receipt_regions(item)
            else
                receipt_regions(item;previous,previous_regions=view)
            end
            if action["id"] == 0
                empty!(history)
            elseif !session["frozen"]
                !isnothing(previous) && item.event["before_ref"] == previous.event["event_id"] ||
                    error("Recovered action lacks its observed preconditions")
                push!(pairs,(previous,item))
                from,to = trial_domain(previous.observation),trial_domain(item.observation)
                trial = PublicTrial(motion_example(previous,item;history,previous_regions=view),action,
                    knowledge.observations[item.event["event_id"]])
                destination = from == to ? knowledge.trials :
                    get!(Vector{PublicTrial},knowledge.trial_archive,(:transition,from,to))
                push!(destination,trial)
            end
            activate_trial_domain!(knowledge,item.observation,limits)
            view = current_view
            append_command_history!(history,previous,item)
            previous = item
        end
    else
        knowledge = restored.state.knowledge
        pairs = copy(prior.pairs)
        append!(pairs,[(a,b) for (a,b) in zip(sources,Iterators.drop(sources,1)) if b.observation.action["id"] != 0])
    end
    jobs = learning_jobs(store)
    knowledge.learning_jobs = isempty(jobs) ? 0 : parse(Int,split(basename(last(jobs)),'-')[2])
    records = recovered_sequence_records(store,sources,restored;
        enabled=!session["frozen"] && get(config.learning,"sequences",false))
    for (before,after) in prior.pairs
        records[before.event["event_id"]] = before
        records[after.event["event_id"]] = after
    end
    cutoff = isempty(sources) ? nothing : last(sources).event["event_id"]
    if session["frozen"] && isfile(store_path(store,"learning","evaluation-boundary.json"))
        recover_program_jobs!(knowledge,config,store,repo_root,records,cutoff;published_only=true)
        return (;pending=summarize_learning!(store),programs=pending_program_jobs(store),
            cognition=isnothing(restored) ? nothing : restored.report)
    end
    isnothing(restored) && replay_projection_feedback!(knowledge.projections,store_path(store),sources,
        knowledge.observations,mechanism_limits(config).history_lengths)
    persist_projection_scopes!(store,knowledge.projections)
    by_event = Dict(pair[2].event["event_id"]=>pair for pair in pairs)
    attempted = Set{String}()
    for job in jobs
        batch_path = joinpath(job,"batch.json")
        isfile(batch_path) && isnothing(visible_assessment(job)) || continue
        batch = read_json(batch_path)
        input = joinpath(job,"input")
        if isdir(input) && !isfile(joinpath(input,"manifest.json"))
            learning_assessment!(job,batch,"input_interrupted")
            continue
        end
        ids = [row[2] for row in batch["inputs"]]
        online_learn!(knowledge,config,store,[by_event[id] for id in ids],repo_root; existing_job=job)
        union!(attempted,ids)
    end
    dispositions = learning_dispositions(store)
    outstanding = [pair for pair in pairs if let ref = pair[2].event["event_id"]
        ref ∉ attempted && !get(get(dispositions,ref,Dict()),"complete",false)
    end]
    for group in Iterators.partition(outstanding,config.learning["batch_confirmed_events"])
        online_learn!(knowledge,config,store,group,repo_root)
    end
    recover_program_jobs!(knowledge,config,store,repo_root,records,cutoff)
    deferred = store_path(store,"learning","deferred-tail.json")
    if isfile(deferred) && !session["frozen"]
        saved = read_json(deferred)
        saved["event"] == cutoff || error("Deferred learning cutoff differs from raw receipts")
        for work in get(saved,"jobs",[])
            name = work["job"]
            occursin(r"^job-[0-9]{6,}$",name) || error("Invalid deferred job identity")
            job = store_path(store,"learning",name)
            manifest = joinpath(job,"input","manifest.json")
            content_hash(read(manifest)) == work["manifest"] || error("Deferred search manifest changed")
            input = joinpath(job,"frozen-consumer.json")
            isfile(input) && isnothing(visible_assessment(job)) || continue
            frozen = load_learning_input(store,input)
            prepared = merge(frozen.input,(;job))
            prepared.snapshot == work["source"] || error("Deferred consumer changed evidence")
            status = wait_worker(job,store_path(store))
            if frozen.kind == :relation
                collect_relation_learning!(knowledge,store,prepared,status)
            elseif frozen.kind == :policy
                collect_policy_learning!(knowledge,store,prepared,status;available_after=cutoff,
                    live_agenda=isnothing(restored) ? nothing : restored.state.relations)
            else
                error("Unknown deferred consumer type")
            end
        end
        policy = store_path(store,"learning","deferred-policy-input.json")
        if get(saved,"pending_policy",false) && isfile(policy)
            input = load_learning_input(store,policy)
            required=get(session,"policy_evidence_version",0)==1
            seen=required ? recorded_policy_groups(store,input.entries) : nothing
            check_policy_sources(input,seen,required;prefix=sources)
            prepared = prepare_policy_learning!(knowledge,config,store,repo_root,input.agenda;
                entries=input.entries,completed=input.submitted,live_agenda=isnothing(restored) ? input.agenda : restored.state.relations,
                snapshot=get(input,:snapshot,"trajectory"),confirmation_groups=get(input,:confirmation_groups,nothing))
            if !isnothing(prepared)
                status = wait_worker(prepared.job,store_path(store))
                collect_policy_learning!(knowledge,store,prepared,status;available_after=cutoff,
                    live_agenda=isnothing(restored) ? input.agenda : restored.state.relations)
            end
            saved["pending_policy"] = false
        end
        refs = saved["sequence_sources"]
        if !isempty(refs)
            allunique(refs) && last(refs) == cutoff || error("Deferred sequence scope differs from raw receipts")
            events = [records[ref] for ref in refs]
            issorted([item.event["sequence"] for item in events]) ||
                error("Deferred sequence events are out of order")
            corpus = compile_sequence_corpus([events];observations=knowledge.observations,close_revisits=true)
            persist_sequence_corpus([events],store_path(store,"learning","sequence-corpus.json");corpus)
            submitted = Set{String}(keys(program_jobs_by_snapshot(store)))
            learned = Set{String}()
            while true
                tail = next_program_corpus(corpus,events,knowledge.observations,submitted,learned)
                (isnothing(tail) || isempty(tail.programs)) && break
                key = program_corpus_key(tail)
                key in submitted && break
                push!(submitted,key)
                result = train_program_corpus!(knowledge,config,store,repo_root,tail;available_after=cutoff)
                if !isnothing(result) && haskey(result,"cohort") && result["search_complete"] && !isempty(get(result,"programs",[]))
                    push!(learned,result["cohort"])
                end
            end
            cohorts = program_cohort_ledger(store,corpus)
            atomic_json(store_path(store,"learning","program-cohorts.json"),cohorts)
            saved["unsubmitted_cohorts"] = cohorts["unsubmitted"]
            saved["pending_cohort_discovery"] = false
        end
        saved["pending_events"] = summarize_learning!(store)
        saved["jobs"] = pending_learning_work(store)
        saved["status"] = isempty(saved["pending_events"]) && isempty(saved["jobs"]) &&
            isempty(pending_program_jobs(store)) && get(saved,"unsubmitted_cohorts",0)==0 ? "settled" : "deferred"
        atomic_json(deferred,saved)
    end
    if !isnothing(restored)
        checkpoint_cognition!(store,last(sources).event,(;run=(;state=restored.state,jobs=restored.jobs,ticket=restored.ticket,
            restored.track_source_prefix)),
            restored.build;response_refs=restored.response_refs,epoch=restored.epoch)
    end
    return (;pending=summarize_learning!(store),programs=pending_program_jobs(store),
            cognition=isnothing(restored) ? nothing : restored.report)
end
