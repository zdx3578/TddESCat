mutable struct ServiceRound
    number::Int
    remaining::Set{String}
    blocked::Dict{String,NamedTuple}
    receipts::Set{String}
    pending::Dict{String,NamedTuple}
end
ServiceRound(n,remaining,blocked,receipts) = ServiceRound(n,remaining,blocked,receipts,Dict{String,NamedTuple}())
ServiceRound() = ServiceRound(0,Set{String}(),Dict{String,NamedTuple}(),Set{String}())

"""Freeze the currently reachable questions. An action may serve multiple declarations."""
first_offer(offers) = isempty(offers) ? nothing : first(offers)
as_offers(x) = isnothing(x) ? () : x isa AbstractVector ? x : (x,)

function prospective_history_ticket(history)
    history isa AbstractDict && return get(history,"ticket",nothing)
    return hasproperty(history,:ticket) ? history.ticket : nothing
end

function control_service_outputs(item,ports)
    choice=get(item,:program_choice,get(item,:chosen,nothing))
    isnothing(choice) && return NamedTuple[]
    indices=isnothing(ports) ? eachindex(choice.fragments) : ports
    return [(;q.port,q.channel,q.definition,q.definition_version,q.semantic_digest,q.query_ref)
        for q in required_effect_queries(choice,indices,item.action)]
end

# A model can have a published shape while its applicable positive
# queries have been withdrawn, superseded or never confirmed. Only
# surviving control proofs can make the base offer a joint service.
function proposal_reason(supports,reasons,agreed)
    if isempty(supports)
        isempty(reasons) && return "uncovered"
        diagnostics=unique([r=="published_joint_effects" ? "unqualified_joint_effects" : r for r in reasons])
        return join(sort!(diagnostics),",")
    end
    agreed ? "published_joint_effects" : "competing_predictions"
end

service_question_key(source,identity)=content_hash(JSON.json(Vector{UInt8},[string(source),identity]))
output_observation_identity(scope,events)=(scope,events)

# Same complete target on the same command has a single vote, even
# when its suppliers disagree on the minimal explanation.
question_vote(proposal)=get(proposal,:operational_vote,get(proposal,:scientific_question,proposal.question))

offer_merit(p) = p.unit==:nats ? p.information : p.unit==:excluded_models ? Float64(p.separation) : 0.0
offer_choice_rank(p) = (offer_merit(p),hasproperty(p,:scientific_question) && p.source==:relation)

function planning_service(group,choice,ready)
    has_ticket(p)=hasproperty(p,:planning_service)
    binding(p)=p.source==:public_goal && has_ticket(p) && p.planning_service.binding
    function select(source)
        choice.source==source && has_ticket(choice) && return choice
        options=filter(p->p.source==source && has_ticket(p) && p.question in ready &&
            (source!=:public_goal || !(p.planning_service.linked || p.planning_service.binding)),group)
        isempty(options) && return nothing
        if source==:program
            ordinary=filter(p->p.reason!="test_program_numeric_step",options)
            isempty(ordinary) || (options=ordinary)
            return argmax(p->(p.planning_service.repair,offer_merit(p),
                p.planning_service.step>1,-p.planning_service.forecast_length),options)
        end
        return argmax(offer_merit,options)
    end
    receipt_goal=hasproperty(choice,:receipt_goal)
    linked_goal=choice.source==:public_goal && has_ticket(choice) && choice.planning_service.linked
    committed=receipt_goal || linked_goal
    program=committed ? nothing : select(:program)
    if !committed && isnothing(program)
        numeric=filter(p->p.source==:program && has_ticket(p) && p.reason=="test_program_numeric_step",group)
        isempty(numeric) || (program=argmax(p->p.planning_service.step,numeric))
    end
    goal=receipt_goal ? nothing : select(:public_goal)
    questions=Set(p.question for p in group if binding(p))
    for p in (program,goal)
        isnothing(p) || push!(questions,p.question)
    end
    return (;program,goal,questions)
end

function service_vote_count(group,choice,selection,ready;compatible,
                            plan=compatible ? planning_service(group,choice,ready) : nothing)
    served=compatible ? plan.questions : nothing
    return length(Set(question_vote(p) for p in group if p.question in selection &&
        (isnothing(served) || !hasproperty(p,:planning_service) || p.question in served)))
end

function bound_joint_certificate(records,before_ref,action;compact=false)
    contracts=Dict{String,NamedTuple}()
    for r in records
        hasproperty(r.request,:phase) && hasproperty(r.request,:window) || return nothing
        for h in r.request.hypotheses, p in h.ports
            hasproperty(p,:reader) || continue
            contracts[literal_reader(p)]=(;family=p.family,channel=p.channel,phase=r.request.phase,
                window=r.request.window,required=false)
        end
    end
    return joint_distinction_certificate(records,contracts;before_ref,action,compact)
end

function action_joint_comparison(group,leader,ready,inputs)
    leader_id=get(leader,:scientific_question,nothing)
    domain=get(inputs.scientific_domains,leader_id,nothing)
    isnothing(domain) && return nothing
    ids=sort!(unique(p.scientific_question for p in group if p.question in ready &&
        hasproperty(p,:scientific_question) && get(inputs.scientific_domains,p.scientific_question,nothing)==domain))
    return bound_joint_certificate([inputs.records[id] for id in ids],inputs.before_ref,leader.action;compact=get(inputs,:compact,false))
end

function confirmation_distinction_reader(offers,before_ref,cutoff,context;compact=false)
    bound=Dict{PublicActionKey,Vector{NamedTuple}}()
    for task in offers
        get(task,:intent,nothing)==:test_concrete_effect || continue
        science=bound_effect_question(get(task,:obligation,nothing),get(task,:tests,()))
        isnothing(science) && continue
        records=get!(Vector{NamedTuple},bound,action_key(task.action))
        push!(records,(;before_ref,cutoff,context,task.action,science.request))
    end
    return action->begin
        records=get(bound,action,NamedTuple[])
        isempty(records) && return nothing
        return bound_joint_certificate(records,before_ref,concrete_action(action);compact)
    end
end

function same_distinction_readers(science)
    key(s)=Set((r.reader,r.family,r.window,r.phase,r.required) for r in s.readers)
    original=key(first(science))
    return all(s->key(s)==original,science)
end

include("ServiceProjection.jl")
include("NativeAgenda.jl")
include("NativeTies.jl")
include("FrozenAgenda.jl")

"""Compute which leaders can actually serve every live continuation.

The rows are *serviceable tickets*, not just the actions appearing in the menu.
For example, a linked plan cannot piggyback on a different planning ticket.
Columns represent obligations. Alternative proven first steps of the same
goal share a column. A cover of the missing columns is an irreducible conflict
only in this frozen offer set, never a proof of global unreachability.
"""
function continuation_opportunities(offers,grouped,ready,inputs)
    labels=Dict{String,Vector{String}}()
    exclusive=Set{String}()
    preparations=Set{String}()
    immediate=Set{String}()
    for p in offers
        p.question in ready || continue
        q=p.question
        required=String[]
        if hasproperty(p,:receipt_goal)
            push!(exclusive,q)
            push!(required,"0:receipt:"*q)
        elseif hasproperty(p,:goal_continuation)
            push!(required,"1:goal:"*q)
        elseif q in inputs.history
            push!(required,"2:history:"*q)
        elseif q in inputs.branches
            label="3:branch:"*q
            push!(required,label)
            visual=get(p,:visual_continuation,nothing)
            preparing=!p.control && !isnothing(visual) && visual.next.prepares
            push!(preparing ? preparations : immediate,label)
        end
        root=get(p,:root_consequence,nothing)
        if !isnothing(root)
            root.domain.before_ref==inputs.before_ref && root.action==action_key(p.action) &&
                root.domain.goal_ref==first(p.subject) || error("Root consequence has a different decision scope")
            if p.control && !isnothing(root.guaranteed) && root.guaranteed< inputs.remaining
                push!(required,"4:policy:"*root.domain.goal_ref)
            end
        end
        for label in required
            push!(get!(Vector{String},labels,label),q)
        end
    end
    isempty(labels) && return nothing
    duties=sort!(collect(keys(labels)))
    union!(exclusive,inputs.history)
    (;leaders,missing)=service_obligations(offers,grouped,ready,inputs,labels,duties,exclusive)
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        return native_duties(worker,leaders,missing,duties,get(inputs,:joint_service,false),
            setdiff(preparations,immediate))
    end
    feasible=findall(isempty,missing)
    conflict=nothing
    if isempty(feasible)
        conflict=minimal_distinction_cover(missing;sources=leaders)
        if get(inputs,:joint_service,false)
            # Duty names are content addresses, never measures of urgency.
            # Within a tier keep *all* leaders with maximum joint coverage.
            # At equal branch coverage defer an unqualified intermediate
            # visual move before dropping a non-preparatory continuation.
            deferred=setdiff(preparations,immediate)
            tiers=[Int(first(d)-'0')+1 for d in duties]
            function loss(row)
                counts=ntuple(k->count(j->tiers[j]==k,row),5)
                direct=count(j->tiers[j]==4 && duties[j] ∉ deferred,row)
                return (counts[1],counts[2],counts[3],counts[4],direct,counts[5])
            end
            losses=loss.(missing)
            best=minimum(losses)
            eligible=leaders[findall(==(best),losses)]
            return (;duties,eligible,conflict,unserved_by_priority=best)
        end
        # Keep confirmed goal and history continuations ahead of new plans.
        # Never represent a partial service decision as a joint guarantee.
        feasible=collect(eachindex(leaders))
        for j in eachindex(duties)
            kept=filter(i->j ∉ missing[i],feasible)
            isempty(kept) || (feasible=kept)
        end
    end
    return (;duties,eligible=leaders[feasible],conflict)
end

# A demonstrated pair needs two dispatches. Adjacent pairs share one
# dispatch. A common route uses its worst branch rank plus the consumer.
# None of these costs is a prediction that the experiment will succeed.
function experiment_dispatch_cost(p)
    cap=get(p,:capability,nothing)
    (isnothing(cap) || !isnothing(cap.previous)) && return nothing
    p.source==:public_goal && p.ready && p.contrast && !p.control &&
        p.planning_service==(;linked=false,binding=false) ||
        error("Initial effect experiment changed its service contract")
    if hasproperty(cap,:route)
        route=cap.route
        p.reason=="route_observed_effect" && isempty(route.confirmed) && !isempty(route.steps) &&
            !hasproperty(cap.goal,:chain) && !isnothing(get(cap,:live,nothing)) &&
            first(route.steps)["action"]==action_key(p.action) || error("Unbound experimental route")
        rank=first(route.steps)["rank"]
        strict_integer(rank) && 0<rank<typemax(Int) || error("Missing experimental preparation bound")
        return (;kind=:route,required=rank+1)
    end
    p.reason=="prepare_observed_effect" && cap.goal.condition.producer==p.action ||
        error("Initial experiment changed its producer")
    if hasproperty(cap.goal,:chain)
        cap.goal.stage==0 && isempty(cap.goal.confirmed) && length(cap.goal.chain)>1 ||
            error("An experiment with a confirmed prefix cannot enter as a new start")
        return (;kind=:chain,required=length(cap.goal.chain)+1)
    end
    return (;kind=:pair,required=2)
end

# Rotate service classes first, complete commands second and distinct
# questions last. Extra tickets for one command cannot buy it more turns.
function experiment_rotation(rows,coverage,remaining,index)
    due=sort!(unique([r.action for r in rows if r.admitted && r.required==remaining]))
    if isempty(coverage) || isempty(due)
        return (;due,turn=nothing,rotation=nothing,selected=nothing)
    end
    rotation,slot=divrem(index,2)
    slot==0 && return (;due,turn=:coverage,rotation,selected=nothing)
    cycle,position=divrem(rotation,length(due))
    action=due[position+1]
    questions=sort!(unique([r.question for r in rows if r.admitted &&
        r.required==remaining && r.action==action]))
    selected=(;action,question=questions[mod1(cycle+1,length(questions))])
    return (;due,turn=:experiment,rotation,selected)
end

function experiment_deadlines(offers,priority,ready,remaining,index;protected,cover)
    rows=NamedTuple[]
    for p in offers
        cost=experiment_dispatch_cost(p)
        isnothing(cost) && continue
        cost.required<=remaining || error("An experimental start exceeds the public action budget")
        push!(rows,(;p.question,action=action_key(p.action),cost...,ranked=p.question in ready,
            admitted=p.question in priority && !protected))
    end
    isempty(rows) && return nothing
    coverage=cover ? sort!(unique([action_key(p.action) for p in offers if
        p.question in priority && unexplored_command_offer(p)])) : PublicActionKey[]
    worker=NativeActionCategory.CHANNEL[]
    rotation=isnothing(worker) ? experiment_rotation(rows,coverage,remaining,index) :
        native_deadline(worker,rows,coverage,remaining,index)
    return (;remaining,coverage,protected,rows,rotation...)
end

function experiment_deadline_report(d,group,choice,ready;plan=planning_service(group,choice,ready))
    served=plan.questions
    rows=map(d.rows) do r
        reason=!r.ranked ? :not_ranked : d.protected || !r.admitted ? :protected :
            r.required<d.remaining ? :slack : isnothing(d.turn) ? :ordinary :
            d.turn==:coverage ? :coverage_turn : r.action!=d.selected.action ? :other_command :
            r.question!=d.selected.question ? :other_ticket : :experiment_turn
        service=r.question ∉ served || r.action!=action_key(choice.action) ? :not_served :
            r.question==choice.question ? :leader : :accompanying
        (;r.question,r.action,r.kind,r.required,reason,service)
    end
    return (;d.remaining,d.coverage,d.due,d.turn,d.rotation,rows)
