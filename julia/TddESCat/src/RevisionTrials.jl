"""Admission and one-shot settlement of movement hypotheses in the existing search.

A paid disagreement authorizes an observation only. A consensus endpoint
is a distinct prediction, including the case of an explicitly empty write set.
"""
module RevisionTrials
import ..TddESCat as T
const D=T.GeneratedReads
const M=T.MotionRevisions
const G=T.GeneratedRoutes
const VERSION=2
const KEY="revision/use/"
const REASON="test_revision_alternatives"

function enabled(book,d,route,mode,remaining,invalid)
    M.VERSION==VERSION && mode ∉ ("shadow","no_discovery","no_retention") &&
        remaining>1 && !isempty(d.samples) && d.anchor==book.anchor && d.before==book.last &&
        !(hasproperty(route,:rebind) && route.rebind.status=="withdrawn") &&
        (isnothing(route.offer) || route.offer.kind ∉ ("prepare","continue")) &&
        isdisjoint(D.source_ids(d),invalid)
end

function endpoints(frame,forecast)
    result=Dict{Int,Int}()
    for (t,x,y,old,new) in forecast
        t==0 && 0<=x<size(frame,2) && 0<=y<size(frame,1) &&
            frame[y+1,x+1]==old && old!=new && 0<=new<=255 || error("Invalid revision endpoint")
        p=D.site(size(frame,2),x,y)
        haskey(result,p) && error("Repeated revision endpoint")
        result[p]=new
    end
    result
end

function live(record,invalid)
    record.grant ∉ invalid && isdisjoint(record.required,invalid) &&
        any(path->isdisjoint(path,invalid),record.paths)
end

function bind(book,d,groups,invalid,x,c,role,mode)
    isnothing(x) && return nothing
    !isempty(x.id) && !isempty(x.kind) && !isempty(x.binding) && !isempty(x.sources) &&
        get(x,:command,c)==c && D.legal(c) && haskey(d.latest,c) &&
        allunique(x.sources) && !isempty(x.proof_paths) && all(!isempty,x.proof_paths) &&
        issetequal(x.sources,Iterators.flatten(x.proof_paths)) &&
        issubset(x.sources,(s.event for s in d.samples)) || error("Unbound revision source")
    endpoints(d.frame,x.forecast)
    origins=[T.confirmation_group(groups,s) for s in x.sources]
    prefix=T.confirmation_group(groups,d.before)
    prefix in invalid && return nothing
    pending=any(isnothing,origins) || isnothing(prefix)
    # A whole-frame commitment belongs to the command. Its first witness
    # may change after withdrawal without changing the purpose.
    subject=role=="prediction" ? "composition" : x.id
    problem=get(x,:problem,T.semantic_hash((d.anchor,subject,c)))
    (isempty(problem) || x.binding in invalid || problem in invalid) && return nothing
    if role=="trial"
        (x.id in invalid || pending || any(in(invalid),origins)) && return nothing
    else
        !isempty(x.witnesses) && first(x.witnesses).id==x.id &&
            all(w->!isempty(w.id) && !isempty(w.ref) && w.sources in x.proof_paths,x.witnesses) &&
            all(p->any(w->w.sources==p,x.witnesses),x.proof_paths) ||
            error("Incomplete revision witnesses")
        roots=Dict(zip(x.sources,origins))
        all(w->all(!isempty,get(w,:refs,String[])),x.witnesses) || error("Empty revision certificate")
        models=Set(w.id for w in x.witnesses if w.id ∉ invalid && w.ref ∉ invalid &&
            isdisjoint(get(w,:refs,String[]),invalid) &&
            all(s->s ∉ invalid && roots[s] ∉ invalid,w.sources))
        isempty(models) && return nothing
    end
    key=KEY*T.semantic_hash((d.anchor,role,subject,c))
    previous=get(book.stats,key,nothing)
    parent=nothing
    stage=pending ? "observation" : "new"
    prior=G.route_image((;frames=[d.frame]))
    prediction=T.semantic_hash(x.forecast)
    if !pending && !isnothing(previous) && live(previous,invalid) &&
            (role=="trial" || any(p->first(p) in models && isdisjoint(p,invalid),previous.paths)) &&
            all(path->previous.event in path,x.proof_paths) &&
            !(mode=="no_failure" && previous.status=="refuted")
        parent=previous.grant
        if previous.status=="refuted"
            stage="revised"
            # An immediate unchanged replay is not a repair. Later intervening
            # receipts can change the phase even on a visually identical frame.
            if role=="prediction" && previous.prior==prior && previous.prediction==prediction
                previous.event==d.before && return nothing
                stage="retested"
            end
        else
            stage=previous.status=="distinguished" ? "followup" : "reused"
        end
    end
    (;x...,command=c,problem,origins,prefix,role,key,stage,parent,prior,prediction)
