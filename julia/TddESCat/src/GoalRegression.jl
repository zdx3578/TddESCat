const GOAL_REGRESSION_BODY = ("public-relationship-policy-v1","find_unsatisfied_relation",
    "bind_verified_producer","recheck_each_transition","continue_to_observed_goal")

# A public row requires a pixel, not an exact length. In particular the
# filled support of an observed meter did not assert that the next strip
# was blank. Never apply this inversion to a rectangle, a role or an exact
# typed effect, whose missing pixels or boundary can matter.
function pending_meter_goals(goals,obs)
    frame=last(obs.frames)
    return [g for g in goals if g.condition.kind==:joint_public_rows &&
        g.condition.phase==:final && g.condition.columns==("x","y","color") &&
        g.level==obs.levels_completed && g.outcome_action["id"] in obs.available_actions &&
        public_row_membership(frame,g.condition.rows)==disproven]
end

function meter_goal_bounds(pattern,rows)
    (x,y,w,h),ink,_,blank,from_end=pattern
    ink==blank && return nothing
    lo,hi=0,max(w,h)
    for (i,j,color) in rows
        x<=i<x+w && y<=j<y+h || return nothing
        u=w>h ? i-x : j-y
        k=from_end ? max(w,h)-1-u : u
        if color==ink
            lo=max(lo,k+1)
        elseif color==blank
            hi=min(hi,k)
        else
            return nothing
        end
        lo<=hi || return nothing
    end
    return (;lower=lo,upper=hi==max(w,h) ? nothing : hi)
end

# This inverse is conditional on ONE rejected binding. It can only wake
# an experimental reader, never a goal producer, guard or successor. Other
# ports and the exact length retain their own independent duties.
function append_meter_goal_uses!(requests,reads,goals,evidence)
    isempty(goals) && return
    evidence.reason=="competing_measurement_successors" && evidence.joint.complete &&
        !isempty(evidence.joint.rows) && isnothing(evidence.joint.gap) || return
    # Only an unambiguously bound, genuinely varying scalar strip. The
    # ordinary reader still owns exact and partially bound interpretations.
    ports=filter(e->e.family=="measurement",evidence.effects)
    length(ports)==1 || return
    e=only(ports)
    hasproperty(e,:contract) && isnothing(e.expected) && e.complete &&
        !allequal(effect_port_values(evidence,e)) || return
    joint=nothing
    for goal in goals
        bounds=meter_goal_bounds(e.binding.source.pattern,goal.condition.rows)
        isnothing(bounds) && continue
        kind=isnothing(bounds.upper) ? :threshold : :interval
        query=effect_requirement(e.port,kind;reason="goal_public_rows",bounds...)
        projected=project_effect_readers(evidence,(query,))
        projected.joint_complete || continue
        answer=only(projected.answers)
        if answer.value===nothing && answer.gap==:different_answers
            # Preserve original row numbers, including repeated values on
            # this port. A split asks for an observation, never a guarantee.
            satisfying=setdiff(collect(eachindex(evidence.joint.rows)),answer.failing)
            isempty(satisfying) && continue
            query=merge(query,(;reason="distinguish_goal_rows",satisfying))
        elseif answer.guarantee!==true
            continue
        end
        isnothing(joint) && (joint=response_digest(evidence.joint))
        push!(requests,(;query...,goal=goal.definition,joint))
        append!(reads,goal.reads)
    end
    return
end

function projection_history_width(feature)
    kind,value = feature
    kind == "history" && return value
    kind == "joint" && return maximum(projection_history_width,value;init=0)
    return 0
end

function goal_history_width(knowledge)
    width = maximum((guard_history_width(atom)
        for model in Iterators.flatten((knowledge.active,values(knowledge.observed_conditions))) if planning_model_live(knowledge,model)
        for term in model.condition.atoms for atom in guard_leaves(term));init=1)
    width=maximum((projection_history_width(row.feature) for scope in values(knowledge.projections.scopes)
        for row in scope.conditions);init=width)
    for row in values(knowledge.projections.abstraction_trials)
        feature=get(row,"separator",nothing)
        !isnothing(feature) && feature["kind"]=="joint_partition" &&
            scene_source_live(row,knowledge.dependencies.invalid) || continue
        for test in feature["tests"], spec in test["attributes"]
            width=max(width,get(spec,"lag",0))
        end
    end
    return width
end

joint_goal_output(g) = g isa PublicPreparation && g.condition.kind==:joint_effect_values

# The unguarded binding and the guarded candidate may bind DIFFERENT
# motion roles. Keep both calls. Only other goals on this exact action,
# before, model, history and meter snapshot may share their joint result.
function attempt_goal_producer(model,view,action,history,meters,need_pixels,need_values)
    base=evaluate_joint_rule(model.rule,view.frame,view.groups,view.enclosure,action;
        meters,history=guard_input(history,action["id"]))
    base.truth==proven || return (;base=base.truth,gate=nothing,body=nothing)
    gate=candidate_evaluation(model,view.frame,view.groups,view.enclosure,action,history;meters)
    gate.truth==proven && return (;base=base.truth,gate=gate.truth,body=nothing)
    choice=(;model,base.fragments)
    patch=need_pixels ? projection_patch(choice,view.frame) : nothing
    isnothing(patch) && !need_values && return (;base=base.truth,gate=gate.truth,body=nothing)
    reads=unique([model.rule.training_event;guard_support_reads(model.condition);model.counterexamples;
        contrast_guard_reads(model.condition)])
    contract=joint_effect_contract(choice,action,gate.truth,reads)
    body=(;contract,frame=isnothing(patch) ? nothing : patch.frame)
    return (;base=base.truth,gate=gate.truth,body)