end

# Inspect a paid, serviceable front only. No experiment acquires control
# by matching a relative role, or priority over a committed continuation.
function recheck_front(offers,priority)
    eligible=filter(p->p.question in priority,offers)
    any(p->p.source==:repeat_confirmation || p.control && !hasproperty(p,:control_use),eligible) &&
        return nothing
    for (purpose,accept) in (
            (:qualified,p->p.control && get(get(p,:control_use,(;)),:mode,nothing)==:adopt),
            (:control_conflict,p->hasproperty(p,:policy_conflict_probe)),
            (:local_recheck,p->hasproperty(p,:control_recheck)))
        front=filter(accept,eligible)
        isempty(front) || return (;purpose,front)
    end
    return nothing
end

# Look up a second, independently grounded use of an already serviceable
# command. A guide outside this round never acquires service or an extra vote.
function transferred_contrasts(grouped,eligible_round)
    tests=NamedTuple[]
    shared=Dict{PublicActionKey,Vector{String}}()
    for p in eligible_round
        p.unit==:controlled_contrast && !p.control && p.action["id"]==6 || continue
        (p.source==:relation && p.reason=="probe_blocked_query" ||
            p.source==:endpoint && p.reason=="test_endpoint_transform") || continue
        witnesses=get!(shared,action_key(p.action)) do
            sort!(unique([q.question for q in grouped[action_key(p.action)] if
                q.source==:intervention && q.reason=="probe_visible_object" && !q.control && q.ready &&
                hasproperty(q,:pulse_probe) && hasproperty(q.pulse_probe,:transfer) &&
                get(q.pulse_probe,:same_command,false)]))
        end
        isempty(witnesses) || push!(tests,p)
    end
    return tests,shared
end

function select_action_group(offers,ready_questions,service_ready,service_index,comparison_inputs;
                             grouped=command_groups(offers))
    opportunities=get(comparison_inputs,:protect,false) ?
        continuation_opportunities(offers,grouped,service_ready,comparison_inputs) : nothing
    admissible=isnothing(opportunities) ? offers : offers[opportunities.eligible]
    priority=any(p->p.question in ready_questions,admissible) ? ready_questions : service_ready
    cover=isnothing(opportunities) && get(comparison_inputs,:coverage_start,false) &&
        any(p->p.question in ready_questions && unexplored_command_offer(p),offers)
    deadline=get(comparison_inputs,:experiment_deadline_version,0)==1 ?
        experiment_deadlines(offers,priority,service_ready,comparison_inputs.remaining,service_index;
            protected=!isnothing(opportunities),cover) : nothing
    start=isnothing(deadline) ? nothing : deadline.selected
    selected_start(p)=p.question==start.question && action_key(p.action)==start.action
    worker=NativeActionCategory.CHANNEL[]
    protected=!isnothing(opportunities) || !isnothing(start) || cover ||
        (!isnothing(deadline) && !isempty(deadline.due))
    if !protected
        admissible,priority=prefer_unseen(admissible,priority,service_ready,comparison_inputs)
    end
    front=if protected
        (;admissible,priority,recheck=nothing,operational_experiment=false,common_experiment=false,
            permutation_experiment=false,slot_experiment=false,pulse_experiment=false,shared_guides=nothing,
            operator_experiment=false)
    elseif isnothing(worker)
        frozen_front(admissible,priority,service_ready,offers,grouped,comparison_inputs)
    else
        native_front(worker,admissible,priority,service_ready,offers,grouped,comparison_inputs)
    end
    (;admissible,priority,recheck,operational_experiment,common_experiment,permutation_experiment,
        slot_experiment,pulse_experiment,shared_guides,operator_experiment)=front
    competing(p)=p.question in priority &&
        (isnothing(start) ? (!cover || unexplored_command_offer(p)) : selected_start(p))
    # Only the actual competitive domain enters the native projection.
    domain=if isnothing(worker)
        frozen_domain(admissible,competing,grouped,priority,service_ready,service_index,comparison_inputs)
    else
        active=filter(competing,admissible)
        native_domain(worker,active,grouped,priority,service_ready,
            get(comparison_inputs,:scope_rotation_version,0),service_index,comparison_inputs.compatible)
    end
    (;scope,scopes,leaders,counts,plans,keys_in_order)=domain
    function service_for(key)
        get!(plans,key) do
            isnothing(worker) || error("Live leader is missing its planning diagram")
            planning_service(grouped[key],leaders[key],service_ready)
        end
    end
    scores=[offer_merit(leaders[k]) for k in keys_in_order]
    comparison=nothing
    if comparison_inputs.enabled
        rows=map(keys_in_order) do key
            leader=leaders[key]
            science=action_joint_comparison(grouped[key],leader,service_ready,comparison_inputs)
            goal=get(leader,:root_consequence,nothing)
            row=(;action=key,question=leader.question,science,goal)
            if get(comparison_inputs,:protect,false)
                plan=service_for(key)
                consequences=[(;p.question,p.root_consequence,
                    serviceable=p.question in service_ready && p.question in plan.questions)
                    for p in grouped[key] if hasproperty(p,:root_consequence)]
                roots=unique([r.root_consequence for r in consequences if r.serviceable])
                row=merge(row,(;consequences,goal=length(roots)==1 ? only(roots) : nothing))
            end
            row
        end
        finite_route=get(comparison_inputs,:finite_route,false)
        tradeoffs=get(comparison_inputs,:tradeoffs,false)
        compact=get(comparison_inputs,:compact,false)
        bounds=finite_route ? [joint_read_bound(r.science) for r in rows] : nothing
        measured=isnothing(worker) ? frozen_scores(rows,scores;tradeoffs,compact,finite_route) :
            native_scores(worker,rows,scores,bounds;tradeoffs,compact)
        unit,scores=measured.unit,measured.values
        # The final order uses the complete command, including coordinates.
        comparison=(;scope,scopes,unit,rows,unknown=[r.action for r in rows if isnothing(r.goal) && isnothing(r.science)])
        if finite_route
            best=maximum(scores)
            tied=[r.action for (r,v) in zip(rows,scores) if v==best]
            comparison=merge(comparison,(;finite_route=(;bounds,tied)))
        end
        get(comparison_inputs,:protect,false) && (comparison=merge(comparison,(;opportunities)))
    end
    ranked=isnothing(worker) ? nothing : native_service_order(worker,keys_in_order,scores,counts)
    order=isnothing(ranked) ? frozen_service_order(keys_in_order,scores,counts) : ranked.order
    native_agenda=isnothing(ranked) ? nothing :
        (;version=1,order,ties=ranked.ties,votes=[counts[k] for k in keys_in_order],
          diagrams=domain.diagrams,commands=length(keys_in_order))
    winner=keys_in_order[first(order)]
    if !isnothing(comparison)
        review=isnothing(worker) ? preserving_root_choice(rows,order,counts,leaders,offers,service_ready,comparison_inputs) :
            native_preservation(worker,rows,order,counts,leaders,offers,service_ready,comparison_inputs)
        if !isnothing(review)
            winner=review.winner
            comparison=merge(comparison,(;preservation=review))
        end
        motion=form=placement=nothing
        if isnothing(review) && isnothing(opportunities) && isnothing(start) && !cover &&
                (isnothing(deadline) || isempty(deadline.due)) && unit==:fair_service &&
                (hasproperty(leaders[winner],:motion_probe) || hasproperty(leaders[winner],:form_probe) ||
                    hasproperty(leaders[winner],:placement_probe))
            # Only break an otherwise exact tie. The service rotation, vote
            # counts, deadline and proof-preservation rules remain intact.
            tied=[keys_in_order[i] for i in order if scores[i]==scores[first(order)] &&
                counts[keys_in_order[i]]==counts[winner]]
            allow=isempty(get(comparison_inputs,:branches,())) && isempty(get(comparison_inputs,:history,()))
            trial=isnothing(worker) ? frozen_probes(leaders,tied,allow) : native_probes(worker,leaders,tied,allow)
            (;motion,form,placement)=trial
            if !isnothing(motion)
                winner=motion.winner
                comparison=merge(comparison,(motion_experiment=motion.trial,))
            elseif !isnothing(form)
                winner=form.winner
                comparison=merge(comparison,(form_experiment=form.trial,))
            elseif !isnothing(placement)
                winner=placement.winner
                comparison=merge(comparison,(placement_experiment=placement.trial,))
            end
        end
        reason=!isnothing(motion) ? :unvisited_landing : !isnothing(form) ? :matched_form :
            !isnothing(placement) ? :placement_frontier :
            winner!=keys_in_order[first(order)] ? :preserve_legal_commands :
            length(order)==1 ? :only_in_service_domain : scores[order[1]]!=scores[order[2]] ?
            :comparison_value : counts[winner]!=counts[keys_in_order[order[2]]] ? :distinct_service : :action_key
        comparison=merge(comparison,(;winner,reason))
        if operator_experiment || slot_experiment && !isempty(get(comparison_inputs,:slot_reopened,())) ||
                pulse_experiment && !isempty(get(comparison_inputs,:pulse_reopened,()))
            reopened=operator_experiment ? comparison_inputs.operator_reopened :
                slot_experiment ? comparison_inputs.slot_reopened : comparison_inputs.pulse_reopened
            inputs=merge(comparison_inputs,(operator_reopened=String[],slot_reopened=String[],pulse_reopened=String[]))
            initial=setdiff(service_ready,reopened)
            base=select_action_group(offers,initial,initial,service_index,inputs;grouped).choice
            trial=(;version=1,reopened,without=(;base.action,base.question),
                changed_command=base.action!=leaders[winner].action,
                changed_question=base.question!=leaders[winner].question)
            comparison=merge(comparison,operator_experiment ? (operator_experiment=trial,) :
                slot_experiment ? (slot_experiment=trial,) : (pulse_experiment=trial,))
        elseif operational_experiment || common_experiment || permutation_experiment || slot_experiment || pulse_experiment
            # Cost the unassisted decision on exactly these offers. The
            # unexecuted command never receives an outcome or a vote.
            disabled=operational_experiment ? (operational_experiments=false,) :
                common_experiment ? (common_experiments=false,) :
                permutation_experiment ? (permutation_experiments=false,) :
                slot_experiment ? (slot_experiments=false,) : (pulse_experiments=false,)
            inputs=merge(comparison_inputs,disabled)
            base=select_action_group(offers,ready_questions,service_ready,service_index,inputs;grouped).choice
            trial=(;version=1,without=(;base.action,base.question),
                changed_command=base.action!=leaders[winner].action,
                changed_question=base.question!=leaders[winner].question)
            if pulse_experiment && !isnothing(shared_guides)
                trial=merge(trial,(also_tests=shared_guides[winner],))
            end
            comparison=merge(comparison,operational_experiment ? (operational_experiment=trial,) :
                common_experiment ? (common_experiment=trial,) :
                permutation_experiment ? (permutation_experiment=trial,) :
                slot_experiment ? (slot_experiment=trial,) : (pulse_experiment=trial,))
        end
        if !isnothing(deadline)
            record=experiment_deadline_report(deadline,grouped[winner],leaders[winner],service_ready;
                                              plan=service_for(winner))
            comparison=merge(comparison,(deadline=record,))
        end
    end
    return (;group=grouped[winner],choice=leaders[winner],counts,comparison,native_agenda,plan=get(plans,winner,nothing),
        recheck=isnothing(recheck) ? nothing : recheck.purpose)
end

unexplored_command_offer(p) = p.unvisited && p.unit==:public_coverage

function bound_effect_hypothesis(test)
    rule=get(test,:rule,nothing)
    ports=map(eachindex(test.fragments)) do i
        part=test.fragments[i]
        port=(;port=i,channel=scope_key(part),family=part.family,operand=program_input(part),layout=get(part,:rival_layout,()))
        isnothing(rule) && return port
        model=rule.effects[i]
        numeric=part.family in (:count,:measurement) ? numeric_read_contract(model,part;value_only=true) : nothing
        translation=if part.family==:translation
            (;model.template,model.enclosed,relative=get(part,:relative,false),
                contrast_binding=get(part,:contrast_binding,false))
        end
        reader=(;visual=scoped_joint_visual(part),translation,numeric,expected_rows=get(part,:expected_rows,nothing),
            complete=get(part,:output_complete,true))
        return (;port...,reader)
    end
    mechanism=isnothing(rule) ? test.key : rule.id
    return (;definition=test.key,mechanism,test.scope,test.expected,ports,relations=test.relations,
        conditions=get(test,:conditions,()),comparisons=get(test,:comparisons,()),
        projection=get(test,:projection_scope,:not_requested))
end

function bound_effect_question(obligation,tests)
    isnothing(obligation) && return nothing
    comparison=get(obligation,:comparison,nothing)
    comparison in (:distinguish_concrete_effects,:effect_at_bound_condition) || return nothing
    (isnothing(tests) || isempty(tests) || !hasproperty(obligation,:producers)) && return nothing
    all(t->hasproperty(t,:fragments) && !isempty(t.fragments) && all(!isnothing,t.fragments) &&
        plan_channels(t.fragments)==t.expected,tests) || return nothing
    cases=Dict{String,NamedTuple}()
    hypotheses=Dict{String,NamedTuple}()
    for test in tests
        hypothesis=bound_effect_hypothesis(test)
        key=response_digest(hypothesis)
        hypotheses[key]=hypothesis
        cases[key]=test
    end
    keys_in_order=sort!(collect(keys(hypotheses)))
    premise=merge(obligation,(producers=sort!(unique(collect(obligation.producers))),))
    request=(;kind=:bound_effect_response,premise,hypotheses=[hypotheses[k] for k in keys_in_order])
    # All production tests carry the typed rule and can be reread at the agreed window.
    if all(t->!isnothing(get(t,:rule,nothing)),tests)
        request=merge(request,(window=:final,phase=-1))
        reads=Set{String}(ref for test in tests for ref in get(test,:reads,()))
        for hypothesis in request.hypotheses, port in hypothesis.ports
            isnothing(port.reader.numeric) || union!(reads,quantity_scope_reads(port.reader.numeric))
        end
        return (;request,tests=[cases[k] for k in keys_in_order],reads)
    end
    return (;request,tests=())
