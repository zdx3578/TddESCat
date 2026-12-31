# A paid lesson may ask whether its construction still works on a new
# caller. The test is a separate non-control question in the ordinary
# ballot. It cannot create a menu item, grant, extra receipt or reset.
const PUBLISHED=SPACE*"published"
const EXAMINED=SPACE*"examined/"

include("FactorPortRebinding.jl")

function transferred_call(archive,schema,snap,c,inputs,origins,invalid;columns=BitVector[])
    x=(;images=inputs)
    view=refine_view(mask_view(x,2),columns)
    rule=last(archive.chain)
    parent=T.semantic_hash((snap.anchor,c,schema,origins))
    graph=initial_mask(view)
    at=2length(snap.permissions)
    fresh=T.reconstruct_editors(archive.chain,view,graph;at,parent,roots=origins,invalid)
    fresh.status===:generated || return nothing
    removed=T.reconstruct_editors(archive.chain,view,graph;at,parent,roots=origins,
        invalid=union(invalid,[rule.id]))
    removed.status===:withdrawn && removed.stages==fresh.stages[1:end-1] ||
        error("A dependent method survived removal")
    old=isempty(removed.stages) ? inputs[2] : apply_mask(x,2,last(removed.stages).value)
    image=apply_mask(x,2,fresh.value)
    image==old && return nothing
    alternatives=unique([inputs;[apply_mask(x,2,t.value) for t in removed.stages]])
    (;old,image,alternatives,parent,rule.id,rule.definition,rule.depth,graph=fresh.graph)
end

function trial_peers(d,c,n,groups,roots)
    # No filtering by outcome. Take the latest available independent
    # occurrences of the entire command, preserving every click axis.
    used=Set{String}(roots)
    peers=Int[]
    for i in reverse(eachindex(d.samples))
        s=d.samples[i]
        s.command==c || continue
        g=T.confirmation_group(groups,s.event)
        (isnothing(g) || g in used || s.event in used) && continue
        push!(peers,i)
        push!(used,g,s.event)
        length(peers)==n && return peers
    end
    nothing
end

function provisional(d,effects)
    v=D.raster(d.frame)
    width=size(d.frame,2)
    for e in effects
        e.phase==0 || continue
        for m in e.members
            v[D.site(width,m...)]=e.value
        end
    end
    v
end
function terminal(s)
    v=D.raster(s.frame)
    for (k,t) in s.writes
        v[k]=D.paint(t,v[k])
    end
    v
end

function proposal(book,d,commands,forecasts,route,groups,snap,invalid)
    mode=snap.permissions.mode
    mode in ("no_discovery","no_retention","shadow") && return nothing
    snap.protection.remaining>1 || return nothing
    !isnothing(route.offer) && route.offer.kind in ("prepare","continue") && return nothing
    registry=get(book.stats,PUBLISHED,nothing)
    isnothing(registry) && return nothing
    reads=D.source_ids(d)
    isdisjoint(reads,invalid) && book.anchor==d.anchor || return nothing
    tables=Dict(t.command=>t.effects for t in forecasts)
    stage=merge(snap,(;permissions=reads))
    choice=nothing
    best=nothing
    for schema in registry.schemas
        archive=cleared(book,EDITS*schema,invalid)
        isnothing(archive) && continue
        rule=last(archive.chain)
        shape=transfer_shape(archive)
        (isnothing(shape) || rule.through>=2length(reads)) && continue
        sources=intersect(reads[2:end],archive.roots)
        isempty(sources) && continue
        confirmations=[T.confirmation_group(groups,v) for v in sources]
        any(isnothing,confirmations) && continue
        issetequal(unique([sources;confirmations]),archive.roots) || continue
        for (slot,c) in pairs(commands)
            D.legal(c) && haskey(tables,c) || continue
            peers=trial_peers(d,c,shape.peers,groups,archive.roots)
            isnothing(peers) && continue
            problem=T.semantic_hash((d.anchor,c,rule.id))
            !isnothing(cleared(book,EXAMINED*problem,invalid)) && continue
            events=String[d.samples[i].event for i in peers]
            initial=provisional(d,tables[c])
            other=[terminal(d.samples[i]) for i in peers]
            first(other)==initial && continue
            inputs=[ [initial,first(other),D.raster(d.frame)];other[2:end] ]
            extra=transfer_columns(d,inputs,shape.program,groups,archive.roots,invalid)
            isnothing(extra) && continue
            evidence=unique([events;extra.events])
            origins=unique(String[evidence;[T.confirmation_group(groups,e) for e in evidence]])
            isdisjoint(origins,invalid) || continue
            test=transferred_call(archive,schema,stage,c,inputs,origins,invalid;columns=extra.columns)
            isnothing(test) && continue
            sites=findall(test.image .!= test.old)
            missing=cleared(book,GAPS*T.semantic_hash((d.anchor,c)),invalid)
            failure=!isnothing(missing) && any(g->!isdisjoint(g.sites,sites),missing.groups)
            novel=test.image ∉ test.alternatives
            opportunity=mode!="no_opportunity" && novel
            failed=mode!="no_failure" && failure
            (opportunity || failed) || continue
            # Every entry is a complete possible effect. At most one
            # distinct image can survive the same complete observation.
            guaranteed=length(test.alternatives)+Int(novel)-1
            work=(length(test.graph)+length(extra.columns))*length(initial)
            score=(-guaranteed,work,slot)
            !isnothing(best) && score>=best && continue
            support=unique(String[sources;evidence;failed ? [missing.event] : String[]])
            ports=isnothing(shape.program) ? (;) :
                (;extension=(;shape.program,extra.events,columns=T.semantic_hash(extra.columns)))
            basis=(;problem,command=c,schema,events,sources=support,failed,opportunity,ports...,
                guaranteed,work,sites,test.parent,test.id,test.definition,test.depth,test.graph,
                roles=T.semantic_hash(isempty(ports) ? inputs : (inputs,shape.program,extra.columns)),
                prior=T.semantic_hash(test.alternatives),
                after=T.semantic_hash(unique([test.alternatives;[test.image]])),
                original=T.semantic_hash(initial),without=T.semantic_hash(test.old),result=T.semantic_hash(test.image),
                predicted=test.image[sites],removed=test.old[sites])
            binding=T.semantic_hash((snap.prefix,basis))
            binding in invalid && continue
            choice=(;basis...,binding)
            best=score
        end
    end
    choice
