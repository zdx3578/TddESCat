# Ordered, read-only comparison on verified public action receipts.
# Usage: julia --project=julia/TddESCat tests/julia/audit_contrast_revision.jl LIMIT PUBLIC [...]
module ContrastRevision
include("audit_partial_public_queries.jl")

function definitions(model)
    result=Dict{String,Any}()
    function collect_guard(g)
        isnothing(g) && return
        for group in g.atoms,atom in T.guard_leaves(group)
            p=T.inner_predicate(atom)
            applicable(T.contrast_definition,p) || continue
            d=T.dimension_material(T.contrast_definition(p))
            result[d.name]=d
        end
    end
    collect_guard(model.condition)
    foreach(p->collect_guard(p.guard),values(model.port_conditions))
    return result
end

# Track only earlier rules for the exact command, including click coordinates.
# A new rule born from this receipt cannot have issued its own old forecast.
function question(rule,command)
    return T.semantic_hash((;rule=rule.id,command,effects=[String(e.family) for e in rule.effects]))
end

function conflict_scope(rule,trials,command,reader)
    matched=filter(t->T.action_key(t.action)==command,trials)
    length(matched)>=2 || return nothing
    rows=T.MotionExample[]
    chosen=T.JointTrialAssessment[]
    for trial in matched
        row=T.evaluate_joint_trial(rule,trial;frame_components=reader)
        isnothing(row) && continue
        push!(rows,trial.sample)
        push!(chosen,row)
    end
    length(chosen)>=2 || return nothing
    actions=fill(command,length(chosen))
    groups=NamedTuple[]
    function add!(slot,kind,labels)
        for slice in T.contrast_slices(rows,labels,actions,slot)
            lastindex(rows) in slice || continue
            push!(groups,(;slot,kind,examples=[(;event=rows[i].event_id,label=string(labels[i].verdict)) for i in slice]))
        end
    end
    for slot in eachindex(rule.effects)
        add!(slot,:joint,chosen)
        labels=[(;verdict=get(c.ports,slot,T.unknown_truth),c.roles) for c in chosen]
        any(i->labels[i].verdict!=chosen[i].verdict,eachindex(chosen)) && add!(slot,:port,labels)
    end
    return isempty(groups) ? nothing : groups
end

function visible_input(previous,action,history,meters,reader)
    obs=previous.observation
    frame=last(obs.frames)
    input=collect(Int,T.guard_input(history,action["id"]))
    transient=T.settled_commands(input,1) ? T.receipt_transient_colors(obs.frames) : nothing
    parts=T.trial_measurements(frame,reader)
    return (;before=previous.event["event_id"],frame,action,command=T.action_key(action),history=input,
        transients=transient,meters=collect(values(meters.bindings)),parts.groups,parts.enclosure)
end

# A joint rule can stay the same while a single port acquires a new guard
# or loses a source. Pin both identities before looking at a response.
port_material(model)=T.parse_json(T.JSON.json(T.port_versions(model)))

# "applicable=false" is never counted as a prediction of the opposite effect.
function forecast(model,input;origin=nothing)
    f=T.candidate_evaluation(model,input.frame,input.groups,input.enclosure,input.action,input.history;
        transients=input.transients,meters=input.meters,relative_transfer=true,source=input.before)
    view=(;input.history,input.transients,source=input.before)
    ports=T.port_forecasts(model,f,input.action,input.frame,view)
    g=model.condition
    # A rejected joint placement can still have independently witnessed
    # displacement claims. Only this residual case needs branch expansion.
    claims=if f.reason=="joint_role_placement" && !isnothing(origin) && !isnothing(origin.effects)
        T.frozen_effect_queries(model,f,input.frame,input.history,"contrast_revision",Dict();
            source=input.before,transients=input.transients,origin=origin.effects,
            source_frame=origin.sample.before,action=input.action)
    else
        NamedTuple[]
    end
    all(T.independent_effect_port,claims) || error("Partial displacement lost its independent proof")
    partial=[(;q.channel,q.port,q.query_ref,q.guard,q.value,q.holds) for q in claims]
    eligible=g.complete && g.feasible && f.truth==T.proven
    verdict=(;truth=string(f.truth),f.reason,eligible,partial,
        outputs=[isnothing(part) ? nothing : get(part,:expected,nothing) for part in f.fragments],
        ports=[(;p.port,p.status,p.applicable) for p in ports])
    # Commit to the actual binding as well as its answer. Do not use a
    # later refit to decide whether this particular prediction was right.
    bindings=[isnothing(part) ? nothing : T.scope_key(part) for part in f.fragments]
    detail=(;question=question(model.rule,input.command),input.before,input.command,
        frame=T.frame_key(input.frame),input.history,model=T.active_id(model),
        port_revision=T.semantic_hash(port_material(model)),verdict,bindings)
    return (;packet=merge(detail,(commitment=T.semantic_hash(detail),)),
        claims,choice=(;model=model.rule,fragments=f.fragments))
