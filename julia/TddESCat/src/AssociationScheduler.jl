const EVIDENCE_INTERPRETATION = "bounded-event-effects-v1"

interpretation_work_id(event,kind,scope,reads) = semantic_hash([event,kind,scope,reads])

function register_evidence_obligation!(store, item; frozen=false)
    event = item.event
    event["completion"] == "confirmed" || error("Only confirmed events can enter the evidence ledger")
    record = Dict("event_ref"=>event["event_id"], "before_ref"=>event["before_ref"],
        "response_blob"=>event["response_blob"], "intervention_group"=>event["intervention_group"],
        "sequence"=>event["sequence"], "action"=>event["action"], "interpretation"=>EVIDENCE_INTERPRETATION,
        "qualification"=>event["action"]["id"] == 0 ? "reset_context" : frozen ? "evaluation_only" : "training")
    path = store_path(store, frozen ? "evaluation" : "learning", "obligations", event["event_id"] * ".json")
    if isfile(path)
        read_json(path) == record || error("Conflicting evidence obligation")
    else
        atomic_json(path, record)
    end
    return record
end

function learning_batch(pairs)
    inputs = [[pre.event["event_id"], post.event["event_id"], post.event["response_blob"]] for (pre,post) in pairs]
    allunique(getindex.(inputs,2)) || error("Repeated intervention in one learning batch")
    return Dict("evidence_snapshot_id"=>"snapshot-" * content_hash(JSON.json(inputs)), "inputs"=>inputs)
end

function learning_jobs(store)
    directory = store_path(store,"learning")
    isdir(directory) || return String[]
    return sort!(filter(path->isdir(path) && occursin(r"^job-\d{6,}$",basename(path)), readdir(directory;join=true));
        by=path->parse(Int,split(basename(path),'-')[2]))
end

function learning_assessment!(job, batch, result; complete=false, verify_only=false, fields...)
    path=joinpath(job,"assessment.json")
    row=merge(Dict("result"=>result,"evidence_snapshot_id"=>batch["evidence_snapshot_id"],"complete"=>complete),
        Dict(string(key)=>value for (key,value) in fields))
    if verify_only
        # An uncommitted assessment can constrain a replay, never supply
        # the answer. Preserve the original, including failures.
        compute_digest(read_json(path))==response_digest(row) ||
            error("Replayed assessment differs from the worker receipt")
        return nothing
    end
    return atomic_json(path,row)
end

function learning_dispositions(store)
    records_by_event = Dict{String,Dict}()
    for job in learning_jobs(store)
        isfile(joinpath(job,"batch.json")) || continue
        batch = read_json(joinpath(job,"batch.json"))
        observed = joinpath(job,"observations.json")
        facts = isfile(observed) ? read_json(observed) : Dict()
        dispositions = get(facts,"dispositions",Dict())
        indexed = get(facts,"indexed_questions",Dict())
        path = joinpath(job,"assessment.json")
        assessment = isfile(path) ? read_json(path) : Dict("result"=>"awaiting_worker", "complete"=>false)
        for (_,ref,_) in batch["inputs"]
            previous = get(records_by_event,ref,nothing)
            record = Dict("job"=>basename(job), "disposition"=>get(dispositions,ref,"pending_interpretation"),
                "result"=>assessment["result"], "complete"=>assessment["complete"],
                "termination_reason"=>get(assessment,"termination_reason",nothing),
                "fixed_point"=>get(assessment,"fixed_point",false),
                "needs_reinterpretation"=>(haskey(indexed,ref) || get(dispositions,ref,"pending_interpretation") != "compiled"))
            for k in ("interface_failures","role_questions")
                data=get(facts,k,nothing)
                (isnothing(data) || !haskey(data,ref)) && continue
                record[k]=data[ref]
                record["needs_reinterpretation"]=true
            end
            if !isnothing(previous) && previous["complete"]
                error("Completed intervention was scheduled again")
            end
            records_by_event[ref] = record
        end
    end
    directory = store_path(store,"learning","synthesis")
    if isdir(directory)
        work = Set{String}()
        for path in sort!(readdir(directory;join=true))
            endswith(path,".json") || continue
            for row in get(read_json(path),"reinterpretations",())
                if row["kind"]=="support_role_interpretation" && haskey(row,"bindings")
                    actual=[[name,semantic_hash(row["bindings"][name])] for name in sort!(collect(keys(row["bindings"])))]
                    actual==row["reads"] || error("Role reinterpretation changed its frozen witness")
                end
                row["work"] == interpretation_work_id(row["event"],row["kind"],row["scope"],row["reads"]) ||
                    error("Reinterpretation changed its semantic reads")
                row["work"] in work && continue
                push!(work,row["work"])
                record = get!(() -> Dict("result"=>"pending","complete"=>false),records_by_event,row["event"])
                push!(get!(Vector{Any},record,"reinterpretations"),row)
            end
        end
    end
    return records_by_event
