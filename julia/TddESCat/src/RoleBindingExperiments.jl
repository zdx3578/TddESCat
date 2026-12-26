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

function fixed_translations(rule)
    return !isempty(rule.effects) && all(rule.effects) do model
        model.family==:translation && !model.enclosed && isnothing(model.output_relation)
    end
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

function motion_role_design(agenda,producer_key,obs,groups,action;click_site=nothing,obligations=nothing,recursive=false)
    producer=agenda.producers[producer_key]
    rule=producer.rule
    id=action["id"]
    id==rule.action_id && id!=0 && id in obs.available_actions || return nothing
    fixed_translations(rule) || return nothing
    training=motion_role_source(agenda,producer)
    isnothing(training) && return nothing
    trigger=id==6 ? click_motion_trigger(rule,training,click_site,action) : nothing
    id==6 && isnothing(trigger) && return nothing
    frame=last(obs.frames)
    bindings=!isnothing(obligations) && length(rule.effects)>1 ? Tuple[] : nothing
    geometry=if length(rule.effects)>1
        length(rule.spacing)==length(rule.anchors)==length(rule.effects) || return nothing
        result=joint_role_cases(rule,frame,groups;bindings)
        separation=length(Set(semantic_hash(c.changes) for c in result.cases if c.forecast=="predicted"))-1
        result
    else
        model=only(rule.effects)
        template=shape_template(model.template)
        shapes=sort!([s for s in groups if length(s)==length(template) && shape_template(s)==template];by=anchor)
        length(shapes)>=2 || return nothing
        anchors=anchor.(shapes)
        delta=Tuple(model.values)
        cases=map(shapes) do shape
            origin=anchor(shape)
            destination=origin .+ delta
            colors=destination_colors(frame,[(basis=shape,expected=delta)])
            forecast=isnothing(colors) || !separate_motion_footprint(frame,shape,delta) ? "unread" :
                colors==rule.entry_colors ? "predicted" : "outside_entry_scope"
            return (;origin,destination,forecast)
        end
        separation=count(c->c.forecast=="predicted",cases)-1
        (;template,delta,anchors,cases)
    end
    separation>0 || !isnothing(obligations) || recursive || return nothing
    context=relation_context(obs)
    cell=public_history_cell(agenda,context,agenda.previous)
    history=(;cell.definition,cell.scope.width,cell.scope.receipts,cell.value)
    source=(;game=obs.game_id,level=obs.levels_completed,context,history,action,producer=producer_key,
        version=rule.id,training=relation_ref(training),training_before=training.effects.before_id)
    premise=hasproperty(geometry,:joint) ? (;source...,entry_colors=rule.entry_colors,geometry...) :
        (;source...,geometry.template,geometry.delta,entry_colors=rule.entry_colors,geometry.anchors,geometry.cases)
    isnothing(trigger) || (premise=merge(premise,(;trigger)))
    reads=unique([relation_refs(training);cell.reads])
    if separation<=0
        if !isnothing(obligations)
            witness=role_probe_obligation(geometry,bindings)
            isnothing(witness) || push!(obligations,(;kind=:role_exchange,premise,reads,witness))
        end
        recursive && any(c->c.forecast=="unread",geometry.cases) || return nothing
    end
    return (;scope=semantic_hash(premise),premise,separation=max(separation,0),reads)
end

motion_role_trials(producer,scope) = get(producer.competition_trials,(:motion_role_binding,scope),())

# A refined reader gets its own positive evidence. Original ambiguous
# observations still constrain its answer but can never confirm it.
function motion_role_evidence(trials)
    start=findfirst(r->get(r,:residual_version,1)==2,trials)
    isnothing(start) && return trials
    parents=Set(t.group for t in trials[1:start-1])
    return [t for t in trials[start:end] if t.group ∉ parents]
end

function frozen_role_state(trials,initial)
    isempty(trials) && return (;status=:unobserved,possible=initial,distinct_groups=false)
    possible=reduce(intersect,[row.possible for row in trials])
    if isempty(possible) && any(row->!isempty(row.possible),trials)
        return (;status=:conflicted,possible=sort!(unique([p for r in trials for p in r.possible])),distinct_groups=false)
    end
    evidence=motion_role_evidence(trials)
    status=isempty(possible) ? :refuted : length(possible)==1 && !isempty(evidence) && all(r->r.status==:distinguished,evidence) ?
        :distinguished : :ambiguous
    return (;status,possible,distinct_groups=status==:distinguished && length(evidence)>=2 &&
        length(Set(row.group for row in evidence if !isnothing(row.group)))>=2)
