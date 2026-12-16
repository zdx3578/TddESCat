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
    keys_read = ("command_id", "before_ref", "action", "definition_refs", "circuit_prediction",
                 "history_prediction", "context_coverage", "click_binding_domain", "public_relation_task", "adopted_proofs",
                 "control_experiment_sources", "effect_choice_rechecks", "effect_control_alternatives",
                 "effect_control_primary", "window_preservation", "window_construction_request", "visual_preparation", "construction_use_lineage",
                 "action_domain_coverage_version", "abstract_query_obligations", "receipt_endpoint_reuse_version",
                 "action_object_contract_version", "action_object_stability_version",
                 "history_input_carrier_version", "history_projection_version", "recursive_discovery_version", "discovery_obligations", "discovery_offers")
    compact = content isa AbstractString
    chosen=(;choice.action,choice.source,choice.question,choice.control)
    hasproperty(choice,:receipt_goal) && (chosen=merge(chosen,(;choice.receipt_goal)))
    arbitration_record=get(record,"task_arbitration",(;))
    review=response_field(arbitration_record,:window_history_review,nothing)
    window_history_request=isnothing(review) ? nothing : response_field(review,:request)
    window_history_wait=response_field(arbitration_record,:window_history_wait,nothing)
    return (;decision_record=Dict(k=>record[k] for k in keys_read if haskey(record,k)),
            decision_sha256=compact ? String(content) : content_hash(content),fit_format=compact ? 2 : 1,
            read_events=isnothing(prediction) ? [before] : prediction.payload["event_reads"],
            choice=chosen,window_history_request,window_history_wait)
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
    for q in claims
        if q.reads ∉ blocks
            push!(blocks,q.reads)
            for ref in q.reads
                ref in seen && continue
                push!(plan_reads,ref)
                push!(seen,ref)
            end
        end
        channel=q.channel
        if startswith(channel,"count-") || startswith(channel,"count:") || channel=="count"
            count_queries+=1
            expression=get(q,:expression,nothing)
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

"""The original decision carries the full declaration. Retain the fields read by receipt settlement."""
function receipt_action_item(item;contracts=())
    fields = (:state_history,:projected_choices,:program_choice,:program_ports,:program_probe,
              :program_application,:program_interface,:program_command,:program_numeric_probe)
    kept = (;(name=>getproperty(item,name) for name in fields if hasproperty(item,name))...)
    operands = IdDict{Any,String}()
    claim_groups = map(item.forecasts) do group
        map(group.claims) do q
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
    end
    # Snapshot the retained data once for the whole dispatch. One copy preserves
    # sharing between claims and detaches their evidence from live bindings.
    forecasts = map(item.forecasts,deepcopy(claim_groups)) do group,claims
        (;group.choice,group.qualification,claims=freeze_receipt_claims(claims))
    end
    observations=[o for o in get(item,:output_observations,())
        if any(c->get(c,:output_observation,nothing)==o.probe,contracts)]
    compact=(;item.action,item.chosen,item.reason,kept...,forecasts)
    return isempty(observations) ? compact : merge(compact,(output_observations=observations,))
end

"""Record the confirmed intervention and score the original frozen decision once."""
Base.@nospecializeinfer function ingest_confirmed_intervention!(store,before,resulting,
                                        @nospecialize(state),@nospecialize(ticket),config,responses,backends;
                                        frozen,remaining,elapsed)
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
    endpoint_view = receipt_endpoint_view(after_regions.pattern;
        track_readers=relation_tasks && get(decision_record,"receipt_endpoint_reuse_version",0)==1)
    click_domain=get(decision_record,"click_binding_domain",nothing)
    click_trace=isnothing(click_domain) || item.action["id"]!=6 ? nothing :
        settle_click_binding(click_domain,entry,resulting,boundary;before_regions,after_regions)
    if !frozen && resulting.observation.action["id"]==6
        roles=clicked_partition_roles(entry.observation,resulting.observation,after_regions,entry.event["event_id"])
        admit_partition_roles!(knowledge,roles,store_path(store,"publication"))
    end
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
        learn=!frozen,ordinal=count+1)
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
                    evidence = motion_evidence(spatial,origin,item.action["id"],sample.before,last(history);current=true)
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
    query_checks = settle_effect_queries!(knowledge,item.forecasts,sample.after,effects,after_groups;track_joint,
        learn=!frozen,boundary,before_frame=sample.before,original_program_outputs,sequence=event["sequence"],joint_output_gains,
        dependency_updates=effect_updates,learning_changes,confirmation_groups=confirmations.seen,typed_control_gains,
        residual_omission_queries,remember_residual_omissions=get(ticket,:residual_omission_experiments,false),
        joint_control_receipt=get(ticket,:joint_control_receipt,false),joint_goal_plans=get(ticket,:joint_goal_plans,false))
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
    relation_feedback = if relation_tasks
        context_contract = findfirst(c->hasproperty(c,:public_query) && c.public_query.kind==:changed_context_response,
            arbitration.contracts)
        context_obligation = isnothing(context_contract) ? nothing : last(arbitration.contracts[context_contract].subject)
        observation = observe_relations!(relations,entry,resulting,effects,contact_feedback,site_transitions,
            relation_proposal;groups=decision.groups,after_groups,after_regions,context_obligation,scientific,
            confirmation_group=isnothing(confirmation_feedback) ? nothing : confirmation_feedback.origin,
            role_binding_contracts=[c for c in arbitration.contracts if hasproperty(c,:role_binding_probe)],learning_changes,
            click_trace,endpoint_view)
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
        expanded = expand_transition_frontier!(relations.transitions,synthesis_work;paused)
        historical=NamedTuple[]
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
    policy_conflicts = relation_tasks && !frozen ? invalidate_policy_reads!(knowledge,relations) : NamedTuple[]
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
        request_history_model!(responses,worker,relations,event["event_id"],batch;
            priority=!isnothing(refinement) || closed_test || history_conflict)
        request_response_model!(responses,worker,relations,event["event_id"],batch;
            policy=get(config.learning,"circuit_policy",nothing),store)
    end
    policy_experiment_after = nothing
    relation_policy_feedback = if !isnothing(relation_policy)
        feedback = confirm_relation_policy!(relation_policy,relations,relation_feedback,resulting;dispatch=confirmed_step)
        relation_policy_cursor = feedback.cursor
        policy_experiment_after = feedback.experiment_after
        (;event=sample.event_id,feedback.result,feedback.branches,feedback.experiment_after,
            feedback.claim_scope,feedback.preparation,definition=relation_policy.cursor.policy.definition)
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
    settle_public_goal!(policy_note,item.action,obs,resulting.observation,sample.event_id;
        state_history=resulting_history,typed_observations,relations)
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
            before_history=get(decision,:state_history,nothing))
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
                        programs=knowledge.programs,state_history=get(item,:state_history,nothing))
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
    new_scene = trial_domain(obs) != trial_domain(resulting.observation)
    old_observed = frozen || new_scene ? empty(knowledge.observed_conditions) : copy(knowledge.observed_conditions)
    old=update_trial_archive!(knowledge,PublicTrial(sample,item.action,effects),obs,resulting.observation,
        limits,required_open;frozen,new_scene)
    output_observation_gains=NamedTuple[]
    output_observations=settle_output_observations!(knowledge,item,arbitration.contracts,
        entry,resulting,effects,after_groups,boundary,store_path(store,"publication");
        learn=!frozen,gains=output_observation_gains)
    observed_condition_revisions = !frozen && !new_scene && !isnothing(relation_feedback) ?
        revise_observed_conditions!(knowledge,relations,relation_proposal,relation_feedback,limits) : NamedTuple[]
    window_construction_feedback=nothing
    path_changes=!frozen && get(decision_record,"recursive_discovery_version",0)>=5 ? NamedTuple[] : nothing
    if !frozen
        continue_numeric_construction!(knowledge,synthesis_work;visual_meters=visual.meters)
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
    frozen || persist_relation_certificates!(store,
        Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)));knowledge)
    revisions = []
    pairs_to_check = Iterators.flatten((((get(old,m.rule.id,nothing),m) for m in knowledge.active),
        ((get(old_observed,k,nothing),m) for (k,m) in knowledge.observed_conditions)))
    for (prior,model) in pairs_to_check
        isnothing(prior) && continue
        active_id(prior) != active_id(model) || continue
        parent = active_id(prior)
        rejected = [q.query_ref for q in query_checks if get(q,:definition_version,nothing)==parent &&
            q.status == :refuted && q.event == sample.event_id]
        push!(revisions,Dict("withdrawn"=>parent,"replacement"=>active_id(model),
            "parent_meaning"=>mechanism_meaning(prior),"replacement_meaning"=>mechanism_meaning(model),
            "parent_semantics"=>mechanism_digest(prior),"replacement_semantics"=>mechanism_digest(model),
            "refuted_queries"=>rejected,"domain_continuous"=>!new_scene,
            "restored"=>!prior.condition.feasible && model.condition.feasible,
            "event_ref"=>sample.event_id,"counterexamples"=>model.counterexamples,
            "outstanding"=>[model.condition.unresolved; model.condition.excluded; model.unknown]))
    end
    count_refinements=count_scope_changes(old,knowledge.active,sample,item.action)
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
        retain=get(decision_record,"recursive_discovery_version",0)>=4)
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
    service_result = settle_service!(service,arbitration,event;checks=Iterators.flatten((query_checks,endpoint_checks,reading_checks)),
        recovered_validations,recovered_refutations=getproperty.(required_recovered_programs,:refutation),
        observations=(;public=public_results,goal_readings,confirmation=confirmation_feedback,circuit=circuit_feedback,history=history_feedback,spatial_probes,role_readings,repair_readings,output_observations,control_answers_by_question,
            history_routes,frontier_preparations,scientific=scientific.responses,abstraction=abstraction_feedback,
            role_bindings,typed_control_validations,construction_answers,visual_continuations=visual_continuation_answers,
            program_bindings=Dict(b.question=>b.result for b in program_binding_observations),
            goal=isnothing(policy_note) ? nothing : get(policy_note,"public_goal_feedback",nothing),
            program=isnothing(program_note) ? nothing : get(program_note,"feedback",nothing),
            program_interface=program_interface_confirmation,program_refutation,
            program_numeric=isnothing(program_note) ? () : get(program_note,"query_judgments",())))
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
    if !isnothing(path_changes) && !isempty(path_changes)
        check_record["generation_withdrawals"]=path_changes
    end
    if !isnothing(DISCOVERY_TRACES[])
        get(decision_record,"recursive_discovery_version",0)>=4 &&
            receipt_cover_traces!(DISCOVERY_TRACES[],after_regions.pattern)
        sources=publish_discovery_traces!(knowledge.dependencies,DISCOVERY_TRACES[],event["event_id"];
            before=event["before_ref"])
        isempty(sources) || (check_record["discovery_sources"]=sources)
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
    elseif !isempty(control_answers_by_question)
        check_record["control_qualification"]=only(values(control_answers_by_question))
    end
    isnothing(click_trace) || (check_record["click_binding"]=click_trace)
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
    check_path = store_path(store,"checks",id * ".json")
    stored=pack_effect_verdicts(query_checks,check_record["coverage"]["queries"])
    wire=stored===query_checks ? check_record : merge(check_record,Dict("effect_query_checks"=>stored))
    check_digest = atomic_json(check_path,wire;digest=compact_fit)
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
    knowledge.receipt = after_regions
    attempts[action_key(item.action)] = get(attempts,action_key(item.action),0) + 1
    push!(history,item.action["id"])
    frozen || push!(pairs,(entry,resulting))
    entry = resulting
    count += 1
    policy_needs_review |= !isnothing(contact_feedback) || !isempty(site_transitions)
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
    commit(resulting,state,nothing)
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
        @nospecialize(state),@nospecialize(ticket),config,responses,backends;frozen,remaining,elapsed,commit)
    event = resulting.event
    settled,fit = try
        verify_cognitive_decision(store,ticket)
        traces=!frozen && get(ticket.decision_record,"recursive_discovery_version",0)>=1 ?
            Dict{Symbol,NamedTuple}() : nothing
        result=Base.ScopedValues.with(INGESTION_JOIN_REUSE=>Ref{Any}(nothing),DISCOVERY_TRACES=>traces) do
            ingest_confirmed_intervention!(store,before,resulting,state,ticket,config,responses,backends;
                frozen,remaining,elapsed)
        end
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
    save_intervention_work!(resulting,current,work,commit)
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
    frozen || close_history_protocols_at_reset!(responses,store,event)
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
    atomic_json(store_path(store,"attempts",event["command_ref"] * ".json"),(;
        event=event["event_id"],prior=event["before_ref"],attempt=relations.attempt,revision=relations.restart,
        previous_level=obs.levels_completed,level=reset_entry.observation.levels_completed,
        confirmed_step_recoveries=(;programs=program_recoveries,policies=policy_recoveries),
        full_reset=reset_entry.observation.full_reset,session=reset_entry.observation.guid,rebound=fresh_binding,
        spatial_role_rebound=fresh_binding && !isnothing(spatial) && !isempty(spatial.role),
        spatial_offset_hypotheses=fresh_binding && !isnothing(spatial) ? length(spatial.offsets) : 0))
    publish_receipt_regions!(knowledge,store,reset_entry,reset_regions;previous=previous_entry)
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
    task = Threads.@spawn policy_corpus(source.agenda,source.entries;published=source.known,solver=worker,snapshot=source.snapshot)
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
            role=isnothing(factor) ? nothing : role_factor_proof!(factor,proposal,obs,before_ref;memo=factor_role_memo)
            resource=isnothing(solver) ? nothing : resource_constraint_proof!(solver,proposal,before_ref)
            complete_role=isnothing(role) || compute_has_value(role)
            admitted=complete_role && (isnothing(role) || get(role.value,"entailed",false)===true) &&
                (isnothing(resource) || resource.status==:proven)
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
            isnothing(r.withdrawal) && get(r,:scene,context)==context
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