end

function summarize_learning!(store)
    dispositions = learning_dispositions(store)
    events = Dict[]
    for kind in ("learning","evaluation")
        directory = store_path(store,kind,"obligations")
        isdir(directory) || continue
        for path in readdir(directory;join=true)
            row = read_json(path)
            ref = row["event_ref"]
            if row["qualification"] == "training"
                merge!(row, get(dispositions,ref,Dict("result"=>"pending","complete"=>false)))
            end
            push!(events,row)
        end
    end
    sort!(events;by=row->(row["intervention_group"],row["sequence"],row["event_ref"]))
    pending = [row["event_ref"] for row in events if row["qualification"] == "training" && !row["complete"]]
    atomic_json(store_path(store,"learning","dispositions.json"),Dict("events"=>events,"pending"=>pending))
    return pending
end

const PublicActionKey = NTuple{3,Int}

mutable struct ExperimentSchedule
    round::Int
    cursor::Int
    queue::Vector{PublicActionKey}
    deferred::Vector{PublicActionKey}
    prefixes::Dict{Tuple,Dict{Int,Tuple{Int,String}}}
    deferred_once::Bool
    receipts::Set{String}
end

ExperimentSchedule() = ExperimentSchedule(0,1,PublicActionKey[],PublicActionKey[],Dict(),false,Set{String}())
concrete_action(key::PublicActionKey) = key[1] == 6 ?
    Dict("id"=>key[1],"x"=>key[2],"y"=>key[3]) : Dict("id"=>key[1])

const PREFIX_HISTORY_VERSION = 2
prefix_action(id) = id isa Int && 1 <= id <= 5

function experiment_prefix_key(level,available,history,cell=nothing)
    # ACTION7 is still a legal standalone visit. Its receipt cannot supply a
    # prefix, nor can an empty suffix immediately after that receipt.
    settled_commands(history,1) || return nothing
    if isnothing(cell)
        suffix = settled_commands(history,2) ? (history[end-1],last(history)) : (last(history),)
    else
        known=qualified_history_read(cell)
        isnothing(known) && return nothing
        settled_commands(history,length(known.value)) || return nothing
        suffix=(known.definition,known.value)
    end
    return (PREFIX_HISTORY_VERSION,level,Tuple(sort(available)),suffix)
end

function check_prefix_duty(purpose,action)
    isnothing(purpose) && return
    get(purpose,:prefix_history_version,nothing)===PREFIX_HISTORY_VERSION &&
        prefix_action(action["id"]) && prefix_action(purpose.baseline["id"]) && purpose.baseline!=action ||
        error("Prefix comparison requires two ordinary non-isolated actions")
    suffix=purpose.prefix
    isempty(suffix) && error("No experiment prefix after an isolated receipt")
    if first(suffix) isa Integer
        1<=length(suffix)<=2 && all(guard_command,suffix) ||
            error("Isolated action entered an experiment suffix")
    else
        # A typed cell contains either action keys or (key, receipt) pairs.
        all(last(suffix)) do entry
            key=first(entry) isa Tuple ? first(entry) : entry
            guard_command(first(key))
        end || error("Isolated action entered a declared experiment history")
    end
    return nothing