end

# A new experiment must have an observed role and an actual question.
# The route planner suppresses already tested bindings and blocked contacts.
function spatial_start_candidate(p)
    p.source==:spatial && !p.control && !hasproperty(p,:visual_continuation) || return false
    length(p.subject)>=2 && !isnothing(p.subject[2]) || return false
    p.reason=="test_unbound_spatial_action" && return length(p.subject)==3 && !isnothing(p.subject[3])
    return p.reason in ("experiment_on_unknown_visual_effect","experiment_on_contact_relation")
end

# A rejected contact is an experiment again only after an observable change.
# A proposal to repeat the immediately preceding action has not yet paid for
# a second observation. It must not silently divert the retry to a third action.
function contact_retry_witness(spatial,scope;require_binding=false)
    spatial.reason=="experiment_on_contact_relation" || return nothing
    # Finishing a previously paid preparation cannot launch a second retry.
    hasproperty(spatial,:visual_terminal_continuation) && return nothing
    contact=get(spatial,:contact,nothing)
    before=get(something(scope,(;)),:before_ref,nothing)
    (isnothing(contact) || isnothing(before) || contact.point!=spatial.frontier ||
        contact.selected_at!=before || before ∉ spatial.reads) && return nothing
    conditions=contact.conditions
    conditions.judgment==:unknown || return nothing
    trial=get(spatial,:contact_trial,nothing)
    require_binding && (isnothing(trial) || !trial.current || trial.terminal!=contact.progress.action ||
        trial.terminal!=(spatial.executes_contact ? spatial.id : spatial.terminal_contact_step.action)) && return nothing
    sources=String[]
    for row in conditions.occurrences
        require_binding && (row.action!=trial.terminal || row.binding!=trial.binding ||
            !any(proof->all(in(spatial.reads),proof),row.proofs)) && continue
        if !row.admitted && row.point==contact.point && row.signature!=conditions.signature &&
                row.event!=before && row.event in conditions.sample_events && row.event in conditions.reads &&
                row.event in spatial.reads && !isempty(row.proofs)
            require_binding || return (;before,source=row.event,point=row.point,prior=row.signature,current=conditions.signature)
            push!(sources,row.event)
        end
    end
    isempty(sources) && return nothing
    return (;before,trial.binding,trial.terminal,point=contact.point,current=conditions.signature,
        sources=sort!(unique!(sources)))
end

# A window request with no payable history start is still a pending
# observation. It has no command to protect on this service turn.
function experiment_reopenings(available,ready,index;compatible,comparison,priority,branches,
                               committed,fresh,window,continuations,starts,scope_rotation_version=0)
    waiting=!isnothing(window) && get(window,:routing_version,1)>=3 &&
        isempty(continuations) && isempty(starts) && !committed
    allowed=compatible && comparison && isempty(priority) && isempty(branches) &&
        (isnothing(window) || waiting) && !fresh && !committed
    slot=allowed ? slot_reopen(available,ready) : String[]
    pulse=allowed && isempty(slot) ? slot_reopen(available,ready;repaint=true) : String[]
    operator=allowed && isempty(slot) && isempty(pulse) ? operator_reopen(available,ready;ordinal=index,scope_rotation_version) : String[]
    release=if waiting
        channel=!isempty(slot) ? :slot : !isempty(pulse) ? :pulse : !isempty(operator) ? :operator : nothing
        (;request=window.request["id"],allowed,channel,prior=sort!(collect(ready)),added=[slot;pulse;operator])
    end
    return (;slot_reopened=slot,pulse_reopened=pulse,operator_reopened=operator,release)
end

# Reconstruct eligibility from the prior receipt. No priority, service
# exception, deadline or branch of the paid round may carry across.
function service_domain(available,service,endpoint_pending,protect_opportunities,remaining_actions,
                        projected_predecessor,control_index;priorities=nothing)
    function history_offer(p)
        p.source==:relation && p.reason=="test_history_response" || return nothing
        return get(something(p.subject[5],(;)),:history,nothing)
    end
    function continues_history(p)
        history=history_offer(p)
        !isnothing(history) && response_field(history,:continuation,false) || return false
        prior=get(service.pending,p.question,nothing)
        return !isnothing(prior) && prior.source==:relation && prior.reason==:awaiting_next_input
    end
    function starts_history(p)
        history=history_offer(p)
        isnothing(prospective_history_ticket(history)) && return false
        return !response_field(history,:continuation,false) && (response_field(history,:window,0)>1 ||
            !isnothing(response_field(history,:controlled_requirement)))
    end
    history_continuations=Set(p.question for p in available if continues_history(p))
    visual_continuations=Set(p.question for p in available if hasproperty(p,:visual_continuation))
    function continues_branch(p)
        if p.source==:relation && p.reason=="test_conditional_history"
            o=last(p.subject)
            return paid_history_continuation(o,o.before)
        end
        protect_opportunities && hasproperty(p,:receipt_goal) && return true
        p.question in visual_continuations && return true
        p.source==:relation && p.reason in ("complete_preparation","complete_reversed_preparation") &&
            hasproperty(p.subject[5],:trial) && return true
        hasproperty(p,:capability) && !isnothing(p.capability.previous) && return true
        hasproperty(p,:goal_continuation) && return true
        projected=get(p,:projected_distinction,nothing)
        if !isnothing(projected_predecessor) && !isnothing(projected) &&
                projected.previous==projected_predecessor && !isnothing(projected.origin) && !isnothing(projected.digest)
            return true
        end
        for proof in (get(p,:frontier_preparation,nothing),get(p,:prepared_residual_omission,nothing))
            hasproperty(proof,:policy_sha256) && !isempty(proof.executed) && return true
        end
        return false
    end
    branch_continuations=Set(p.question for p in available if continues_branch(p))
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker)
        actual=native_round(worker,available,service,endpoint_pending,protect_opportunities,
            remaining_actions,control_index,priorities,history_continuations,visual_continuations,
            branch_continuations,starts_history)
        return (;actual...,history_continuations,history_offer,visual_continuations)
    end
    questions=Set(p.question for p in available)
    active=intersect(questions,service.remaining)
    fresh = isempty(active)
    # Previously blocked questions rejoin a finite round when their producer
    # can supply a public command again. New questions wait for its boundary.
    resumed = intersect(questions,union(keys(service.blocked),endpoint_pending))
    round_ready = fresh ? questions : union(active,resumed,history_continuations,branch_continuations)
    if protect_opportunities
        for p in available
            root=get(p,:root_consequence,nothing)
            p.control && !isnothing(root) && !isnothing(root.guaranteed) && root.guaranteed<remaining_actions &&
                push!(round_ready,p.question)
        end
    end
    # Only the first unserved re-encounter has a time-limited check to make.
    # A waiting visual preparation may compete with this direct check, but
    # an issued plan, history observation or guarantee keeps its priority.
    if isempty(history_continuations) && issubset(branch_continuations,visual_continuations) &&
            !any(p->p.question in round_ready && (p.source==:repeat_confirmation ||
                p.control && !hasproperty(p,:metered_offer)),available)
        for p in available
            p.control && hasproperty(p,:metered_offer) && p.reason==REVISIT_SPATIAL_CONTROL || continue
            first_metered_encounter(control_index,p,priorities) || continue
            push!(branch_continuations,p.question)
            push!(round_ready,p.question)
        end
    end
    # Use at most one immediately reversible experiment. It competes with
    # visual preparation, never with a live plan, grant or confirmation.
    if any(p->!isnothing(motion_phase(p)),available) &&
            isempty(history_continuations) && issubset(branch_continuations,visual_continuations) &&
            !any(p->p.question in round_ready && (p.control || p.source==:repeat_confirmation),available)
        for phase in (:restore_input,:validate_return)
            options=[p for p in available if motion_phase(p)==phase]
            isempty(options) && continue
            if length(options)==1
                q=only(options).question
                push!(branch_continuations,q)
                push!(round_ready,q)
            end
            break
        end
    end
    committed_control=any(p->p.question in round_ready && (p.control || p.source==:repeat_confirmation),available)
    # The first binding after a counterexample may expire with this input.
    # A control or confirmation waiting for the next round has no vote yet.
    if !committed_control
        for p in available
            p.source==:relation && p.reason=="test_context_transfer" || continue
            get(last(p.subject),:revision_review,false) || continue
            push!(branch_continuations,p.question)
            push!(round_ready,p.question)
        end
    end
    if !committed_control && isempty(history_continuations) && isempty(branch_continuations)
        union!(round_ready,(p.question for p in available if fresh_measurement(p)))
        union!(round_ready,(p.question for p in available if hasproperty(p,:common_probe)))
        # A never-issued complete command can still test an old binding.
        # Repeated commands wait for their normal round.
        union!(round_ready,(p.question for p in available if hasproperty(p,:operational_probe) &&
            first(p.operational_probe.priority)==1))
    else
        # Even a same-command experiment must wait if the initiating
        # question has a guaranteed or already paid continuation.
        setdiff!(round_ready,(p.question for p in available if p.source===:operational))
        isempty(round_ready) && error("Protected round lost its mandatory supplier")
    end
    history_starts=isempty(history_continuations) && !committed_control ?
        Set(p.question for p in available if starts_history(p)) : Set{String}()
    return (;round_ready,fresh,committed_control,history_starts,history_continuations,history_offer,
        visual_continuations,branch_continuations)
end

# An unresolved generated effect has the same one-shot opportunity to be
# measured as an endpoint repetition. The two keep independent suppliers.
fresh_measurement(p)=hasproperty(p,:endpoint_repetition) ||
    hasproperty(p,:generated_probe) && p.generated_probe.fresh

function proposal_source(p;phase=false)
    hasproperty(p,:search_probe) && return :search_experiment
    hasproperty(p,:reverse_probe) && return :reverse_experiment
    hasproperty(p,:revision_probe) && return :revision_experiment
    hasproperty(p,:whole_probe) && return :whole_experiment
    hasproperty(p,:factor_probe) && return :factor_experiment
    hasproperty(p,:generated_probe) && return :generated_route
    p.source===:operational && return :operational
    phase && hasproperty(p,:effect_probe) && return :phase_relation
    hasproperty(p,:regulation_probe) && return :regulation
    p.source==:circuit && return :circuit
    p.source==:effect_comparison && return :comparison
    p.source==:relation && p.reason=="probe_blocked_query" && return :query
    p.source==:relation && p.reason=="test_joint_role_method" && return :joint_method
    return nothing
end

function task_arbitration(item,spatial,intervention,relation,experiment;
                          program,continuing_contact,conditional,object_probes,policy=nothing,
                          continuing_policy=false,policy_yield=false,frontier=nothing,confirmation=nothing,
                          operational_offers=(),program_offers=(),goal_offers=(),motion_priority=false,withhold_priority=nothing,
                          comparison=nothing,endpoint=nothing,contrast=nothing,circuit=nothing,open_questions=(),repair_offers=(),
                          information_routing=false,information_order=nothing,
                          distinguish_outputs=nothing,
                          service=ServiceRound(),qualify=_->true,assess_use=qualify,evidence_frame=nothing,
                          science_scope=nothing,qualify_control_uses=false,spatial_use=nothing,control_index=nothing,spatial_services=(),
                          literal_worker=nothing,literal_available=nothing,receipt_goal=nothing,
                          projected_predecessor=nothing,compatible_service_votes=false,receipt_frontier_routes=false,
                          action_comparison=false,action_tradeoffs=false,control_collection=false,compact_distinction=false,finite_route=false,
                          protect_opportunities=false,joint_service=false,remaining_actions=typemax(Int),experiment_deadline_version=0,
                          control_routing=false,endpoint_preview=_->nothing,revisits=nothing,repeated_inputs=nothing,service_projection=nothing,
                          construction_offers=(),effect_offers=(),generated_offers=(),window_history=nothing,permutation_routes=false,source_routes=false,phase_routes=false,share_observations=false,scope_rotation_version=0,coverage_service=false,spatial_start_version=0,preservation=(),preservation_feedback_version=1)
    # 可选来源及证明结构经同一个入口计票，避免每次形状变化都重新编译整个仲裁函数。
    return AgendaBallot.select((;
        item, spatial, intervention, relation, experiment, program, continuing_contact, conditional,
        object_probes, policy, continuing_policy, policy_yield, frontier, confirmation, operational_offers,
        program_offers, goal_offers, motion_priority, withhold_priority, comparison, endpoint, contrast,
        circuit, open_questions, repair_offers, information_routing, information_order, distinguish_outputs,
        service, qualify, assess_use, evidence_frame, science_scope, qualify_control_uses, spatial_use,
        control_index, spatial_services, literal_worker, literal_available, receipt_goal, projected_predecessor,
        compatible_service_votes, receipt_frontier_routes, action_comparison, action_tradeoffs,
        control_collection, compact_distinction, finite_route, protect_opportunities, joint_service,
        remaining_actions, experiment_deadline_version, control_routing, endpoint_preview, revisits, repeated_inputs,
        service_projection, construction_offers, effect_offers, generated_offers, window_history,
        permutation_routes, source_routes, phase_routes, share_observations, scope_rotation_version,
        coverage_service, spatial_start_version, preservation, preservation_feedback_version))
