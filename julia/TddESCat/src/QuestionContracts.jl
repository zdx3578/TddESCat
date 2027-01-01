function endpoint_question_observation(obligation,claims)
    variable=obligation.endpoint_variable
    predictions=NamedTuple[]
    reads=String[]
    for model in obligation.models
        found=get(claims,(variable,model.definition,model.version),nothing)
        isnothing(found) && return nothing
        q,t=found
        q.predicted_value==model.value || return nothing
        push!(predictions,(;q.query_ref,model.definition,model.version,model.value))
        union!(reads,t.reads)
    end
    return (;variable,obligation.predicate,obligation.context,predictions,reads,
        attempt=endpoint_question_attempt(obligation))
end

# One owner per frozen command and stage. Never reuse the candidate
# builder's table for the independently frozen winning command.
function endpoint_reading_index(trials,before_ref,action)
    by_version=Dict(t.id=>t for t in trials if hasproperty(t,:binding))
    (;by_version,before_ref,command=action_key(action),
        alternatives=Dict{String,Dict{String,Any}}(),references=Dict{Tuple,String}())
end

function endpoint_reading_observation(obligation,index)
    variable=obligation.endpoint_variable
    (;by_version,alternatives,references,before_ref,command)=index
    readings=Dict{String,NamedTuple}()
    reads=String[]
    predictions=NamedTuple[]
    for model in obligation.models
        trial=get(by_version,model.version,nothing)
        isnothing(trial) && return nothing
        ("reading",trial.instance,trial.input,-1)==variable || return nothing
        options=get!(alternatives,model.version) do
            Dict{String,Any}(a.definition=>a.value for a in trial.alternatives if a.applicable==proven)
        end
        get(options,model.definition,nothing)==model.value ||
            return nothing
        readings[model.version]=trial.binding
        union!(reads,trial.reads)
        query_ref=get!(references,(variable,model.definition,model.version)) do
            semantic_hash(["endpoint-reading",before_ref,command,variable,model.definition,model.version])
        end
        push!(predictions,(;query_ref,model.definition,model.version,model.value))
    end
    return (;variable,obligation.predicate,obligation.context,predictions,reads,readings,
        attempt=endpoint_question_attempt(obligation))
end

endpoint_question_attempt(obligation)=semantic_hash([obligation.context,obligation.models])

function public_relation_question(proposal)
    reason=proposal.reason
    if proposal.source==:base && reason=="uncovered"
        return (;kind=:visited_public_binding,window=:final,proposal.action)
    end
    if (proposal.source==:relation && reason=="distinguish_changed_context") ||
            (proposal.source==:intervention && reason=="distinguish_changed_object_context")
        obligation=last(proposal.subject)
        return (;kind=:changed_context_response,window=:ordered_receipt,obligation.prior,obligation.previous_context,
            obligation.context,obligation.appearance,obligation.prior_confirmed_tests)
    end
    proposal.source==:relation || return nothing
    if reason in ("probe_observed_advancement","continue_outcome_relation")
        return (;kind=:advancement,window=:final,expected=true)
    elseif reason in ("establish_preparation","complete_preparation","reverse_preparation","complete_reversed_preparation")
        plan=last(proposal.subject)
        hasproperty(plan,:trial) || return nothing
        return (;kind=:ordered_control,window=:ordered_receipts,proposal.question,plan.trial,plan.step,plan.before,plan.reads)
    elseif reason=="test_delayed_effect"
        obligation=last(proposal.subject)
        hasproperty(something(obligation,(;)),:prefix_before) || return nothing
        return (;kind=:delayed_response,window=:ordered_receipts,obligation.prefix,obligation.prefix_before,
            input=obligation.action,followup=proposal.action)
    elseif reason=="test_conditional_history"
        return (;kind=:conditional_history,window=:ordered_receipts,proposal.question,obligation=last(proposal.subject))
    elseif reason=="test_context_transfer"
        return (;kind=:context_transfer,window=:ordered_receipt,proposal.question,obligation=last(proposal.subject))
    elseif reason=="test_context_suffix"
        return (;kind=:ordered_suffix,window=:ordered_receipt,proposal.question,obligation=last(proposal.subject))
    elseif reason=="test_history_response"
        obligation=last(proposal.subject)
        hasproperty(obligation,:transfer) && get(obligation,:scope,nothing)=="observed_history_matrix" || return nothing
        return (;kind=:history_projection,window=:final,proposal.question,obligation)
    elseif reason=="test_rebound_omission"
        obligation=last(proposal.subject)
        hasproperty(something(obligation,(;)),:consumer_event) || return nothing
        return (;kind=:rebound_response,window=:ordered_receipts,proposal.question,obligation.source_event,
            obligation.writer_event,obligation.consumer_event,obligation.consumer_before,obligation.before,obligation.source_context,
            obligation.comparison_context,obligation.history_width,obligation.history_receipts,
            obligation.uncontrolled,obligation.reads)
    elseif reason=="test_phase_response"
        obligation=last(proposal.subject)
        window=length(obligation.query.response)==1 ? :final : :ordered_receipt
        return merge(obligation,(kind=:phase_response_contrast,window))
    elseif reason=="prepare_public_outcome"
        obligation=last(proposal.subject)
        action=get(something(obligation,(;)),:action,nothing)
        action isa Int || return nothing
        return (;kind=:action_available,window=:final,action,expected=true)
    end
    return nothing
end

function endpoint_observation_index(endpoints,before_ref,supports)
    claims=Dict{Tuple,Tuple}()
    for t in endpoints, q in get(t,:query_refs,())
        q.before_ref==before_ref || continue
        hasproperty(q,:variable) && (claims[(q.variable,t.key,t.version)]=(q,t))
        isempty(supports) && continue
        q.independent && q.window!=:recovery || continue
        view=support_observation(q.operand,q.expected,q.phase)
        !isnothing(view) && view.variable in supports || continue
        claims[(view.variable,t.key,t.version)]=(merge(view,(;q.query_ref)),t)
    end
    return claims
end

function check_served_contracts(served,contracts,action,before_ref)
    ids=[c.question for c in contracts]
    allunique(served) && allunique(ids) && Set(ids)==Set(served) &&
        all(c->c.action==action && c.before_ref==before_ref,contracts) ||
        error("Frozen contracts do not match the questions served by this command")
end

# A second relation may own all transition ports of this same command.
# The failed attempt motivates the companion, never an observed answer.
function companion_revision(c,task)
    c.source==:relation && c.reason=="revise_failed_trace" || return nothing
    !isnothing(task) && task.intent==:revise_failed_trace && return nothing
    intent,command,ports,producers,failure=c.subject
    intent==:revise_failed_trace && command==action_key(c.action) &&
        isempty(ports) && isempty(producers) && isempty(c.queries) && isnothing(c.model) &&
        failure.event isa String && !isempty(failure.event) && failure.event!=c.before_ref &&
        failure.attribution==:unresolved || error("Invalid companion failure source")
    domain=(intent,command,ports,producers,[(:first,failure.first)],nothing,nothing)
    c.question==service_question_key(:relation,domain) || error("Changed failure revision subject")
    return failure.event
end

function freeze_question_prediction!(payload,c)
    hasproperty(c,:revision_input) && union!(payload["event_reads"],(c.revision_input,))
    payload["predicted_values"]["question-" * c.question]=c
end

function attach_phase_response(arbitration,reader)
    isnothing(reader) && return arbitration
    action = arbitration.choice.action
    any(p->p.source==:relation && p.reason=="test_phase_response" && p.action==action &&
        p.question in arbitration.served,arbitration.candidates) && return arbitration
    task = reader(action)
    isnothing(task) && return arbitration
    obligation = task.obligation
    key = action_key(action)
    question = semantic_hash(["accompanying-phase-response",obligation.scope,key,obligation.previous])
    subject = (task.intent,key,String[],String[],obligation)
    companion = (;question,source=:relation,reason=string(task.intent),action,subject)
    hasproperty(task,:action_object_read) && (companion=merge(companion,(;task.action_object_read)))
    ready = sort!(unique([arbitration.ready;question]))
    served = sort!(unique([arbitration.served;question]))
    return merge(arbitration,(;ready,served,phase_companion=companion))