end

function record_experiment_prefix!(schedule,level,available,history,action,event;cell=nothing)
    id = action["id"]
    prefix_action(id) || return nothing
    key = experiment_prefix_key(level,available,history,cell)
    isnothing(key) && return nothing
    past = get!(Dict{Int,Tuple{Int,String}},schedule.prefixes,key)
    count,first_seen = get(past,id,(0,event))
    past[id] = (count+1,first_seen)
    return nothing
end

function prefix_probe(schedule,prefix,past,baseline,preferred;independent=false)
    baseline_count, baseline_event = past[baseline]
    obligation = (;prefix_history_version=PREFIX_HISTORY_VERSION,prefix=last(prefix),baseline=concrete_action((baseline,-1,-1)),
        previous_experiments=first(get(past,preferred,(0,""))),
        baseline_experiments=baseline_count,baseline_event)
    return (;round=schedule.round,cursor=schedule.cursor,action=concrete_action((preferred,-1,-1)),
        obligation,independent)
end

function mixed_prefix_experiments(schedule,level,available,history;cell=nothing)
    6 in available || return NamedTuple[]
    prefix = experiment_prefix_key(level,available,history,cell)
    past = get(schedule.prefixes,prefix,nothing)
    isnothing(past) && return NamedTuple[]
    tried = [id for id in available if prefix_action(id) && haskey(past,id)]
    isempty(tried) && return NamedTuple[]
    untried = [id for id in available if prefix_action(id) && !haskey(past,id)]
    isempty(untried) && return NamedTuple[]
    baseline = argmax(id->(first(past[id]),-id),tried)
    return NamedTuple[prefix_probe(schedule,prefix,past,baseline,id;independent=true) for id in sort(untried)]
end

mixed_prefix_experiment(schedule,level,available,history) = first_offer(mixed_prefix_experiments(schedule,level,available,history))

function scheduled_experiments(schedule, ranked, available, before_ref;level=nothing,history=Int[],cell=nothing)
    isempty(available) && return NamedTuple[]
    queue,round,cursor = schedule.queue,schedule.round,schedule.cursor
    skipped = PublicActionKey[]
    while cursor <= length(queue) && first(queue[cursor]) ∉ available
        push!(skipped,queue[cursor])
        cursor += 1
    end
    fresh = cursor > length(queue)
    if fresh
        deferred = filter(key->first(key) in available,schedule.deferred)
        initial = PublicActionKey[action_key(item.action) for item in ranked if item.action["id"] in available]
        clicks = 6 in available ? PublicActionKey[(6,x,y) for y in 0:63 for x in 0:63] : PublicActionKey[]
        primitives = PublicActionKey[(id,-1,-1) for id in available if id != 6]
        queue = unique!([deferred;initial;primitives;clicks])
        round += 1
        cursor = 1
    end
    key = queue[cursor]
    preview = (;origin=before_ref,round,cursor,queue=fresh ? queue : nothing,skipped)
    prefix = experiment_prefix_key(level,available,history,cell)
    offers = NamedTuple[]
    past = get(schedule.prefixes,prefix,nothing)
    if !schedule.deferred_once && prefix_action(first(key)) && !isnothing(past)
        alternatives = [action for action in available if prefix_action(action)]
        visits(action) = first(get(past,action,(0,"")))
        preferred = argmin(action->(visits(action),action),alternatives)
        if visits(preferred) < visits(first(key))
            for id in alternatives
                visits(id)<visits(first(key)) || continue
                push!(offers,merge(prefix_probe(schedule,prefix,past,first(key),id),(;round,cursor,preview)))
            end
        end
    end
    return push!(offers,(;round,cursor,action=concrete_action(key),preview))
end

select_experiment!(schedule, store, ranked, available, before_ref;kwargs...) =
    first_offer(scheduled_experiments(schedule,ranked,available,before_ref;kwargs...))

