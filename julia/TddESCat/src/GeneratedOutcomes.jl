# A successful handoff has two falsifiable uses. Relative to the prepared
# frame the consumer achieved its postcondition. Relative to the frame at
# which the two commands were bought it may have restored an existing result.
# Only the latter comparison can lower this particular preparation's priority.
fulfillment_key(e,p)="handoff/"*semantic_hash((p.caller,e.id,e.members,e.phase,e.prior,e.value,p.holds))
function assess_handoff!(book,live,p,event,frame,progress)
    e=live.effect
    prior=live.measure
    p.command==live.plan.caller && p.effect.id==e.id && live.event!=event ||
        error("Unbound priced continuation")
    hits=count(q->at(frame,q...)==e.value,e.members)
    n=length(e.members)
    hits==n && prior.ready==0 && 0<=prior.prior<=n || error("Incomplete handoff")
    result=(;prior.before,opened=live.event,event,producer=live.command,caller=p.command,
        program=e.id,holds=live.plan.holds,prior.prior,prior.ready,hits,net=hits-prior.prior,progress)
    # Experiment statistics use a bare digest. Use a separate key within
    # the same settled-use table, preserving the checkpoint field layout.
    book.stats[fulfillment_key(e,live.plan)]=(;result)
    result
end

function no_gain(book,p,frame,domain)
    item=get(book.stats,fulfillment_key(p.effect,p.plan),nothing)
    isnothing(item) && return nothing
    r=item.result
    r.program==p.effect.id && r.caller==p.plan.caller && r.holds==p.plan.holds &&
        r.progress==r.net==r.ready==0 && r.hits==r.prior==length(p.effect.members) &&
        all(q->at(frame,q...)==p.effect.value,p.effect.members) &&
        all(ref->ref in domain,(r.before,r.opened,r.event)) &&
        book.anchor ∉ (r.opened,r.event) && r.event in p.effect.sources || return nothing
    r
end

# The obligation belongs to the consumer, even when a new producer could
# establish its input. A different consumer, guard, member set or outcome is
# a different use. Only exchange equally funded preparations at the same
# joint safety, never an experiment, a continuation or a protected vote.
function reconsider(book,winner,offered,frame,domain)
    (isnothing(winner) || winner.kind!="prepare" || isempty(book.stats)) && return winner,nothing
    outcome=no_gain(book,winner,frame,domain)
    isnothing(outcome) && return winner,nothing
    safety(p)=(p.command in p.plan.universal,p.command in p.plan.possible,p.command in p.plan.unknown)
    attempts=get(book.attempted,winner.scope,0)
    mode=safety(winner)
    function eligible(p)
        p.kind=="prepare" && p.plan.holds==winner.plan.holds &&
            length(p.effect.members)==length(winner.effect.members) &&
            get(book.attempted,p.scope,0)==attempts && safety(p)==mode &&
            isnothing(no_gain(book,p,frame,domain))
    end
    choices=filter(eligible,offered)
    # When there is an unmet consumer outcome, prefer testing it to
    # another prospective restoration. Preserve ordinary ties in order.
    new=isempty(choices) ? winner :
        argmax(p->any(q->at(frame,q...)!=p.effect.value,p.effect.members),choices)
    redirect=isempty(choices) ? nothing : new.scope
    note=(;outcome,winner.command,winner.scope,attempts,safety=mode,alternatives=length(choices),redirect)
    new,note
end