end

module AgendaBallot
Base.Experimental.@compiler_options infer=false optimize=0
import ..TddESCat as Parent
using ..TddESCat:
    PublicActionKey, ServiceRound, active_control_grant, as_offers, bound_effect_question,
    bound_literal_comparison, click_action, compare_permutation_routes, compute_digest, compute_has_value,
    contact_retry_witness, control_preflight, control_refutation, control_service_outputs, control_use_summary,
    decide_experiment_round, frontier_offers, frontier_preparation, frontier_preparation_identity,
    information_routes, literal_prediction_cases, motion_priority_read, observed_failure_index,
    observes_visual_frontier, plan_channels, planning_service, proposal_source, prospective_history_ticket,
    relation_ref, select_action_group, semantic_hash, service_domain, service_question_key,
    spatial_recheck_source, strict_integer

Base.@nospecializeinfer function select(@nospecialize(ballot_inputs))
    (;
        item, spatial, intervention, relation, experiment, program, continuing_contact, conditional,
        object_probes, policy, continuing_policy, policy_yield, frontier, confirmation, operational_offers,
        program_offers, goal_offers, motion_priority, withhold_priority, comparison, endpoint, contrast,
        circuit, open_questions, repair_offers, information_routing, information_order, distinguish_outputs,
        service, qualify, assess_use, evidence_frame, science_scope, qualify_control_uses, spatial_use,
        control_index, spatial_services, literal_worker, literal_available, receipt_goal, projected_predecessor,
        compatible_service_votes, receipt_frontier_routes, action_comparison, action_tradeoffs,
        control_collection, compact_distinction, finite_route, protect_opportunities, joint_service,
        remaining_actions, experiment_deadline_version, control_routing, endpoint_preview, revisits, repeated_inputs,
        service_projection, construction_offers, effect_offers, generated_offers, window_history,
        permutation_routes, source_routes, phase_routes, share_observations, scope_rotation_version,
        coverage_service, spatial_start_version, preservation, preservation_feedback_version)=ballot_inputs
    experiment_deadline_version===0 || (experiment_deadline_version===1 && protect_opportunities &&
        action_comparison && compatible_service_votes && coverage_service) ||
        error("Experimental deadlines require protected, compatible coverage arbitration")
    proposals = NamedTuple[]
    # Retain a small receipt for entries that cannot be represented by a
    # final candidate. The normal, deferred and passive offers use positions
    # in the sealed candidate array and never copy their program or pixels.
    precluded=NamedTuple[]
    function exclude(source,action,question,reason,evidence)
        push!(precluded,(;source,action,question,reason,evidence))
    end
    scientific_questions = Dict{String,NamedTuple}()
    scientific_tests = Dict{String,Vector{NamedTuple}}()
    scientific_sources = Dict{String,Set{String}}()
    literal_evaluations = Dict{String,Union{Nothing,NamedTuple}}()
    literal_routes=Dict{String,NamedTuple}()
    literal_markers = Dict{String,NamedTuple}()
    scientific_domains=Dict{String,NamedTuple}()
    planning_proofs=Dict{String,NamedTuple}()
    function add(source,action,reason,question;separation=0,control=false,contrast=false,unvisited=false,information=0.0,
                 measure=nothing,identity=question,available=true,scientific=nothing,question_id=nothing)
        vote=nothing
        marker=nothing
        unscored=false
        if !isnothing(scientific)
            request=scientific.request
            digest=Parent.response_digest(request)
            record=(;science_scope...,action,request)
            vote=Parent.response_digest(record)
            scientific_questions[vote]=record
            if !isempty(scientific.tests)
                get!(scientific_tests,vote,scientific.tests)
                union!(get!(Set{String},scientific_sources,vote),scientific.reads)
            end
            identity=(Parent.action_key(action),digest)
            measure=(;request.kind,target=digest)
            if !isnothing(literal_available) && action["id"] in literal_available &&
                    (action["id"]!=6 || all(k->strict_integer(action[k]) && 0<=action[k]<64,("x","y")))
                evaluated=get!(() -> bound_literal_comparison(record,literal_worker;routes=literal_routes),literal_evaluations,vote)
                if !isnothing(evaluated)
                    separation=evaluated.separation
                    measure=evaluated.domain
                    literal=only(p for p in evaluated.literals if p.bit==evaluated.bit)
                    marker=(proof=Parent.response_digest(evaluated),literal.bit,literal.reader,literal.value)
                    literal_markers[vote]=marker
                elseif haskey(literal_routes,vote)
                    unscored=true
                    available=control=contrast=unvisited=false
                    information=0.0
                    separation=nothing
                end
                if action_comparison && !unscored
                    cases=literal_prediction_cases(request)
                    if !isnothing(cases) && length(cases)>=2
                        census=sort!(collect(keys(cases)))
                        scientific_domains[vote]=(;record.before_ref,record.context,census,
                            history=get(request.premise,:history,nothing))
                        # The old literal score remains in the evidence. The comparison scope
                        # now describes the model census, even if every output prediction agrees.
                        measure=scientific_domains[vote]
                    end
                end
            end
        end
        q = isnothing(question_id) ? service_question_key(source,identity) : question_id
        unit = unscored ? :unscored : source==:circuit || information>0 ? :nats : separation>0 || haskey(scientific_domains,vote) ? :excluded_models : control ? :control :
            contrast ? :controlled_contrast : unvisited ? :public_coverage : :observation
        comparison_domain=(;unit=string(unit),target=measure)
        direct_definitions=source==:effect_discrimination && reason=="distinguish_effect_definitions" && measure isa Vector{String}
        comparison_scope=direct_definitions ?
            compute_digest(Dict("unit"=>comparison_domain.unit,"target"=>measure)) : Parent.response_digest(comparison_domain)
        p=(;source,action,reason,question=q,subject=question,separation,control,contrast,unvisited,
            information,unit,comparison_domain,comparison_scope,ready=available && (source!=:circuit || information>0))
        push!(proposals,isnothing(vote) ? p : merge(p,(scientific_question=vote,)))
        isnothing(marker) || (proposals[end]=merge(last(proposals),(literal_count=marker,)))
    end
    function add_circuit(offers)
        for c in as_offers(offers)
            target = get(c.obligation,:comparison_scope,(get(c.obligation,:circuit,nothing),
                get(c.obligation,:weight_version,nothing),get(c.obligation,:targets,nothing)))
            if !(isfinite(c.information) && c.information>=0)
                id=service_question_key(:circuit,get(c.obligation,:question_scope,target))
                exclude(:circuit,c.action,id,:invalid_information,string(c.information))
                continue
            end
            add(:circuit,c.action,string(c.intent),get(c.obligation,:question_scope,target);
                contrast=c.information>0,information=c.information,measure=target)
            hasproperty(c.obligation,:output_distinction) &&
                (proposals[end]=merge(last(proposals),(;c.obligation.output_distinction)))
        end
    end
    add_circuit(circuit)
    for c in as_offers(contrast)
        ids = Parent.discrimination_definitions(c.forecasts)
        add(:effect_discrimination,c.action,"distinguish_effect_definitions",ids;separation=c.separation,measure=ids)
    end
    for q in open_questions
        probe=get(q,:residual_omission_probe,nothing)
        add(:effect_discrimination,q.action,get(q,:reason,"test_constructed_effect_output"),get(q,:definitions,[q.definition]);
            contrast=true,measure=q.definition,identity=q.identity,separation=Int(!isnothing(probe)))
        hasproperty(q,:regulation_probe) && (proposals[end]=merge(last(proposals),(;q.regulation_probe)))
        if hasproperty(q,:search_probe)
            q.search_probe.question==last(proposals).question || error("Changed search question")
            proposals[end]=merge(last(proposals),(;q.search_probe))
        end
        if hasproperty(q,:reverse_probe)
            q.reverse_probe.question==last(proposals).question &&
                !any(k->hasproperty(q,k),(:revision_probe,:search_probe,:factor_probe,:generated_probe,
                    :whole_probe,:regulation_probe,:observation_probe,:residual_omission_probe)) ||
                error("Changed or aliased directed question")
            proposals[end]=merge(last(proposals),(;q.reverse_probe))
        end
        if hasproperty(q,:revision_probe)
            q.revision_probe.question==last(proposals).question &&
                !any(k->hasproperty(q,k),(:search_probe,:factor_probe,:generated_probe,:whole_probe,
                    :regulation_probe,:observation_probe,:residual_omission_probe)) ||
                error("Changed or aliased revision question")
            proposals[end]=merge(last(proposals),(;q.revision_probe))
        end
        if hasproperty(q,:whole_probe)
            q.whole_probe.question==last(proposals).question &&
                !any(k->hasproperty(q,k),(:search_probe,:factor_probe,:generated_probe)) ||
                error("Changed or aliased whole question")
            proposals[end]=merge(last(proposals),(;q.whole_probe))
        end
        if hasproperty(q,:factor_probe)
            q.factor_probe.question==last(proposals).question && !hasproperty(q,:search_probe) ||
                error("Changed or aliased factor question")
            proposals[end]=merge(last(proposals),(;q.factor_probe))
        end
        hasproperty(q,:observation_probe) && (proposals[end]=merge(last(proposals),(;q.observation_probe)))
        hasproperty(q,:validation_queries) && (proposals[end]=merge(last(proposals),(;q.validation_queries)))
        hasproperty(q,:output_observation) && (proposals[end]=merge(last(proposals),(;q.output_observation)))
        isnothing(probe) || (proposals[end]=merge(last(proposals),(;q.residual_omission_probe)))
        hasproperty(q,:prepared_residual_omission) && (proposals[end]=merge(last(proposals),(;q.prepared_residual_omission)))
    end
    for offer in effect_offers
        p=offer.probe
        add(:effect_discrimination,offer.action,"test_generated_phase_relation",p.definitions;
            identity=("phase_writes",p.command,p.definitions))
        proposals[end]=merge(last(proposals),(effect_probe=p,))
    end
    for offer in generated_offers
        p=offer.probe
        add(:effect_discrimination,offer.action,"test_generated_route",[p.scope];
            identity=offer.identity,measure=p.scope,contrast=true)
        p.question==last(proposals).question || error("Changed generated question")
        proposals[end]=merge(last(proposals),(generated_probe=p,))
    end
    for offer in construction_offers
        add(:effect_discrimination,offer.action,"observe_construction_source",offer.question_family;
            identity=offer.id)
        proposals[end]=merge(last(proposals),(construction_probe=offer,))
    end
    repair_blocked=Dict{String,NamedTuple}()
    repair_tickets=Dict{Tuple{String,PublicActionKey},NamedTuple}()
    for offer in repair_offers
        r=offer.request
        available=!isnothing(offer.observation)
        add(:open_repair,offer.action,"observe_open_effect_revision",r.id;available,identity=r.id)
        p=last(proposals)
        if available
            proposals[end]=merge(p,(repair_probe=offer.observation,))
            repair_tickets[(p.question,Parent.action_key(p.action))]=offer
        else
            repair_blocked[p.question]=r
            proposals[end]=merge(p,(repair_request=r,))
        end
    end
    base = program ? :program : :base
    model_outputs = if !isnothing(receipt_goal)
        control_service_outputs((;item.action,item.chosen),nothing)
    elseif base==:base && item.reason=="published_joint_effects"
        outputs=control_service_outputs(item,nothing)
        isempty(outputs) && error("Joint control offer lost its applicable model outputs")
        outputs
    else
        NamedTuple[]
    end
    subject=(item.reason,Parent.action_key(item.action))
    identity=isempty(model_outputs) ? subject :
        (subject,[(q.port,q.channel,q.definition,q.definition_version,q.semantic_digest) for q in model_outputs])
    if !isnothing(receipt_goal)
        !program && !isempty(model_outputs) || error("A receipt goal has no frozen joint control outputs")
        identity=(identity,(receipt_goal.root_command,receipt_goal.state,receipt_goal.contract,receipt_goal.version))
    end
    add(base,item.action,item.reason,subject;identity,control=program || conditional || !isempty(model_outputs),
        unvisited=get(item,:unvisited,false),separation=isnothing(get(item,:experiment,nothing)) ? 0 : length(item.experiment["witnesses"]))
    isempty(model_outputs) || (proposals[end]=merge(last(proposals),(;model_outputs)))
    base==:base && conditional && hasproperty(spatial,:visual_continuation) &&
        (proposals[end]=merge(last(proposals),(conditional_control=true,)))
    isnothing(receipt_goal) || (proposals[end]=merge(last(proposals),(;receipt_goal)))
    baseline = last(proposals)
    tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    ticket_key(p) = (p.question,Parent.action_key(p.action))
    control_tickets=Dict{Tuple{String,PublicActionKey},NamedTuple}()
    control_rank_reads=Set{String}()
    prior_services=Dict{Tuple{String,String},NamedTuple}()
    previews=Dict{PublicActionKey,Any}()
    preview(action)=get!(() -> endpoint_preview(action),previews,Parent.action_key(action))
    function bind_control_use(use,refutation=control_refutation(control_index,use);item=nothing,origin=nothing)
        isnothing(use) && return
        p=last(proposals)
        if !isnothing(refutation)
            isnothing(use.grant) || error("A refuted control scope still has a live grant")
            push!(control_rank_reads,refutation.refutation.event)
            proposals[end]=merge(p,(ready=false,control=false,control_refutation=refutation))
            return
        end
        if !isnothing(control_index) && !isnothing(use.grant)
            push!(control_rank_reads,use.grant.event)
        end
        if control_routing
            gap=control_preflight(use,p,item,origin,science_scope,preview;index=control_index)
            if !isnothing(gap)
                # Block this use only. Other experiments for this same full
                # command retain their tickets and enter ordinary arbitration.
                preflight_gap=(;use.scope,reason=gap,wake=:rebind_required_queries)
                proposals[end]=merge(p,(;ready=false,control=false,preflight_gap))
                return
            end
            source=spatial_recheck_source(control_index,use)
            if !isnothing(source)
                push!(control_rank_reads,source.event)
                p=merge(p,(control_recheck=source,))
            end
        end
        if hasproperty(use,:metered_proof)
            proof=use.metered_proof
            union!(control_rank_reads,proof.reads,[proof.boundary])
            metered_offer=(;use.definition,use.training,proof)
            p=merge(p,(;metered_offer))
            if hasproperty(use,:return_receipt)
                union!(control_rank_reads,[use.return_receipt.previous,use.return_receipt.event])
                p=merge(p,(;use.return_receipt))
                if motion_priority && p.reason==Parent.REVISIT_SPATIAL_CONTROL && p.ready && p.control
                    priority=motion_priority_read(control_index,p.question,use.scope,use.return_receipt,withhold_priority)
                    get!(prior_services,(p.question,use.scope),priority)==priority || error("Different priority aliases")
                    union!(control_rank_reads,(f.event for f in priority.issued))
                end
            end
            use=Base.structdiff(use,(metered_proof=nothing,))
        end
        control_tickets[ticket_key(p)]=(;use,item,origin)
        proposals[end]=merge(p,(control_use=control_use_summary(use),))
    end
    control_blocked=Dict{String,NamedTuple}()
    function prepare_use(owner,it,use,identity;ports=nothing)
        chosen=get(it,:program_choice,get(it,:chosen,nothing))
        isnothing(chosen) && return true
        indices=isnothing(ports) ? eachindex(chosen.fragments) : ports
        fragments=chosen.fragments[indices]
        missing_binding=any(isnothing,fragments)
        assessment=if missing_binding
            false
        else
            assess_use((action=it.action,tests=[(;scope=:bound,fragments,expected=plan_channels(fragments))]))
        end
        (assessment isa Bool ? assessment : assessment.admitted) && return true
        role=get(assessment isa Bool ? (;) : assessment,:role,nothing)
        resource=get(assessment isa Bool ? (;) : assessment,:resource,nothing)
        missing_role=missing_binding || !isnothing(role) &&
            (!compute_has_value(role) || get(role.value,"entailed",false)!==true)
        missing=missing_role ? :role_binding : !isnothing(resource) && resource.status!=:proven ?
            :resource_output : :control_proof
        evidence=Parent.describe_control_evidence(owner,it,use,chosen,indices,missing,evidence_frame)
        add(owner,it.action,"await_required_control_proof",use;identity,available=false)
        original=last(proposals).question
        request=merge(evidence,(;original))
        proposals[end]=merge(last(proposals),(control_request=request,))
        control_blocked[original]=request
        if !isempty(evidence.outputs) || !isempty(evidence.roles)
            # A public observation can finish while the control premise is still open.
            # The original owner consumes its receipt on the next eligibility check.
            version=[(;r.port,r.channel,r.definition,r.definition_version,r.semantic_digest) for r in evidence.outputs]
            signature=semantic_hash([original,string(missing),Parent.action_key(it.action),version,evidence.roles,evidence.ports,evidence.reads])
            prior=get(service.blocked,original,nothing)
            if get(something(prior,(;)),:observed_scope,nothing)!=signature
                query=(;original,owner,missing,ports=evidence.ports)
                add(:control_observation,it.action,"observe_required_control_evidence",use;identity=query)
                proposals[end]=merge(last(proposals),(evidence=merge(request,(;signature)),))
            end
        end
        return false
    end
    for p in program_offers
        purpose = isnothing(p.forecast) ? nothing : (p.forecast.contract,p.forecast.target)
        use = (get(p.note,"service_question",p.note["use_scope"]),purpose)
        numeric = hasproperty(p.item,:program_numeric_probe)
        identity = numeric ? (use,Parent.action_key(p.item.action),
            [(f.instance,f.basis) for f in Parent.program_fragments(p.item)]) : use
        experimental = get(p.note,"purpose","execute_program") == "test_program_interface"
        interface=get(p.item,:program_interface,nothing)
        if !isnothing(interface)
            identity=(identity,get(p.note,"purpose","execute_program"))
            if !(interface.ready && (experimental || interface.qualified))
                exclude(:program,p.item.action,service_question_key(:program,identity),:interface_unavailable,
                    (;interface.ready,interface.qualified,experimental))
                continue
            end
        end
        prepare_use(:program,p.item,use,identity;ports=get(p.item,:program_ports,nothing)) || continue
        add(:program,p.item.action,p.item.reason,use;identity,control=!experimental,contrast=experimental)
        if !numeric
            outputs=control_service_outputs(p.item,get(p.item,:program_ports,nothing))
            isempty(outputs) || (proposals[end]=merge(last(proposals),(model_outputs=outputs,)))
            if experimental && !isnothing(interface) && !interface.qualified
                validation=(;definition=p.cursor.program.definition,interface=interface.revision.interface,
                    version=interface.revision.version,interface.domain,cell=string.(interface.cell))
                proposals[end]=merge(last(proposals),(;program_validation=validation))
            end
        end
        tickets[ticket_key(last(proposals))] = p
    end
    goal_rejections=NamedTuple[]
    for g in goal_offers
        purpose = g.note["goal"]["definition"]
        use = (purpose,g.note["operation"],Parent.action_key(g.item.action))
        binding=get(g.note,"command_role_query",nothing)
        scope=isnothing(binding) ? nothing : get(binding,:scope,nothing)
        identity=isnothing(scope) ? use : (use,scope)
        distinction=Parent.projected_distinction_marker(g.note)
        isnothing(distinction) || (identity=(use,distinction.question,distinction.phase,distinction.digest,distinction.node))
        scoped=get(g,:control_use,nothing)
        linked=haskey(g.note,"goal_plan") || haskey(g.note,"prepared_goal")
        continuation=get(g.note,"prepared_goal",get(g.note,"goal_plan",nothing))
        if linked && isnothing(scoped)
            exclude(:public_goal,g.item.action,service_question_key(:public_goal,identity),:missing_qualification,
                (;goal=purpose,operation=g.note["operation"],continuation))
            push!(goal_rejections,(;continuation,goal=purpose,g.item.action,operation=g.note["operation"],
                reason=:missing_qualification,question=nothing))
            continue
        end
        refutation=control_refutation(control_index,scoped)
        bound_item=linked ? (;g.item.action,chosen=get(g.item,:chosen,nothing)) : g.item
        probing=haskey(g.note,"policy_conflict_probe")
        lifting=haskey(g.note,"lift_probe")
        if lifting
            isnothing(scoped) && isnothing(scope) && !linked && !probing && !isnothing(distinction) &&
                g.note["operation"]=="test_control_abstraction" && g.note["status"]=="experimental" &&
                Tuple(g.note["lift_probe"]["action"])==Tuple(g.note["command"])==Parent.action_key(g.item.action) ||
                error("A joint distinction cannot grant control")
        end
        # An experimental contrast compares frozen public replies.
        # It makes no claim about the ranked item's control forecast.
        if isnothing(refutation) && isnothing(scope) && !hasproperty(g,:capability) && !probing && !lifting
            alternatives=get(g.item,:projected_choices,())
            prepared=if linked && !isempty(alternatives)
                all(r->prepare_use(:public_goal,(;g.item.action,chosen=r.choice),use,identity),alternatives)
            else
                prepare_use(:public_goal,bound_item,use,identity)
            end
            if !prepared
                linked && push!(goal_rejections,(;continuation,goal=purpose,g.item.action,operation=g.note["operation"],
                    reason=:missing_control_proof,question=service_question_key(:public_goal,identity)))
                continue
            end
        end
        control=qualify_control_uses ? !isnothing(scoped) && !isnothing(scoped.grant) : g.note["status"]=="ready"
        validation=!isnothing(scoped) && isnothing(scoped.grant)
        isnothing(scoped) || (identity=(identity,scoped.scope))
        root=get(g,:root_consequence,nothing)
        add(:public_goal,g.item.action,g.item.reason,use;identity,
            control,contrast=validation || g.note["status"] == "experimental",measure=isnothing(root) ? nothing : root.domain)
        if hasproperty(scoped,:contact_binding) && (!isnothing(scoped.grant) || !isnothing(refutation))
            # Ranking can rely on an old grant even when another action wins.
            # Preserve the current contact reading for independent replay.
            union!(control_rank_reads,scoped.contact_binding.reads)
            proposals[end]=merge(last(proposals),(;scoped.contact_binding))
        end
        bind_control_use(scoped,refutation;item=g.item,origin=g.note)
        hasproperty(g,:family_task) && (proposals[end]=merge(last(proposals),(;g.family_task,)))
        hasproperty(g,:capability) && (proposals[end]=merge(last(proposals),(;g.capability)))
        probing && (proposals[end]=merge(last(proposals),(policy_conflict_probe=g.note["policy_conflict_probe"],)))
        lifting && (proposals[end]=merge(last(proposals),(lift_probe=g.note["lift_probe"],)))
        if !isnothing(root)
            proposals[end]=merge(last(proposals),(;root_consequence=root))
            planning_proofs[root.domain.projection]=g.root_proof
        end
        if !isnothing(continuation) && !isnothing(continuation.previous)
            proposals[end]=merge(last(proposals),(goal_continuation=continuation,))
        end
        isnothing(distinction) || (proposals[end]=merge(last(proposals),(projected_distinction=distinction,)))
        isnothing(scope) || (proposals[end]=merge(last(proposals),(;program_binding_scope=scope)))
        if haskey(g.note,"preparation_query")
            probe=(goal=g.note["goal"],preimage=g.note["preparation_query"],operation=g.note["operation"])
            proposals[end]=merge(last(proposals),(;preparation_probe=probe))
        end
        if isnothing(scope) && (g.note["operation"]=="regress_public_goal" ||
                !isnothing(scoped) && g.note["operation"]=="observe_goal_preimage")
            outputs=control_service_outputs(bound_item,nothing)
            isempty(outputs) || (proposals[end]=merge(last(proposals),(model_outputs=outputs,)))
        end
        tickets[ticket_key(last(proposals))] = g
    end
    output_distinctions = if !isnothing(distinguish_outputs)
        controls = [(;proposal=p,ticket=tickets[ticket_key(p)]) for p in proposals
            if p.ready && haskey(tickets,ticket_key(p))]
        distinctions=distinguish_outputs(controls)
        add_circuit(distinctions.offers)
        distinctions
    end
    if !isnothing(spatial)
        action=Dict("id"=>spatial.id)
        site=(spatial.reason,get(spatial,:frontier,nothing))
        scope=get(spatial,:probe_scope,nothing)
        subject=isnothing(scope) ? site : (site...,scope)
        identity=hasproperty(spatial,:survey_domain) ? (subject...,spatial.survey_domain) :
            isnothing(scope) ? subject : (subject...,Parent.action_key(action))
        if !isnothing(control_index) && !isnothing(spatial_use)
            identity=(identity,spatial_use.scope)
        end
        continuation=get(spatial,:visual_continuation,nothing)
        observe_frontier=observes_visual_frontier(spatial)
        control=!observe_frontier && (qualify_control_uses ? !isnothing(spatial_use) && !isnothing(spatial_use.grant) :
            continuing_contact || get(spatial,:effect_gain,0)>0 || !isnothing(get(spatial,:pose,nothing)))
        if !isnothing(continuation)
            identity=(identity,continuation.previous.event,continuation.next.before,continuation.next.landing)
        end
        survey_gate=if !isnothing(frontier) && spatial.reason=="inspect_unseen_neighborhood"
            agenda=frontier.agenda
            failed=observed_failure_index(agenda,frontier.context,Parent.action_key(action),agenda.previous)
            (;survey=get(spatial,:survey,nothing),failed=isnothing(failed) ? nothing : relation_ref(agenda.samples[failed]))
        end
        survey_ready=isnothing(survey_gate) || (!isnothing(survey_gate.survey) && isnothing(survey_gate.failed))
        add(:spatial,action,spatial.reason,subject;identity,available=survey_ready,
            control,contrast=observe_frontier || !isnothing(spatial_use) && !control)
        isnothing(survey_gate) || (proposals[end]=merge(last(proposals),(;survey_gate)))
        if spatial_start_version>=2 && !control
            retry=contact_retry_witness(spatial,science_scope;require_binding=spatial_start_version>=4)
            isnothing(retry) || (proposals[end]=merge(last(proposals),(contact_retry=retry,)))
        end
        observe_frontier || bind_control_use(spatial_use;origin=spatial)
        if !isnothing(continuation)
            continuation.previous.event==get(something(science_scope,(;)),:before_ref,nothing) &&
                continuation.next.prepares && continuation.next.action==action &&
                continuation.next.before==spatial.role && continuation.next.landing==spatial.destination &&
                !get(spatial,:executes_contact,false) || error("A visual continuation lost the confirmed preparation")
            if observe_frontier
                continuation.next.landing==spatial.frontier &&
                    isnothing(continuation.next.signal_after) && isnothing(get(spatial,:expected,nothing)) &&
                    isnothing(get(spatial,:contact,nothing)) &&
                    spatial.reason=="experiment_on_unknown_visual_effect" ||
                    error("A visual frontier experiment changed its frozen landing or unknown outcome")
            end
            proposals[end]=merge(last(proposals),(;visual_continuation=continuation))
        end
        if hasproperty(spatial,:visual_terminal_continuation)
            terminal=spatial.visual_terminal_continuation
            terminal.previous.event==get(something(science_scope,(;)),:before_ref,nothing) &&
                !terminal.next.prepares && terminal.next.action==action &&
                terminal.next.before==spatial.role && terminal.next.landing==spatial.destination &&
                get(spatial,:executes_contact,false) || error("Terminal contact changed its revalidated experimental step")
            proposals[end]=merge(last(proposals),(visual_terminal_continuation=terminal,))
        end
        if hasproperty(spatial,:survey_scope)
            proposals[end]=merge(last(proposals),(;spatial.survey_scope))
        end
    end
    for row in spatial_services
        use,origin=row.use,row.origin
        d=use.definition
        grant=active_control_grant(control_index,use.scope)
        grant==use.grant && d.owner==:spatial && Parent.response_digest(d)==use.scope &&
            !isnothing(grant)==(origin.reason==Parent.REVISIT_SPATIAL_CONTROL) ||
            error("Spatial service lost its original permission")
        subject=(origin.reason,origin.frontier)
        add(:spatial,d.action,origin.reason,subject;identity=(subject,use.scope),
            control=!isnothing(grant),contrast=isnothing(grant))
        witness=(;version=1,row.witness,origin,definition=d)
        proposals[end]=merge(last(proposals),(spatial_service=witness,))
        union!(control_rank_reads,use.training,[row.witness])
        bind_control_use(use;origin)
    end
    suppliers=Set{String}()
    for contract in operational_offers
        (;row,subject,offer)=contract
        key=offer.command
        row.command==key && 1<=key[1]<=6 && row.admitted &&
            row.question==service_question_key(:operational,subject) &&
            row.supplier==service_question_key(:operational,(row.question,key)) &&
            row.supplier ∉ suppliers && !isempty(offer.positive) && !isempty(offer.negative) &&
            row.target==semantic_hash(offer.targets) && row.priority==offer.priority &&
            row.origin==offer.origin==subject[2] && row.group==offer.group==subject[3] ||
            error("Unbound or repeated operational supplier")
        push!(suppliers,row.supplier)
        command=key[1]==6 ? click_action(key[2:3]) : Dict("id"=>key[1])
        add(:operational,command,"test_operational_effect",subject;contrast=true)
        operational_probe=(;row.slot,row.supplier,row.priority,row.experiment,row.target)
        proposals[end]=merge(last(proposals),(;operational_probe,operational_vote=row.target))
    end
    intervention_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    for option in as_offers(intervention)
        candidate=get(option,:candidate,nothing)
        binding = isnothing(candidate) ? nothing : candidate.instance
        purpose = get(option,:effect_experiment,get(option,:changed_context,nothing))
        subject = (option.reason,Parent.action_key(option.action),binding,get(something(purpose,(;)),:comparison,nothing),
            get(something(purpose,(;)),:producers,nothing),get(something(purpose,(;)),:context,nothing))
        if option.reason=="distinguish_changed_object_context"
            # A context digest alone cannot establish which earlier public
            # intervention, appearance and count this comparison depends on.
            subject=(subject...,option.changed_context)
        end
        scientific=isnothing(science_scope) || option.reason!="extend_observed_object_effect" || !isnothing(option.goal) ? nothing :
            bound_effect_question(purpose,get(option,:tests,()))
        add(:intervention,option.action,option.reason,subject;control=!isnothing(option.goal),scientific)
        if hasproperty(option,:common_probe)
            key=Parent.action_key(option.action)
            key==option.common_probe.command && isnothing(option.goal) &&
                (key[1]==6 && option.reason=="probe_visible_object" && !isnothing(candidate) &&
                    candidate.point==key[2:3] && get(option,:probe,nothing)==:representative ||
                 Parent.CommonControl.measured_coordinate(option,key) ||
                 1<=key[1]<=5 && option.reason=="sample_action_alternative") ||
                error("Common experiment requires a legal uncommitted binding")
            proposals[end]=merge(last(proposals),(;option.common_probe))
        end
        if hasproperty(option,:placement_probe)
            Parent.ordinary_click(last(proposals)) || error("Placement comparison requires a visible intervention")
            proposals[end]=merge(last(proposals),(;option.placement_probe))
        end
        if hasproperty(option,:form_probe)
            Parent.ordinary_click(last(proposals)) || error("Form contrast requires a visible intervention")
            proposals[end]=merge(last(proposals),(;option.form_probe))
        end
        if hasproperty(option,:motion_probe)
            isnothing(option.goal) && option.reason=="sample_action_alternative" && 1<=option.action["id"]<=5 ||
                error("A prospective landing is only an experimental question")
            proposals[end]=merge(last(proposals),(;option.motion_probe))
        end
        if hasproperty(option,:operator_probe)
            isnothing(option.goal) && option.reason=="sample_action_alternative" && 1<=option.action["id"]<=5 ||
                error("An operator probe may only reopen a legal uncommitted primitive")
            proposals[end]=merge(last(proposals),(;option.operator_probe))
        end
        if hasproperty(option,:permutation_probe)
            isnothing(option.goal) && option.reason=="probe_visible_object" ||
                error("A hypothetical assignment can only motivate a visible intervention")
            proposals[end]=merge(last(proposals),(;option.permutation_probe))
        end
        if hasproperty(option,:slot_probes)
            isnothing(option.goal) && option.reason=="probe_visible_object" && !isempty(option.slot_probes) ||
                error("An untested slot analogy can only request a visible probe")
            proposals[end]=merge(last(proposals),(;option.slot_probes))
        end
        if hasproperty(option,:pulse_probe)
            isnothing(option.goal) && option.reason=="probe_visible_object" ||
                error("A transient permits only an exploratory question")
            proposals[end]=merge(last(proposals),(;option.pulse_probe))
        end
        intervention_tickets[ticket_key(last(proposals))] = option
    end
    relation_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    endpoint_blocked=Dict{String,Symbol}()
    # Same frozen owner, not merely equal commands. Distinct transition
    # tables on one command cannot share a domain without a new proof.
    carriers=IdDict{Any,NamedTuple}()
    # Keep the original supplier's question. A frontier omission is
    # justified by its preparation identity across all prior suppliers.
    prepared_keys=Set{Tuple}()
    for (source,offers) in ((:relation,as_offers(relation)),(:endpoint,as_offers(endpoint))), task in offers
        trials=get(task,:transitions,())
        carrier=get!(carriers,trials) do
            Parent.transition_carrier(trials)
        end
        ids=carrier.ids
        question_id=nothing
        subject = (task.intent,Parent.action_key(task.action),ids,sort!(unique(t.key for t in get(task,:tests,()) if hasproperty(t,:key))),
            get(task,:obligation,nothing))
        obligation=something(get(task,:obligation,nothing),(;))
        preparation=get(task,:preparation,nothing)
        preparation_key=isnothing(preparation) ? nothing : frontier_preparation_identity(preparation)
        role_binding=get(task,:role_binding_probe,nothing)
        scoped=get(task,:control_use,nothing)
        observed_history=get(obligation,:history,nothing)
        continuation=prospective_history_ticket(observed_history)
        history_identity=hasproperty(observed_history,:scope) && hasproperty(observed_history,:state) ?
            (observed_history.scope,observed_history.state) : observed_history
        port=source==:endpoint && hasproperty(obligation,:endpoint_variable)
        domain=if port
            # The target port owns the question. Do not build the general
            # command-wide identity just to replace it below.
            (task.intent,Parent.action_key(task.action),obligation.endpoint_variable,obligation.predicate,
                String[m.definition for m in obligation.models])
        elseif !isnothing(scoped)
            (task.intent,scoped.scope)
        elseif !isnothing(role_binding)
            (task.intent,hasproperty(role_binding,:residual) ? role_binding.residual.definition : role_binding.scope)
        elseif !isnothing(preparation)
            preparation_key
        elseif !isnothing(continuation)
            (:future_sequence,continuation)
        elseif task.intent==:test_conditional_history
            (:conditional_history,obligation.definition,obligation.node,obligation.before)
        elseif task.intent==:test_context_transfer
            (:context_transfer,obligation.definition,obligation.key)
        elseif task.intent==:test_context_suffix
            (:ordered_suffix,obligation.definition,obligation.key)
        elseif task.intent==:test_history_response && hasproperty(obligation,:transfer)
            basis=obligation.transfer.basis
            (:history_projection,obligation.context,basis.cutoff,basis.proof,obligation.current,
                Parent.action_key(task.action),obligation.observed_response)
        elseif task.intent==:prepare_history_response
            (task.intent,obligation.model_ref,obligation.column,obligation.prefix,obligation.step)
        else
            (task.intent,Parent.action_key(task.action),ids,subject[4],
                [(k,get(obligation,k,nothing)) for k in (:context,:previous_context,:target,:producer,:producers,
                    :scope,:sought,:relation,:expected,:binding,:region,:step,:first,:next,:action,:failure) if haskey(obligation,k)],
                history_identity,
                task.intent in (:probe_partition_binding,:test_delayed_effect) ? get(obligation,:source,get(obligation,:prefix,nothing)) : nothing)
        end
        ready=true
        measure=isempty(ids) ? domain : ids
        if port
            measure=(obligation.endpoint_variable,last(domain))
            id=question_id=service_question_key(source,domain)
            if !get(task,:endpoint_ready,true)
                ready=false
                endpoint_blocked[id]=:endpoint_binding_or_models_unavailable
            end
            previous=get(service.pending,id,nothing)
            if !isnothing(previous) && get(previous,:observation,nothing)!==nothing &&
                    previous.observation.attempt==Parent.endpoint_question_attempt(obligation)
                ready=false
                endpoint_blocked[id]=:unchanged_endpoint_evidence
            end
        end
        scientific=isnothing(science_scope) || source!=:relation || task.intent!=:test_concrete_effect ? nothing :
            bound_effect_question(get(task,:obligation,nothing),get(task,:tests,()))
        control=isnothing(scoped) ? (task.intent in (:recover_confirmed_progress,:continue_outcome_relation) ||
            task.intent==:complete_preparation && !hasproperty(obligation,:trial)) && qualify(task) :
            !isnothing(scoped.grant)
        add(source,task.action,string(task.intent),subject;identity=domain,measure,available=ready,scientific,control,question_id,
            separation=max(get(task,:separation,0),get(task,:intent,nothing) == :distinguish_response_model ? 1 : 0),
            contrast=task.intent in (:probe_blocked_query,:test_context_suffix,:test_context_transfer,:test_conditional_history) ||
                (!isnothing(scoped) && !control) || get(task,:information,0.0)>0 ||
                carrier.contrast)
        bind_control_use(scoped;origin=role_binding)
        if !isnothing(preparation)
            push!(prepared_keys,preparation_key)
            proposals[end]=merge(last(proposals),(frontier_preparation=preparation,))
        end
        isnothing(role_binding) || (proposals[end]=merge(last(proposals),(role_binding_probe=role_binding,)))
        if source==:endpoint && ready && hasproperty(task,:endpoint_repetition)
            proposals[end]=merge(last(proposals),(;task.endpoint_repetition))
        end
        hasproperty(task,:endpoint_ready) && (proposals[end]=merge(last(proposals),(;task.endpoint_ready)))
        hasproperty(task,:action_object_read) && (proposals[end]=merge(last(proposals),(;task.action_object_read)))
        # The frozen role question reads the receipt alongside the ordinary relation task.
        if isnothing(role_binding)
            relation_tickets[(last(proposals).question,Parent.action_key(task.action))] = task
        end
    end
    experiment_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    for offer in as_offers(experiment)
        purpose=get(offer,:obligation,nothing)
        scope=isnothing(purpose) ? (:public_parameters,offer.round) : (:prefix_contrast,purpose.prefix,purpose.baseline)
        add(:experiment,offer.action,"distinguish_public_experiment",(scope,Parent.action_key(offer.action));
            contrast=!isnothing(purpose),unvisited=isnothing(purpose))
        experiment_tickets[ticket_key(last(proposals))]=offer
    end
    if !isnothing(policy)
        obligation=get(policy,:obligation,nothing)
        if qualify(policy)
            add(:relation_policy,policy.action,"execute_relation_policy",obligation;control=continuing_policy || !policy_yield)
        else
            exclude(:relation_policy,policy.action,service_question_key(:relation_policy,obligation),
                :policy_unqualified,false)
        end
    end
    isnothing(confirmation) || add(:repeat_confirmation,confirmation.action,"confirm_changed_action",
        (confirmation.origin,get(confirmation,:question,nothing),get(confirmation,:mode,nothing));contrast=true)
    if !isnothing(comparison) && comparison.stage != :repeat
        add(:effect_comparison,comparison.action,string(comparison.stage),(comparison.series.reads[2],comparison.stage);
            contrast=true)
    end
    frontier_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    if !isnothing(frontier)
        for task in frontier_offers(frontier.search,frontier.agenda,frontier.observation,frontier.decision,intervention,item.action;
                residual_search=get(frontier,:residual_search,nothing))
            scope=task.obligation
            preparation=get(task,:preparation,nothing)
            subject=(task.intent,Parent.action_key(task.action),get(scope,:context,frontier.context),
                get(scope,:target,nothing),get(scope,:future_experiment,nothing),get(scope,:purpose,nothing))
            identity=isnothing(preparation) ? subject : frontier_preparation_identity(preparation)
            if !isnothing(preparation)
                if identity in prepared_keys
                    question=service_question_key(:frontier,identity)
                    exclude(:frontier,task.action,question,:duplicate_preparation,question)
                    continue
                end
                push!(prepared_keys,identity)
            end
            residual=!isnothing(preparation) && hasproperty(preparation.question,:residual)
            add(:frontier,task.action,string(task.intent),subject;identity,contrast=residual,
                unvisited=task.intent==:distinguish_public_frontier)
            isnothing(preparation) || (proposals[end]=merge(last(proposals),(frontier_preparation=preparation,)))
            frontier_tickets[ticket_key(last(proposals))]=task
        end
    end
    if !isempty(control_blocked)
        bound=Set(p.question for p in proposals if p.ready && haskey(control_blocked,p.question))
        filter!(proposals) do p
            (!hasproperty(p,:evidence) || p.evidence.original ∉ bound) && return true
            exclude(p.source,p.action,p.question,:already_bound,p.evidence.original)
            return false
        end
    end
    for (i,p) in pairs(proposals)
        ticket=get(tickets,ticket_key(p),nothing)
        isnothing(ticket) && continue
        plan=if p.source==:program
            repair=hasproperty(ticket.cursor,:repair) && !isnothing(ticket.cursor.repair)
            forecast_length=isnothing(ticket.forecast) ? 0 : length(get(ticket.forecast,:path,()))
            (;repair,step=ticket.cursor.next_step,forecast_length)
        else
            linked=haskey(ticket.note,"goal_plan") || haskey(ticket.note,"prepared_goal")
            binding=p.reason=="observe_program_binding" &&
                !isnothing(get(something(get(ticket.note,"command_role_query",nothing),(;)),:scope,nothing))
            (;linked,binding)
        end
        proposals[i]=merge(p,(planning_service=plan,))
    end
    available = filter(p->p.ready,proposals)
    questions = Set(p.question for p in available)
    retired_controls=Set(p.question for p in proposals if hasproperty(p,:control_refutation) && p.question ∉ questions)
    endpoint_pending=Set(id for (id,row) in service.pending if row.source==:endpoint && hasproperty(row,:observation))
    for id in setdiff(endpoint_pending,questions)
        get!(endpoint_blocked,id,:endpoint_binding_or_models_unavailable)
    end
    # More than one binding may answer the same original question.
    for id in intersect(keys(control_blocked),questions)
        delete!(control_blocked,id)
    end
    blocked=sort!(collect(union(setdiff(service.remaining,questions,retired_controls),keys(endpoint_blocked),
        keys(control_blocked),keys(repair_blocked))))
    domain(offers)=service_domain(offers,service,endpoint_pending,protect_opportunities,remaining_actions,
                                  projected_predecessor,control_index;priorities=prior_services)
    primary=domain(available)
    (;fresh,round_ready,history_starts,history_continuations,visual_continuations,branch_continuations)=primary
    service_index=length(service.receipts)
    settings=(;revisits,repeated_inputs,service_projection,preservation,preservation_feedback_version,scope_rotation_version,planning_proofs,enabled=action_comparison,tradeoffs=action_tradeoffs,compatible=compatible_service_votes,
        before_ref=get(something(science_scope,(;)),:before_ref,nothing),records=scientific_questions,scientific_domains,
        compact=compact_distinction,finite_route,protect=protect_opportunities,
        remaining=remaining_actions,experiment_deadline_version,joint_service,control_routing)
    context_for(d)=(;d.history_starts,d.visual_continuations,d.committed_control,spatial_start_version,
        d.fresh,coverage_service,window_history,service_index,d.history_offer,
        settings=merge(settings,(branches=d.branch_continuations,history=d.history_continuations)))
    context_round=context_for(primary)
    compare_routes=permutation_routes && any(p->hasproperty(p,:permutation_probe),available)
    phase_routes && !source_routes && error("Phase comparison requires source replay")
    supplier(p)=proposal_source(p;phase=phase_routes)
    replay_sources=source_routes && any(p->!isnothing(supplier(p)),available)
    trace_information=information_routing && (!isnothing(information_order) || any(p->p.source==:circuit,proposals))
    grouped=Parent.command_groups(available)
    original=decide_experiment_round(available,round_ready,context_round;grouped,record=compare_routes || replay_sources || trace_information)
    circuit_routes=trace_information ?
        information_routes(proposals,information_order,service,domain,context_for,original,primary) : nothing
    permutation_route=compare_routes ?
        compare_permutation_routes(available,round_ready,context_round,original.trace;grouped) : nothing
    common_route=nothing
    if any(p->hasproperty(p,:common_probe),available)
        started=time_ns()
        withdrawn=NamedTuple[]
        for p in available
            if !hasproperty(p,:common_probe)
                push!(withdrawn,p)
            elseif !p.common_probe.supplied
                push!(withdrawn,Base.structdiff(p,(;common_probe=nothing)))
            end
        end
        if !isempty(withdrawn)
            prior=domain(withdrawn)
            unassisted_round=decide_experiment_round(withdrawn,prior.round_ready,context_for(prior);record=true)
            actual=original.ranked_group.choice
            other=unassisted_round.ranked_group.choice
            common_route=(;version=1,without=unassisted_round.trace,
                changed_command=other.action!=actual.action,changed_question=other.question!=actual.question,
                elapsed_ns=Int(time_ns()-started))
        end
    end
    (;priority,spatial_starts,round_ready,history_review,history_wait,release,
        comparison_inputs,coverage_start,ranked_group)=original
    (;group,choice,counts)=ranked_group
    history_release=isnothing(release) ? nothing : merge(release,(selected=choice.question in release.added,))
    action_comparison_report=ranked_group.comparison
    routing=if control_routing
        mode=ranked_group.recheck
        # Freeze the no-priority alternative before the public receipt. A
        # different question on one command is not an action change.
        unassisted=if isnothing(mode)
            choice
        else
            inputs=merge(comparison_inputs,(control_routing=false,))
            select_action_group(available,isempty(priority) ? round_ready : priority,
                round_ready,service_index,inputs;grouped).choice
        end
        (;version=1,mode,without=(;unassisted.question,unassisted.action,unassisted.control),
            changed_command=choice.action!=unassisted.action,changed_question=choice.question!=unassisted.question)
    end
    # The selected binding will cease to be unmeasured after this receipt.
    # A matching comparison can read it without competing for a command.
    shared_context_questions = sort!([p.question for p in group if p.source==:relation &&
        p.reason=="distinguish_changed_context" && p.question ∉ round_ready])
    unique!(shared_context_questions)
    program_bindings=Dict{String,Dict}()
    for p in group
        p.source==:public_goal && hasproperty(p,:planning_service) && p.planning_service.binding || continue
        note=tickets[ticket_key(p)].note
        binding=get(note,"command_role_query",nothing)
        !isnothing(binding) && !isnothing(get(binding,:scope,nothing)) || continue
        program_bindings[p.question]=note
    end
    repair_questions=sort!(unique(p.question for p in group if hasproperty(p,:repair_probe)))
    shared_role_controls=sort!(unique(p.question for p in group if hasproperty(p,:role_binding_probe) &&
        get(get(p,:control_use,(;)),:mode,nothing)==:adopt))
    # The winner and all votes have already been fixed. An ordinary public
    # observation can now be read on an exactly matching command, without
    # promoting it to a ranking vote or authorizing any other action.
    observation_companions=String[]
    if share_observations
        compatible_service_votes || error("Unranked observations need separate service and vote sets")
        for p in group
            hasproperty(p,:observation_probe) && p.question ∉ round_ready || continue
            p.source==:effect_discrimination && p.reason=="test_unclaimed_observation" &&
                !p.control && p.ready && p.action==choice.action==p.observation_probe.action &&
                p.observation_probe.mode=="repeat" && !hasproperty(p,:control_use) ||
                error("Unqualified observation companion")
            push!(observation_companions,p.question)
        end
        allunique(observation_companions) || error("Repeated observation companion")
        sort!(observation_companions)
    end
    regulation_companions=String[p.question for p in group if hasproperty(p,:regulation_probe) &&
        p.question ∉ round_ready]
    length(regulation_companions)<=1 || error("Repeated regulation experiment")
    ready = union(round_ready,shared_context_questions,keys(program_bindings),repair_questions,observation_companions,
        regulation_companions)
    # These references describe every proposal served by the one public command.
    served = sort!(collect(union(intersect(ready,Set(p.question for p in group)),shared_role_controls)))
    contrasts=NamedTuple[]
    function without_source(source)
        any(p->supplier(p)===source,available) || return choice
        remaining=filter(p->supplier(p)!==source,available)
        kept=Set(p.question for p in remaining)
        eligible=intersect(round_ready,kept)
        preferred=intersect(priority,kept)
        isempty(eligible) && (eligible=kept)
        # Late deletion is retained as a separate, narrower comparison.
        late=select_action_group(remaining,isempty(preferred) ? eligible : preferred,eligible,
            service_index,comparison_inputs).choice
        replay_sources || return late
        # These suppliers generate independent, non-controlling offers.
        # Drop their inputs before admitting candidates. Other suppliers can
        # share their already frozen inputs, never the resulting service round.
        removed=Int[]
        candidates=NamedTuple[]
        for (i,p) in pairs(proposals)
            if supplier(p)===source
                !p.control && !hasproperty(p,:scientific_question) && !hasproperty(p,:planning_service) ||
                    error("Source affects other proposal generators")
                push!(removed,i)
            elseif p.ready
                push!(candidates,p)
            end
        end
        rebuilt=domain(candidates)
        next=decide_experiment_round(candidates,rebuilt.round_ready,context_for(rebuilt);record=true)
        other=next.ranked_group.choice
        row=(;source,removed,late=(;late.question,late.action),
            round=service.number+rebuilt.fresh,independent=sort!(collect(rebuilt.round_ready)),
            history=sort!(collect(rebuilt.history_starts)),branches=sort!(collect(rebuilt.branch_continuations)),
            replay=next.trace,changed_candidates=next.trace.eligible!=original.trace.eligible,
            changed_question=other.question!=choice.question,changed_command=other.action!=choice.action)
        if source in (:phase_relation,:operational)
            # Preserve only the phase offers' own paid votes. Admission,
            # priority and reopening of every other offer come from a round
            # computed without the new supplier. No new visit is consumed.
            own=Set(p.question for p in available if supplier(p)===source)
            isdisjoint(own,kept) || error("A source question aliases an independent vote")
            direct=union(next.round_ready,intersect(round_ready,own))
            prefer=union(next.priority,intersect(priority,own))
            voted=select_action_group(available,isempty(prefer) ? direct : prefer,direct,
                service_index,next.comparison_inputs;grouped).choice
            restored=select_action_group(available,isempty(priority) ? round_ready : priority,
                round_ready,service_index,comparison_inputs;grouped).choice
            (restored.question,restored.action)==(choice.question,choice.action) ||
                error("Restoring the source vote changed the frozen dispatch")
            row=merge(row,(direct_only=(;eligible=sort!(collect(direct)),priority=sort!(collect(prefer)),
                choice=(;voted.question,voted.action)),restored=(;restored.question,restored.action)))
        end
        push!(contrasts,row)
        return other
    end
    without_comparison=without_source(:comparison)
    without_query=without_source(:query)
    without_joint_method=without_source(:joint_method)
    without_circuit=without_source(:circuit)
    replay_sources && without_source(:regulation)
    replay_sources && phase_routes && without_source(:phase_relation)
    replay_sources && without_source(:operational)
    replay_sources && without_source(:generated_route)
    replay_sources && without_source(:search_experiment)
    replay_sources && without_source(:factor_experiment)
    replay_sources && without_source(:whole_experiment)
    replay_sources && without_source(:revision_experiment)
    replay_sources && without_source(:reverse_experiment)
    source_replay=replay_sources ? (;version=1,actual=original.trace,contrasts) : nothing
    plan=isnothing(ranked_group.plan) ? planning_service(group,choice,round_ready) : ranked_group.plan
    program_ticket,goal_ticket=plan.program,plan.goal
    if !isnothing(program_ticket) && program_ticket.question ∉ ready
        push!(ready,program_ticket.question)
        push!(served,program_ticket.question)
        sort!(served)
    end
    selected_tickets=plan.questions
    filter!(q->!haskey(tickets,(q,Parent.action_key(choice.action))) || q in selected_tickets,served)
    # Ranking, protected continuations, planning tickets and deletion replay
    # are all fixed here. An experiment can read this very command, never a
    # preparation or a request to continue an unselected plan.
    if compatible_service_votes && any(c->c.source===:generated_route && !c.changed_command,contrasts)
        for p in group
            hasproperty(p,:generated_probe) && p.generated_probe.kind=="experiment" &&
                p.question ∉ round_ready || continue
            p.ready && p.source==:effect_discrimination && p.reason=="test_generated_route" &&
                !p.control && !hasproperty(p,:control_use) && p.action==choice.action &&
                p.generated_probe.command==Parent.action_key(choice.action) && p.question ∉ served ||
                error("Invalid unranked generated experiment")
            push!(ready,p.question)
            push!(served,p.question)
        end
        sort!(served)
    end
    # The original vote, winner, planned continuations and deletion replay
    # are immutable. Only a paid, exactly matching, non-causing observation
    # can now serve an already proposed question without giving it a vote.
    if compatible_service_votes && any(c->c.source===:search_experiment &&
            !c.changed_command && !c.changed_question,contrasts)
        for p in group
            hasproperty(p,:search_probe) && p.question ∉ round_ready || continue
            p.ready && !p.control && !hasproperty(p,:control_use) &&
                p.source==:effect_discrimination && p.reason=="test_search_experiment" &&
                p.action==choice.action && p.search_probe.command==Parent.action_key(choice.action) &&
                p.search_probe.question==p.question && p.question!=choice.question && p.question ∉ served ||
                error("Invalid passive search observation")
            push!(ready,p.question)
            push!(served,p.question)
        end
        sort!(served)
    end
    if compatible_service_votes && any(c->c.source===:revision_experiment &&
            !c.changed_command && !c.changed_question,contrasts)
        for p in group
            hasproperty(p,:revision_probe) && p.question ∉ round_ready || continue
            p.ready && !p.control && !hasproperty(p,:control_use) &&
                p.source==:effect_discrimination && p.reason=="test_revision_alternatives" &&
                p.action==choice.action && p.revision_probe.command==Parent.action_key(choice.action) &&
                p.revision_probe.question==p.question && p.question!=choice.question && p.question ∉ served ||
                error("Invalid passive revision observation")
            push!(ready,p.question)
            push!(served,p.question)
        end
        sort!(served)
    end
    control_offers=NamedTuple[]
    if control_collection
        for q in served
            source=get(control_tickets,(q,Parent.action_key(choice.action)),nothing)
            isnothing(source) && continue
            i=findfirst(p->p.question==q && p.ready,group)
            isnothing(i) && continue
            proposal=q==choice.question ? choice : group[i]
            participation=q==choice.question ? :dispatch : :accompanying_validation
            push!(control_offers,(;source...,proposal,participation))
        end
    end
    sources = unique(p.source for p in group if p.question in served)
    function lookup(p)
        return isnothing(p) ? nothing : tickets[ticket_key(p)]
    end
    function same_action_ticket(table)
        key = ticket_key(choice)
        haskey(table,key) && return table[key]
        entry = findfirst(p->p.question in round_ready && p.question in served && haskey(table,ticket_key(p)),group)
        return isnothing(entry) ? nothing : table[ticket_key(group[entry])]
    end
    intervention_offer = same_action_ticket(intervention_tickets)
    relation_offer = same_action_ticket(relation_tickets)
    experiment_offer = same_action_ticket(experiment_tickets)
    if !isnothing(experiment_offer)
        duties=[(;question=q,proposal=experiment_tickets[(q,Parent.action_key(choice.action))]) for q in served
            if haskey(experiment_tickets,(q,Parent.action_key(choice.action)))]
        experiment_offer=merge(experiment_offer,(;duties))
    end
    frontier_task = same_action_ticket(frontier_tickets)
    frontier_routes = if receipt_frontier_routes
        prepared=filter(p->p.source==:frontier && p.question in served &&
            hasproperty(p,:frontier_preparation),group)
        sort!(prepared;by=p->(p.question!=choice.question,isempty(get(p.frontier_preparation,:executed,())),
            !hasproperty(p.frontier_preparation,:policy_sha256),p.question))
        if choice.source!=:frontier && !isempty(prepared)
            frontier_task=frontier_tickets[ticket_key(first(prepared))]
        end
        [(;p.question,route=frontier_tickets[ticket_key(p)].route) for p in prepared]
    else
        for p in group
            p.question in served && hasproperty(get(p,:frontier_preparation,nothing),:policy_sha256) || continue
            frontier_task=frontier_tickets[ticket_key(p)]
            break
        end
        nothing
    end
    program_binding_offers=[(;question,note=program_bindings[question]) for question in sort!(collect(keys(program_bindings)))]
    repair_bindings=Dict(q=>repair_tickets[(q,Parent.action_key(choice.action))].fragments for q in served
        if haskey(repair_tickets,(q,Parent.action_key(choice.action))))
    scientific_readers=Dict(p.scientific_question=>(;record=scientific_questions[p.scientific_question],
            tests=scientific_tests[p.scientific_question],reads=sort!(collect(scientific_sources[p.scientific_question])),
            literal_count=get(literal_markers,p.scientific_question,nothing))
        for p in group
        if p.question in served && hasproperty(p,:scientific_question) && haskey(scientific_tests,p.scientific_question))
    return (;choice,baseline,precluded,native_agenda=ranked_group.native_agenda,control_routing=routing,candidates=proposals,repair_bindings,repair_blocked,repair_questions,frontier_task,frontier_routes,experiment_offer,sources,relation_offer,intervention_offer,service_index,program_offer=lookup(program_ticket),
        goal_offer=lookup(goal_ticket),goal_rejections,output_distinctions,round=service.number+fresh,
        ready=sort!(collect(ready)),ranking_ready=compatible_service_votes || !isempty(retired_controls) ?
            sort!(collect(round_ready)) : String[],compatible_service_votes,service_vote_counts=counts,
        history_continuations=sort!(collect(history_continuations)),
        branch_continuations=sort!(collect(branch_continuations)),
        visual_continuations=sort!(collect(visual_continuations)),spatial_starts=sort!(collect(spatial_starts)),
        history_starts=sort!(collect(history_starts)),history_review,history_wait,history_release,permutation_route,common_route,shared_context_questions,shared_role_controls,observation_companions,
        blocked,endpoint_blocked,control_blocked,retired_controls=sort!(collect(retired_controls)),
        control_rank_reads=sort!(collect(control_rank_reads)),program_binding_offers,
        motion_priority=sort!(collect(values(prior_services));by=r->(r.reader,r.target)),
        served,scientific_questions,scientific_readers,
        literal_routes,literal_comparisons=Dict(k=>v for (k,v) in literal_evaluations if !isnothing(v)),action_comparison_report,planning_proofs,
        control_use=get(get(control_tickets,ticket_key(choice),(;)),:use,nothing),control_offers,
        goal_ticket_question=isnothing(goal_ticket) ? nothing : goal_ticket.question,
        coverage_start,source_replay,circuit_routes,without_comparison,without_query,without_joint_method,without_circuit)