end

# Preserve the parents as constraints. The worker returns references into
# the original trial vector, never validation rights for a shared label.
function motion_role_review(trials,initial)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker) || isempty(trials)
        return (;state=frozen_role_state(trials,initial),witnesses=nothing)
    end
    labels,origins=agenda_labels(p for t in trials for p in t.possible)
    groups=Dict{Any,Int}()
    input=IOBuffer()
    println(input,"47 ",length(trials))
    println(input,"1 ",sum(t->length(t.possible),trials))
    for t in trials
        group=isnothing(t.group) ? 0 : get!(groups,t.group,length(groups)+1)
        print(input,Int(get(t,:residual_version,1)==2),' ',Int(t.status==:distinguished),
            ' ',group,' ',length(t.possible),' ')
    end
    println(input)
    for t in trials, p in t.possible
        print(input,labels[p],' ')
    end
    println(input)
    raw=NativeActionCategory.exchange(worker,input,"role_review")
    statuses=(:refuted,:conflicted,:ambiguous,:distinguished)
    length(raw)>=4 && 1<=raw[1]<=length(statuses) && raw[2] in (0,1) ||
        error("Invalid role status")
    status=statuses[raw[1]]
    witnesses=filter(!iszero,raw[3:4])
    all(i->1<=i<=length(trials),witnesses) && issorted(witnesses) && allunique(witnesses) &&
        (isempty(witnesses) || status==:distinguished) && (raw[2]==1)==(length(witnesses)==2) ||
        error("Invalid role witnesses")
    possible=origins[raw[5:end]]
    allunique(possible) && (isempty(possible)==(status==:refuted)) &&
        (status!=:distinguished || length(possible)==1) || error("Invalid remaining origins")
    return (;state=(;status,possible,distinct_groups=raw[2]==1),witnesses)
end

motion_role_state(trials,initial)=motion_role_review(trials,initial).state

function motion_role_validation(agenda,trials,state,witnesses=nothing)
    state.status==:distinguished || return nothing
    groups=Set{String}()
    reads=String[]
    evidence=isnothing(witnesses) ? motion_role_evidence(trials) : [trials[i] for i in witnesses]
    for row in evidence
        row.status==:distinguished && !isnothing(row.group) && row.group ∉ groups || continue
        push!(groups,row.group)
        push!(reads,relation_ref(agenda.samples[row.index]))
        length(reads)==2 && break
    end
    isnothing(witnesses) || length(reads)==length(witnesses) || error("Repeated role validation group")
    return isempty(reads) ? nothing : (;origin=only(state.possible),reads)
end

# A component census can miss a translated shape that touches another
# component. Ask which original support loses its colour, under the same
# single-translation hypothesis. Never project an out-of-frame target.
function residual_role_probe(agenda,design,trials,state,frame)
    m=design.premise
    first_child=findfirst(t->hasproperty(t,:residual),trials)
    if !isnothing(first_child)
        state.status==:distinguished && first_child>1 || return nothing
        parents=trials[1:first_child-1]
        initial=[c.origin for c in m.cases if c.forecast!="outside_entry_scope"]
        child=residual_role_probe(agenda,design,parents,motion_role_state(parents,initial),frame)
        isnothing(child) && return nothing
        for row in trials[first_child:end]
            get(row,:residual_version,1)==2 && row.residual==child.definition &&
                relation_ref(agenda.samples[row.index]) ∉ agenda.transitions.dependencies.invalid || return nothing
        end
        return child
    end
    state.status==:ambiguous && length(state.possible)>1 || return nothing
    origins=sort(state.possible)
    parents=[relation_ref(agenda.samples[t.index]) for t in trials]
    reads=union(design.reads,parents)
    isdisjoint(reads,agenda.transitions.dependencies.invalid) || return nothing
    if hasproperty(m,:joint)
        reader=joint_vacancy_reader(m,origins,frame)
        isnothing(reader) && return nothing
        material=(;version=2,parent=design.scope,parents,origins,reader...)
        return (;definition=semantic_hash(material),material)
    end
    colors=unique(last.(m.template))
    length(colors)==1 || return nothing
    color=Int(only(colors))
    locations=Pixel[]
    for origin in origins
        old=Set((x,y) .+ origin for (x,y,_) in m.template)
        moved=Set(p .+ m.delta for p in old)
        all(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),moved) || return nothing
        palette=sort!(unique([frame[y+1,x+1] for (x,y) in setdiff(moved,old)]))
        palette==m.entry_colors || return nothing
        vacated=setdiff(old,moved)
        isempty(vacated) && return nothing
        push!(locations,minimum(vacated))
    end
    # Predictions are on visible colour loss, not object identity. The
    # full vector is checked even when fewer columns can separate the cases.
    answers=[[i==j for j in eachindex(origins)] for i in eachindex(origins)]
    pairs=[(i,j) for i in eachindex(origins) for j in i+1:length(origins)]
    cover=minimal_distinction_cover([Int[i,j] for (i,j) in pairs];sources=pairs)
    cover.status==:covered || return nothing
    material=(;version=2,parent=design.scope,parents,origins,locations,color,answers,
        cover=merge(cover,(;status=string(cover.status))))
    return (;definition=semantic_hash(material),material)