end

goal_producer_application(args...)=attempt_goal_producer(args...).body

function bind_goal_producer!(row,body,model,history)
    isnothing(body) && return
    (;contract,frame)=body
    (;goal,initial,needs)=row
    after=if joint_goal_output(goal)
        (preparation=joint_output_membership(goal.condition.rows,contract.rows),)
    else
        isnothing(frame) && return
        projected_goal_relations(goal,(;frame,history=[history;contract.action["id"]],available_actions=nothing))
    end
    establishes=[key for key in keys(initial) if getproperty(initial,key)!=proven && getproperty(after,key)==proven]
    isempty(establishes) && return
    push!(needs,(;contract.rule,contract.action,truth=contract.gate,establishes,contract,
        relations=contract.parameters,contract.conditions,effect=contract.outputs,
        counterexamples=copy(model.counterexamples),contract.reads))
end

function goal_producer_batch(knowledge,goals,observation,history,coordinates,meters;state_history=nothing,mode=:reuse,screen=true,audit=nothing)
    isempty(goals) && return NamedTuple[]
    before=(;frame=last(observation.frames),history,observation.available_actions,state_history)
    rows=[(;goal,initial=projected_goal_relations(goal,before),needs=NamedTuple[]) for goal in goals]
    isnothing(audit) || register_goal_inputs!(audit,rows)
    pending=filter(row->!all(==(proven),row.initial),rows)
    # This access maintains the producer index even for satisfied goals.
    access=producer_access!(knowledge)
    count_work!("goal_inputs",length(rows))
    count_work!("goal_inputs_satisfied",length(rows)-length(pending))
    isempty(pending) && return rows
    domain=goal_producer_domain(knowledge,access,pending,before,meters,screen;audit)
    isempty(domain) && return rows
    menu=filter(code->haskey(domain,code),observation.available_actions)
    view=public_action_candidates(observation,coordinates;menu)
    count_work!("goal_filter_commands",length(view.actions))
    count_work!("goal_filter_clicks",view.click_count)
    isnothing(audit) || append!(audit.commands,action_key.(view.actions))
    for (command,action) in enumerate(view.actions)
        for (;model,targets,need_pixels,need_values,index) in domain[action["id"]]
            # One short-lived scope per action × producer. No frame survives
            # this loop, even when the same action occurs on the next turn.
            table=ScopedReuse{Nothing,Any}(:goal_producer)
            produce()=attempt_goal_producer(model,view,action,history,meters,need_pixels,need_values)
            first_reads=0
            bindings=isnothing(audit) ? nothing : NamedTuple[]
            result=nothing
            for (position,row) in enumerate(targets)
                measured=measure_numeric_requests() do
                    reuse_value!(produce,table,nothing;mode)
                end
                table.ordinal==1 && (first_reads=measured.requests)
                count_work!("goal_producer_numeric_requests",measured.requests)
                table.last_reused && count_work!("goal_producer_numeric_requests_skipped",first_reads)
                result=measured.value
                prior=length(row.needs)
                bind_goal_producer!(row,result.body,model,history)
                if !isnothing(audit) && length(row.needs)>prior
                    target=audit.profiles[audit.rules[index].profile].accepted[position]
                    push!(bindings,(;target,establishes=last(row.needs).establishes))
                end
            end
            isnothing(audit) || record_goal_attempt!(audit,index,command,result,bindings,table)
            count_work!("goal_producer_applications",table.work.requests)
            count_work!("goal_producer_evaluations",table.work.requests-table.work.reused)
            close(table)
        end
    end
    return rows
end

function goal_producer_needs(knowledge,goal,observation,history,coordinates,meters;state_history=nothing)
    return only(goal_producer_batch(knowledge,(goal,),observation,history,coordinates,meters;state_history)).needs
end

# A queued need may outlive the particular supporting publication. Never
# substitute a different proof based on a shared definition or effect.
function live_goal_producer(knowledge,id)
    # A current goal batch has already built the producer postings. A
    # restored or partially refreshed batch may have no current postings.
    active=knowledge.active
    if hasproperty(knowledge,:access)
        access=knowledge.access
        if access.active_owner===active && length(active)==length(access.producers)
            slot=get(access.producers,id,0)
            checkbounds(Bool,active,slot) || return nothing
            current=active[slot]
            return current.rule.id==id && planning_model_live(knowledge,current) ? current : nothing
        end
    end
    found=nothing
    for model in active
        model.rule.id==id && planning_model_live(knowledge,model) || continue
        isnothing(found) || return nothing
        found=model
    end
    found
end