end
end # module AgendaBallot

function open_repair_offers(knowledge,decision,obs,history,meters,before)
    offers=NamedTuple[]
    frame=last(obs.frames)
    groups=decision.groups
    enclosure=enclosure_pairs(groups)
    group=("public-intervention",trial_domain(obs))
    updates=[(kind=:range,space=group,values=(a,)) for a in obs.available_actions]
    eligible=Set(h.id for h in affected_by(knowledge.dependencies;updates) if h.origin.kind==:open_repair)
    for (id,owner) in sort!(collect(knowledge.open_repairs);by=first)
        r=owner.request
        rule=owner.duty.rule
        actions=[row.action for row in decision.ranked if row.action["id"]==rule.action_id]
        rule.action_id in obs.available_actions && r.action ∉ actions && push!(actions,r.action)
        offered=false
        if id in eligible
            for action in actions
                binding=evaluate_joint_rule(rule,frame,groups,enclosure,action;meters,relative_transfer=true,
                    history,before_ref=before)
                binding.truth==proven && !any(isnothing,binding.fragments) || continue
                isnothing(plan_channels(binding.fragments)) && continue
                ports=freeze_open_repair_ports(rule,binding.fragments)
                # The binding already contains all numeric, historical and relational output values.
                # Source event names alone do not make the same input another experiment.
                visible=[Base.structdiff(p,(;reads=nothing)) for p in ports]
                scope=semantic_hash([id,action_key(action),frame_key(frame),parse_json(JSON.json(visible))])
                haskey(owner.attempts,scope) && continue
                slot=open_condition_slot(knowledge,rule.id)
                prior=isnothing(slot) ? nothing : open_repair_consumer(first(slot)[last(slot)],frame,groups,
                    action,history,meters,before)
                observation=(;request=r,before,action,scope,ports,prior)
                push!(offers,(;request=r,action,observation,fragments=binding.fragments))
                offered=true
            end
        end
        offered || push!(offers,(;request=r,action=r.action,observation=nothing,fragments=nothing))
    end
    return offers
