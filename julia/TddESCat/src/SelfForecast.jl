# An advisory prediction has no authority to grant or withdraw an action.
# Each rule is local to an action family, a level and a committed generator.
include("SelfWitnesses.jl")
const SELF_FORECAST_VERSION = 2
const SELF_TESTS = ("wrong_write", "missed_change", "ordered_path", "bound_members", "empty_expansion")

function self_scope(record,level;version=1)
    domain=get(record,"operational_domain",nothing)
    work=isnothing(domain) ? nothing : (
        tested=get(response_field(domain,:counts),"tested_members",0),
        offered=length(response_field(domain,:offers)),probes=length(response_field(domain,:probes)))
    (;version,before=record["before_ref"],command=record["command_id"],
        action=record["action"]["id"],level,work)
end

function forecast_application(base,epoch,manifest,load,active,invalid)
    progress=manifest["cognitive_progress"]
    manifest["event"]==base.before || error("Stale self-forecast checkpoint")
    head=get(manifest,"self_diagnosis",nothing)
    ref=isnothing(head) ? nothing : head["record"]
    inactive(status)=(;base...,epoch,record=ref,status,generator=nothing,excluded=String[],rules=NamedTuple[])
    isempty(progress["open"]) || return inactive("pending")
    isnothing(ref) && return inactive("untrained")
    record=load(ref)
    model=get(record,"self_forecast",nothing)
    isnothing(model) && return inactive("unavailable")
    record["id"]==head["window"] && record["phase"]=="settled" && !record["frozen"] &&
        isempty(record["cognition"]["open"]) && model["version"]===base.version &&
        model["window"]==head["window"] && model["through"]==record["end_step"] &&
        model["through"]<=progress["counts"]["N"] && record["source_sequence"]<=manifest["sequence"] ||
        error("Uncommitted self-forecast")
    model["segment"]==manifest["sequence"]-progress["counts"]["N"] &&
        model["level"]==base.level || return inactive("changed_scope")
    base.version==2 && progress["counts"]["N"]-model["through"]>=PUBLIC_DIAGNOSIS_INTERVAL &&
        return inactive("expired")
    parent=active()
    model["generator"]==parent || return inactive("changed_generator")
    isdisjoint(model["sources"],invalid) && isdisjoint(model["groups"],invalid) || return inactive("withdrawn")
    rules=[(;task=r["task"],rule=r["id"],warn=r["warn"])
        for r in model["rules"] if r["action"]==base.action]
    (;base...,epoch,record=ref,status="read",generator=parent,excluded=model["groups"],rules)
end

function bind_self_forecast!(record,session,store,epoch,state,obs)
    version=get(session,"self_forecast_version",0)
    version===0 && return
    version in (1,2) && version isa Int || error("Invalid self-forecast version")
    base=self_scope(record,obs.levels_completed;version)
    if isnothing(epoch)
        # An isolated action during pending work cannot read that open window.
        offline=(;base...,epoch,record=nothing,status="interleaved",
            generator=nothing,excluded=String[],rules=NamedTuple[])
        record["self_application"]=version==1 ? offline : self_gap_application(offline,record,nothing,nothing,nothing,())
        return
    end
    load(ref)=parse_json(String(read_blob(store,ref)))
    invalid=state.knowledge.dependencies.invalid
    active()=active_lineage(load,state.generator,state.confirmations.seen,invalid,obs.game_id).generator.definition
    model=nothing
    function committed(ref)
        window=load(ref)
        model=get(window,"self_forecast",nothing)
        window
    end
    view=forecast_application(base,epoch,load(epoch),committed,active,invalid)
    record["self_application"]=version==1 ? view :
        self_gap_application(view,record,model,active,state.confirmations.seen,invalid)
    nothing
end

