# A terminal field already consumed by the original reader was left empty
# in the presence of two incompatible paid responses. Lookup uses that
# contract and the actual roles, never a requested algorithm or feature.
const MEMBER_TERMINAL=CapabilityMeaning(:partial_map,:terminal_ink,:caller_members,
    :all_members,:explicit_unknown,:prefix_guard,:prediction)
function terminal_definition!(book)
    register_capability!(book,:domain_reads,:member_prediction,(:history,:consumer,:invalid),
        GeneratedReads.domain_reads,verify_terminal_claim;meaning=MEMBER_TERMINAL)
end

function verify_terminal_claim(claim,d,plan,invalid)
    !isnothing(claim) && d.before==plan.before && GeneratedReads.domain_permissions(plan,claim,invalid)
end

function missing_terminal(requests)
    any(q->q.condition=="distinction" && length(q.conflict)==2 && !allequal(q.conflict),requests)
end

function search_terminal(k,s,requests)
    missing_terminal(requests) || return nothing
    t=@timed begin
        d=SEARCH_HISTORY[]
        plan=s.reader
        !isnothing(d) && d.before==s.prefix && plan.reads==s.permissions &&
            d.anchor==s.anchor && plan.extent==s.protection || error("Missing live reader history")
        ports=(;history=d,consumer=plan,invalid=k.dependencies.invalid)
        request=SearchBinding(s.prefix,compute_capabilities(;terminal=true),MEMBER_TERMINAL,ports)
        answer=advance_search!(k,s,request)
        answer.status==:ready || error("Unfulfilled terminal contract: $(answer.reason)")
        steps=[(String(c.name),c.version) for c in answer.plan.steps]
        claim=answer.value
        # Baseline is fixed using the same whole command, without filtering
        # on the current prior, the subsequent response or its eligibility.
        i=findlast(x->x.command==plan.command,d.samples)
        latest=Union{Nothing,Int}[]
        for row in claim.rows
            if row.status!="known"
                push!(latest,nothing)
                continue
            end
            isnothing(i) && error("Missing historical command")
            frame=i==length(d.samples) ? d.frame : d.samples[i+1].frame
            push!(latest,GeneratedReads.ink(frame,first(row.sites)))
        end
        (;steps,claim,latest)
    end
    # Pre-dispatch verification replays the immutable measurement; the
    # time of the verification itself cannot rewrite the producer's seal.
    prior=get(s,:terminal_cost,nothing)
    if !isnothing(prior)
        keys(prior)==(:elapsed_ns,:allocated,:compile_ns) &&
            all(n->n isa Int && n>=0,prior) || error("Unbound reader cost")
    end
    cost=isnothing(prior) ? search_charge(t,nothing,"terminal") : prior
    (;t.value...,cost)
end

function terminal_basis(groups,issue,ref)
    # Every preceding response was inspected, including opponents and
    # zero edits. The initial screen is not a paid response to this query.
    basis=assess_source_independence(groups,ref,@view issue.reads[2:end])
    related=!isnothing(basis.group) && confirmation_group(groups,issue.anchor)==basis.group
    separation=related ? "overlap" : String(basis.status)
    provenance=semantic_hash(([confirmation_group(groups,r) for r in issue.reads],basis.group))
    (;separation,provenance)
end

function settle_terminal!(k,s,issue,ref)
    found=get(issue,:terminal,nothing)
    isnothing(found) && return nothing
    plan=s.reader
    claim=found.claim
    index=k.dependencies
    if !GeneratedReads.domain_permissions(plan,claim,index.invalid)
        return (;status="withdrawn",control=false,source=claim.id)
    end
    source=get(s,:terminal_source,nothing)
    isnothing(source) && (source=terminal_basis(get(s,:groups,nothing),issue,ref))
    (;separation,provenance)=source
    eligible=separation=="separate" && search_mode()!=:shadow
    result=GeneratedReads.settle_domain!(index,plan,claim,last(s.after.frames),ref;
        publish=eligible && search_mode()!=:no_retention)
    comparison=NamedTuple[]
    for (i,row) in pairs(claim.rows)
        row.status=="known" || continue
        use=result.uses[length(comparison)+1]
        use.caller==row.caller || error("Detached member response")
        errors=count(!=(row.value),use.actual)
        baseline=count(!=(row.prior),use.actual)
        latest=count(!=(found.latest[i]),use.actual)
        net=eligible ? baseline-errors : nothing
        increment=eligible ? latest-errors : nothing
        push!(comparison,(;row.caller,errors,baseline,latest,net,increment))
    end
    (;status="measured",control=false,separation,provenance,eligible,result,comparison)
end
