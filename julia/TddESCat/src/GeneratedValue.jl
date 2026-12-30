# Protocol 5. Values belong to settled uses, never to hypothetical arms.
# The names below cannot collide with statistical keys (bare digests) or
# handoff proofs. The existing journal owns all state and resets it at cuts.
const VALUE_HEAD="paid-value/head"
value_key(scope,context)="paid-value/"*scope*"/"*context
experiment_key(key)="paid-experiment/"*key
preparation_key(event)="paid-preparation/"*event
value_head(book)=get(book.stats,VALUE_HEAD,(;ordinal=0,event=""))

# Two commands can be considered for a single decision only on the same
# member set, roles, phase, guards, active inputs, application and menu.
# Keep the same joint safety class, including conditional unknowns.
function value_domain(p,obs)
    e=p.effect
    frame=last(obs.frames)
    colours=Int[at(frame,q...) for q in e.members]
    inputs=if p.kind=="prepare"
        plan=p.plan
        (plan.caller,e.value,plan.wanted,plan.holds,
            (p.command in plan.universal,p.command in plan.possible,p.command in plan.unknown))
    end
    semantic_hash((p.kind,e.members,e.phase,e.prior,sort(e.guards),colours,inputs,size(frame),
        obs.levels_completed,sort(unique(obs.available_actions))))
end

function current_value(book,scope,context,domain)
    row=get(book.stats,value_key(scope,context),nothing)
    isnothing(row) && return nothing
    # An unmeasured, cancelled or expired attempt cannot be quietly removed
    # from the denominator. Do not borrow results from another input slice.
    row.n==get(book.attempted,scope,0)>0 && issubset(row.events,domain) || return nothing
    row
end

# Maximise net gain, whole success and level progress. Minimise each kind
# of damage and cost independently. None of the dimensions are exchanged.
value_axes(r)=(r.net,Int(r.complete),r.progress,-r.violations,-r.outside,-r.touched,-r.windows,-r.actions,-r.displaced,-r.delay)
function dominates(benefit,reference)
    a,b=benefit.lower,reference.upper
    a!=b && all(i->a[i]>=b[i],eachindex(a))
end

function value_descriptor(book,p,obs,domain)
    context=value_domain(p,obs)
    (;p.scope,p.command,p.kind,context,attempts=get(book.attempted,p.scope,0),
        history=current_value(book,p.scope,context,domain))
end

# A correction only breaks competition inside the original service class.
# It cannot take away a promised continuation, a protected vote or an
# already reassigned experiment. Choose deterministically among Pareto wins.
function price_route(book,winner,offered,rested,obs,before,domain)
    prior=isnothing(winner) ? nothing : value_descriptor(book,winner,obs,domain)
    selected=winner
    alternative=nothing
    compared=0
    if !isnothing(prior) && prior.kind in ("prepare","experiment") &&
            !isnothing(prior.history) && !any(r->hasproperty(r,:redirect),rested)
        for p in offered
            p.kind==prior.kind && p.command!=prior.command &&
                get(book.attempted,p.scope,0)==prior.attempts || continue
            if p.kind=="experiment"
                # Do not reopen an already answered use or lower the
                # measured avoided loss in favour of a cheaper experiment.
                any(r->r.scope==p.scope,rested) && continue
                isnothing(p.trial.realised) && continue
                isnothing(winner.trial.realised) && continue
                p.trial.realised>=winner.trial.realised || continue
            end
            record=value_descriptor(book,p,obs,domain)
            record.context==prior.context && !isnothing(record.history) || continue
            compared+=1
            if dominates(record.history,prior.history) &&
                    (isnothing(alternative) || record.scope<alternative.scope)
                alternative=record
                selected=p
            end
        end
    end
    body=(;version=1,before,authority=false,prior,alternative,compared)
    selected,(;body...,seal=semantic_hash(body))
end

# Used at precommitment and at payment. The independently reconstructed
# checker also verifies the ranking from the original action menu.
function check_valuation(book,order;obs=nothing)
    c=order.valuation
    (order.version===5 && c.version===1 && c.before==order.before && c.authority===false &&
        c.compared isa Int && c.compared>=0 &&
        semantic_hash(Base.structdiff(c,(;seal=nothing)))==c.seal) ||
        error("Changed paid-value commitment")
    state=value_head(book)
    state.ordinal==0 || state.event==order.before || error("Discontinuous paid-value history")
    prior=c.prior
    new=c.alternative
    if isnothing(prior)
        isnothing(new) && c.compared==0 && isnothing(order.offer) || error("Missing valued proposal")
        return true
    end
    domain=Set(order.reads)
    for r in (prior,new)
        isnothing(r) && continue
        r.attempts===get(book.attempted,r.scope,0) &&
            r.history==current_value(book,r.scope,r.context,domain) ||
            error("Expired or unpaid generated outcome")
    end
    if !isnothing(new)
        prior.kind==new.kind && prior.kind in ("prepare","experiment") &&
            prior.command!=new.command && prior.context==new.context &&
            prior.attempts==new.attempts && c.compared>0 &&
            !isnothing(new.history) && !isnothing(prior.history) && dominates(new.history,prior.history) &&
            !any(r->hasproperty(r,:redirect),order.rested) || error("Unpriced or incomparable replacement")
    end
    choice=isnothing(new) ? prior : new
    p=order.offer
    !isnothing(p) && p.command==choice.command && p.scope==choice.scope && p.kind==choice.kind &&
        (isnothing(obs) || value_domain(p,obs)==choice.context) || error("Changed valued offer")
    true
end

