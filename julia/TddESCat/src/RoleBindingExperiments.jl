function separate_motion_footprint(frame,shape,delta)
    support=effect_points(shape)
    moved=Set(p .+ delta for p in support)
    color=last(first(shape))
    same_stationary_color(x,y) = (x,y) ∉ support && checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==color
    for (x,y) in moved
        same_stationary_color(x,y) && return false
        for (dx,dy) in FOUR_NEIGHBORS
            p=(x+dx,y+dy)
            p ∉ moved && same_stationary_color(p...) && return false
        end
    end
    return true
end

function fixed_translation(rule)
    length(rule.effects)==1 || return nothing
    model=only(rule.effects)
    return model.family==:translation && !model.enclosed && isnothing(model.output_relation) ? model : nothing
end

function motion_role_source(agenda,producer)
    at=findfirst(i->relation_ref(agenda.samples[i])==producer.rule.training_event,producer.support)
    isnothing(at) && return nothing
    training=agenda.samples[producer.support[at]]
    return training.effects.complete && isempty(training.effects.live_meters) ? training : nothing
end

function click_motion_trigger(rule,training,site,action)
    original=get(something(training.binding,(;)),:click_target,nothing)
    (isnothing(original) || isnothing(site) || isnothing(rule.click)) && return nothing
    original.kind==site.kind==:object && site.point==(action["x"],action["y"]) &&
        original.point==rule.click.point==(training.effects.action["x"],training.effects.action["y"]) &&
        original.component.template==site.component.template==semantic_hash(shape_template(rule.click.support)) &&
        original.component.relative==site.component.relative || return nothing
    return (;site=merge(site,(kind=string(site.kind),)),source_point=original.point)
end

function motion_role_design(agenda,producer_key,obs,groups,action;click_site=nothing)
    producer=agenda.producers[producer_key]
    rule=producer.rule
    id=action["id"]
    id==rule.action_id && id!=0 && id in obs.available_actions || return nothing
    model=fixed_translation(rule)
    isnothing(model) && return nothing
    training=motion_role_source(agenda,producer)
    isnothing(training) && return nothing
    trigger=id==6 ? click_motion_trigger(rule,training,click_site,action) : nothing
    id==6 && isnothing(trigger) && return nothing
    template=shape_template(model.template)
    shapes=sort!([s for s in groups if length(s)==length(template) && shape_template(s)==template];by=anchor)
    length(shapes)>=2 || return nothing
    anchors=anchor.(shapes)
    delta=Tuple(model.values)
    frame=last(obs.frames)
    cases=map(shapes) do shape
        origin=anchor(shape)
        destination=origin .+ delta
        colors=destination_colors(frame,[(basis=shape,expected=delta)])
        forecast=isnothing(colors) || !separate_motion_footprint(frame,shape,delta) ? "unread" :
            colors==rule.entry_colors ? "predicted" : "outside_entry_scope"
        return (;origin,destination,forecast)
    end
    separation=count(c->c.forecast=="predicted",cases)-1
    separation>0 || return nothing
    context=relation_context(obs)
    cell=public_history_cell(agenda,context,agenda.previous)
    history=(;cell.definition,cell.scope.width,cell.scope.receipts,cell.value)
    premise=(;game=obs.game_id,level=obs.levels_completed,context,history,action,producer=producer_key,
        version=rule.id,training=relation_ref(training),training_before=training.effects.before_id,template,
        delta,entry_colors=rule.entry_colors,anchors,cases)
    isnothing(trigger) || (premise=merge(premise,(;trigger)))
    return (;scope=semantic_hash(premise),premise,separation,reads=unique([relation_refs(training);cell.reads]))
end

motion_role_trials(producer,scope) = get(producer.competition_trials,(:motion_role_binding,scope),())

function motion_role_state(trials,initial)
    isempty(trials) && return (;status=:unobserved,possible=initial,distinct_groups=false)
    possible=reduce(intersect,[row.possible for row in trials])
    if isempty(possible) && any(row->!isempty(row.possible),trials)
        return (;status=:conflicted,possible=sort!(unique([p for r in trials for p in r.possible])),distinct_groups=false)
    end
    status=isempty(possible) ? :refuted : length(possible)==1 && all(r->r.status==:distinguished,trials) ?
        :distinguished : :ambiguous
    return (;status,possible,distinct_groups=status==:distinguished && !allequal(row.group for row in trials))
end

