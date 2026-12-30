# Public storage and HTTP remain at the evidence boundary. GAP owns the
# live prefix, proposal, withdrawal set and one outstanding permission.
# An offline verifier, a frozen evaluation or collection has no such right.
const LIVE_AUTHORITY=Base.ScopedValues.ScopedValue{Any}(nothing)
const NATIVE_PERMISSION=Base.ScopedValues.ScopedValue{Any}(nothing)

# Strings in distinct fields need only equality. Preserve all bits of a
# content address; non-address names (including event ids) use a separate tag.
authority_id(::Nothing)=0
function authority_id(s::AbstractString)
    tagged=occursin(r"^[a-f0-9]{64}\z",s) ? "1"*s : "2"*content_hash(s)
    parse(BigInt,tagged;base=16)
end

function authority_request(mode,rows)
    w=NativeActionCategory.CHANNEL[]
    !isnothing(w) && !isempty(rows) || error("Missing native command authority")
    widths=AdjacentEffects.ACTION_AUTHORITY_WIDTHS
    mode isa Int && 1<=mode<=length(widths) && all(r->length(r)==widths[mode],rows) ||
        error("Invalid authority row for mode $mode")
    request=IOBuffer()
    op=findfirst(==("authority"),AdjacentEffects.ACTION_OPERATIONS)
    println(request,length(rows))
    println(request,mode)
    println(request,join(Iterators.flatten(rows),' '))
    # A concurrent math request may be in the same channel. Hold its
    # reentrant lock until this particular sequence has been captured.
    lock(w.kernel.guard) do
        before=w.kernel.traffic[op]
        reply=NativeActionCategory.exchange(w,request,"authority")
        # The mode written above and this delta are in one critical section.
        # Account for a completed refusal before interpreting the verdict.
        amounts=w.kernel.traffic[op] .- before
        modes=w.kernel.authority_traffic
        modes[mode]=get(modes,mode,(0,0,0,0)) .+ amounts
        !isempty(reply) && first(reply)!=0 || error("Native authority refused mode $mode: $reply")
        (;reply,sequence=w.kernel.sequence,session=w.kernel.session)
    end
end

function authority_command(command,prior)
    seq=command["sequence"]
    command["command_id"]==command_id(seq) || error("Rebound authority command")
    before=authority_id(command["before_ref"])
    response=authority_id(prior)
    if command["completion"]=="explicit_rejection"
        return (seq,before,response,0,0,-1,-1,-1)
    elseif command["kind"]=="open_scorecard"
        return (seq,before,response,0,0,8,-1,-1)
    end
    is_action_command(command) || error("Closed public session cannot sign")
    key=action_key(action_from_request(command))
    if first(key)==0
        command["kind"]=="reset" || error("Disguised reset")
        return (seq,before,response,0,0,key...)
    end
    stamp=command["dispatch"]
    command["kind"]=="action" && stamp["before_response"]==prior ||
        error("Stale command authorization source")
    (seq,before,response,authority_id(stamp["decision_sha256"]),authority_id(stamp["prediction_sha256"]),key...)
end

function authority_receipt(command,prior)
    row=authority_command(command,prior)
    completion=command["completion"]
    if completion=="confirmed"
        is_action_command(command) || return (row...,1,0,0)
        return (row...,1,authority_id(command["event_id"]),authority_id(command["response_blob"]))
    end
    completion in ("sent","outcome_unknown","explicit_rejection") || error("Unresolved public preparation")
    (row...,completion=="explicit_rejection" ? 2 : 0,0,0)
end

authority_read_version(c,v)=c.reason===:revision_input ? semantic_hash(["revision_input",c.question,v]) : v

function authority_right(c)
    if c.reason===:member_methods
        return (1,1,authority_id(c.previous),authority_id(c.current),0,0,0)
    elseif c.reason in (:generated_sources,:revision_input)
        return (5,1,authority_id(authority_read_version(c,c.previous)),authority_id(authority_read_version(c,c.current)),0,0,0)
    elseif c.reason===:transfer_sources
        return (4,1,authority_id(c.previous),authority_id(c.current),0,0,0)
    elseif c.reason===:grant
        return (2,authority_id(c.scope),authority_id(c.previous),authority_id(c.current),0,0,0)
    elseif c.reason===:response_sources
        return (3,c.prior_count+1,authority_id(c.previous),authority_id(c.current),
            c.prior_count,c.current_count,length(c.excluded))
    end
    error("Unknown right")
