# One duty per message. A pre-action request contains no answer. The whole
# public response, stripped of source labels, arrives after the ticket.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include("v22_revision_clients.jl")

function emit(x)
    println(stdout,T.JSON.json(x))
    flush(stdout)
end

# Remove every publication of the ancestral rule. Continue the independent
# branch on exactly the same future obligations and observations. The original
# timeline, underlying images and unrelated, live requests are unaffected.
function ablate(k,frame,plan,ticket,minimum_generation)
    target=findfirst(x->x.generation>=minimum_generation,plan.calls)
    isnothing(target) && return nothing
    call=plan.calls[target]
    previous=child=call.method
    tasks=k.constructions.method_tasks
    while !isnothing(tasks[previous].parent)
        previous=tasks[previous].parent
    end
    library=T.revision_publications(k)
    disabled=sort!(filter(id->tasks[id].definition==tasks[previous].definition,library))
    probe=(;dependencies=deepcopy(k.dependencies),constructions=(;method_tasks=deepcopy(tasks)))
    T.invalidate_dependents!(probe.dependencies,disabled)
    new=T.freeze_generated_methods(probe,frame,plan.before,plan.command,plan.sequence;decision_record=ticket)
    T.check_method_permission(probe.dependencies,new,plan.before,plan.command)
    blocked=probe.dependencies.invalid
    expected=filter(x->x.id ∉ blocked,plan.calls)
    entries(rows)=Set((r.id,n,Tuple(r.inputs),r.expected) for r in rows for n in r.members)
    preserved=plan.version>=4 ? issubset(entries(expected),entries(new.calls)) : new.calls==expected
    previous in blocked && child in blocked && call.id in blocked &&
        preserved && length(expected)<length(plan.calls) ||
        error("Incomplete or too broad method withdrawal")
    # Old applications do not return when an equivalent method is rebuilt.
    history=T.revision_history(probe)
    filter!(p->first(p) ∉ blocked,history.active)
    haskey(history,:gaps) && filter!(p->first(p) ∉ blocked,history.gaps)
    summary=(;disabled,child,reader=call.id,removed=length(plan.calls)-length(expected),
        retained=length(expected),before=plan.seal,after=new.seal)
    if plan.version>=4
        replacements=length(setdiff(entries(new.calls),entries(expected)))
        summary=merge(summary,(;replacements))
    end
    (;summary,probe,plan=new)
end

function study()
    k=history=obs=plan=ticket=nothing
    version=4
    probe=other=nothing
    checked=false
    seen=Set{Tuple}()
    start=(0,UInt64(0))
    for line in eachline(stdin)
        q=T.parse_json(line)
        kind=q["op"]
        if kind=="start"
            isnothing(plan) || error("Reset with open method settlement")
            selected=get(q,"method_protocol",4)
            selected in (4,5,6,7,8) || error("Unknown study method protocol")
            if q["fresh"]===true
                version=selected
                k=T.OnlineKnowledge()
                history=G.History()
                probe=nothing
                checked=false
                empty!(seen)
            end
            selected==version || error("Changed method protocol after issue")
            obs,_=response(q["visible"],Dict("id"=>0))
            G.begin!(history,q["event"],last(obs.frames))
            emit((;ready=history.before))
        elseif kind=="issue"
            isnothing(plan) && !isnothing(k) && !isnothing(obs) &&
                Set(keys(q))==Set(["op","command","sequence"]) || error("Unbound or post-labelled method request")
            N.begin_dispatch!()
            cmd=Tuple(q["command"])
            worker=N.CHANNEL[]
            start=(worker.kernel.sequence,worker.elapsed_ns)
            before=history.before
            frame=last(obs.frames)
            pre=@timed obligations(k,history,obs,cmd,q["sequence"])
            ticket=pre.value
            meter=@timed begin
                plan=T.freeze_generated_methods(k,frame,before,cmd,q["sequence"];decision_record=ticket,version)
                T.check_method_permission(k.dependencies,plan,before,cmd)
            end
            freeze_ns=round(Int,1e9*meter.time)
            freeze_bytes=meter.bytes
            schedules=@timed check_schedules!(seen,k,plan)
            withdrawal=initial=nothing
            # Give the replacement branch the entire remaining suffix. The
            # later test on a real descendant only checks the affected scope.
            removal=@timed begin
                if !checked
                    descendant=ablate(k,frame,plan,ticket,2)
                    if !isnothing(descendant)
                        checked=true
                        withdrawal=descendant.summary
                    end
                end
                if isnothing(probe)
                    branch=ablate(k,frame,plan,ticket,1)
                    if !isnothing(branch)
                        probe,other,initial=branch.probe,branch.plan,branch.summary
                    end
                else
                    other=T.freeze_generated_methods(probe,frame,before,cmd,plan.sequence;decision_record=ticket)
                    T.check_method_permission(probe.dependencies,other,before,cmd)
                end
            end
            emit((;plan,ticket,other,freeze_ns,freeze_bytes,withdrawal,initial,schedules=schedules.value,
                schedule_ns=round(Int,1e9*schedules.time),schedule_bytes=schedules.bytes,clients_ns=round(Int,1e9*pre.time),
                clients_bytes=pre.bytes,withdrawal_ns=round(Int,1e9*removal.time)))
        elseif kind=="close"
            !isnothing(plan) && q["event"]==q["group"] || error("Method settlement without a decision")
            event=q["event"]
            after,blob=response(q["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>plan.sequence,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            actual=@timed payment!(k,history,obs,after,entry,ticket)
            clients=actual.value
            meter=@timed collect_answers!(k,plan,obs,after,event,q["group"],ticket,clients)
            alternative=@timed isnothing(probe) ? nothing :
                collect_answers!(probe,other,obs,after,event,q["group"],ticket,clients)
            worker=N.CHANNEL[]
            paid=(;settle_ns=round(Int,1e9*meter.time),settle_bytes=meter.bytes,
                client_payment_ns=round(Int,1e9*actual.time),client_payment_bytes=actual.bytes,
                recovery_ns=round(Int,1e9*alternative.time),recovery_bytes=alternative.bytes,
                requests=worker.kernel.sequence-start[1],bridge_ns=Int(worker.elapsed_ns-start[2]))
            store=T.revision_history(k)
            retained=(;snapshots=length(store.snapshots),pixels=sum(s->length(s.frame),values(store.snapshots);init=0),
                pending=length(store.gaps))
            emit((;receipt=meter.value,paid,clients...,alternative=alternative.value,retained))
            obs=after
            plan=other=nothing
        elseif kind=="end"
            isnothing(plan) && !isnothing(k) || error("Unsettled revision at end of source")
            validation=@timed T.verify_revision_tasks(k) && (isnothing(probe) || T.verify_revision_tasks(probe))
            emit((;verified=validation.value,restore_ns=round(Int,1e9*validation.time)))
            k=history=obs=probe=nothing
        else
            error("Unexpected method message")
        end
    end
    isnothing(plan) && isnothing(k) || error("Truncated method source")
end

N.with_backend(N.contract()) do
    study()
end