function experiment_event(store,ref)
    event=read_json(store_path(store,"events",ref*".json"))
    event["event_id"]==ref && event["completion"]=="confirmed" || error("Experiment lost a confirmed source")
    return event
end

function experiment_entry(store,event)
    observation=validate_response(read_blob(store,event["response_blob"]),event["version_refs"]["game"],
        event["intervention_group"],event["action"])
    return (;event,observation)
end

function receipt_action_history(read_event,before,width;eligible=nothing)
    actions=Int[]
    reads=String[]
    for _ in 1:width
        isnothing(before) && break
        row=read_event(before)
        id=row["action"]["id"]
        !isnothing(eligible) && !eligible(row) && break
        pushfirst!(actions,id)
        pushfirst!(reads,before)
        id==0 && break
        before=row["before_ref"]
    end
    return (;value=Tuple(actions),reads)
end

function primitive_experiment_history(store,before)
    function eligible(row)
        id=row["action"]["id"]
        guard_command(id) || return false
        prior=experiment_entry(store,experiment_event(store,row["before_ref"])).observation
        current=experiment_entry(store,row).observation
        return receipt_query_boundary(prior,current).history==:continuous
    end
    return receipt_action_history(ref->experiment_event(store,ref),before,2;eligible)
end

function check_prefix_sources(store,before,reads)
    # Even for typed histories walk the receipt chain. A list that omits
    # ACTION7 but resumes behind it is not contiguous.
    isempty(reads) && error("No settled experiment prefix")
    for ref in Iterators.reverse(reads)
        ref==before || error("Experiment history skipped a receipt")
        row=experiment_event(store,ref)
        guard_command(row["action"]["id"]) || error("Isolated receipt in experiment history")
        before=row["before_ref"]
    end
end

function freeze_prefix_responses(store,agenda,experiment,item,obs,before;cell=nothing)
    queries=Dict{String,NamedTuple}()
    isnothing(experiment) && return queries
    state=qualified_history_read(cell)
    for d in experiment.duties
        purpose=get(d.proposal,:obligation,nothing)
        isnothing(purpose) && continue
        check_prefix_duty(purpose,item.action)
        baseline=experiment_event(store,purpose.baseline_event)
        baseline_before=baseline["before_ref"]
        source=experiment_entry(store,experiment_event(store,baseline_before)).observation
        level,available=obs.levels_completed,sort(obs.available_actions)
        baseline["action"]==purpose.baseline && purpose.baseline!=item.action &&
            obs.game_id==source.game_id && level==source.levels_completed && available==sort(source.available_actions) &&
            purpose.baseline["id"] in available && item.action["id"] in available ||
            error("Prefix experiment uses a different legal input domain")
        baseline_context,context=relation_context(source),relation_context(obs)
        left,right,history_scope=if isnothing(state)
            primitive_experiment_history(store,baseline_before),primitive_experiment_history(store,before),
                (;kind=:action_suffix,width=2)
        else
            index=findfirst(s->relation_ref(s)==purpose.baseline_event,agenda.samples)
            isnothing(index) && error("Prefix experiment lost its original qualified history")
            prior=public_history_cell(agenda,baseline_context,agenda.samples[index].preceding;scope=state.scope)
            merge(prior,(value=(prior.definition,prior.value),)),merge(state,(value=(state.definition,state.value),)),
                (;kind=:declared_history,state.definition,state.scope.width,state.scope.receipts)
        end
        check_prefix_sources(store,baseline_before,left.reads)
        check_prefix_sources(store,before,right.reads)
        left.value==purpose.prefix==right.value || error("Prefix experiment changed its frozen history")
        reads=unique([purpose.baseline_event,baseline_before,before,left.reads...,right.reads...])
        queries[d.question]=(;kind=:prefix_contrast_response,window=:ordered_receipts,question=d.question,
            prefix_history_version=PREFIX_HISTORY_VERSION,
            before,baseline_before,purpose.baseline_event,purpose.baseline,action=item.action,purpose.prefix,
            level,available,context,baseline_context,history_scope,baseline_history=left.reads,current_history=right.reads,reads)
    end
    return queries