end

function verify_commitment(f,input)
    packet=f.packet
    packet.before==input.before && packet.command==input.command && packet.frame==T.frame_key(input.frame) &&
        packet.history==input.history && packet.question==question(f.choice.model,input.command) &&
        packet.commitment==T.semantic_hash(Base.structdiff(packet,(;packet.commitment))) ||
        error("Changed contrast commitment")
end

function grade(f,trial,reader)
    p=f.packet
    p.before==trial.sample.before_id && p.command==T.action_key(trial.action) &&
        p.frame==T.frame_key(trial.sample.before) ||
        error("Attempt to score an unexecuted command")
    # A nonbinding input and a measured contradiction have different meanings.
    assessment=T.evaluate_joint_trial(f.choice.model,trial;frame_components=reader)
    measured=if p.verdict.eligible
        m=T.measure_joint(f.choice,trial.sample.after;effects=trial.effects,groups=T.trial_measurements(trial.sample.after,reader).groups)
        T.joint_query_truth(m.assessments)
    end
    status=!p.verdict.eligible ? :abstained : measured==T.proven ? :supported :
        measured==T.disproven ? :refuted : :unread
    labels=isnothing(assessment) ? T.Truth[] : assessment.ports
    local_checks=if isempty(f.claims)
        NamedTuple[]
    else
        queries=[(;f.choice,f.claims,qualification=p.verdict.reason)]
        checks=T.settle_effect_queries!(T.OnlineKnowledge(),queries,trial.sample.after,trial.effects,
            T.trial_measurements(trial.sample.after,reader).groups;learn=false)
        all(r->r.independent && r.joint_status==:unresolved,checks) || error("Partial claim used as a joint proof")
        [(;r.query_ref,r.channel,r.raw_value,r.status,r.joint_status) for r in checks]
    end
    return (;p.question,p.commitment,event=trial.sample.event_id,after=T.frame_key(trial.sample.after),
        binding=isnothing(assessment) ? "unbound" : string(assessment.verdict),status,local_checks,
        observed_ports=string.(labels))
end

function fit_arms(rule,trials,limits,reader)
    fit(options)=T.fit_joint_condition(rule,trials,options;frame_components=reader)
    normal=fit(limits)
    dims=definitions(normal)
    names=sort!(collect(keys(dims)))
    arms=Dict{String,T.ActiveMechanism}("full"=>normal)
    # Omission happens before the search, never by deleting a fitted atom.
    arms["none"]=fit(merge(limits,(contrast_ablation=:all,)))
    for name in names
        ablated=fit(merge(limits,(contrast_ablation=Set([name]),)))
        haskey(definitions(ablated),name) && error("Ablation retained the target dimension")
        arms[name]=ablated
    end
    return (;arms,dims)
end

function frozen_arms(models,input;origin=nothing)
    predictions=Dict(k=>forecast(m,input;origin) for (k,m) in models.arms)
    full=predictions["full"].packet
    all(f->f.packet.question==full.question && f.packet.before==full.before,values(predictions)) ||
        error("Contrast arms refer to different questions")
    return predictions
end

function comparison(predictions)
    full=predictions["full"].packet
    # Query identifiers can vary with model version even when every answer
    # is identical. Compare only the values and actual applicability.
    function answers(v)
        partial=sort!(unique([(q.channel,q.port,q.guard,q.value,q.holds) for q in v.partial]);by=repr)
        return (;v.truth,v.eligible,v.ports,v.outputs,partial)
    end
    return Dict(name=>(;packet=f.packet,answer_changed=answers(f.packet.verdict)!=answers(full.verdict),
        binding_changed=f.packet.bindings!=full.bindings) for (name,f) in predictions if name!="full")
