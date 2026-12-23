# Two public readings of a paid, reversible displacement. The authorization
# still requires the entire contiguous prefix (including negative cases).
# Neither prediction is an alternative way to acquire control.
motion_forecast_scope(scope,method)=semantic_hash(["metered-frame",method,scope])

function motion_method_read(index,scope,cutoff)
    entry=get(index.owners,scoped_claim_key(scope),nothing)
    fresh=(;status=:new,groups=0,history=nothing)
    isnothing(entry) && return fresh
    previous=NamedTuple[]
    for id in entry.origin.facts
        fact=index.owners[id].origin.fact
        fact.sequence<=cutoff || continue
        fact.scope==scope && fact.purpose=="motion_prediction" || error("Foreign motion method reading")
        id in index.invalid || push!(previous,fact)
    end
    isempty(previous) && return fresh
    result=reduce_scoped_facts(previous)
    return (;result.status,groups=length(result.support),history=semantic_hash(merge(result,(status=string(result.status),))))
end

function preferred_motion_method(rows)
    ready=filter(r->r.prior.status in (:new,:supported),rows)
    if length(ready)==2 && hasproperty(ready[2],:member)
        route=ready[2].member
        ready[1].prior.groups==ready[2].prior.groups && route.translated<route.repainted &&
            return ready[2].method
    end
    return isempty(ready) ? nothing : argmax(r->r.prior.groups,ready).method
end

function motion_pair(ref,read_event,read_obs,groups)
    event=read_event(ref)
    previous=event["before_ref"]
    sources=[previous,ref]
    origins=[confirmation_group(groups,r) for r in sources]
    before,after=read_obs(read_event(previous)),read_obs(event)
    return (;before,after,sources,origins)
end

# A member method can be cheaper, yet depend on the original same-site
# sample. Confirm the displacement without that extra evidence only when
# its two ordinary endpoints can supply a truly separate route.
function needs_motion_repaint(rows)
    length(rows)==2 || return false
    same,away=rows
    route=response_field(away,:member)
    isnothing(route) && return false
    first=response_field(same,:origins)
    second=response_field(away,:origins)
    length(first)==length(second)==2 && nothing ∉ first && nothing ∉ second &&
        allunique(first) && allunique(second) && isdisjoint(first,second) &&
        !isdisjoint(first,response_field(route,:origins)) &&
        all(r->string(response_field(response_field(r,:prior),:status)) in ("new","supported"),rows)
end

function repaint_motion_row(index,use,frame,rows,common,input)
    away=last(rows)
    t=use.definition.target
    m=t.meter_motion
    start=t.binding.point
    delta=away.to .- away.from
    other=projected_motion_frame(frame,t.role,start,start .+ delta,(;m.binding,cost=away.debit))
    !isnothing(other) && other.input==input && other.expected==input-away.debit ||
        error("Unbound alternate displacement")
    prediction=content_hash(vec(other.frame))
    prediction==away.prediction || error("Member writes differ from a full calibrated projection")
    scope=motion_forecast_scope(use.scope,away.method)
    prior=motion_method_read(index,scope,use.cutoff)
    evidence=(;away.method,scope,away.sources,away.origins,away.from,away.to,away.debit,prediction)
    proof=semantic_hash([common,evidence,input])
    return (;evidence...,proof,prior)
end