function program_establishes_goal(knowledge,goal,obs,history,cursor,coordinates,meters,limit,needs;
                                  initial,state_history=nothing,history_agenda=nothing,effect_evidence=(;),guard_source=nothing,ranking_root=nothing)
    missing = [key for key in keys(initial) if getproperty(initial,key) != proven]
    width = goal_history_width(knowledge)
    tail = nothing
    certificate = nothing
    reopened = Set{Symbol}()
    function reaches(index,after)
        facts = projected_goal_relations(goal,after)
        union!(reopened,(key for key in keys(initial) if getproperty(initial,key) == proven &&
            getproperty(facts,key) != proven))
        fulfilled = [key for key in missing if getproperty(facts,key) == proven]
        enough = all(==(proven),facts)
        binding = goal_binding(goal)
        if enough
            certificate = (;body=GOAL_REGRESSION_BODY,initial,missing,established=fulfilled,actual=facts,
                binding,producer=nothing,reads=after.coverage.reads,reopened=sort!(collect(reopened)))
            return true
        end
        (isnothing(after.available_actions) || planning_history_open(after.state_history)) && return false
        producer = nothing
        if !isempty(needs)
            groups = public_components(after.frame)
            enclosure = enclosure_pairs(groups)
            for need in needs
                id = need.action["id"]
                id in after.available_actions || continue
                id == 6 && !checkbounds(Bool,after.frame,need.action["y"]+1,need.action["x"]+1) && continue
                active = live_goal_producer(knowledge,need.rule)
                isnothing(active) && continue
                hasproperty(need,:contract) && active_id(active)!=need.contract.version && continue
                result = candidate_evaluation(active,after.frame,groups,enclosure,need.action,after.history;meters)
                result.truth == proven || continue
                proofs=NamedTuple[]
                if goal isa PublicPreparation || !isempty(effect_evidence)
                    choices=ranked_public_actions(knowledge,after,after.history,Dict{ConcreteAction,Int}(),coordinates;
                        composing=true,required_action=need.action,meters,state_history=after.state_history,
                        identities=isnothing(ranking_root) ? nothing : ranking_root.identities,effect_evidence...)
                    selected=findfirst(r->r.action==need.action,choices.ranked)
                    isnothing(selected) && continue
                    item=choices.ranked[selected]
                    if goal isa PublicPreparation
                        w=projected_preparation(goal,item,after.history;observation=after,
                            history_agenda,memory=knowledge.projections)
                        (isnothing(w) || !w.control) && continue
                        hasproperty(w.preimage,:successor_review) &&
                            !any(c->c.rule==need.rule && c.version==active_id(active),w.preimage.contracts) && continue
                        producer=(rule=need.rule,action=need.action,conditions=need.conditions,establishes=need.establishes,
                            reads=unique([need.reads;w.reads]),preimage=w.preimage)
                        break
                    end
                    isnothing(item.chosen) && continue
                    item.chosen.model.rule.id==need.rule || continue
                    projection=item.projection_contract
                    proofs=projected_effect_proofs(item.chosen)
                else
                    projection=projected_contract(knowledge.projections,(model=active,fragments=result.fragments),after.frame,after.history;
                        action=need.action,public_input=after)
                end
                next = projected_program_state(projection,after,[after.history;need.action["id"]];
                    action=need.action,state_history=after.state_history,history_agenda)
                isnothing(next) && continue
                successors = projected_goal_relations(goal,next)
                establishes = filter(key->getproperty(facts,key) != proven &&
                    getproperty(successors,key) == proven,need.establishes)
                isempty(establishes) && continue
                producer = (rule=need.rule,action=need.action,conditions=need.conditions,
                    establishes,reads=need.reads)
                if !isempty(proofs)
                    refs=[proof.control_validation.event for proof in proofs]
                    producer=merge(producer,(;reads=unique([producer.reads;refs]),expected=item.chosen.expected,control_proofs=proofs))
                    if hasproperty(projection,:receipt_successor)
                        producer=merge(producer,(;projection.receipt_successor,reads=unique([producer.reads;projection.coverage.reads])))
                    end
                end
                break
            end
        end
        isempty(fulfilled) && isnothing(producer) && return false
        index < limit || return false
        remaining = search_observed_goal(knowledge,after,after.history,goal,width,coordinates,"relation-tail";
            meters,state_history=after.state_history,history_agenda,effect_evidence)
        isnothing(remaining.cursor) && return false
        trace = projected_trace(remaining.cursor)
        length(trace)==projected_rank(remaining.cursor.node) && index + length(trace) <= limit || return false
        tail = trace
        reads = isnothing(producer) ? after.coverage.reads : union(after.coverage.reads,producer.reads)
        certificate = (;body=GOAL_REGRESSION_BODY,initial,missing,established=fulfilled,actual=facts,
            binding,producer,reads,reopened=sort!(collect(reopened)))
        return true
    end
    path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
        (_,_,_,_)->true,reaches,limit;state_history,history_agenda,effect_evidence,guard_source,ranking_root)
    isnothing(path) && return nothing
    return (contract="establishes_goal_relation",target=goal_target(goal),role=nothing,path,
        continuation=tail,regression=certificate)
end