end

function recovered_right(row)
    c=row["cause"]
    right=authority_right((;reason=Symbol(c["reason"]),previous=c["previous"],current=c["current"],
        question=get(c,"question",nothing),
        scope=get(c,"scope",nothing),prior_count=get(c,"prior_count",0),
        current_count=get(c,"current_count",0),excluded=get(c,"excluded",())))
    (parse(Int,row["slot"][2:end]),authority_id(row["before"]),authority_id(row["decision"]),right...)
end

# A preflight rejection has no decision or predicted outcome. Store its
# exact grant, owner and observed replacement separately from unsent tickets.
screen_path(store,slot)=store_path(store,"learning","authority","screened",slot*".json")

function prior_screening(rec)
    slot=command_id(rec.next_sequence)
    path=screen_path(rec.store,slot)
    isfile(path) || return Any[]
    record=read_json(path)
    record["version"]==1 && record["slot"]==slot && !isempty(record["grants"]) ||
        error("Invalid preflight rejection record")
    for g in record["grants"]
        g["before"]==rec.before_ref && g["sequence"]>0 && g["session"]>0 ||
            error("Preflight crossed the public prefix")
    end
    record["grants"]
end

function screened_command(slot,before,scope,grant,current)
    (slot,authority_id(before),authority_id(scope),authority_id(grant),authority_id(current))
end

function restore_screening!(rec)
    records=prior_screening(rec)
    isempty(records) && return
    rows=[screened_command(rec.next_sequence,g["before"],g["scope"],g["grant"],g["current"]) for g in records]
    verdict=authority_request(9,rows)
    verdict.reply==[9,rec.next_sequence,eachindex(rows)...] || error("Unverified early withdrawal")
    nothing
end

function screen_control_grants!(pending,rec,index,grants,frozen)
    before=rec.before_ref
    if frozen
        isnothing(LIVE_AUTHORITY[]) || error("Frozen trial with live grant authority")
        changed=false
        for (scope,grant) in grants
            live=active_control_grant(index,scope)
            !isnothing(live) && live.id==grant && continue
            stale=(;before,scope,grant)
            stale in pending && error("Repeated frozen withdrawal")
            push!(pending,stale)
            changed=true
        end
        return changed
    end
    LIVE_AUTHORITY[]===rec && !rec.frozen || error("No active owner of grant screening")
    empty!(pending)
    previous=prior_screening(rec)
    for g in previous
        push!(pending,(;before,scope=g["scope"],grant=g["grant"]))
    end
    isempty(grants) && return false
    current=map(grants) do (scope,_)
        live=active_control_grant(index,scope)
        isnothing(live) ? nothing : live.id
    end
    rows=[screened_command(rec.next_sequence,before,s,g,c) for ((s,g),c) in zip(grants,current)]
    answer=authority_request(9,rows)
    answer.reply[1:2]==[9,rec.next_sequence] || error("Missing grant screen")
    rejected=answer.reply[3:end]
    isempty(rejected) && return false
    allunique(rejected) && issorted(rejected) && all(in(eachindex(grants)),rejected) ||
        error("Foreign preflight rejection")
    sealed=Any[previous...]
    for i in rejected
        scope,grant=grants[i]
        stale=(;before,scope,grant)
        push!(pending,stale)
        push!(sealed,(;stale...,current=current[i],answer.session,answer.sequence))
    end
    slot=command_id(rec.next_sequence)
    atomic_json(screen_path(rec.store,slot),(;version=1,slot,grants=sealed))
    true
end