function settle_self_forecast(readout,check)
    src=get(check,"source_independence",nothing)
    group=response_field(something(src,(;)),:group)
    due=String[]
    failures=String[]
    function measure(name,failed)
        push!(due,name)
        failed && push!(failures,name)
    end
    receipt=get(check,"adjacent_effect",nothing)
    if !isnothing(receipt) && response_field(receipt,:status)=="settled"
        response_field(receipt,:predicted)>0 && measure("wrong_write",response_field(receipt,:wrong)>0)
        response_field(receipt,:changed)>0 && measure("missed_change",response_field(receipt,:missed)>0)
        ordered=response_field(receipt,:ordered)
        response_field(ordered,:status) in (:scored,"scored") &&
            measure("ordered_path",!response_field(ordered,:exact))
        members=response_field(receipt,:operational)
        !isempty(members) && all(r->response_field(r,:hit) isa Bool,members) &&
            measure("bound_members",any(r->!response_field(r,:hit),members))
        work=response_field(readout,:work)
        if !isnothing(work) && response_field(work,:tested)>0
            # An empty proposal set is a measurable yield failure, without
            # assuming that the negative information has no future value.
            measure("empty_expansion",iszero(response_field(work,:offered)+response_field(work,:probes)))
        end
    end
    rows=NamedTuple[]
    for task in due
        rules=filter(r->response_field(r,:task)==task,response_field(readout,:rules))
        rule=isempty(rules) ? nothing : only(rules)
        eligible=response_field(readout,:status)=="read" && !isnothing(group) &&
            group ∉ response_field(readout,:excluded)
        warn=isnothing(rule) ? nothing : response_field(rule,:warn)
        failed=task in failures
        outcome=!eligible ? "unscored" : warn===true ? (failed ? "hit" : "false_alarm") :
            failed ? "miss" : isnothing(warn) ? "unpredicted" : "clear"
        push!(rows,(;task,failed,outcome))
    end
    version=response_field(readout,:version)
    result=(;version,record=response_field(readout,:record),group,rows)
    if version===1
        isnothing(response_field(readout,:candidates)) && isnothing(response_field(readout,:baseline)) ||
            error("Legacy forecast contains an unregistered challenge")
        return result
    end
    version===2 && response_field(readout,:control)===false || error("Invalid advisory diagnostic")
    (;result...,trials=self_gap_trials(readout,check,group,rows))
end

function self_forecast_rules(rows,game,window,segment,level,generator,through)
    # Use one vote per confirmation group. A group fails when any of its
    # obligations fails. Compare only like obligations over the same domain.
    samples=Dict{Tuple{Int,String},Dict{String,Bool}}()
    sources=String[]
    for row in rows
        isempty(row.results) && continue
        push!(sources,row.event)
        for item in row.results
            key=(row.action,String(item["task"]))
            votes=get!(samples,key,Dict{String,Bool}())
            votes[row.group]=get(votes,row.group,false) || item["failed"]
        end
    end
    alternatives=NamedTuple[]
    pairs=sort!(collect(keys(samples)))
    for (action,task) in pairs
        votes=samples[(action,task)]
        for prediction in (false,true)
            groups=sort!([key for (key,fail) in votes if fail==prediction])
            isempty(groups) && continue
            push!(alternatives,(;scope=action,kind=task,groups,domains=[task],ready=true,
                pressure=true,missing=false,prediction))
        end
    end
    order,_=residual_request_order(alternatives)
    rules=NamedTuple[]
    index=1
    for (action,task) in pairs
        first=alternatives[order[index]]
        first.scope==action && first.kind==task || error("Mixed self-forecast obligations")
        votes=samples[(action,task)]
        n=length(votes)
        k=length(first.groups)
        index+=1+(k<n)
        warn=2*k==n ? nothing : first.prediction
        groups=sort!(collect(keys(votes)))
        failed=filter(g->votes[g],groups)
        id=content_hash(codeunits(JSON.json(Any[1,game,window,segment,level,generator,action,task,groups,failed])))
        push!(rules,(;id,action,task,groups,failed,warn))
    end
    groups=sort!(unique!(String[g for r in rules for g in r.groups]))
    (;version=1,window,segment,level,generator,through,sources,groups,rules)
end

function self_forecast_publication(record,observations,groups,invalid,generator;version=1)
    # The source cut excludes resets, a previous level, withdrawn evidence and
    # unfinished work. An unknown observation supplies neither a win nor a loss.
    n=record.end_step
    (record.phase=="settled" && !record.final && !record.frozen && isempty(record.cognition.open) &&
        n>0 && n%PUBLIC_DIAGNOSIS_INTERVAL==0 && !isempty(record.interventions)) || return nothing
    segment=record.source_sequence-n
    level=last(record.interventions).public_observation.after["levels_completed"]
    rows=NamedTuple[]
    for (i,item) in enumerate(record.interventions)
        item.sequence==record.start_step+i-1+segment || continue
        item.public_observation.before["levels_completed"]==level==item.public_observation.after["levels_completed"] || continue
        item.verdict in ("L","R","F") && !isnothing(item.check) && item.event ∉ invalid || continue
        group=confirmation_group(groups,item.event)
        isnothing(group) && continue
        group ∉ invalid || continue
        evidence=observations[item.event]
        evidence["group"]==group || error("Detached self-forecast group")
        get(evidence,"version",1)===version || error("Mixed self-forecast protocols")
        trials=version==1 ? () : filter(evidence["trials"]) do trial
            c=trial["candidate"]
            isdisjoint(c["reads"],invalid) && isdisjoint(c["origins"],invalid)
        end
        push!(rows,(;item.event,action=item.action["id"],group,results=evidence["rows"],trials))
    end
    model=self_forecast_rules(rows,record.game,record.id,segment,level,generator,n)
    version===1 && return model
    version===2 || error("Unsupported self-forecast publication")
    challenges=self_gap_publication(rows,record.game,record.id,segment,level,generator)
    (;model...,version,challenges)
end