end

function freeze_question_contracts(arbitration,item,before_ref,proofs,relation_task;circuit=nothing,history=nothing,
                                   program_numeric=nothing,spatial_probe=nothing,prefix_queries=nothing,control_use=nothing,
                                   control_uses_by_question=nothing,history_projection_version=2)
    arbitration.choice.question in arbitration.served && arbitration.choice.action==item.action ||
        error("The selected question has no service contract for this command")
    endpoints = isnothing(relation_task) ? () : get(relation_task,:transitions,())
    served=Set(arbitration.served)
    supports=Set(p.subject[5].endpoint_variable for p in arbitration.candidates
        if p.source==:endpoint && p.action==item.action && p.question in served &&
            hasproperty(p.subject[5],:endpoint_variable) && first(p.subject[5].endpoint_variable)=="support")
    claims=endpoint_observation_index(endpoints,before_ref,supports)
    reading_index=nothing
    bindings=Dict(b.question=>b.note for b in get(arbitration,:program_binding_offers,()))
    companion = get(arbitration,:phase_companion,nothing)
    # Index the selected public command once, preserving first-occurrence
    # lookup for repeated proposals and the leader/companion precedence.
    addressed=Dict{String,NamedTuple}()
    for p in arbitration.candidates
        p.action==item.action && p.question in served && get(p,:ready,true) || continue
        get!(addressed,p.question,p)
    end
    result = NamedTuple[]
    for id in arbitration.served
        p = if arbitration.choice.question==id
            arbitration.choice
        elseif !isnothing(companion) && companion.question==id
            companion.action==item.action || error("Companion phase read changed its selected complete command")
            companion
        else
            addressed[id]
        end
        distinction=get(p,:output_distinction,nothing)
        bound_distinction=!isnothing(distinction) && !isnothing(circuit) &&
            distinction.condition==response_digest(output_distinction_condition(circuit)) &&
            any(v->v==distinction.view,get(circuit,:effect_query_bindings,()))
        model = if p.source==:circuit && !isnothing(circuit)
            if isnothing(distinction) || bound_distinction
                (;kind=:circuit,digest=circuit.digest,model_ref=circuit.model_ref)
            end
        elseif p.reason=="test_history_response" && !isnothing(history) &&
                (history_projection_version<2 || !hasproperty(p.subject[5],:transfer))
            target=get(something(p.subject[5],(;)),:history,nothing)
            ticket=isnothing(target) ? nothing : get(target,:ticket,nothing)
            found=isnothing(ticket) ? nothing : findfirst(t->response_field(t,:id)==ticket,get(history,:future_tests,()))
            if !isnothing(found)
                forecast=history.future_tests[found]
                (;kind=:history,digest=history.digest,model_ref=response_field(forecast,:model_ref),ticket)
            elseif isnothing(ticket)
                (;kind=:history,digest=history.digest,model_ref=history.model_ref)
            end
        end
        obligation=p.source==:endpoint ? p.subject[5] : nothing
        observation=if !isnothing(obligation) && hasproperty(obligation,:endpoint_variable)
            observed=if first(obligation.endpoint_variable)=="reading"
                if isnothing(reading_index)
                    reading_index=endpoint_reading_index(get(item,:meter_predictions,()),before_ref,item.action)
                end
                endpoint_reading_observation(obligation,reading_index)
            else
                endpoint_question_observation(obligation,claims)
            end
            isnothing(observed) && error("Endpoint service lost its required frozen observations")
            observed
        end
        numeric = p.source==:program && p.reason=="test_program_numeric_step" ? program_numeric : nothing
        references = if !isnothing(numeric)
            [port.query for port in numeric.ports]
        elseif bound_distinction
            distinction.view.queries
        elseif !isnothing(observation)
            [q.query_ref for q in observation.predictions]
        elseif p.source == :effect_discrimination && p.reason in ("observe_unseen_output_class","observe_unseen_joint_output_class")
            probe=p.output_observation
            probe.before==before_ref && probe.action==item.action &&
                any(o->o.probe==probe,get(item,:output_observations,())) ||
                error("Output observation lost its original input class")
            String[]
        elseif hasproperty(p,:regulation_probe)
            probe=p.regulation_probe
            probe.before==before_ref && !isnothing(probe.group) && probe.action==item.action && p.subject==[probe.scope] &&
                !p.control && p.reason=="test_regulated_change" && p.source==:effect_discrimination ||
                error("Regulation experiment lost the paid input")
            String[]
        elseif hasproperty(p,:observation_probe)
            probe=p.observation_probe
            probe.before==before_ref && probe.action==item.action && probe.mode=="repeat" &&
                probe.answer!=probe.rival && !isempty(probe.facts) && p.subject==[probe.scope] ||
                error("Observation probe has no competing before-bound reading")
            String[]
        elseif hasproperty(p,:reverse_probe)
            probe=p.reverse_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.problem] &&
                probe.question==p.question && p.reason=="test_directed_effect" &&
                p.source==:effect_discrimination && !p.control || error("Unbound directed experiment")
            String[]
        elseif hasproperty(p,:revision_probe)
            probe=p.revision_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.problem] &&
                probe.question==p.question && p.reason=="test_revision_alternatives" &&
                p.source==:effect_discrimination && !p.control || error("Unbound revision experiment")
            String[]
        elseif hasproperty(p,:whole_probe)
            probe=p.whole_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.problem] &&
                probe.question==p.question && p.reason=="test_whole_projection" &&
                p.source==:effect_discrimination && !p.control || error("Unbound whole experiment")
            String[]
        elseif hasproperty(p,:factor_probe)
            probe=p.factor_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.problem] &&
                probe.question==p.question && p.reason=="test_factor_program" &&
                p.source==:effect_discrimination && !p.control || error("Unbound factor experiment")
            String[]
        elseif hasproperty(p,:search_probe)
            probe=p.search_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.problem] &&
                probe.question==p.question && p.reason=="test_search_experiment" &&
                p.source==:effect_discrimination && !p.control || error("Unbound search experiment")
            String[]
        elseif hasproperty(p,:generated_probe)
            probe=p.generated_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==[probe.scope] &&
                probe.question==p.question && p.reason=="test_generated_route" &&
                p.source==:effect_discrimination && !p.control || error("Unbound generated route")
            String[]
        elseif hasproperty(p,:effect_probe)
            probe=p.effect_probe
            probe.before==before_ref && probe.command==action_key(item.action) && p.subject==probe.definitions &&
                p.source==:effect_discrimination && !p.control && !isempty(probe.definitions) ||
                error("Invented effect changed scope")
            String[]
        elseif hasproperty(p,:construction_probe)
            probe=p.construction_probe
            probe.before_ref==before_ref && probe.action==item.action ||
                error("Construction question changed its original action or prefix")
            queries=Dict(q.query_ref=>q for f in item.forecasts for q in f.claims)
            for expected in probe.expected
                q=get(queries,expected.query_ref,nothing)
                !isnothing(q) && q.before_ref==before_ref && q.action==item.action &&
                    q.definition==expected.definition && q.value==expected.value && q.guard=="proven" &&
                    q.holds===true && string(q.window)==probe.scope.window && q.phase==probe.scope.phase &&
                    construction_operand_points(get(q,:operand,nothing))==Set(probe.scope.points) ||
                    error("Construction question lost a frozen competitor")
            end
            getproperty.(probe.expected,:query_ref)
        elseif p.source == :effect_discrimination && p.reason=="test_residual_omission"
            probe=p.residual_omission_probe
            q=only(q for f in item.forecasts for q in f.claims if q.query_ref==probe.query)
            q.before_ref==before_ref && q.action==item.action && residual_omission_probe(q)==probe ||
                error("Residual omission question changed its original bound predictions")
            [q.query_ref]
        elseif p.source == :effect_discrimination && p.reason=="validate_typed_effect_control"
            any(f->any(binding->getproperty.(binding,:query_ref)==p.validation_queries &&
                typed_control_validation_identity(binding)==p.subject &&
                all(q->q.before_ref==before_ref && q.action==item.action,binding),
                typed_control_validation_bindings(f.choice.model,f.claims)),item.forecasts) ||
                error("Typed effect validation lost its original complete binding")
            p.validation_queries
        elseif p.source == :effect_discrimination && p.reason=="test_joint_effect_output"
            definitions=Set(p.subject)
            queries=[q for f in get(item,:forecasts,()) for q in f.claims if q.definition in definitions &&
                q.semantics==:sufficient && q.guard=="proven" && joint_alternatives(get(q,:joint_prediction,nothing))]
            isempty(queries) && error("Joint question lost its original declarations")
            marker=first(queries).expression.joint_output
            ports=eachindex(marker.widths)
            length(queries)==length(ports) && Set(getproperty.(queries,:port))==Set(ports) &&
                all(q->q.expression.joint_output==marker && q.joint_prediction==first(queries).joint_prediction && q.before_ref==before_ref &&
                    q.action==item.action,queries) || error("Joint question lost its common frozen output")
            getproperty.(queries,:query_ref)
        elseif p.source == :effect_discrimination
            definitions = Set(p.subject)
            [q.query_ref for f in get(item,:forecasts,()) for q in f.claims if q.definition in definitions && !isnothing(q.holds)]
        elseif hasproperty(p,:evidence) && !isempty(p.evidence.roles)
            String[]
        elseif hasproperty(p,:model_outputs) || hasproperty(p,:evidence)
            effect_queries=Dict(q.query_ref=>q for f in item.forecasts for q in f.claims)
            outputs=hasproperty(p,:evidence) ? p.evidence.outputs : p.model_outputs
            isempty(outputs) && error("A control evidence offer has no observable output")
            for output in outputs
                q=get(effect_queries,output.query_ref,nothing)
                !isnothing(q) && q.before_ref==before_ref && q.action==item.action && q.holds===true &&
                    all(k->getproperty(q,k)==getproperty(output,k),keys(output)) ||
                    error("Base model service lost a necessary pre-action effect query")
            end
            [q.query_ref for q in outputs]
        elseif p.source == :endpoint
            ids = Set(p.subject[3])
            [q.query_ref for t in endpoints if t.key in ids for q in get(t,:query_refs,()) if !hasproperty(q,:variable)]
        elseif p.source==:relation && !isnothing(relation_task) && relation_task.intent==Symbol(p.reason)
            [q.query_ref for t in endpoints for q in get(t,:query_refs,())]
        else
            [q.query_ref for q in proofs if q.question==id]
        end
        public_query=isnothing(prefix_queries) ? public_relation_question(p) :
            get(() -> public_relation_question(p),prefix_queries,id)
        record=(;question=id,p.source,p.subject,p.reason,before_ref,action=item.action,queries=sort!(unique(references)),model)
        revision=companion_revision(record,relation_task)
        isnothing(revision) || (record=merge(record,(revision_input=revision,)))
        use=isnothing(control_uses_by_question) ? (!isnothing(control_use) && id==control_use.question ? control_use : nothing) :
            get(control_uses_by_question,id,nothing)
        if !isnothing(use)
            record=merge(record,(control_use=use,queries=sort!(unique([record.queries;
                String[port.query for port in use.ports if !isnothing(port.query)]]))))
        end
        if hasproperty(p,:scientific_question)
            query=arbitration.scientific_questions[p.scientific_question]
            query.before_ref==before_ref && query.action==item.action ||
                error("A scientific question changed its original action or prefix")
            record=merge(record,(;p.scientific_question))
        end
        hasproperty(p,:literal_count) && (record=merge(record,(;p.literal_count)))
        isnothing(distinction) || (record=merge(record,(;output_distinction=distinction)))
        hasproperty(p,:evidence) && (record=merge(record,(;p.evidence)))
        hasproperty(p,:repair_probe) && (record=merge(record,(;p.repair_probe)))
        hasproperty(p,:output_observation) && (record=merge(record,(;p.output_observation)))
        hasproperty(p,:regulation_probe) && (record=merge(record,(;p.regulation_probe)))
        hasproperty(p,:observation_probe) && (record=merge(record,(;p.observation_probe)))
        hasproperty(p,:operational_probe) && (record=merge(record,(;p.operational_probe)))
        hasproperty(p,:generated_probe) && (record=merge(record,(;p.generated_probe)))
        hasproperty(p,:search_probe) && (record=merge(record,(;p.search_probe)))
        hasproperty(p,:factor_probe) && (record=merge(record,(;p.factor_probe)))
        hasproperty(p,:whole_probe) && (record=merge(record,(;p.whole_probe)))
        hasproperty(p,:reverse_probe) && (record=merge(record,(;p.reverse_probe)))
        hasproperty(p,:revision_probe) && (record=merge(record,(;p.revision_probe)))
        hasproperty(p,:effect_probe) && (record=merge(record,(;p.effect_probe)))
        hasproperty(p,:construction_probe) && (record=merge(record,(;p.construction_probe)))
        hasproperty(p,:residual_omission_probe) && (record=merge(record,(;p.residual_omission_probe)))
        hasproperty(p,:prepared_residual_omission) && (record=merge(record,(;p.prepared_residual_omission)))
        hasproperty(p,:preparation_probe) && (record=merge(record,(;p.preparation_probe)))
        hasproperty(p,:capability) && (record=merge(record,(;p.capability)))
        hasproperty(p,:projected_distinction) && (record=merge(record,(;p.projected_distinction)))
        hasproperty(p,:policy_conflict_probe) && (record=merge(record,(;p.policy_conflict_probe)))
        hasproperty(p,:lift_probe) && (record=merge(record,(;p.lift_probe)))
        if hasproperty(p,:frontier_preparation)
            frontier_preparation_action(p.frontier_preparation)==item.action ||
                error("Frontier preparation belongs to a different command")
            record=merge(record,(;p.frontier_preparation))
        end
        if hasproperty(p,:role_binding_probe)
            p.role_binding_probe.premise.action==item.action || error("Role experiment used a different command")
            record=merge(record,(;p.role_binding_probe))
            hasproperty(p,:control_use) && (record=merge(record,(role_control=p.control_use,)))
        end
        hasproperty(p,:program_validation) && (record=merge(record,(;p.program_validation)))
        if haskey(bindings,id)
            note=bindings[id]
            binding=(;definition=note["program"],publication=note["publication"],step=note["step"],
                query=note["command_role_query"],reads=note["event_reads"])
            record=merge(record,(;program_binding=binding))
        end
        isnothing(observation) || (record=merge(record,(;observation)))
        isnothing(public_query) || (record=merge(record,(;public_query)))
        if hasproperty(p,:action_object_read)
            read=p.action_object_read
            get(something(public_query,(;)),:kind,nothing)==:phase_response_contrast &&
                read.scope==public_query.scope && read.context==public_query.context &&
                read.before_ref==before_ref && read.action==item.action ||
                error("Action–object interpretation changed its ordinary scope or command")
            record=merge(record,(;action_object_read=read))
        end
        isnothing(numeric) || (record=merge(record,(;program_numeric=numeric)))
        if hasproperty(p,:visual_continuation)
            p.visual_continuation.previous.event==before_ref && p.visual_continuation.next.action==item.action ||
                error("Visual continuation changed its predecessor or full command")
            record=merge(record,(;p.visual_continuation))
        end
        if p.source==:spatial && length(p.subject)==3
            forecast=get(something(spatial_probe,(;)),:forecast,nothing)
            !isnothing(spatial_probe) && p.subject[2]==(isnothing(forecast) ? spatial_probe.binding.point : forecast.frontier) &&
                last(p.subject)==spatial_probe.scope && item.action==spatial_probe.action ||
                error("Spatial question changed its frozen role or command")
            record=merge(record,(;spatial_probe))
        elseif p.source==:spatial && hasproperty(p,:survey_scope)
            !isnothing(spatial_probe) && hasproperty(spatial_probe,:survey) && spatial_probe.scope==p.survey_scope &&
                p.subject==(p.reason,spatial_probe.survey.viewpoint) && item.action==spatial_probe.action ||
                error("Survey service changed its original viewpoint or command")
            record=merge(record,(;spatial_probe))
        end
        push!(result,freeze_control_object(record))
    end
    check_served_contracts(arbitration.served,result,item.action,before_ref)
    return result