end

# A diagnostic may borrow a displacement vector already computed for its
# enclosing image. Never borrow the evidence of another implementation.
function freeze_parts(full,candidate,trial,invalid)
    checks=NamedTuple[]
    for w in candidate.witnesses
        hasproperty(w,:decomposition) || continue
        !isnothing(trial) && trial.id==w.id && trial.command==candidate.command && continue
        model=only(m for m in full.models if m.id==w.id)
        group=model.coupling
        isnothing(group) && continue
        for h in group.hypotheses
            h.command==candidate.command && hasproperty(h,:refinement) || continue
            model.seed.colors==w.decomposition.colors || error("Different part order")
            issubset(h.refinement.events,w.sources) || continue
            roots=Dict(zip(candidate.sources,candidate.origins))
            isdisjoint((w.id,w.ref,h.refinement.ref,h.refinement.source),invalid) &&
                isdisjoint(w.refs,invalid) && all(s->s ∉ invalid && !isnothing(roots[s]) &&
                    roots[s] ∉ invalid,w.sources) || continue
            seal=T.semantic_hash((candidate.binding,w.id,w.ref,w.decomposition.seal,h.refinement.ref))
            seal ∉ invalid && push!(checks,(;w.id,w.ref,call=h,seal))
        end
    end
    isempty(checks) ? candidate : merge(candidate,(;member_checks=checks))
end

function settle_parts(use,diagnosis)
    records=NamedTuple[]
    for x in use.member_checks
        path=only(p for p in diagnosis.paths if p.id==x.id && p.ref==x.ref)
        w=only(w for w in use.witnesses if w.id==x.id && w.ref==x.ref)
        h=x.call
        h.command==use.command && issubset(h.refinement.events,w.sources) &&
            x.seal==T.semantic_hash((use.binding,x.id,x.ref,path.seal,h.refinement.ref)) &&
            all(r->r.id!=x.id,records) || error("Detached part check")
        outcome=M.component_outcome((;hypotheses=[h],unconditional=false),use.command,path.parts)
        push!(records,(;x.id,x.ref,x.seal,outcome.refined))
    end
    records
end

# Only one supplier enters the vote. Compute commitments *before* the
# winner is known, but keep only a seal and the selected slices afterwards.
function proposal(book,d,commands,route,groups,snapshot,invalid)
    mode=snapshot.permissions.mode
    remaining=snapshot.protection.remaining
    enabled(book,d,route,mode,remaining,invalid) || return nothing
    full=M.plan(d,commands,groups,invalid;mode,remaining,protected=false)
    full.version===VERSION && full.control===false || error("Unknown movement contract")
    trial=model=nothing
    if !isnothing(full.trial)
        x=full.trial
        x.command in commands && x.guaranteed>0 || error("Invalid revision question")
        trial=bind(book,d,groups,invalid,x,x.command,"trial",mode)
        if !isnothing(trial)
            row=only(r for r in full.models if r.id==trial.id)
            call=only(p for p in row.predictions if p.command==trial.command)
            row.state=="ready" && !isnothing(row.evidence) && !isempty(row.evidence.ref) &&
                row.evidence.ref ∉ invalid || error("Withdrawn revision model")
            trial=merge(trial,(;evidence=row.evidence.ref))
            # Only the separately issued consensus can make an image claim.
            probe=Base.structdiff(call,(;composition=nothing))
            model=merge(row,(;predictions=[probe]))
        end
    end
    predictions=NamedTuple[]
    for c in commands
        haskey(d.latest,c) || continue
        x=M.commitment(full,c)
        candidate=bind(book,d,groups,invalid,x,c,"prediction",mode)
        isnothing(candidate) || push!(predictions,freeze_parts(full,candidate,trial,invalid))
    end
    isnothing(trial) && isempty(predictions) && return nothing
    (;version=VERSION,seal=T.semantic_hash(full),trial,model,predictions)