function choose_goal_experiment(goal,knowledge,observation,history,decision,coordinates,meters)
    needs = goal_producer_needs(knowledge,goal,observation,history,coordinates,meters;
        state_history=get(decision,:state_history,nothing))
    isempty(needs) && return nothing
    for item in decision.ranked
        item.rejected && continue
        relevant = filter(row->row.truth == unknown_truth && row.action == item.action,needs)
        isempty(relevant) && continue
        prediction = item.experiment
        if isnothing(prediction)
            # Two plausible outcomes of an unresolved gate. A counterexample is
            # required before spending a task action to distinguish the gate.
            witnessed = filter(row->!isempty(row.counterexamples) && !isnothing(row.effect),relevant)
            isempty(witnessed) && continue
            prediction = (hypotheses=[(rule=row.rule,if_applicable=row.effect,
                if_unproved="test_whether_relation_is_established",opposed_by=row.counterexamples)
                for row in witnessed],)
        end
        reads = unique([ref for row in relevant for ref in row.reads])
        return (item=merge(item,(reason="discriminate_goal_relation",)),
            note=Dict("operation"=>"discriminate_goal_relation","status"=>"experimental",
                "conditions"=>relevant,"event_reads"=>reads,"predictions"=>prediction))
    end
    return nothing
end

"""Record the verified contact producer and the preconditions its route is serving."""
function advancement_task(goal,control,spatial,observation,choice)
    (isnothing(goal) || isnothing(choice)) && return nothing
    contact = get(choice,:contact,nothing)
    isnothing(contact) && return nothing
    contact.progress.model == goal.model && contact.progress.judgment == :progress ||
        return nothing
    contact.conditions.judgment == :admitted || return nothing
    contact.point in goal.targets || return nothing
    terminal = get(choice,:terminal_contact_step,nothing)
    next_origin, next_action = if !isnothing(terminal)
        terminal.from,terminal.action
    elseif choice.executes_contact
        choice.role,choice.id
    else
        return nothing
    end
    delta, delta_reads = measured_offset(spatial,next_action)
    frame = last(observation.frames)
    current = visual_value(frame,control.field)
    signature = isnothing(current) ? nothing : contact_signature(current,contact.site.value)
    admission = isnothing(signature) ? :unknown :
        contact_judgment(fit_contact_guards(control.contact_samples),signature,goal.facts,next_action)
    requirements = [("approach_contact",choice.role == next_origin ? :proven : :missing),
        ("admissible_contact",admission == :admitted ? :proven : admission == :blocked ? :missing : :unknown)]
    producer = (relation=goal.relation,action=next_action,origin=next_origin,target=contact.point,
        displacement=delta,guard=contact.conditions.rules,advancement=contact.progress.rules,
        read_events=unique([first(delta_reads);contact.conditions.reads;contact.progress.reads]))
    reads = unique([goal.reads;producer.read_events;choice.reads])
    return (goal=learned_goal_record(goal),producer,requirements,
        intent=any(row->last(row) != :proven,requirements) ? :establish_preconditions : :apply_producer,
        recheck=choice.executes_contact,reads)
end

function advancement_feedback(task, before, after, sample)
    isnothing(task) && return nothing
    crossed = after.observation.levels_completed > before.observation.levels_completed
    won = after.observation.state == "WIN"
    bound_contact = !isnothing(sample) && sample.point == task.producer.target &&
        sample.action == task.producer.action
    outcome = if task.recheck && bound_contact
        crossed || won ? :established : sample.outcome
    elseif crossed || won || task.recheck
        :unresolved
    else
        :continue
    end
    return (;outcome,event=after.event["event_id"],observed=(
        advanced=crossed, won=won, contact=bound_contact))
end

function contact_goal_domain(control,spatial,obs)
    (isempty(spatial.role) || isnothing(control.field)) && return nothing
    fitted = fit_contact_guards(control.contact_samples)
    isempty(fitted.examples) && return nothing
    facts = contact_facts(control,obs.action["id"])
    isempty(facts.remaining) && return nothing
    floor = visual_floor(spatial)
    isnothing(floor) && return nothing
    progress = fit_progress_relations(control.contact_samples)
    actions = filter(id->id in 1:5 && haskey(spatial.offsets,id),obs.available_actions)
    return (;control,spatial,actions,facts,fitted,progress,floor)
end

function feasible_contact(domain,frame,previous,event;target=nothing,available_actions=domain.actions)
    control,spatial = domain.control,domain.spatial
    here = locate_role(frame,spatial.role)
    signal = visual_value(frame,control.field)
    (isnothing(here) || isnothing(signal)) && return nothing
    model = visual_meter_model(control)
    readings = resource_readings(model,frame)
    isnothing(readings) && return nothing
    candidates = NamedTuple[]
    facts = ContactFacts(domain.facts.remaining,previous,domain.facts.domain_reads)
    points = first.(facts.remaining)
    for action in available_actions
        haskey(spatial.offsets,action) || continue
        delta,range_reads = measured_offset(spatial,action)
        edge = projected_motion(control,spatial,frame,here,action,delta,here,domain.floor,points;
            current=true,previous_action=previous)
        (isnothing(edge) || edge.point ∉ points) && continue
        patch = Tuple(footprint(frame,spatial.role,here .+ delta))
        any(resource_blocks(scope,action,here,patch,last(r),readings) for (scope,r) in zip(model.scopes,readings)) && continue
        !isnothing(target) && (target.point != edge.point || target.action != action) && continue
        point = edge.point
        site = control.targets[point]
        visual_value(frame,site.field) == site.value || continue
        signature = contact_signature(signal,site.value)
        conditions = contact_conditions(domain.fitted,signature,facts,action)
        conditions.judgment == :admitted || continue
        progress = progress_conditions(domain.progress,facts,action)
        if !isnothing(domain.progress.model) && progress.judgment == :unknown
            continue
        end
        plan = (point,site,context=signal,field=control.field,conditions,progress,selected_at=event)
        reads = unique([spatial.role_reads;first(range_reads);edge.reads;site.event;conditions.reads;progress.reads;event])
        rank = progress.judgment == :progress ? 0 : 1
        push!(candidates,(;here,action,point,plan,reads,rank))
    end
    isempty(candidates) && return nothing
    return first(sort!(candidates;by=row->(row.rank,row.point,row.action)))