end

function endpoint_reading_checks(contracts,before,after,event;groups=nothing)
    observations=[c.observation for c in contracts if hasproperty(c,:observation) && hasproperty(c.observation,:readings)]
    isempty(observations) && return ()
    prior,final=last(before.frames),last(after.frames)
    boundary=receipt_query_boundary(before,after)
    if isnothing(groups) && any(s.family=="count" for o in observations for s in values(o.readings))
        groups=(public_components(prior),public_components(final))
    end
    old_groups,new_groups=something(groups,(nothing,nothing))
    measured=Dict{String,Union{Nothing,Int}}()
    rows=NamedTuple[]
    for o in observations, p in o.predictions
        scope=o.readings[p.version]
        actual=get!(measured,p.version) do
            window=query_window(boundary,:final,-1;global_extent=scope.family=="count")
            input=frozen_numeric_value(scope,prior,old_groups)
            window.readable && !isnothing(input) && input==scope.before ? frozen_numeric_value(scope,final,new_groups) : nothing
        end
        observable=!isnothing(actual)
        agreement=!observable ? :unknown : actual==p.value ? :established : :refuted
        push!(rows,(;p.query_ref,o.variable,predicted_value=p.value,definition_version=p.version,
            semantic_digest=p.definition,event,applicability=:applicable,independent=true,observable,observed_value=actual,agreement))
    end
    return rows