end

function ballot(before,trial)
    identity=("revision_experiment",trial.problem,trial.command)
    question=T.service_question_key(:effect_discrimination,identity)
    revision_probe=(;question,before,trial.command,trial.problem,trial.binding)
    (;action=G.action(trial.command),identity,definition=trial.problem,reason=REASON,revision_probe)
end

function issue(plan,selected,admission)
    preview=get(plan,:revision_preview,nothing)
    if isnothing(preview)
        isnothing(admission) || error("Unregistered revision")
        return nothing
    end
    (;trial)=preview
    isnothing(admission)==isnothing(trial) || error("Missing revision admission")
    candidates=filter(x->x.command==selected,preview.predictions)
    prediction=isempty(candidates) ? nothing : only(candidates)
    isnothing(trial) && isnothing(prediction) && return nothing
    model=!isnothing(admission) && admission.served ? preview.model : nothing
    (;preview.version,preview.seal,trial,admission,model,prediction)
end

function freeze(plan,ar,contracts)
    preview=get(plan,:revision_preview,nothing)
    trial=isnothing(preview) ? nothing : preview.trial
    offers=findall(p->hasproperty(p,:revision_probe),ar.candidates)
    paid=filter(c->hasproperty(c,:revision_probe),contracts)
    replay=get(ar,:source_replay,nothing)
    cuts=isnothing(replay) ? () : filter(r->r.source===:revision_experiment,replay.contrasts)
    selected=T.action_key(ar.choice.action)
    if isnothing(trial)
        isempty(offers) && isempty(paid) && isempty(cuts) || error("Unregistered revision vote")
        return issue(plan,selected,nothing)
    end
    index=only(offers)
    p=ar.candidates[index]
    cut=only(cuts)
    probe=ballot(plan.before,trial).revision_probe
    question=probe.question
    without=T.action_key(cut.replay.choice.action)
    changed=without!=selected
    changed_question=ar.choice.question!=cut.replay.choice.question
    ranked=question in ar.ranking_ready
    served=question in ar.served
    companion=!ranked && ar.compatible_service_votes && !changed && !changed_question &&
        selected==trial.command && ar.choice.question!=question
    p.revision_probe==probe && p.ready && !p.control && p.source===:effect_discrimination &&
        p.reason==REASON && p.question==question && p.action==G.action(trial.command) &&
        cut.removed==[index] && cut.changed_command==changed && cut.changed_question==changed_question &&
        (served && !ranked)==companion && length(paid)==Int(served) &&
        (!served || (question in ar.ready && selected==trial.command && only(paid).revision_probe==probe)) ||
        error("Unbound revision removal")
    issue(plan,selected,(;question,ranked,served,without,changed,changed_question,companion))
end

function authorize(plan,order,arb)
    revision=get(order,:revision,nothing)
    admission=isnothing(revision) ? nothing : revision.admission
    revision==issue(plan,order.selected,admission) || error("Changed revision forecast or binding")
    paid=filter(c->hasproperty(c,:revision_probe),arb.contracts)
    if isnothing(admission)
        isempty(paid) || error("Unregistered revision service")
        return
    end
    probe=ballot(order.before,revision.trial).revision_probe
    a=admission
    a.question==probe.question && a.ranked==(probe.question in arb.ranking_ready) &&
        a.served==(probe.question in arb.served) && a.changed==(order.selected!=a.without) &&
        a.companion==(a.served && !a.ranked) && (!a.companion || (!a.changed && !a.changed_question)) &&
        length(paid)==Int(a.served) && (!a.served || order.selected==probe.command &&
            only(paid).revision_probe==probe) || error("Changed revision service")
end

include("RevisionReceipts.jl")
end
