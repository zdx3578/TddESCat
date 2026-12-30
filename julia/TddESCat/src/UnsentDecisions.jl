function check_revision_withdrawal(cause,decision)
    cause["reason"]=="revision_input" || return
    source=cause["previous"]
    rows=filter(c->c["question"]==cause["question"],decision["question_contracts"])
    length(rows)==1 || error("Missing or duplicated companion revision")
    c=only(rows)
    length(cause)==5 && c["source"]=="relation" && c["reason"]=="revise_failed_trace" && isempty(c["queries"]) &&
        c["revision_input"]==last(c["subject"])["event"]==source && cause["current"]===nothing &&
        cause["excluded"]==[source] || error("Withdrawal differs from the original failed attempt")
end

# Only a ticket that has never reached the durable command ledger can
# be taken back. The slot stays at this exact predecessor and sequence.
function unsent_revisions(rec)
    id=command_id(rec.next_sequence)
    path=store_path(rec.store,"learning","unsent","revisions",id)
    records=Any[]
    isdir(path) || return records
    seen=Set{String}()
    for name in sort!(filter(n->endswith(n,".json"),readdir(path)))
        row=read_json(joinpath(path,name))
        blob=row["decision"]
        name==command_id(length(records)+1)*".json" && row["version"]==1 &&
            row["slot"]==id && row["before"]==rec.before_ref && row["sent"]===false && blob ∉ seen ||
            error("Invalid unsent decision chain")
        previous=parse_json(String(read_blob(rec.store,blob)))
        previous["command_id"]==id && previous["before_ref"]==rec.before_ref &&
            previous["action"]==row["action"] && get(previous,"unsent_revisions",[])==records ||
            error("Changed unsent decision")
        check_revision_withdrawal(row["cause"],previous)
        push!(seen,blob)
        push!(records,row)
    end
    records
end

function live_revision(rec,index,failure)
    isnothing(failure) && return true
    failure.event in index.invalid && return false
    # The in-memory index can predate an unsent revision after recovery.
    !any(unsent_revisions(rec)) do row
        c=row["cause"]
        c["reason"]=="revision_input" && c["previous"]==failure.event
    end
end

function revision_rights(rec,state,ticket,prediction)
    rights=NamedTuple[]
    task=get(ticket.decision_record,"public_relation_task",nothing)
    for c in ticket.arbitration.contracts
        source=companion_revision(c,task)
        hasproperty(c,:revision_input) == !isnothing(source) || error("Changed failure revision ownership")
        isnothing(source) && continue
        c.revision_input==source && c.before_ref==rec.before_ref && c.action==ticket.item.action &&
            c.question in ticket.arbitration.served && last(c.subject)==state.relations.restart &&
            0 < get(rec.sequence_by_event,source,0) < rec.sequence_by_event[rec.before_ref] &&
            !isnothing(prediction) && prediction.before_ref==rec.before_ref &&
            prediction.payload["action"]==c.action && prediction.payload["predicted_values"]["question-" * c.question]==c &&
            count(==(source),prediction.payload["event_reads"])==1 && ticket.read_events==prediction.payload["event_reads"] ||
            error("Companion revision lost its confirmed failure or prediction")
        valid=live_revision(rec,state.knowledge.dependencies,state.relations.restart)
        push!(rights,(;reason=:revision_input,c.question,previous=source,
            current=valid ? source : nothing,excluded=valid ? String[] : [source]))
    end
    rights
end

