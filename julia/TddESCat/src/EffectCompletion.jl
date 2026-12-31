# Only an independently supported, fully checked application may supply
# another consumer. Store the opening on the existing eligibility cursor.
# This evidence does not itself grant a program, service or control.
function qualified_effects(order,paid)
    s=get(order,:placements,nothing)
    (isnothing(s) || !s.complete || s.control || s.state!="checked") && return String[]
    ExperimentSearch.placement_permitted(order.mode,s) || return String[]
    length(s.rows)==length(paid.placements) || error("Incomplete placement settlement")
    refs=String[]
    for (p,r) in zip(s.rows,paid.placements)
        if (p.path in ("trial","reproof") || ExperimentSearch.promote_replacement(order,p)) &&
                r.status=="supported" &&
                r.equal===true && r.separation=="separate"
            p.binding==r.binding && !isnothing(r.group) || error("Changed placement source")
            push!(refs,p.binding)
        end
    end
    refs
end

function effect_baseline(task)
    hasproperty(task,:completion) || return task
    initial=task.completion.baseline
    body=(;task.scope,task.end_count,relations=[initial.relation],task.trace)
    semantic_hash(body)==initial.seal || error("Changed original effect relation")
    (;body...,initial.seal)
end

function terminal_gap(base)
    isnothing(base.end_count) && length(base.relations)==1 &&
        base.trace.reason=="observational" || return false
    r=only(base.relations)
    r.phase==effect_phase() && r.closed && !r.full &&
        all(isempty,(r.writes,r.holds,r.proofs,r.conflicts))
end

function effect_candidate(order)
    s=get(order,:placements,nothing)
    !order.authority && order.mode ∉ ("shadow","no_discovery","no_retention") &&
        !isnothing(s) && !s.control && s.complete && s.state=="checked" &&
        ExperimentSearch.placement_permitted(order.mode,s) &&
        !isnothing(s.consumer) && s.consumer.state=="changed"
end

# The reference is always the original issued endpoint, even on cells
# where it disagrees with every other simple method.
function effect_reference(input,forecast)
    command=input.scope.command
    Tuple(forecast.command)==command || error("Different effect command")
    answer=Dict{Int,Int}()
    for (t,x,y,old,value) in forecast.edits
        t==0 || continue
        k=GeneratedReads.site(input.scope.extent[2],x,y)
        effect_pixel(input,x,y)==old && old!=value && !haskey(answer,k) ||
            error("Invalid signed effect endpoint")
        answer[k]=value
    end
    isempty(answer) && get(forecast,:expects_empty,false)!==true ? nothing : answer
end

function complete_effect_task(base,input,order,forecast,book,invalid)
    terminal_gap(base) && effect_candidate(order) || return base
    (;scope)=base
    scope==input.scope && scope.before==order.before && scope.command==order.selected &&
        scope.command[1]!=7 && base.seal==semantic_hash(Base.structdiff(base,(;seal=nothing))) ||
        error("Detached effect opportunity")
    endpoint=effect_reference(input,forecast)
    isnothing(endpoint) && return base
    s=order.placements
    X=ExperimentSearch
    s.consumer==X.placement_forecast(order.before,order.selected,true,s.rows) ||
        error("Unbound terminal supplier")
    isdisjoint((order.seal,s.consumer.seal),invalid) && isdisjoint(order.reads,invalid) || return base
    covered=Dict{Int,Vector{Int}}()
    rows=Tuple{Int,Int,Int,String}[]
    grants=NamedTuple[]
    for p in s.rows
        p.use || continue
        law=s.programs[p.slot]
        isdisjoint((law.problem,get(law,:digest,"")),invalid) || return base
        law.problem==p.problem && law.prior==p.prior && law.value==p.value &&
            length(p.sites)==length(p.final)>0 || error("Unbound effect members")
        old=get(book.stats,X.placement_key(p.problem),nothing)
        !isnothing(old) && old.authorized && old.binding==p.ancestor &&
            X.application_stamp(old)==p.previous && old.event in order.reads || return base
        prior=get(book.stats,X.REACH*old.event,nothing)
        !isnothing(prior) && prior.event==old.event &&
            old.binding in get(prior,:qualified,()) || return base
        isdisjoint((old.event,old.group,old.binding,prior.seal,p.binding),invalid) || return base
        push!(grants,(;p.binding,p.ancestor,old.event,old.group,prior.seal))
        append!(get!(Vector{Int},covered,p.slot),p.sites)
        for (k,v) in zip(p.sites,p.final)
            x,y=GeneratedReads.point(scope.extent[2],k)
            p.prior==effect_pixel(input,x,y) && p.prior!=p.value &&
                v==get(endpoint,k,p.prior) || error("Changed original final value")
            v==p.value && continue
            push!(rows,(x,y,p.value,p.binding))
        end
    end
    # Reconstruct the original image even when placement filtered out
    # occupied ports. Only the signed image can discharge a missing port.
    0<length(rows)<prod(scope.extent) || return base
    partitions=NamedTuple[]
    claimed=BitSet()
    for slot in sort!(collect(keys(covered)))
        law=s.programs[slot]
        (;targets,prior,value)=law
        issorted(targets) && allunique(targets) && isdisjoint(claimed,targets) || return base
        union!(claimed,targets)
        supplied=covered[slot]
        issubset(supplied,targets) || return base
        protected=Int[k for k in targets if get(endpoint,k,prior)==value]
        added=setdiff(targets,protected)
        !isempty(added) && issubset(added,supplied) || return base
        isempty(protected) && continue
        get(s,:version,0)>=10 && hasproperty(law,:contrast) || return base
        if s.version>=11
            candidates=filter(o->get(o,:slot,0)==slot && hasproperty(o,:obligation),s.obstacles)
            length(candidates)==1 || return base
            claim=only(candidates).obligation
            get(law,:domain,nothing)==semantic_hash(claim) && claim.targets==targets &&
                claim.protected==protected && isempty(claim.foreign) && isempty(claim.contested) &&
                issubset(claim.omitted,protected) && sort([supplied;claim.omitted])==targets || return base
        end
        x=law.contrast
        x.state in ("extension","proved") && isempty(x.foreign) || return base
        x.state=="extension" && x.reference!=protected && return base
        all(k->!haskey(endpoint,k),added) || return base
        original=sort!(Int[k for (k,v) in endpoint if v==value &&
            effect_pixel(input,GeneratedReads.point(scope.extent[2],k)...)==prior])
        original==protected || return base
        push!(partitions,(;slot,prior,value,targets=copy(targets),protected,added))
    end
    r=phase_write_relation(input,effect_phase(),rows)
    completion=(;version=1,control=false,baseline=(;base.seal,relation=only(base.relations)),
        experiment=order.seal,consumer=s.consumer.seal,grants)
    if !isempty(partitions)
        reference=sort!([(k,v) for (k,v) in endpoint])
        completion=merge(completion,(;version=3,partitions,reference))
    end
    body=(;scope,base.end_count,relations=[r],base.trace,completion)
    (;body...,seal=semantic_hash(body))