function motion_role_validation(agenda,trials,state)
    state.status==:distinguished || return nothing
    groups=Set{String}()
    reads=String[]
    for row in trials
        row.status==:distinguished && row.group ∉ groups || continue
        push!(groups,row.group)
        push!(reads,relation_ref(agenda.samples[row.index]))
        length(reads)==2 && break
    end
    return (;origin=only(state.possible),reads)
end

function role_control_target(probe)
    origin=probe.validation.origin
    motion=only(c for c in probe.premise.cases if c.origin==origin && c.forecast=="predicted")
    expected=sort!(push!(setdiff(probe.premise.anchors,[origin]),motion.destination))
    return (;binding=probe.scope,origin,expected)
end

function motion_role_control(index,obs,probe)
    definition=(owner=:relation,context=control_use_context(obs),action=probe.premise.action,
        target=role_control_target(probe),ports=())
    use=proposed_control_use(index,definition,[probe.premise.training;probe.validation.reads])
    haskey(index.owners,use.scope) && isnothing(use.grant) && return nothing
    return use
end

function motion_click_actions(agenda,sites)
    offsets=Dict{String,Vector{Pixel}}()
    for producer in values(agenda.producers)
        rule=producer.rule
        rule.action_id==6 && !isnothing(rule.click) && !isnothing(fixed_translation(rule)) || continue
        source=motion_role_source(agenda,producer)
        isnothing(source) && continue
        target=get(something(source.binding,(;)),:click_target,nothing)
        !isnothing(target) && target.kind==:object || continue
        push!(get!(Vector{Pixel},offsets,target.component.template),target.component.relative)
    end
    isempty(offsets) && return Dict{String,Int}[]
    points=Set{Pixel}()
    for (i,support) in pairs(sites.regions.groups)
        sites.kinds[i]==:object || continue
        key=semantic_hash(shape_template(support))
        origin=anchor(support)
        for offset in get(offsets,key,())
            point=origin .+ offset
            all(coord,point) && push!(points,point)
        end
    end
    return click_action.(sort!(collect(points)))
end

function role_binding_offers(agenda,obs,decision;control_index=nothing,click_sites=nothing)
    offers=NamedTuple[]
    actions=[item.action for item in decision.ranked]
    isnothing(click_sites) || append!(actions,motion_click_actions(agenda,click_sites))
    for action in unique!(action_key,actions)
        id=action["id"]
        id==0 && continue
        site=nothing
        if id==6
            isnothing(click_sites) && continue
            point=(action["x"],action["y"])
            click_binding_class(click_sites,point)==:object || continue
            site=click_binding_site(click_sites,point)
            support=click_sites.regions.groups[click_sites.regions.owner[point[2]+1,point[1]+1]]
            profile=click_profile(support,point)
        else
            profile=primitive_profile(id)
        end
        compared=Set{Tuple}()
        for key in get(agenda.by_action,profile,())
            design=motion_role_design(agenda,key,obs,decision.groups,action;click_site=site)
            isnothing(design) && continue
            premise=design.premise
            # Multiple producers can explain the same public comparison.
            identity=(Tuple(premise.template),premise.delta,Tuple(premise.entry_colors))
            identity in compared && continue
            push!(compared,identity)
            trials=motion_role_trials(agenda.producers[key],design.scope)
            possible=[c.origin for c in design.premise.cases if c.forecast!="outside_entry_scope"]
            state=motion_role_state(trials,possible)
            validation=motion_role_validation(agenda,trials,state)
            state.status==:unobserved || !isnothing(validation) || continue
            probe=(;design...,validation)
            reads=isnothing(validation) ? design.reads : union(design.reads,validation.reads)
            control_use=nothing
            separation=design.separation
            if state.distinct_groups
                isnothing(control_index) && continue
                control_use=motion_role_control(control_index,obs,probe)
                isnothing(control_use) && continue
                intent=isnothing(control_use.grant) ? :validate_role_control : :apply_role_control
                separation=0
            else
                intent=isnothing(validation) ? :distinguish_role_bindings : :revalidate_role_binding
            end
            offer=(;action,intent,tests=NamedTuple[],reads,obligation=(;design.scope,
                producer=key,training=design.premise.training),role_binding_probe=probe,separation)
            push!(offers,isnothing(control_use) ? offer : merge(offer,(;control_use)))
        end
    end
    return offers
end