end

function endpoint_question_feedback(observation,checks,event)
    actual=nothing
    supported=false
    refuted=false
    projected=first(observation.variable)=="support"
    for prediction in observation.predictions
        row=get(checks,prediction.query_ref,nothing)
        isnothing(row) && continue
        view=projected ? support_observation(row.operand,row.expected,row.phase) : row
        !isnothing(view) && view.variable==observation.variable && view.predicted_value==prediction.value && row.definition_version==prediction.version &&
            row.semantic_digest==prediction.definition && (isnothing(event) || row.event==event) ||
            error("Endpoint question settled with a different frozen answer")
        row.applicability==:applicable && row.independent && row.observable || continue
        observed=projected ? (isnothing(row.raw_value) ? nothing : row.raw_value==observation.variable[4]) : row.observed_value
        isnothing(observed) && continue
        if !isnothing(actual) && actual!=observed
            error("One endpoint variable produced inconsistent readings from one receipt")
        end
        actual=observed
        agrees=prediction.value==actual
        (projected || row.agreement==(agrees ? :established : :refuted)) ||
            error("Endpoint verdict disagrees with its measured value")
        supported|=agrees
        refuted|=!agrees
    end
    status,reason=if isnothing(actual)
        (:pending,:endpoint_unobserved)
    elseif observation.predicate==:check_prediction
        (:resolved,:checked_endpoint_prediction)
    elseif supported && refuted
        (:resolved,:distinguished_predictions)
    else
        (:pending,:no_competing_outcome)
    end
    return (;status,reason,observed_value=actual)
end

function public_relation_answer(query,receipt,event)
    if query.kind==:changed_context_response
        comparison = isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:context_comparison,nothing)
        if isnothing(comparison) || any(k->getproperty(query,k)!=getproperty(comparison,k),
                (:prior,:previous_context,:context,:appearance)) ||
                comparison.confirmed_tests!=query.prior_confirmed_tests+1
            return (;status=:pending,reason=:needs_context_comparison,observed=nothing)
        end
        return (;status=:resolved,reason=:context_response_observed,observed=comparison.response_changed)
    elseif query.kind==:ordered_control
        !isnothing(receipt) && receipt.event==event || error("Ordered control lost its confirmed receipt")
        return receipt.ordered_controls[query.question]
    elseif query.kind==:delayed_response
        observed=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:delayed_response,nothing)
        if !isnothing(observed)
            a,b=observed.initial,observed.followup
            a.event==query.prefix && a.before==query.prefix_before && b.before==a.event && b.event==event &&
                observed.initial_action==query.input && observed.followup_action==query.followup ||
                error("Follow-up response changed its original consecutive command windows")
            if a.same_context && all(==(0),a.changes) && !isnothing(b.final_changes)
                return (;status=:resolved,reason=:ordered_followup_observed,observed)
            end
        end
        return (;status=:pending,reason=:followup_window_unresolved,observed)
    elseif query.kind==:rebound_response
        readings=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:rebound_responses,nothing)
        observed=isnothing(readings) ? nothing : get(readings,query.question,nothing)
        if !isnothing(observed) && !isnothing(observed.source.final_changes) && !isnothing(observed.response.final_changes)
            return (;status=:resolved,reason=:rebound_windows_observed,observed)
        end
        return (;status=:pending,reason=:rebound_window_unresolved,observed)
    elseif query.kind==:conditional_history
        !isnothing(receipt) && receipt.event==event || error("History program lost its receipt")
        return receipt.history_programs[query.question]
    elseif query.kind==:context_transfer
        !isnothing(receipt) && receipt.event==event || error("Context transfer lost its original receipt")
        return receipt.context_transfers[query.question]
    elseif query.kind==:ordered_suffix
        !isnothing(receipt) && receipt.event==event || error("Ordered suffix lost its original receipt")
        return receipt.suffix_readings[query.question]
    elseif query.kind==:history_projection
        !isnothing(receipt) && receipt.event==event || error("History projection lost its original receipt")
        return receipt.history_transfers[query.question]
    elseif query.kind==:prefix_contrast_response
        readings=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:prefix_responses,nothing)
        observed=isnothing(readings) ? nothing : get(readings,query.question,nothing)
        if !isnothing(observed) && !isnothing(observed.baseline.final_changes) && !isnothing(observed.response.final_changes)
            return (;status=:resolved,reason=:ordered_prefix_contrast_observed,observed)
        end
        return (;status=:pending,reason=:prefix_contrast_window_unresolved,observed)
    elseif query.kind==:phase_response_contrast
        readings=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:phase_responses,nothing)
        answer=isnothing(readings) ? nothing : get(readings,query.scope,nothing)
        return isnothing(answer) ? (;status=:pending,reason=:phase_response_unread_or_indistinguishable,observed=nothing) : answer
    end
    if isnothing(receipt) || receipt.event!=event || receipt.window!=query.window
        return (;status=:pending,reason=:needs_public_receipt,observed=nothing)
    end
    observed = if query.kind==:advancement
        receipt.advanced || receipt.state=="WIN"
    elseif query.kind==:action_available
        receipt.state=="NOT_FINISHED" && query.action in receipt.available_actions
    elseif query.kind==:visited_public_binding
        return (;status=:resolved,reason=:visited_declared_public_binding,observed=true)
    end
    return isnothing(observed) ? (;status=:pending,reason=:needs_public_receipt,observed) :
        (;status=:resolved,reason=:public_result_observed,observed)
end

function control_role_reading(evidence,before,after)
    frame=last(before.frames)
    for role in evidence.roles
        [frame[y+1,x+1] for (x,y,_) in role.support]==role.prior ||
            error("Control observation moved away from its frozen input role")
    end
    final=last(after.frames)
    readable=query_window(receipt_query_boundary(before,after),:final,-1).readable
    return [(;r.port,values=readable && all(c->checkbounds(Bool,final,c[2]+1,c[1]+1),r.support) ?
        [final[y+1,x+1] for (x,y,_) in r.support] : nothing) for r in evidence.roles]