# A confirmed receipt can be durable while the process dies before the
# authority acknowledges it. Only this single tail can lack a close record.
function checked_authority_tail(store,command,prior,final,sent,ordinary)
    slot=command["command_id"]
    p=read_json(store_path(store,"learning","authority","issued",slot*".json"))
    seal=get(command,"dispatch",nothing)
    screen=screen_path(store,slot)
    get(p,"screened",nothing)==(isfile(screen) ? content_hash(read(screen)) : nothing) ||
        error("Changed preflight revocations")
    boot=read_json(store_path(store,"learning","authority","sessions",string(p["session"])*".json"))
    boot["session"]==p["session"] && boot["version"]==1 && boot["reply"][2]<=command["sequence"] &&
        0<boot["sequence"]<p["freeze"] || error("Unbound issue session")
    p["version"]==1 && p["slot"]==slot && p["before_response"]==prior &&
        p["request"]==command["request_sha256"] && p["before"]==command["before_ref"] &&
        p["command"]==collect(action_key(action_from_request(command))) &&
        p["decision_sha256"]==(isnothing(seal) ? nothing : seal["decision_sha256"]) &&
        p["prediction_sha256"]==(isnothing(seal) ? nothing : seal["prediction_sha256"]) &&
        0 < p["freeze"] < p["review"] < p["issue"] || error("Missing or changed native authorization")
    path=store_path(store,"learning","authority","closed",slot*".json")
    if !isfile(path)
        final || error("Nonterminal receipt without native acknowledgement")
        return (;path,slot,event=command["event_id"],response=command["response_blob"],issued=p["session"])
    end
    closed=read_json(path)
    if haskey(closed,"issued")
        recovery=read_json(store_path(store,"learning","authority","sessions",string(closed["session"])*".json"))
        closed["issued"]!=closed["session"]==recovery["session"] && recovery["version"]==1 &&
            recovery["before"]==closed["event"] && recovery["prior"]==closed["response"] &&
            recovery["reply"]==closed["reply"] && recovery["sequence"]==closed["sequence"]>0 ||
            error("Invalid tail recovery")
    else
        closed["sequence"]>p["issue"] || error("Misordered native closure")
    end
    closed["version"]==1 && closed["event"]==command["event_id"] && closed["response"]==command["response_blob"] &&
        closed["slot"]==slot && closed["reply"]==[1,command["sequence"]+1,sent,ordinary] &&
        get(closed,"issued",closed["session"])==p["session"] ||
        error("Rebound native acknowledgement")
    nothing
end

# Only the ordered public record and existing tombstones survive restart.
# No anonymous "retry last" operation exists. recover_run and the scorecard
# check on the transport side must have reconciled the public prefix first.
function restore_authority!(rec)
    rows=Tuple[]
    prior=nothing
    before=nothing
    tail=nothing
    sent=ordinary=0
    commands=sort!(records(rec.store,"commands");by=c->c["sequence"])
    for c in commands
        push!(rows,authority_receipt(c,prior))
        if c["completion"]=="confirmed" && is_action_command(c)
            sent+=1
            ordinary+=Int(c["kind"]=="action")
            if !isnothing(before)
                tail=checked_authority_tail(rec.store,c,prior,c===last(commands),sent,ordinary)
            end
            before=c["event_id"]
            prior=c["response_blob"]
        end
    end
    ack=authority_request(1,rows)
    ack.reply==[1,rec.next_sequence,rec.sent_count,rec.ordinary_sent] &&
        before==rec.before_ref && !rec.frozen || error("Unreconciled or quarantined public prefix")
    previous=unsent_revisions(rec)
    if !isempty(previous)
        seal=authority_request(6,recovered_right.(previous))
        seal.reply==[1,rec.next_sequence,length(previous)] || error("Lost withdrawal on recovery")
    end
    restore_screening!(rec)
    file=store_path(rec.store,"learning","authority","sessions",string(ack.session)*".json")
    ispath(file) && error("Repeated authority session")
    atomic_json(file,(;version=1,ack.session,ack.sequence,ack.reply,before,prior,withdrawals=length(previous)))
    if !isnothing(tail)
        atomic_json(tail.path,(;version=1,ack.session,ack.sequence,ack.reply,tail.slot,tail.event,tail.response,tail.issued))
    end
    ack
end

function with_live_authority(f,rec,frozen)
    isnothing(LIVE_AUTHORITY[]) && isnothing(NATIVE_PERMISSION[]) || error("Nested command authority")
    if frozen
        isnothing(NativeActionCategory.CHANNEL[]) || error("Frozen evaluation cannot issue a live permission")
        return f()
    end
    restore_authority!(rec)
    Base.ScopedValues.with(f,LIVE_AUTHORITY=>rec)