function freeze_motion_application(use,index,groups,read_event,read_obs;members=nothing,repaint=false)
    payment=use.return_receipt
    grant=use.grant
    d=use.definition
    t=d.target
    m=t.meter_motion
    p=use.replication
    # A stale detached grant, an unpaid inverse, and a second service of
    # the same command are never primary applications.
    use.participation==:dispatch && grant==active_control_grant(index,use.scope) &&
        !isnothing(grant) && payment==motion_return_read(index,grant) &&
        !isnothing(p) && !isnothing(replicated_motion_sources(use)) &&
        grant.event in p.witnesses && isdisjoint(use.replication_basis,index.invalid) ||
        error("Cannot issue an unbacked motion application")
    now=read_obs(read_event(use.before_ref))
    frame=last(now.frames)
    value=read_meter(frame,m.binding)
    same=motion_pair(grant.event,read_event,read_obs,groups)
    start,finish=t.binding.point,t.destination
    has_site=locate_role(last(same.before.frames),t.role)==start &&
        locate_role(last(same.after.frames),t.role)==finish &&
        metered_scene(same.before,m.binding)==d.context.scene==metered_scene(now,m.binding)
    has_site && !isnothing(value) && value>m.cost>0 || error("Changed original motion input")
    # Prefer a displaced trial whose endpoints belong to different
    # confirmation groups, both outside the original two groups if
    # available. A shared example is retained with an explicit weaker label.
    away=nothing
    separate=false
    for ref in Iterators.reverse(p.witnesses)
        ref==grant.event && continue
        pair=motion_pair(ref,read_event,read_obs,groups)
        locate_role(last(pair.before.frames),t.role)==start && continue
        isnothing(away) && (away=pair)
        if nothing ∉ same.origins && nothing ∉ pair.origins && allunique(same.origins) &&
                allunique(pair.origins) && isdisjoint(same.origins,pair.origins)
            separate=true
            away=pair
            break
        end
    end
    isnothing(away) && error("Lost the displaced motion example")
    common=sort!(unique!([m.binding.face.source,m.binding.calibrated_at,use.before_ref]))
    route=motion_member_route(frame,t,members,use.before_ref,d.action)
    check_motion_member(index,route)
    if !isnothing(route)
        all(confirmation_group(groups,ref)==g for (ref,g) in zip(route.sources,route.origins)) ||
            error("Changed member motion confirmation groups")
        separate &= member_motion_separate(same.origins,route)
    end
    rows=NamedTuple[]
    for (method,pair) in (("same_site",same),("displacement",away))
        a=last(pair.before.frames)
        b=only(pair.after.frames)
        x,y=locate_role(a,t.role),locate_role(b,t.role)
        debit=read_meter(a,m.binding)-read_meter(b,m.binding)
        delta=y .- x
        debit==m.cost && delta==finish .- start && pair.after.action==d.action ||
            error("Witness disagrees with the frozen motion")
        member=method=="displacement" ? route : nothing
        candidate=if method=="same_site"
            # Repaint the full strip in a previously observed successor.
            image=copy(b)
            render_meter!(image,m.binding,value-debit) || error("Unrenderable successor")
            image
        else
            # Only the displaced example supplies the offset. Read the
            # destination background and write the mover in the current scene.
            projected=projected_motion_frame(frame,t.role,start,start .+ delta,(;m.binding,cost=debit);member)
            isnothing(projected) && error("Unbound destination")
            projected.frame
        end
        scope=motion_row_scope(use.scope,method,member)
        prior=motion_method_read(index,scope,use.cutoff)
        prediction=content_hash(vec(candidate))
        evidence=(;method,scope,pair.sources,pair.origins,from=x,to=y,debit,prediction)
        isnothing(member) || (evidence=merge(evidence,(;member)))
        proof=semantic_hash([common,evidence,value])
        push!(rows,(;evidence...,proof,prior))
    end
    rows[1].prediction==rows[2].prediction || error("Motion forecasts disagree")
    # Do not suppress a conflicting result. It remains available to audit
    # the method but cannot act as a positive recommendation.
    preferred=preferred_motion_method(rows)
    packet=(;version=1,use.question,use.scope,use.before_ref,grant=grant.id,payment,common,input=value,
        expected=value-m.cost,separate,rows,preferred)
    repaint && needs_motion_repaint(rows) || return packet
    return merge(packet,(repaint=repaint_motion_row(index,use,frame,rows,common,value),))
end

function motion_application_use(use)
    !isnothing(use) && hasproperty(use,:return_receipt) && use.participation==:dispatch
end