function raw_cognitive_experiment(rec,entry,state,coordinates,ready_at;click_evidence=false,compatible_service_votes=false,
                                  action_domain_version=0,action_object_contract_version=0,visual_preparation_version=0,
                                  action_object_stability_version=0,rebound_preparation=false,rebound_refinement_version=0,
                                  receipt_endpoint_reuse_version=0,history_input_carrier_version=0,history_projection_version=0,
                                  recursive_discovery_version=0,all_levels=true)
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
    action_domain_version==1 && (record["action_domain_coverage_version"]=1)
    history_input_carrier_version==2 && (record["history_input_carrier_version"]=2)
    history_projection_version>=1 && (record["history_projection_version"]=history_projection_version)
    recursive_discovery_version>=1 && (record["recursive_discovery_version"]=recursive_discovery_version)
    action_object_contract_version>=5 && (record["action_object_contract_version"]=action_object_contract_version)
    action_object_stability_version==1 && (record["action_object_stability_version"]=1)
    receipt_endpoint_reuse_version!=0 && (record["receipt_endpoint_reuse_version"]=receipt_endpoint_reuse_version)
    if compatible_service_votes
        record["task_arbitration"]=merge(record["task_arbitration"],(;service_vote_version=1,ar.ranking_ready))
    end
    if click_evidence && 6 in obs.available_actions
        sites=click_binding_view(last(state.knowledge.receipt.frames),view.enclosure)
        record["click_binding_domain"]=frozen_click_domain(obs,sites,before,action,nothing)
    end
    goal_recheck=public_goal_recheck(state.goal_pending,"interleaved_public_observation",ar.choice,before)
    isnothing(goal_recheck) || (record["public_goal_recheck"]=goal_recheck)
    bytes=JSON.json(Vector{UInt8},record)
    push!(bytes,0x0a)
    receipt=receipt_dispatch_inputs(record,content_hash(bytes),before,prediction,ar.choice)
    cognitive_independence=independent_action_scope(entry,state.intervention_closure,record,receipt,ar.choice,contracts)
    isnothing(cognitive_independence) && return nothing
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
    command=submit_action!(rec,action["id"];args...,prediction,decision_sha256=recorded_digest)
    elapsed=(time_ns()-start)/1e9
    resulting=if command["completion"]=="confirmed"
        event=read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
        event["before_ref"]==before_ref && event["action"]==action && event["command_ref"]==command["command_id"] ||
            error("Confirmed receipt differs from its original dispatch")
        (;event,observation=rec.observation)
    end
    return (;command,resulting,elapsed)
end

function dispatch_cognitive_action!(rec,entry,state,ticket,prediction,config,responses,backends;
                                    frozen,commit)
    action=ticket.item.action
    if hasproperty(ticket,:dispatch_scope)
        gate=ticket.dispatch_scope
        gate.before==rec.before_ref==entry.event["event_id"] && gate.command==action_key(action) &&
            gate.remaining==remaining_public_actions(rec) && action["id"] in rec.observation.available_actions ||
            error("Frozen action opportunity no longer matches its public prefix")
        for (scope,grant) in gate.grants
            live=active_control_grant(state.knowledge.dependencies,scope)
            !isnothing(live) && live.id==grant || error("Control grant was withdrawn before dispatch")
        end
    end
    if !isnothing(get(ticket,:cognitive_independence,nothing))
        interleaving_blocked(state,entry.event["event_id"],entry.observation,remaining_public_actions(rec);
            all_levels=get(ticket,:all_levels,false),
            rebound_preparation=get(ticket,:rebound_preparation,false),
            rebound_refinement_version=get(ticket,:rebound_refinement_version,0)) &&
            error("An isolated action would interrupt a continuation")
    end
    check_served_contracts(ticket.arbitration.served,ticket.arbitration.contracts,action,entry.event["event_id"])
    (;command,resulting,elapsed)=dispatch_recorded_action!(rec,entry.event["event_id"],action;
        prediction,decision_sha256=ticket.decision_sha256)
    if isnothing(resulting)
        persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(state.confirmations,
            command["completion"];command=command["command_id"],status=:blocked))
        return nothing
    end
    return settle_confirmed_intervention!(rec.store,entry,resulting,state,ticket,config,responses,backends;
        frozen,remaining=remaining_public_actions(rec),elapsed,commit)
end