end

function authority_review(rec,before,prior,decision,command,bound,remaining,rights)
    LIVE_AUTHORITY[]===rec && before==rec.before_ref && !rec.frozen ||
        error("Crossed public recorder")
    slot=rec.next_sequence
    mask=sum(a->1<<(a-1),unique(rec.observation.available_actions);init=0)
    revision=length(unsent_revisions(rec))
    freeze=(slot,authority_id(before),authority_id(prior),authority_id(decision),revision,
            remaining,remaining_public_actions(rec),mask,command...,bound...)
    frozen=authority_request(2,(freeze,))
    frozen.reply==[1,slot,revision] || error("Unbound action freeze")
    evidence=isempty(rights) ? [(0,0,0,0,0,0,0)] : authority_right.(rights)
    checked=authority_request(3,evidence)
    if length(checked.reply)==3 && checked.reply[1:2]==[3,slot]
        return (;change=rights[checked.reply[3]])
    end
    checked.reply==[2,slot,0] || error("Invalid native permission")
    witnesses=[(;kind=row[1],scope=get(c,:scope,nothing),version=authority_read_version(c,c.previous),
        count=get(c,:prior_count,0)) for (row,c) in zip(evidence,rights)]
    (;change=nothing,prior,decision,slot,revision,command,remaining,witnesses,
        session=frozen.session,freeze=frozen.sequence,review=checked.sequence)
end

function review_ticket(rec,entry,state,ticket,revisions)
    record=ticket.decision_record
    early=[(;before=g["before"],scope=g["scope"],grant=g["grant"]) for g in prior_screening(rec)]
    early==get(record,"withdrawn_before_dispatch",NamedTuple[]) || error("Lost early grant revocation")
    rights=NamedTuple[]
    method=membership_change(state,record;include_valid=true)
    isnothing(method) || push!(rights,method)
    index=state.knowledge.dependencies
    gate=ticket.dispatch_scope
    gate.before==ticket.before || error("Crossed dispatch scope")
    for (scope,grant) in gate.grants
        live=active_control_grant(index,scope)
        push!(rights,(;reason=:grant,scope,previous=grant,current=isnothing(live) ? nothing : live.id))
    end
    adjacent=get(record,"adjacent_effect",nothing)
    proof=isnothing(adjacent) ? nothing : get(adjacent,:operational,nothing)
    if !isnothing(proof)
        current=current_response_scope(index,state.knowledge)
        push!(rights,(;reason=:response_sources,previous=proof.scope.version,current=current.version,
            prior_count=proof.stamp.trials,current_count=length(state.knowledge.trials),
            excluded=intersect(proof.scope.roots,index.invalid)))
    end
    transfer=V22Transfer.revision(state.knowledge,entry,record;include_valid=true)
    isnothing(transfer) || push!(rights,transfer)
    generated=GeneratedRoutes.revision(state.knowledge,entry,record;include_valid=true)
    isnothing(generated) || push!(rights,generated)
    append!(rights,revisions)
    authority_review(rec,ticket.before,entry.event["response_blob"],ticket.decision_sha256,
        action_key(ticket.item.action),gate.command,gate.remaining,rights)
end

