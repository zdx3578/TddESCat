# A disputed scalar result leaves the joint forecast open. A simultaneous
# displacement can still have a unique public before and after. Do not use
# the joint spacing, an inferred destination or a competing scale to resolve
# the identity, and never assign the scalar a label through the mover.
function measured_motion_ports(rule,trial,parts,groups,reader;outside=false)
    output=trial.effects
    sample=trial.sample
    (isnothing(output) || output.before_id!=sample.before_id || output.event_id!=sample.event_id ||
        output.action!=trial.action || sample.action!=rule.action_id || !(1<=rule.action_id<=5) ||
        size(sample.before)!=size(sample.after) || length(parts)<2 || any(isnothing,parts) ||
        !all(m->m.family in (:measurement,:translation) && isnothing(m.output_relation),rule.effects) ||
        !any(p->p.family==:translation,parts)) && return nothing
    meters=[p.binding.face.box for p in parts if p.family==:measurement]
    isempty(meters) && return nothing
    labels=fill(unknown_truth,length(parts))
    after=trial_measurements(sample.after,reader).groups
    for (i,(part,model)) in enumerate(zip(parts,rule.effects))
        part.family==:translation && !model.enclosed && !get(part,:relative,false) &&
            !isnothing(part.expected) && count(p->scope_key(p)==scope_key(part),parts)==1 || continue
        model_binding(model,groups,())==part.basis || continue
        dest=model_binding(model,after,())
        (isnothing(dest) || shape_template(dest)!=shape_template(part.basis)) && continue
        any(box->any(c->box.x<=c[1]<box.x+box.width && box.y<=c[2]<box.y+box.height,part.basis) ||
            any(c->box.x<=c[1]<box.x+box.width && box.y<=c[2]<box.y+box.height,dest),meters) && continue
        partial_receipt_observes(model,part,output,after) || continue
        delta=anchor(dest).-part.value
        reported=filter(e->e.family==:translation && e.before==part.basis,output.effects)
        if isempty(reported)
            delta==(0,0) || continue
        else
            length(reported)==1 && local_query_observation(output,only(reported))==delta || continue
        end
        # Once the meter is settled a formerly deferred trial may reveal
        # an out-of-scope landing. Retain the observed contradiction, never
        # extend the predictive scope by accepting an out-of-scope success.
        delta==part.expected && outside && continue
        labels[i]=delta==part.expected ? proven : disproven
    end
    all(==(unknown_truth),labels) && return nothing
    return JointTrialAssessment(unknown_truth,effect_role.(parts),nothing,labels)
end

# Joint failure does not say which effect failed. Keep a label only when a
# measured channel identifies exactly one output on the frozen binding.
function port_verdicts(parts,assessments)
    length(parts)>1 || return Truth[]
    keys=[isnothing(p) ? nothing : scope_key(p) for p in parts]
    repeated=Set{String}()
    seen=Set{String}()
    for k in keys
        isnothing(k) && continue
        k in seen && push!(repeated,k)
        push!(seen,k)
    end
    return map(keys) do k
        answer=isnothing(k) || k in repeated ? "unknown" : get(assessments,k,"unknown")
        answer=="supported" ? proven : answer=="refuted" ? disproven : unknown_truth
    end
end