end

function check_effect_completion(task,base,input,order,forecast,book,invalid)
    task==complete_effect_task(base,input,order,forecast,book,invalid) ||
        error("Changed final effect consumer")
    true
end

function bind_effect_completion!(record,entry,book,invalid)
    haskey(record,"action_effect_task") || return
    order=record["search_experiment"]
    effect_candidate(order) || return
    task=record["action_effect_task"]
    terminal_gap(task) || return
    input=freeze_effect_input(entry,record["action"])
    record["action_effect_task"]=complete_effect_task(task,input,order,record["adjacent_effect"].forecast,book,invalid)
end

function authorize_effect_completion(record,context,action)
    haskey(record,"action_effect_task") || return
    task=record["action_effect_task"]
    order=record["search_experiment"]
    hasproperty(task,:completion) || effect_candidate(order) || return
    (;entry,knowledge)=context
    invalid=knowledge.dependencies.invalid
    base=freeze_effect_task(knowledge.trials,entry,action;invalid)
    check_effect_completion(task,base,freeze_effect_input(entry,action),order,
        record["adjacent_effect"].forecast,context.state.generated_routes,invalid)
end

function effect_completion_receipt(task,order,paid,invalid)
    (;completion)=task
    s=order.placements
    completion.experiment==order.seal && completion.consumer==s.consumer.seal &&
        length(s.rows)==length(paid.placements) || error("Changed placement consumer")
    issued=completion.grants
    [g.binding for g in issued]==s.consumer.refs || error("Changed effect coverage")
    checks=NamedTuple[]
    for (p,r) in zip(s.rows,paid.placements)
        p.use || continue
        r.binding==p.binding || error("Changed placement result")
        if completion.version>=2 && paid.boundary=="continuous"
            # The whole image still decides support. Score only new writes.
            idx=findall(!=(p.value),p.final)
            length(r.actual)==length(p.sites) || error("Incomplete terminal receipt")
            miss(v)=isnothing(v) ? nothing :
                count(i->r.actual[i]!=(v isa AbstractVector ? v[i] : v),idx)
            errors=(;predicted=miss(p.value),original=miss(p.reference),unchanged=miss(p.prior),
                latest=miss(p.latest),domain_last=miss(p.domain_last),final=miss(p.final),cold=miss(p.cold))
            r=merge(r,(;errors))
        end
        push!(checks,r)
    end
    stale=any(g->!isdisjoint(values(g),invalid),issued) || !isdisjoint(order.reads,invalid) ||
        !isdisjoint((order.seal,s.consumer.seal,paid.event),invalid) ||
        any(p->p.use && !isdisjoint((p.problem,get(s.programs[p.slot],:digest,"")),invalid),s.rows) ||
        any(r->r.group in invalid,checks)
    status=if paid.boundary!="continuous"
        "boundary"
    elseif stale || any(r->r.status=="withdrawn",checks)
        "withdrawn"
    elseif any(r->r.separation!="separate" || r.status=="unknown" || isnothing(r.group),checks) ||
            !allequal(r.group for r in checks) || any(g->g.group==first(checks).group,issued)
        "unknown"
    elseif all(r->r.status=="supported" && r.equal===true,checks)
        "supported"
    else
        "refuted"
    end
    delta=nothing
    if status in ("refuted","supported")
        gain(k)=any(r->isnothing(getproperty(r.errors,k)),checks) ? nothing :
            sum(getproperty(r.errors,k)-r.errors.predicted for r in checks)
        methods=(:original,:unchanged,:latest,:domain_last,:final,:cold)
        delta=NamedTuple{methods}(map(gain,methods))
    end
    (;completion.version,control=false,baseline=completion.baseline.seal,status,delta)