end

function program_prepares_contact(knowledge,domain,obs,history,cursor,coordinates,meters,limit,event,baseline;
                                  state_history=nothing,history_agenda=nothing,effect_evidence=(;),guard_source=nothing,ranking_root=nothing)
    limit > 1 && !isempty(history) || return nothing
    isnothing(feasible_contact(domain,last(obs.frames),last(history),event)) || return nothing
    required = nothing
    function preserves_domain(_,_,_,frame)
        point = locate_role(frame,domain.spatial.role)
        isnothing(point) && return false
        return all(point != site_point && visual_value(frame,site.field) == site.value
            for (site_point,site) in domain.facts.remaining)
    end
    function reaches(_,after)
        (isempty(after.history) || isnothing(after.available_actions) || planning_history_open(after.state_history)) && return false
        candidate = feasible_contact(domain,after.frame,last(after.history),event;after.available_actions)
        isnothing(candidate) && return false
        !isnothing(baseline) && baseline.progress.judgment == :progress && candidate.rank != 0 && return false
        required = candidate
        return true
    end
    path = forecast_program(knowledge,obs,history,cursor,coordinates,meters,
        preserves_domain,reaches,limit-1;state_history,history_agenda,effect_evidence,guard_source,ranking_root)
    isnothing(path) && return nothing
    target = (point=required.point,action=required.action,scope=CONTACT_DOMAIN,origin=required.here)
    return (contract="establishes_contact_precondition",target=required.here,role=copy(domain.spatial.role),
        path,continuation=nothing,regression=(body=GOAL_REGRESSION_BODY,established=["admissible_contact_binding"],
            binding=target,contact=required.plan,reads=required.reads),contact_target=target)
end

function planned_contact_step(scope,target,obs,event)
    isnothing(scope) && return nothing
    current = feasible_contact(scope,last(obs.frames),obs.action["id"],event;target,obs.available_actions)
    isnothing(current) && return nothing
    return (id=current.action,reason="learned_visual_contact",reads=current.reads,role=current.here,
        destination=current.point,frontier=current.point,expected=nothing,
        contact=current.plan,executes_contact=true,effect_gain=0)
end


function planned_public_goal_offer(goal,cursor,item,remaining;record_steps=false,previous=nothing)
    steps=projected_trace(cursor;goal_action=record_steps ? goal.outcome_action : nothing)
    projected_rank(cursor.node)<remaining || return nothing
    note = Dict{String,Any}("operation"=>"regress_public_goal","status"=>"ready","goal"=>goal_query_record(goal),
        "steps"=>steps,"event_reads"=>goal.reads)
    if record_steps
        all(s->s["successor"].next_action["id"] in s["successor"].actions,steps) || return nothing
        note["goal_plan"]=(;cursor.root_command,previous,rank=projected_rank(cursor.node))
        if hasproperty(item,:projected_choices)
            before=cursor.projection.states[cursor.state].frame
            note["projected_choices"]=[projection_record(r.contract,before) for r in item.projected_choices]
        end
        isnothing(previous) || (note["event_reads"]=unique([goal.reads;previous]))
    end
    return (item=merge(item,(reason="regress_public_goal",)),note,cursor,preparation=goal)
end

function settle_public_goal_plan!(cursor,note,goal,use,answer,observation;state_history=nothing)
    next=nothing
    if answer.status==:supported
        result=confirm_goal_step(cursor,observation,nothing;state_history,qualified=true)
        feedback,invalidation,next=result.status,result.invalidation,result.next
    elseif answer.status==:refuted
        feedback="withdrawn_public_goal_step"
        invalidation=goal_invalidation!(cursor,"condition")
    else
        feedback="suspended_public_goal_step"
        invalidation=nothing
    end
    note["feedback"]=feedback
    if !isnothing(invalidation)
        invalidation["event_ref"]=answer.event
        note["invalidation"]=invalidation
    end
    expected=use.definition.target.successor
    next_action=goal_next_action(expected,answer)
    if feedback in ("supported","achieved")
        continuation=isnothing(next) ? goal.outcome_action : concrete_action(next.node.action)
        next_action==continuation || error("Confirmed goal branch changed its continuation command")
    end
    link=(;answer.event,cursor.root_command,cursor.state,goal=goal.definition,answer.scope,answer.status,feedback,next_action)
    result=(;link,cursor=next,preparation=goal)
    b=cursor.projection.obligations
    return isnothing(b) ? result : merge(result,(contact_boundary=contact_scope_version(b.scope),))
end