function check_motion_application(index,use,active;members=nothing,obs=nothing,repaint=false)
    hasproperty(use,:application)==(active && motion_application_use(use)) ||
        error("Missing or unissued motion application")
    hasproperty(use,:application) || return
    a=use.application
    t=use.definition.target
    p=use.replication
    !isnothing(use.grant) && a.version===1 && a.question==use.question && a.scope==use.scope &&
        a.before_ref==use.before_ref && a.grant==use.grant.id &&
        a.payment==use.return_receipt && a.expected==a.input-t.meter_motion.cost>0 &&
        a.common==sort!(unique!([t.meter_motion.binding.face.source,t.meter_motion.binding.calibrated_at,use.before_ref])) &&
        length(a.rows)==2 && a.rows[1].method=="same_site" && a.rows[2].method=="displacement" &&
        last(a.rows[1].sources)==use.grant.event && a.rows[1].prediction==a.rows[2].prediction &&
        !isnothing(p) && isdisjoint(use.replication_basis,index.invalid) ||
        error("Substituted applied motion or invalidated source")
    origins=[a.rows[1].origins;a.rows[2].origins]
    !isnothing(members) && isnothing(obs) && error("Member motion without live frame")
    route=isnothing(members) ? nothing :
        motion_member_route(last(obs.frames),t,members,use.before_ref,use.definition.action)
    !hasproperty(first(a.rows),:member) && get(last(a.rows),:member,nothing)==route &&
        hasproperty(last(a.rows),:member)==!isnothing(route) || error("Changed member motion route")
    check_motion_member(index,route)
    a.separate==(nothing ∉ origins && length(origins)==4 && allunique(origins) &&
            member_motion_separate(a.rows[1].origins,route)) ||
        error("Changed confirmation groups of the competing predictions")
    for row in a.rows
        pos=findfirst(==(last(row.sources)),p.reads)
        scope=motion_row_scope(use.scope,row.method,get(row,:member,nothing))
        !isnothing(pos) && pos>1 && p.reads[pos-1:pos]==row.sources &&
            last(row.sources) in p.witnesses && row.scope==scope &&
            row.debit==t.meter_motion.cost && row.to .- row.from==p.delta &&
            (row.method=="same_site")== (row.from==t.binding.point) &&
            row.proof==semantic_hash([a.common,Base.structdiff(row,(proof=nothing,prior=nothing)),a.input]) &&
            row.proof ∉ index.invalid && row.prior==motion_method_read(index,scope,use.cutoff) ||
            error("Changed motion forecast proof or reader")
    end
    expected=repaint && needs_motion_repaint(a.rows)
    hasproperty(a,:repaint)==expected &&
        (!expected || (a.repaint==repaint_motion_row(index,use,last(obs.frames),a.rows,a.common,a.input) &&
            a.repaint.proof ∉ index.invalid)) || error("Lost independent metered projection")
    a.preferred==preferred_motion_method(a.rows) ||
        error("Changed motion method preference")
    return
end

# Bind the paid control service to the actual permission and its payment.
# Forecast facts instead depend on the calibration, input and one raw pair.
# A later withdrawal must not erase a correctly predicted public screen.
function motion_supports(rows,results,selected,separate,eligible,outcome)
    separate && eligible && outcome==:supported && !isnothing(selected) &&
        length(rows)==length(results)==2 && allunique(r.id for r in results) &&
        all(r->r.eligible && r.status==:supported,results) &&
        all(r->string(response_field(response_field(r,:prior),:status)) in ("new","supported"),rows) ||
        return String[]
    other=only(r.id for r in results if r.id!=selected)
    return [selected,other]
end

function motion_payment_paths(application,results,selected,eligible,outcome)
    rows=response_field(application,:rows)
    separate=response_field(application,:separate)
    extra=response_field(application,:repaint)
    if isnothing(extra)
        return motion_supports(rows,results,selected,separate,eligible,outcome)
    end
    !separate && needs_motion_repaint(rows) && length(results)==3 ||
        error("No independent basis for payment")
    # The member path is the actual computation. Only same-site and the
    # separate calibrated projection constitute the non-overlapping pair.
    ready=string(response_field(response_field(extra,:prior),:status)) in ("new","supported")
    ready && eligible && outcome==:supported && !isnothing(selected) &&
        all(r->r.eligible && r.status==:supported,results) || return String[]
    ids=[r.id for r in results]
    allunique(ids) && selected in ids[1:2] || error("Repeated or foreign reader for payment")
    return [selected,ids[3],selected==ids[1] ? ids[2] : ids[1]]