# Partition by actual command, including pointer coordinates. Share the
# existing literal evaluation table. Extra cuts observed on a marginal may
# enter the joint pool, where they still have to pass every joint example.
function fit_port_conditions!(pool,rule,rows,chosen,actions,limits,test,guard_keys,previous;
        origins=Dict{String,Vector{NamedTuple}}())
    result=Dict{Tuple{PublicActionKey,Int},NamedTuple}()
    length(rule.effects)>1 && any(x->!isempty(x.ports),chosen) || return result
    groups=Dict{PublicActionKey,Vector{Int}}()
    for (i,key) in pairs(actions)
        push!(get!(Vector{Int},groups,key),i)
    end
    ids=getproperty.(rows,:event_id)
    default=default_effect_port(rule.effects)
    seen=Set(guard_keys.(pool))
    for key in sort!(collect(keys(groups)))
        group=groups[key]
        for slot in eachindex(rule.effects)
            label(i)=get(chosen[i].ports,slot,unknown_truth)
            support=filter(i->label(i)==proven,group)
            broken=filter(i->label(i)==disproven,group)
            unknown=filter(i->label(i)==unknown_truth,group)
            # A single positive is an observation, not a sufficient condition.
            guard=if !isempty(support) && !isempty(broken)
                if contrast_ablation(limits)!==:all && any(i->label(i)!=chosen[i].verdict,group)
                    examples=[(;verdict=label(i),chosen[i].roles) for i in group]
                    discover_contrasts!(rule,rows[group],examples,actions[group],slot,limits) do p,proof
                        atom=slot==default || p.op==:command_count ? p : EffectPortPredicate(slot,p)
                        signature=guard_keys(atom)
                        remember_contrast!(origins,signature,proof,"port")
                        if signature ∉ seen
                            push!(seen,signature)
                            push!(pool,atom)
                        end
                    end
                end
                # Do not depend on an unrelated effect role just because it
                # co-occurred on the same receipts.
                function relevant(atom)
                    atom isa EffectPortPredicate && return atom.port==slot
                    if atom isa Union{RelativeComponentColor,DestinationColor} ||
                            atom isa Union{ContrastGuard,GapGuard} && atom.op!=:command_count
                        return slot==default
                    end
                    return true
                end
                prior=isnothing(previous) ? nothing : get(previous.port_conditions,(key,slot),nothing)
                frontier=isnothing(prior) || isnothing(prior.guard) ? nothing : deepcopy(prior.guard.frontier)
                search=search_guard_branches(ids,support,broken,filter(relevant,pool),test;
                    max_atoms=nothing,max_work=get(limits,:guard_work,nothing),local_scopes=true,
                    frontier,keep_frontier=false,guard_keys,
                    query_scope=(;rule=rule.id,slot,key))
                bind_contrast_origins(search,origins,rows,chosen,actions,group,label,test,guard_keys;
                    consumer=(;kind="port",rule=rule.id,command=key,slot))
            end
            result[(key,slot)]=(;guard,support=ids[support],refuted=ids[broken],unknown=ids[unknown])
        end
    end
    return result
end

pending_port_search(model)=any(s->!isnothing(s.guard) && !isnothing(s.guard.frontier),values(model.port_conditions))

function port_versions(model)
    return [(;key,s.support,s.refuted,s.unknown,definition=isnothing(s.guard) ? nothing :
        (predicate_record.(s.guard.atoms),s.guard.complete,s.guard.feasible,guard_branch_reads(s.guard),
            contrast_revisions(s.guard)))
        for key in sort!(collect(keys(model.port_conditions))) for s in (model.port_conditions[key],)]
end

# This is an experiment on a single role. It cannot unlock a joint control
# proof or turn lack of support into a prediction of the opposite effect.
function port_forecasts(model,selected,action,frame,view)
    studies=hasproperty(model,:port_conditions) ? model.port_conditions : nothing
    (isnothing(studies) || isempty(studies)) && return NamedTuple[]
    parts=selected.fragments
    length(parts)==length(model.rule.effects) || return NamedTuple[]
    key=action_key(action)
    records=NamedTuple[]
    for slot in eachindex(parts)
        study=get(studies,(key,slot),nothing)
        isnothing(study) && continue
        g=study.guard
        usable=!isnothing(g) && g.feasible && g.complete
        truth=if usable && !isnothing(parts[slot])
            effect_condition_truth(g.atoms,parts,frame,guard_input(view.history,action["id"]);transients=view.transients,
                source=get(view,:source,nothing),components=get(view,:components,nothing),
                default=default_effect_port(model.rule.effects))
        else
            unknown_truth
        end
        branches=usable ? [(;atoms=predicate_record.(terms),witnesses=guard_witnesses(g,terms))
            for terms in guard_alternatives(g.atoms)] : NamedTuple[]
        status=isnothing(g) ? "insufficient" : !g.complete ? "pending" : g.feasible ? "fitted" : "conflict"
        scope=(;rule=model.rule.id,command=key,port=slot,study.support,study.refuted,study.unknown,status,branches)
        if usable && !isempty(g.origins)
            scope=merge(scope,(;origins=g.origins))
        end
        push!(records,(;scope...,version=response_digest(scope),applicable=string(truth)))
    end
    return records
end

function rejected_condition(model,result,action,frame,view)
    # Use the same observation-scoped identity as an accepted binding.
    # Command applicability, evidence and port forecasts are evaluated anew.
    version=get(view,:version,active_id)
    basic=(;version=version(model),reads=view.reads(model))
    records=port_forecasts(model,result,action,frame,view)
    isempty(records) && return basic
    reads=copy(basic.reads)
    for p in records
        for o in get(p,:origins,())
            append!(reads,o.reads)
        end
        append!(reads,p.support)
        append!(reads,p.refuted)
        append!(reads,p.unknown)
    end
    return (;basic.version,reads=sort!(unique!(reads)),ports=records)
end