end

function settle_typed_control_validations(contracts,forecasts,checks,feedback,groups,event)
    results=Dict{String,Tuple{Symbol,Symbol}}()
    served=filter(c->c.source==:effect_discrimination && c.reason=="validate_typed_effect_control",contracts)
    isempty(served) && return results
    declarations=Dict(q.query_ref=>q for f in forecasts for q in f.claims)
    observed=Dict(r.query_ref=>r for r in checks)
    for c in served
        claims=[declarations[r] for r in c.queries]
        rows=[observed[q.query_ref] for q in claims]
        all(r->r.event==event,rows) || error("Typed effect validation changed its confirmed receipt")
        matches=all(r->r.status==:supported,rows) &&
            (length(rows)==1 || all(r->r.joint_status==:established,rows))
        validated=all(claims) do q
            evidence=get(feedback,(q.definition,q.qualification),nothing)
            validation=isnothing(evidence) ? nothing : get(evidence,:control_validation,nothing)
            !isnothing(validation) && validation.event==event && validation.query==q.query_ref
        end
        results[c.question]=if any(r->r.status==:refuted,rows)
            (:resolved,:effect_control_refuted)
        elseif !matches
            (:pending,:effect_control_unread)
        elseif any(q->!outside_confirmation_sources(groups,event,control_training_reads(q)),claims)
            (:pending,:effect_control_training_group)
        elseif validated
            (:resolved,:effect_control_validated)
        else
            (:pending,:effect_control_unread)
        end
    end
    return results
end