end

function valid_motion_supports(a)
    paths=get(a,:supports,())
    rows=a.results
    length(rows)==2 && a.control_eligible && a.control_outcome==:supported &&
        all(r->r.status==:supported && r.eligible,rows) || return false
    x,y=rows
    a.selected in (x.id,y.id) && allunique(paths) || return false
    other=a.selected==x.id ? y.id : x.id
    if hasproperty(a,:repaint)
        r=a.repaint
        return !a.separate && r.status==:supported && r.eligible && r.method==y.method=="displacement" &&
            x.method=="same_site" && r.scope==motion_forecast_scope(a.scope,r.method)!=y.scope &&
            paths==[a.selected,r.id,other] && a.disjoint==[x.id,r.id]
    end
    return a.separate && paths==[a.selected,other] && !hasproperty(a,:disjoint)
end

function motion_origin_dependencies!(reads,row,group)
    for source in (row,response_field(row,:member))
        isnothing(source) && continue
        append!(reads,(ref for ref in response_field(source,:origins) if !isnothing(ref)))
    end
    isnothing(group) || push!(reads,group)
    return sort!(unique!(reads))
end

function scoped_application!(work,contracts,event,root,groups,before,after;alternatives=false)
    candidates=[u for c in contracts for u in (get(c,:control_use,nothing),) if motion_application_use(u)]
    isempty(candidates) && return (;)
    u=only(candidates)
    a=u.application
    payment=u.return_receipt
    ref=event["event_id"]
    scope=control_service_scope(u.question,u.scope)
    reader=findonly_motion_control(work,ref,scope,u.question)
    control=work[reader].fact
    proof=semantic_hash([u.grant.id,root,u.question])
    control.proof==proof && control.id==scoped_fact_key(ref,semantic_hash([proof,scope])) &&
        a.question==u.question && a.payment==payment && a.grant==payment.grant==u.grant.id &&
        a.before_ref==event["before_ref"]==u.before_ref && a.scope==u.scope &&
        event["action"]==u.definition.action ||
        error("Applied reader lost the original control or predecessor")
    t=u.definition.target
    m=t.meter_motion
    raw=last(before.frames)
    read_meter(raw,m.binding)==a.input && control_input_context(u.definition,before)==u.definition.context ||
        error("Motion application used another input")
    frame=last(after.frames)
    observed=read_meter(frame,m.binding)
    actual=content_hash(vec(frame))
    interrupted=receipt_query_boundary(before,after).history!=:continuous || after.state!="NOT_FINISHED"
    unread=length(after.frames)!=1 || isnothing(observed)
    stable=sort(before.available_actions)==sort(after.available_actions) && size(frame)==size(raw)
    results=NamedTuple[]
    forecasts=hasproperty(a,:repaint) ? (a.rows...,a.repaint) : a.rows
    for r in forecasts
        status=interrupted ? :interrupted : unread ? :unread :
            stable && r.prediction==actual && observed==a.expected ? :supported : :refuted
        route=get(r,:member,nothing)
        sources=sort!(unique!([a.common;r.sources]))
        if !isnothing(route)
            all(confirmation_group(groups,k)==g for (k,g) in zip(route.sources,route.origins)) ||
                error("Changed member motion origins during settlement")
            sort!(union!(sources,route.sources))
        end
        # The initial full meter face may come from RESET. It is required
        # by the proof, but is not itself an intervention or a vote.
        ordinary=filter(!=(u.replication.boundary),sources)
        group=confirmation_group(groups,ref)
        eligible=status in (:supported,:refuted) && outside_confirmation_sources(groups,ref,ordinary)
        id=scoped_fact_key(ref,semantic_hash([root,u.question,r.scope,r.proof]))
        fact=(;id,event=ref,sequence=event["sequence"],r.scope,r.proof,question=u.question,
            purpose="motion_prediction",reader=r.method,group,eligible,outcome=status)
        reads=sort!(unique!([sources;ref;r.proof]))
        isnothing(route) || sort!(union!(reads,route.evidence))
        alternatives && motion_origin_dependencies!(reads,r,group)
        push!(work,(;fact,reads))
        push!(results,(;id,r.method,r.scope,status,eligible))
    end
    selected=nothing
    # A negative result can retire the grant before the receipt is written.
    # Bind the veto to the paid inputs and the sealed promise. Retiring that
    # permission must never destroy the evidence that caused its retirement.
    links=application_reads(control.outcome,a.before_ref,a.grant,payment)
    if !isnothing(a.preferred)
        consumed=only(r for r in @view(results[1:2]) if r.method==a.preferred)
        control.outcome==:supported && consumed.status!=:supported &&
            error("A supported control disagrees with its pre-action forecast")
        selected=consumed.id
    end
    # The physical adoption stays bound to the original selected prediction.
    # A second complete proof may support only the settled control service.
    # Its authorization, return and actual payment remain mandatory.
    supports=alternatives ? motion_payment_paths(a,results,selected,control.eligible,control.outcome) : String[]
    repaint=hasproperty(a,:repaint) ? pop!(results) : nothing
    if !isempty(supports)
        work[reader]=merge(work[reader],(proof_paths=[[ref] for ref in supports],))
        append!(links,[a.scope,control.group])
    elseif !isnothing(selected) && control.outcome==:supported
        push!(links,selected)
    end
    union!(work[reader].reads,links)
    sort!(work[reader].reads)
    application=(;a.question,a.scope,a.grant,payment.request,payment.resolution,a.before_ref,event=ref,
        control=control.id,control_outcome=control.outcome,control_eligible=control.eligible,
        a.input,a.expected,observed,actual,a.separate,results,selected)
    alternatives && (application=merge(application,(;supports)))
    if !isnothing(repaint)
        pair=isempty(supports) ? String[] : [first(results).id,repaint.id]
        application=merge(application,(;repaint,disjoint=pair))
    end
    isempty(supports) || valid_motion_supports(application) || error("Incomplete payment alternatives")
    return (;motion_application=application)