end

# Isolate one mechanism while preserving the actual menu, action counts,
# coordinate budget and training prefix. This is the public ranker, not an
# assertion about a historical dispatch or downstream task arbitration.
function rank_arms(models,obs,input,trials,max_clicks)
    isempty(models.dims) && return (;status=:no_fitted_contrast)
    attempts=Dict{T.PublicActionKey,Int}()
    for trial in trials
        key=T.action_key(trial.action)
        attempts[key]=get(attempts,key,0)+1
    end
    function rank(model)
        knowledge=T.OnlineKnowledge()
        append!(knowledge.trials,trials)
        push!(knowledge.active,model)
        for t in trials
            isnothing(t.effects) || (knowledge.observations[t.sample.event_id]=t.effects)
        end
        ranked=T.ranked_public_actions(knowledge,obs,input.history,attempts,max_clicks;meters=input.meters,
            guard_source=input.before,composing=false).ranked
        actions=[T.action_key(row.action) for row in ranked]
        return (;selected=first(actions),menu=T.semantic_hash(sort(actions)),candidates=length(actions),
            recorded_rank=findfirst(==(input.command),actions))
    end
    full=rank(models.arms["full"])
    removed=Dict{String,Any}()
    for (name,model) in models.arms
        name=="full" && continue
        alternative=rank(model)
        full.menu==alternative.menu || error("Ablation changed the legal menu")
        removed[name]=merge(alternative,(changed=alternative.selected!=full.selected,))
    end
    return (;status=:isolated_public_ranker,full,removed)
end

function print_record(io,row)
    isnothing(io) && return
    println(io,T.canonical_bytes(T.parse_json(T.JSON.json(row))))
    flush(io)
end