end

function prefix_response_readings(store,contracts,pattern;endpoint_view=nothing)
    answers=Dict{String,NamedTuple}()
    for c in contracts
        q=get(c,:public_query,nothing)
        !isnothing(q) && q.kind==:prefix_contrast_response || continue
        pattern.before==q.before && q.question==c.question && c.action==q.action ||
            error("Prefix experiment settled a different intervention")
        check_prefix_duty(q,c.action)
        check_prefix_sources(store,q.baseline_before,q.baseline_history)
        check_prefix_sources(store,q.before,q.current_history)
        source=experiment_entry(store,experiment_event(store,q.baseline_event))
        prior=experiment_entry(store,experiment_event(store,q.baseline_before))
        source.event["action"]==q.baseline && source.event["before_ref"]==q.baseline_before &&
            relation_context(prior.observation)==q.baseline_context || error("Prefix experiment changed its source receipt")
        answers[q.question]=(;baseline=receipt_window_counts(receipt_pattern(prior,source);include_edits=true),
            response=receipt_window_counts(pattern;include_edits=true,endpoint_view),same_public_input=q.context==q.baseline_context)
    end
    return answers
end

function record_experiment_service!(schedule, store, item, event)
    event["action"] == item.action || error("Experiment receipt differs from the selected obligation")
    path = store_path(store,"experiments","service-" * event["event_id"] * ".json")
    if isfile(path)
        read_json(path)["action"] == item.action || error("Conflicting experiment replay")
    end
    duties = get(item,:duties,[(;question=nothing,proposal=item)])
    candidates = [d.proposal for d in duties]
    all(p->p.action==item.action,candidates) || error("A shared experiment belongs to another command")
    for p in candidates
        check_prefix_duty(get(p,:obligation,nothing),item.action)
    end
    event["event_id"] in schedule.receipts && return nothing
    queued=findfirst(p->!get(p,:independent,false) && isnothing(get(p,:obligation,nothing)),candidates)
    deferred=findfirst(p->!get(p,:independent,false),candidates)
    owner=!isnothing(queued) ? candidates[queued] : isnothing(deferred) ? item : candidates[deferred]
    preview = get(owner,:preview,nothing)
    if !isnothing(preview)
        event["before_ref"] == preview.origin || error("Experiment preview is stale")
        if !isnothing(preview.queue)
            schedule.queue = preview.queue
            filter!(key->key ∉ preview.queue,schedule.deferred)
            atomic_json(store_path(store,"experiments","round-" * string(preview.round) * ".json"),
                Dict("round"=>preview.round,"before_ref"=>preview.origin,"obligations"=>preview.queue))
        end
        schedule.cursor,schedule.round = preview.cursor,preview.round
        if !isempty(preview.skipped)
            unique!(append!(schedule.deferred,preview.skipped))
            atomic_json(store_path(store,"experiments","blocked-" * preview.origin * "-" * string(preview.round) * ".json"),
                Dict("before_ref"=>preview.origin,"round"=>preview.round,"obligations"=>preview.skipped,"reason"=>"action_unavailable"))
        end
    end
    obligation = get(owner,:obligation,nothing)
    independent = get(owner,:independent,false)
    settlement=Dict("event_ref"=>event["event_id"],"before_ref"=>event["before_ref"],"action"=>item.action,
        "round"=>owner.round,"cursor"=>owner.cursor,"prefix_obligation"=>obligation,"independent"=>independent,
        "questions"=>[(;d.question,obligation=get(d.proposal,:obligation,nothing)) for d in duties])
    if isfile(path)
        stored=read_json(path)
        haskey(stored,"questions") && stored!=parse_json(JSON.json(settlement)) && error("Conflicting shared experiment receipt")
    end
    atomic_json(path,settlement)
    push!(schedule.receipts,event["event_id"])
    independent && return nothing
    if isnothing(obligation)
        schedule.cursor += 1
        schedule.deferred_once = false
    else
        schedule.deferred_once = true
    end
end