end

# A local comparison is a public experiment, never an interpretation grant.
# Count answer classes over the whole binding, with a stationary alternative
# when the remaining question is whether any displacement is visible at all.
function role_readout(premise,scope,origins,parents,used,frame)
    blocked(reason)=(;reason,reader=nothing)
    isempty(origins) && return blocked(:no_viable_binding)
    sites=Dict{Pixel,Vector{Int}}()
    for (i,origin) in pairs(origins)
        departing=Set{Pixel}()
        arriving=Dict{Pixel,Int}()
        if hasproperty(premise,:joint)
            joint=premise.joint
            ports=[(p.offset,p.delta,joint.cohorts[p.cohort].template) for p in joint.ports]
        else
            ports=[((0,0),premise.delta,premise.template)]
        end
        for (offset,delta,template) in ports, (x,y,c) in template
            old=origin .+ offset .+ (x,y)
            next=old .+ delta
            checkbounds(Bool,frame,next[2]+1,next[1]+1) || return blocked(:outside_frame)
            (old in departing || haskey(arriving,next) || frame[old[2]+1,old[1]+1]!=c) &&
                return blocked(:incompatible_binding)
            push!(departing,old)
            arriving[next]=Int(c)
        end
        incoming=setdiff(keys(arriving),departing)
        sort!(unique([frame[y+1,x+1] for (x,y) in incoming]))==premise.entry_colors ||
            return blocked(:unverified_entry)
        for p in union(departing,keys(arriving))
            get(arriving,p,nothing)==frame[p[2]+1,p[1]+1] && continue
            push!(get!(Vector{Int},sites,p),i)
        end
    end
    n=length(origins)
    options=[p for p in keys(sites) if p ∉ used]
    isempty(options) && return blocked(isempty(sites) ? :same_visible_support : :readouts_exhausted)
    point,stationary,residual=role_readout_selection(sites,n,options)
    population=n+stationary
    changed=BitSet(sites[point])
    answers=[[i in changed] for i in eachindex(origins)]
    material=(;version=3,parent=scope,parents,origins,locations=[point],
        colors=[Int(frame[point[2]+1,point[1]+1])],answers,stationary,
        alternatives=length(options),population,worst=residual,guaranteed=population-residual,
        unresolved_pairs=binomial(length(changed),2)+binomial(population-length(changed),2))
    return (;reason=:proposed,reader=(;definition=semantic_hash(material),material))
end

function role_readout_selection(sites,n,options)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        stationary=!any(p->length(sites[p])<n,options)
        worst(p)=max(length(sites[p]),n+stationary-length(sites[p]))
        point=argmin(p->(worst(p),p),options)
        return (point,stationary,worst(point))
    end
    input=IOBuffer()
    println(input,"47 ",length(options))
    println(input,"2 ",n)
    for (x,y) in options
        print(input,x,' ',y,' ',length(sites[(x,y)]),' ')
    end
    println(input)
    raw=NativeActionCategory.exchange(worker,input,"role_review")
    length(raw)==3 && 1<=raw[1]<=length(options) && raw[2] in (0,1) &&
        1<=raw[3]<=n || error("Invalid role readout")
    return (options[raw[1]],Bool(raw[2]),raw[3])
end