function run(public,limit;io=stdout)
    game=pinned_source(public)
    config=TOML.parsefile(joinpath(public,"agent.toml"))
    search,learning=config["search"],config["learning"]
    limits=(;context_radii=Tuple(search["context_radii"]),history_lengths=Tuple(search["history_lengths"]),
        allow_full_frame=search["allow_full_frame_context"],guard_work=get(search,"guard_work_per_receipt",nothing),
        association=get(learning,"association",false),relation_guards=get(learning,"relation_guards",false))
    without=merge(limits,(contrast_ablation=:all,))
    report=Dict{String,Int}()
    bump(k,n=1)=report[k]=get(report,k,0)+n
    rules=Dict{T.PublicActionKey,Vector{T.JointMechanism}}()
    trials=T.PublicTrial[]
    origins=Dict{String,T.PublicTrial}()
    meters=T.MeterContext()
    history=Int[]
    reader=T.trial_component_reader()
    previous=nothing
    input=nothing
    frozen=Dict{String,NamedTuple}()
    plans=Dict{String,NamedTuple}()
    cases=NamedTuple[]
    function prepare(request)
        empty!(frozen)
        input=nothing
        action=request.action
        (isnothing(previous) || action["id"]==0) && return
        key=T.action_key(action)
        request.before==previous.event["event_id"] && action["id"] in previous.observation.available_actions ||
            error("Command is outside the confirmed predecessor")
        haskey(rules,key) || return
        input=visible_input(previous,action,history,meters,reader)
        for rule in rules[key]
            active=get(plans,rule.id,nothing)
            origin=origins[rule.training_event]
            if isnothing(active)
                old=T.fit_joint_condition(rule,trials,without;frame_components=reader)
                predictions=Dict("none"=>forecast(old,input;origin))
                ranking=nothing
                stage="old"
            else
                predictions=frozen_arms(active.models,input;origin)
                ranking=rank_arms(active.models,previous.observation,input,trials,search["max_action_coordinates"])
                stage="later"
            end
            frozen[rule.id]=(;predictions,stage,ranking)
            print_record(io,(;game,stage,rule=rule.id,request.sequence,ranking,
                packets=Dict(k=>v.packet for (k,v) in predictions)))
            bump("frozen_"*stage)
        end
    end
    each_receipt(public,limit;before_action=prepare) do current
        obs=current.observation
        action=obs.action
        key=T.action_key(action)
        bump("receipts")
        if isnothing(previous) || action["id"]==0 || T.receipt_query_boundary(previous.observation,obs).reason!=:continuous ||
                T.trial_domain(previous.observation)!=T.trial_domain(obs)
            T.meter_context!(meters,obs)
            bump("outside_scope",length(frozen))
            empty!(rules); empty!(plans); empty!(origins); empty!(trials)
            T.append_command_history!(history,previous,current)
            previous=current
            return
        end
        bump("actions")
        action["id"]==7 && bump("isolated_actions")
        frame=last(previous.observation.frames)
        output=T.observed_effects(previous,current;meters)
        sample=T.motion_example(previous,current;history)
        trial=T.PublicTrial(sample,action,output)
        push!(trials,trial)
        for rule in get(rules,key,())
            packet=frozen[rule.id]
            predictions=packet.predictions
            foreach(f->verify_commitment(f,input),values(predictions))
            primary=predictions[packet.stage=="old" ? "none" : "full"]
            actual=grade(primary,trial,reader)
            bump(packet.stage*"_"*string(actual.status))
            if primary.packet.verdict.reason=="competing_measurement_successors" &&
                    actual.binding=="unknown_truth" && any(!=("unknown_truth"),actual.observed_ports)
                actual.status==:abstained || error("Partial evidence promoted to a joint prediction")
                print_record(io,(;game,stage="motion_reading",actual))
                bump("meter_partial")
                for label in actual.observed_ports
                    label=="unknown_truth" || bump("motion_"*label)
                end
            end
            if packet.stage=="later"
                study=plans[rule.id]
                fresh=primary.packet.frame ∉ study.seen
                push!(study.seen,primary.packet.frame)
                record=(;fresh,frozen=primary.packet,actual,comparison=comparison(predictions),packet.ranking)
                push!(study.case.later,record)
                print_record(io,(;game,stage="later_receipt",rule=rule.id,record))
                if actual.status==:refuted || fresh && actual.status==:supported
                    delete!(plans,rule.id)
                end
                continue
            end
            actual.binding in ("proven","disproven") || any(!=("unknown_truth"),actual.observed_ports) || continue
            conflicts=conflict_scope(rule,trials,key,reader)
            isnothing(conflicts) && continue
            models=fit_arms(rule,trials,limits,reader)
            revised=frozen_arms(models,input;origin=origins[rule.training_event])
            revised["full"].packet.question==actual.question || error("Revision changed the question")
            proofs=Dict{String,Any}()
            for (name,model) in models.arms
                value=port_material(model)
                digest=revised[name].packet.port_revision
                T.semantic_hash(value)==digest || error("Port revision changed while freezing comparison")
                proofs[digest]=value
            end
            case=(;rule=rule.id,command=key,old=primary.packet,actual,conflicts,definitions=models.dims,
                port_proofs=proofs,
                explanation=revised["full"].packet,comparison=comparison(revised),later=NamedTuple[])
            push!(cases,case)
            bump("conflicts")
            isempty(models.dims) || bump("derived")
            print_record(io,(;game,stage="revision",case))
            plans[rule.id]=(;models,case,seen=Set(T.frame_key(t.sample.before) for t in trials))
        end
        if !isempty(output.effects) && (T.endpoint_effects_observed(output) ||
                all(e->T.local_output_observed(output,e),output.effects))
            rule=T.observed_joint_model(output,frame,sample.after;before_groups=T.trial_measurements(frame,reader).groups)
            if rule.action_id!=6 || !isnothing(rule.click)
                origins[rule.training_event]=trial
                push!(get!(Vector{T.JointMechanism},rules,key),rule)
                bump("born")
            end
        end
        T.append_command_history!(history,previous,current)
        previous=current
    end
    summary=(;game,stage="summary",scope="ordered_public_recomputation",version=2,public,limit,limits,report,cases)
    print_record(io,summary)
    return summary
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    length(ARGS)>=2 || error("Usage: audit_contrast_revision.jl LIMIT PUBLIC [...]")
    for public in ARGS[2:end]
        run(public,parse(Int,ARGS[1]))
    end
end
end
