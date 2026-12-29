# Revoke just one ancestor at the first post-approval use. Keep the
# historical command and the independent client settlement on all branches.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../../scripts/v22_revision_clients.jl"))

function emit_order(x)
    println(stdout,T.JSON.json(x))
    flush(stdout)
end

function intervene(k,frame,ticket,plan)
    isempty(plan.ordered.choices) && return NamedTuple[]
    c=first(plan.ordered.choices)
    state=T.revision_history(k).ordered
    t=state.active[c.request]
    d=state.requests[c.request]
    a,b=map(t.method.sources) do scope
        only(filter(w->w.scope==scope,state.witnesses))
    end
    # Confirm that a restored checkpoint makes exactly the same choice.
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    T.verify_revision_tasks(restored) || error("Unrestored cross-purpose evidence")
    again=T.freeze_generated_methods(restored,frame,plan.before,plan.command,plan.sequence;decision_record=ticket)
    again==plan || error("Changed reconstructed order trial")
    moves=((:parent,d.parent),(:source,b.test),(:failure,d.event),(:test,t.proof.event))
    jobs=NamedTuple[]
    for (kind,root) in moves
        branch=deepcopy(restored)
        index=branch.dependencies
        T.invalidate_dependents!(index,[root])
        invalid=index.invalid
        t.id in invalid && (t.claim.generator in invalid)==(kind!==:test) &&
            (t.trial in invalid)==(kind!==:test) || error("Missing or excessive order withdrawal")
        other=T.freeze_generated_methods(branch,frame,plan.before,plan.command,plan.sequence;decision_record=ticket)
        T.check_method_permission(index,other,plan.before,plan.command)
        unmatched=all(x->x.request!=c.request,other.ordered.choices)
        probes=filter(x->x.request==c.request,other.ordered.probes)
        unmatched && (kind===:test ? length(probes)==1 && only(probes).id==t.trial &&
            only(probes).expected==c.expected : isempty(probes)) || error("Lost or duplicated order permission")
        issue=(;kind,root,original=c.id,trial=t.trial,request=c.request,t.claim.generator,
            evidence=[a.test,b.test],roles=[a.purpose,b.purpose,d.purpose],other.ordered,other.seal)
        push!(jobs,(;issue,branch,other))
    end
    jobs
end

function settle_branches(jobs,obs,after,event,ticket,clients)
    responses=NamedTuple[]
    for job in jobs
        (;issue,branch,other)=job
        outcome=collect_answers!(branch,other,obs,after,event,event,ticket,clients)
        index=branch.dependencies
        issue.original in index.invalid && T.verify_revision_tasks(branch) || error("Restored a lost reader")
        if issue.kind===:test
            probe=only(filter(c->c.request==issue.request,outcome.ordered.results))
            grants=filter(p->p.trial==issue.trial,outcome.ordered.authorized)
            probe.probe && (probe.status===:supported ? length(grants)==1 &&
                only(grants).id!=issue.original && only(grants).event==event : isempty(grants)) ||
                error("Promoted an unauthorized action")
        else
            all(c->c.request!=issue.request,outcome.ordered.results) || error("Payment without method authority")
        end
        push!(responses,(;issue.kind,issue.root,outcome.ordered,original_retired=true))
    end
    responses
end

function study_orders()
    k=T.OnlineKnowledge()
    history=G.History()
    obs=ticket=plan=nothing
    jobs=NamedTuple[]
    reviewed=false
    for line in eachline(stdin)
        q=T.parse_json(line)
        kind=q["op"]
        if kind=="start"
            isnothing(plan) || error("Unsettled trial before reset")
            obs,_=response(q["visible"],Dict("id"=>0))
            G.begin!(history,q["event"],last(obs.frames))
            emit_order((;ready=history.before))
        elseif kind=="issue"
            Set(keys(q))==Set(["op","sequence","command"]) && isnothing(plan) ||
                error("Unexpected pre-action inputs")
            N.begin_dispatch!()
            cmd=Tuple(q["command"])
            seq=q["sequence"]
            ticket=obligations(k,history,obs,cmd,seq)
            frame=last(obs.frames)
            plan=T.freeze_generated_methods(k,frame,history.before,cmd,seq;decision_record=ticket,version=7)
            T.check_method_permission(k.dependencies,plan,plan.before,cmd)
            jobs=reviewed ? NamedTuple[] : intervene(k,frame,ticket,plan)
            reviewed|=!isempty(jobs)
            emit_order((;plan,ticket,interventions=[j.issue for j in jobs]))
        elseif kind=="pay"
            !isnothing(plan) && Set(keys(q))==Set(["op","event","visible"]) || error("Unissued payment")
            event=q["event"]
            after,blob=response(q["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>plan.sequence,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            clients=payment!(k,history,obs,after,entry,ticket)
            paid=collect_answers!(k,plan,obs,after,event,event,ticket,clients)
            interventions=settle_branches(jobs,obs,after,event,ticket,clients)
            emit_order((;paid,clients...,interventions))
            obs=after
            plan=nothing
        else
            error("Unknown historical request")
        end
    end
    isnothing(plan) && reviewed && T.verify_revision_tasks(k) || error("Missing order intervention")
end
N.with_backend(N.contract()) do
    study_orders()
end