end

function ballot(before,trial)
    identity=("factor_experiment",trial.problem,trial.command)
    question=T.service_question_key(:effect_discrimination,identity)
    factor_probe=(;question,before,trial.command,trial.problem,trial.binding)
    (;action=T.GeneratedRoutes.action(trial.command),identity,definition=trial.problem,
        reason="test_factor_program",factor_probe)
end

function admission(plan,ar,contracts)
    trial=get(plan,:factor_trial,nothing)
    offers=findall(c->hasproperty(c,:factor_probe),ar.candidates)
    paid=filter(c->hasproperty(c,:factor_probe),contracts)
    replay=get(ar,:source_replay,nothing)
    cuts=isnothing(replay) ? () : filter(x->x.source===:factor_experiment,replay.contrasts)
    if isnothing(trial)
        isempty(offers) && isempty(paid) && isempty(cuts) || error("Unregistered factor ballot")
        return nothing
    end
    offered=ballot(plan.before,trial)
    probe=offered.factor_probe
    index=only(offers)
    proposal=ar.candidates[index]
    cut=only(cuts)
    question=probe.question
    selected=T.action_key(ar.choice.action)
    without=T.action_key(cut.replay.choice.action)
    ranked=question in ar.ranking_ready
    served=question in ar.served
    changed=selected!=without
    changed_question=ar.choice.question!=cut.replay.choice.question
    proposal.factor_probe==probe && proposal.question==question && !proposal.control && proposal.ready &&
        proposal.action==offered.action && cut.removed==[index] && cut.changed_command==changed &&
        cut.changed_question==changed_question && length(paid)==Int(served) &&
        (!served || (ranked && question in ar.ready && selected==trial.command &&
            only(paid).factor_probe==probe)) || error("Unbound factor competition")
    (;question,ranked,served,without,changed,changed_question)
end

function check_admission(order,arb)
    trial=get(order,:factor_trial,nothing)
    admission=get(order,:factor_admission,nothing)
    contracts=filter(p->hasproperty(p,:factor_probe),arb.contracts)
    if isnothing(trial)
        isempty(contracts) && isnothing(admission) || error("Unregistered factor contract")
        return
    end
    probe=ballot(order.before,trial).factor_probe
    admission.question==probe.question &&
        admission.ranked==(probe.question in arb.ranking_ready) &&
        admission.served==(probe.question in arb.served) &&
        admission.changed==(order.selected!=admission.without) &&
        length(contracts)==Int(admission.served) &&
        (!admission.served || (admission.ranked && only(contracts).factor_probe==probe &&
            probe.command==order.selected)) || error("Changed factor contract")
end

function payment(order,event,after,groups,boundary)
    trial=order.factor_trial
    issued=order.factor_admission
    issued.question==ballot(order.before,trial).factor_probe.question &&
        (!issued.served || issued.ranked && order.selected==trial.command) &&
        issubset(trial.sources,order.reads) && event ∉ order.reads ||
        error("Unbound factor payment")
    verdict=T.assess_source_independence(groups,event,trial.sources)
    overlap=!isnothing(verdict.group) && any(k->T.confirmation_group(groups,k)==verdict.group,order.reads)
    separation=overlap ? "overlap" : string(verdict.status)
    observed=boundary=="continuous" && issued.served
    actual=observed ? D.raster(last(after.frames)) : Int[]
    truth=observed ? actual[trial.sites] : Int[]
    errors=observed ? count(truth .!= trial.predicted) : nothing
    previous=observed ? count(truth .!= trial.removed) : nothing
    key=observed ? T.semantic_hash(actual) : nothing
    status=!issued.served ? "not_issued" : !observed || separation!="separate" ? "unknown" :
        key==trial.result ? "supported" : "refuted"
    (;event,order.selected,trial.binding,trial.problem,issued.question,issued.served,verdict.group,separation,status,truth,
      errors,previous,exact=observed ? key==trial.result : nothing,
      removed=observed ? key==trial.without : nothing,original=observed ? key==trial.original : nothing)
end

function settle_trial!(book,order,paid,invalid)
    q=paid.factor_trial
    t=order.factor_trial
    q.status in ("supported","refuted") || return
    archive=cleared(book,EDITS*t.schema,invalid)
    !isnothing(archive) && t.id==last(archive.chain).id && q.binding==t.binding &&
        q.event==paid.event && q.served && paid.selected==t.command || error("Stale factor experiment")
    key=EXAMINED*t.problem
    isnothing(cleared(book,key,invalid)) || error("Repeated factor experiment")
    support=unique([archive.support;t.sources;t.binding;order.seal])
    roots=unique([archive.roots;q.event;q.group])
    isdisjoint(invalid,roots) && isdisjoint(invalid,support) || return
    book.stats[key]=(;q.event,q.status,roots,support)
end
