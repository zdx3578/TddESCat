include("v14_recorded_click_programs.jl")

function recorded_count_revision(public,limit,catalog)
    game,entries=confirmed_prefix(public,limit,catalog)
    knowledge=T.OnlineKnowledge()
    meter=T.MeterContext()
    history=Int[]
    by_template=Dict{Tuple,T.JointMechanism}()
    trials=T.PublicTrial[]
    pending=nothing
    accepted=nothing
    versions=String[]
    proposals=NamedTuple[]
    limits=(;association=false,context_radii=(1,),history_lengths=(1,),allow_full_frame=false,guard_work=1)
    for (a,b) in zip(entries,Iterators.drop(entries,1))
        action=b.observation.action
        action["id"]==0 && continue
        boundary=T.receipt_query_boundary(a.observation,b.observation)
        if boundary.reason!=:continuous
            empty!(by_template);empty!(history);empty!(trials);pending=nothing
            continue
        end
        sample=T.motion_example(a,b;history)
        before,after=T.public_components(sample.before),T.public_components(sample.after)
        output=T.observed_effects(a,b;meters=meter)
        meters=T.trial_meters(output)
        trial=T.PublicTrial(sample,action,output)
        if !isnothing(pending) && pending.rule.action_id==action["id"]
            fitted=pending
            available=filter(m->m.calibrated_at!=sample.event_id,meters)
            branch=T.candidate_evaluation(fitted,sample.before,before,T.enclosure_pairs(before),action,history;
                meters=available,source=sample.before_id)
            qs=T.frozen_effect_queries(fitted,branch,sample.before,history,T.relation_context(a.observation),knowledge.query_feedback;
                source=sample.before_id,transients=sample.previous_transients,components=T.color_components(sample.before),action)
            results=T.settle_effect_queries!(knowledge,[(choice=(model=fitted.rule,fragments=branch.fragments),claims=qs)],
                sample.after,output,after;boundary)
            for (q,res) in zip(qs,results)
                (!res.observable || isnothing(q.holds)) && @assert res.status ∉ (:supported,:refuted)
                if q.holds===true && res.status==:supported
                    @assert fitted.rule.training_event in q.reads && fitted.rule.training_event!=res.event
                    accepted=(;query=q.query_ref,event=res.event,before=q.before_ref,raw=res.raw_value)
                    break
                end
            end
            isnothing(accepted) || break
        end
        if isnothing(pending)
            for candidate in values(by_template)
                worlds=T.revised_count_scopes(candidate,trial,meters,before,after)
                isempty(worlds) && continue
                knowledge.trials=copy(trials)
                knowledge.rules=[candidate]
                knowledge.active=[T.fit_joint_condition(candidate,trials,limits;knowledge)]
                previous=T.archive_trial!(knowledge,trial,limits)
                @assert haskey(previous,candidate.id)
                child=only(filter(m->m.rule.id==first(worlds).id,knowledge.active))
                @assert any(m->m.rule.id==candidate.id,knowledge.active) && child.rule.training_event==sample.event_id
                observed=only(filter(v->v.event==sample.event_id,only(child.rule.effects).readings))
                @assert observed.before==only(first(worlds).effects).readings[1].before &&
                    observed.after==only(first(worlds).effects).readings[1].after
                append!(proposals,[(;change,meters) for change in T.count_scope_changes(previous,[child],sample,action)])
                @assert !isempty(proposals)
                pending=child
                append!(versions,[candidate.id,child.rule.id])
                break
            end
        end
        push!(trials,trial);push!(history,action["id"])
        if !isempty(output.effects)
            learned=T.observed_joint_model(output,sample.before,sample.after;before_groups=before)
            for rule in (learned,T.competing_count_domains(learned,output,sample.before,sample.after;groups=before)...),model in rule.effects
                model.family==:count || continue
                get!(by_template,(rule.action_id,T.count_domain_ref(model.count_domain,model.template)),rule)
            end
        end
    end
    return (;game,receipts=length(entries),versions,accepted,proposals)
end

if abspath(PROGRAM_FILE)==@__FILE__
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    for p in ARGS[2:end]
        println(T.JSON.json(recorded_count_revision(abspath(p),parse(Int,ARGS[1]),catalog)))
        flush(stdout)
    end
end