# This is the last effect-free edge. The full prediction and decision are
# already sealed. The command is not durable yet and no HTTP call has run.
function permit_prepared!(rec,command)
    if isnothing(LIVE_AUTHORITY[])
        !isnothing(NativeActionCategory.CHANNEL[]) && command["kind"]=="action" &&
            error("An unbound native session cannot issue actions")
        return
    end
    LIVE_AUTHORITY[]===rec && !rec.frozen || error("Unowned native dispatch")
    permit=NATIVE_PERMISSION[]
    if command["kind"]=="close_scorecard"
        # The recorder seals this final administrative POST. It must not
        # issue an action, use an open permission or consume an action slot.
        body=JSON.json(Dict("card_id"=>rec.card_id))
        isnothing(permit) && !isnothing(rec.card_id) && command["path"]==SCORECARD_CLOSE &&
            command["sequence"]==rec.next_sequence && command["command_id"]==command_id(rec.next_sequence) &&
            command["before_ref"]==rec.before_ref && command["completion"]=="prepared" &&
            command["request_body"]==body && command["request_sha256"]==content_hash(codeunits(body)) &&
            isnothing(command["prediction_ref"]) && !haskey(command,"dispatch") &&
            isnothing(command["expected_guid"]) && isnothing(command["expected_game_id"]) ||
            error("Unbound scorecard closure")
        return
    end
    is_action_command(command) || error("Unowned native dispatch")
    if command["kind"]=="reset"
        isnothing(permit) || error("Cannot replace a frozen action with RESET")
        prior=read_json(store_path(rec.store,"events",rec.before_ref*".json"))["response_blob"]
        permit=authority_review(rec,rec.before_ref,prior,nothing,(0,-1,-1),(0,-1,-1),
            remaining_public_actions(rec),NamedTuple[])
    end
    !isnothing(permit) && isnothing(permit.change) && permit.slot==rec.next_sequence &&
        permit.remaining==remaining_public_actions(rec) || error("Missing or expired command authority")
    row=authority_command(command,permit.prior)
    signed=authority_request(4,(row,))
    signed.reply==[4,permit.slot,permit.command...] && signed.session==permit.session ||
        error("Native authority signed another command")
    # Keep the original public-action-dispatch/v1 seal byte-for-byte.
    id=command["command_id"]
    path=store_path(rec.store,"learning","authority","issued",id*".json")
    !ispath(store_path(rec.store,"commands",id*".json")) || error("Already submitted authority slot")
    if ispath(path)
        # A crash between the permission and the prepared command cannot
        # imply a send. Preserve this old permission but never replay it.
        previous=read(path)
        atomic_write(store_path(rec.store,"learning","authority","unsent",id,content_hash(previous)*".json"),previous)
    end
    proof=Dict("version"=>1,"session"=>permit.session,"freeze"=>permit.freeze,
        "review"=>permit.review,"issue"=>signed.sequence,"revision"=>permit.revision,
        "remaining"=>permit.remaining,"witnesses"=>permit.witnesses,
        "before_response"=>permit.prior,"decision_sha256"=>permit.decision,
        "prediction_sha256"=>get(get(command,"dispatch",Dict()),"prediction_sha256",nothing),
        "command"=>collect(permit.command),"slot"=>id,"before"=>rec.before_ref,"request"=>command["request_sha256"])
    screen=screen_path(rec.store,id)
    isfile(screen) && (proof["screened"]=content_hash(read(screen)))
    atomic_json(path,proof)
    nothing
end

function close_authority!(rec,command)
    isnothing(LIVE_AUTHORITY[]) && return
    LIVE_AUTHORITY[]===rec || error("Receipt for a different recorder")
    if command["kind"]=="close_scorecard"
        command["path"]==SCORECARD_CLOSE && command["sequence"]==rec.next_sequence-1 &&
            command["completion"] in ("confirmed","outcome_unknown") && isnothing(NATIVE_PERMISSION[]) &&
            (command["completion"]=="confirmed" ? isnothing(rec.card_id) : rec.frozen) ||
            error("Unexpected scorecard receipt")
        return
    end
    id=command["command_id"]
    proof=read_json(store_path(rec.store,"learning","authority","issued",id*".json"))
    proof["request"]==command["request_sha256"] && proof["slot"]==id &&
        proof["before"]==command["before_ref"] || error("Unbound authority receipt")
    row=authority_receipt(command,proof["before_response"])
    ack=authority_request(5,(row,))
    if rec.frozen
        length(ack.reply)==4 && ack.reply[1:2]==[5,command["sequence"]] ||
            error("Unquarantined uncertain command")
    else
        ack.reply==[1,rec.next_sequence,rec.sent_count,rec.ordinary_sent] && rec.before_ref==command["event_id"] ||
            error("Lost or repeated public receipt")
    end
    path=store_path(rec.store,"learning","authority","closed",id*".json")
    !ispath(path) && ack.session==proof["session"] && ack.sequence>proof["issue"] ||
        error("Repeated or foreign native settlement")
    atomic_json(path,(;version=1,ack.session,ack.sequence,ack.reply,slot=id,
        event=get(command,"event_id",nothing),response=get(command,"response_blob",nothing)))
    nothing
end