"""Bind exact witnessed commands before any autonomous goal projection.
The shortlist can choose a different representative point on the same
object. Adding a candidate does not transfer the prior command's grant."""
function bind_public_goal_commands!(decision,goals,pending,available,before_ref)
    continuation=nothing
    expected=nothing
    if hasproperty(pending,:link)
        link=pending.link
        link.event==before_ref || error("Goal binding lost its preceding receipt")
        if link.status==:supported && link.feedback in ("supported","achieved")
            expected=isnothing(pending.cursor) ? pending.preparation.outcome_action :
                concrete_action(pending.cursor.node.action)
            (link.feedback=="achieved")==isnothing(pending.cursor) &&
                link.goal==pending.preparation.definition && link.next_action==expected ||
                error("Goal binding differs from its confirmed branch")
            continuation=(;link.root_command,previous=before_ref,link.goal)
        end
    end
    return bind_public_goal_menu!(decision,goals,available,expected,continuation)
end

function bind_public_goal_menu!(decision,goals,available,expected,continuation)
    requests=Dict{ConcreteAction,Vector{String}}()
    menu=(actions=available,)
    legal(a)=!isnothing(a) && legal_projected_experiment(menu,action_key(a)) && concrete_action(action_key(a))==a
    for goal in goals
        legal(goal.outcome_action) || continue
        push!(get!(Vector{String},requests,action_key(goal.outcome_action)),goal.definition)
    end
    request=legal(expected) ? action_key(expected) : nothing
    isnothing(request) || get!(Vector{String},requests,request)
    rows=NamedTuple[]
    for key in sort!(collect(keys(requests)))
        action=concrete_action(key)
        bind_effect_command!(decision,action)
        push!(rows,(;action,goals=sort!(unique!(requests[key])),continuation=key==request ? continuation : nothing))
    end
    return rows
end

function current_public_goal_facts(goal,knowledge,obs,history,state_history,before_ref)
    if goal.condition.kind==:joint_effect_values
        rows=isnothing(before_ref) ? () : get(knowledge.access.output_events,before_ref,())
        return (preparation=confirmed_output_membership(goal.condition.rows,rows),)
    end
    return projected_goal_relations(goal,(;frame=last(obs.frames),history,obs.available_actions,state_history))
end

function resume_public_goal(pending,agenda,knowledge,obs,history,decision,coordinates,meters,remaining;
                            before_ref,observable_successors,explain=false,current_goals=())
    hasproperty(pending,:link) || return (offer=nothing,reason=nothing)
    pending.link.event==before_ref || error("Public goal continuation lost its confirming receipt")
    pending.link.status==:supported || return (offer=nothing,reason=string(pending.link.status))
    pending.link.feedback in ("supported","achieved") || return (offer=nothing,reason=pending.link.feedback)
    if hasproperty(knowledge,:dependencies)
        blocked=blocked_goal_reason(knowledge.dependencies,before_ref)
        isnothing(blocked) || return (offer=nothing,reason=blocked)
    end
    goal=current_contact_boundary(pending,current_goals,obs,history,before_ref)
    if isnothing(goal)
        rejection=(offer=nothing,reason="goal_action_unavailable")
        if explain && hasproperty(pending,:contact_boundary)
            i=findfirst(g->g.definition==pending.preparation.definition,current_goals)
            current=isnothing(i) ? nothing : contact_input(current_goals[i],obs,before_ref)
            return merge(rejection,(change=(;event=before_ref,contact_boundary=pending.contact_boundary,current),))
        end
        return rejection
    end
    if isnothing(pending.cursor)
        pending.link.feedback=="achieved" && pending.link.next_action==goal.outcome_action ||
            return (offer=nothing,reason="goal_action_unavailable")
        if explain
            facts=current_public_goal_facts(goal,knowledge,obs,history,get(decision,:state_history,nothing),before_ref)
            facts.preparation==proven || return (offer=nothing,reason="goal_action_unavailable",
                change=(event=before_ref,preparation=string(facts.preparation)))
        end
        offers=public_goal_offers((goal,),agenda,knowledge,obs,history,decision,coordinates,meters,1;
            before_ref,observable_successors)
        selected=findfirst(o->o.note["operation"]=="apply_public_goal_producer" &&
            o.item.action==pending.link.next_action,offers)
        isnothing(selected) && return (offer=nothing,reason="goal_action_unavailable")
        offer=offers[selected]
        offer.note["prepared_goal"]=(;pending.link.root_command,previous=before_ref)
        offer.note["event_reads"]=unique([offer.note["event_reads"];before_ref])
        resumed=(;offer,reason="offer_goal_action")
        if explain && hasproperty(pending,:contact_boundary)
            return merge(resumed,(contact_current=contact_input(goal,obs,before_ref),))
        end
        return resumed
    end
    pending.link.feedback=="supported" && pending.link.next_action==concrete_action(pending.cursor.node.action) ||
        return (offer=nothing,reason="goal_suffix_unavailable")
    if explain
        rank=projected_rank(pending.cursor.node)
        rank<remaining || return (offer=nothing,reason="goal_suffix_unavailable",change=(;rank,remaining))
    end
    checked=live_goal_step(pending.cursor,knowledge,decision,obs;require_successor=true,explain)
    if isnothing(checked.item)
        rejected=(offer=nothing,reason=checked.reason)
        change=get(checked,:change,get(checked,:effect_change,get(checked,:receipt_change,nothing)))
        return explain && !isnothing(change) ? merge(rejected,(;change)) : rejected
    end
    offer=planned_public_goal_offer(goal,pending.cursor,checked.item,remaining;record_steps=true,previous=before_ref)
    resumed=(;offer,reason=isnothing(offer) ? "goal_suffix_unavailable" : "offer_next_step")
    return explain && !isnothing(offer) ? merge(resumed,(;checked.live)) : resumed
