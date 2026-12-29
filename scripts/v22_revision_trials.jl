# One duty per message. The caller cannot supply an answer until the
# pre-action program has left this process. The harness alone knows the
# capture name, source identity and the held-out role labels.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function emit(x)
    println(stdout,T.JSON.json(x))
    flush(stdout)
end

# Remove the entire active lineage at its root, including all alternative
# demonstrations of that definition. Keep the underlying observations
# and any unrelated programs. Only use a copy of the dependency index.
function ablate(k,frame,plan)
    target=findfirst(x->x.generation>1,plan.calls)
    isnothing(target) && return nothing
    call=plan.calls[target]
    previous=child=call.method
    tasks=k.constructions.method_tasks
    while !isnothing(tasks[previous].parent)
        previous=tasks[previous].parent
    end
    library=T.revision_publications(k)
    disabled=filter(id->tasks[id].definition==tasks[previous].definition,library)
    probe=(;dependencies=deepcopy(k.dependencies),k.constructions)
    T.invalidate_dependents!(probe.dependencies,disabled)
    new=T.freeze_generated_methods(probe,frame,plan.before,plan.command,plan.sequence)
    T.check_method_permission(probe.dependencies,new,plan.before,plan.command)
    blocked=probe.dependencies.invalid
    expected=filter(x->x.id ∉ blocked,plan.calls)
    previous in blocked && child in blocked && call.id in blocked &&
        new.calls==expected && length(expected)<length(plan.calls) ||
        error("Incomplete or too broad method withdrawal")
    (;disabled,child,reader=call.id,removed=length(plan.calls)-length(expected),
        retained=length(expected),before=plan.seal,after=new.seal)
end

function study()
    k=nothing
    frame=before=plan=nothing
    inspected=false
    start=(0,UInt64(0))
    for line in eachline(stdin)
        q=T.parse_json(line)
        kind=q["op"]
        if kind=="start"
            isnothing(plan) || error("Reset with open method settlement")
            if q["fresh"]===true
                k=T.OnlineKnowledge()
                inspected=false
            end
            frame=T.matrix_frame(q["frame"])
            before=q["event"]
            emit((;ready=before))
        elseif kind=="issue"
            isnothing(plan) && !isnothing(k) && !isnothing(before) &&
                Set(keys(q))==Set(["op","command","sequence"]) || error("Unbound or post-labelled method request")
            N.begin_dispatch!()
            cmd=Tuple(q["command"])
            worker=N.CHANNEL[]
            start=(worker.kernel.sequence,worker.elapsed_ns)
            meter=@timed begin
                plan=T.freeze_generated_methods(k,frame,before,cmd,q["sequence"])
                T.check_method_permission(k.dependencies,plan,before,cmd)
            end
            freeze_ns=round(Int,1e9*meter.time)
            freeze_bytes=meter.bytes
            removal=@timed inspected ? nothing : ablate(k,frame,plan)
            inspected |= !isnothing(removal.value)
            emit((;plan,freeze_ns,freeze_bytes,withdrawal=removal.value,
                withdrawal_ns=round(Int,1e9*removal.time)))
        elseif kind=="close"
            !isnothing(plan) && q["boundary"] isa Bool || error("Method settlement without a decision")
            event=q["event"]
            after=T.matrix_frame(q["frame"])
            status=q["boundary"] ? :continuous : :discontinuous
            meter=@timed begin
                r=T.settle_generated_methods!(k,plan,frame,after,event,q["group"];boundary=status)
            end
            worker=N.CHANNEL[]
            paid=(;settle_ns=round(Int,1e9*meter.time),settle_bytes=meter.bytes,
                requests=worker.kernel.sequence-start[1],bridge_ns=Int(worker.elapsed_ns-start[2]))
            emit((;receipt=r,paid))
            frame=after
            before=event
            plan=nothing
        elseif kind=="end"
            isnothing(plan) && !isnothing(k) || error("Unsettled revision at end of source")
            validation=@timed T.verify_revision_tasks(k)
            emit((;verified=validation.value,restore_ns=round(Int,1e9*validation.time)))
            k=before=frame=nothing
        else
            error("Unexpected method message")
        end
    end
    isnothing(plan) && isnothing(k) || error("Truncated method source")
end

N.with_backend(N.contract()) do
    study()
end