function question_result(contract,checks,observations;event=nothing)
    source = contract.source
    if source===:operational
        row=only(x for x in observations.operational if x.question==contract.question)
        row.event==event && row.supplier==contract.operational_probe.supplier &&
            row.target==contract.operational_probe.target || error("Mismatched operational settlement")
        return isnothing(row.hit) ? (:pending,:operational_boundary) :
            (:resolved,row.hit ? :operational_supported : :operational_refuted)
    end
    if hasproperty(contract,:reverse_probe)
        verdict=observations.reverse_experiment
        probe=contract.reverse_probe
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==probe.command && verdict.seal==probe.seal && verdict.binding==probe.binding &&
            verdict.problem==probe.problem || error("Unsettled directed experiment")
        return isnothing(verdict.measured) ? (:pending,:directed_unknown) : (:resolved,:directed_measured)
    end
    if hasproperty(contract,:revision_probe)
        verdict=observations.search_experiment.revision.trial
        probe=contract.revision_probe
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==probe.command && verdict.binding==probe.binding &&
            verdict.problem==probe.problem || error("Unsettled revision experiment")
        return verdict.status in ("distinguished","refuted") ? (:resolved,:revision_measured) :
            (:pending,:revision_unread)
    end
    if hasproperty(contract,:whole_probe)
        verdict=observations.search_experiment.whole_trial
        probe=contract.whole_probe
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==probe.command && verdict.binding==probe.binding &&
            verdict.problem==probe.problem || error("Unsettled whole experiment")
        return verdict.status in ("supported","refuted") ? (:resolved,:whole_measured) :
            (:pending,:whole_unread)
    end
    if hasproperty(contract,:factor_probe)
        verdict=observations.search_experiment.factor_trial
        probe=contract.factor_probe
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==probe.command && verdict.binding==probe.binding &&
            verdict.problem==probe.problem || error("Unsettled factor experiment")
        return verdict.status in ("supported","refuted") ? (:resolved,:factor_measured) :
            (:pending,:factor_unread)
    end
    if hasproperty(contract,:search_probe)
        verdict=observations.search_experiment
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==contract.search_probe.command || error("Unsettled search experiment")
        return verdict.status in ("supported","refuted") ? (:resolved,:search_measured) :
            (:pending,:search_unread)
    end
    if hasproperty(contract,:generated_probe)
        verdict=observations.generated
        verdict.served && verdict.event==event && verdict.question==contract.question &&
            verdict.selected==contract.generated_probe.command || error("Unsettled generated offer")
        return verdict.boundary=="continuous" ? (:resolved,:generated_response) :
            (:pending,:generated_boundary)
    end
    if hasproperty(contract,:effect_probe)
        probe=contract.effect_probe
        result=observations.invention
        result.seal==probe.seal && result.judgment.event==event || error("Effect observation not precommitted")
        answered=Set(p.definition for p in result.parts if p.status in ("supported","refuted"))
        return issubset(probe.definitions,answered) ? (:resolved,:phase_relation_observed) :
            (:pending,:phase_relation_unreadable)
    end
    if hasproperty(contract,:regulation_probe)
        return regulation_question(contract,observations.regulation_test,event)
    end
    if hasproperty(contract,:observation_probe)
        row=only(r for r in observations.observation_readings if r.question==contract.question)
        row.event==event && row.scope==contract.observation_probe.scope || error("Observation crossed a scope")
        return isnothing(row.answer) ? (:pending,:unread_observation) : (:resolved,:observed_distinction)
    end
    if hasproperty(contract,:observation)
        measured=endpoint_question_feedback(contract.observation,checks,event)
        return measured.status,measured.reason
    end
    rows = [checks[k] for k in contract.queries if haskey(checks,k)]
    verdict(r) = let v = get(r,:agreement,r.status); v==:established ? :supported : v end
    verdicts = Set(verdict(r) for r in rows)
    if hasproperty(contract,:evidence)
        if !isempty(contract.evidence.roles)
            observed=get(get(observations,:role_readings,Dict()),contract.question,nothing)
            read=!isnothing(observed) && length(observed)==length(contract.evidence.roles) &&
                all(r->!isnothing(r.values),observed)
            return read ? (:resolved,:required_role_observed) : (:pending,:awaiting_required_role)
        end
        complete=!isempty(rows) && length(rows)==length(contract.queries) &&
            all(s->s in (:supported,:refuted),verdicts)
        return complete ? (:resolved,:required_public_outputs_observed) : (:pending,:awaiting_required_public_outputs)
    elseif source == :frontier && contract.reason == "distinguish_public_frontier"
        return (:resolved,:visited_public_action)
    elseif source==:relation && contract.reason=="probe_blocked_query"
        answer=observations.query_feedback.answers[contract.question]
        answer.event==event || error("Probe read a different receipt")
        return (answer.status in (:unresolved,:partial) ? :pending : :resolved,answer.status)
    elseif source==:relation && contract.reason=="test_joint_role_method"
        return joint_method_service(contract,observations.click_trace)
    elseif source==:experiment && first(first(contract.subject))==:public_parameters
        return (:resolved,:visited_scheduled_public_binding)
    elseif source==:intervention && contract.reason in ("sample_action_alternative","probe_visible_object",
            "distinguish_uncovered_coordinate","retest_observed_coordinate")
        return (:resolved,:visited_declared_public_binding)
    elseif source==:circuit
        frozen = get(contract,:model,nothing)
        scored = get(observations,:circuit,nothing)
        if !isnothing(frozen) && !isnothing(scored) && response_field(scored,:prediction)==frozen.digest &&
                response_field(scored,:model_ref)==frozen.model_ref
            if hasproperty(contract,:output_distinction)
                learned=response_field(scored,:effect_refinement)
                if !isnothing(learned)
                    target=contract.output_distinction
                    if response_digest(response_field(learned,:parent))==response_digest(target.parent) &&
                            response_digest(response_field(learned,:view))==response_digest(target.view) &&
                            response_digest(response_field(response_field(learned,:refined),:partition))==response_digest(target.mapping)
                        return (:resolved,:output_distinction_refined)
                    end
                end
                return (:pending,response_field(scored,:mass_status)=="structural_zero" ? :model_members_revised :
                    :awaiting_output_distinction)
            end
            members = response_field(scored,:members,())
            statuses = [response_field(m,:status) for m in members]
            isempty(statuses) && return (:pending,:needs_model_prediction)
            any(==("structural_conflict"),statuses) && return (:pending,:model_members_revised)
            all(==("scored"),statuses) && return (:pending,:likelihood_updated)
        end
        return (:pending,:needs_qualified_model_observation)
    elseif contract.reason=="test_history_response"
        frozen=get(contract,:model,nothing)
        feedback=get(observations,:history,nothing)
        if !isnothing(frozen) && !isnothing(feedback) && response_field(feedback,:prediction)==frozen.digest
            if hasproperty(frozen,:ticket)
                answers=filter(r->response_field(r,:ticket)==frozen.ticket,
                    response_field(feedback,:future_tests,()))
                if !isempty(answers)
                    answer=only(answers)
                    status=response_field(answer,:status)
                    status in ("matched","mismatched") && return (:resolved,:future_test_observed)
                    protocols=filter(r->response_field(r,:ticket)==frozen.ticket,
                        response_field(feedback,:protocols,()))
                    running=isempty(protocols) || response_field(only(protocols),:status)=="continuation"
                    return (:pending,status=="continuation" && running ? :awaiting_next_input : :requires_declared_future_sequence)
                end
            else
                history_verdict=response_field(feedback,:verdict)
                history_verdict in ("supported","refuted") && return (:resolved,:history_prediction_checked)
            end
        end
    elseif source==:relation && contract.reason=="prepare_history_response"
        routes=get(observations,:history_routes,nothing)
        answer=isnothing(routes) ? nothing : get(routes,contract.question,nothing)
        isnothing(answer) && return (:pending,:needs_history_preparation_receipt)
        return (:resolved,answer.matched ? :history_preparation_observed : :history_preparation_refuted)
    elseif source == :effect_discrimination && contract.reason=="test_residual_omission"
        row=only(rows)
        row.query_ref==contract.residual_omission_probe.query && row.event==event ||
            error("Residual omission question changed its original confirmed receipt")
        answer=row.residual_omissions
        isnothing(answer.actual) || return (:resolved,:residual_omission_observed)
        training=all(r->r.status==:training_group,answer.results)
        return (:pending,training ? :residual_omission_training_group : :residual_omission_unread)
    elseif source == :effect_discrimination && contract.reason=="validate_typed_effect_control"
        return observations.typed_control_validations[contract.question]
    elseif source == :effect_discrimination && contract.reason=="test_constructed_effect_output"
        if !isempty(rows) && length(rows)==length(contract.queries) && all(s->s in (:supported,:refuted),verdicts)
            return (:resolved,:constructed_output_observed)
        end
    elseif source == :effect_discrimination && contract.reason=="test_joint_effect_output"
        if !isempty(rows) && length(rows)==length(contract.queries)
            first_status=get(first(rows),:joint_status,:unresolved)
            first_row=get(first(rows),:joint_row,nothing)
            all(r->get(r,:joint_status,:unresolved)==first_status && get(r,:joint_row,nothing)==first_row,rows) ||
                error("A joint question settled with different original tuples")
            first_status==:established && return (:resolved,:joint_output_observed)
            first_status==:refuted && return (:resolved,:joint_output_refuted)
        end
    elseif source == :effect_discrimination || source == :endpoint
        # Two outcomes on different ports can coexist. Only opposing forecasts
        # of the same observable can witness this particular discrimination.
        supported = Set{Any}()
        refuted = Set{Any}()
        for r in rows
            channel = get(r,:channel,get(r,:operand,nothing))
            isnothing(channel) && continue
            # An endpoint operand can change during one response. Compare only
            # predictions for the same frozen window and frame ordinal.
            if source == :endpoint
                channel = (r.window,r.phase,channel)
            end
            status = verdict(r)
            if status == :supported
                channel in refuted && return (:resolved,:distinguished_predictions)
                push!(supported,channel)
            elseif status == :refuted
                channel in supported && return (:resolved,:distinguished_predictions)
                push!(refuted,channel)
            end
        end
    elseif source == :repeat_confirmation
        c = observations.confirmation
        if !isnothing(c) && c.origin == first(contract.subject) && c.status == "completed" && isnothing(c.question)
            return (:resolved,:repeat_question_answered)
        end
    elseif source == :public_goal
        readings=get(observations,:program_bindings,nothing)
        if hasproperty(contract,:preparation_probe)
            reading=get(get(observations,:goal_readings,Dict()),contract.question,nothing)
            isnothing(reading) && return (:pending,:awaiting_preparation_read)
            reading.scope==first(contract.subject) && reading.action==contract.action && reading.event==event ||
                error("Preparation observation changed its original goal, action or receipt")
            status=reading.query_status
            status==:preparation_observed && return (:resolved,status)
            status==:preparation_absent && return contract.reason=="observe_goal_preimage" ?
                (:resolved,status) : (:pending,status)
            return (:pending,:awaiting_preparation_read)
        end
        g = hasproperty(contract,:program_binding) && !isnothing(readings) ?
            get(readings,contract.question,nothing) : observations.goal
        if !isnothing(g) && get(g,:scope,nothing)==first(contract.subject)
            if hasproperty(contract,:capability)
                g.event==event && g.action==contract.action || error("Unrelated effect experiment receipt")
                return g.query_status==:effect_boundary ? (:pending,g.query_status) : (:resolved,g.query_status)
            elseif contract.reason=="observe_program_binding"
                g.query_status==:command_role_observed && g.before==contract.before_ref &&
                    g.action==contract.action && g.event==event && return (:resolved,:command_role_observed)
            elseif contract.reason=="observe_goal_preimage" && g.query_status in (:preparation_absent,:preparation_observed) && g.action==contract.action && g.event==event
                return (:resolved,g.query_status)
            elseif g.query_status in (:public_goal_observed,:preparation_observed)
                if contract.reason in ("regress_public_endpoint","repair_program_interface") && !isempty(contract.queries) &&
                        (length(rows)!=length(contract.queries) || verdicts!=Set([:supported]))
                    return (:pending,:awaiting_required_endpoint_outputs)
                end
                return (:resolved,g.query_status)
            end
        end
    elseif source == :program && hasproperty(contract,:program_numeric)
        ports = get(observations,:program_numeric,())
        measured = Set(r.query for r in ports if r.before==contract.before_ref && r.event==event &&
            r.applicability==:experimental && r.result in ("supported","refuted"))
        return Set(contract.queries) ⊆ measured ? (:resolved,:checked_program_numeric_prediction) :
            (:pending,:needs_observation)
    elseif source == :program && hasproperty(contract,:program_validation)
        c=get(observations,:program_interface,nothing)
        exact=!isnothing(c) && c.event==event && c.before==contract.before_ref && c.dispatch.action==contract.action &&
            all(k->getproperty(c,k)==getproperty(contract.program_validation,k),keys(contract.program_validation))
        return exact ? (:resolved,:confirmed_repaired_program_interface) : (:pending,:awaiting_repaired_program_observation)
    elseif source == :program && observations.program == "effect_refuted"
        refutation=get(observations,:program_refutation,nothing)
        if !isnothing(refutation) && refutation.event==event && refutation.question==contract.question &&
                any(r->r.query_ref in contract.queries,refutation.queries)
            return (:resolved,:required_step_output_refuted)
        end
    elseif source == :program && observations.program in ("completed","advance") &&
            !isempty(rows) && length(rows)==length(contract.queries) && verdicts==Set([:supported])
        # Several proposals may share a command and even a predicted port.
        # Only this invocation owns the confirmed step of the cursor.
        service=get(observations,:program_service,nothing)
        if !isnothing(service) && !isempty(contract.subject) && first(contract.subject)==service &&
                allunique(contract.queries)
            return (:resolved,:required_step_outputs_observed)
        end
    elseif source == :base && !isempty(rows) && length(rows)==length(contract.queries) &&
            all(s->s in (:supported,:refuted),verdicts)
        return (:resolved,:declared_action_outputs_checked)
    end
    return (:pending,isempty(rows) ? :needs_observation : :requires_further_evidence)