local_role_reader(probe)=hasproperty(probe,:residual) && probe.residual.material.version==3

function role_refinement(agenda,design,trials,state,frame;recursive=false,obligations=nothing)
    prior=any(t->get(t,:residual_version,0)==3,trials)
    if design.separation>0 && !prior
        ordinary=residual_role_probe(agenda,design,trials,state,frame)
        (!isnothing(ordinary) || state.status!=:ambiguous) && return ordinary
    end
    recursive && state.status in (:unobserved,:ambiguous) || return nothing
    parents=[relation_ref(agenda.samples[t.index]) for t in trials]
    used=unique(Pixel[t.point for t in trials if hasproperty(t,:point)])
    reads=union(design.reads,parents)
    isdisjoint(reads,agenda.transitions.dependencies.invalid) || return nothing
    origins=sort!(unique(state.possible))
    result=role_readout(design.premise,design.scope,origins,parents,used,frame)
    if !isnothing(obligations)
        witness=(;origins,parents,used,result.reason,reader=isnothing(result.reader) ? nothing : result.reader.definition,
                 reopen=isnothing(result.reader) ? :new_visible_binding_or_history : nothing)
        push!(obligations,(;kind=:role_readout,design.scope,design.premise,reads,witness))
    end
    return result.reader
end

# A preparation may change what is visible. It cannot settle the pending read.
function route_role_readouts!(obligations,arb)
    scopes=String[]
    for (i,r) in pairs(obligations)
        get(r,:kind,nothing)==:role_readout || continue
        push!(scopes,r.scope)
        ready=!isnothing(r.witness.reader)
        consumers=sort!([p.question for p in arb.candidates if
            ready ? get(get(p,:role_binding_probe,(;)),:scope,nothing)==r.scope :
            p.action==r.premise.action && p.reason in ("test_context_suffix","test_conditional_history",
                "test_context_transfer","test_history_response")])
        ready && length(consumers)!=1 && error("A proposed role readout lost its ordinary consumer")
        served=filter(q->q in arb.served,consumers)
        stage=ready ? (isempty(served) ? :offered : :scheduled) :
            isempty(consumers) ? :blocked : isempty(served) ? :preparation_offered : :preparation_scheduled
        obligations[i]=merge(r,(service=(;stage,consumers,served),))
    end
    return scopes
end

function role_control_target(probe)
    premise=probe.premise
    origin=probe.validation.origin
    motion=only(c for c in premise.cases if c.origin==origin && c.forecast=="predicted")
    expected=if hasproperty(premise,:joint)
        [projected_census(c.anchors,change) for (c,change) in zip(premise.joint.cohorts,motion.changes)]
    else
        sort!(push!(setdiff(premise.anchors,[origin]),motion.destination))
    end
    target=(;binding=probe.scope,origin,expected)
    read=get(get(probe,:action_object,(;)),:read,nothing)
    isnothing(read) || (target=merge(target,(interpretation=(;read.unit,read.version),)))
    hasproperty(probe,:residual) || return target
    child=probe.residual
    actual=child.material.answers[only(findall(==(origin),child.material.origins))]
    return (;target...,residual=(;child.definition,actual))
end

function motion_role_control(index,obs,probe)
    definition=(owner=:relation,context=control_use_context(obs),action=probe.premise.action,
        target=role_control_target(probe),ports=())
    training=[probe.premise.training;probe.validation.reads]
    hasproperty(probe,:residual) && union!(training,probe.reads)
    use=proposed_control_use(index,definition,training)
    haskey(index.owners,use.scope) && isnothing(use.grant) && return nothing
    return use
end

function motion_click_actions(agenda,sites,joint_roles)
    offsets=Dict{String,Vector{Pixel}}()
    for producer in values(agenda.producers)
        rule=producer.rule
        rule.action_id==6 && !isnothing(rule.click) && fixed_translations(rule) &&
            (joint_roles || length(rule.effects)==1) || continue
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