end

function typed_control_validation_bindings(rule,claims)
    bindings=Vector{NamedTuple}[]
    all(e->!isnothing(e.output_relation),rule.effects) || return bindings
    width=length(rule.effects)
    width>1 && !all(e->!isnothing(typed_joint_proof(e)),rule.effects) && return bindings
    guards=Dict{String,Vector{NamedTuple}}()
    for q in claims
        q.semantics==:sufficient && q.guard=="proven" && q.holds===true &&
            hasproperty(q,:qualification_origin) || continue
        push!(get!(Vector{NamedTuple},guards,q.predicate),q)
    end
    for predicate in sort!(collect(keys(guards)))
        group=sort!(guards[predicate];by=q->q.port)
        getproperty.(group,:port)==collect(1:width) || continue
        if width>1
            prediction=get(first(group),:joint_prediction,nothing)
            !isnothing(prediction) && hasproperty(prediction,:row) && !joint_alternatives(prediction) &&
                all(q->get(q,:joint_prediction,nothing)==prediction,group) || continue
        end
        push!(bindings,group)
    end
    return bindings
end

typed_control_validation_identity(claims) =
    ("typed_effect_control",[(q.port,q.definition,q.qualification) for q in claims])

function open_effect_questions(decision,feedback;observation_readers=(),residual_observations=nothing,prepared_residual=nothing,
                               control_validation=false,confirmation_groups=nothing,confirmation=nothing)
    questions = NamedTuple[]
    residual_questions=Dict{String,NamedTuple}()
    for row in decision.ranked, forecast in row.forecasts
        if forecast.claims isa ProjectedClaims &&
                all(q->!hasproperty(q,:open_owner) && !hasproperty(q,:joint_prediction),forecast.claims.bodies)
            continue
        end
        claims=[q for q in forecast.claims if q.semantics==:sufficient && q.guard=="proven"]
        isempty(claims) && continue
        joint=get(first(claims),:joint_prediction,nothing)
        if joint_alternatives(joint)
            ports=eachindex(forecast.choice.fragments)
            length(claims)==length(ports) && Set(getproperty.(claims,:port))==Set(ports) || continue
            haskey(feedback,(joint.definition,joint.revision)) && continue
            definitions=sort!(unique(getproperty.(claims,:definition)))
            push!(questions,(;row.action,definition=joint.definition,identity=joint.revision,definitions,
                reason="test_joint_effect_output"))
            continue
        end
        rule=forecast.choice.model
        bindings=control_validation ? typed_control_validation_bindings(rule,claims) : ()
        covered=Set(q.query_ref for binding in bindings for q in binding)
        if !isempty(bindings)
            qualified=qualified_control_claims(rule,reduce(vcat,bindings),feedback;confirmation_groups)
            if length(Set(q.port for q in qualified))<length(rule.effects)
                for binding in bindings
                    if !isnothing(confirmation) && confirmation.action==row.action &&
                            any(q->!outside_confirmation_sources(confirmation_groups,confirmation.group,control_training_reads(q)),binding)
                        continue
                    end
                    identity=typed_control_validation_identity(binding)
                    push!(questions,(;row.action,definition=first(binding).definition_version,identity,definitions=identity,
                        reason="validate_typed_effect_control",validation_queries=getproperty.(binding,:query_ref)))
                    break
                end
            end
        end
        for q in claims
            output = rule.effects[q.port].output_relation
            isnothing(output) && continue
            q.holds===true || continue
            if !isnothing(residual_observations) && hasproperty(q,:residual_omissions) &&
                    (length(rule.effects)==1 || independent_effect_port(q))
                probe=residual_omission_probe(q)
                if !haskey(residual_observations,probe.scope)
                    existing=get(residual_questions,probe.scope,nothing)
                    if isnothing(existing) || probe.query<existing.residual_omission_probe.query
                        offer=(;row.action,probe.definition,
                            identity=("residual_omission",probe.scope),reason="test_residual_omission",residual_omission_probe=probe)
                        if !isnothing(prepared_residual) && prepared_residual.residual.scope==probe.scope &&
                                prepared_residual.experiment==action_key(row.action)
                            chain=(;prepared_residual.residual.observation,probe.scope,executed=copy(prepared_residual.executed))
                            if prepared_residual isa FrontierBranchRoute
                                chain=merge(chain,(policy_sha256=prepared_residual.digest,))
                            end
                            offer=merge(offer,(prepared_residual_omission=chain,))
                        end
                        residual_questions[probe.scope]=offer
                    end
                    continue
                end
            end
            q.query_ref in covered && continue
            prior=get(feedback,(q.definition,q.qualification),nothing)
            pending=get(q,:output_revalidation,())
            !isnothing(prior) && (prior.status==:refuted || isempty(pending)) && continue
            # A real binding already visited under another vocabulary remains
            # eligible for this prospectively frozen output question.
            identity=isempty(pending) ? (q.definition,q.qualification) :
                (q.definition,q.qualification,[(r.definition,r.scope,r.event) for r in pending])
            push!(questions,(;row.action,definition=q.definition,identity))
        end
    end
    isempty(observation_readers) || append!(questions,observation_offers(observation_readers))
    reserved=Set(p.residual_omission_probe.query for p in values(residual_questions))
    filter!(q->!hasproperty(q,:validation_queries) || all(r->r ∉ reserved,q.validation_queries),questions)
    append!(questions,(residual_questions[k] for k in sort!(collect(keys(residual_questions)))))
    for row in decision.ranked, o in get(row,:output_observations,())
        p=o.probe
        identity=output_observation_identity(p.scope,p.previous)
        reason=hasproperty(p,:ports) ? "observe_unseen_joint_output_class" : "observe_unseen_output_class"
        push!(questions,(;row.action,p.definition,identity,definitions=identity,
            reason,output_observation=p))
    end
    return unique!(questions)
end
