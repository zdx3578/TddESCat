# A served preparation is a conjunction. A scalar answer can decide it
# only on the exact whole member set, with no other process obligation.
# Remember the original failed use on its existing eligibility cursor,
# never a second price, grant or prediction for the same receipt.
function preparation_failure(book,order,route,paid,groups,frame,result,event,invalid)
    (order.mode in ("no_failure","no_retention","no_discovery","shadow") ||
        isnothing(route) || isnothing(paid)) && return nothing
    route.served && paid.served && paid.handoff.status=="refuted" && paid.event==event &&
        route.selected==order.selected==paid.selected && route.before==order.before==paid.before &&
        route.question==paid.question || return nothing
    p=route.offer
    !isnothing(p) && p.kind=="prepare" && p.command==order.selected &&
        p.proof==paid.withdrawn && get(book.failed,p.proof,nothing)==event &&
        isdisjoint((p.scope,p.proof,event),invalid) || return nothing
    (;plan,effect)=p
    isempty(plan.holds) && !isempty(plan.wanted) && effect.phase==0 &&
        length(effect.members)==length(plan.wanted) && issubset(plan.sources,order.reads) &&
        isdisjoint(plan.sources,invalid) || return nothing
    goal=effect.prior
    expected=Set((x,y,goal) for (x,y) in effect.members)
    length(expected)==length(plan.wanted) && issetequal(plan.wanted,expected) || return nothing
    origin=T.assess_source_independence(groups,event,plan.sources)
    origin.status===:separate && !any(r->T.confirmation_group(groups,r)==origin.group,order.reads) ||
        return nothing
    sites=sort!(Int[D.site(size(frame,2),point...) for point in effect.members])
    prior=D.ink(frame,first(sites))
    observed=D.ink(result,first(sites))
    prior!=goal && observed!=goal &&
        all(k->D.ink(frame,k)==prior && D.ink(result,k)==observed,sites) || return nothing
    problem=T.semantic_hash((order.anchor,first(p.command),sites,prior,0))
    stamp=order.frontier.discrimination
    any(r->r.command==D.code(p.command) && stamp.basis[r.basis].problem==problem &&
           stamp.scores[r.score].guaranteed>0,stamp.rows) || return nothing
    (;problem,p.scope,p.proof,plan.caller,goal,observed,origin.group)
end

function same_preparation_program(a,b)
    x,y=a.vote,b.vote
    x.command==y.command && x.prior==y.prior && x.phase==y.phase &&
        x.trigger==y.trigger && x.path==y.path && x.reference==y.reference &&
        x.guard==y.guard && x.test==y.test && x.sources==y.sources && x.answers==y.answers &&
        x.ports==y.ports && x.values==y.values &&
        a.work==b.work && a.inputs==b.inputs && a.indices==b.indices
end

# Keep the exact command, program and Pareto point. Only its unanswered
# question may change. Never inherit payment from another member group.
function revisit_preparation(stamp,candidates,index,active,current,invalid)
    original=stamp.winner
    isnothing(original) && return stamp
    first_trial=candidates[original]
    x=first_trial.vote
    x.trigger=="failure" && x.path=="new" && isnothing(x.test) &&
        !isnothing(first_trial.work) && length(x.values)>1 || return stamp
    row=stamp.rows[original]
    stamp.scores[row.score].guaranteed>0 || return stamp
    (;d,book,groups)=index
    slot=findlast(s->s.command==x.command,d.samples)
    isnothing(slot) && return stamp
    history=get(index.previous,D.code(x.command),())
    pos=findfirst(r->r.slot==slot,history)
    isnothing(pos) && return stamp
    cursor=history[pos]
    w=get(cursor,:preparation,nothing)
    isnothing(w) && return stamp
    cursor.event==d.samples[slot].event && T.confirmation_group(groups,cursor.event)==w.group &&
        get(book.failed,w.proof,nothing)==cursor.event &&
        isdisjoint((cursor.event,cursor.seal,w.scope,w.proof),invalid) &&
        w.caller in active && w.goal in x.values && w.goal in x.guard.observed &&
        w.observed==x.reference && x.reference in x.guard.observed || return stamp
    i=findfirst(c->c.vote.problem==w.problem && c.vote.command==x.command,candidates)
    (isnothing(i) || i==original) && return stamp
    trial=candidates[i]
    y=trial.vote
    stamp.rows[i].score==row.score && same_preparation_program(first_trial,trial) &&
        y.problem==T.semantic_hash((d.anchor,first(y.command),y.sites,y.prior,0)) || return stamp
    hit=findfirst(==(cursor.event),y.sources)
    !isnothing(hit) && y.answers[hit]==w.observed || return stamp
    # The old group already has its own confirmed reader. It can still
    # be checked by reader_rows on this command. Moving the one vote
    # frees that check instead of hiding a second independent use.
    reader=get(book.stats,prediction_key(x.problem,x.command),nothing)
    isnothing(reader) && return stamp
    reader.event==cursor.event && reader.status=="supported" && isnothing(reader.retired) &&
        reader.binding ∉ invalid && !isnothing(reader.program) && reader.port==first(x.ports) &&
        reader.checked==hit-1 && reader.support==T.semantic_hash((x.sources[1:hit-1],x.answers[1:hit-1])) &&
        !haskey(book.stats,prediction_key(y.problem,x.command)) || return stamp
    for v in (x,y)
        q=T.service_question_key(:effect_discrimination,("search_experiment",v.problem,x.command))
        any(t->get(t,:reserved,nothing)==q,history) && return stamp
        if !isnothing(current) && hasproperty(current,:effect)
            any(p->insorted(D.site(size(d.frame,2),p...),v.sites),current.effect.members) && return stamp
        end
    end
    revisit=(;original,cursor.before,cursor.event,cursor.seal,reader=reader.binding,w...)
    merge(stamp,(;winner=i,revisit))
end


function revisit_live(order,book,invalid)
    stamp=order.frontier.discrimination
    r=get(stamp,:revisit,nothing)
    isnothing(r) && return true
    prior=stamp.basis[stamp.rows[r.original].basis].problem
    previous=get(book.stats,prediction_key(prior,order.selected),nothing)
    cursor=get(book.stats,REACH*r.event,nothing)
    !isnothing(previous) && previous.binding==r.reader && previous.event==r.event &&
        !isnothing(cursor) && cursor.seal==r.seal &&
        get(book.failed,r.proof,nothing)==r.event &&
        isdisjoint((r.proof,r.scope,r.seal,r.reader),invalid)
end