function role_binding_offers(agenda,obs,decision;control_index=nothing,click_sites=nothing,joint_roles=false,
                             interpretation_index=nothing,before_ref=nothing)
    offers=NamedTuple[]
    recursive=get(decision,:role_binding_version,0)>=4
    obligations=get(decision,:discovery_obligations,nothing)
    actions=[item.action for item in decision.ranked]
    isnothing(click_sites) || append!(actions,motion_click_actions(agenda,click_sites,joint_roles))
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
            joint_roles || length(agenda.producers[key].rule.effects)==1 || continue
            design=motion_role_design(agenda,key,obs,decision.groups,action;click_site=site,
                obligations,recursive)
            isnothing(design) && continue
            premise=design.premise
            # Multiple producers can explain the same public comparison.
            identity=if hasproperty(premise,:joint)
                joint=premise.joint
                (Tuple((Tuple(joint.cohorts[p.cohort].template),p.offset,p.delta) for p in joint.ports),
                    Tuple(premise.entry_colors))
            else
                (Tuple(premise.template),premise.delta,Tuple(premise.entry_colors))
            end
            identity in compared && continue
            trials=motion_role_trials(agenda.producers[key],design.scope)
            possible=[c.origin for c in design.premise.cases if c.forecast!="outside_entry_scope"]
            review=motion_role_review(trials,possible)
            state=review.state
            validation=motion_role_validation(agenda,trials,state,review.witnesses)
            residual=role_refinement(agenda,design,trials,state,last(obs.frames);recursive,obligations)
            design.separation<=0 && isnothing(residual) && continue
            isnothing(residual) && any(t->hasproperty(t,:residual),trials) && continue
            state.status==:unobserved || !isnothing(validation) || !isnothing(residual) ||
                (recursive && state.status==:distinguished && !state.distinct_groups) || continue
            probe=(;design...,validation)
            if !isnothing(residual)
                probe=merge(probe,(;residual,reads=union(probe.reads,residual.material.parents)))
            end
            if !local_role_reader(probe) && !isnothing(interpretation_index) && hasproperty(premise,:joint)
                isnothing(before_ref) && error("A joint role question needs its actual public prefix")
                probe=merge(probe,(action_object=action_object_role_obligation(interpretation_index,probe,before_ref),))
            end
            reads=isnothing(validation) ? probe.reads : union(probe.reads,validation.reads)
            control_use=nothing
            separation=isnothing(residual) ? design.separation : local_role_reader(probe) ?
                residual.material.guaranteed : length(residual.material.origins)-1
            proof=get(probe,:action_object,nothing)
            if state.distinct_groups && (isnothing(proof) || !isnothing(proof.read))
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
            push!(compared,identity)
            push!(offers,isnothing(control_use) ? offer : merge(offer,(;control_use)))
        end
    end
    return offers
end

function role_binding_observation(probe,boundary,groups;frame=nothing)
    window=query_window(boundary,:final,-1;global_extent=true)
    premise=probe.premise
    open=[c.origin for c in premise.cases if c.forecast=="unread"]
    prior=[c.origin for c in premise.cases if c.forecast!="outside_entry_scope"]
    if !window.readable
        return (;window,anchors=nothing,status=:unread,compatible=Pixel[],refuted=Pixel[],possible=prior)
    end
    current_anchors(template)=sort!([anchor(s) for s in groups if length(s)==length(template) && shape_template(s)==template])
    joint=get(premise,:joint,nothing)
    if isnothing(joint)
        anchors=current_anchors(premise.template)
        observed=census_change(premise.anchors,anchors)
    else
        anchors=[current_anchors(c.template) for c in joint.cohorts]
        observed=[census_change(c.anchors,after) for (c,after) in zip(joint.cohorts,anchors)]
    end
    compatible,refuted=Pixel[],Pixel[]
    obligation=get(probe,:action_object,nothing)
    if !isnothing(obligation)
        distinction=obligation.distinction
        distinction==action_object_role_distinction(premise) && distinction.cover.status==:covered ||
            error("Joint role distinction changed its frozen requirements")
    end
    for c in premise.cases
        c.forecast=="predicted" || continue
        expected=isnothing(joint) ? (removed=[c.origin],added=[c.destination]) : c.changes
        # The separating columns can refute a case. Agreement still has to
        # include all other outputs, including changes not predicted by any case.
        if !isnothing(obligation) && any(j->observed[j]!=expected[j],distinction.cover.selected)
            push!(refuted,c.origin)
            continue
        end
        if observed==expected
            push!(compatible,c.origin)
        else
            push!(refuted,c.origin)
        end
    end
    observation=(;)
    if hasproperty(probe,:residual)
        extra=probe.residual
        m=extra.material
        actual=[frame[y+1,x+1]!=(hasproperty(m,:color) ? m.color : m.colors[k]) for (k,(x,y)) in enumerate(m.locations)]
        survivors=[origin for (origin,answer) in zip(m.origins,m.answers) if answer==actual]
        # An unread landing remains open. The read can refute a prediction
        # of visible motion, but cannot establish which object caused it.
        if m.version==3 && m.stationary && isempty(survivors)
            survivors=m.origins
        end
        append!(refuted,setdiff(m.origins,survivors))
        sort!(unique!(refuted))
        intersect!(compatible,survivors)
        intersect!(open,survivors)
        observation=(;residual=(;extra.definition,actual))
    end
    possible=sort!([compatible;open])
    status=isempty(possible) ? :refuted : length(compatible)==1 && isempty(open) && !local_role_reader(probe) ? :distinguished : :ambiguous
    return (;window,anchors,status,compatible,refuted,possible,observation...)
