"""Remove one notice before opening each outcome, then test the paid dependency graph."""
module ObservationProbe
using TddESCat
const T=TddESCat
const G=T.GeneratedReads
const N=T.NativeActionCategory

function isolated(index,ref)
    # The withdrawal operation writes only invalid. Never revoke evidence
    # on the original registry or copy every historical occurrence.
    other=T.DependencyIndex(index.readers,copy(index.invalid),index.owners,index.watches,index.generation)
    T.invalidate_dependents!(other,[ref])
    other
end

function issue(d,index,plan)
    isnothing(plan) && return nothing
    offer=get(plan,:phase_availability,nothing)
    isnothing(offer) && return nothing
    removals=NamedTuple[]
    for trial in offer.trials
        trial.mode=="withdrawn" && continue
        notice=trial.notice
        current=isolated(index,notice)
        removed=G.availability_plan(d,current,plan)
        here=only(filter(r->r.notice==notice,removed.trials))
        here.mode=="withdrawn" && iszero(here.program) && notice ∉ index.invalid ||
            error("Withheld observation still served")
        push!(removals,(;notice,changed=removed.id,restored=offer.id))
    end
    G.availability_plan(d,index,plan)==offer || error("Unable to restore original observation program")
    (;removals)
end

function settlement(index,plan,receipt)
    (isnothing(plan) || !hasproperty(plan,:phase_availability)) && return nothing
    offer=plan.phase_availability
    paid=receipt.phase_availability
    rows=NamedTuple[]
    by_notice=Dict(r.parent=>r for r in paid.received if !isnothing(r.parent))
    for (t,u) in zip(offer.trials,paid.uses)
        t.notice==u.notice || error("Reordered observation receipt")
        u.status in ("supported","refuted") || continue
        p=offer.programs[t.program]
        caller=index.owners[t.notice].origin.notice
        lost=u.status=="refuted"
        child=get(by_notice,t.notice,nothing)
        renewed=isnothing(child) ? nothing : child.id
        lost==!isnothing(renewed) && (p.id in index.invalid)==(u.id in index.invalid)==lost ||
            error("Incorrect scoped observation withdrawal")
        # Failure of the old claim cannot invalidate the evidence for
        # its successor. A missing caller, request or payment must do so.
        target=lost ? renewed : u.id
        target ∉ index.invalid || error("Lost independent corrective authority")
        refs=sort!(unique!(String[caller.source,caller.origin,caller.issuer,t.notice,offer.id,receipt.event]))
        for ref in refs
            target in isolated(index,ref).invalid && target ∉ index.invalid ||
                error("Orphaned observation role")
        end
        push!(rows,(;t.notice,u.id,lost,renewed,refs))
    end
    (;rows)
end

function timed(f)
    first=N.CHANNEL[].kernel.sequence
    run=@timed f()
    isnothing(run.value) && return nothing
    (;proof=run.value,cost=(;ns=round(Int,run.time*1e9),bytes=run.bytes,calls=Int(N.CHANNEL[].kernel.sequence-first)))
end
end