function role_binding_observation(probe,boundary,groups)
    window=query_window(boundary,:final,-1;global_extent=true)
    premise=probe.premise
    open=[c.origin for c in premise.cases if c.forecast=="unread"]
    prior=[c.origin for c in premise.cases if c.forecast!="outside_entry_scope"]
    if !window.readable
        return (;window,anchors=nothing,status=:unread,compatible=Pixel[],refuted=Pixel[],possible=prior)
    end
    anchors=sort!([anchor(s) for s in groups if length(s)==length(premise.template) && shape_template(s)==premise.template])
    removed=setdiff(premise.anchors,anchors)
    added=setdiff(anchors,premise.anchors)
    compatible,refuted=Pixel[],Pixel[]
    for c in premise.cases
        c.forecast=="predicted" || continue
        if removed==[c.origin] && added==[c.destination]
            push!(compatible,c.origin)
        else
            push!(refuted,c.origin)
        end
    end
    possible=sort!([compatible;open])
    status=isempty(possible) ? :refuted : length(compatible)==1 && isempty(open) ? :distinguished : :ambiguous
    return (;window,anchors,status,compatible,refuted,possible)
end

function settle_role_binding_probes!(agenda,contracts,before,after,index;groups,after_groups,boundary,changes,click_site=nothing)
    results=Dict{String,NamedTuple}()
    for contract in contracts
        hasproperty(contract,:role_binding_probe) || continue
        probe=contract.role_binding_probe
        premise=probe.premise
        contract.before_ref==before.event["event_id"]==after.event["before_ref"] &&
            contract.action==premise.action==after.observation.action || error("Role experiment changed its public command")
        design=motion_role_design(agenda,premise.producer,before.observation,groups,premise.action;click_site)
        !isnothing(design) && merge(design,(validation=probe.validation,))==probe ||
            error("Role experiment changed its original candidate scope")
        producer=agenda.producers[premise.producer]
        trials=motion_role_trials(producer,probe.scope)
        possible=[c.origin for c in premise.cases if c.forecast!="outside_entry_scope"]
        previous=motion_role_state(trials,possible)
        motion_role_validation(agenda,trials,previous)==probe.validation ||
            error("Role experiment did not read the original binding evidence")
        measured=role_binding_observation(probe,boundary,after_groups)
        ref=after.event["event_id"]
        group=relation_trial_origin(agenda,index)
        known_match=previous.distinct_groups && measured.status==:distinguished && measured.possible==previous.possible
        if measured.status!=:unread && !known_match && !any(r->r.group==group && r.status==measured.status &&
                r.possible==measured.possible,trials)
            trials=get!(Vector{NamedTuple},producer.competition_trials,(:motion_role_binding,probe.scope))
            push!(trials,(;index,group,measured.status,measured.possible))
        end
        current=motion_role_state(trials,possible)
        answer=(;event=ref,scope=probe.scope,group,measured...,previous,current)
        if previous!=current
            record_learning_change!(changes,ref,"motion_role_binding",probe.scope,probe.scope,previous,current,answer)
        end
        results[contract.question]=answer
    end
    return results
end

function role_control_result(target,answer)
    answer.scope==target.binding || error("Role control lost its original comparison")
    status=!answer.window.readable ? :unread : answer.anchors==target.expected ? :supported : :refuted
    return (;status,answer.window,answer.anchors)
end

function settle_shared_role_control!(index,contracts,answers;changes)
    withdrawals=NamedTuple[]
    for contract in contracts
        control=get(contract,:role_control,nothing)
        (isnothing(control) || control.mode!=:adopt || hasproperty(contract,:control_use)) && continue
        answer=answers[contract.question]
        answer.window.readable && contract.role_binding_probe.validation.origin ∉ answer.compatible || continue
        grant=active_control_grant(index,control.scope)
        !isnothing(grant) && grant.id==control.grant || error("Shared role observation changed its original qualification")
        evidence=(;answer.event,control.scope,contract.question,answer)
        withdrawal=withdraw_control_use!(index,control.scope,contract.question,grant,evidence;changes)
        push!(withdrawals,(;control.scope,contract.question,withdrawal))
    end
    return withdrawals
end

function role_binding_service(probe,answer)
    answer.status==:unread && return (:pending,:role_binding_unread)
    answer.current.status==:conflicted && return (:resolved,:role_binding_conflicted)
    answer.status==:refuted && return (:resolved,:role_motion_refuted)
    answer.status==:ambiguous && return (:pending,:role_binding_ambiguous)
    isnothing(probe.validation) && return (:resolved,:role_binding_distinguished)
    return answer.current.distinct_groups ? (:resolved,:role_binding_confirmed) :
        (:pending,:awaiting_distinct_role_confirmation)
end