end

function application_reads(outcome,before,grant,paid)
    outcome==:supported && return [before,grant,paid.request,paid.resolution,motion_return_key(grant)]
    return [before,paid.previous,paid.event]
end

function findonly_motion_control(work,ref,scope,reader)
    return only(i for (i,w) in pairs(work) if w.fact.purpose=="control" && w.fact.scope==scope &&
        w.fact.reader==reader && w.fact.event==ref)
end

# Recovery reads the paid facts, even for an authority retired by a later
# result. Requiring a currently active grant would lose the counterexample.
function verify_application_evidence(index,entry,decision,event,previous,current)
    expected=Any[]
    for c in get(decision,"question_contracts",())
        u=get(c,"control_use",nothing)
        isnothing(u) && continue
        primary=haskey(u,"return_receipt") && u["participation"]=="dispatch"
        haskey(u,"application")==primary || error("Motion application changed owner")
        primary && push!(expected,u)
    end
    a=get(entry.result,:motion_application,nothing)
    forecasts=[f for f in entry.result.facts if f.purpose=="motion_prediction"]
    if isempty(expected)
        isnothing(a) && isempty(forecasts) || error("Unissued motion application")
        return
    end
    u=only(expected)
    frozen=u["application"]
    paid=u["return_receipt"]
    extra=get(decision,"motion_application_version",0)==3 && needs_motion_repaint(frozen["rows"])
    !isnothing(a) && !isnothing(previous) && length(forecasts)==2+extra &&
        haskey(frozen,"repaint")==hasproperty(a,:repaint)==hasproperty(a,:disjoint)==extra &&
        length(a.results)==length(frozen["rows"])==2 &&
        u["question"]==a.question==frozen["question"] && u["scope"]==a.scope==frozen["scope"] &&
        u["grant"]["id"]==a.grant==frozen["grant"]==paid["grant"] && paid==frozen["payment"] &&
        a.resolution==paid["resolution"] && a.request==paid["request"] &&
        a.before_ref==event["before_ref"]==previous.event["event_id"]==u["before_ref"]==frozen["before_ref"] &&
        a.event==event["event_id"] && a.actual==content_hash(vec(last(current.observation.frames))) &&
        a.input==frozen["input"] && a.expected==frozen["expected"] && a.separate==frozen["separate"] ||
        error("Motion application lost its original result or reader")
    receipt=index.owners[motion_return_key(a.grant)].origin.payment
    receipt.id==a.resolution && receipt.request==a.request && receipt.grant==a.grant &&
        receipt.event==paid["event"] && receipt.previous==paid["previous"] && receipt.scope==paid["scope"] &&
        receipt.outcome==:supported || error("Changed restoration proof")
    control=only(f for f in entry.result.facts if f.id==a.control)
    scope=control_service_scope(a.question,a.scope)
    proof=semantic_hash([a.grant,entry.root,a.question])
    links=[a.event,receipt.previous,proof]
    alternatives=get(decision,"motion_application_version",0)>=2
    results=extra ? (a.results...,a.repaint) : a.results
    rows=extra ? (frozen["rows"]...,frozen["repaint"]) : frozen["rows"]
    supports=alternatives ? motion_payment_paths(frozen,results,a.selected,a.control_eligible,a.control_outcome) : String[]
    (isempty(supports) ? (!extra || isempty(a.disjoint)) : valid_motion_supports(a)) ||
        error("Changed disjoint control witnesses")
    hasproperty(a,:supports)==alternatives && get(a,:supports,String[])==supports ||
        error("Unregistered or changed control proof paths")
    if a.control_outcome==:supported
        append!(links,[a.before_ref,a.grant,a.request,a.resolution,motion_return_key(a.grant)])
        if !isempty(supports)
            append!(links,[a.scope,control.group])
        elseif !isnothing(a.selected)
            push!(links,a.selected)
        end
    else
        append!(links,[a.before_ref,receipt.event])
    end
    control.purpose=="control" && control.reader==a.question && control.proof==proof && control.scope==scope &&
        control.event==a.event && control.outcome==a.control_outcome && control.eligible==a.control_eligible &&
        control.id==scoped_fact_key(a.event,semantic_hash([proof,scope])) &&
        scoped_fact_inputs(index.owners[a.control],(;fact=control,reads=sort!(unique!(links)),
            proof_paths=[[id] for id in supports])) || error("Control lost its applied permission")
    for (f,r,p) in zip(forecasts,results,rows)
        reads=sort!(unique!([String.(frozen["common"]);String.(p["sources"]);a.event;f.proof]))
        if haskey(p,"member")
            route=p["member"]
            get(decision,"unclaimed_version",0)>=8 && r.method=="displacement" &&
                haskey(decision,"member_forecast") &&
                any(y->y["reader"]==route["reader"],decision["member_forecast"]["readings"]) &&
                route["method"] in route["evidence"] && haskey(index.owners,route["method"]) &&
                index.owners[route["method"]].origin.data.definition==route["definition"] ||
                error("Restored motion lost the paid member source")
            sort!(union!(reads,String.(route["sources"]),String.(route["evidence"])))
        end
        alternatives && motion_origin_dependencies!(reads,p,f.group)
        f.reader==r.method==p["method"] && f.scope==r.scope==p["scope"] &&
            f.proof==p["proof"] && f.event==a.event && f.question==a.question &&
            f.id==r.id==scoped_fact_key(a.event,semantic_hash([entry.root,a.question,f.scope,f.proof])) &&
            f.outcome==r.status && f.eligible==r.eligible &&
            f.proof==semantic_hash([frozen["common"],filter(kv->first(kv) ∉ ("proof","prior"),p),a.input]) &&
            index.owners[r.id].reads==reads || error("Restored forecast has another witness")
    end
    preferred=frozen["preferred"]
    a.selected==(isnothing(preferred) ? nothing : only(r.id for r in a.results if r.method==preferred)) ||
        error("Changed the method selected before dispatch")
    return
end