function run_online!(rec, entry, config, repo_root; knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    record_startup_point!()
    capture = OperationReceipts(rec,ReentrantLock(),Dict(),Set())
    session_path=store_path(rec.store,"learning","session.json")
    session_contract=isfile(session_path) ? read_json(session_path) : Dict{String,Any}()
    revalidate_output_head=get(session_contract,"typed_output_revalidation_version",0)>=2
    numeric_guard_version=get(session_contract,"numeric_guard_cover_version",0)
    numeric_guard_version===0 || numeric_guard_version===1 || error("Unsupported numerical guard cover version")
    guard_attribution_version=get(session_contract,"guard_attribution_version",0)
    guard_attribution_version===0 || guard_attribution_version===1 || error("Unknown guard attribution contract")
    repair_cover_version=get(session_contract,"guard_repair_cover_version",0)
    repair_cover_version===0 || repair_cover_version===1 || error("Unsupported guard repair cover version")
    joint_count_reads_version=get(session_contract,"joint_count_reads_version",0)
    joint_count_reads_version===0 || (joint_count_reads_version===1 &&
        get(session_contract,"count_dependency_version",0)===2) || error("Unsupported joint count protocol")
    definition_memo=EffectDefinitionMemo()
    return Base.ScopedValues.with(OPERATION_RECEIPTS=>capture,REVALIDATE_TYPED_OUTPUT_HEAD=>revalidate_output_head,
                                  NUMERIC_GUARD_COVER=>(numeric_guard_version==1),
                                  GUARD_REPAIR_COVER=>(repair_cover_version==1),
                                  GUARD_ATTRIBUTION=>(guard_attribution_version==1),
                                  JOINT_COUNT_READS_VERSION=>joint_count_reads_version,
                                  EFFECT_DEFINITION_MEMO=>definition_memo) do
        with_library_writer(rec.store) do
            run_online_recorded!(rec,entry,config,repo_root;session_contract,knowledge,frozen,visual_state,backends,restored)
        end
    end
end

function run_online_recorded!(rec, entry, config, repo_root; session_contract,knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    record_startup_point!()
    attempts = Dict{Tuple{Int,Int,Int},Int}()
    history = [0]
    pairs = []
    experiments = ExperimentSchedule()
    service = ServiceRound()
    intervention_closure = InterventionClosure()
    intervention_memory = InterventionMemory()
    relations = RelationAgenda()
    relations.transitions.dependencies=knowledge.dependencies
    confirmations = isnothing(restored) ? start_effect_confirmations!(rec.store) : restored.state.confirmations
    effect_comparisons = frozen ? nothing : EffectComparisons()
    history_widths = get(something(config.search,Dict()),"history_lengths",[1,2,4])
    exploration_frontier = PublicFrontier(history_widths)
    responses = ResponseLearning()
    factor_role_memo = Dict{Tuple,NamedTuple}()
    role_backend = isnothing(config.learning) ? :native : Symbol(get(config.learning,"competing_role_backend","native"))
    publications = String[]
    count = 0
    continuation = nothing
    goal_pending = nothing
    contact_pending = nothing
    program_cursor = nothing
    program_attempts = Set{Tuple{String,String,String}}()
    program_frontier = Dict{String,ProgramCursor}()
    program_refutations = Dict{String,NamedTuple}()
    inflight = nothing
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    sequence_events = sequence_enabled ? Any[entry] : Any[]
    measurement = MeterContext()
    program_jobs = Dict{String,Any}[]
    submitted_programs = Set{String}()
    completed_cohorts = Set{String}()
    submitted_policies = Set{String}()
    policy_needs_review = false
    policy_refutations = Dict{String,String}()
    pending_policy = nothing
    policy_counterexample = nothing
    relation_policy_cursor = nothing
    attempted_relation_policies = Set{Tuple{String,String}}()
    policy_experiment_after = nothing
    last_relation_policy_check = 0
    pending_synthesis = nothing
    last_sequence_check = 0
    last_job = :program
    background = !frozen && get(config.learning,"background_search",false)
    composing = !isnothing(config.planning) && haskey(config.planning,"goal")
    relation_goals = !isnothing(config.planning) && get(config.planning,"relation_goals",false)
    spatial = !isnothing(config.planning) && get(config.planning,"autonomous",false) ? SpatialLearning() : nothing
    spatial_origin = isnothing(spatial) ? nothing : relation_context(rec.observation)
    visual = isnothing(spatial) ? nothing : isnothing(visual_state) ? VisualControl() : visual_state
    relation_tasks = !frozen
    scoped_control_ranking=relation_tasks && get(session_contract,"scoped_control_ranking_version",0)==1
    typed_control_sources=relation_tasks && get(session_contract,"cognitive_closure_version",0)>=30
    control_validation_version=get(session_contract,"typed_control_validation_version",0)
    control_validation=typed_control_sources && control_validation_version in (1,2)
    joint_control_receipt=control_validation && control_validation_version>=2
    prediction_training=typed_control_sources && get(session_contract,"typed_prediction_training_version",0)==1 ?
        typed_prediction_training_reader(store_path(rec.store,"publication")) : nothing
    qualify_projected_effects=typed_control_sources && get(session_contract,"projected_effect_qualification_version",0)==1
    projected_receipt_successor_version=get(session_contract,"projected_receipt_successor_version",0)
    read_projected_receipts=qualify_projected_effects && projected_receipt_successor_version in (1,2,3)
    adopt_projected_receipts=read_projected_receipts && projected_receipt_successor_version>=2
    public_goal_plan_version=get(session_contract,"public_goal_plan_version",0)
    learned_goal_plans=qualify_projected_effects && public_goal_plan_version in (2,3)
    joint_goal_plans=learned_goal_plans && public_goal_plan_version==3 && read_projected_receipts
    compare_parent_predictions=!isnothing(prediction_training) && get(session_contract,"parent_prediction_comparison_version",0)==1
    residual_omission_version=get(session_contract,"residual_omission_contract",0)
    residual_omissions=typed_control_sources && residual_omission_version in (1,2,3,4)
    residual_omission_experiments=residual_omissions && residual_omission_version in (2,3,4)
    residual_preparations=residual_omission_experiments && residual_omission_version in (3,4) && !frozen
    learn_circuit_output=relation_tasks && get(session_contract,"cognitive_closure_version",0)>=31
    public_output_contract=get(session_contract,"cognitive_closure_version",0)>=32 ? 2 : 1
    stationary_spatial_effects=relation_tasks && get(session_contract,"stationary_spatial_effect_version",0)==1
    effect_dependency_version=get(session_contract,"effect_read_dependencies_version",0)
    effect_dependency_version in 0:8 || error("Unsupported effect read dependency version")
    alternate_effect_controls=relation_tasks && effect_dependency_version>=4
    effect_choice_version=get(session_contract,"effect_choice_rechecks_version",0)
    complete_effect_choices=effect_choice_version>=2
    compatible_service_votes=get(session_contract,"service_vote_version",0)==1
    preservation_feedback_version=get(session_contract,"preservation_feedback_version",0)
    preservation_feedback_version in (0,1) || error("Unknown preservation feedback version")
    action_comparison_version=get(session_contract,"action_comparison_version",0)
    action_comparison=relation_tasks && action_comparison_version in (1,2,3)
    projected_prefix_version=get(session_contract,"projected_prefix_version",0)
    projected_prefix_version===0 || projected_prefix_version===1 || error("Unknown projected prefix contract")
    scalar_work_version=get(session_contract,"scalar_work_version",0)
    scalar_work_version===0 || scalar_work_version===1 || scalar_work_version===2 || error("Unknown scalar work contract")
    compact_version=get(session_contract,"joint_distinction_version",0)
    compact_version===0 || compact_version===1 || error("Unsupported joint distinction contract")
    compact_distinction=action_comparison && compact_version==1
    public_goal_binding_version=get(session_contract,"public_goal_binding_version",0)
    public_goal_binding_version===0 || public_goal_binding_version===1 || error("Unknown public goal binding version")
    bind_public_goals=action_comparison && action_comparison_version==3 && public_goal_plan_version==3 &&
        public_goal_binding_version==1 && !frozen && !composing
    effect_preparation_version=get(session_contract,"effect_preparation_version",1)
    effect_preparation_version isa Int && effect_preparation_version in 1:5 ||
        error("Unsupported effect preparation contract")
    effect_route_planning=action_comparison && action_comparison_version==3 && !frozen && !composing &&
        effect_preparation_version in (3,4,5)
    rebound_preparation=effect_route_planning && effect_preparation_version>=4
    rebound_refinement_version=get(session_contract,"rebound_refinement_version",0)
    rebound_refinement_version===0 || (rebound_refinement_version===1 && effect_preparation_version>=4) ||
        error("Unknown effect recheck contract")
    recursive_discovery_version=get(session_contract,"recursive_discovery_version",0)
    recursive_discovery_version isa Int && recursive_discovery_version in 0:6 ||
        error("Unknown recursive discovery contract")
    window_effect_reference_version=get(session_contract,"window_effect_reference_version",0)
    window_effect_reference_version===0 || (window_effect_reference_version===1 &&
        get(session_contract,"self_diagnosis_version",0)===3 && recursive_discovery_version>=5) ||
        error("Unknown window effect reference contract")
    revision_service_version=get(session_contract,"revision_service_version",2)
    revision_service_version===2 || ((revision_service_version===3 || revision_service_version===4) &&
        recursive_discovery_version>=6) ||
        error("Unknown revision service contract")
    future_distinction_version=get(session_contract,"future_distinction_version",0)
    future_distinction_version===0 || future_distinction_version===1 || error("Unknown shared-command conflict contract")
    action_domain_version=relation_tasks ? get(session_contract,"action_domain_coverage_version",0) : 0
    coverage_service_version=relation_tasks ? get(session_contract,"coverage_service_version",0) : 0
    deadline_protocol=get(session_contract,"experiment_deadline_version",0)
    deadline_protocol===0 || deadline_protocol===1 || error("Unknown experiment deadline protocol")
    experiment_deadline_version=coverage_service_version==1 && compatible_service_votes && !frozen &&
        action_comparison && action_comparison_version==3 ? deadline_protocol : 0
    control_collection_version=relation_tasks ? get(session_contract,"control_use_collection_version",0) : 0
    control_collection=control_collection_version>=1
    receipt_frontier_routes=get(session_contract,"frontier_preparation_version",0)==2
    projected_distinction_version=get(session_contract,"projected_distinction_version",0)
    observable_successors=projected_distinction_version>=2
    check_preparation_receipts=projected_distinction_version>=7
    role_version=get(session_contract,"role_binding_version",0)
    scoped_role_controls=role_version>=2
    click_evidence=get(session_contract,"click_binding_version",0)==1
    action_object_contract_version=get(session_contract,"action_object_contract_version",0)
    action_object_stability_version=get(session_contract,"action_object_stability_version",0)
    action_object_stability_version===0 || (action_object_stability_version===1 && action_object_contract_version===6 &&
        get(session_contract,"cognitive_closure_version",0)>=29) || error("Unsupported action–object stability contract")
    history_input_carrier_version=get(session_contract,"history_input_carrier_version",0)
    history_projection_version=get(session_contract,"history_projection_version",0)
    receipt_endpoint_reuse_version=get(session_contract,"receipt_endpoint_reuse_version",0)
    visual_preparation_version=relation_tasks ? get(session_contract,"visual_preparation_version",0) : 0
    goal = composing && isnothing(restored) ? bind_observed_goal(last(rec.observation.frames),config.planning["goal"]) : nothing
    limits = mechanism_limits(config)
    coordinates = isnothing(config.search) ? 4096 : config.search["max_action_coordinates"]
    consumed_depth = 0
    if isnothing(restored)
        frozen || activate_trial_domain!(knowledge,rec.observation,limits)
        register_evidence_obligation!(rec.store,entry;frozen)
        publish_receipt_regions!(knowledge,rec.store,entry)
    else
        (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
          confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,contact_pending,
          program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,measurement,
          policy_needs_review,policy_refutations,pending_policy,policy_counterexample,relation_policy_cursor,
          attempted_relation_policies,policy_experiment_after,spatial,spatial_origin,visual,consumed_depth,goal) = restored.state
        jobs = restored.jobs
        (;publications,submitted_programs,completed_cohorts,submitted_policies,last_sequence_check,
          last_relation_policy_check,last_job,program_jobs) = jobs
        inflight = restore_online_job(rec.store,jobs.inflight)
        if !isnothing(jobs.synthesis_input)
            source = load_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",jobs.synthesis_input))
            !isnothing(get(backends,"policy_synthesis",nothing)) || error("Missing original policy backend")
            pending_synthesis = start_policy_synthesis(source,backends["policy_synthesis"])
        end
        restore_response_artifacts!(responses,rec.store,relations,get(backends,"circuit_python",nothing);
            refs=restored.response_refs,change_process=circuit_change_process(config))
        knowledge.receipt.event == entry.event["event_id"] == rec.before_ref || error("Restored observation watermark mismatch")
    end
    frozen_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    frozen_publication = frozen ? read_published_stitch(store_path(rec.store,"publication")) : nothing
    build = cognitive_build(rec.store,config)
    current_state() = (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
        confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,
        contact_pending,program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,
        measurement,policy_needs_review,policy_refutations,pending_policy,policy_counterexample,
        relation_policy_cursor,attempted_relation_policies,policy_experiment_after,spatial,
        spatial_origin,visual,consumed_depth,goal)
    current_jobs() = (;publications,submitted_programs,completed_cohorts,submitted_policies,
        last_sequence_check,last_relation_policy_check,last_job,program_jobs,
        inflight=isnothing(inflight) ? nothing : basename(inflight.job),
        synthesis_input=isnothing(pending_synthesis) ? nothing : pending_synthesis.snapshot*".json")
    epoch = isnothing(restored) ? CognitiveEpoch() : restored.epoch
    function checkpoint(entry,ticket=nothing;state=current_state(),intervention=nothing,diagnosis_final=false)
        checkpoint_cognition!(rec.store,entry.event,(;run=(;state,jobs=current_jobs(),ticket,intervention,
            track_source_prefix=true,enforce_ordinary_closure=!frozen,
            diagnosis_version=get(session_contract,"self_diagnosis_version",0),preservation_feedback_version,
            recursive_discovery_version,window_effect_reference_version,diagnosis_final)),
            build;response_refs=response_artifact_refs(responses),epoch)
    end
    commit_intervention(entry,state,work) = checkpoint(entry;state,intervention=work)
    startup_measurement=if isnothing(restored) || !isnothing(restored.ticket)
        record_startup_point!()
        initial_manifest=checkpoint(entry)
        finish_startup!(initial_manifest)
    end
    ready_at = time_ns()
    withdrawn_before_dispatch=NamedTuple[]
    while public_budget_available(rec) && !rec.frozen
        if !isempty(intervention_closure.unfinished)
            state=current_state()
            may_interleave=frozen || all(timed_dispatch_exception,values(intervention_closure.unfinished))
            probe=may_interleave ? raw_cognitive_experiment(rec,entry,state,coordinates,ready_at;
                click_evidence,compatible_service_votes,action_domain_version,action_object_contract_version,
                action_object_stability_version,rebound_preparation,rebound_refinement_version,
                visual_preparation_version,receipt_endpoint_reuse_version,history_input_carrier_version,history_projection_version,
                recursive_discovery_version=frozen ? 0 : recursive_discovery_version,
                all_levels=effect_preparation_version>=5) : nothing
            if isnothing(probe)
                resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
            else
                checkpoint(entry,probe.ticket)
                settled=dispatch_cognitive_action!(rec,entry,state,probe.ticket,probe.prediction,config,responses,backends;
                    frozen,commit=commit_intervention)
                isnothing(settled) && break
                (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
                    pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
                    spatial_origin,consumed_depth)=settled
                limit=public_budget_available(rec) ? get(config.execution,"required_cognition_seconds",nothing) : nothing
                resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;
                    except=entry.event["event_id"],limit,interleave=public_budget_available(rec))
                ready_at=time_ns()
                continue
            end
        end
        if !isnothing(inflight) && isfile(joinpath(inflight.job,"worker-status.json"))
            status = read_json(joinpath(inflight.job,"worker-status.json"))
            collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
                live_agenda=relations)
            inflight = nothing
        end
        if relation_tasks
            sync_support_language!(relations.transitions,knowledge.role_language)
            worker=get(backends,"circuit_python",nothing)
            if !isnothing(worker)
                service_response_fitting!(responses,rec.store,relations,worker,config.learning["batch_confirmed_events"];
                    policy=get(config.learning,"circuit_policy",nothing))
            end
            collect_history_model!(responses,rec.store,relations)
        end
        decision_started = time_ns()
        obs = rec.observation
        confirmation_origin = confirmations.pending
        close_confirmation_boundary!(confirmations,obs,rec.before_ref)
        current_scene = relation_context(obs)
        declared_history=haskey(relations.history_scopes,current_scene)
        effect_history=declared_history || !isnothing(effect_comparisons) ?
            confirmed_history_read(relations,obs,rec.before_ref;context=current_scene) : nothing
        live_history=declared_history ? effect_history : nothing
        confirmation = repeat_confirmation_candidate!(confirmations,obs,rec.before_ref;history_cell=qualified_history_read(live_history))
        persist_pending_confirmation!(rec.store,confirmations,confirmation_origin)
        if !isnothing(confirmation_origin) && isnothing(confirmation) && !isnothing(effect_comparisons)
            effect_comparisons.pending = nothing
        end
        meter_context!(measurement,obs)
        meters = collect(values(measurement.bindings))
        obs.state == "WIN" && break
        failed = obs.state == "GAME_OVER"
        retry = failed && relation_tasks ? failure_retry!(relations;frontier=exploration_frontier) : nothing
        failed && isnothing(retry) && break
        exhausted = !isnothing(visual) && visual_exhaustion_proven(visual,obs)
        if failed || (exhausted && isnothing(confirmation))
            failed || may_retry_visual_attempt!(visual,spatial,obs.levels_completed) || break
            resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
            persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,"public_reset"))
            ticket = (;kind=:reset,before=entry.event["event_id"],failed,retry)
            checkpoint(entry,ticket)
            reset = reset!(rec,obs.game_id)
            reset["completion"] == "confirmed" || break
            event = read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
            reset_entry = (;event,observation=rec.observation)
            settled = settle_cognitive_reset!(rec.store,entry,reset_entry,current_state(),ticket,config,responses;frozen)
            (;entry,history,effect_comparisons,continuation,goal_pending,program_cursor,contact_pending,pending_policy,
        policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,measurement) = settled
            checkpoint(entry)
            ready_at = time_ns()
            continue
        end
        if composing && isnothing(goal)
            goal = bind_observed_goal(last(obs.frames),config.planning["goal"])
        end
        isnothing(confirmation) && !isnothing(goal) && goal_truth(goal,last(obs.frames)) == proven && break
        programs_pending = !isempty(knowledge.programs)
        object_probes = !isnothing(visual) && !composing && 6 in obs.available_actions
        knowledge.receipt.event != rec.before_ref &&
            error("Decision would consume a different grounded receipt")
        ranking_started = time_ns()
        next_effect_definition_prefix!()
        competition = (worker=get(backends,"factor_kernel",nothing),memo=factor_role_memo,
            backend=role_backend,snapshot=rec.before_ref)
        guard_source = GuardQueryFrame(rec.before_ref,last(obs.frames))
        suspended = (r.suspended for r in values(program_refutations) if
            hasproperty(r,:suspended) && !isnothing(r.suspended.repair))
        program_continuations = Iterators.flatten((values(program_frontier),suspended))
        successor_readers=read_projected_receipts || check_preparation_receipts ? receipt_successor_readers(relations,
            ref->experiment_event(rec.store,ref),e->experiment_entry(rec.store,e),rec.next_sequence,goal_history_width(knowledge);
            partitioned=projected_receipt_successor_version>=3) : nothing
        receipt_successors=read_projected_receipts ? successor_readers.successor : nothing
        receipt_census=check_preparation_receipts ? successor_readers.preparation : nothing
        effect_evidence=(;sequence_by_event=rec.sequence_by_event,
            review_successors=projected_distinction_version>=4,
            confirmation_groups=typed_control_sources ? confirmations.seen : nothing,prediction_training,receipt_successors)
        projected_effect_evidence=qualify_projected_effects ? effect_evidence : (;effect_evidence.review_successors)
        projected_guard_source=qualify_projected_effects ? guard_source : nothing
        decision = ranked_public_actions(knowledge,obs,history,attempts,coordinates;effect_evidence...,scalar_work_version,
            guard_source,state_history=live_history,composing,programs_pending,program_cursor,meters,object_probes,regions=knowledge.receipt,competition,
            program_continuations,include_program_starts=true,observe_unseen_outputs=relation_tasks && !frozen,
            trace_effect_choices=!frozen,complete_effect_choices,compare_residual_omissions=residual_omission_experiments,
            committed_effect_refits=effect_choice_version>=3 ? intervention_closure.verdicts : nothing,
            required_action=isnothing(confirmation) ? nothing : confirmation.action)
        condition_view = relation_tasks ? relation_condition_view(knowledge,rec,history,obs) : nothing
        isnothing(condition_view) || (condition_view = merge(condition_view,(;competition,source=guard_source)))
        program_binding_history=(store=rec.store,cutoff=rec.next_sequence,memo=Dict{String,Any}(),
            role_index=Ref{Union{Nothing,Dict{String,Vector{String}}}}(nothing))
        decision = merge(decision,(;condition_view,program_binding_history,projected_effect_evidence,projected_prefix_version,
                                    future_distinction_version,recursive_discovery_version=frozen ? 0 : recursive_discovery_version))
        if recursive_discovery_version>=1 && !frozen
            decision=merge(decision,(discovery_obligations=NamedTuple[],))
        end
        click_sites=click_evidence && 6 in obs.available_actions ?
            click_binding_view(last(knowledge.receipt.frames),decision.enclosure) : nothing
        click_scene = object_probes ? intervention_scene(last(obs.frames),decision.groups) : NamedTuple[]
        isempty(decision.ranked) && break
        spatial_started = time_ns()
        item = first(decision.ranked)
        policy_note = nothing
        goal_cursor = nothing
        if composing
            observed_pending=goal_pending isa GoalCursor ? goal_pending : nothing
            selection = choose_observed_goal_step(rec,knowledge,goal,history,decision,observed_pending,coordinates;
                meters,history_agenda=relations,observable_successors,receipt_census)
            item = isnothing(selection.item) ? item : selection.item
            if isnothing(goal)
                request = argmin(candidate->(get(attempts,action_key(candidate.action),0),
                    action_key(candidate.action)),decision.ranked)
                item = merge(request,(reason="observe_goal_binding",))
            end
            goal_cursor = selection.cursor
            policy_note = selection.note
            isnothing(observed_pending) || (goal_pending = nothing)
        elseif !isnothing(continuation)
            restored = recheck_condition_plan(knowledge,continuation,decision.ranked)
            policy_note = Dict("operation"=>"revalidate_suffix","status"=>restored.status,
                "parent_command"=>continuation.command,"action"=>continuation.target.action)
            if !isnothing(restored.item)
                item = merge(restored.item,(reason="revalidated_policy_step",))
            end
            continuation = nothing
        end
        learned_goal = if relation_goals && !isnothing(visual)
            learned_advancement(visual,obs.action["id"],rec.before_ref)
        end
        selected_policy = isnothing(pending_policy) ? active_policy(knowledge.policies,learned_goal) : nothing
        policy_scope = if !isnothing(selected_policy)
            semantic_hash([selected_policy.policy.definition,selected_policy.policy.publication,
                learned_goal.model,relation_context(obs),last(history,min(length(history),maximum(history_widths))),
                sort!(collect(learned_goal.targets))])
        end
        haskey(policy_refutations,something(policy_scope,"")) && (selected_policy = nothing)
        visual_ticket = if !isnothing(spatial)
            refresh_visual_facts!(visual,spatial,obs,rec.before_ref)
            peek_visual_plan(visual,spatial,obs,decision,rec.before_ref;goal=learned_goal,
                preparation_version=visual_preparation_version,
                relationship=isnothing(selected_policy) ? nothing : selected_policy.relation,refuted=policy_counterexample)
        end
        spatial_choice = if !isnothing(visual_ticket)
            isnothing(visual_ticket.proposal) ? spatial_experiment(spatial,obs,decision;regions=knowledge.receipt) :
                visual_ticket.proposal
        end
        spatial_baseline = spatial_choice
        baseline_action = isnothing(spatial_choice) ? item.action : Dict("id"=>spatial_choice.id)
        continuing_contact = false
        contact_domain = if relation_goals && !isnothing(spatial)
            contact_goal_domain(visual,spatial,obs)
        end
        capabilities=NamedTuple[]
        shared_goals = relation_tasks ?
            public_preparations(relations,obs,learned_goal,contact_domain;access=knowledge.access,
                capabilities=action_comparison_version==3 && !composing ? capabilities : nothing,
                all_levels=effect_preparation_version>=5) : PublicPreparation[]
        public_goal_bindings=if bind_public_goals
            bind_public_goal_commands!(decision,shared_goals,goal_pending,obs.available_actions,rec.before_ref)
        end
        remaining = remaining_public_actions(rec)
        effect_routes=if effect_route_planning
            (;knowledge,agenda=relations,history,coordinates,meters,root_command=command_id(rec.next_sequence),
                proofs=Dict{String,NamedTuple}(),rejections=NamedTuple[])
        end
        effect_offers=effect_preparation_offers(capabilities,goal_pending,decision,obs,rec.before_ref,remaining;
            routes=effect_routes)
        resumed_goal=resume_public_goal(goal_pending,relations,knowledge,obs,history,decision,coordinates,meters,remaining;
            before_ref=rec.before_ref,observable_successors,explain=bind_public_goals)
        query_obligations=NamedTuple[]
        goal_offers = public_goal_offers(shared_goals,relations,knowledge,obs,history,decision,
            coordinates,meters,remaining;before_ref=rec.before_ref,observable_successors,receipt_census,
            plan_command=learned_goal_plans ? command_id(rec.next_sequence) : nothing,compare_actions=action_comparison,
            query_obligations=frozen ? nothing : query_obligations,joint_goal_plans,
            open_contrasts=get(session_contract,"policy_conflict_refinement_version",0)>=3)
        isnothing(resumed_goal.offer) || pushfirst!(goal_offers,resumed_goal.offer)
        append!(goal_offers,effect_offers)
        if composing && !isnothing(get(selection,:distinction,nothing))
            push!(goal_offers,selection.distinction)
        end
        if !frozen
            followup=abstraction_followup(knowledge,decision,obs,history,rec.before_ref;remaining,receipt_census)
            if !isnothing(followup)
                filter!(g->get(g.note,"question",nothing)!=followup.note["question"],goal_offers)
                pushfirst!(goal_offers,followup)
            end
        end
        if !isnothing(contact_pending)
            verified_contact = planned_contact_step(contact_domain,contact_pending,obs,rec.before_ref)
            if !isnothing(verified_contact)
                spatial_choice = verified_contact
                continuing_contact = true
            end
            contact_pending = nothing
        end
        programs_started = time_ns()
        program_note = nothing
        program_forecast = nothing
        program_attempt = nothing
        program_offers = NamedTuple[]
        if programs_pending
            goals = isnothing(goal) ? shared_goals : [goal;shared_goals]
            goals_and_needs = [(;goal=g,needs=goal_producer_needs(knowledge,g,obs,history,coordinates,meters;
                state_history=live_history)) for g in goals]
            needs = [n for g in goals_and_needs for n in g.needs]
            state = semantic_hash([obs.levels_completed,frame_key(last(obs.frames)),obs.available_actions,
                last(history,min(length(history),maximum(history_widths)))])
            function offer(cursor,forecast,first_item;experimental=false)
                next = isnothing(forecast) ? first_item : first(forecast.path).item
                scope = program_use_scope(cursor,next,obs,history,maximum(history_widths))
                haskey(program_refutations,scope) && return
                p = cursor.program
                applied=get(next,:program_application,nothing)
                inherited=get(next,:program_interface,nothing)
                key = program_attempt_key(cursor,next,scope,state;experimental)
                cursor.next_step == 1 && key in program_attempts && return
                note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"use_scope"=>scope,
                    "service_question"=>[p.publication,p.definition,program_execution_ref(cursor),cursor.next_step,
                        isnothing(inherited) ? nothing : inherited.revision.version],
                    "purpose"=>experimental ? "test_program_interface" : "execute_program")
                isnothing(applied) || (note["parameter_binding"]=applied)
                command=get(next,:program_command,nothing)
                role=get(something(command,(;)),:observation,nothing)
                isnothing(role) || (note["command_role_read"]=role)
                if !isnothing(inherited)
                    note["interface_read"]=program_interface_read(inherited)
                end
                if !isnothing(forecast)
                    note["goal"] = goal_program_record(forecast)
                    note["relation_contract"] = program_relation_contract(p,forecast)
                end
                push!(program_offers,(item=next,note=note,cursor=cursor,forecast=forecast,attempt=key))
            end
            cursors = isnothing(program_cursor) ? ProgramCursor[] : [program_cursor]
            for c in values(program_frontier)
                any(==(c),cursors) || push!(cursors,c)
            end
            for prior in values(program_refutations)
                hasproperty(prior,:suspended) || continue
                open = prior.suspended
                isnothing(open.repair) && continue
                any(c->!isnothing(c.repair) && c.repair.scope == open.repair.scope,cursors) ||
                    push!(cursors,open)
            end
            for p in programs_for_relations(knowledge,needs)
                !isnothing(program_cursor) && p === program_cursor.program && continue
                push!(cursors,ProgramCursor(p,1,Any[]))
            end
            for cursor in cursors
                if !isnothing(cursor.binding_gap)
                    get(cursor.binding_gap,:reason,nothing) in
                        (:confirmed_waiting_observation,:historical_step_requires_replan) ||
                        append!(goal_offers,program_binding_offers(cursor,decision))
                    continue
                end
                next=current_program_step(cursor,decision;inspect_interface=true)
                interface=isnothing(next) ? nothing : get(next,:program_interface,nothing)
                repair=isnothing(interface) ? cursor.repair : interface.revision
                if !isnothing(repair)
                    append!(goal_offers,program_repair_offers(cursor,relations,knowledge,obs,history,decision,
                        coordinates,meters,remaining;repair,observable_successors))
                    ready=isnothing(interface) ? program_repair_ready(cursor,last(obs.frames)) : interface.ready
                    if !ready
                        isempty(program_repair_guards(repair)) && append!(goal_offers,program_binding_offers(cursor,decision))
                        continue
                    end
                end
                if isnothing(next)
                    probe = program_interface_probe(cursor,decision,knowledge)
                    if isnothing(probe)
                        append!(goal_offers,program_binding_offers(cursor,decision))
                        for numeric in program_numeric_probes(cursor,decision,knowledge,meters;
                                source=guard_source,transients=knowledge.receipt.transients,
                                components=last(knowledge.receipt.frames))
                            offer(cursor,nothing,numeric;experimental=true)
                        end
                    else
                        offer(cursor,nothing,probe;experimental=true)
                    end
                    continue
                end
                if !isnothing(interface) && !interface.qualified || !isnothing(cursor.repair)
                    offer(cursor,nothing,merge(next,(reason="test_repaired_program_interface",));experimental=true)
                    continue
                end
                previous_count = length(program_offers)
                for target in goals_and_needs
                    facts=projected_goal_relations(target.goal,(;frame=last(obs.frames),history,obs.available_actions,
                        state_history=live_history))
                    all(==(proven),facts) && continue
                    result = program_establishes_goal(knowledge,target.goal,obs,history,cursor,
                        coordinates,meters,remaining,target.needs;state_history=live_history,history_agenda=relations,
                        effect_evidence=projected_effect_evidence,guard_source=projected_guard_source)
                    if !isnothing(result)
                        if target.goal isa PublicPreparation
                            reads = unique([result.regression.reads;target.goal.reads])
                            result = merge(result,(public_goal=target.goal,regression=merge(result.regression,(;reads)),))
                        end
                        offer(cursor,result,next)
                    end
                end
                if !isnothing(contact_domain)
                    baseline = isnothing(spatial_choice) ? nothing : get(spatial_choice,:contact,nothing)
                    result = program_prepares_contact(knowledge,contact_domain,obs,history,cursor,coordinates,
                        meters,remaining,rec.before_ref,baseline;state_history=live_history,history_agenda=relations,
                        effect_evidence=projected_effect_evidence,guard_source=projected_guard_source)
                    isnothing(result) || offer(cursor,result,next)
                end
                if length(program_offers) == previous_count
                    if !isnothing(goal) || !isnothing(spatial_choice)
                        preview = isnothing(visual_ticket) ? nothing : visual_ticket
                        result = goal_program(knowledge,obs,history,cursor,coordinates,meters,goal,spatial,
                            preview,spatial_choice,remaining,goal_cursor;state_history=live_history,history_agenda=relations,
                            effect_evidence=projected_effect_evidence,guard_source=projected_guard_source)
                        if isnothing(result)
                            offer(cursor,nothing,next;experimental=true)
                        else
                            offer(cursor,result,next)
                        end
                    else
                        full = length(cursor.program.steps)-cursor.next_step+1 <= remaining
                        offer(cursor,nothing,next;experimental=!isempty(goals) || !full)
                    end
                end
            end
            if !isnothing(program_cursor) && isnothing(program_cursor.repair) &&
                    !any(p->p.cursor === program_cursor,program_offers)
                p = program_cursor.program
                program_note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>program_cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"feedback"=>"withdrawn_before_unproved_step",
                    "observation_obligation"=>"rebind_required_program_inputs",
                    "withdrawn_suffix"=>collect(program_cursor.next_step:length(p.steps)))
                program_cursor = nothing
            end
        end
        tasks_started = time_ns()
        interventions = if object_probes
            intervention_offers(intervention_memory,click_scene,obs,decision.ranked,attempts;
                explore=!frozen,goal_learning=relation_goals,confirmed_count=count,
                agenda=relation_tasks ? relations : nothing,groups=decision.groups,
                meters,condition_view)
        end
        experiment_offers = if frozen
            NamedTuple[]
        else
            offered = object_probes ? mixed_prefix_experiments(experiments,obs.levels_completed,obs.available_actions,history;cell=live_history) : NamedTuple[]
            append!(offered,scheduled_experiments(experiments,decision.ranked,obs.available_actions,rec.before_ref;
                level=obs.levels_completed,history,cell=live_history))
        end
        context = relation_tasks ? relation_context(obs) : nothing
        phase_version = relation_tasks ? get(session_contract,"phase_response_contract_version",0) : 0
        interpretation_index=action_object_contract_version>=3 ? knowledge.dependencies : nothing
        phase_reader = phase_version>=2 ? phase_response_reader(relations,obs,context;
            interpretation_index,dynamic_interpretations=action_object_contract_version>=5) : nothing
        circuit_designs = relation_tasks && haskey(backends,"circuit_query") ?
            evaluate_circuit_designs(responses,relations,context,decision,backends["circuit_query"];
                before_ref=rec.before_ref,public_output_contract) : Dict()
        circuit_scores = circuit_design_scores(circuit_designs)
        circuit_offers = relation_tasks ? circuit_information_proposals(decision,circuit_scores,responses.scope;designs=circuit_designs) : NamedTuple[]
        distinguish_outputs = if !isempty(circuit_scores)
            controls->output_distinction_proposals(responses,decision,circuit_designs,backends["circuit_query"];controls)
        end
        relation_scores = comparable_circuit_design_scores(circuit_designs,circuit_scores)
        relation_comparison = isempty(relation_scores) ? nothing : Ref{Any}(nothing)
        relation_offers = if relation_tasks
            proposed = relation_experiments(relations,obs,decision,interventions,context;meters,
                uncertainty=relation_scores,
                circuit_ref=isnothing(relation_comparison) ? nothing : responses.scope,
                circuit_comparison=relation_comparison,
                history_model=history_experiment(responses,relations,context,obs.levels_completed;before_ref=rec.before_ref),
                frontier=exploration_frontier,role_control_index=scoped_role_controls ? knowledge.dependencies : nothing,
                click_sites,joint_roles=role_version>=3,phase_responses=phase_version>=1,phase_reader,
                role_interpretation_index=action_object_contract_version>=5 ? knowledge.dependencies : nothing,
                before_ref=rec.before_ref)
            if !frozen && recursive_discovery_version>=1 && !isnothing(exploration_frontier)
                append!(proposed,delayed_history_offers(relations,obs,decision,rec.before_ref))
                recursive_discovery_version>=2 &&
                    append!(proposed,context_transfer_offers(relations,obs,decision,rec.before_ref;
                        until_observed=revision_service_version==4))
                if recursive_discovery_version>=5
                    program=history_program_offer(relations,obs,decision,rec.before_ref,remaining)
                    isnothing(program) || push!(proposed,program)
                end
            end
            append!(proposed,partition_experiments(relations,click_scene,obs,context,knowledge.receipt))
        end
        if rebound_preparation && remaining>1
            # Keep B-alone in the original relation stream. The paired A→B
            # arm competes as an ordinary experimental goal, never a control.
            for omission in relation_offers
                omission.intent==:test_rebound_omission || continue
                candidate=rebound_effect_preparation(relations,obs,omission;rebound_refinement_version,
                    all_levels=effect_preparation_version>=5)
                isnothing(candidate) || append!(goal_offers,effect_preparation_offers(
                    [candidate],nothing,decision,obs,rec.before_ref,remaining))
            end
        end
        relation_policy = if relation_tasks && isnothing(relations.restart)
            relation_policy_choice(knowledge.policies,relation_policy_cursor,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers)
        end
        policy_gap = if !isnothing(relation_policy_cursor) && isnothing(relation_policy)
            prior = relation_policy_cursor
            policy_interface_gap(prior,obs,decision,relations)
        end
        if !isnothing(policy_gap) && isnothing(relations.restart)
            alternatives = filter(p->p !== relation_policy_cursor.policy,knowledge.policies)
            relation_policy = relation_policy_choice(alternatives,nothing,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers)
        end
        policy_yield = !isnothing(policy_experiment_after) && !isnothing(relation_policy) &&
            isnothing(relation_policy_cursor)
        comparison_context = isnothing(effect_comparisons) ? nothing : (isnothing(context) ? relation_context(obs) : context)
        contrast_reader=action_comparison && !isnothing(effect_comparisons) ?
            confirmation_distinction_reader(relation_offers,rec.before_ref,entry.event["sequence"],comparison_context;compact=compact_distinction) : nothing
        comparison = isnothing(effect_comparisons) ? nothing :
            next_effect_comparison(effect_comparisons,obs,decision.groups;context=comparison_context,confirmation,
                distinction=contrast_reader,compact=compact_distinction,condition_change=()->certified_condition_change(rec.store,entry))
        endpoint = relation_tasks ? transition_experiments(relations,obs,decision,context;service,before_ref=rec.before_ref) : NamedTuple[]
        declared_proofs=dispatch_proofs(backends,obs,rec.before_ref,factor_role_memo)
        contrast_rows = filter(row->row.separation>0,decision.ranked)
        residual_observations=residual_omission_experiments ? knowledge.constructions.residual_omission_observations : nothing
        prepared_residual=residual_preparations && !isnothing(exploration_frontier) ?
            terminal_residual_omission_route(exploration_frontier,relations,obs,rec.before_ref) : nothing
        open_questions = relation_tasks ? open_effect_questions(decision,knowledge.query_feedback;
            residual_observations,prepared_residual,control_validation,confirmation_groups=confirmations.seen,confirmation) : ()
        frontier = if relation_tasks && !isnothing(exploration_frontier)
            residual_search=if residual_preparations
                observations=Dict{String,NamedTuple}()
                read_target(ref)=get!(() -> experiment_entry(rec.store,experiment_event(rec.store,ref)),observations,ref)
                current=Set(q.residual_omission_probe.scope for q in open_questions if hasproperty(q,:residual_omission_probe))
                (;knowledge,history,current,read=read_target,groups=confirmations.seen,sequences=rec.sequence_by_event,
                    before=rec.before_ref,cutoff=entry.event["sequence"],branching=residual_omission_version==4)
            end
            (;search=exploration_frontier,agenda=relations,observation=obs,decision,context,residual_search)
        end
        repair_offers=frozen || isempty(knowledge.open_repairs) ? () :
            open_repair_offers(knowledge,decision,obs,history,meters,rec.before_ref)
        spatial_offer=spatial_choice
        science_scope=(before_ref=rec.before_ref,cutoff=entry.event["sequence"],context)
        spatial_use=!relation_tasks || isnothing(spatial) || isnothing(visual) ? nothing :
            spatial_control_use(knowledge.dependencies,spatial,spatial_offer,visual.field,obs)
        construction_offers=action_comparison ? construction_observation_offers(knowledge,obs,rec.before_ref,decision.ranked) : ()
        if relation_tasks && !isempty(goal_offers)
            before_outputs=get(knowledge.access.output_events,rec.before_ref,())
            preparations=Dict{String,Truth}()
            goal_context=control_use_context(obs,live_history)
            goal_offers=map(goal_offers) do offer
                use=goal_control_use(knowledge.dependencies,offer,obs;state_history=live_history,
                    typed_observations=before_outputs,context=goal_context,preparations)
                return isnothing(use) ? offer : merge(offer,(control_use=use,))
            end
            if !isnothing(resumed_goal.offer)
                resumed=findfirst(g->g.note===resumed_goal.offer.note,goal_offers)
                use=isnothing(resumed) ? nothing : get(goal_offers[resumed],:control_use,nothing)
                if !isnothing(use)
                    filter!(g->g.note===resumed_goal.offer.note || get(get(g,:control_use,(;)),:scope,nothing)!=use.scope,
                        goal_offers)
                end
            end
        end
        receipt_goal=adopt_projected_receipts ? projected_receipt_goal(goal_cursor,item) : nothing
        window_requests=available_window_requests(rec.store,epoch.parent,
            !frozen && get(session_contract,"self_diagnosis_version",0) in (1,2,3))
        preservation=[r for r in window_requests if r["owner"]=="preservation"]
        if !isempty(preservation)
            present_context=response_digest(control_use_context(obs,live_history))
            filter!(r->r["context"]==present_context,preservation)
        end
        history_routing_version=get(session_contract,"window_history_routing_version",1)
        window_history=relation_tasks ? active_window_history_request(window_requests,relations,obs,context;
            routing_version=history_routing_version) : nothing
        arbitration = task_arbitration(item,spatial_choice,interventions,relation_offers,experiment_offers;
            contrast=contrast_rows,circuit=circuit_offers,distinguish_outputs,
            qualify=p->declared_proofs(p).admitted,assess_use=declared_proofs,evidence_frame=last(obs.frames),
            program=false,program_offers,goal_offers,continuing_contact,open_questions,repair_offers,
            conditional=!isnothing(goal_cursor) || !isnothing(item.follow) ||
                get(something(policy_note,Dict()),"status",nothing) == "ready",
            object_probes,policy=isnothing(relation_policy) ? nothing : relation_policy.proposal,
            continuing_policy=!isnothing(relation_policy_cursor) && isnothing(policy_gap),policy_yield,frontier,confirmation,
            comparison,endpoint,service,science_scope,qualify_control_uses=relation_tasks,spatial_use,
            control_index=scoped_control_ranking ? knowledge.dependencies : nothing,
            literal_worker=get(backends,"factor_kernel",nothing),literal_available=relation_tasks ? obs.available_actions : nothing,
            receipt_goal,projected_predecessor=!frozen && projected_distinction_version>=3 ? rec.before_ref : nothing,
            compatible_service_votes,receipt_frontier_routes,action_comparison,compact_distinction,action_tradeoffs=action_comparison_version>=2,
            protect_opportunities=action_comparison && action_comparison_version==3,remaining_actions=remaining,
            joint_service=!frozen && revision_service_version>=3,
            control_collection,construction_offers,window_history,preservation,preservation_feedback_version,
            coverage_service=coverage_service_version==1 && !frozen,experiment_deadline_version)
        arbitration = attach_phase_response(arbitration,phase_reader)
        output_distinctions=something(arbitration.output_distinctions,(;compared=Dict(),prepared=Dict(),sources=Dict()))
        prediction_started = time_ns()
        selected = arbitration.choice
        if !isnothing(comparison) && selected.action != comparison.action
            comparison = nothing
        end
        certified_repeat = !isnothing(confirmation) && selected.action == confirmation.action ? confirmation : nothing
        comparison_task = isnothing(comparison) ? nothing : comparison_record(comparison,obs)
        program_selected = !isnothing(arbitration.program_offer)
        goal_selected = !isnothing(arbitration.goal_offer)
        shared_branches = if !goal_selected && !isnothing(goal_cursor) && :base in arbitration.sources &&
                selected.action==item.action && hasproperty(item,:projected_choices)
            item.projected_choices
        end
        learned_preparation=nothing
        if goal_selected
            g = arbitration.goal_offer
            # An experimental route may accompany a base command. Its
            # disjunction must not replace the base owner's selected ports.
            if !(hasproperty(g,:effect_cursor) && selected.source==:base && selected.control)
                item=g.item
            end
            policy_note,goal_cursor = g.note,g.cursor
            haskey(g.note,"goal_plan") && (learned_preparation=g.preparation)
            hasproperty(g,:repair_cursor) && (program_cursor = g.repair_cursor)
        end
        if program_selected
            p = arbitration.program_offer
            item,program_note,program_cursor,program_forecast,program_attempt = p.item,p.note,p.cursor,p.forecast,p.attempt
            if hasproperty(item,:program_numeric_probe)
                program_note["numeric_step"] = program_numeric_contract(item,rec.before_ref)
            end
            if !isnothing(program_forecast)
                if hasproperty(program_forecast,:contact_target) && !(selected.source==:spatial && !isnothing(arbitration.control_use))
                    spatial_choice = nothing
                end
                if !goal_selected
                    goal_cursor = nothing
                    policy_note = nothing
                end
            end
        end
        relation_choice = selected.source == :frontier ? arbitration.frontier_task : arbitration.relation_offer
        if selected.action != item.action || (!program_selected && !goal_selected && selected.source != :base)
            choice = findfirst(row->row.action == selected.action,decision.ranked)
            if isnothing(choice)
                push!(decision.ranked,decision.evaluate_action(selected.action))
                sort!(decision.ranked;by=row->row.rank,alg=Base.Sort.MergeSort)
                choice = findfirst(row->row.action == selected.action,decision.ranked)
            end
            item = merge(decision.ranked[choice],(reason=selected.reason,))
        end
        if !isnothing(spatial_choice) && selected.action != Dict("id"=>spatial_choice.id)
            spatial_choice = nothing
        end
        if !goal_selected && (:base ∉ arbitration.sources || !isnothing(projected_distinction_marker(policy_note)))
            policy_note = nothing
            goal_cursor = nothing
        end
        if !isnothing(goal_cursor) && !isnothing(shared_branches)
            # A different owner may dispatch the same command. Its own
            # prediction cannot stand in for the policy's complete branches.
            item=merge(item,(projected_choices=shared_branches,))
        end
        experiment = arbitration.experiment_offer
        intervention = arbitration.intervention_offer
        object_probes && (intervention = executed_intervention(intervention,click_scene,item.action))
        intervention_goal = isnothing(intervention) ? nothing : intervention.goal
        (:relation_policy in arbitration.sources) || (relation_policy = nothing)
        circuit_index = findfirst(c->c.action==selected.action,circuit_offers)
        circuit_offer = isnothing(circuit_index) ? nothing : circuit_offers[circuit_index]
        served_circuit = !isnothing(circuit_offer) && any(p->p.source==:circuit && p.action==selected.action &&
            p.question in arbitration.served && !hasproperty(p,:output_distinction),arbitration.candidates)
        relation_proposal = if relation_tasks
            if !isnothing(relation_policy)
                relation_policy.proposal
            elseif served_circuit && arbitration.choice.source==:circuit && !hasproperty(selected,:output_distinction)
                circuit_offer
            elseif !isnothing(relation_choice) && relation_choice.action == selected.action
                relation_choice
            else
                tests = isnothing(intervention) ? nothing : get(intervention,:tests,nothing)
                isnothing(tests) && (tests = prepare_relation_tests(relations,context,obs,decision.groups,
                    item.action;meters,condition_view))
                isempty(tests) ? nothing : (action=item.action,intent=:apply_relation,tests,reads=String[],obligation=nothing)
            end
        end
        required_endpoint=selected.source==:public_goal && endpoint_preparation_note(policy_note)
        if relation_tasks
            relation_proposal = bind_transition_trials(relations,relation_proposal,obs,item.action,decision.groups;
                context,before_ref=rec.before_ref,required_endpoint=required_endpoint || :endpoint in arbitration.sources)
        end
        relation_proposal = bind_relation_reads(relations,relation_proposal,obs,item.action)
        frontier_preparation_proposal=!receipt_frontier_routes && hasproperty(arbitration.frontier_task,:route) &&
            (!hasproperty(relation_proposal,:route) || arbitration.frontier_task.route isa FrontierBranchRoute) ?
            arbitration.frontier_task : nothing
        checked = isnothing(relation_proposal) ? (role=nothing,resource=nothing) : declared_proofs(relation_proposal)
        role_proof,resource_proof = checked.role,checked.resource
        relation_task = isnothing(relation_proposal) ? nothing : relation_task_record(relation_proposal)
        task = advancement_task(learned_goal,visual,spatial,obs,spatial_choice)
        policy_task = policy_task_record(selected_policy,learned_goal,spatial_choice)
        isnothing(policy_task) || (policy_task = merge(policy_task,(use_scope=policy_scope,)))
        plan_reads = isnothing(goal_cursor) ? String[] : reduce(vcat,
            (recovery_reads(rec,model) for model in knowledge.active if haskey(goal_cursor.node.dependencies,model.rule.id));
            init=String[])
        effect_cursor=goal_selected ? get(arbitration.goal_offer,:effect_cursor,nothing) : nothing
        if !isnothing(effect_cursor)
            for model in knowledge.active
                haskey(effect_cursor.node.dependencies,model.rule.id) && append!(plan_reads,recovery_reads(rec,model))
            end
            append!(plan_reads,projected_receipt_dependencies(effect_cursor.node.dependencies))
            for alternative in get(arbitration.goal_offer.item,:projected_choices,())
                append!(plan_reads,alternative.contract.coverage.reads)
            end
        end
        reviews=[it.successor_review for it in decision.ranked if !isnothing(it.successor_review)]
        for review in reviews
            union!(plan_reads,projection_review_reads(review))
        end
        if !isnothing(goal_cursor) && qualify_projected_effects
            for ref in keys(goal_cursor.node.dependencies)
                event=something(projected_refutation_event(ref),ref)
                haskey(knowledge.projections.abstraction_trials,event) && push!(plan_reads,event)
            end
            trace=isnothing(learned_preparation) ? projected_trace(goal_cursor) : policy_note["steps"]
            projected_support_reads!(plan_reads,trace)
            # A suffix can acquire new witnesses for the same visible classes.
            # Retain both the original proof and the current dispatch evidence.
            branches=get(item,:projected_choices,())
            if any(b->hasproperty(get(b.contract,:receipt_successor,nothing),:partition),branches)
                for branch in branches
                    append!(plan_reads,branch.contract.coverage.reads)
                end
                if !isnothing(policy_note) && !haskey(policy_note,"projected_choices")
                    policy_note["projected_choices"]=[projection_record(b.contract,last(obs.frames)) for b in branches]
                end
            end
            if !isnothing(policy_note)
                policy_note["projected_state"]=goal_cursor.state
                policy_note["projected_steps_sha256"]=semantic_hash(trace)
                hasproperty(selected,:receipt_goal) && (policy_note["receipt_goal"]=selected.receipt_goal)
            end
        end
        isnothing(live_history) || append!(plan_reads,live_history.reads)
        experiment_sources=get(output_distinctions.sources,action_key(item.action),())
        for source in experiment_sources
            union!(plan_reads,source.reads)
        end
        if any(p->p.action==item.action && p.question in arbitration.served && hasproperty(p,:output_distinction),
                arbitration.candidates)
            evidence=output_distinctions.compared[action_key(item.action)].conditions
            union!(plan_reads,evidence.weight_events)
        end
        for p in arbitration.candidates
            p.source==:relation && p.action==item.action && p.question in arbitration.served || continue
            if p.reason in ("distinguish_changed_context","test_context_suffix","test_context_transfer","test_conditional_history")
                union!(plan_reads,last(p.subject).reads)
            elseif p.reason=="prepare_history_response"
                union!(plan_reads,history_preparation_reads(last(p.subject),rec.before_ref))
            end
        end
        isnothing(task) || append!(plan_reads,task.reads)
        isnothing(policy_task) || append!(plan_reads,policy_task.reads)
        isnothing(intervention_goal) || append!(plan_reads,intervention_goal.reads)
        if !isnothing(experiment)
            for d in experiment.duties
                purpose=get(d.proposal,:obligation,nothing)
                isnothing(purpose) || push!(plan_reads,purpose.baseline_event)
            end
        end
        for binding in arbitration.program_binding_offers
            union!(plan_reads,binding.note["event_reads"])
        end
        isnothing(policy_counterexample) || push!(plan_reads,policy_counterexample.event)
        isnothing(policy_note) || append!(plan_reads,get(policy_note,"event_reads",String[]))
        policy_yield && push!(plan_reads,policy_experiment_after)
        if program_selected
            program = program_cursor.program
            append!(plan_reads,program.sources)
            isnothing(program.available_after) || push!(plan_reads,program.available_after)
            interface=get(program_note,"interface_read",nothing)
            if !isnothing(interface)
                union!(plan_reads,interface.reads)
                if !isnothing(interface.confirmation)
                    push!(plan_reads,interface.confirmation.event)
                    hasproperty(interface.confirmation,:recovered_at) && push!(plan_reads,interface.confirmation.recovered_at)
                end
            end
            application = something(get(item,:program_application,nothing),(;))
            for channel in (:shared_inputs,:shared_roles)
                for r in get(application,channel,())
                    push!(plan_reads,r.event)
                    hasproperty(r,:recovered_at) && push!(plan_reads,r.recovered_at)
                end
            end
            for r in values(get(application,:inputs,Dict()))
                hasproperty(r,:recovered_at) && append!(plan_reads,[r.event,r.recovered_at])
            end
            role=get(program_note,"command_role_read",nothing)
            isnothing(role) || append!(plan_reads,[role.before,role.event])
            numeric_program_step = get(program_note,"numeric_step",nothing)
            if !isnothing(numeric_program_step)
                append!(plan_reads,numeric_program_step.reads)
            end
            if !isnothing(program_forecast)
                if hasproperty(program_forecast,:regression)
                    append!(plan_reads,program_forecast.regression.reads)
                end
                for step in program_forecast.path
                    append!(plan_reads,recovery_reads(rec,step.item.chosen.model))
                    append!(plan_reads,step.item.projection_contract.reads)
                    append!(plan_reads,step.successor.coverage.reads)
                    for proof in projected_effect_proofs(step.item.chosen)
                        push!(plan_reads,proof.control_validation.event)
                    end
                end
                if !isnothing(program_forecast.continuation)
                    projected_support_reads!(plan_reads,program_forecast.continuation)
                    rules = Set(step["rule"] for step in program_forecast.continuation)
                    for model in knowledge.active
                        model.rule.id in rules && append!(plan_reads,recovery_reads(rec,model))
                    end
                end
            end
        end
        projected = item.projection_contract
        projection_choice = item.chosen
        if isnothing(projected) && !isnothing(item.projection_probe)
            projection_choice,projected = item.projection_probe
        elseif isnothing(projected) && isnothing(get(item,:successor_review,nothing)) && !isnothing(projection_choice) &&
                (composing || !isnothing(spatial) || programs_pending)
            projected = projected_contract(knowledge.projections,projection_choice,last(obs.frames),history;action=item.action,public_input=obs)
            if effect_evidence.review_successors && projection_allowed(projected;require_actions=true)
                source=ProjectedState(last(obs.frames),sort(obs.available_actions),history)
                refuted=disproved_projection(knowledge.projections,obs,source,action_key(item.action),projected.rule,
                    projected.mechanism,projected.frame;next_actions=projected.coverage.next_actions,
                    state_history=live_history,verified=true)
                isnothing(refuted) || (projected=nothing)
            end
        end
        if !isnothing(projected)
            observable_successors && (projected=merge(projected,(observable_successor_version=1,)))
            append!(plan_reads,[projected.training;projected.reads])
            (hasproperty(projected,:receipt_successor) || hasproperty(projected,:successor_review)) &&
                append!(plan_reads,projected.coverage.reads)
        end
        control_collection && (item=control_observation_forecasts(item,arbitration.control_offers))
        residual_omissions && (item=freeze_residual_omissions(item,knowledge,obs,decision.groups))
        compare_parent_predictions && (item=freeze_parent_predictions(item,prediction_training))
        claims = [q for group in item.forecasts for q in group.claims]
        query_composition=append_forecast_reads!(plan_reads,claims)
        prediction = predict_public(rec,item;plan_reads,intervention_goal)
        if program_selected && hasproperty(item,:program_probe)
            prediction = freeze_program_probe(rec,item,plan_reads,prediction)
            if haskey(program_note,"numeric_step")
                prediction.payload["predicted_values"]["program-numeric-step"] = program_note["numeric_step"]
                push!(prediction.payload["query_scope"],"program-numeric-step")
                sort!(prediction.payload["query_scope"])
            end
        end
        claim_keys=if !isempty(claims)
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>"competing-effects-" * content_hash(JSON.json(sort!(unique(q.definition for q in claims)))),
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["unverified_competing_effects"]))
            end
            forecast_values=prediction.payload["predicted_values"]
            keys_for_view=prospective_effect_claim_keys(forecast_values,claims)
            freeze_effect_values!(forecast_values,item.forecasts;inline_claims=isnothing(keys_for_view))
            prediction.payload["query_scope"] = sort!(collect(keys(forecast_values)))
            keys_for_view
        end
        isnothing(relation_task) || (prediction = relation_prediction(rec,item,prediction,relation_task;role_proof,resource_proof))
        conditional_response = isnothing(effect_comparisons) ? nothing :
            controlled_response(effect_comparisons,obs,item.action;state_history=effect_history)
        isnothing(conditional_response) || (prediction = add_response_prediction(rec,item,prediction,"controlled-response",conditional_response))
        isnothing(comparison_task) || (prediction = add_response_prediction(rec,item,prediction,"repeat-response",comparison_task))
        visual_preparation = if !isnothing(visual_ticket) && spatial_choice===visual_ticket.proposal
            visual_ticket.preparation
        end
        if !isnothing(spatial_choice)
            reads = unique([rec.before_ref;spatial_choice.reads])
            isnothing(visual_preparation) || union!(reads,visual_preparation.role_reads)
            spatial_version = "spatial-" * content_hash(JSON.json(spatial_choice))
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>spatial_version,
                    "binding"=>[], "action"=>item.action,"guard_truth"=>"unknown",
                    "query_scope"=>String[],"predicted_values"=>Dict{String,Any}(),
                    "event_reads"=>reads,"enumeration_complete"=>false,
                    "assumptions"=>[item.reason]))
            else
                prediction.payload["event_reads"] = unique([prediction.payload["event_reads"];reads])
            end
            prediction.payload["spatial_experiment"] = spatial_choice
            prediction.payload["spatial_model_version"] = spatial_version
            isnothing(visual_preparation) || (prediction.payload["visual_preparation"]=visual_preparation)
            if !isnothing(get(spatial_choice,:expected,nothing))
                prediction.payload["predicted_values"]["visual_signal"] = spatial_choice.expected
                prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
            end
        end
        id = command_id(rec.next_sequence)
        plan = selected.source == :repeat_confirmation || !isnothing(comparison) || composing || required_endpoint || program_selected || goal_selected ||
            !isnothing(arbitration.control_use) || !isnothing(projected_distinction_marker(policy_note)) ||
            isnothing(config.planning) || isnothing(item.follow) ? nothing :
            propose_condition_plan(item,id)
        if !isnothing(plan)
            policy_note = Dict("operation"=>"freeze_projected_policy","status"=>"ready",
                "goal"=>"observed_condition_then_bound_effect","first"=>item.action,
                "next"=>plan.target.action,"dependencies"=>plan.policy.dependencies)
        end
        finished_decision = time_ns()
        timing_seconds = (observation=(ranking_started-decision_started)/1e9,
            action_ranking=(spatial_started-ranking_started)/1e9,
            goal_and_spatial_planning=(programs_started-spatial_started)/1e9,
            program_selection=(tasks_started-programs_started)/1e9,
            task_arbitration=(prediction_started-tasks_started)/1e9,
            action_binding_and_prediction=(finished_decision-prediction_started)/1e9)
        decision_record = Dict("command_id"=>id,"before_ref"=>rec.before_ref,"action"=>item.action,
            "query_composition"=>query_composition,
            "reason"=>item.reason,"tried_after_previous"=>get(attempts,action_key(item.action),0),
            "decision_seconds"=>(finished_decision-decision_started)/1e9,
            "confirmed_to_decision_seconds"=>(finished_decision-ready_at)/1e9,
            "timing_seconds"=>timing_seconds,
            "candidates"=>[Dict("action"=>x.action,"reason"=>x.reason,"rank"=>x.rank,
                "projected_sources"=>[(;rule=c.model.rule.id,mechanism=active_id(c.model),c.expected,
                    bindings=program_input.(c.fragments)) for c in get(x,:effect_sources,())],
                "relation_reads"=>x.relation_reads,"projection_conflicts"=>x.projection_conflicts) for x in decision.ranked],
            "coordinate_domain"=>Dict("visible_candidates"=>decision.click_count,
                "protocol_points"=>6 in obs.available_actions ? 4096 : 0,
                "attempted"=>sum(key[1] == 6 for key in keys(attempts);init=0)))
        if !isnothing(startup_measurement) && rec.ordinary_sent==0 && entry.event["before_ref"]===nothing
            decision_record["online_startup"]=startup_measurement
        end
        isempty(reviews) || (decision_record["projected_successor_reviews"]=reviews)
        isnothing(public_goal_bindings) || (decision_record["public_goal_bindings"]=public_goal_bindings)
        if recursive_discovery_version>=1 && !frozen
            decision_record["recursive_discovery_version"]=recursive_discovery_version
            candidates=discovery_offers(arbitration,goal_offers)
            isempty(candidates) || (decision_record["discovery_offers"]=candidates)
        end
        obligations=get(decision,:discovery_obligations,())
        if recursive_discovery_version>=4 && !isempty(obligations)
            filter!(r->get(r,:kind,nothing)!=:family_control || haskey(arbitration.planning_proofs,r.projection),obligations)
        end
        isempty(obligations) || (decision_record["discovery_obligations"]=obligations)
        isempty(query_obligations) || (decision_record["abstract_query_obligations"]=unique(query_obligations))
        if relation_tasks
            decision_record["context_coverage"] = frozen_context_coverage(exploration_frontier,relations,obs)
            action_domain_version==1 && (decision_record["action_domain_coverage_version"]=1)
            history_prediction = freeze_history_prediction(responses,relations,context,item.action,rec.before_ref,id;
                selected_ticket=history_dispatch_ticket(arbitration))
            isnothing(history_prediction) || (decision_record["history_prediction"] = history_prediction)
        end
        if !isnothing(click_sites)
            coverage=get(decision_record,"context_coverage",nothing)
            prior_actions=isnothing(coverage) ? nothing : coverage.previous
            decision_record["click_binding_domain"]=frozen_click_domain(obs,click_sites,rec.before_ref,item.action,prior_actions)
        end
        if !isempty(shared_goals)
            alternatives=NamedTuple[]
            for offered in goal_offers
                goal_info=get(offered.note,"goal",nothing)
                goal_info isa AbstractDict && get(goal_info,"relation",nothing)=="public_advancement" || continue
                push!(alternatives,(;definition=goal_info["definition"],kind=:atom,action=offered.item.action,
                    operation=offered.note["operation"],reads=get(offered.note,"event_reads",String[])))
            end
            for offered in program_offers
                goal_info=get(something(offered.forecast,(;)),:public_goal,nothing)
                isnothing(goal_info) && continue
                push!(alternatives,(;definition=goal_info.definition,kind=:program,action=offered.item.action,
                    operation=offered.forecast.contract,program=offered.cursor.program.definition,reads=offered.forecast.regression.reads))
            end
            decision_record["goal_producers"]=(;before_ref=rec.before_ref,goals=goal_query_record.(shared_goals),alternatives)
        end
        if !isnothing(live_history)
            decision_record["state_definition"] = live_history
        end
        decision_record["adopted_proofs"] = adopted_control_proofs(selected,item,rec.before_ref,policy_note,relation_task)
        if relation_tasks && effect_dependency_version>=5
            primary=frozen_effect_primary(decision_record["adopted_proofs"],claims)
            isnothing(primary) || (decision_record["effect_control_primary"]=primary)
        end
        if alternate_effect_controls
            alternatives=frozen_effect_alternatives(decision_record["adopted_proofs"],claims,knowledge.query_feedback,
                confirmations.seen;preserve_joint_ports=effect_dependency_version>=6,
                include_planned_control=effect_dependency_version>=7)
            isempty(alternatives) || (decision_record["effect_control_alternatives"]=alternatives)
        end
        if !frozen && has_pending_effect_choices(knowledge.dependencies)
            decision_record["effect_choice_context"]=decision.effect_choice_context
            rechecks=sort!(collect(Iterators.flatten(p.effect_rechecks for p in decision.ranked));by=r->r.impact)
            if effect_choice_version>=4
                rechecks=freeze_effect_choice_adoptions(knowledge.dependencies,rechecks,item.action,
                    decision_record["adopted_proofs"],claims)
            end
            isempty(rechecks) || (decision_record["effect_choice_rechecks"]=rechecks)
        end
        if !isempty(decision_record["adopted_proofs"])
            isnothing(prediction) && error("Adopted control has no frozen prediction")
            for proof in decision_record["adopted_proofs"]
                prediction.payload["predicted_values"]["control-proof-" * proof.query_ref] = proof
                hasproperty(proof,:control_validation) &&
                    union!(prediction.payload["event_reads"],[proof.control_validation.event])
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        if relation_tasks && haskey(backends,"circuit_query")
            design_key=action_key(item.action)
            selected_designs=haskey(output_distinctions.prepared,design_key) ? output_distinctions.prepared : circuit_designs
            control=(;choice=selected,proofs=decision_record["adopted_proofs"],program=program_note,
                preparation=get(selected,:preparation_probe,nothing))
            circuit_prediction = freeze_circuit_prediction(responses,relations,context,decision,item,
                backends["circuit_query"],rec.before_ref,id,selected_designs;
                preference=get(selected,:output_distinction,nothing),control,experiment_sources,
                change_process=circuit_change_process(config),public_output_contract)
            isnothing(circuit_prediction) || (decision_record["circuit_prediction"] = circuit_prediction)
            isempty(experiment_sources) || (decision_record["control_experiment_sources"] = experiment_sources)
        end
        spatial_probe=isnothing(spatial_offer) || item.action!=Dict("id"=>spatial_offer.id) ? nothing :
            spatial_probe_contract(spatial,spatial_offer,obs,rec.before_ref)
        frozen_controls=control_collection ? freeze_control_uses(arbitration.control_offers,item,rec.before_ref,
            entry.event["sequence"],relation_task) : nothing
        control_use=control_collection ? nothing :
            freeze_control_use(arbitration.control_use,selected,item,rec.before_ref,entry.event["sequence"],relation_task)
        prefix_queries=freeze_prefix_responses(rec.store,relations,experiment,item,obs,rec.before_ref;cell=live_history)
        contracts = freeze_question_contracts(arbitration,item,rec.before_ref,decision_record["adopted_proofs"],relation_task;
            circuit=get(decision_record,"circuit_prediction",nothing),history=get(decision_record,"history_prediction",nothing),
            program_numeric=isnothing(program_note) ? nothing : get(program_note,"numeric_step",nothing),spatial_probe,prefix_queries,control_use,
            control_uses_by_question=control_collection ? frozen_controls.uses : nothing,history_projection_version)
        if !isempty(contracts)
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}("model_version"=>"public-question",
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["open_public_question"]))
            end
            if hasproperty(resumed_goal,:live)
                # A continuation was evaluated during arbitration even when
                # another owner ultimately dispatched a different command.
                reviewed=projected_support_reads!(prediction.payload["event_reads"],resumed_goal.offer.note["steps"])
                unique!(append_live_projection_reads!(reviewed,resumed_goal.live))
            end
            for key in ("circuit_prediction","history_prediction")
                haskey(decision_record,key) || continue
                prediction.payload["predicted_values"][key] = decision_record[key].digest
            end
            frozen_circuit=get(decision_record,"circuit_prediction",nothing)
            if !isnothing(frozen_circuit)
                union!(prediction.payload["event_reads"],get(frozen_circuit,:effect_history,()))
                output=get(frozen_circuit,:output_abstraction,nothing)
                isnothing(output) || union!(prediction.payload["event_reads"],[s.event for s in get(output,:lineage,())])
            end
            for id in sort!(collect(keys(arbitration.scientific_readers)))
                union!(prediction.payload["event_reads"],arbitration.scientific_readers[id].reads)
            end
            union!(prediction.payload["event_reads"],arbitration.control_rank_reads)
            for row in get(decision_record,"effect_choice_rechecks",())
                revisions=hasproperty(row,:use) ? get(row.use,:recomputations,()) : (get(row,:recomputation,nothing),)
                union!(prediction.payload["event_reads"],(r.event for r in revisions if !isnothing(r)))
            end
            for c in contracts
                prediction.payload["predicted_values"]["question-" * c.question] = c
                if hasproperty(c,:capability)
                    # With no single forecast a relation can create the
                    # prediction first, with only that relation's own reads.
                    union!(prediction.payload["event_reads"],effect_preparation_reads(c.capability))
                    hasproperty(c.capability,:route) && union!(prediction.payload["event_reads"],plan_reads)
                end
                q=get(c,:public_query,nothing)
                if get(something(q,(;)),:kind,nothing)==:phase_response_contrast
                    union!(prediction.payload["event_reads"],(ref for s in q.sources for ref in (s.before,s.event)))
                end
                hasproperty(c,:action_object_read) && union!(prediction.payload["event_reads"],c.action_object_read.reads)
                if hasproperty(c,:repair_probe)
                    r=c.repair_probe.request
                    union!(prediction.payload["event_reads"],[r.event,r.before])
                    for port in c.repair_probe.ports
                        union!(prediction.payload["event_reads"],port.reads)
                    end
                end
                hasproperty(c,:evidence) && union!(prediction.payload["event_reads"],c.evidence.reads)
                hasproperty(c,:spatial_probe) && union!(prediction.payload["event_reads"],c.spatial_probe.reads)
                if hasproperty(c,:control_use)
                    use=c.control_use
                    union!(prediction.payload["event_reads"],use.training)
                    isnothing(use.grant) || union!(prediction.payload["event_reads"],[use.grant.event])
                end
                hasproperty(c,:output_observation) && union!(prediction.payload["event_reads"],c.output_observation.reads)
                hasproperty(c,:construction_probe) && union!(prediction.payload["event_reads"],c.construction_probe.training)
                if hasproperty(c,:frontier_preparation)
                    union!(prediction.payload["event_reads"],frontier_preparation_reads(c.frontier_preparation))
                end
                if hasproperty(c,:prepared_residual_omission)
                    chain=c.prepared_residual_omission
                    union!(prediction.payload["event_reads"],[chain.observation],chain.executed)
                end
                if hasproperty(c,:role_binding_probe)
                    probe=c.role_binding_probe
                    union!(prediction.payload["event_reads"],probe.reads)
                    isnothing(probe.validation) || union!(prediction.payload["event_reads"],probe.validation.reads)
                    read=get(get(probe,:action_object,(;)),:read,nothing)
                    isnothing(read) || union!(prediction.payload["event_reads"],read.reads)
                end
                public_query=get(c,:public_query,nothing)
                if !isnothing(public_query) && public_query.kind==:delayed_response
                    public_query.prefix==rec.before_ref || error("Follow-up question changed its original prefix")
                    union!(prediction.payload["event_reads"],[public_query.prefix_before,public_query.prefix])
                elseif !isnothing(public_query) && public_query.kind==:history_projection
                    union!(prediction.payload["event_reads"],public_query.obligation.transfer.reads)
                elseif !isnothing(public_query) && public_query.kind in (:rebound_response,:prefix_contrast_response,:ordered_control)
                    public_query.before==rec.before_ref || error("Paired question changed its original binding")
                    union!(prediction.payload["event_reads"],public_query.reads)
                end
                if hasproperty(c,:observation) && hasproperty(c.observation,:readings)
                    union!(prediction.payload["event_reads"],c.observation.reads)
                    for m in item.meter_predictions
                        haskey(c.observation.readings,m.id) || continue
                        prediction.payload["predicted_values"]["meter-"*m.id]=m
                    end
                end
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        decision_record["question_contracts"] = contracts
        decision_record["pending_before"] = sort!(collect(keys(service.pending)))
        if !isempty(item.forecasts)
            decision_record["effect_declarations"] = claims
            if relation_tasks && get(session_contract,"construction_use_audit_version",0)==1
                decision_record["construction_use_lineage"]=freeze_construction_use_lineage(knowledge,claims)
            end
        end
        comparisons = [(;row.action,row.role_comparisons) for row in decision.ranked if !isempty(row.role_comparisons)]
        isempty(comparisons) || (decision_record["competing_bindings"] = comparisons)
        isnothing(certified_repeat) || (decision_record["repeat_confirmation"] = certified_repeat)
        isnothing(conditional_response) || (decision_record["controlled_response"] = conditional_response)
        if !isnothing(comparison_task)
            decision_record["effect_comparison"] = merge(comparison_task,(;baseline=arbitration.without_comparison.action))
        end
        isnothing(policy_note) || (decision_record["policy"] = policy_note)
        goal_recheck=public_goal_recheck(goal_pending,resumed_goal.reason,selected,rec.before_ref;review=resumed_goal)
        isnothing(goal_recheck) || (decision_record["public_goal_recheck"]=goal_recheck)
        isnothing(task) || (decision_record["relation_task"] = task)
        if relation_tasks
            decision_record["grounding_read"] = (event=knowledge.receipt.event,
                response_blob=entry.event["response_blob"])
            if served_circuit
                decision_record["circuit_experiment"] = (;circuit_offer.action,circuit_offer.information,circuit_offer.obligation,
                    without_circuit=arbitration.without_circuit.action,
                    comparison=circuit_comparison_receipt(arbitration,circuit_designs))
            end
            output_comparison=output_distinction_comparison(arbitration,output_distinctions.compared)
            isnothing(output_comparison) || (decision_record["output_distinction_comparison"]=output_comparison)
            if !isnothing(relation_comparison) && !isnothing(relation_comparison[])
                decision_record["circuit_relation_order"]=(;relation_comparison[]...,
                    designs=[circuit_designs[action_key(row.action)] for row in relation_comparison[].rows])
            end
            decision_record["task_arbitration"] = (;arbitration.choice,arbitration.baseline,arbitration.candidates,arbitration.round,
                arbitration.ready,arbitration.served,arbitration.blocked,arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_questions,
                arbitration.retired_controls,
                arbitration.history_continuations,arbitration.history_starts,arbitration.shared_context_questions,
                arbitration.branch_continuations,
                arbitration.shared_role_controls,
                program_binding_questions=[b.question for b in arbitration.program_binding_offers],arbitration.service_index,
                arbitration.scientific_questions,arbitration.literal_comparisons)
            if !frozen && recursive_discovery_version>=6
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;revision_service_version))
            end
            if compatible_service_votes
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;service_vote_version=1,arbitration.ranking_ready))
            elseif !isempty(arbitration.retired_controls)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.ranking_ready))
            end
            if phase_version>=2
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (phase_companion=get(arbitration,:phase_companion,nothing),))
            end
            if action_comparison
                compact_distinction && (decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;joint_distinction_version=compact_version)))
                # These proofs describe experimental preparations only. They do
                # not vote as qualified control consequences in arbitration.
                if !isnothing(effect_routes)
                    merge!(arbitration.planning_proofs,effect_routes.proofs)
                    decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                        (effect_route_rejections=effect_routes.rejections,))
                    rebound_preparation && (decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                        (;effect_preparation_version)))
                end
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;action_comparison_version,comparison=arbitration.action_comparison_report,arbitration.planning_proofs,
                        comparison_before=rec.before_ref,remaining_actions=remaining,arbitration.goal_rejections))
            end
            if action_comparison && !isempty(preservation)
                active=(;preservation_requests=preservation)
                preservation_feedback_version==1 && (active=merge(active,(;preservation_feedback_version)))
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],active)
                review=get(arbitration.action_comparison_report,:preservation,nothing)
                if !isnothing(review)
                    request=only(r for r in preservation if r["id"]==review.id)
                    decision_record["window_preservation"]=(;request,review,selected.question)
                end
            end
            if experiment_deadline_version==1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;experiment_deadline_version))
            end
            if coverage_service_version==1 && !frozen
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;coverage_service_version,arbitration.coverage_start))
            end
            if visual_preparation_version>=1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;arbitration.visual_continuations))
            end
            if control_collection
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;control_use_collection_version=control_collection_version,control_gaps=frozen_controls.gaps,
                        arbitration.goal_ticket_question))
            end
            if !isnothing(arbitration.history_review)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (window_history_routing_version=history_routing_version,window_history_review=arbitration.history_review))
            elseif !isnothing(arbitration.history_wait)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (window_history_routing_version=history_routing_version,window_history_wait=arbitration.history_wait))
            end
            if receipt_frontier_routes && !isempty(arbitration.frontier_routes)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (frontier_route_questions=getproperty.(arbitration.frontier_routes,:question),))
            end
            isnothing(relation_task) || (decision_record["public_relation_task"] = relation_task)
            isnothing(role_proof) || (decision_record["factor_role_proof"] = role_proof)
            isnothing(resource_proof) || (decision_record["resource_constraint_proof"] = resource_proof)
            isnothing(policy_gap) || (decision_record["relation_policy_gap"] = policy_gap)
            policy_yield && (decision_record["exploration_after_policy"] = policy_experiment_after)
        end
        if !isnothing(relation_policy)
            policy = relation_policy.cursor.policy
            decision_record["relation_policy"] = (;definition=policy.definition,
                definitions=policy.body["definitions"],policy.publication,policy.available_after,
                policy.training,structure=policy.body["structure"],branches=relation_policy.branches,
                purpose=relation_policy.cursor.purpose,
                baseline_action=arbitration.baseline.action,changed_action=item.action != arbitration.baseline.action)
        end
        isnothing(policy_task) || (decision_record["learned_policy"] = policy_task)
        isnothing(intervention) || (decision_record["intervention"] = intervention_record(intervention,rec.before_ref))
        isnothing(spatial_choice) || (decision_record["spatial_experiment"] = spatial_choice)
        isnothing(visual_preparation) || (decision_record["visual_preparation"] = visual_preparation)
        if scoped_control_ranking && !isnothing(spatial_use) && spatial_offer != spatial_choice &&
                (!isnothing(spatial_use.grant) || !isnothing(control_refutation(knowledge.dependencies,spatial_use)))
            decision_record["spatial_control_offer"] = spatial_offer
        end
        if !isnothing(spatial_baseline) && spatial_baseline != spatial_choice
            decision_record["spatial_baseline"] = spatial_baseline
        end
        isnothing(item.experiment) || (decision_record["experiment"] = item.experiment)
        if !isnothing(experiment)
            decision_record["experiment_obligation"] = merge(Base.structdiff(experiment,(;preview=nothing,duties=nothing)),
                (;duties=[(;d.question,obligation=get(d.proposal,:obligation,nothing)) for d in experiment.duties]))
        end
        isnothing(visual) || (decision_record["site_surveys"] = take_site_surveys!(visual))
        isnothing(program_note) || (decision_record["program"] = program_note)
        if !isnothing(projected)
            decision_record["projection"] = projection_record(projected,last(obs.frames))
        end
        isnothing(inflight) || (decision_record["pending_learning_job"] = basename(inflight.job))
        if !isnothing(item.chosen)
            model = item.chosen.model
            decision_record["mechanism_version"] = active_id(model)
            decision_record["binding_views"] = binding_view.(model.rule.effects)
            decision_record["condition_atoms"] = predicate_record.(model.condition.atoms)
            decision_record["relations"] = [predicate_record(p) for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate]
            relation_macros = [ref for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate for ref in inner_predicate(p).macro_refs]
            decision_record["definition_refs"] = unique([model.rule.references;relation_macros])
        end
        if program_selected
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);program_cursor.program.definition])
        end
        if !isnothing(policy_task)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                policy_task.definition])
        end
        if !isnothing(relation_policy)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                relation_policy.cursor.policy.body["definitions"]])
        end
        if !isnothing(policy_counterexample)
            decision_record["policy_counterexample"] = policy_counterexample
            policy_counterexample = nothing
        end
        diagnosis_request=active_window_construction_request(window_requests,knowledge,obs)
        isnothing(diagnosis_request) || (decision_record["window_construction_request"]=diagnosis_request)
        action_object_contract_version>=5 && (decision_record["action_object_contract_version"]=action_object_contract_version)
        action_object_stability_version==1 && (decision_record["action_object_stability_version"]=1)
        history_input_carrier_version==2 && (decision_record["history_input_carrier_version"]=2)
        history_projection_version>=1 && (decision_record["history_projection_version"]=history_projection_version)
        receipt_endpoint_reuse_version!=0 && (decision_record["receipt_endpoint_reuse_version"]=receipt_endpoint_reuse_version)
        # The isolated probe path above has its own independent dispatch.
        # Never publish an ordinary decision built before a pending fit.
        state = current_state()
        if !isempty(intervention_closure.unfinished)
            resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
            continue
        end
        concerns=union(Set(arbitration.ranking_ready),arbitration.served)
        grants=sort!(unique([(p.control_use.scope,p.control_use.grant) for p in arbitration.candidates
            if p.ready && p.question in concerns && hasproperty(p,:control_use) && p.control_use.mode==:adopt]))
        changed=false
        for (scope,grant) in grants
            live=active_control_grant(knowledge.dependencies,scope)
            !isnothing(live) && live.id==grant && continue
            stale=(;before=rec.before_ref,scope,grant)
            stale in withdrawn_before_dispatch && error("Arbitration regenerated a withdrawn qualification")
            push!(withdrawn_before_dispatch,stale)
            changed=true
        end
        changed && continue
        isempty(withdrawn_before_dispatch) || (decision_record["withdrawn_before_dispatch"]=copy(withdrawn_before_dispatch))
        empty!(withdrawn_before_dispatch)
        scalar_work_version>0 && (decision_record["scalar_work"]=decision.scalar_work)
        decision_digest = write_public_decision(rec.store,id * ".json",decision_record)
        stored_prediction=compact_effect_prediction(prediction,get(decision_record,"effect_declarations",()),decision_digest;claim_keys)
        receipt = receipt_dispatch_inputs(decision_record,decision_digest,rec.before_ref,prediction,arbitration.choice)
        cognitive_independence=nothing
        dispatch_scope=(;before=rec.before_ref,command=action_key(item.action),remaining,grants)
        decision_input = (;groups=decision.groups,ranked=[(;p.action) for p in decision.ranked],state_history=live_history)
        service_ticket = (;receipt.choice,arbitration.round,arbitration.ready,arbitration.served,arbitration.blocked,
            arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_bindings,
            arbitration.program_binding_offers,arbitration.scientific_readers,arbitration.retired_controls,contracts)
        ticket = (;kind=:action,before=rec.before_ref,item=receipt_action_item(item;contracts),program_selected,program_attempt,relation_policy,
        receipt.decision_record,receipt.decision_sha256,receipt.fit_format,receipt.window_history_request,
        receipt.window_history_wait,confirmation,
        certified_repeat,comparison,experiment,intervention,spatial_choice,visual_ticket,
        relation_proposal,frontier_preparation_proposal,frontier_routes=arbitration.frontier_routes,
        policy_gap,projected,projection_choice,program_note,program_forecast,
        contact_domain,plan,policy_note,goal_cursor,learned_preparation,policy_task,comparison_context,
        control_use_collection_version=control_collection_version,goal_ticket_question=arbitration.goal_ticket_question,
        conditional_response,effect_history,receipt.read_events,task,learn_circuit_output,residual_omission_experiments,
            stationary_spatial_effects,joint_control_receipt,track_joint_validation=effect_dependency_version==8,
            learn_projected_changes=projected_distinction_version>=5,
            history_protocol_learning=get(session_contract,"history_protocol_learning_version",0),
            effect_read_grouping=get(session_contract,"effect_read_grouping_version",0)==1,
            decision=decision_input,action_object_contract_version,action_object_stability_version,visual_preparation_version,
            arbitration=service_ticket,cognitive_independence,dispatch_scope)
        joint_goal_plans && (ticket=merge(ticket,(;joint_goal_plans)))
        if goal_selected && hasproperty(arbitration.goal_offer,:effect_cursor)
            ticket=merge(ticket,(;effect_cursor))
        end
        checkpoint(entry,ticket)
        settled = dispatch_cognitive_action!(rec,entry,state,ticket,stored_prediction,config,responses,backends;
            frozen,commit=commit_intervention)
        isnothing(settled) && break
        (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
        spatial_origin,consumed_depth) = settled
        resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;except=entry.event["event_id"])
        ready_at = time_ns()
        if !frozen && isnothing(inflight)
            count_for_batch = config.learning["batch_confirmed_events"]
            prepared = nothing
            if !isnothing(pending_synthesis) && istaskdone(pending_synthesis.task)
                proposal = fetch(pending_synthesis.task)
                if !isnothing(proposal)
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,
                        pending_synthesis.agenda;entries=pending_synthesis.entries,
                        completed=submitted_policies,proposal,live_agenda=relations)
                end
                pending_synthesis = nothing
            end
            if isnothing(prepared) && isnothing(pending_synthesis) && sequence_enabled &&
                    relation_tasks && last_job != :policy && count-last_relation_policy_check >= count_for_batch
                if haskey(backends,"policy_synthesis")
                    worker = backends["policy_synthesis"]
                    known = Set{String}(policy.body["scope"] for policy in knowledge.policies
                        if haskey(policy.body,"tree"))
                    inputs = freeze_policy_inputs(relations,sequence_events)
                    snapshot = rec.before_ref
                    source = (;inputs...,known,snapshot)
                    save_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",snapshot*".json"),source)
                    pending_synthesis = start_policy_synthesis(source,worker)
                else
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,relations;
                        entries=sequence_events,completed=submitted_policies)
                end
                last_relation_policy_check = count
            end
            if isnothing(prepared) && sequence_enabled && relation_goals && !isnothing(visual) && policy_needs_review
                prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,visual;
                    completed=submitted_policies)
                policy_needs_review = false
            end
            if !isnothing(prepared)
                push!(submitted_policies,prepared.key)
                last_job = :policy
            end
            if isnothing(prepared) && sequence_enabled && last_job == :effect &&
                    count-last_sequence_check >= count_for_batch
                closed = compile_sequence_corpus([sequence_events];observations=knowledge.observations,
                    close_revisits=true)
                last_sequence_check = count
                corpus = next_program_corpus(closed,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
                if !isnothing(corpus) && !isempty(corpus.programs) && program_corpus_key(corpus) ∉ submitted_programs
                    prepared = prepare_program_learning!(knowledge,config,rec.store,repo_root,corpus)
                    push!(submitted_programs,prepared.key)
                    last_job = :program
                end
            end
            if isnothing(prepared) && last_job != :relation
                prepared = prepare_relation_learning!(knowledge,config,rec.store,repo_root)
                isnothing(prepared) || (last_job = :relation)
            end
            if isnothing(prepared) && length(pairs) >= count_for_batch
                batch = pairs[1:count_for_batch]
                deleteat!(pairs,1:count_for_batch)
                prepared = prepare_effect_learning!(knowledge,config,rec.store,batch,repo_root)
                last_job = :effect
            end
            if !isnothing(prepared)
                job = (; kind=last_job, job=prepared.job, prepared)
                if background
                    save_learning_input(rec.store,joinpath(job.job,"frozen-consumer.json"),
                        (;job.kind,manifest=content_hash(read(joinpath(job.job,"input","manifest.json"))),
                        input=Base.structdiff(prepared,(;job=nothing))))
                    inflight = job
                else
                    status = wait_worker(job.job,store_path(rec.store))
                    collect_online_job!(knowledge,config,rec,job,status,publications,program_jobs,completed_cohorts;
                        live_agenda=relations)
                end
            end
        end
    end
    resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
    checkpoint(entry)
    stop_reason = rec.frozen ? "session_quarantined" : !public_budget_available(rec) ? "public_action_limit" : "online_loop_stopped"
    persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,stop_reason;status=:blocked))
    if !isnothing(spatial) && !rec.frozen && !isnothing(rec.card_id)
        close_scorecard!(rec)
    end
    implicit_terminal_defer = !haskey(config.learning,"background_search") && isnothing(rec.limit) &&
        rec.observation.state in ("WIN","GAME_OVER")
    defer_tail = !frozen && (background || rec.frozen || implicit_terminal_defer)
    if !rec.frozen && !isnothing(inflight) &&
            (!defer_tail || isfile(joinpath(inflight.job,"worker-status.json")))
        status = wait_worker(inflight.job,store_path(rec.store))
        collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
            live_agenda=relations)
        inflight = nothing
    end
    final = defer_tail ? (;publications=String[],pending=summarize_learning!(rec.store)) :
        finalize_learning!(knowledge,config,rec.store,pairs,repo_root;frozen)
    append!(publications,final.publications)
    sequence = nothing
    if sequence_enabled && !rec.frozen
        episodes = [sequence_events]
        corpus = compile_sequence_corpus(episodes;observations=knowledge.observations,close_revisits=true)
        artifact = store_path(rec.store,"learning","sequence-corpus.json")
        compiled = persist_sequence_corpus(episodes,artifact;corpus)
        tail = defer_tail ? nothing : next_program_corpus(corpus,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
        if !isnothing(tail) && !isempty(tail.programs) && program_corpus_key(tail) ∉ submitted_programs
            searched = train_program_corpus!(knowledge,config,rec.store,repo_root,tail;available_after=rec.before_ref)
            push!(program_jobs,searched)
            haskey(searched,"publication") && push!(publications,searched["publication"])
        end
        discovery_pending = defer_tail && !isempty(corpus.scopes)
        cohorts = discovery_pending ? Dict("discovery"=>"deferred","cutoff"=>rec.before_ref,
            "source_events"=>[item.event["event_id"] for item in sequence_events],"unsubmitted"=>nothing) :
            program_cohort_ledger(rec.store,corpus)
        atomic_json(store_path(rec.store,"learning","program-cohorts.json"),cohorts)
        sequence = merge(compiled,(search=isempty(program_jobs) ? nothing : last(program_jobs),jobs=program_jobs,
            pending_cohort_discovery=discovery_pending,unsubmitted_cohorts=cohorts["unsubmitted"]))
    end
    if defer_tail
        # Recovery can rebuild pending cohorts from the confirmed receipt ledger.
        if !isnothing(pending_synthesis)
            save_learning_input(rec.store,store_path(rec.store,"learning","deferred-policy-input.json"),
                (;pending_synthesis.agenda,pending_synthesis.entries,submitted=copy(submitted_policies)))
        end
        atomic_json(store_path(rec.store,"learning","deferred-tail.json"),(;
            status="deferred",reason=stop_reason,event=rec.before_ref,public_state=rec.observation.state,
            quarantined=rec.frozen,pending_events=final.pending,jobs=pending_learning_work(rec.store),
            pending_policy=!isnothing(pending_synthesis),
            pending_cohort_discovery=!isnothing(sequence) && sequence.pending_cohort_discovery,
            unsubmitted_cohorts=isnothing(sequence) ? 0 : sequence.unsubmitted_cohorts,
            sequence_sources=sequence_enabled ? [item.event["event_id"] for item in sequence_events] : String[]))
    end
    after_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    after_version == frozen_version || error("Frozen evaluation changed the mechanism")
    if frozen
        current = read_published_stitch(store_path(rec.store,"publication"))
        (isnothing(current) ? nothing : current.publication) ==
            (isnothing(frozen_publication) ? nothing : frozen_publication.publication) ||
            error("Frozen evaluation changed the publication")
    end
    projection_scopes = frozen ? length(knowledge.projections.scopes) :
        persist_projection_scopes!(rec.store,knowledge.projections)
    checkpoint(entry;diagnosis_final=true)
    outcome = (; actions=count, publications, state=rec.observation.state, models=length(knowledge.active),
        levels_completed=rec.observation.levels_completed, win_levels=rec.observation.win_levels,
        frozen_before=frozen_version, frozen_after=after_version, consumed_definition_depth=consumed_depth,
        pending_learning_events=final.pending,pending_program_jobs=pending_program_jobs(rec.store),
        projection_scopes,sequence,effect_confirmations=(groups=length(confirmations.groups),
            completed=Base.count(g->g.status == :completed,values(confirmations.groups)),
            unfinished=Base.count(g->g.status != :completed,values(confirmations.groups))))
    composing || return outcome
    truth = isnothing(goal) ? unknown_truth : goal_truth(goal,last(rec.observation.frames))
    return merge(outcome,(goal=truth == proven ? "observed" : truth == disproven ? "not_reached" : "unknown",))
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
            push!(history,action["id"])
            previous = item
        end
    else
        knowledge = restored.state.knowledge
        pairs = copy(prior.pairs)
        append!(pairs,[(a,b) for (a,b) in zip(sources,Iterators.drop(sources,1)) if b.observation.action["id"] != 0])
    end
    jobs = learning_jobs(store)
    knowledge.learning_jobs = isempty(jobs) ? 0 : parse(Int,split(basename(last(jobs)),'-')[2])
    records = Dict(item.event["event_id"]=>item for item in sources)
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
            prepared = prepare_policy_learning!(knowledge,config,store,repo_root,input.agenda;
                entries=input.entries,completed=input.submitted,live_agenda=isnothing(restored) ? input.agenda : restored.state.relations)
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