# Count endpoint changes, unique transient locations and changed position
# windows. All exclude the *final object's* members, including the opening
# of a preparation whose intermediate writes have a different target.
function external_loss(frame,frames,members)
    target=Set(members)
    outside=count(e->e[1:2] ∉ target,A.edits(frame,last(frames)))
    touched=Set{Point}()
    windows=0
    previous=frame
    for current in frames
        for e in A.edits(previous,current)
            point=e[1:2]
            point in target && continue
            push!(touched,point)
            windows+=1
        end
        previous=current
    end
    (;outside,touched=length(touched),windows)
end

function add_outcome!(book,row)
    key=value_key(row.scope,row.context)
    old=get(book.stats,key,nothing)
    score=value_axes(row)
    events=unique([row.before,row.opened,row.event])
    if isnothing(old)
        summary=(;n=1,events,lower=score,upper=score)
    else
        row.event ∉ old.events && row.opened ∉ old.events || error("Duplicate paid outcome")
        summary=(;n=old.n+1,events=unique([old.events;events]),lower=min.(old.lower,score),
            upper=max.(old.upper,score))
    end
    summary.n<=get(book.attempted,row.scope,0) || error("Unissued paid outcome")
    book.stats[key]=summary
    row
end

function close_value!(book,start,receipt,loss,ordinal,net,hits;displaced=false)
    start.opened!=receipt.event && start.ordinal<ordinal && 0<=hits<=start.members ||
        error("Unbound paid successor")
    violations=start.violations + (start.kind=="prepare" ? length(receipt.damage) : 0)
    row=(;start.kind,start.command,start.scope,start.context,start.before,start.opened,receipt.event,
        start.members,hits,complete=hits==start.members && iszero(violations),net,progress=start.progress+receipt.progress,
        violations,outside=start.outside+loss.outside,touched=start.touched+loss.touched,
        windows=start.windows+loss.windows,actions=1+Int(start.kind=="prepare"),
        displaced=start.displaced+Int(displaced),
        delay=ordinal-start.ordinal)
    add_outcome!(book,row)
end

function settle_value!(book,order,receipt,prev,actual,live)
    opened=nothing
    completed=NamedTuple[]
    unpriced=NamedTuple[]
    ordinal=value_head(book).ordinal+1
    cut=receipt.boundary!="continuous"
    event=receipt.event
    p=order.served ? order.offer : nothing
    function end_unpriced(start,reason)
        push!(unpriced,(;start.scope,start.command,start.opened,reason))
    end
    if !isnothing(live)
        start=pop!(book.stats,preparation_key(live.event),nothing)
        !isnothing(start) && start.opened==live.event || error("Missing valued predecessor")
        if cut || isnothing(p) || p.kind!="continue"
            end_unpriced(start,cut ? "boundary" : "expired")
        else
            receipt.handoff.status in ("executed","refuted","violated") && live.event==p.opened &&
                live.effect.members==p.effect.members && start.ordinal+1==ordinal ||
                error("Unbound complete control measurement")
            e=p.effect
            hits=count(q->at(last(actual.frames),q...)==e.value,e.members)
            receipt.handoff.status==(!isempty(receipt.damage) ? "violated" :
                hits==length(e.members) ? "executed" : "refuted") ||
                error("Incorrect handoff outcome")
            loss=external_loss(last(prev.frames),actual.frames,e.members)
            push!(completed,close_value!(book,start,receipt,loss,ordinal,hits-start.initial,hits;displaced=order.changed))
        end
    end
    for key in receipt.closed
        start=pop!(book.stats,experiment_key(key),nothing)
        !isnothing(start) || error("Missing valued experiment")
        i=findfirst(r->r.key==key,receipt.reused)
        if cut || isnothing(i)
            end_unpriced(start,cut ? "boundary" : "unavailable")
        else
            u=receipt.reused[i]
            reading=only(c for c in receipt.checks if c.key==key)
            u.opened==start.opened && u.event==event && length(reading.members)==start.members ||
                error("Unbound first use")
            loss=external_loss(last(prev.frames),actual.frames,reading.members)
            push!(completed,close_value!(book,start,receipt,loss,ordinal,u.avoided,start.members-u.actual))
        end
    end
    if !isnothing(p) && p.kind in ("prepare","experiment")
        choice=isnothing(order.valuation.alternative) ? order.valuation.prior : order.valuation.alternative
        e=p.effect
        opening=(;p.kind,p.command,p.scope,choice.context,order.before,opened=event,ordinal,
            members=length(e.members),initial=count(q->at(last(prev.frames),q...)==e.value,e.members),
            violations=length(receipt.damage),displaced=Int(order.changed),receipt.progress)
        if cut
            end_unpriced(opening,"boundary")
        else
            loss=external_loss(last(prev.frames),actual.frames,e.members)
            opened=merge(opening,loss)
            if p.kind=="prepare"
                if receipt.handoff.status=="ready"
                    book.stats[preparation_key(event)]=opened
                else
                    # An observed violation is retained. The unissued
                    # successor has neither failed nor succeeded.
                    end_unpriced(opened,receipt.handoff.status)
                end
            elseif haskey(book.pending,p.trial.key)
                key=experiment_key(p.trial.key)
                haskey(book.stats,key) && error("Double-billed valued experiment")
                book.stats[key]=opened
            else
                end_unpriced(opened,"unread")
            end
        end
    end
    book.stats[VALUE_HEAD]=(;ordinal,event)
    (;version=1,source=order.valuation.seal,event,ordinal,opened,completed,unpriced,
        progress=receipt.progress,boundary=receipt.boundary)
end
