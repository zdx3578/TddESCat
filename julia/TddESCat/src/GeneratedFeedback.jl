# A failed counterfactual withdraws just this specialization. Its source
# and its full program remain live. A receipt is evidence for revision,
# never a licence to use the new reader on that same receipt.
function report_loss!(index,received,plan,trial,sites,ref)
    source=trial.source
    task=index.owners[trial.id].origin
    original=task.p
    scope="generated-scope/"*semantic_hash((trial.id,plan.command,sites))
    invocation=(;kind=:generated_transfer,source,trial.id,plan.command,sites)
    register_consumer!(index,scope,invocation;reads=[trial.id])
    invalidate_dependents!(index,(scope,))
    id="generated-feedback/"*semantic_hash((scope,ref))
    notice=(;id,source,scope,loss=ref,plan.command,sites,trial.prior,trial.value,
        short=original.short,removed=original.removed)
    register_consumer!(index,id,(;kind=:generated_feedback,notice);reads=[trial.id,ref])
    push!(received,notice)
    scope
end

function feedback_queue(index,anchor)
    entry=get(index.owners,CURSOR,nothing)
    isnothing(entry) || entry.origin.anchor!=anchor ? NamedTuple[] :
        get(entry.origin,:feedback,NamedTuple[])
end

# Ignore no longer licensed notices. Try the earliest missing guard on
# the same source and loss. A missing input cannot be a repair witness.
function feedback_plan(d,index,c)
    process=NamedTuple[]
    use=NamedTuple[]
    for record in feedback_queue(index,d.anchor)
        m=record.message
        m.id in index.invalid && continue
        if isnothing(record.program)
            failure=findfirst(s->s.event==m.loss,d.samples)
            source=findfirst(s->s.event==m.source,d.samples)
            (isnothing(failure) || isnothing(source) || source>=failure) && continue
            k=findfirst(m.removed) do g
                value=read_at(d,failure,get_port(g))
                value!=OMIT && value!=last(g) && observed(d,source,g)
            end
            isnothing(k) && continue
            ports=[m.short;m.removed[k]]
            rows=(source,failure)
            measured=Int[read_at(d,i,get_port(g)) for i in rows,g in ports]
            outputs=[Int[paint(get(d.samples[i].writes,site,0),m.prior) for site in m.sites] for i in rows]
            all(==(m.value),first(outputs)) && all(==(m.prior),last(outputs)) ||
                error("Correction source or failure changed")
            correction=FinitePresentations.restore_guard(measured,outputs)
            guard=ports[correction.inserted]
            revision="generated-correction/"*semantic_hash((m.id,guard))
            push!(process,(;notice=m.id,m.loss,guard,revision))
        else
            r=record.program
            r.revision in index.invalid && continue
            c==m.command && accepts(d,c,m.short) && !accept(d,c,r.guard) || continue
            all(i->ink(d.frame,i)==m.prior,m.sites) || continue
            # Re-evaluate the unmodified reader under the identical binding.
            # Both predictions are frozen before the later action is issued.
            push!(use,(;notice=m.id,m.loss,r.revision,r.processed,m.sites,
                without=m.value,predicted=m.prior))
        end
    end
    (;process,use)
end

function settle_feedback!(index,plan,received,after,ref,active)
    processed=NamedTuple[]
    reused=NamedTuple[]
    queue=NamedTuple[]
    if active
        edits=Dict(r.notice=>r for r in plan.feedback.process)
        trials=Dict(t.notice=>t for t in plan.feedback.use)
        for pending in feedback_queue(index,plan.anchor)
            m=pending.message
            m.id in index.invalid && continue
            if haskey(edits,m.id)
                r=edits[m.id]
                program=merge(r,(;processed=ref))
                register_consumer!(index,r.revision,(;kind=:generated_correction,program);
                    reads=[m.id])
                push!(processed,program)
                push!(queue,(;message=m,program))
            elseif haskey(trials,m.id)
                t=trials[m.id]
                t.revision ∉ index.invalid || error("Reusing a withdrawn correction")
                actual=Int[ink(last(after.frames),i) for i in t.sites]
                improved=count(==(t.predicted),actual)
                regressed=count(==(t.without),actual)
                iszero(regressed) || invalidate_dependents!(index,(t.revision,))
                push!(reused,merge(t,(;event=ref,actual,improved,regressed)))
            elseif isnothing(pending.program) || pending.program.revision ∉ index.invalid
                push!(queue,pending)
            end
        end
        append!(queue,((;message=m,program=nothing) for m in received))
    end
    result=(;received,processed,reused,waiting=length(queue))
    (;result,queue)
end