end

function settle_history_preparations(agenda,contracts,event)
    answers=Dict{String,NamedTuple}()
    for contract in contracts
        contract.source==:relation && contract.reason=="prepare_history_response" || continue
        route=contract.subject[5]
        index=length(agenda.samples)
        row=agenda.samples[index]
        relation_ref(row)==event["event_id"] && row.effects.before_id==contract.before_ref==event["before_ref"] &&
            contract.action==row.effects.action || error("History preparation lost its original confirmed action")
        output=history_test_output(agenda,index,route.scopes)
        matched=!row.advanced && row.state=="NOT_FINISHED" && output==route.expected
        answers[contract.question]=(;event=relation_ref(row),expected=route.expected,output,matched)
    end
    return answers
end

function pending_program_observation(state,question,event,dispatch,observed_at)
    isnothing(question) && return false
    previous=get(state.pending,question,nothing)
    return !isnothing(previous) && previous.source==:program && previous.event==dispatch.event==event["before_ref"] &&
        previous.before_ref==dispatch.before && previous.action==dispatch.action && observed_at==event["event_id"]
end

function settle_service!(state,ticket,event;checks=(),observations=(;confirmation=nothing,goal=nothing,program=nothing),
                         recovered_validations=(),recovered_refutations=())
    event["action"] == ticket.choice.action && event["completion"] == "confirmed" ||
        error("Service requires the selected command's confirmed receipt")
    hasproperty(ticket,:contracts) && check_served_contracts(ticket.served,ticket.contracts,event["action"],event["before_ref"])
    before = sort!(collect(keys(state.pending)))
    event["event_id"] in state.receipts && return (;event=event["event_id"],before,after=before,questions=NamedTuple[])
    state.number <= ticket.round <= state.number + 1 || error("Stale service round")
    scientific=get(observations,:scientific,Dict())
    keys(scientific)==keys(get(ticket,:scientific_readers,Dict())) ||
        error("Scientific settlement changed the readers frozen for this command")
    all(r->r.event==event["event_id"] && r.response_blob==event["response_blob"],values(scientific)) ||
        error("Scientific settlement requires its original response")
    recovered=NamedTuple[]
    for validation in recovered_validations
        (;question,proof)=validation
        pending_program_observation(state,question,event,proof.dispatch,proof.recovered_at) || continue
        push!(recovered,(;question,event=proof.event,observed_at=proof.recovered_at,confirmation=proof.digest))
        delete!(state.pending,question)
    end
    for refutation in recovered_refutations
        (;question,root,dispatch,digest)=refutation
        pending_program_observation(state,question,event,dispatch,root.recovered_at) || continue
        push!(recovered,(;question,root.event,observed_at=root.recovered_at,refutation=digest))
        delete!(state.pending,question)
    end
    for question in get(ticket,:retired_controls,())
        delete!(state.pending,question)
        delete!(state.blocked,question)
    end
    for question in ticket.blocked
        request=get(get(ticket,:repair_blocked,Dict()),question,nothing)
        if !isnothing(request)
            state.blocked[question]=(;event=event["event_id"],reason=:awaiting_open_effect_binding,
                resume=:matching_role_and_domain,request)
            continue
        end
        evidence=get(get(ticket,:control_blocked,Dict()),question,nothing)
        if !isnothing(evidence)
            old=get(state.blocked,question,(;))
            state.blocked[question]=merge(old,(;event=event["event_id"],reason=evidence.missing,resume=evidence.wake,evidence))
            continue
        end
        blockers=get(ticket,:endpoint_blocked,nothing)
        reason=isnothing(blockers) ? :preconditions_unavailable : get(blockers,question,:preconditions_unavailable)
        previous=get(state.blocked,question,nothing)
        if isnothing(previous) || previous.reason!=reason
            state.blocked[question]=(;event=event["event_id"],reason,resume=:producer_ready)
        end
    end
    for question in ticket.ready
        delete!(state.blocked,question)
    end
    state.number = ticket.round
    state.remaining = setdiff(Set(ticket.ready),ticket.served)
    results = NamedTuple[]
    by_ref = Dict(r.query_ref=>r for r in checks if !isnothing(get(r,:query_ref,nothing)))
    for c in get(ticket,:contracts,())
        c.before_ref==event["before_ref"] && c.action==event["action"] && c.question in ticket.served ||
            error("Question was not frozen for this command")
        observation=get(c,:observation,nothing)
        measured=isnothing(observation) ? nothing : endpoint_question_feedback(observation,by_ref,event["event_id"])
        public_query=get(c,:public_query,nothing)
        public_answer=isnothing(public_query) ? nothing : public_relation_answer(public_query,
            get(observations,:public,nothing),event["event_id"])
        spatial_probe=get(c,:spatial_probe,nothing)
        spatial_answer=isnothing(spatial_probe) ? nothing : observations.spatial_probes[c.question]
        visual_answer=hasproperty(c,:visual_continuation) ? observations.visual_continuations[c.question] : nothing
        answer=hasproperty(c,:repair_probe) ? observations.repair_readings[c.question] : nothing
        output_answer=hasproperty(c,:output_observation) ? observations.output_observations[c.question] : nothing
        preparation=hasproperty(c,:frontier_preparation) ? observations.frontier_preparations[c.question] : nothing
        role_binding=hasproperty(c,:role_binding_probe) ? observations.role_bindings[c.question] : nothing
        construction=get(get(observations,:construction_answers,Dict()),c.question,nothing)
        projected=hasproperty(c,:projected_distinction) ? c.projected_distinction : nothing
        bound_answer=get(scientific,get(c,:scientific_question,nothing),nothing)
        control=get(c,:control_use,nothing)
        status,reason = if !isnothing(control)
            answered=haskey(observations,:control_answers_by_question) ? observations.control_answers_by_question[c.question] :
                observations.control_answer
            answered.scope==control.scope && answered.question==c.question ||
                error("Control response changed its original scoped question")
            answered.status==:supported ? (:resolved,:control_use_supported) :
                answered.status==:refuted ? (:resolved,:control_use_refuted) : (:pending,:control_use_unread)
        elseif !isnothing(bound_answer)
            bound_answer.status,bound_answer.reason
        elseif !isnothing(construction)
            construction.status==:unread ? (:pending,:construction_read_unavailable) :
                !construction.independent ? (:pending,:construction_needs_independent_receipt) :
                construction.status==:changed ? (:resolved,:construction_hold_refuted) : (:pending,:construction_hold_observed)
        elseif !isnothing(answer)
            answer.truth==proven ? (:resolved,:observed_supporting_joint_response) :
                (:pending,answer.truth==disproven ? :observed_contrary_joint_response : :awaiting_readable_joint_response)
        elseif !isnothing(output_answer)
            isnothing(output_answer.value) ? (:pending,:output_class_unobserved) : (:resolved,:output_class_observed)
        elseif !isnothing(preparation)
            get(preparation,:status,nothing)==:unread ? (:pending,:frontier_step_unread) :
                (:resolved,preparation.matched ? :frontier_step_observed : :frontier_step_refuted)
        elseif !isnothing(role_binding)
            role_binding_service(c.role_binding_probe,role_binding)
        elseif !isnothing(projected)
            outcome=get(observations,:abstraction,nothing)
            if projected.phase=="preparation"
                !isnothing(outcome) && outcome["question"]==projected.question &&
                    outcome["preparation_sha256"]==projected.digest && outcome["node"]==projected.node ||
                    error("Experiment preparation lost its own receipt")
                value=outcome["status"]
                value=="confirmed" ? (:resolved,:experiment_preparation_confirmed) :
                    value=="refuted" ? (:resolved,:experiment_preparation_refuted) : (:pending,:experiment_preparation_unread)
            else
                resolved=!isnothing(outcome) && outcome["question"]==projected.question && outcome["status"]=="resolved"
                if isnothing(projected.digest)
                    resolved ? (:resolved,:direct_distinction_observed) : (:pending,:direct_distinction_unread)
                else
                    resolved ? (:resolved,:prepared_distinction_observed) : (:pending,:prepared_distinction_unread)
                end
            end
        elseif !isnothing(measured)
            measured.status,measured.reason
        elseif !isnothing(public_answer)
            public_answer.status,public_answer.reason
        elseif !isnothing(spatial_answer)
            spatial_answer.status,spatial_answer.reason
        elseif !isnothing(visual_answer)
            reason=get(c.visual_continuation.next,:observe_frontier,false) ? :visual_frontier_ : :visual_continuation_
            (visual_answer.status==:unread ? :pending : :resolved,Symbol(reason,visual_answer.status))
        else
            question_result(c,by_ref,observations;event=event["event_id"])
        end
        last_result = (;question=c.question,source=c.source,event=event["event_id"],c.before_ref,
            c.action,c.queries,status,reason,attempted=true)
        hasproperty(c,:scientific_question) && (last_result=merge(last_result,(;c.scientific_question)))
        isnothing(answer) || (last_result=merge(last_result,(repair_answer=answer,)))
        isnothing(output_answer) || (last_result=merge(last_result,(;output_answer)))
        isnothing(preparation) || (last_result=merge(last_result,(frontier_preparation_answer=preparation,)))
        isnothing(role_binding) || (last_result=merge(last_result,(role_binding_answer=role_binding,)))
        if hasproperty(c,:evidence)
            last_result=merge(last_result,(;c.evidence))
            isempty(c.evidence.roles) || (last_result=merge(last_result,
                (role_readings=get(get(observations,:role_readings,Dict()),c.question,nothing),)))
        end
        isnothing(measured) || (last_result=merge(last_result,(;observation,measured.observed_value)))
        isnothing(public_answer) || (last_result=merge(last_result,(;public_query,public_answer.observed)))
        isnothing(spatial_answer) || (last_result=merge(last_result,(;spatial_probe,spatial_answer.observed)))
        isnothing(visual_answer) || (last_result=merge(last_result,(;visual_continuation=c.visual_continuation,visual_answer)))
        isnothing(construction) || (last_result=merge(last_result,(;construction)))
        if hasproperty(c,:evidence) && status==:resolved && haskey(state.blocked,c.evidence.original)
            original=state.blocked[c.evidence.original]
            state.blocked[c.evidence.original]=merge(original,(observed_scope=c.evidence.signature,receipt=last_result))
        end
        push!(results,last_result)
        if status==:resolved
            delete!(state.pending,c.question)
        else
            state.pending[c.question] = last_result
        end
    end
    push!(state.receipts,event["event_id"])
    settlement=(;event=event["event_id"],before,after=sort!(collect(keys(state.pending))),questions=results)
    isempty(scientific) || (settlement=merge(settlement,(scientific_responses=scientific,)))
    return isempty(recovered) ? settlement : merge(settlement,(;recovered))
