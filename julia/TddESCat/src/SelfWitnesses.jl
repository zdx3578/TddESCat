# Only frozen outputs on the issued action are visible here. An empty
# endpoint is a conditional warning: if the screen changes it cannot be
# covered. A conflicting operator must supply its own concrete write.
function self_gap_inputs(record)
    adjacent=get(record,"adjacent_effect",nothing)
    isnothing(adjacent) && return NamedTuple[]
    before=record["before_ref"]
    command=action_key(record["action"])
    pred=response_field(adjacent,:forecast)
    response_field(adjacent,:before)==before && Tuple(response_field(pred,:command))==command ||
        error("Diagnostic endpoint changed its command")
    edits=response_field(pred,:edits)
    if !any(r->r[1]==0,edits)
        return [(;task="missed_change",family=0,kind="empty_endpoint",part=nothing,point=nothing,
                  writes=0,reads=String[])]
    end
    op=get(record,"response_operator",nothing)
    (isnothing(op) || response_field(op,:status)!="forecast") && return NamedTuple[]
    response_field(op,:before)==before && Tuple(response_field(op,:command))==command ||
        error("Diagnostic operator changed its command")
    parts=response_field(op,:parts)
    any(p->!isempty(response_field(p,:writes)),parts) || return NamedTuple[]
    target=Set((r[2],r[3],r[4],r[5]) for r in edits if r[1]==0)
    for (i,part) in pairs(parts)
        writes=response_field(part,:writes)
        at=findfirst(w->Tuple(w) ∉ target,writes)
        isnothing(at) && continue
        # First unmatched write in signed part order. Neither the current
        # label nor a later successful part can replace this witness.
        point=Tuple(writes[at])
        refs=String[response_field(op,:scope);response_field(op,:sources)]
        start=response_field(part,:start)
        start isa String && push!(refs,start)
        evidence=(;family=command[1],kind=response_field(part,:kind),part=i,point,
            writes=length(writes),reads=sort!(unique!(refs)))
        result=NamedTuple[(;task="missed_change",evidence...)]
        generation=response_field(adjacent,:generation)
        ordered=isnothing(generation) ? nothing : response_field(generation,:ordered)
        if !isnothing(ordered) && !isempty(response_field(ordered,:windows))
            # A missed endpoint also contradicts the path only when the
            # ordered sequence itself ends in a different colour.
            finish=point[3]
            for window in response_field(ordered,:windows),w in window
                w[1]==point[1] && w[2]==point[2] && (finish=w[4])
            end
            finish==point[4] || push!(result,(;task="ordered_path",evidence...))
        end
        return result
    end
    NamedTuple[]
end

self_gap_key(row)=(response_field(row,:family),response_field(row,:task),response_field(row,:kind))

function self_gap_application(view,record,model,active,groups,invalid)
    baseline=view.rules
    rules=NamedTuple[baseline...]
    candidates=NamedTuple[]
    result()=(;view...,baseline,rules,candidates,control=false)
    view.status in ("read","untrained") || return result()
    for candidate in self_gap_inputs(record)
        # Before the first publication only the source-free implication
        # can be tested. It has no permission to issue an alarm.
        bootstrap=view.status=="untrained"
        bootstrap && candidate.kind!="empty_endpoint" && continue
        parent=bootstrap ? active() : view.generator
        refs=candidate.reads
        origins=sort!(unique!(String[g for g in (confirmation_group(groups,r) for r in refs) if !isnothing(g)]))
        missing=candidate.kind!="empty_endpoint" &&
            (isempty(refs) || any(r->isnothing(confirmation_group(groups,r)),refs))
        prior=bootstrap ? nothing : findfirst(r->self_gap_key(r)==self_gap_key(candidate),model["challenges"])
        lesson=isnothing(prior) ? nothing : model["challenges"][prior]
        slot=findfirst(r->r.task==candidate.task,baseline)
        status=if missing
            "unbound"
        elseif !isdisjoint(refs,invalid) || !isdisjoint(origins,invalid)
            "withdrawn"
        elseif !isnothing(slot) && baseline[slot].warn===true
            "already_warned"
        elseif isnothing(lesson) || !lesson["admitted"]
            "probe"
        elseif lesson["id"] in invalid || !isdisjoint(lesson["dependencies"],invalid)
            "revoked"
        else
            "selected"
        end
        source=isnothing(lesson) ? nothing : lesson["id"]
        push!(candidates,(;candidate...,parent,origins,status,source))
        if status=="selected"
            issued=(;task=candidate.task,rule=source,warn=true)
            isnothing(slot) ? push!(rules,issued) : (rules[slot]=issued)
        end
    end
    result()
end

function self_gap_trials(view,check,group,rows)
    event=check["event_ref"]
    trials=NamedTuple[]
    for candidate in response_field(view,:candidates)
        task=response_field(candidate,:task)
        i=findfirst(r->r.task==task,rows)
        independent=group==event && group ∉ response_field(view,:excluded) &&
            group ∉ response_field(candidate,:origins) && event ∉ response_field(candidate,:reads)
        support=nothing
        if !isnothing(i) && independent && response_field(candidate,:status) in ("probe","selected","revoked")
            support=rows[i].failed
            part=response_field(candidate,:part)
            if !isnothing(part)
                report=check["response_operator"]
                response_field(report,:event)==event && response_field(report,:status) in ("supported","refuted") ||
                    error("Unsettled diagnostic operator")
                value=response_field(report,:parts)[part]
                # A generic failure elsewhere is insufficient to train this rule.
                support &= response_field(value,:correct)==response_field(candidate,:writes)
            end
        end
        push!(trials,(;candidate,support))
    end
    trials
end

function self_gap_publication(rows,game,window,segment,level,generator)
    by_key=Dict{Tuple{Int,String,String},Vector{NamedTuple}}()
    for row in rows,trial in row.trials
        candidate=trial["candidate"]
        support=trial["support"]
        isnothing(support) && continue
        support isa Bool && row.group==row.event || error("Unconfirmed diagnostic trial")
        candidate["parent"]==generator || continue
        refs=sort!(unique!(String[candidate["reads"];candidate["origins"]]))
        push!(get!(by_key,self_gap_key(candidate),NamedTuple[]),
            (;row.event,row.group,support,point=candidate["point"],refs))
    end
    rules=NamedTuple[]
    for key in sort!(collect(keys(by_key)))
        family,task,kind=key
        cases=by_key[key]
        allunique(r.group for r in cases) || error("Repeated diagnostic trial")
        witnesses=[(r.event,r.group,r.support,r.point,r.refs) for r in cases]
        id=response_digest(Any[2,game,window,segment,level,generator,family,task,kind,witnesses])
        dependencies=sort!(unique!(String[ref for r in cases for ref in r.refs]))
        positive=count(r->r.support,cases)
        push!(rules,(;id,family,task,kind,events=[r.event for r in cases],dependencies,positive,
                      negative=length(cases)-positive,admitted=2positive>length(cases)))
    end
    rules
end