end

function public_goal_recheck(pending,reason,choice,before_ref;review=nothing)
    hasproperty(pending,:link) || return nothing
    pending.link.event==before_ref || error("Public goal recheck changed its input receipt")
    record=(;pending.link,reason,selected=(;choice.source,choice.question,choice.action,choice.control,
        qualification=get(choice,:control_use,nothing)))
    hasproperty(review,:contact_current) && return merge(record,(;review.contact_current))
    hasproperty(review,:change) && return merge(record,(;review.change))
    hasproperty(review,:live) && return merge(record,(;review.live))
    return record
end

"""Offer producers of a witnessed public preparation and the legal command that consumes it."""
function public_goal_offers(goals,agenda,knowledge,obs,history,decision,coordinates,meters,remaining;
                            before_ref=nothing,observable_successors=false,plan_command=nothing,receipt_census=nothing,
                            compare_actions=false,query_obligations=nothing,open_contrasts=false,joint_goal_plans=false)
    offers = NamedTuple[]
    width = goal_history_width(knowledge)
    can_plan=nothing
    # One frozen decision, one set of public inputs. Reuse the per-command
    # census only within this call. New receipts must rebuild every exclusion.
    reviewed=nothing
    inputs=Dict{Int,NamedTuple}()
    distributions=Dict{Int,Union{Nothing,NamedTuple}}()
    for goal in goals
        first_offer=length(offers)+1
        state_history=get(decision,:state_history,nothing)
        contact=goal.condition.kind==:admissible_contact && get(decision,:contact_boundary_version,0)==1 &&
            get(decision,:recursive_discovery_version,0)>=4
        facts=if contact
            current=contact_input(goal,obs,before_ref)
            # A missing read must remain open to a distinguishing experiment.
            value=isnothing(current) || current.row.maintain!==true || isnothing(current.row.settled) ?
                unknown_truth : current.row.settled ? proven : disproven
            (preparation=value,)
        else
            current_public_goal_facts(goal,knowledge,obs,history,state_history,before_ref)
        end
        if all(==(proven),facts)
            index = findfirst(it->it.action == goal.outcome_action,decision.ranked)
            isnothing(index) && continue
            counter = [r for r in get(agenda.visits,(relation_context(obs),action_key(goal.outcome_action)),Int[])
                if !agenda.samples[r].advanced && agenda.samples[r].state != "WIN" &&
                    relation_history_key(agenda,relation_context(obs),agenda.samples[r].preceding) ==
                    relation_history_key(agenda,relation_context(obs),agenda.previous)]
            reads = unique([goal.reads;relation_ref.(agenda.samples[counter])])
            goal.condition.kind==:joint_effect_values && !isnothing(before_ref) && push!(reads,before_ref)
            note = Dict("operation"=>"apply_public_goal_producer","status"=>isempty(counter) && goal.source_level == goal.level ? "ready" : "experimental",
                "goal"=>goal_query_record(goal),"event_reads"=>reads,"counterexamples"=>relation_ref.(agenda.samples[counter]))
            offer=(item=merge(decision.ranked[index],(reason="apply_public_goal_producer",)),note=note,cursor=nothing)
            push!(offers,contact ? merge(offer,(preparation=goal,contact_before=before_ref)) : offer)
            continue
        end
        append!(offers,endpoint_preparation_offers(goal,agenda,obs,decision,history))
        remaining>1 || continue
        direct=false
        # Contact requires a full boundary proof even for a one-command
        # preparation. A partial preimage cannot replace the live cursor.
        for (position,it) in enumerate(contact ? () : decision.ranked)
            sources=get(it,:effect_sources,())
            prepared=if goal.condition.kind!=:joint_effect_values && !isempty(sources)
                command=action_key(it.action)
                get!(inputs,position) do
                    if isnothing(reviewed) && get(it,:review_successors,true)
                        reviewed=projection_refutation_actions(knowledge.projections,obs)
                    end
                    inspect=get(it,:review_successors,true) && command in reviewed
                    preparation_successors(knowledge.projections,it,history,obs,sources,inspect)
                end
            end
            weighted=if goal.condition.kind in (:observed_context,:joint_public_rows,:role_output,:solid_rectangle) &&
                    any(s->hasproperty(s,:receipt_branches),sources)
                get!(distributions,position) do
                    goal_distribution(knowledge,it,obs,history,get(decision,:projected_effect_evidence,(;)))
                end
            end
            if !isnothing(weighted)
                isdisjoint([goal.definition;goal.reads],knowledge.dependencies.invalid) || continue
                prepared=weighted
            end
            witness=projected_preparation(goal,it,history;observation=obs,history_agenda=agenda,
                memory=knowledge.projections,prepared)
            isnothing(witness) && continue
            isnothing(weighted) || isdisjoint(witness.reads,knowledge.dependencies.invalid) || continue
            requests=Tuple{PublicPreparation,NamedTuple}[(goal,witness)]
            if !isnothing(weighted) && !witness.control && !isempty(witness.preimage.answer.misses)
                risk=probability_preparation(goal)
                if !isnothing(risk)
                    measured=projected_preparation(risk,it,history;observation=obs,history_agenda=agenda,
                        memory=knowledge.projections,prepared)
                    (isnothing(measured) || risk.definition in knowledge.dependencies.invalid) ||
                        push!(requests,(risk,measured))
                end
            end
            for (request,answer) in requests
                # Expected success does not discharge a guaranteed planning obligation.
                direct |= answer.control && answer.quantifier==:guaranteed
                operation=answer.control ? "regress_public_goal" : "observe_goal_preimage"
                note=Dict("operation"=>operation,"status"=>answer.control ? "ready" : "experimental","goal"=>goal_query_record(request),
                    "steps"=>[(;action=it.action,answer.projection)],"preparation_query"=>answer,
                    "event_reads"=>unique([request.reads;answer.reads]))
                push!(offers,(item=merge(it,(reason=operation,)),note,cursor=nothing))
            end
        end
        direct && !compare_actions && continue
        if isnothing(can_plan)
            prefix=last(history,min(length(history),width))
            can_plan=any(it->projected_alternatives(knowledge,it,obs,prefix;state_history).complete,decision.ranked)
        end
        can_plan || continue
        prefix_depth=preparation_depth(decision,remaining)
        result = search_observed_goal(knowledge,obs,history,goal,width,coordinates,something(plan_command,goal.definition);
            meters,state_history,history_agenda=agenda,effect_evidence=get(decision,:projected_effect_evidence,(;)),
            require_goal_action=!isnothing(plan_command),root_decision=decision,prefix_depth,
            joint_goal_plans=joint_goal_plans && compare_actions,
            open_contrasts=open_contrasts && compare_actions && !isnothing(query_obligations))
        if !isnothing(query_obligations)
            for gap in result.projection.gaps
                gap.reason in ("query_disagreement","no_public_distinguishing_command","common_policy_conflict","open_policy_contrast","joint_lift_conflict") || continue
                scene=get(gap.query,:scene_dimension,nothing)
                !isnothing(scene) && get(decision,:scene_queries,nothing)===query_obligations && continue
                reads=isnothing(scene) ? result.learned : unique([result.learned;scene.event])
                push!(query_obligations,(;before_ref,goal=goal.definition,gap,reads))
            end
        end
        witness = abstraction_experiment(result.projection,decision,goal;
            knowledge,obs,remaining,observable_successors,receipt_census,
            conflict_probes=compare_actions && !isnothing(query_obligations),partition_probes=open_contrasts)
        isnothing(witness) || push!(offers,witness)
        if !isnothing(result.cursor)
            live=live_goal_step(result.cursor,knowledge,decision,obs;require_successor=!isnothing(plan_command))
            if !isnothing(live.item)
                offer=planned_public_goal_offer(goal,result.cursor,live.item,remaining;record_steps=!isnothing(plan_command))
                if !isnothing(offer)
                    push!(offers,isnothing(result.family_task) ? offer : merge(offer,(family_task=result.family_task,)))
                end
            end
        end
        compare_actions || continue
        projection=result.projection
        actions=[action_key(it.action) for it in decision.ranked]
        compared=root_action_consequences(projection.model,projection.roots,projection.goals,actions;
            before_ref,goal_ref=goal.definition,max_work=projection.work+length(actions)+1,
            projected_inputs=projection_inputs(projection;prefix_depth))
        isnothing(compared) && continue
        if !isnothing(result.family) && isnothing(result.family_task) && hasproperty(decision,:discovery_obligations)
            push!(decision.discovery_obligations,(;kind=:family_control,goal=goal.definition,
                projection=compared.domain.projection,result.family))
        end
        present=Set(action_key(offers[i].item.action) for i in first_offer:length(offers)
            if haskey(offers[i].note,"goal_plan"))
        for action in sort!(collect(keys(compared.policies)))
            action in present && continue
            node=compared.policies[action]
            command=something(plan_command,goal.definition)
            index=index_observed_policy(projection,node,command)
            refs=sort!(unique([ref for model in knowledge.active if haskey(node.dependencies,model.rule.id)
                for ref in model.rule.references]))
            cursor=GoalCursor(projection,node,command,minimum(projection.roots),index,refs)
            live=live_goal_step(cursor,knowledge,decision,obs;require_successor=!isnothing(plan_command))
            isnothing(live.item) && continue
            offer=planned_public_goal_offer(goal,cursor,live.item,remaining;record_steps=!isnothing(plan_command))
            isnothing(offer) || push!(offers,offer)
        end
        for i in first_offer:length(offers)
            offer=offers[i]
            control_goal_operation(offer.note["operation"]) || continue
            root=get(compared.results,action_key(offer.item.action),nothing)
            isnothing(root) || (offers[i]=merge(offer,(;root_consequence=root,root_proof=compared.proof)))
        end
    end
    return offers
end