end

function freeze_open_repair_ports(rule,fragments)
    return map(eachindex(fragments)) do i
        part=fragments[i]
        numeric=part.family in (:count,:measurement) ? numeric_read_contract(rule.effects[i],part;value_only=true) : nothing
        (;port=i,channel=scope_key(part),operand=program_input(part),expected=part.expected,numeric,
            expected_rows=get(part,:expected_rows,nothing),complete=get(part,:output_complete,true),
            expression=get(part,:expression,nothing),reads=get(part,:reads,String[]))
    end
end

"""A suspended fit can ask for a new joint response even when its old guard abstains."""

"""Identity of a single question frozen against the prefix preceding a command."""
function frozen_query_ref(definition_version, obligation, binding, before_ref, action, context, window, phase)
    material = (;definition_version,obligation,binding,before_ref,action,context,window=string(window),phase)
    return semantic_hash(JSON.parse(JSON.json(material)))
end

# An independent copy of a SHA-256 prefix can finish each definition using
# the exact original bytes, including its bound scope.
function query_hash_prefix(chunks...)
    ctx=SHA.SHA256_CTX()
    for chunk in chunks
        SHA.update!(ctx,sha_input(chunk))
    end
    return ctx
end

function complete_query_hash(prefix, chunks...)
    ctx=copy(prefix)
    for chunk in chunks
        SHA.update!(ctx,sha_input(chunk))
    end
    return bytes2hex(SHA.digest!(ctx))
end

function frozen_port_scope(version,binding,before_ref,action,context,port)
    # These are exactly the sorted canonical fields before "obligation".
    # Preserve JSON lowering for all protocol operands, including custom types.
    common=(;action,before_ref,binding,context,definition_version=version)
    body=canonical_bytes(JSON.parse(JSON.json(common)))
    head=query_hash_prefix(chop(body;tail=1),",\"obligation\":{\"definition\":\"")
    tail=string("\",\"port\":",port,"},\"phase\":-1,\"window\":\"final\"}")
    return (;head,tail)
end

# Internal fixed-port overload. The inserted value is always a SHA-256 hex digest.
frozen_query_ref(scope,definition) = complete_query_hash(scope.head,definition,scope.tail)

claim_field(q::NamedTuple, key) = getproperty(q,key)
claim_field(q::AbstractDict, key) = q[string(key)]
has_claim_field(q::NamedTuple, key) = hasproperty(q,key)
has_claim_field(q::AbstractDict, key) = haskey(q,string(key))

function effect_claim_prediction(q, empty_relation_reads=())
    field(key) = claim_field(q,key)
    record=(;holds=field(:holds),value=field(:value),channel=field(:channel),guard=field(:guard),
        semantics=field(:semantics),context=field(:context),definition_version=field(:definition_version),
        semantic_digest=field(:semantic_digest),qualification=field(:qualification),port=field(:port),
        before_ref=field(:before_ref),window=field(:window),phase=field(:phase),numeric_scope=field(:numeric_scope),
        expression=field(:expression),definition_reads=field(:definition_reads),
        relation_reads=response_field(q,:relation_reads,empty_relation_reads))
    has_claim_field(q,:open_owner) && (record=merge(record,(;open_owner=field(:open_owner))))
    has_claim_field(q,:output_reads) && (record=merge(record,(;output_reads=field(:output_reads),
        output_revalidation=field(:output_revalidation))))
    has_claim_field(q,:output_count_reads) && (record=merge(record,(;output_count_reads=field(:output_count_reads))))
    has_claim_field(q,:qualification_origin) && (record=merge(record,(;qualification_origin=field(:qualification_origin))))
    has_claim_field(q,:parent_predictions) && (record=merge(record,(;parent_predictions=field(:parent_predictions))))
    has_claim_field(q,:joint_prediction) && (record=merge(record,(;joint_prediction=field(:joint_prediction))))
    has_claim_field(q,:residual_omissions) && (record=merge(record,(;residual_omissions=field(:residual_omissions))))
    return record
end

function freeze_effect_values!(values,forecasts;inline_claims=true)
    for group in forecasts
        bodies=comparison_bodies(group.claims)
        for port in unique(q.port for q in bodies if !isnothing(q.numeric_scope))
            q=first(q for q in bodies if q.port==port && !isnothing(q.numeric_scope))
            m,part=group.choice.model.effects[port],group.choice.fragments[port]
            scope=numeric_read_contract(m,part;value_only=!isnothing(m.output_relation))
            if NUMERIC_GUARD_COVER[] && !isnothing(m.numeric) && isnothing(m.output_relation)
                instance=m.family==:count && scope.source.visibility!=m.visibility ? nothing : scope.instance
                guard_covers=frozen_numeric_guard_covers(m.numeric,group.claims,port,instance)
                scope=merge(scope,(;guard_covers))
            end
            values["numeric-scope-"*q.numeric_scope]=scope
        end
        inline_claims || continue
        for q in group.claims
            values["claim-"*q.query_ref]=effect_claim_prediction(q)
        end
    end
    return values
end