end

# The signed endpoint can change outside a strict extension. Preserve its
# complete sparse image, never reward a protected site as a new write.
function extension_score(task,order,paid,prior,observed)
    c=task.completion
    c.version==3 || error("Unscored endpoint contract")
    width=size(prior,2)
    size(observed)==size(prior)==task.scope.extent || error("Different terminal extent")
    original=GeneratedReads.raster(prior)
    actual=GeneratedReads.raster(observed)
    signed=copy(original)
    occupied=BitSet()
    for (k,v) in c.reference
        k in occupied && error("Repeated reference")
        signed[k]!=v || error("Empty reference write")
        push!(occupied,k)
        signed[k]=v
    end
    completed=copy(signed)
    added=BitSet()
    for (x,y,a,b) in only(task.relations).writes
        k=GeneratedReads.site(width,x,y)
        k ∉ added && a==original[k] && signed[k]!=b || error("Detached terminal delta")
        completed[k]=b
        push!(added,k)
    end
    protected=BitSet()
    for p in c.partitions
        issorted(p.targets) && allunique(p.targets) && !isempty(p.added) && !isempty(p.protected) &&
            p.targets==sort([p.protected;p.added]) && isdisjoint(p.protected,protected) &&
            isdisjoint(p.protected,added) && issubset(p.added,added) &&
            all(k->original[k]==p.prior && signed[k]==p.value,p.protected) &&
            all(k->original[k]==signed[k]==p.prior && completed[k]==p.value,p.added) ||
            error("Changed strict partition")
        union!(protected,p.protected)
    end
    # Recheck every teaching payment against this one frame. In particular,
    # a hidden protected point cannot inherit a positive child verdict.
    claimed=BitSet()
    observed_groups=Set{String}()
    for (r,proof) in zip(order.placements.rows,paid.placements)
        r.use || continue
        proof.actual==actual[r.sites] && !isnothing(proof.group) || error("Detached terminal truth")
        push!(observed_groups,proof.group)
        union!(claimed,r.sites)
    end
    length(observed_groups)==1 && all(g->g.group ∉ observed_groups,c.grants) &&
        issubset(added,claimed) && issubset(claimed,union(added,protected)) ||
        error("Non-independent extension or incomplete union")
    miss(ix,v)=count(k->actual[k]!=v[k],ix)
    held=miss(protected,signed)
    before=miss(added,signed)
    after=miss(added,completed)
    outside=miss(setdiff(eachindex(signed),union(protected,added)),signed)
    previous=held+before+outside
    current=held+after+outside
    previous==count(signed .!= actual) && current==count(completed .!= actual) ||
        error("Non-exhaustive effect partition")
    (;protected=length(protected),added=length(added),outside=length(signed)-length(protected)-length(added),
        held,before,after,external=outside,previous,current,net=Int(iszero(current))-Int(iszero(previous)))
end

# Settle through the original phase consumer exactly once. If the source
# was lost, that consumer still has its original unanswered relation.
function judge_completed_effect(task,order,paid,entry,resulting,pattern,invalid;endpoint_view=nothing)
    paid.event==resulting.event["event_id"] &&
        task.seal==semantic_hash(Base.structdiff(task,(;seal=nothing))) ||
        error("Detached terminal receipt")
    completion=effect_completion_receipt(task,order,paid,invalid)
    if completion.version>=3
        image=isnothing(completion.delta) ? nothing : extension_score(task,order,paid,
            last(entry.observation.frames),last(resulting.observation.frames))
        if !isnothing(image)
            image.before-image.after==completion.delta.final || error("Double counted extension")
            completion.status=="supported" && image.held+image.after>0 &&
                error("Unsupported terminal grant")
        end
        completion=merge(completion,(;image))
    end
    baseline=effect_baseline(task)
    actual=isnothing(completion.delta) ? baseline : task
    result=judge_effect_relation(actual,entry,resulting,pattern;endpoint_view)
    merge(result,(;task.seal,completion))
end