end

function settle_role_binding_probes!(agenda,contracts,before,after,index;groups,after_groups,boundary,changes,click_site=nothing)
    results=Dict{String,NamedTuple}()
    for contract in contracts
        hasproperty(contract,:role_binding_probe) || continue
        probe=contract.role_binding_probe
        premise=probe.premise
        contract.before_ref==before.event["event_id"]==after.event["before_ref"] &&
            contract.action==premise.action==after.observation.action || error("Role experiment changed its public command")
        recursive=local_role_reader(probe)
        design=motion_role_design(agenda,premise.producer,before.observation,groups,premise.action;click_site,recursive)
        !isnothing(design) && (probe.scope,probe.premise,probe.separation)==(design.scope,design.premise,design.separation) ||
            error("Role experiment changed its original candidate scope")
        producer=agenda.producers[premise.producer]
        trials=motion_role_trials(producer,probe.scope)
        possible=[c.origin for c in premise.cases if c.forecast!="outside_entry_scope"]
        review=motion_role_review(trials,possible)
        previous=review.state
        motion_role_validation(agenda,trials,previous,review.witnesses)==probe.validation ||
            error("Role experiment did not read the original binding evidence")
        residual=role_refinement(agenda,design,trials,previous,last(before.observation.frames);recursive)
        isnothing(residual) && any(t->hasproperty(t,:residual),trials) &&
            error("Lost the refined role reader or its evidence")
        expected_reads=isnothing(residual) ? design.reads : union(design.reads,residual.material.parents)
        residual==get(probe,:residual,nothing) && probe.reads==expected_reads ||
            error("Role subproblem changed the original ambiguity")
        measured=role_binding_observation(probe,boundary,after_groups;frame=last(after.observation.frames))
        ref=after.event["event_id"]
        group=relation_trial_origin(agenda,index)
        known_match=previous.distinct_groups && measured.status==:distinguished && measured.possible==previous.possible
        if measured.status!=:unread && !known_match && !any(r->r.group==group && r.status==measured.status &&
                r.possible==measured.possible && (!recursive || get(r,:residual,nothing)==residual.definition),trials)
            trials=get!(Vector{NamedTuple},producer.competition_trials,(:motion_role_binding,probe.scope))
            trial=(;index,group,measured.status,measured.possible)
            recursive && (trial=merge(trial,(point=only(residual.material.locations),)))
            push!(trials,isnothing(residual) ? trial : merge(trial,(;residual=residual.definition,residual_version=residual.material.version)))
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
    matches=answer.anchors==target.expected && get(answer,:residual,nothing)==get(target,:residual,nothing)
    status=!answer.window.readable ? :unread : matches ? :supported : :refuted
    return (;status,answer.window,answer.anchors)
end

function settle_shared_role_control!(index,contracts,answers;changes,settled=Set{String}())
    withdrawals=NamedTuple[]
    for contract in contracts
        control=get(contract,:role_control,nothing)
        (isnothing(control) || control.mode!=:adopt || hasproperty(contract,:control_use)) && continue
        control.scope in settled && continue
        answer=answers[contract.question]
        answer.window.readable && contract.role_binding_probe.validation.origin ∉ answer.compatible || continue
        grant=active_control_grant(index,control.scope)
        !isnothing(grant) && grant.id==control.grant || error("Shared role observation changed its original qualification")
        evidence=(;answer.event,control.scope,contract.question,answer)
        withdrawal=withdraw_control_use!(index,control.scope,contract.question,grant,evidence;changes)
        push!(settled,control.scope)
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