function archive_unissued!(rec,entry,ticket,change)
    # The caller owns the same reentrant lock as prepare_command and transact!.
    slot=command_id(rec.next_sequence)
    before=rec.before_ref
    record=ticket.decision_record
    !rec.frozen && before==ticket.before==entry.event["event_id"]==record["before_ref"] &&
        record["command_id"]==slot && !ispath(store_path(rec.store,"commands",slot*".json")) &&
        !ispath(store_path(rec.store,"attempts",slot*".json")) ||
        error("Cannot replace an uncertain or issued command")
    bytes=read(store_path(rec.store,"decisions",slot*".json"))
    content_hash(bytes)==ticket.decision_sha256 || error("Unsent seal mismatch")
    decision=parse_json(String(copy(bytes)))
    prior=unsent_revisions(rec)
    action=ticket.item.action
    decision["command_id"]==slot && decision["before_ref"]==before && decision["action"]==action &&
        get(decision,"unsent_revisions",[])==prior || error("Crossed unsent decision")
    cause=parse_json(JSON.json(change))
    all(r->r["cause"]!=cause,prior) || error("Reinserted expired qualification")
    check_revision_withdrawal(cause,decision)
    if change.reason===:generated_sources
        proof=decision["generated_route"]
        change.previous==proof["scope"]==semantic_hash(proof["reads"]) &&
            !isempty(change.excluded) && issubset(change.excluded,proof["reads"]) &&
            change.current==semantic_hash(setdiff(proof["reads"],change.excluded)) ||
            error("Withdrawn evidence outside a generated route")
    elseif change.reason===:response_sources
        scope=decision["adjacent_effect"]["operational"]["scope"]
        change.previous==scope["version"] && all(in(scope["roots"]),change.excluded) ||
            error("Withdrawn sources do not belong to this ticket")
    end
    seal=write_blob(rec.store,bytes)
    row=(;version=1,slot,before,action,decision=seal,cause,sent=false)
    path=store_path(rec.store,"learning","unsent","revisions",slot,command_id(length(prior)+1)*".json")
    ispath(path) && error("Unsent record already exists")
    atomic_json(path,row)
    (;withdrawal=row)
end

function membership_change(state,record;include_valid=false)
    journal=get(state,:membership,nothing)
    isnothing(journal) && return nothing
    service=active_member_service()
    isnothing(service) && return nothing
    service.learning.journal===journal || error("Crossed membership journal")
    ballot=record["member_observer"]
    active=only(journal.active)
    ballot.seal==active.seal && ballot.samples==active.samples || error("Changed membership seal")
    check_member_sources!(service)
    methods=issued_member_methods(service)
    !include_valid && methods==ballot.methods && return nothing
    (;reason=:member_methods,previous=semantic_hash(ballot.methods),current=semantic_hash(methods),methods)
end

function dispatch_claimed_action!(rec,entry,state,ticket,prediction,config;discovery=nothing)
    lock(rec.mutex)
    try
        # No other owner may send, close or reset during this last check.
        id=command_id(rec.next_sequence)
        rec.before_ref==entry.event["event_id"]==ticket.before && !rec.frozen &&
            (rec.observation===entry.observation ||
            all(k->getfield(rec.observation,k)==getfield(entry.observation,k),fieldnames(PublicObservation))) &&
            ticket.decision_record["command_id"]==id &&
            !ispath(store_path(rec.store,"commands",id*".json")) ||
            error("Intervening or uncertain public command")
        revisions=revision_rights(rec,state,ticket,prediction)
        if !isnothing(LIVE_AUTHORITY[])
            review=review_ticket(rec,entry,state,ticket,revisions)
            isnothing(review.change) || return archive_unissued!(rec,entry,ticket,review.change)
            return Base.ScopedValues.with(NATIVE_PERMISSION=>review) do
                authorize_and_issue!(rec,entry,state,ticket,prediction,config;discovery)
            end
        end
        change=V22Transfer.revision(state.knowledge,entry,ticket.decision_record)
        isnothing(change) || return archive_unissued!(rec,entry,ticket,change)
        change=GeneratedRoutes.revision(state.knowledge,entry,ticket.decision_record)
        isnothing(change) || return archive_unissued!(rec,entry,ticket,change)
        change=membership_change(state,ticket.decision_record)
        isnothing(change) || return archive_unissued!(rec,entry,ticket,change)
        for right in revisions
            isnothing(right.current) && return archive_unissued!(rec,entry,ticket,right)
        end
        authorize_and_issue!(rec,entry,state,ticket,prediction,config;discovery)
    finally
        unlock(rec.mutex)
    end
end
